"""Read the local workflow without initializing or modifying the database."""

import json
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, time, timedelta
from importlib.util import find_spec
from typing import Any
from zoneinfo import ZoneInfo

from vlp.config import ConfigError, Project, Series, font_path
from vlp.dashboard.artifacts import upload_rows
from vlp.dashboard.generation_jobs import GenerationStore
from vlp.dashboard.media import IDENT as IDENT
from vlp.dashboard.media import media_info
from vlp.dashboard.reasons import workflow_reason
from vlp.dashboard.source_jobs import SourceError, SourceStore, list_sources
from vlp.dashboard.status import derive_status, validated_render_provenance
from vlp.delivery.upload import Quota
from vlp.lessons.lesson import Lesson
from vlp.manifest import StateStore
from vlp.notifications.events import PROVIDERS, STAGES, STATUSES, safe, safe_code

ASSETS = {"thumbnail.png", "thumbnail.jpg", "contact-sheet.png", "review"}


CONFIG_ERRORS = (ValueError, OSError, TypeError, KeyError, AttributeError, OverflowError)


def quota_snapshot(project: Project) -> dict:
    """Read the same Pacific-day counters and channel defaults as the uploader."""
    rows, skipped = upload_rows(project)
    result: dict = dict(rows=rows, skipped=skipped, channel=None, usage=None, message="")
    try:
        channel = Project(project.root).channel()
        yt = channel["youtube"]
        result["channel"] = dict(privacy=yt["default_privacy"], kids=yt["made_for_kids"])
    except CONFIG_ERRORS:
        result["message"] = "Channel settings missing or invalid. Check config/channel.yaml."
        return result
    try:
        path = project.output_dir / ".quota.json"
        if path.resolve() != project.root.resolve() / "output" / ".quota.json":
            raise ValueError
        quota = Quota(path, channel["quota"])
        units, inserts = quota.used["units"], quota.used["inserts"]
        if any(type(n) is not int or n < 0 for n in (units, inserts, quota.daily_units, quota.daily_inserts)):
            raise ValueError
        result["usage"] = dict(day=quota.day, units=units, inserts=inserts,
                               unit_limit=quota.daily_units, insert_limit=quota.daily_inserts)
        if not path.exists():
            result["message"] = "No local usage ledger yet."
    except CONFIG_ERRORS:
        result["message"] = "Check quota limits and the local usage ledger."
    return result


def diagnostics(project: Project) -> list[dict[str, str]]:
    fresh = Project(project.root)
    checks = []
    try:
        fresh.channel()
        channel = "Valid"
    except CONFIG_ERRORS:
        channel = "Check config"
    checks.append(dict(name="Channel", status=channel, note="Check the channel settings in config/channel.yaml."))
    try:
        fonts = fresh.style()["fonts"]
        names = {v for k, group in fonts.items() for v in (group if k == "fallbacks" else group.values())}
        missing = sum(not font_path(name).is_file() for name in names)
        checks.append(dict(name="Fonts", status="Missing" if missing else "Found",
                           note=f"{missing} of {len(names)} missing. Check style.yaml or reinstall bundled fonts."))
    except CONFIG_ERRORS:
        checks.append(dict(name="Fonts", status="Unavailable", note="Check config/style.yaml font definitions."))
    try:
        free = shutil.disk_usage(project.root).free / 2**30
        checks.append(dict(name="Disk", status="Low" if free < 1 else "Available",
                           note=f"{free:.2f} GiB free. Below 1 GiB, free space before rendering."))
    except OSError:
        checks.append(dict(name="Disk", status="Unavailable", note="Check access to the project drive."))
    for name in ("numpy", "yaml", "filelock", "PIL", "googleapiclient", "pymupdf"):
        optional = name in ("googleapiclient", "pymupdf")
        state = "Installed" if find_spec(name) else "Optional" if optional else "Missing"
        checks.append(dict(name=name, status=state, note="Optional package." if optional else "Check project environment."))
    return checks


def health_snapshot(project: Project, now: float) -> list[dict[str, str]]:
    """Local discovery only. Never invoke providers or open credential files."""
    path = project.output_dir / "autopilot.db"
    database = "Not created"
    worker, detail = "Unknown", "No workflow database"
    if path.is_file():
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                active, stale = db.execute(
                    """SELECT COUNT(CASE WHEN l.expires_utc > ? THEN 1 END),
                              COUNT(CASE WHEN j.status='running' AND COALESCE(l.expires_utc, 0) <= ? THEN 1 END)
                       FROM jobs j LEFT JOIN leases l USING(thread_id)""", (now, now)
                ).fetchone()
            database = "Readable"
            worker = "Stale" if stale else "Active" if active else "Idle"
            detail = f"{active} active leases, {stale} running jobs without a valid lease"
        except (sqlite3.Error, OSError):
            database, detail = "Unavailable", "Cannot read workflow leases"
    return [
        dict(name="FFprobe", status="Found" if shutil.which("ffprobe") else "Missing", note="Install FFmpeg and check PATH."),
        dict(name="FFmpeg", status="Found" if shutil.which("ffmpeg") else "Missing", note="Executable lookup on PATH"),
        dict(name="edge-tts", status="Installed" if find_spec("edge_tts") else "Missing",
             note="Local Python package only. Speech service untested."),
        dict(name="OAuth", status="Not checked", note="Local previews do not require YouTube authentication."),
        dict(name="Database", status=database, note="autopilot.db read-only lookup"),
        *diagnostics(project),
        dict(name="Worker", status=worker, note=detail),
    ]


def workflow_jobs(
    project: Project, *, series_path: str | None = None, run_id: str | None = None, limit: int = 200,
) -> list[dict[str, Any]]:
    """Read bounded workflow progress without initializing or mutating its database."""
    db_path = project.output_dir / "autopilot.db"
    if not db_path.is_file():
        return []
    if not 1 <= limit <= 500 or (series_path is None) == (run_id is None):
        raise ValueError("invalid workflow job query")
    uri = db_path.resolve().as_uri() + "?mode=ro"
    where, value = ("r.series=?", series_path) if series_path is not None else ("r.run_id=?", run_id)
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            f"""SELECT r.run_id,r.series,r.created_utc,r.tts,j.episode,j.stage,j.status,j.attempt,
                       j.error_code,j.updated_utc
                FROM jobs j JOIN runs r USING(run_id)
                WHERE {where}
                ORDER BY COALESCE(j.updated_utc,r.created_utc) DESC
                LIMIT ?""",
            (value, limit),
        ).fetchall()
    grouped: dict[str, list[dict[str, Any]]] = {}
    run_meta: dict[str, dict[str, Any]] = {}
    series_cache: dict[str, Any] = {}
    for row in rows:
        run = row["run_id"]
        code = safe_code(row["error_code"]) if row["error_code"] else None
        if row["series"] not in series_cache:
            try:
                series_cache[row["series"]] = project.series(row["series"])
            except (ConfigError, OSError, ValueError):
                series_cache[row["series"]] = None
        grouped.setdefault(run, []).append({
            "episode": row["episode"], "stage": row["stage"], "status": row["status"],
            "attempt": row["attempt"], "error_code": code,
            "message": workflow_reason(code, row["episode"], series_cache[row["series"]]) if code else None,
            "updated_utc": row["updated_utc"],
        })
        run_meta[run] = {
            "series": row["series"], "created_utc": row["created_utc"], "tts": row["tts"],
        }
    jobs = []
    terminal = {"ready_for_review", "failed", "needs_input", "skipped"}
    for run, episodes in grouped.items():
        resolved = sum(item["status"] in terminal for item in episodes)
        failed = sum(item["status"] in {"failed", "needs_input"} for item in episodes)
        active_statuses = {item["status"] for item in episodes}
        status = (
            "failed" if resolved == len(episodes) and failed == len(episodes) else
            "partial" if resolved == len(episodes) and failed else
            "completed" if resolved == len(episodes) else
            "running" if "running" in active_statuses else
            "paused" if "paused" in active_statuses else "queued"
        )
        meta = run_meta[run]
        tts = meta["tts"]
        updated = episodes[0]["updated_utc"] or meta["created_utc"]
        try:
            updated_utc = datetime.fromtimestamp(float(updated), UTC).isoformat().replace("+00:00", "Z")
        except (OverflowError, OSError, TypeError, ValueError):
            updated_utc = ""
        jobs.append({
            "id": run, "type": "workflow", "series": meta["series"], "provider": tts or "unknown",
            "action": "pipeline", "stage": episodes[0]["stage"], "status": status,
            "progress": int(resolved * 100 / len(episodes)), "episodes": [item["episode"] for item in episodes],
            "results": episodes, "last_error": next(
                (item["error_code"] for item in episodes if item["error_code"]), None
            ),
            "preview_only": tts == "silent", "updated_utc": updated_utc,
        })
    return jobs


def episode_index(project: Project, *, recorded: bool) -> dict[str, Any]:
    """Fast navigation data only. No discovery, source inspection or gate decisions."""
    rows: list[dict[str, Any]] = []
    folder = project.root / "content/series"
    for path in sorted(folder.glob("*.yaml")):
        if path.is_symlink() or not IDENT.fullmatch(path.stem):
            continue
        try:
            series = project.series(path.stem)
            if not IDENT.fullmatch(series.name) or not series.out_dir.resolve().is_relative_to(project.output_dir.resolve()):
                continue
            topics = {item["id"]: item.get("topic") for item in series.data["episodes"]}
            if recorded:
                with StateStore(series.out_dir).open(read_only=True) as store:
                    states = {ep.id: ep.state for ep in store.all()}
            else:
                states = dict.fromkeys(topics, "")
            rows.extend({"series": path.stem, "episode": key, "topic": topics.get(key), "state": state}
                        for key, state in states.items())
        except (OSError, ConfigError, ValueError, KeyError, TypeError):
            continue
    return {"episodes": rows}


def board_snapshot(project: Project) -> dict:
    """Report recorded states without running sync or touching approvals."""
    rows = []
    skipped = 0
    for path in sorted((project.root / "content/series").glob("*.yaml")):
        if path.is_symlink() or not IDENT.fullmatch(path.stem):
            continue
        try:
            series = project.series(path.stem)
            if not IDENT.fullmatch(series.name) or not series.out_dir.resolve().is_relative_to(project.output_dir.resolve()):
                raise ValueError
            topics = {item["id"]: item.get("topic") for item in series.data["episodes"]}
            with StateStore(series.out_dir).open(read_only=True) as store:
                episodes = store.all()
            try:
                source_rows = list_sources(
                    project, path.stem,
                    SourceStore(project.output_dir / "dashboard-sources.sqlite", create=False),
                )
            except SourceError as exc:
                if exc.code != "SOURCE_MAPPING_REQUIRED":
                    raise
                source_rows = []
                source_readiness = "not_configured"
            else:
                source_readiness = (
                    "ready" if any(row["indexed"] for row in source_rows)
                    else "processing" if any(row["status"] == "processing" for row in source_rows)
                    else "failed" if any(row["status"] == "failed" for row in source_rows)
                    else "missing"
                )
            job_statuses: dict[str, str] = {}
            generation_latest: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
            for generation in GenerationStore(
                project.output_dir / "dashboard-generation.sqlite", create=False
            ).list(path.stem, limit=50):
                for result in generation["results"]:
                    generation_latest.setdefault(result["episode"], (generation, result))
            db_path = project.output_dir / "autopilot.db"
            if db_path.is_file():
                with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                    job_rows = db.execute(
                        """SELECT episode,status FROM jobs JOIN runs USING(run_id)
                           WHERE series=? ORDER BY created_utc""",
                        (series.path.relative_to(project.root).as_posix(),),
                    ).fetchall()
                job_statuses = {episode: status for episode, status in job_rows}
        except (OSError, ConfigError, ValueError, KeyError, TypeError):
            skipped += 1
            continue
        for ep in episodes:
            saved = ep.data["hashes"].get("lesson")
            language = series.language
            drift = None
            lesson_exists = False
            template_exists = False
            draft = False
            lesson_error = False
            if ep.id in topics:
                lesson_path = series.lesson_path(ep.id)
                lesson_exists = lesson_path.is_file()
                template_exists = (series.subject_dir / "templates" / f"{ep.id}.json").is_file()
            if ep.id in topics and not ep.imported:
                try:
                    lesson = Lesson.load(series.lesson_path(ep.id))
                    language = lesson.language
                    meta = lesson.data.get("meta", {})
                    draft = isinstance(meta, dict) and meta.get("status") == "draft"
                    if saved:
                        drift = lesson.sha256() != saved
                except (ValueError, OSError, KeyError, TypeError):
                    lesson_error = True
            playable, poster = media_info(series, ep.id, ep.state)
            job_status = job_statuses.get(ep.id)
            generation, generation_result = generation_latest.get(ep.id, ({}, {}))
            provenance = validated_render_provenance(ep.data.get("render_provenance"))
            preview_only = bool(provenance and provenance["preview_only"])
            provenance_error = (
                not ep.imported and ep.state in {"qa_passed", "approved"} and provenance is None
            )
            generation_active = generation.get("status") in {"queued", "running"} and (
                generation_result.get("status") in {"queued", "running"}
            )
            derived = derive_status(
                ep.state,
                has_lesson=lesson_exists,
                source_readiness=source_readiness,
                source_required=bool(series.data.get("sources")) and not template_exists,
                active_job=(
                    "generation" if generation_active else
                    "workflow" if job_status and job_status not in {
                        "failed", "ready_for_review", "skipped"
                    } else None
                ),
                open_review=bool(ep.open_review_items()),
                drift=drift,
                draft=draft,
                plan_ready=generation_result.get("status") == "plan_ready",
                preview_only=preview_only,
                error=(
                    lesson_error or job_status == "failed" or generation_result.get("status") == "failed"
                    or (provenance_error and ep.state == "approved")
                ),
                # An older render with no voice record is not a failure; it needs a real-voice render.
                voice_unrecorded=provenance_error,
                upload_unfinished=ep.state == "approved" and bool(ep.data.get("upload")),
            )
            rows.append(dict(preview=playable, poster=poster, series=path.stem, id=ep.id, topic=topics.get(ep.id) or ep.id,
                             language=language, state=ep.state, open_review=len(ep.open_review_items()),
                             hash=saved, drift=drift, job_id=generation.get("id"), **derived))
    return {"episodes": rows, "skipped_series": skipped}


def snapshot(project: Project, run_id: str, now: float) -> dict:
    path = project.output_dir / "autopilot.db"
    if not path.is_file():
        return {"state": "empty", "jobs": []}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        run = db.execute(
            "SELECT run_id,series,created_utc,pause_requested FROM runs WHERE run_id=?", (run_id,)
        ).fetchone()
        if run is None:
            return {"state": "empty", "jobs": []}
        columns = """j.episode,j.stage,j.status,j.attempt,j.updated_utc,j.provider,
                     j.error_code,j.next_utc,l.expires_utc"""
        jobs = db.execute(
            f"""SELECT {columns} FROM jobs j LEFT JOIN leases l ON l.thread_id=j.thread_id
                 WHERE j.run_id=? ORDER BY j.position""", (run_id,)
        ).fetchall()
    try:
        series = project.series(run["series"])
    except (ConfigError, OSError, ValueError):
        series = None
    result = []
    for job in jobs:
        row = dict(job)
        expires = row.pop("expires_utc")
        row["stage"] = safe(row["stage"], STAGES)
        row["status"] = safe(row["status"], STATUSES)
        row["worker_stale"] = row["status"] == "running" and (expires is None or expires <= now)
        row["provider"] = safe(row["provider"], PROVIDERS) if row["provider"] else None
        row["error_code"] = safe_code(row["error_code"]) if row["error_code"] else None
        row["message"] = workflow_reason(row["error_code"], row["episode"], series) if row["error_code"] else None
        result.append(row)
    return {
        "state": "paused" if run["pause_requested"] else "available",
        "run_id": run_id, "jobs": result,
        "last_update": max((row["updated_utc"] or run["created_utc"] for row in result), default=run["created_utc"]),
        "provider_availability": {"template": "local", "silent": "local", "external": "not checked"},
    }


def preview(project: Project, run_id: str, episode: str, asset: str, now: float) -> tuple[str, bytes]:
    if not IDENT.fullmatch(episode) or asset not in ASSETS or episode not in {
        row["episode"] for row in snapshot(project, run_id, now)["jobs"]
    }:
        raise FileNotFoundError
    db_path = project.output_dir / "autopilot.db"
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        run = db.execute("SELECT series FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if run is None:
        raise FileNotFoundError
    root = project.root.resolve()
    series_path = (root / run[0]).resolve()
    if not series_path.is_relative_to(root):
        raise FileNotFoundError
    series = project.series(str(series_path))
    if not IDENT.fullmatch(series.name):
        raise FileNotFoundError
    folder = project.output_dir / series.name / episode
    file = folder / ("autopilot-review.json" if asset == "review" else asset)
    if file.resolve() != file.absolute() or not file.is_file():
        raise FileNotFoundError
    limit = 128 * 1024 if asset == "review" else 8 * 1024 * 1024
    with file.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise FileNotFoundError
    if asset == "review":
        packet = json.loads(data)
        summary = {"review_items": len(packet.get("needs_review", [])), "qa_warnings": len(packet.get("warnings", []))}
        return "application/json", json.dumps(summary).encode()
    if asset.endswith(".png") and data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", data
    if asset.endswith(".jpg") and data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", data
    raise FileNotFoundError


def production(project: Project, run_id: str, day: date, zone: ZoneInfo) -> dict:
    start = datetime.combine(day, time.min, zone).timestamp()
    end = datetime.combine(day + timedelta(days=1), time.min, zone).timestamp()
    path = project.output_dir / "autopilot.db"
    totals: dict[str, set[str]] = {key: set() for key in ("ready_for_review", "needs_input", "failed", "retry_scheduled")}
    elapsed = None
    if path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            db.execute("BEGIN")
            for kind, raw in db.execute(
                "SELECT type,safe_payload FROM events WHERE run_id=? AND created_utc>=? AND created_utc<?",
                (run_id, start, end),
            ):
                episode = json.loads(raw).get("episode")
                if kind in totals and episode:
                    totals[kind].add(episode)
            row = db.execute("SELECT min(created_utc),max(created_utc) FROM events WHERE run_id=?", (run_id,)).fetchone()
            if row[0] is not None and row[0] != row[1]:
                elapsed = round(row[1] - row[0], 2)
    return {**{key: len(values) for key, values in totals.items()},
            "elapsed_seconds": elapsed, "provider_usage": None}


def event_snapshot(project: Project, run_id: str, limit: int = 50) -> dict:
    """Return bounded, sanitized workflow events. Never return raw payloads."""
    if not IDENT.fullmatch(run_id) or not 1 <= limit <= 200:
        return {"events": [], "message": "Invalid run or limit"}
    path = project.output_dir / "autopilot.db"
    if not path.is_file():
        return {"events": [], "message": "No workflow database"}
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            rows = db.execute(
                """SELECT type,safe_payload,created_utc FROM events
                   WHERE run_id=? ORDER BY created_utc DESC LIMIT ?""",
                (run_id, limit),
            ).fetchall()
    except sqlite3.Error:
        return {"events": [], "message": "Workflow events unavailable"}
    events = []
    for kind, raw, stamp in rows:
        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(payload, dict):
            continue
        episode = payload.get("episode")
        if not isinstance(episode, str) or not IDENT.fullmatch(episode):
            episode = None
        code = payload.get("code")
        if not isinstance(code, str) or len(code) > 80:
            code = None
        stage = payload.get("stage")
        if not isinstance(stage, str) or len(stage) > 40:
            stage = None
        events.append({
            "type": kind if kind in {"batch_started", "batch_summary", "stage_completed", "progress",
                                      "retry_scheduled", "ready_for_review", "needs_input", "failed",
                                      "provider_changed", "skipped"} else "progress",
            "at": datetime.fromtimestamp(stamp, UTC).isoformat().replace("+00:00", "Z"),
            "episode": episode,
            "stage": stage,
            "code": code,
        })
    return {"events": list(reversed(events)), "message": ""}


# One row per lesson on the Planner's batch view. Older attempts of the same lesson go under History.
BATCH_GROUPS = {
    "queued": "working", "running": "working", "retry_wait": "working", "paused": "paused",
    "needs_input": "needs_you", "failed": "failed", "ready_for_review": "ready", "skipped": "unchanged",
}


def _iso(stamp: Any) -> str | None:
    try:
        return datetime.fromtimestamp(float(stamp), UTC).isoformat().replace("+00:00", "Z")
    except (OverflowError, OSError, TypeError, ValueError):
        return None


def run_series_key(project: Project, run_id: str) -> str | None:
    """The Planner series key of a batch, or None. Read-only."""
    path = project.output_dir / "autopilot.db"
    if not IDENT.fullmatch(run_id) or not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            row = db.execute("SELECT series FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            return None
        series = project.series(row[0])
    except (sqlite3.Error, OSError, ConfigError, ValueError):
        return None
    return series.name if IDENT.fullmatch(series.name) else None


def batch_status(statuses: set[str], paused: bool) -> str:
    """Use the same run classification for the index and the individual snapshot."""
    stopped = {"needs_input", "failed"}
    if statuses and statuses <= stopped | {"ready_for_review", "skipped"}:
        if statuses <= stopped:
            return "failed"
        return "partial" if statuses & stopped else "completed"
    if "running" in statuses:
        return "running"
    return "paused" if paused or "paused" in statuses else "queued"


def batch_view(project: Project, run_id: str, now: float) -> dict[str, Any] | None:
    """Live tracking of one batch for the Planner. None when the batch does not exist. Read-only."""
    from vlp.dashboard.inputs import resume_selection

    if not IDENT.fullmatch(run_id):
        return None
    data = snapshot(project, run_id, now)
    if not data.get("run_id"):
        return None
    db_path = project.output_dir / "autopilot.db"
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        run = db.execute("SELECT series,created_utc,tts FROM runs WHERE run_id=?", (run_id,)).fetchone()
        episodes = [row["episode"] for row in data["jobs"]]
        marks = ",".join("?" * len(episodes))
        older = db.execute(
            f"""SELECT j.run_id,j.episode,j.stage,j.status,j.error_code,j.updated_utc,r.created_utc,r.tts
                FROM jobs j JOIN runs r USING(run_id)
                WHERE r.series=? AND j.run_id<>? AND j.episode IN ({marks})
                ORDER BY COALESCE(j.updated_utc,r.created_utc) DESC LIMIT 500""",
            (run["series"], run_id, *episodes),
        ).fetchall() if episodes else []
        raw_jobs = db.execute(
            "SELECT episode,status,error_code,updated_utc FROM jobs WHERE run_id=?", (run_id,)
        ).fetchall()
    series: Series | None
    try:
        series = project.series(run["series"])
    except (ConfigError, OSError, ValueError):
        series = None
    if series is not None and not IDENT.fullmatch(series.name):
        series = None
    topics: dict[str, str] = {}
    states: dict[str, Any] = {}
    if series is not None:
        topics = {str(item.get("id")): str(item.get("topic") or "") for item in series.data.get("episodes", [])}
        try:
            with StateStore(series.out_dir).open(read_only=True) as store:
                states = {ep.id: ep for ep in store.all()}
        except (OSError, ValueError, KeyError):
            states = {}
    _, left_waiting = resume_selection(series, [dict(row) for row in raw_jobs])
    history: dict[str, list[dict[str, Any]]] = {}
    for row in older:
        items = history.setdefault(row["episode"], [])
        if len(items) >= 5:
            continue
        code = safe_code(row["error_code"]) if row["error_code"] else None
        items.append({
            "run_id": row["run_id"], "stage": safe(row["stage"], STAGES), "status": safe(row["status"], STATUSES),
            "message": workflow_reason(code, row["episode"], series) if code else None,
            "updated_utc": _iso(row["updated_utc"] or row["created_utc"]),
            "preview_only": row["tts"] == "silent",
        })
    counts = {"total": 0, "working": 0, "paused": 0, "needs_you": 0, "failed": 0, "ready": 0, "unchanged": 0}
    lessons = []
    for job in data["jobs"]:
        episode = job["episode"]
        status = job["status"]
        group = BATCH_GROUPS.get(status, "working")
        counts["total"] += 1
        counts[group] += 1
        ep = states.get(episode)
        playable = False
        if series is not None and ep is not None and IDENT.fullmatch(episode):
            # Only a video that was actually rendered gets a preview link.
            playable, _ = media_info(series, episode, ep.state)
        lessons.append({
            "episode": episode, "topic": topics.get(episode) or episode, "stage": job["stage"], "status": status,
            "group": group, "attempt": job["attempt"], "worker_stale": job["worker_stale"],
            "message": job["message"], "updated_utc": _iso(job["updated_utc"] or run["created_utc"]),
            "preview": playable, "left_waiting": episode in left_waiting,
            "history": history.get(episode, []),
        })
    statuses = {lesson["status"] for lesson in lessons}
    state = batch_status(statuses, data["state"] == "paused")
    return {
        "run_id": run_id, "series": series.name if series is not None else None,
        "status": state, "paused": data["state"] == "paused", "voice": run["tts"] or "unknown",
        "preview_only": run["tts"] == "silent", "created_utc": _iso(run["created_utc"]),
        "updated_utc": _iso(data["last_update"]), "counts": counts, "lessons": lessons,
        "can_pause": bool(statuses & {"queued", "running", "retry_wait"}) and data["state"] != "paused",
        "can_resume": bool(statuses & {"paused", "retry_wait"}) or any(
            lesson["status"] == "needs_input" and not lesson["left_waiting"] for lesson in lessons
        ) or any(
            # A "running" lesson whose worker lease expired can be picked up again by Resume.
            lesson["status"] == "running" and lesson["worker_stale"] for lesson in lessons
        ),
        "active": bool(statuses & {"queued", "running", "retry_wait"}),
    }
