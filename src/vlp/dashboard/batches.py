"""Read-only production history. Never initialize a store or scan rendered files."""

import re
import sqlite3
from contextlib import closing
from datetime import date, datetime
from itertools import groupby
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from vlp.config import ConfigError, Project
from vlp.dashboard.planner import PageError, _series_hierarchy
from vlp.dashboard.snapshot import IDENT, _iso, batch_status

STATUSES = ("queued", "running", "paused", "partial", "failed", "completed")
FACETS = ("exam", "series", "paper")


def _filters(query: dict[str, list[str]]) -> dict[str, str]:
    allowed = {"page", "size", "search", "status", "from", "to", *FACETS}
    if query.keys() - allowed or any(len(v) != 1 or len(v[0]) > 200 for v in query.values()):
        raise PageError("Invalid or duplicate history filter.")
    fields = {"page": "0", "size": "10", **{k: v[0].strip() for k, v in query.items()}}
    if not re.fullmatch(r"[0-9]{1,9}", fields["page"]) or fields["size"] not in ("10", "25", "50"):
        raise PageError("Use a non-negative page and a size of 10, 25 or 50.")
    if fields.get("status") and fields["status"] not in STATUSES:
        raise PageError("Unknown batch status.")
    for key in ("from", "to"):
        if fields.get(key):
            try:
                if date.fromisoformat(fields[key]).isoformat() != fields[key]:
                    raise ValueError
            except ValueError as exc:
                raise PageError("Use dates in YYYY-MM-DD format.") from exc
    if fields.get("from") and fields.get("to") and fields["from"] > fields["to"]:
        raise PageError("Start date must be on or before end date.")
    return fields


def _metadata(project: Project, reference: str) -> dict[str, str]:
    # Only consult the current series directory. Never disclose stored filesystem paths.
    key = Path(reference).stem
    if not IDENT.fullmatch(key):
        return {"series": "", "title": "Series unavailable", "exam": "", "paper": "", "subject": ""}
    data = None
    path = project.root / "content" / "series" / f"{key}.yaml"
    try:
        if reference in (key, f"content/series/{key}.yaml") and (
            path.resolve(strict=True) == project.root.resolve() / "content" / "series" / path.name
        ):
            data = project.series(key).data
    except (ConfigError, OSError, ValueError):
        pass
    info = _series_hierarchy(key, data)
    return {"series": key, **{name: info[name] for name in ("title", "exam", "paper", "subject")}}


def batch_history(project: Project, query: dict[str, list[str]]) -> dict[str, Any]:
    fields = _filters(query)
    size = int(fields["size"])
    term = fields.get("search", "").casefold()
    options: dict[str, set[str]] = {key: set() for key in FACETS}
    metadata: dict[str, dict[str, str]] = {}
    matches: list[dict[str, Any]] = []
    path = project.output_dir / "autopilot.db"
    if path.is_file():
        # One row per status per run, in a single consistent read. Release the database
        # before looking up current labels, once per distinct series.
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            db.row_factory = sqlite3.Row
            records = db.execute("""
                SELECT r.run_id, r.series, r.created_utc, r.tts, r.pause_requested,
                       j.status, COUNT(*) AS n
                FROM runs r JOIN jobs j USING(run_id)
                GROUP BY r.run_id, j.status
                ORDER BY r.created_utc DESC, r.run_id DESC
            """).fetchall()
        zone = ZoneInfo("Asia/Kolkata")

        for run, group in groupby(records, key=lambda item: item["run_id"]):
            row = next(group)
            if not IDENT.fullmatch(run):
                continue
            ref = row["series"]
            if ref not in metadata:
                metadata[ref] = _metadata(project, ref)
            info = metadata[ref]
            for key in FACETS:
                if info[key]:
                    options[key].add(info[key])
            if any(fields.get(key) and fields[key] != info[key] for key in FACETS):
                continue
            if term and not any(term in value.casefold() for value in (run, info["series"], info["title"])):
                continue
            day = datetime.fromtimestamp(row["created_utc"], zone).date().isoformat()
            if day < fields.get("from", "") or (fields.get("to") and day > fields["to"]):
                continue
            counts = {item["status"]: item["n"] for item in (row, *group)}
            status = batch_status(set(counts), bool(row["pause_requested"]))
            if fields.get("status") and status != fields["status"]:
                continue
            matches.append({
                **info, "run_id": run, "status": status, "created_utc": _iso(row["created_utc"]),
                "voice": row["tts"], "counts": {
                    "total": sum(counts.values()), "working": counts.get("running", 0),
                    "waiting": sum(counts.get(s, 0) for s in ("queued", "paused", "retry_wait")),
                    "ready": counts.get("ready_for_review", 0), "failed": counts.get("failed", 0),
                    "needs_you": counts.get("needs_input", 0), "done": counts.get("skipped", 0),
                },
            })
    pages = (len(matches) + size - 1) // size
    page = min(int(fields["page"]), max(0, pages - 1))
    return {
        "rows": matches[page * size:(page + 1) * size], "page": page, "size": size,
        "totalElements": len(matches), "totalPages": pages, "statuses": STATUSES,
        "options": {key: sorted(values) for key, values in options.items()},
    }
