"""Guarded dashboard publishing: shared eligibility, single-use confirmations, job records and the audit log.

The dashboard only publishes episodes a human already approved in a terminal. Nothing here approves, signs
off, verifies figures, abandons an upload, marks a video as uploaded or signs in to YouTube.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from filelock import FileLock

from vlp.config import ConfigError, Project
from vlp.delivery.publish import licence, limit_errors
from vlp.lessons.lesson import Lesson, LessonError
from vlp.manifest import StateError, StateStore
from vlp.util import read_json, sha256_file

DASHBOARD_PRIVACY = ("private", "unlisted")
NONCE_TTL_SECONDS = 300
MAX_EPISODES = 32
MAX_OPEN_CONFIRMATIONS = 16
EPISODE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
JOB_ID = re.compile(r"[0-9a-f]{32}")
JOB_STATUSES = {"queued", "running", "completed", "partial", "failed", "interrupted"}
TERMINAL_JOB_STATUSES = {"completed", "partial", "failed", "interrupted"}
RESULT_STATUSES = {"queued", "running", "uploaded", "skipped", "failed", "interrupted", "unknown_outcome"}
RIGHTS_REMINDER = ("Textbook reuse terms are your responsibility. Attribution is not permission. "
                   "Check the rights for every source before publishing.")
DISABLED_MESSAGE = ("Uploading is turned off on this dashboard. It can only be turned on by the person who "
                    "starts the dashboard, and even then only videos you already approved can be uploaded, "
                    "as private or unlisted.")
CHANNEL_MESSAGE = "Channel settings missing or invalid. Check config/channel.yaml."

# Stable, path-free messages for per-episode outcomes. Raw exception text never leaves the worker.
REASONS = {
    "CHANGED_SINCE_PREVIEW": "The episode changed after the preview. Preview again.",
    "NOT_ELIGIBLE": "The episode is no longer eligible for upload. Preview again to see why.",
    "QUOTA_EXCEEDED": "The daily YouTube quota would be exceeded. Retry after midnight Pacific time.",
    "AUTH_REQUIRED": "YouTube sign-in is missing or expired. Ask the person who set up YouTube to sign in again, "
                    "then retry.",
    "CHANNEL_MISMATCH": ("The signed-in account does not own the configured channel. "
                         "Ask the person who set up YouTube to sign in with the right account."),
    "UPLOAD_FAILED": "The upload failed. Press Retry if it is offered, or try again later.",
    "OUTCOME_UNKNOWN": ("The upload response was lost or interrupted after starting. Do not retry blindly; "
                        "check YouTube Studio first and record the video ID if it succeeded."),
    "NOT_UPLOADED": "The uploader skipped this episode; it is no longer approved. Preview again.",
    "PROJECT_BUSY": "Another job holds the project lock. Retry when it finishes.",
    "SERIES_CHANGED": "The series changed after the preview. Preview again.",
    "INTERRUPTED": "The upload stopped before it finished. Press Retry if it is offered.",
    "WORKER_START_FAILED": "The upload worker could not start.",
}


class PublishError(Exception):
    """A request-level refusal with a safe, path-free message and an HTTP status."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def confirmation_phrase(count: int) -> str:
    return f"UPLOAD {count} VIDEO" + ("" if count == 1 else "S")


def valid_episode_list(episodes: object) -> list[str]:
    if (
        not isinstance(episodes, list) or not 1 <= len(episodes) <= MAX_EPISODES
        or any(not isinstance(item, str) or not EPISODE_ID.fullmatch(item) for item in episodes)
        or len({item.casefold() for item in episodes}) != len(episodes)
    ):
        raise PublishError(400, f"Select 1 to {MAX_EPISODES} unique episode IDs.")
    return list(episodes)


def load_channel(project: Project) -> dict[str, Any]:
    """Read config/channel.yaml fresh (validated by the uploader's own rules); never leak its path."""
    try:
        return Project(project.root).channel()
    except (ConfigError, OSError, ValueError, TypeError, KeyError):
        raise PublishError(503, CHANNEL_MESSAGE) from None


def default_privacy(channel: dict[str, Any]) -> str:
    value = channel["youtube"].get("default_privacy")
    return value if value in DASHBOARD_PRIVACY else "unlisted"


def settings(project: Project, series_key: str) -> dict[str, Any]:
    """Channel, audience, privacy, playlist, quota and rights shown before any upload."""
    from vlp.delivery.upload import Quota

    channel = load_channel(project)
    fresh = Project(project.root)
    try:
        series = fresh.series(series_key)
    except (ConfigError, OSError, ValueError):
        raise PublishError(400, "Select an existing series.") from None
    yt = channel["youtube"]
    try:
        quota = Quota(fresh.output_dir / ".quota.json", channel["quota"])
        usage = {"day": quota.day, "units_used": int(quota.used["units"]), "unit_limit": quota.daily_units,
                 "inserts_used": int(quota.used["inserts"]), "insert_limit": quota.daily_inserts}
    except (OSError, ValueError, TypeError, KeyError):
        raise PublishError(503, "Quota ledger unavailable. Check output/.quota.json.") from None
    playlist = series.data.get("playlist") or {}
    try:
        licence_no = licence(series.data) or None
    except LessonError:
        licence_no = None
    return {
        "series": series.name,
        "channel": {"handle": _short(yt.get("handle")), "channel_id": _short(yt.get("channel_id"))},
        "made_for_kids": bool(yt["made_for_kids"]),
        "privacy_options": list(DASHBOARD_PRIVACY),
        "default_privacy": default_privacy(channel),
        "playlist": {"title": _short(playlist.get("title")), "id": _short(playlist.get("id"))}
        if isinstance(playlist, dict) and (playlist.get("title") or playlist.get("id")) else None,
        "quota": usage,
        "rights_licence_no": licence_no[:120] if licence_no else None,
        "rights_reminder": RIGHTS_REMINDER,
    }


def _short(value: object) -> str | None:
    return str(value)[:200] if isinstance(value, str) and value else None


def eligibility(project: Project, series_key: str, episodes: list[str], privacy: str,
                *, resume: Iterable[str] = ()) -> dict[str, Any]:
    """Pure, read-only eligibility. Never writes state; the frontend never decides eligibility.

    \x60resume\x60 names episodes from a failed dashboard job whose existing upload checkpoint may be continued by
    the resumable, duplicate-protected uploader. Any other unfinished upload is left to the terminal.
    """
    from vlp.delivery.upload import Quota
    from vlp.pipeline import Pipeline

    if privacy not in DASHBOARD_PRIVACY:
        raise PublishError(422, "Dashboard uploads are private or unlisted only. Public is never offered.")
    episodes = valid_episode_list(episodes)
    resumable = set(resume)
    info = settings(project, series_key)
    channel = load_channel(project)
    fresh = Project(project.root)
    series = fresh.series(series_key)
    try:
        configured = {str(item.get("id", "")) for item in series.data["episodes"]}
        pipe = Pipeline(series)
    except (ConfigError, OSError, ValueError, TypeError, KeyError, AttributeError):
        raise PublishError(503, "Series configuration unavailable.") from None
    quota = Quota(fresh.output_dir / ".quota.json", channel["quota"])
    units_left = quota.daily_units - int(quota.used["units"])
    inserts_left = quota.daily_inserts - int(quota.used["inserts"])
    captions_on = bool(channel["youtube"].get("upload_captions", True))
    planned_units = planned_inserts = 0
    eligible: list[dict[str, Any]] = []
    ineligible: list[dict[str, Any]] = []
    try:
        states_cm = StateStore(series.out_dir).open(read_only=True)
        states = states_cm.__enter__()
    except (OSError, ValueError):
        raise PublishError(503, "Episode state unavailable.") from None
    try:
        for ep_id in episodes:
            reasons: list[str] = []
            title: str | None = None
            entry: dict[str, Any] = {"episode": ep_id}
            if ep_id not in configured:
                ineligible.append({**entry, "title": None, "reasons": ["Not part of this series."]})
                continue
            ep = states.episode(ep_id)
            out = pipe.ep_dir(ep_id)
            try:
                meta = read_json(out / "metadata.json")
                if isinstance(meta, dict) and isinstance(meta.get("title"), str):
                    title = meta["title"][:200]
            except (OSError, ValueError):
                meta = None
            if ep.state == "uploaded":
                video_id = ep.data.get("youtube_video_id")
                entry["url"] = f"https://youtu.be/{video_id}" if isinstance(video_id, str) else None
                ineligible.append({**entry, "title": title, "reasons": ["Already uploaded."]})
                continue
            approval = ep.data.get("approval")
            if ep.state != "approved" or not isinstance(approval, dict):
                reasons.append("Not approved yet. Only videos you already approved can be uploaded.")
                ineligible.append({**entry, "title": title, "reasons": reasons})
                continue
            checkpoint = ep.data.get("upload")
            video = out / "final.mp4"
            video_sha = sha256_file(video) if video.is_file() and not video.is_symlink() else None
            if video_sha is None:
                reasons.append("final.mp4 is missing.")
            if checkpoint:
                if ep_id not in resumable:
                    reasons.append("An earlier upload of this video did not finish. "
                                   "Press Retry on that upload below if it is offered.")
                elif not isinstance(checkpoint, dict) or checkpoint.get("video_sha256") != video_sha \
                        or checkpoint.get("privacy") != privacy:
                    reasons.append("An earlier unfinished upload is for another video or another privacy setting. "
                                   "It cannot be continued from here.")
            if not ep.imported:
                try:
                    lesson_sha = Lesson.load(series.lesson_path(ep_id)).sha256()
                except (ConfigError, LessonError, OSError, ValueError, KeyError, TypeError):
                    lesson_sha = None
                if lesson_sha is None or approval.get("lesson_sha256") != lesson_sha:
                    reasons.append("The lesson changed after approval. Make the video again; it then needs your "
                                   "approval again.")
            try:
                bundle_sha = pipe.bundle_sha256(ep_id)
            except (OSError, ValueError, KeyError, TypeError):
                bundle_sha = None
            if video_sha is not None:
                try:
                    ep.require_uploadable(video_sha, bundle_sha)
                except StateError:
                    if approval.get("video_sha256") != video_sha:
                        reasons.append("final.mp4 differs from the approved video. Re-run QA and approve again.")
                    else:
                        reasons.append("metadata.json, the thumbnail or the captions differ from what was approved. "
                                       "Re-run QA and approve again.")
            if not ep.imported:
                provenance = pipe._recorded_tts_provenance(ep_id)
                if provenance is None or provenance.get("preview_only") is not False:
                    reasons.append("Preview-only (silent) render or unavailable voice provenance. "
                                   "Re-render with a publishable voice.")
            if not isinstance(meta, dict) or not isinstance(meta.get("title"), str) \
                    or not isinstance(meta.get("description"), str) or not isinstance(meta.get("tags"), list):
                reasons.append("metadata.json is missing or invalid.")
            elif video_sha and limit_errors(meta["title"], meta["description"],
                                            [*meta["tags"], f"vlp-{video_sha[:16]}"]):
                reasons.append("Metadata breaks YouTube limits. Fix it, re-run QA and approve again.")
            if not reasons:
                has_video = isinstance(checkpoint, dict) and bool(checkpoint.get("video_id"))
                captions = captions_on and (out / str((meta or {}).get("captions") or "captions.srt")).is_file()
                cost = quota.episode_cost(captions) - (quota.costs["videos.insert"] if has_video else 0)
                if planned_units + cost > units_left or (not has_video and planned_inserts + 1 > inserts_left):
                    reasons.append("The daily YouTube quota would be exceeded. Retry after midnight Pacific time.")
                else:
                    planned_units += cost
                    planned_inserts += 0 if has_video else 1
            if reasons:
                ineligible.append({**entry, "title": title, "reasons": reasons})
            else:
                eligible.append({**entry, "title": title, "video_sha256": video_sha, "bundle_sha256": bundle_sha,
                                 "resume": ep_id in resumable})
    finally:
        states_cm.__exit__(None, None, None)
    info["quota"]["estimated_units"] = planned_units
    return {**info, "privacy": privacy, "eligible": eligible, "ineligible": ineligible}


def binding(report: dict[str, Any]) -> dict[str, Any]:
    """What a confirmation is bound to: exact episodes, hashes, privacy and channel."""
    return {
        "series": report["series"],
        "privacy": report["privacy"],
        "channel": [report["channel"]["handle"], report["channel"]["channel_id"]],
        "episodes": [[item["episode"], item["video_sha256"], item["bundle_sha256"]] for item in report["eligible"]],
        "resume": sorted(item["episode"] for item in report["eligible"] if item.get("resume")),
    }


class Confirmations:
    """In-memory, single-use, short-lived confirmation nonces (one dashboard process)."""

    def __init__(self, ttl: float = NONCE_TTL_SECONDS, clock: Callable[[], float] = time.monotonic):
        self.ttl = ttl
        self.clock = clock
        self._items: dict[str, dict[str, Any]] = {}

    def issue(self, bound: dict[str, Any], phrase: str, retry_of: str | None = None) -> tuple[str, int]:
        now = self.clock()
        for key in [key for key, item in self._items.items() if item["expires"] <= now]:
            del self._items[key]
        while len(self._items) >= MAX_OPEN_CONFIRMATIONS:
            del self._items[next(iter(self._items))]
        nonce = secrets.token_urlsafe(24)
        self._items[nonce] = {"binding": bound, "phrase": phrase, "expires": now + self.ttl, "retry_of": retry_of}
        return nonce, int(self.ttl)

    def consume(self, nonce: str) -> dict[str, Any]:
        """Remove the nonce whatever happens next: a confirmation can never be used twice."""
        item = self._items.pop(nonce, None) if isinstance(nonce, str) else None
        if item is None or item["expires"] <= self.clock():
            raise PublishError(410, "This confirmation expired or was already used. Preview the upload again.")
        return item


class PublishStore:
    def __init__(self, path: Path, *, create: bool = True):
        self.path = path
        if not create:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=2)) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS publish_jobs (
                    id TEXT PRIMARY KEY,
                    series TEXT NOT NULL,
                    privacy TEXT NOT NULL,
                    episodes_json TEXT NOT NULL,
                    resume_json TEXT NOT NULL,
                    results_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error_code TEXT,
                    retry_of TEXT,
                    created_utc TEXT NOT NULL,
                    updated_utc TEXT NOT NULL
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS publish_jobs_lookup ON publish_jobs(series, created_utc)")
            db.commit()

    def create(self, bound: dict[str, Any], retry_of: str | None = None) -> dict[str, Any]:
        if bound["privacy"] not in DASHBOARD_PRIVACY or not bound["episodes"]:
            raise ValueError("invalid publish job")
        job_id = uuid.uuid4().hex
        now = _now()
        episodes = [{"episode": ep, "video_sha256": video, "bundle_sha256": bundle}
                    for ep, video, bundle in bound["episodes"]]
        results = [{"episode": item["episode"], "status": "queued", "error_code": None, "video_id": None}
                   for item in episodes]
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute(
                """INSERT INTO publish_jobs (id,series,privacy,episodes_json,resume_json,results_json,status,
                   error_code,retry_of,created_utc,updated_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (job_id, bound["series"], bound["privacy"], json.dumps(episodes), json.dumps(bound["resume"]),
                 json.dumps(results), "queued", None, retry_of, now, now),
            )
        return self.get(job_id) or {}

    def get(self, job_id: str) -> dict[str, Any] | None:
        if not isinstance(job_id, str) or not JOB_ID.fullmatch(job_id) or not self.path.is_file():
            return None
        with closing(sqlite3.connect(self.path, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM publish_jobs WHERE id=?", (job_id,)).fetchone()
        return self._decode(dict(row)) if row else None

    def list(self, series: str, limit: int = 10) -> list[dict[str, Any]]:
        if not 1 <= limit <= 100:
            raise ValueError("invalid publish job limit")
        if not self.path.is_file():
            return []
        with closing(sqlite3.connect(self.path, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM publish_jobs WHERE series=? ORDER BY created_utc DESC LIMIT ?",
                              (series, limit)).fetchall()
        return [self._decode(dict(row)) for row in rows]

    def update(self, job_id: str, *, status: str | None = None, error_code: str | None = None,
               episode: str | None = None, result_status: str | None = None, result_error: str | None = None,
               video_id: str | None = None) -> None:
        if status is not None and status not in JOB_STATUSES:
            raise ValueError("invalid publish status")
        if result_status is not None and result_status not in RESULT_STATUSES:
            raise ValueError("invalid publish result status")
        if result_error is not None and result_error not in REASONS:
            raise ValueError("unknown publish reason")
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            row = db.execute("SELECT results_json FROM publish_jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                raise ValueError("unknown publish job")
            fields: dict[str, Any] = {"updated_utc": _now()}
            if status is not None:
                fields["status"] = status
            if error_code is not None:
                fields["error_code"] = error_code
            if episode is not None and result_status is not None:
                results = json.loads(row[0])
                match = next((item for item in results if item["episode"] == episode), None)
                if match is None:
                    raise ValueError("episode is not part of publish job")
                match.update(status=result_status, error_code=result_error, video_id=video_id)
                fields["results_json"] = json.dumps(results)
            assignments = ",".join(f"{key}=?" for key in fields)
            db.execute(f"UPDATE publish_jobs SET {assignments} WHERE id=?", (*fields.values(), job_id))

    def mark_interrupted(self, job_id: str) -> None:
        row = self.get(job_id)
        if row is None or row["status"] not in {"queued", "running"}:
            return
        for item in row["results"]:
            if item["status"] in {"queued", "running"}:
                self.update(job_id, episode=item["episode"], result_status="interrupted", result_error="INTERRUPTED")
        self.update(job_id, status="interrupted", error_code="INTERRUPTED")

    @staticmethod
    def _decode(row: dict[str, Any]) -> dict[str, Any]:
        row["episodes"] = json.loads(row.pop("episodes_json"))
        row["resume"] = json.loads(row.pop("resume_json"))
        row["results"] = json.loads(row.pop("results_json"))
        return row


def finish_status(results: list[dict[str, Any]]) -> str:
    uploaded = sum(item["status"] == "uploaded" for item in results)
    if uploaded == len(results):
        return "completed"
    return "partial" if uploaded else "failed"


def retry_episodes(row: dict[str, Any]) -> list[str]:
    if row["status"] not in TERMINAL_JOB_STATUSES:
        return []
    return [item["episode"] for item in row["results"] if item["status"] in {"failed", "interrupted"}]


def public_job(row: dict[str, Any]) -> dict[str, Any]:
    results = []
    for item in row["results"]:
        code = item.get("error_code")
        video_id = item.get("video_id")
        result = {
            "episode": item["episode"], "status": item["status"], "error_code": code,
            "message": REASONS.get(code) if code else None,
            "url": f"https://youtu.be/{video_id}" if isinstance(video_id, str) and video_id else None,
        }
        results.append(result)
    return {
        "id": row["id"], "type": "publish", "series": row["series"], "privacy": row["privacy"],
        "status": row["status"], "last_error": row["error_code"], "retry_of": row.get("retry_of"),
        "results": results, "retry_possible": bool(retry_episodes(row)),
        "created_utc": row["created_utc"], "updated_utc": row["updated_utc"],
    }


def audit_path(project: Project) -> Path:
    return project.output_dir / "dashboard-publish-audit.jsonl"


def append_audit(project: Project, event: str, *, job: str, series: str, privacy: str,
                 episodes: list[dict[str, Any]], outcome: str | None = None) -> None:
    """Append one JSON line. Only ids, hashes, privacy and outcomes: no tokens, OAuth data, paths or media."""
    allowed = ("episode", "video_sha256", "bundle_sha256", "status", "error_code", "video_id")
    record = {
        "utc": _now(), "source": "dashboard", "event": event, "job": job, "series": series, "privacy": privacy,
        "episodes": [{key: item.get(key) for key in allowed if key in item} for item in episodes],
        "outcome": outcome,
    }
    path = audit_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path) + ".lock", timeout=10), path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
