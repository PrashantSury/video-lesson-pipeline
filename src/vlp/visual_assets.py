"""Sprint 10.5: Educational visual asset tracing, rights fallback policy, and poem stanza checks.

Traces each textbook crop or slide figure across four stages without ever auto-verifying a crop
or adding decorative fallback images:

    source -> chosen_slide -> projection -> rendered_frame

Fallback rules when rights are missing or verification is incomplete:
- ``unverified_or_missing_rights`` -> ``text_only`` (never render unverified textbook material)
- ``missing_or_stale_asset``       -> ``text_only`` (flag missing/changed file clearly)
- ``unassigned_or_changed_slide``  -> ``text_only`` (wait for explicit slide choice or review)
- ``ok``                           -> ``render_crop`` (crop is permitted and projected onto the slide)
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from vlp import image_mapping
from vlp.config import Series
from vlp.lesson import Lesson, LessonError
from vlp.util import sha256_file

Record = dict[str, Any]
_TRUNCATION = re.compile(r"(?:\.{3}|…)\s*$")


def classify_fallback(crop: Record | None, assignment: Record | None) -> tuple[str, str]:
    """Return ``(fallback_action, reason_code)`` for a crop assignment."""
    if crop is None:
        return "text_only", "missing_or_stale_asset"
    if crop.get("state") != "cropped":
        return "text_only", "missing_or_stale_asset"
    if not crop.get("verified"):
        return "text_only", "unverified_or_missing_rights"
    if not assignment or not assignment.get("target"):
        return "text_only", "unassigned_or_changed_slide"
    warning = str(assignment.get("warning") or "")
    if warning == image_mapping.VERIFY:
        return "text_only", "unverified_or_missing_rights"
    if warning:
        return "text_only", "unassigned_or_changed_slide"
    return "render_crop", "ok"


def _load_chunk_map(ep_dir: Path) -> tuple[dict[str, Record], bool, str | None]:
    manifest_path = ep_dir / "chunks" / "manifest.json"
    has_video = (ep_dir / "final.mp4").is_file() and not (ep_dir / "final.mp4").is_symlink()
    if not manifest_path.is_file() or manifest_path.is_symlink():
        return {}, has_video, None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, has_video, None
    by_id = {
        str(c.get("id")): c
        for c in (manifest.get("chunks") or [])
        if isinstance(c, dict) and c.get("id")
    }
    stitched = manifest.get("stitched") if isinstance(manifest.get("stitched"), dict) else {}
    return by_id, has_video, stitched.get("video_sha256")


def trace_assets(series: Series, episode: str) -> dict[str, Any]:
    """Build a 4-stage visibility trace for every crop in `episode` (read-only)."""
    lesson_path = series.lesson_path(episode)
    if lesson_path.is_symlink() or not lesson_path.is_file():
        raise LessonError("Lesson file not found.")
    lesson = Lesson.load(lesson_path)
    crops = image_mapping.inventory(series, lesson_path)
    previous = (lesson.data.get("meta") or {}).get("image_assignments", {})
    assignments = image_mapping.apply_mapping(
        {"meta": dict(lesson.data.get("meta") or {}), "slides": [dict(s) for s in lesson.slides]},
        crops,
        previous,
    ) if crops else {}

    by_content_id = {
        str(s.get("content_id")): (idx, s)
        for idx, s in enumerate(lesson.slides, 1)
        if s.get("content_id")
    }
    ep_dir = series.out_dir / episode
    chunks_by_id, has_video, video_sha = _load_chunk_map(ep_dir)
    video_matches_manifest = bool(
        has_video and video_sha and sha256_file(ep_dir / "final.mp4") == video_sha
    )

    items: list[Record] = []
    for crop in crops:
        cid = str(crop["id"])
        row = assignments.get(cid, {})
        fallback, code = classify_fallback(crop, row)
        target_cid = str(row.get("target") or "")
        slide_index, slide = by_content_id.get(target_cid, (None, None))
        slide_id = str(slide.get("id") or "") if slide else ""
        projected = bool(
            slide is not None
            and slide.get("figure") == crop.get("name")
            and slide.get("mapped_crop") == cid
        )
        chunk = chunks_by_id.get(slide_id) if slide_id else None
        rendered = bool(chunk is not None and has_video and video_matches_manifest)
        items.append({
            "crop_id": cid,
            "name": crop.get("name"),
            "source": {
                "path": crop.get("source"),
                "page": crop.get("page"),
                "checksum": crop.get("checksum"),
                "state": crop.get("state"),
                "verified": bool(crop.get("verified")),
            },
            "chosen_slide": {
                "content_id": target_cid or None,
                "slide_id": slide_id or None,
                "slide_index": slide_index,
                "mode": row.get("mode"),
                "method": row.get("method"),
                "warning": row.get("warning") or "",
            },
            "projection": {
                "projected": projected,
                "fallback": fallback,
                "reason_code": code,
            },
            "rendered_frame": {
                "has_video": has_video,
                "chunk_present": chunk is not None,
                "video_matches_manifest": video_matches_manifest,
                "visible_in_render": bool(projected and rendered and fallback == "render_crop"),
            },
        })

    poem_issues = check_lesson_poems(lesson)
    return {
        "series": series.name,
        "episode": episode,
        "total_crops": len(items),
        "permitted_crops": sum(i["projection"]["fallback"] == "render_crop" for i in items),
        "blocked_crops": sum(i["projection"]["fallback"] != "render_crop" for i in items),
        "visible_in_render": sum(i["rendered_frame"]["visible_in_render"] for i in items),
        "items": items,
        "poem_issues": poem_issues,
    }


def check_poem_integrity(slide: Record) -> list[str]:
    """Flag omitted or truncated stanza lines on poem slides without rewriting dialect wording."""
    if slide.get("teaching_intent") != "poem":
        return []
    body = slide.get("body")
    if not isinstance(body, list) or not body:
        return ["Poem slide has no stanza lines."]
    issues: list[str] = []
    for idx, line in enumerate(body, 1):
        text = str(line or "").strip()
        if not text:
            issues.append(f"Poem line {idx} is blank.")
        elif _TRUNCATION.search(text):
            issues.append(f"Poem line {idx} ends with an ellipsis; preserve the complete stanza.")
    return issues


def check_lesson_poems(lesson: Lesson) -> list[Record]:
    out: list[Record] = []
    for idx, slide in enumerate(lesson.slides, 1):
        issues = check_poem_integrity(slide)
        if issues:
            out.append({"slide_index": idx, "slide_id": slide.get("id"), "issues": issues})
    return out
