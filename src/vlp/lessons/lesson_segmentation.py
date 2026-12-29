"""Sprint 10.6: Deterministic objective-based lesson segmentation for 3–6 minute videos.

Splits long topics into multiple complete parts (each with intro, teaching slides, timed prompts,
and recap) instead of omitting educational content. Interactivity in exported MP4 videos strictly
means timed educational prompts, countdowns, and progressive reveals — never clickable UI.
"""

from __future__ import annotations

import contextlib
from copy import deepcopy
from typing import Any

from vlp.lessons import teaching

TARGET_MIN_SECONDS = 180.0
TARGET_MAX_SECONDS = 360.0
WORDS_PER_SECOND = 2.1  # conservative bilingual narration rate
SLIDE_BUFFER_SECONDS = 2.5
INTERACTIVITY_MODE = "timed_prompts_and_reveals"

Record = dict[str, Any]


def estimate_slide_seconds(slide: Record) -> float:
    """Estimate narration + timer + reveal duration for one slide."""
    total = SLIDE_BUFFER_SECONDS
    say = slide.get("say")
    if isinstance(say, list):
        for entry in say:
            if not isinstance(entry, dict):
                continue
            if "timer" in entry:
                with contextlib.suppress(TypeError, ValueError):
                    total += max(0.0, float(entry["timer"]))
                continue
            text = str(entry.get("t") or "")
            words = [tok for tok in text.split() if not tok.startswith("@")]
            total += len(words) / WORDS_PER_SECOND
            if "pause" in entry:
                with contextlib.suppress(TypeError, ValueError):
                    total += max(0.0, float(entry["pause"]))
    else:
        for key in ("title", "subtitle", "heading", "q", "why"):
            if slide.get(key):
                total += len(str(slide[key]).split()) / WORDS_PER_SECOND
        for key in ("body", "options", "points"):
            val = slide.get(key)
            if isinstance(val, list):
                total += sum(len(str(x).split()) for x in val) / WORDS_PER_SECOND
    return round(total, 2)


def _group_key(slide: Record) -> str:
    refs = slide.get("objective_refs")
    if isinstance(refs, list) and refs:
        return "obj:" + ",".join(str(r) for r in refs)
    if slide.get("section_id"):
        return "sec:" + str(slide["section_id"])
    return "cid:" + str(slide.get("content_id") or slide.get("id") or id(slide))


def _pack_groups(
    groups: list[tuple[list[Record], float]],
    overhead: float,
    target_max: float,
) -> list[list[Record]]:
    budget = max(30.0, target_max - overhead)
    parts: list[list[Record]] = []
    current: list[Record] = []
    current_sec = 0.0
    for slides, sec in groups:
        if current and current_sec + sec > budget:
            parts.append(current)
            current = []
            current_sec = 0.0
        current.extend(slides)
        current_sec += sec
    if current:
        parts.append(current)
    return parts


def segment_lesson_slides(
    lesson_data: Record,
    *,
    target_min: float = TARGET_MIN_SECONDS,
    target_max: float = TARGET_MAX_SECONDS,
) -> dict[str, Any]:
    """Split a lesson into 1 or more complete parts targeting ``[target_min, target_max]`` seconds.

    Returns a structured plan containing ``split``, ``part_count``, ``interactivity_mode``,
    ``total_estimated_seconds``, ``duration_exception``, and ``parts``. Every original teaching
    slide appears in exactly one output part (zero omissions).
    """
    slides = list(lesson_data.get("slides") or [])
    if not slides:
        return {
            "split": False,
            "part_count": 0,
            "interactivity_mode": INTERACTIVITY_MODE,
            "total_estimated_seconds": 0.0,
            "duration_exception": "empty",
            "parts": [],
        }

    hook = deepcopy(slides[0]) if slides[0].get("kind") == "hook" else None
    recap = deepcopy(slides[-1]) if len(slides) > 1 and slides[-1].get("kind") == "recap" else None
    start = 1 if hook is not None else 0
    end = len(slides) - 1 if recap is not None else len(slides)
    body = slides[start:end]

    overhead = (estimate_slide_seconds(hook) if hook else 0.0) + (estimate_slide_seconds(recap) if recap else 0.0)

    # Group contiguous teaching slides by objective_refs / section_id so related explanations stay together.
    groups: list[tuple[list[Record], float]] = []
    for slide in body:
        key = _group_key(slide)
        sec = estimate_slide_seconds(slide)
        if groups and _group_key(groups[-1][0][0]) == key:
            groups[-1] = ([*groups[-1][0], slide], groups[-1][1] + sec)
        else:
            groups.append(([slide], sec))

    total_est = round(overhead + sum(sec for _, sec in groups), 2)
    packed = _pack_groups(groups, overhead, target_max) if groups else [[]]
    split = len(packed) > 1

    base_id = str(lesson_data.get("id") or "lesson")
    base_title = str(lesson_data.get("title") or base_id)
    parts: list[Record] = []
    for idx, chunk in enumerate(packed, 1):
        part_slides: list[Record] = []
        if hook is not None:
            h = deepcopy(hook)
            if split:
                h["title"] = f"{h.get('title') or base_title} ({idx}/{len(packed)})"
            part_slides.append(h)
        for s in chunk:
            copied = deepcopy(s)
            teaching.classify(copied)
            part_slides.append(copied)
        if recap is not None:
            r = deepcopy(recap)
            if split:
                r["heading"] = f"{r.get('heading') or 'Recap'} ({idx}/{len(packed)})"
            part_slides.append(r)
        est = round(sum(estimate_slide_seconds(s) for s in part_slides), 2)
        objectives = sorted({
            str(ref)
            for s in chunk
            for ref in (s.get("objective_refs") or [])
        })
        exception = None
        if est < target_min:
            exception = "short_complete"
        elif est > target_max:
            exception = "single_segment_over_target"
        part_meta = {
            **deepcopy(lesson_data.get("meta") or {}),
            "part_index": idx,
            "part_count": len(packed),
            "interactivity_mode": INTERACTIVITY_MODE,
            "coverage_objectives": objectives,
            "estimated_seconds": est,
            "duration_exception": exception,
        }
        parts.append({
            "id": f"{base_id}-p{idx}" if split else base_id,
            "title": f"{base_title} (Part {idx} of {len(packed)})" if split else base_title,
            "meta": part_meta,
            "slides": part_slides,
        })

    overall_exception = None
    if not split and total_est < target_min:
        overall_exception = "short_complete"
    elif any(p["meta"]["duration_exception"] == "single_segment_over_target" for p in parts):
        overall_exception = "single_segment_over_target"

    return {
        "split": split,
        "part_count": len(parts),
        "interactivity_mode": INTERACTIVITY_MODE,
        "total_estimated_seconds": total_est,
        "duration_exception": overall_exception,
        "parts": parts,
    }
