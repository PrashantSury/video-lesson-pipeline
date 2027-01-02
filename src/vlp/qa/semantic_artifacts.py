"""Derived semantic teaching, visual scene, coverage, and renderer artifacts (M2/M5/M7).

Projects VLP's existing lesson JSON, ``visual_asset_plan``, ``visual_intent``, and QA
reports into standardized local artifacts without creating a parallel teaching engine:
- ``semantic-plan.json``
- ``visual-scene-plan.json``
- ``semantic-coverage.json``
- ``renderer-report.json``
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from vlp.qa.educational_qa import check_semantic_answer_leakage
from vlp.util import atomic_write_json

SCHEMA_VERSION = 1

_CANONICAL_STAGES: tuple[str, ...] = (
    "concept",
    "source_material",
    "examples",
    "common_mistake",
    "mcq",
    "practice",
    "revision",
)


def _slide_stage(slide: Mapping[str, Any]) -> str:
    stage = str(slide.get("pedagogy_stage") or slide.get("stage") or slide.get("section_id") or "").strip().lower()
    if stage:
        return stage
    kind = str(slide.get("kind") or "").strip().lower()
    if kind in {"mcq", "recap"}:
        return "mcq" if kind == "mcq" else "revision"
    return kind or "unknown"


def _reasoning_steps(slide: Mapping[str, Any]) -> list[str]:
    existing = slide.get("reasoning_steps")
    if isinstance(existing, list):
        cleaned = [str(x).strip() for x in existing if str(x).strip()]
        if cleaned:
            return cleaned
    steps: list[str] = []
    raw_why_steps = slide.get("why_steps")
    if isinstance(raw_why_steps, list):
        for entry in raw_why_steps:
            if not isinstance(entry, Mapping):
                continue
            items = entry.get("items") or entry.get("clues")
            if isinstance(items, list):
                for item in items:
                    txt = str(item).strip()
                    if txt:
                        steps.append(txt)
            else:
                txt = str(entry.get("text") or "").strip()
                if txt:
                    steps.append(txt)
    if not steps:
        method = str(slide.get("method") or "").strip()
        if method:
            steps.append(method)
    return steps


def _practice_states(slide: Mapping[str, Any]) -> dict[str, Any] | None:
    existing = slide.get("practice_states")
    if isinstance(existing, Mapping) and existing:
        return dict(existing)
    stage = _slide_stage(slide)
    kind = str(slide.get("kind") or "").strip().lower()
    if stage != "practice" and kind != "mcq":
        return None
    say_raw = slide.get("say")
    has_timer = isinstance(say_raw, list) and any(isinstance(it, Mapping) and "timer" in it for it in say_raw)
    if kind == "mcq":
        return {
            "question": str(slide.get("q") or ""),
            "options": list(slide.get("options") or []),
            "thinking_pause": has_timer,
            "answer": slide.get("answer"),
            "explanation": str(slide.get("why_right") or ""),
        }
    return {
        "question": list(slide.get("body") or slide.get("points") or []),
        "thinking_pause": has_timer,
        "answer_reveal": list(slide.get("reveal_body") or []),
        "has_separate_reveal": (
            isinstance(slide.get("reveal_body"), list)
            and bool(slide.get("reveal_body"))
            and list(slide.get("reveal_body") or []) != list(slide.get("body") or slide.get("points") or [])
        ),
    }


def build_semantic_plan(lesson: Mapping[str, Any]) -> dict[str, Any]:
    """Build ``semantic-plan.json`` from an existing VLP lesson dictionary."""
    slides = [s for s in (lesson.get("slides") or []) if isinstance(s, Mapping)]
    leaks = check_semantic_answer_leakage(lesson)
    leak_ids = {f.message for f in leaks}
    beats: list[dict[str, Any]] = []
    for idx, sl in enumerate(slides, start=1):
        sid = str(sl.get("id") or f"slide-{idx}")
        stage = _slide_stage(sl)
        evidence_refs = list(sl.get("source_slide_ids") or [])
        if isinstance(sl.get("why_steps"), list):
            for ws in sl["why_steps"]:
                if isinstance(ws, Mapping) and ws.get("kind") == "evidence" and ws.get("text"):
                    evidence_refs.append(str(ws["text"])[:120])
        entry: dict[str, Any] = {
            "slide_id": sid,
            "index": idx,
            "stage": stage,
            "kind": str(sl.get("kind") or ""),
            "title": str(sl.get("title") or sl.get("heading") or ""),
            "source_kind": str(sl.get("source_kind") or ""),
            "reasoning_steps": _reasoning_steps(sl),
            "evidence_refs": evidence_refs,
            "has_common_mistake": bool(sl.get("common_mistake") or stage == "common_mistake"),
        }
        pstates = _practice_states(sl)
        if pstates is not None:
            entry["practice_states"] = pstates
        beats.append(entry)
    raw_meta = lesson.get("meta")
    meta: Mapping[str, Any] = raw_meta if isinstance(raw_meta, Mapping) else {}
    return {
        "schema_version": SCHEMA_VERSION,
        "episode": str(lesson.get("episode") or lesson.get("id") or ""),
        "title": str(lesson.get("title") or ""),
        "language": str(lesson.get("language") or ""),
        "subject": str(meta.get("subject") or lesson.get("subject") or ""),
        "slide_count": len(beats),
        "answer_leakage_findings": sorted(leak_ids),
        "beats": beats,
    }


def build_visual_scene_plan(lesson: Mapping[str, Any]) -> dict[str, Any]:
    """Build ``visual-scene-plan.json`` mapping each slide to its routed visual & layout."""
    slides = [s for s in (lesson.get("slides") or []) if isinstance(s, Mapping)]
    scenes: list[dict[str, Any]] = []
    for idx, sl in enumerate(slides, start=1):
        raw_intent = sl.get("visual_intent")
        intent: Mapping[str, Any] = raw_intent if isinstance(raw_intent, Mapping) else {}
        raw_vap = sl.get("visual_asset_plan")
        vap: Mapping[str, Any] = raw_vap if isinstance(raw_vap, Mapping) else {}
        raw_diag = intent.get("diagram_spec")
        diagram: Mapping[str, Any] = raw_diag if isinstance(raw_diag, Mapping) else {}
        raw_roles = intent.get("semantic_roles")
        raw_reqs = intent.get("renderer_requirements")
        scenes.append({
            "slide_id": str(sl.get("id") or f"slide-{idx}"),
            "index": idx,
            "stage": _slide_stage(sl),
            "layout_family": str(intent.get("layout_family") or vap.get("layout_family") or ""),
            "selected_source": str(vap.get("selected_source") or "contextual_layout"),
            "diagram_kind": str(diagram.get("kind") or ""),
            "semantic_roles": dict(raw_roles) if isinstance(raw_roles, Mapping) else {},
            "renderer_requirements": (
                [str(r) for r in raw_reqs if str(r).strip()] if isinstance(raw_reqs, list) else []
            ),
            "cue_bindings": dict(sl.get("cue_bindings") or {}) if isinstance(sl.get("cue_bindings"), Mapping) else {},
            "fallback_action": str(vap.get("fallback_action") or ""),
        })
    return {
        "schema_version": SCHEMA_VERSION,
        "theme": str(lesson.get("theme") or ""),
        "scene_count": len(scenes),
        "scenes": scenes,
    }


def build_semantic_coverage(lesson: Mapping[str, Any]) -> dict[str, Any]:
    """Build ``semantic-coverage.json`` summarizing pedagogical and visual coverage."""
    slides = [s for s in (lesson.get("slides") or []) if isinstance(s, Mapping)]
    stage_counts: dict[str, int] = dict.fromkeys(_CANONICAL_STAGES, 0)
    visual_sources: dict[str, int] = {}
    diagram_kinds: dict[str, int] = {}
    mcq_with_reasoning = 0
    mcq_total = 0
    for sl in slides:
        stage = _slide_stage(sl)
        if stage in stage_counts:
            stage_counts[stage] += 1
        raw_vap = sl.get("visual_asset_plan")
        vap: Mapping[str, Any] = raw_vap if isinstance(raw_vap, Mapping) else {}
        src = str(vap.get("selected_source") or "contextual_layout")
        visual_sources[src] = visual_sources.get(src, 0) + 1
        raw_intent = sl.get("visual_intent")
        intent: Mapping[str, Any] = raw_intent if isinstance(raw_intent, Mapping) else {}
        raw_diag = intent.get("diagram_spec")
        diag: Mapping[str, Any] = raw_diag if isinstance(raw_diag, Mapping) else {}
        dk = str(diag.get("kind") or "")
        if dk:
            diagram_kinds[dk] = diagram_kinds.get(dk, 0) + 1
        if str(sl.get("kind") or "") == "mcq":
            mcq_total += 1
            if _reasoning_steps(sl) and str(sl.get("why_right") or "").strip():
                mcq_with_reasoning += 1
    return {
        "schema_version": SCHEMA_VERSION,
        "slide_count": len(slides),
        "stage_counts": stage_counts,
        "visual_sources": visual_sources,
        "diagram_kinds": diagram_kinds,
        "mcq_total": mcq_total,
        "mcq_with_reasoning": mcq_with_reasoning,
        "has_visual_anchor": (
            visual_sources.get("code_diagram", 0) + visual_sources.get("textbook_crop", 0)
        ) > 0,
        "answer_leakage_count": len(check_semantic_answer_leakage(lesson)),
    }


def build_renderer_report(
    lesson: Mapping[str, Any],
    *,
    selected_engine: str | None = None,
    actual_engine: str | None = None,
    fallback_used: bool | None = None,
    fallback_reason: str | None = None,
) -> dict[str, Any]:
    """Build ``renderer-report.json`` honestly recording engine selection and coverage."""
    cov = build_semantic_coverage(lesson)
    raw_meta = lesson.get("meta")
    meta: Mapping[str, Any] = raw_meta if isinstance(raw_meta, Mapping) else {}
    raw_ve = meta.get("visual_engine")
    ve: Mapping[str, Any] = raw_ve if isinstance(raw_ve, Mapping) else {}
    sel = selected_engine if selected_engine is not None else str(ve.get("requested") or "pillow_ffmpeg")
    act = actual_engine if actual_engine is not None else str(ve.get("resolved") or "pillow_ffmpeg")
    fb = bool(fallback_used) if fallback_used is not None else bool(ve.get("fallback_used", False))
    fb_reason = fallback_reason if fallback_reason is not None else str(ve.get("fallback_reason") or "")
    return {
        "schema_version": SCHEMA_VERSION,
        "selected_engine": sel,
        "actual_engine": act,
        "preferred_engine": str(ve.get("preferred") or act),
        "fallback_used": fb,
        "fallback_reason": fb_reason,
        "theme": str(lesson.get("theme") or ""),
        "supported_features": [
            "devanagari_shaping",
            "diagram_panels",
            "cue_bindings",
            "advertisement_card",
            "place_value",
        ],
        "rendered_diagram_kinds": sorted(cov["diagram_kinds"].keys()),
        "visual_anchor_present": cov["has_visual_anchor"],
    }


def write_semantic_artifacts(
    out_dir: Path,
    lesson: Mapping[str, Any],
    *,
    selected_engine: str | None = None,
    actual_engine: str | None = None,
    fallback_used: bool | None = None,
    fallback_reason: str | None = None,
) -> dict[str, Path]:
    """Atomically write all four semantic QA/planning artifacts into ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, Any]] = {
        "semantic-plan.json": build_semantic_plan(lesson),
        "visual-scene-plan.json": build_visual_scene_plan(lesson),
        "semantic-coverage.json": build_semantic_coverage(lesson),
        "renderer-report.json": build_renderer_report(
            lesson,
            selected_engine=selected_engine,
            actual_engine=actual_engine,
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
        ),
    }
    written: dict[str, Path] = {}
    for name, payload in files.items():
        path = out_dir / name
        atomic_write_json(path, payload)
        written[name] = path
    return written
