"""Read the local workflow without initializing or modifying the database."""

import json
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from vlp.config import Project
from vlp.notifications.events import PROVIDERS, STAGES, STATUSES, safe, safe_code

IDENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}")
ASSETS = {"thumbnail.png", "thumbnail.jpg", "contact-sheet.png", "review"}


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
