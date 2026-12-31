"""Append only controlled fields inside the caller's workflow transaction."""

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from vlp.orchestrator.recovery import decide

STAGES = {"script", "review", "validate", "qa", "preview", "render", "reconcile", "stop"}
PROVIDERS = {"template", "manual", "silent", "edge", "google", "gemini", "grok", "ollama", "codex"}
EXTRA = {"PROTECTED", "RETRY_LIMIT", "CHECK_VIDEO", "MISSING_LESSON", "REIMPORT", "TTS_REQUIRED"}
STATUSES = {"queued", "running", "retry_wait", "paused", "needs_input", "failed", "ready_for_review", "skipped"}


def safe(value: str, allowed: set[str]) -> str:
    return value if value in allowed else "unknown"


def safe_code(code: str) -> str:
    return code if code in EXTRA else decide(code).code


def append(db: sqlite3.Connection, run: str, kind: str, now: float, seq: int = 0, job: sqlite3.Row | None = None) -> None:
    position = job["position"] + 1 if job else 0
    uid = f"{run}-{position}-{seq}-{kind}"
    event: dict[str, Any] = {
        "version": 1,
        "event_id": uid,
        "run_id": run,
        "series": "batch-" + run[:8],
        "sequence": seq,
        "type": kind,
        "at": datetime.fromtimestamp(now, UTC).isoformat().replace("+00:00", "Z"),
    }
    if job:
        event.update(episode=f"ep{position:03}", stage=safe(job["stage"], STAGES))
        code = job["error_code"]
        if code:
            event["code"] = safe_code(code)
        if job["provider"]:
            event["provider"] = safe(job["provider"], PROVIDERS)
    db.execute(
        """INSERT INTO events(event_id,run_id,type,safe_payload,created_utc)
                  VALUES(?,?,?,?,?) ON CONFLICT(event_id) DO NOTHING""",
        (uid, run, kind, json.dumps(event), now),
    )


def transition(db: sqlite3.Connection, thread: str, now: float, previous: str | None, fresh: bool) -> None:
    job = db.execute("SELECT * FROM jobs WHERE thread_id=?", (thread,)).fetchone()
    run, seq, status = job["run_id"], job["sequence"], job["status"]
    if status == "running" and job["provider"] and previous != job["provider"]:
        append(db, run, "provider_changed", now, seq, job)
    if status in ("needs_input", "failed") and not fresh:
        return
    if status in ("ready_for_review", "needs_input", "failed"):
        kind = status
    elif status == "retry_wait":
        kind = "retry_scheduled"
    elif status in ("queued", "paused") and not job["error_code"]:
        kind = "stage_completed"
    else:
        kind = "progress"
    append(db, run, kind, now, seq, job)
    if status in ("needs_input", "failed", "ready_for_review", "skipped"):
        batch = db.execute(
            """SELECT sum(sequence),sum(status IN ('queued','running','retry_wait','paused'))
                            FROM jobs WHERE run_id=?""",
            (run,),
        ).fetchone()
        if not batch[1]:
            append(db, run, "batch_summary", now, batch[0])
