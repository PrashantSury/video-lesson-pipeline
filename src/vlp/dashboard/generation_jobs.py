"""Persistent, bounded records for dashboard lesson-generation jobs."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ID = re.compile(r"[0-9a-f]{32}")
_PROVIDERS = {"manual", "template", "textbook"}
_ACTIONS = {"script", "plan-only", "use-plan", "rebuild"}
_TERMINAL = {"completed", "partial", "failed"}
_RESULT_STATUSES = {"queued", "running", "generated", "draft", "plan_ready", "failed", "skipped"}


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


class GenerationStore:
    def __init__(self, path: Path, *, create: bool = True):
        self.path = path
        if not create and not path.is_file():
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        if create:
            with closing(sqlite3.connect(path, timeout=2)) as db:
                db.execute("""
                    CREATE TABLE IF NOT EXISTS generation_jobs (
                        id TEXT PRIMARY KEY,
                        series TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        action TEXT NOT NULL,
                        episodes_json TEXT NOT NULL,
                        results_json TEXT NOT NULL,
                        status TEXT NOT NULL,
                        progress INTEGER NOT NULL DEFAULT 0,
                        error_code TEXT,
                        created_utc TEXT NOT NULL,
                        updated_utc TEXT NOT NULL
                    )
                """)
                db.execute(
                    "CREATE INDEX IF NOT EXISTS generation_jobs_lookup ON generation_jobs(series, created_utc)"
                )
                db.commit()

    def create(self, series: str, episodes: list[str], provider: str, action: str) -> dict[str, Any]:
        if (
            provider not in _PROVIDERS or action not in _ACTIONS
            or (action in {"plan-only", "use-plan"} and provider != "template")
            or (action == "rebuild" and provider != "textbook")
            or not 1 <= len(episodes) <= 32
            or any(not isinstance(episode, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", episode)
                   for episode in episodes)
            or len({episode.casefold() for episode in episodes}) != len(episodes)
        ):
            raise ValueError("invalid generation request")
        job_id = uuid.uuid4().hex
        now = _now()
        results = [{"episode": episode, "status": "queued", "error_code": None, "path": None, "message": None}
                   for episode in episodes]
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute(
                """INSERT INTO generation_jobs
                   (id,series,provider,action,episodes_json,results_json,status,progress,error_code,created_utc,updated_utc)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (job_id, series, provider, action, json.dumps(episodes), json.dumps(results),
                 "queued", 0, None, now, now),
            )
        return self.get(job_id) or {}

    def get(self, job_id: str) -> dict[str, Any] | None:
        if not _ID.fullmatch(job_id) or not self.path.is_file():
            return None
        with closing(sqlite3.connect(self.path, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM generation_jobs WHERE id=?", (job_id,)).fetchone()
        return self._decode(dict(row)) if row else None

    def list(self, series: str, limit: int = 10) -> list[dict[str, Any]]:
        if not 1 <= limit <= 100:
            raise ValueError("invalid generation job limit")
        if not self.path.is_file():
            return []
        with closing(sqlite3.connect(self.path, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT * FROM generation_jobs WHERE series=? ORDER BY created_utc DESC LIMIT ?",
                (series, limit),
            ).fetchall()
        return [self._decode(dict(row)) for row in rows]

    def update(
        self,
        job_id: str,
        *,
        status: str | None = None,
        progress: int | None = None,
        error_code: str | None = None,
        episode: str | None = None,
        result_status: str | None = None,
        result_error: str | None = None,
        result_path: str | None = None,
        result_message: str | None = None,
    ) -> None:
        if status is not None and status not in {"queued", "running", *_TERMINAL}:
            raise ValueError("invalid generation status")
        if progress is not None and not 0 <= progress <= 100:
            raise ValueError("invalid generation progress")
        if result_status is not None and result_status not in _RESULT_STATUSES:
            raise ValueError("invalid generation result status")
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            row = db.execute(
                "SELECT results_json FROM generation_jobs WHERE id=?", (job_id,)
            ).fetchone()
            if row is None:
                raise ValueError("unknown generation job")
            fields: dict[str, Any] = {"updated_utc": _now()}
            if status is not None:
                fields["status"] = status
            if progress is not None:
                fields["progress"] = progress
            if error_code is not None:
                fields["error_code"] = error_code
            if episode is not None and result_status is not None:
                results = json.loads(row[0])
                match = next((item for item in results if item["episode"] == episode), None)
                if match is None:
                    raise ValueError("episode is not part of generation job")
                match.update(status=result_status, error_code=result_error, path=result_path, message=result_message)
                fields["results_json"] = json.dumps(results, ensure_ascii=False)
            assignments = ",".join(f"{key}=?" for key in fields)
            db.execute(
                f"UPDATE generation_jobs SET {assignments} WHERE id=?",
                (*fields.values(), job_id),
            )

    @staticmethod
    def _decode(row: dict[str, Any]) -> dict[str, Any]:
        row["episodes"] = json.loads(row.pop("episodes_json"))
        row["results"] = json.loads(row.pop("results_json"))
        return row


def public_job(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "type": "generation",
        "series": row["series"],
        "provider": row["provider"],
        "action": row["action"],
        "status": row["status"],
        "stage": row["status"],
        "progress": row["progress"],
        "episodes": row["episodes"],
        "results": row["results"],
        "last_error": row["error_code"],
        "updated_utc": row["updated_utc"],
    }
