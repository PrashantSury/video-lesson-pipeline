"""Read-only production history. Never initialize a store or scan rendered files."""

import re
import sqlite3
from contextlib import closing
from datetime import date, datetime
from itertools import groupby
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from vlp.config import ConfigError, Project, Series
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

def _bulk_prep_path(project: Project, series_key: str) -> Path:
    return project.output_dir / "bulk_prep" / f"{series_key}.json"


def load_bulk_prep_status(project: Project, series_key: str) -> dict[str, Any]:
    """Return the latest recorded bulk preparation summary for one series (read-only)."""
    from vlp.dashboard.prep_workspace import PrepWorkspaceError, human_gate_flags

    key = series_key.strip()
    if not key or not IDENT.fullmatch(key):
        raise PrepWorkspaceError("Choose a valid series.", status=400)
    try:
        series = project.series(key)
    except (ConfigError, OSError, ValueError) as exc:
        raise PrepWorkspaceError(f"Series '{key}' was not found.", status=404) from exc

    path = _bulk_prep_path(project, key)
    if path.is_file() and not path.is_symlink():
        try:
            import json

            saved = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                saved.setdefault("auto_render_triggered", False)
                saved.update(human_gate_flags())
                return saved
        except (OSError, ValueError):
            pass

    raw_eps = series.data.get("episodes")
    total = len(raw_eps) if isinstance(raw_eps, list) else 0
    return {
        "series": key,
        "status": "not_started",
        "total_objectives": total,
        "prepared": 0,
        "needs_review": 0,
        "missing_sources": 0,
        "missing_explanations": 0,
        "conflicting_keys": 0,
        "render_ready": 0,
        "failed": 0,
        "items": [],
        "blocked_objectives": [],
        "progress": {"completed": 0, "total": total, "percent": 0},
        "auto_render_triggered": False,
        **human_gate_flags(),
    }


def _lesson_prep_bulk_detail_counts(series: Series, raw: dict[str, Any]) -> dict[str, int]:
    """Derive Dashboard bulk counters that vlp.lesson_prep reports per objective, not in counts."""
    import json

    from vlp.lessons import lesson_prep

    missing_sources = 0
    missing_explanations = 0
    conflicting_keys = 0
    objectives = raw.get("objectives")
    for item in objectives if isinstance(objectives, list) else []:
        if not isinstance(item, dict) or item.get("error"):
            continue
        ep_id = str(item.get("episode_id") or "")
        path = lesson_prep.prepared_objective_path(series, ep_id)
        if not ep_id or not path.is_file():
            continue
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict):
            continue
        if rec.get("mandatory_missing_sources"):
            missing_sources += 1
        statuses = rec.get("field_statuses")
        statuses = statuses if isinstance(statuses, dict) else {}
        if any(str(k).endswith(".explanation") and v == "MISSING" for k, v in statuses.items()):
            missing_explanations += 1
        if any(v == "CONFLICTING" for v in statuses.values()):
            conflicting_keys += 1
    return {
        "missing_sources": missing_sources,
        "missing_explanations": missing_explanations,
        "conflicting_keys": conflicting_keys,
    }


def _normalize_bulk_result(
    series_key: str,
    raw: dict[str, Any],
    *,
    force: bool,
    resume: bool,
    backend_mode: str,
) -> dict[str, Any]:
    from datetime import UTC, datetime

    from vlp.dashboard.prep_workspace import human_gate_flags

    items_raw = raw.get("items")
    if not isinstance(items_raw, list) and isinstance(raw.get("objectives"), list):
        # vlp.lesson_prep.prepare_series_bulk returns {"counts": {...}, "objectives": [...]}.
        items_raw = raw.get("objectives")
    items: list[dict[str, Any]] = [
        dict(item) for item in items_raw if isinstance(item, dict)
    ] if isinstance(items_raw, list) else []
    for item in items:
        if not item.get("objective_id") and item.get("syllabus_objective_id"):
            item["objective_id"] = str(item["syllabus_objective_id"])
        if not item.get("status"):
            item["status"] = (
                "failed"
                if item.get("error")
                else ("render_ready" if item.get("render_eligible") else str(item.get("review_status") or "needs_review"))
            )
        if "missing_count" not in item and "blocking_count" in item:
            item["missing_count"] = int(item.get("blocking_count") or 0)
    blocked_objectives: list[dict[str, Any]] = []
    for item in items:
        item.setdefault("auto_render_triggered", False)
        if not item.get("render_eligible", False):
            blocked_objectives.append(
                {
                    "episode_id": str(item.get("episode_id") or ""),
                    "objective_id": str(item.get("objective_id") or ""),
                    "status": str(item.get("status") or item.get("review_status") or "blocked"),
                    "reason": str(item.get("error") or item.get("reason") or "Missing or unverified content"),
                }
            )

    raw_counts = raw.get("counts")
    counts: dict[str, Any] = raw_counts if isinstance(raw_counts, dict) else {}
    failed = int(raw.get("failed", counts.get("failed", 0)))
    total = int(raw.get("total_objectives", counts.get("total", len(items))))
    prepared = int(raw.get("prepared", max(0, len(items) - failed) if counts else 0))
    completed = min(total, prepared + failed) if total else 0
    percent = round((completed / total) * 100) if total > 0 else 100

    return {
        "series": series_key,
        "status": "completed_with_errors" if failed > 0 else "completed",
        "updated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "force": force,
        "resume": resume,
        "backend_mode": backend_mode,
        "total_objectives": total,
        "prepared": prepared,
        "needs_review": int(
            raw.get(
                "needs_review",
                sum(1 for i in items if not i.get("render_eligible") and not i.get("error")) if counts else 0,
            )
        ),
        "missing_sources": int(raw.get("missing_sources", 0)),
        "missing_explanations": int(raw.get("missing_explanations", 0)),
        "conflicting_keys": int(raw.get("conflicting_keys", 0)),
        "render_ready": int(raw.get("render_ready", counts.get("render_ready", 0))),
        "failed": failed,
        "items": items,
        "blocked_objectives": blocked_objectives,
        "progress": {"completed": completed, "total": total, "percent": percent},
        "auto_render_triggered": False,
        **human_gate_flags(),
    }


def prepare_series_batch(
    project: Project,
    series_key: str,
    *,
    force: bool = False,
    resume: bool = True,
    max_retries: int = 1,
) -> dict[str, Any]:
    """Run bulk lesson preparation for a series with resume, retry, and error isolation.

    Delegates directly to vlp.lesson_prep.prepare_series_bulk when available, or runs a
    deterministic per-objective fallback. Never auto-renders blocked objectives.
    """
    from vlp.dashboard.prep_workspace import (
        PrepWorkspaceError,
        _atomic_write_json,
        _fallback_load_or_prepare,
        _fallback_state_path,
        _load_json_dict,
        resolve_lesson_prep_backend,
    )

    key = series_key.strip()
    if not key or not IDENT.fullmatch(key):
        raise PrepWorkspaceError("Choose a valid series.", status=400)
    try:
        series = project.series(key)
    except (ConfigError, OSError, ValueError) as exc:
        raise PrepWorkspaceError(f"Series '{key}' was not found.", status=404) from exc

    backend = resolve_lesson_prep_backend()
    if backend is not None:
        raw = dict(backend.prepare_series_bulk(series, force=force, resume=resume))
        if isinstance(raw.get("counts"), dict) and "missing_sources" not in raw:
            raw.update(_lesson_prep_bulk_detail_counts(series, raw))
        summary = _normalize_bulk_result(
            key, dict(raw), force=force, resume=resume, backend_mode="lesson_prep"
        )
        _atomic_write_json(_bulk_prep_path(project, key), summary)
        return summary

    raw_episodes = series.data.get("episodes")
    episodes = [ep for ep in raw_episodes if isinstance(ep, dict)] if isinstance(raw_episodes, list) else []
    items: list[dict[str, Any]] = []
    prepared = 0
    needs_review = 0
    missing_sources = 0
    missing_explanations = 0
    conflicting_keys = 0
    render_ready = 0
    failed = 0

    attempts_limit = max(1, int(max_retries) + 1)
    for ep in episodes:
        ep_id = str(ep.get("id") or "").strip()
        if not ep_id:
            continue
        state = _load_json_dict(_fallback_state_path(series, ep_id))
        already_prepared = bool(state.get("prepared_at_utc"))
        skipped_by_resume = bool(resume and not force and already_prepared)

        result: dict[str, Any] | None = None
        last_error: str | None = None
        for _attempt in range(attempts_limit):
            try:
                result = _fallback_load_or_prepare(
                    series, ep_id, force=force, mark_prepared=not skipped_by_resume
                )
                last_error = None
                break
            except Exception as exc:
                last_error = str(exc) or exc.__class__.__name__

        if result is None:
            failed += 1
            items.append(
                {
                    "episode_id": ep_id,
                    "objective_id": str(ep.get("syllabus_subtopic_id") or ep_id),
                    "status": "failed",
                    "render_eligible": False,
                    "missing_count": 0,
                    "skipped_by_resume": False,
                    "error": last_error or "Preparation failed",
                    "auto_render_triggered": False,
                }
            )
            continue

        prepared += 1
        statuses = result.get("field_statuses") or {}
        missing_report = result.get("missing_report") or []
        sources = result.get("sources") or []
        eligible = bool(result.get("render_eligible", False))
        if eligible:
            render_ready += 1
        else:
            needs_review += 1
        if any(isinstance(s, dict) and s.get("status") == "MISSING" for s in sources):
            missing_sources += 1
        if any(
            k.endswith(".explanation") and v == "MISSING" for k, v in statuses.items()
        ):
            missing_explanations += 1
        if any(v == "CONFLICTING" for v in statuses.values()):
            conflicting_keys += 1

        items.append(
            {
                "episode_id": ep_id,
                "objective_id": str(result.get("objective_id") or ep_id),
                "status": "render_ready" if eligible else str(result.get("review_status") or "needs_review"),
                "render_eligible": eligible,
                "missing_count": len(missing_report),
                "skipped_by_resume": skipped_by_resume,
                "error": None,
                "auto_render_triggered": False,
            }
        )

    raw_summary: dict[str, Any] = {
        "total_objectives": len(items),
        "prepared": prepared,
        "needs_review": needs_review,
        "missing_sources": missing_sources,
        "missing_explanations": missing_explanations,
        "conflicting_keys": conflicting_keys,
        "render_ready": render_ready,
        "failed": failed,
        "items": items,
    }
    summary = _normalize_bulk_result(
        key, raw_summary, force=force, resume=resume, backend_mode="fallback"
    )
    _atomic_write_json(_bulk_prep_path(project, key), summary)
    return summary


def bulk_draft_missing_explanations(
    project: Project,
    series_key: str,
    *,
    provider: str = "ollama",
    model: str | None = None,
    consent: bool = False,
) -> dict[str, Any]:
    """Opt-in bulk drafting of EMPTY/MISSING explanations across every objective in a series.

    Reuses ``fill_missing_explanations_with_ollama`` / ``fill_missing_explanations_with_cloud``.
    - Requires explicit consent=True for cloud providers.
    - Respects daily free-tier quota caps: stops cleanly and marks remaining objectives
      ``deferred_quota`` without ever switching to a paid model.
    - Never overwrites teacher-written text, never fabricates MCQs/answers, never auto-renders.
    - Marks every drafted field ``NEEDS_REVIEW``.
    """
    from vlp.ai import ai_enhancer
    from vlp.dashboard.prep_workspace import (
        PrepWorkspaceError,
        _video_revision_status,
        fill_missing_explanations_with_cloud,
        fill_missing_explanations_with_ollama,
    )

    prov = provider.strip().lower() or "ollama"
    if prov not in {"ollama", "gemini", "groq", "openrouter"}:
        raise PrepWorkspaceError(f"Unsupported AI provider '{prov}'.", status=400)
    if prov != "ollama" and not consent:
        raise PrepWorkspaceError(
            "Explicit user consent is required before sending series prompts to a cloud AI provider.",
            status=400,
        )
    key = series_key.strip()
    if not key or not IDENT.fullmatch(key):
        raise PrepWorkspaceError("Choose a valid series.", status=400)
    try:
        series = project.series(key)
    except (ConfigError, OSError, ValueError) as exc:
        raise PrepWorkspaceError(f"Series '{key}' was not found.", status=404) from exc

    raw_episodes = series.data.get("episodes")
    episodes = [ep for ep in raw_episodes if isinstance(ep, dict)] if isinstance(raw_episodes, list) else []
    cache_dir = project.output_dir / ".cache" / "ai-enhancer"

    items: list[dict[str, Any]] = []
    drafted_objectives = 0
    total_filled_fields = 0
    up_to_date = 0
    skipped_protected = 0
    deferred_quota = 0
    failed = 0
    quota_exhausted = False

    for ep in episodes:
        ep_id = str(ep.get("id") or "").strip()
        if not ep_id:
            continue
        obj_id = str(ep.get("syllabus_subtopic_id") or ep_id)
        video_status = _video_revision_status(series, ep_id)
        if video_status.get("protected"):
            skipped_protected += 1
            items.append({
                "episode_id": ep_id,
                "objective_id": obj_id,
                "status": "skipped_protected",
                "filled_count": 0,
                "filled_fields": [],
                "error": None,
            })
            continue
        if quota_exhausted:
            deferred_quota += 1
            items.append({
                "episode_id": ep_id,
                "objective_id": obj_id,
                "status": "deferred_quota",
                "filled_count": 0,
                "filled_fields": [],
                "error": "Daily free-tier quota cap reached.",
            })
            continue
        qstat = ai_enhancer.read_quota_status(cache_dir).get("providers", {}).get(prov, {})
        if qstat.get("exhausted"):
            quota_exhausted = True
            deferred_quota += 1
            items.append({
                "episode_id": ep_id,
                "objective_id": obj_id,
                "status": "deferred_quota",
                "filled_count": 0,
                "filled_fields": [],
                "error": "Daily free-tier quota cap reached.",
            })
            continue
        try:
            if prov == "ollama":
                res = fill_missing_explanations_with_ollama(project, key, ep_id, model=model)
            else:
                res = fill_missing_explanations_with_cloud(
                    project, key, ep_id, provider=prov, model=model, consent=True
                )
        except PrepWorkspaceError as exc:
            msg = exc.message or "Drafting failed."
            if "quota" in msg.lower():
                quota_exhausted = True
                deferred_quota += 1
                items.append({
                    "episode_id": ep_id,
                    "objective_id": obj_id,
                    "status": "deferred_quota",
                    "filled_count": 0,
                    "filled_fields": [],
                    "error": msg,
                })
            else:
                failed += 1
                items.append({
                    "episode_id": ep_id,
                    "objective_id": obj_id,
                    "status": "error",
                    "filled_count": 0,
                    "filled_fields": [],
                    "error": msg,
                })
            continue
        except Exception as exc:
            failed += 1
            items.append({
                "episode_id": ep_id,
                "objective_id": obj_id,
                "status": "error",
                "filled_count": 0,
                "filled_fields": [],
                "error": str(exc) or exc.__class__.__name__,
            })
            continue

        filled = list(res.get("filled_fields") or [])
        if filled:
            drafted_objectives += 1
            total_filled_fields += len(filled)
            st = "drafted"
        else:
            up_to_date += 1
            st = "up_to_date"
        items.append({
            "episode_id": ep_id,
            "objective_id": obj_id,
            "status": st,
            "filled_count": len(filled),
            "filled_fields": filled,
            "error": None,
        })

    parts = [
        f"Drafted {total_filled_fields} field(s) across {drafted_objectives} objective(s)",
        f"{up_to_date} already complete",
    ]
    if skipped_protected:
        parts.append(f"{skipped_protected} approved/published skipped")
    if deferred_quota:
        parts.append(f"{deferred_quota} deferred (quota cap)")
    if failed:
        parts.append(f"{failed} failed")
    message = ", ".join(parts) + ". All drafts are marked 'Needs teacher review'."
    return {
        "ok": True,
        "series": key,
        "provider": prov,
        "total_objectives": len(items),
        "drafted_objectives": drafted_objectives,
        "total_filled_fields": total_filled_fields,
        "up_to_date": up_to_date,
        "skipped_protected": skipped_protected,
        "deferred_quota": deferred_quota,
        "failed": failed,
        "quota_exhausted": quota_exhausted,
        "items": items,
        "message": message,
    }
