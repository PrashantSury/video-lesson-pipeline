"""Read recorded QA artifacts without invoking pipeline sync or changing state."""

import json
import math
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from vlp.config import Project, Series
from vlp.dashboard.media import IDENT, TYPES, asset_path, registered_episode
from vlp.dashboard.status import validated_render_provenance
from vlp.delivery.chunks import MANIFEST_VERSION
from vlp.manifest import EpisodeState, StateStore
from vlp.notifications.events import safe_code
from vlp.pipeline import Pipeline
from vlp.util import sha256_json


def _report(path: Path) -> tuple[dict[str, Any], int]:
    if path.resolve(strict=True) != path.absolute():
        raise ValueError
    with path.open("rb") as stream:
        data = stream.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError
    report = json.loads(data)
    if not isinstance(report, dict):
        raise ValueError
    return report, path.stat().st_mtime_ns


def _text(value: Any) -> str:
    if value is None or value == [] or value == {}:
        return ""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 500 else text[:500] + "…"


def qa_details(project: Project, key: str, episode: str) -> dict[str, Any] | None:
    entry = registered_episode(project, key, episode, "final.mp4")
    if not entry:
        return None
    video, ep = entry
    items = ep.open_review_items()
    result: dict[str, Any] = {
        "status": "missing", "checks": [], "warnings": [],
        "review": [_text(item.get("detail") or item.get("id")) for item in items],
        "layout": "not applicable" if ep.imported else "unavailable",
    }
    layout_time = 0
    if not ep.imported:
        try:
            layout, layout_time = _report(video.parent / "work" / "layout.json")
            result["layout"] = {name: _text(layout.get(name)) if name in layout else None
                                for name in ("missing_glyphs", "overflow")}
        except (ValueError, OSError, RuntimeError):
            pass
    try:
        report, stamp = _report(video.parent / "qa.json")
        checks = []
        for name, check in report.items():
            if name.startswith("_"):
                continue
            if not isinstance(check, dict) or not isinstance(check.get("pass"), bool):
                raise ValueError
            checks.append({"name": name, "passed": check["pass"], "value": _text(check.get("value"))})
        if not checks or report.get("_pass") is not all(c["passed"] for c in checks):
            raise ValueError
        warnings = report.get("_warnings", [])
        if not isinstance(warnings, list):
            raise ValueError
        result["warnings"] = [
            _text(f"Slide {w.get('slide', '?')}: {w['message']}") if isinstance(w, dict) and "message" in w else _text(w)
            for w in warnings
        ]
        result["checks"] = sorted(checks, key=lambda check: check["passed"])
        if stamp < max(video.stat().st_mtime_ns, layout_time):
            result["status"] = "stale"
        elif not report["_pass"]:
            result["status"] = "failed"
        elif ep.state == "rendered" or ep.data["hashes"].get("qa") != sha256_json(report):
            result["status"] = "stale"
        else:
            result["status"] = "recorded"
    except FileNotFoundError:
        pass
    except (ValueError, OSError, RuntimeError):
        result["status"] = "invalid"
    if not ep.imported:
        sem_cov = _optional(video.parent / "semantic-coverage.json")
        ren_rep = _optional(video.parent / "renderer-report.json")
        sem_plan = _optional(video.parent / "semantic-plan.json")
        vis_plan = _optional(video.parent / "visual-scene-plan.json")
        if sem_cov or ren_rep or sem_plan or vis_plan:
            result["semantic_artifacts"] = {
                "coverage": sem_cov or None,
                "renderer": ren_rep or None,
                "plan_slide_count": sem_plan.get("slide_count") if sem_plan else None,
                "scene_count": vis_plan.get("scene_count") if vis_plan else None,
                "answer_leakage_findings": list(sem_plan.get("answer_leakage_findings") or []) if sem_plan else [],
            }
    return result

def _optional(path: Path) -> dict[str, Any]:
    try:
        return _report(path)[0]
    except (ValueError, OSError, RuntimeError):
        return {}


def chunk_details(project: Project, key: str, episode: str) -> dict[str, Any] | None:
    entry = registered_episode(project, key, episode, "final.mp4")
    if not entry:
        return None
    video, ep = entry
    if ep.imported:
        return {"slides": [], "message": "Imported video. No generated slides."}
    series = project.series(key)
    folder = video.parent / "chunks"
    manifest = _optional(folder / "manifest.json")
    records = manifest.get("chunks")
    if manifest.get("version") != MANIFEST_VERSION or not isinstance(records, list) or not records:
        return {"slides": [], "message": "Chunk manifest missing or unreadable."}
    timeline = _optional(video.parent / "work" / "timeline.json").get("slides", [])
    stitched = manifest.get("stitched") or {}
    aligned = (manifest.get("episode") == episode and len(records) == len(timeline)
               and bool(stitched.get("video_sha256")) and stitched["video_sha256"] == ep.data["hashes"].get("video")
               and stitched.get("chunk_hashes") == [r["hash"] for r in records])
    for index, (record, timing) in enumerate(zip(records, timeline, strict=False), 1):
        if (record["index"] != index or not 0 <= record["start"] < record["end"]
                or not math.isclose(record["start"], 0 if index == 1 else timing["start"], abs_tol=0.001)
                or not math.isclose(record["end"], timing["end"], abs_tol=0.001)):
            aligned = False
    try:
        current = {r["id"]: r for r in Pipeline(series, dry_run=True).chunks_list(episode)}
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        current = {}
    rows = []
    cell = 0
    for i, rec in enumerate(records):
        item = current.get(rec["id"])
        clip = folder / rec["file"]
        status = "unknown"
        if clip.resolve().parent != folder.absolute() or not clip.is_file():
            status = "missing"
        elif item:
            status = item["status"] if item["index"] == i + 1 else "dirty"
        timing = timeline[i] if aligned else {}
        custom = bool(rec.get("custom"))
        narration = "" if custom else " ".join(str(seg.get("text", "")) for seg in timing.get("segs", []))
        layout = rec.get("layout") or {}
        rows.append(dict(id=rec["id"], title=rec["title"], kind=rec["kind"], status=status, custom=custom,
                         start=rec["start"] if aligned else None, duration=rec["duration"], narration=narration,
                         flags=[k for k in ("overflow", "missing_glyphs") if layout.get(k)], cell=cell))
        cell += 2 if rec["kind"] in ("practice", "mcq") and timing.get("timers") else 1
    return {"slides": rows, "sheet": aligned and bool(asset_path(series, episode, "contact-sheet.png")),
            "message": "" if aligned else "Timeline or stitched hashes differ. Seeking and thumbnails disabled."}


def _job_error(project: Project, key: str, episode: str) -> str | None:
    db = project.output_dir / "autopilot.db"
    if not db.is_file():
        return None
    try:
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
            row = conn.execute("""SELECT j.error_code FROM jobs j JOIN runs r USING(run_id)
                                 WHERE r.series=? AND j.episode=? ORDER BY j.updated_utc DESC LIMIT 1""",
                               (f"content/series/{key}.yaml", episode)).fetchone()
            return safe_code(row[0]) if row and row[0] else None
    except sqlite3.Error:
        return "Workflow status unavailable"


def _registered(series: Series) -> list[EpisodeState]:
    store = StateStore(series.out_dir)
    if (not IDENT.fullmatch(series.name)
            or store.path.resolve() != series.project.root.resolve() / "output" / series.name / "state.json"):
        raise ValueError
    with store.open(read_only=True):
        return store.all()


def episode_details(project: Project, key: str, episode: str) -> dict[str, Any] | None:
    if not IDENT.fullmatch(key) or not IDENT.fullmatch(episode) or project.series_path(key).is_symlink():
        return None
    series = project.series(key)
    ep = next((item for item in _registered(series) if item.id == episode), None)
    if not ep:
        return None
    folder = series.episode_dir(episode)
    if folder.resolve() != folder.absolute():
        return None
    meta = _optional(folder / "metadata.json")
    provenance = ep.data.get("render_provenance")
    return dict(state=ep.state, imported=ep.imported,
                metadata={k: _text(meta[k]) for k in ("title", "defaultLanguage", "categoryId", "tags") if k in meta},
                render_provenance=provenance if isinstance(provenance, dict) else None,
                preview_only=bool(isinstance(provenance, dict) and provenance.get("preview_only") is True),
                hashes={k: _text(v) for k, v in ep.data["hashes"].items() if k in {"video", "lesson", "render", "qa", "bundle"}},
                history=[{k: h.get(k) for k in ("at", "from", "to")} for h in ep.data["history"]],
                review=[_text(i.get("detail") or i["id"]) for i in ep.open_review_items()],
                error=_job_error(project, key, episode),
                assets=[name for name in TYPES if ep.at_least("rendered") and asset_path(series, episode, name)])


def human_review_summary(project: Project, key: str, episode: str) -> dict[str, Any] | None:
    """Combine read-only review evidence without offering any mutation controls."""
    details = episode_details(project, key, episode)
    qa = qa_details(project, key, episode)
    if details is None:
        return None
    folder = project.series(key).episode_dir(episode)
    captions = False
    try:
        caption_path = folder / "captions.srt"
        captions = (caption_path.resolve(strict=True) == folder.resolve() / "captions.srt"
                    and caption_path.is_file() and caption_path.stat().st_size > 0)
    except (OSError, RuntimeError):
        captions = False
    media = []
    for name in details["assets"]:
        if name in {"final.mp4", "thumbnail.png", "thumbnail.jpg", "captions.srt"}:
            media.append(name)
    blocked = []
    if qa is None or qa["status"] != "recorded":
        blocked.append("Recorded QA has not passed")
    if details["imported"]:
        blocked.append("Imported media requires human verification")
    provenance = validated_render_provenance(details["render_provenance"])
    if not details["imported"] and provenance is None:
        blocked.append("Render voice provenance is unavailable")
    elif not details["imported"] and provenance is not None and provenance["preview_only"]:
        blocked.append("Silent preview is preview-only and cannot be approved or uploaded")
    if details["review"]:
        blocked.append("Open human review items remain")
    if not {"thumbnail.png", "thumbnail.jpg"}.intersection(media):
        blocked.append("Thumbnail is unavailable")
    next_steps = []
    if qa is None or qa["status"] in {"missing", "invalid", "stale", "failed"}:
        next_steps.append("Check the saved quality report. On the Planner, select the lesson and press Make videos "
                          "to check it again")
    if details["imported"]:
        next_steps.append("Check the imported video and its reuse terms before you sign it off")
    if details["preview_only"] or (not details["imported"] and provenance is None):
        next_steps.append("Make the video again with the real voice before reviewing it")
    if details["review"]:
        next_steps.append("Check each open review note against the book or answer key before you sign off")
    if "Thumbnail is unavailable" in blocked:
        next_steps.append("Add a valid thumbnail before the final review")
    if not blocked:
        next_steps.extend([
            "Watch the whole video. If it is right, it is ready for your sign-off and approval.",
            "Approval stays with you. Nothing is approved or uploaded automatically.",
        ])
    return {
        "series": key,
        "episode": episode,
        "state": details["state"],
        "media": media,
        "rights": "See the authored sources and metadata; reuse terms were not verified by this server",
        "figures": [item for item in details["review"] if "figure" in item.lower() or "crop" in item.lower()],
        "metadata": details["metadata"],
        "captions": captions,
        "qa": qa,
        "review": details["review"],
        "blocked": blocked,
        "ready": not blocked,
        "next_steps": next_steps,
    }


def upload_rows(project: Project) -> tuple[list[dict[str, Any]], int]:
    rows = []
    skipped = 0
    for path in sorted((project.root / "content/series").glob("*.yaml")):
        if path.is_symlink() or not IDENT.fullmatch(path.stem):
            continue
        try:
            series = project.series(path.stem)
            topics = {e["id"]: e.get("topic") for e in series.data["episodes"]}
            episodes = _registered(series)
        except (OSError, ValueError, KeyError, TypeError):
            skipped += 1
            continue
        for ep in episodes:
            upload = ep.data.get("upload") or {}
            if not IDENT.fullmatch(ep.id) or not (upload or ep.at_least("qa_passed")):
                continue
            vid = ep.data.get("youtube_video_id") or upload.get("video_id")
            privacy = upload.get("privacy")
            state = "uploaded" if ep.state == "uploaded" else "partial" if upload else ep.state
            rows.append(dict(series=path.stem, id=ep.id, title=topics.get(ep.id) or ep.id, status=state,
                             privacy=privacy if privacy in ("private", "public", "unlisted") else None,
                             video=vid if isinstance(vid, str) and re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) else None,
                             at=ep.data["history"][-1].get("at") if ep.data["history"] else None,
                             has_checkpoint=bool(upload),
                             outcome_uncertain=bool(
                                 upload and ep.state != "uploaded"
                                 and upload.get("session_uri") and not upload.get("video_id")
                             ),
                             eligible=bool(ep.state == "approved" and not upload)))
    return rows, skipped
