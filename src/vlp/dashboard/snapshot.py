"""Read the local workflow without initializing or modifying the database."""

import json
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, time, timedelta
from importlib.util import find_spec
from zoneinfo import ZoneInfo

from vlp.config import ConfigError, Project, font_path
from vlp.dashboard.artifacts import upload_rows
from vlp.dashboard.media import IDENT as IDENT
from vlp.dashboard.media import media_info
from vlp.lesson import Lesson
from vlp.manifest import StateStore
from vlp.notifications.events import PROVIDERS, STAGES, STATUSES, safe, safe_code
from vlp.upload import Quota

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
    checks.append(dict(name="Channel", status=channel, note="Validate config/channel.yaml with vlp doctor."))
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
        except (OSError, ConfigError, ValueError, KeyError, TypeError):
            skipped += 1
            continue
        for ep in episodes:
            saved = ep.data["hashes"].get("lesson")
            language = series.language
            drift = None
            if ep.id in topics and not ep.imported:
                try:
                    lesson = Lesson.load(series.lesson_path(ep.id))
                    language = lesson.language
                    if saved:
                        drift = lesson.sha256() != saved
                except (ValueError, OSError, KeyError, TypeError):
                    pass  # Unavailable inputs cannot establish a hash match.
            playable, poster = media_info(series, ep.id, ep.state)
            rows.append(dict(preview=playable, poster=poster, series=path.stem, id=ep.id, topic=topics.get(ep.id) or ep.id,
                             language=language, state=ep.state, open_review=len(ep.open_review_items()),
                             hash=saved, drift=drift))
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
    result = []
    for job in jobs:
        row = dict(job)
        expires = row.pop("expires_utc")
        row["stage"] = safe(row["stage"], STAGES)
        row["status"] = safe(row["status"], STATUSES)
        row["worker_stale"] = row["status"] == "running" and (expires is None or expires <= now)
        row["provider"] = safe(row["provider"], PROVIDERS) if row["provider"] else None
        row["error_code"] = safe_code(row["error_code"]) if row["error_code"] else None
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
