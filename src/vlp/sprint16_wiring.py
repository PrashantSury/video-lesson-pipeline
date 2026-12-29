"""Sprint 16 production wiring adapter: timeline cues + G1a/G1b QA checks.

Connects standalone Sprint 14/16 modules (`timeline_cues`, `educational_qa`, `voice_sync_qa`)
into the live `Pipeline.render()` and `qa.gate()` paths without breaking legacy episodes or
existing chunk timing invariants.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from vlp.audio.voice_sync_qa import evaluate_voiced_g1b
from vlp.lessons.lesson import Lesson, Speech
from vlp.qa.educational_qa import check_g1a_numeric_consistency, check_lesson_structure_and_explanations
from vlp.util import read_json
from vlp.visuals.timeline_cues import (
    TIMELINE_SCHEMA_VERSION,
    TimelineCueError,
    build_legacy_fallback_timeline,
    build_scene_timeline,
    validate_scene_timeline,
)

_SRT_BLOCK_RE = re.compile(
    r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*\n(.*?)(?=\n\s*\n|\Z)",
    re.DOTALL,
)


def _hms_ms(h: str, m: str, s: str, ms: str) -> int:
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)


def parse_srt_cues(srt_path: Path) -> list[dict[str, Any]]:
    """Parse an .srt file into voice_sync_qa caption cue dicts."""
    if not srt_path.is_file():
        return []
    text = srt_path.read_text(encoding="utf-8-sig")
    cues: list[dict[str, Any]] = []
    for idx, match in enumerate(_SRT_BLOCK_RE.finditer(text), start=1):
        start_ms = _hms_ms(match.group(1), match.group(2), match.group(3), match.group(4))
        end_ms = _hms_ms(match.group(5), match.group(6), match.group(7), match.group(8))
        body = " ".join(line.strip() for line in match.group(9).splitlines() if line.strip())
        if body:
            cues.append({"id": f"cap_{idx}", "start_ms": start_ms, "end_ms": end_ms, "text": body})
    return cues


def build_lesson_cues_summary(
    lesson: Lesson,
    timeline: dict[str, Any],
    style: dict[str, Any],
    theme: str,
) -> dict[str, Any]:
    """Build Sprint 16 scene timelines for every slide aligned to actual rendered audio durations."""
    raw_meta = lesson.data.get("meta")
    meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
    subject = str(lesson.data.get("subject") or meta.get("subject") or "marathi")
    medium = str(lesson.language or "mr")
    slide_timings: list[dict[str, Any]] = list(timeline.get("slides") or [])
    renderer_cfg = {
        "theme": theme,
        "fps": int((style.get("video") or {}).get("fps", 30)),
        "width": int((style.get("video") or {}).get("width", 1920)),
        "height": int((style.get("video") or {}).get("height", 1080)),
    }

    scenes: list[dict[str, Any]] = []
    for idx, slide in enumerate(lesson.slides):
        ts: dict[str, Any] = (
            slide_timings[idx]
            if idx < len(slide_timings)
            else {"start": 0.0, "end": 1.0, "cues": {}, "timers": []}
        )
        t0 = 0.0 if idx == 0 else float(ts.get("start") or 0.0)
        t1 = float(ts.get("end") or (t0 + 1.0))
        duration_ms = max(1, round((t1 - t0) * 1000))
        slide_id = str(slide.get("id") or f"slide_{idx + 1}")
        kind = str(slide.get("kind") or "concept")
        raw_timers = ts.get("timers")
        timers: list[Any] = list(raw_timers) if isinstance(raw_timers, (list, tuple)) else []
        is_practice = kind in {"mcq", "practice", "quiz"} or bool(timers)
        practice_pause_ms = 3000
        if timers and isinstance(timers[0], (list, tuple)) and len(timers[0]) == 2:
            practice_pause_ms = max(0, round((float(timers[0][1]) - float(timers[0][0])) * 1000))

        beat: dict[str, Any] = {
            "scene_id": slide_id,
            "beat_id": slide_id,
            "chunk_id": slide_id,
            "subject": subject,
            "medium": medium,
            "stage": str(slide.get("pedagogy_stage") or ("practice" if is_practice else "concept")),
            "kind": kind,
            "title": str(slide.get("title") or slide.get("heading") or slide_id),
            "bullets": list(slide.get("bullets") or slide.get("points") or []),
            "is_practice": is_practice,
            "visual_intent": slide.get("visual_intent") or "",
        }
        try:
            scene_tl = build_scene_timeline(
                beat,
                audio_duration_ms=duration_ms,
                renderer_config=renderer_cfg,
                practice_pause_ms=practice_pause_ms,
            )
        except (TimelineCueError, ValueError):
            scene_tl = build_legacy_fallback_timeline(
                beat,
                audio_duration_ms=duration_ms,
                renderer_config=renderer_cfg,
            )
        issues = validate_scene_timeline(scene_tl)
        cue_dicts = [
            {
                "id": c.cue_id,
                "kind": c.kind,
                "start_ms": c.start_ms,
                "end_ms": c.end_ms,
                "label": c.label,
            }
            for c in scene_tl.cues
        ]
        if is_practice and timers and isinstance(timers[0], (list, tuple)) and len(timers[0]) == 2:
            p_start = max(0, min(duration_ms, round((float(timers[0][0]) - t0) * 1000)))
            p_end = max(p_start, min(duration_ms, round((float(timers[0][1]) - t0) * 1000)))
            for cd in cue_dicts:
                if cd["kind"] == "practice_prompt":
                    cd["start_ms"] = 0
                    cd["end_ms"] = max(1, p_start)
                elif cd["kind"] == "practice_pause":
                    cd["start_ms"] = p_start
                    cd["end_ms"] = p_end
                elif cd["kind"] == "answer_reveal":
                    cd["start_ms"] = p_end
                    cd["end_ms"] = min(duration_ms, max(p_end + 1, p_end + 1200))
                elif cd["kind"] == "rationale":
                    cd["start_ms"] = min(duration_ms, max(p_end + 1, p_end + 1200))
                    cd["end_ms"] = duration_ms
        scenes.append({
            "slide_id": slide_id,
            "audio_duration_ms": duration_ms,
            "cue_count": len(scene_tl.cues),
            "cue_kinds": [c.kind for c in scene_tl.cues],
            "fallback_used": scene_tl.fallback_used,
            "has_practice_pause": scene_tl.practice_schedule is not None,
            "fingerprint": scene_tl.fingerprint.combined_digest,
            "warnings": list(scene_tl.warnings),
            "issues": issues,
            "cues": cue_dicts,
        })

    return {
        "schema_version": TIMELINE_SCHEMA_VERSION,
        "slide_count": len(scenes),
        "valid": all(not s["issues"] for s in scenes),
        "total_cues": sum(int(s["cue_count"]) for s in scenes),
        "warning_count": sum(len(s["warnings"]) for s in scenes),
        "scenes": scenes,
    }


def _collect_displayed_text(lesson: Lesson) -> str:
    parts: list[str] = []
    for slide in lesson.slides:
        for key in ("title", "heading", "subtitle", "q", "question", "answer_text", "why", "takeaway", "callout"):
            val = slide.get(key)
            if isinstance(val, str) and val.strip():
                parts.append(val.strip())
        for key in ("bullets", "points", "options", "lines", "steps"):
            seq = slide.get(key)
            if isinstance(seq, list):
                for item in seq:
                    if isinstance(item, str) and item.strip():
                        # Renderer-generated list indices are not numbers in the educational content.
                        parts.append(item.strip())
        # Include the answer as shown in the reveal banner, which repeats the chosen option.
        if not slide.get("answer_text") and slide.get("figure_layout") != "evidence":
            options = slide.get("options") or []
            answer = slide.get("answer")
            for number in answer if isinstance(answer, list) else [answer]:
                if type(number) is int and isinstance(options, list) and 1 <= number <= len(options):
                    parts.append(str(options[number - 1]))
        why_steps = slide.get("why_steps")
        if isinstance(why_steps, list):
            for step in why_steps:
                if isinstance(step, dict):
                    txt = str(step.get("text") or "").strip()
                    if txt:
                        parts.append(txt)
    return " ".join(parts)


def _collect_spoken_text(ep_dir: Path, lesson: Lesson) -> tuple[str, str]:
    tl_path = ep_dir / "work" / "timeline.json"
    if tl_path.is_file():
        try:
            tl = read_json(tl_path)
            segs = [
                str(seg.get("text", "")).strip()
                for sl in (tl.get("slides") or [])
                for seg in (sl.get("segs") or [])
                if str(seg.get("text", "")).strip()
            ]
            if segs:
                return " ".join(segs), "timeline_script"
        except (OSError, ValueError):
            pass
    spoken = [it.text.strip() for sl in lesson.slides for it in lesson.items(sl) if isinstance(it, Speech) and it.text.strip()]
    return " ".join(spoken), "lesson_script"


def run_v2_qa_checks(ep_dir: Path, lesson: Lesson, style: dict[str, Any]) -> dict[str, Any]:
    """Run Sprint 14 G1a (numeric consistency) and Sprint 16 G1b (voiced sync QA) for Pipeline.qa()."""
    g1a = check_g1a_numeric_consistency(lesson.data)
    g1a_payload = {
        "status": g1a.status,
        "passed": g1a.status != "FAIL",
        "summary": g1a.reason,
        "finding_count": len(g1a.findings),
        "findings": [
            {
                "slide_index": f.slide_index,
                "slide_id": f.slide_id,
                "spoken_value": f.spoken_value,
                "displayed_values": list(f.displayed_values),
                "severity": f.severity,
                "message": f.message,
            }
            for f in g1a.findings
        ],
    }

    wav_path = ep_dir / "work" / "final.wav"
    spoken_text, transcript_source = _collect_spoken_text(ep_dir, lesson)
    displayed_text = _collect_displayed_text(lesson)
    caption_cues = parse_srt_cues(ep_dir / "captions.srt")
    tl_path = ep_dir / "work" / "timeline.json"
    if caption_cues and tl_path.is_file():
        try:
            tl = read_json(tl_path)
            seg_spans: list[tuple[int, int]] = []
            for sl in tl.get("slides") or []:
                for seg in sl.get("segs") or []:
                    if str(seg.get("text", "")).strip():
                        s_raw = float(seg.get("t0", seg.get("start", 0.0)))
                        e_raw = float(seg.get("t1", seg.get("end", 0.0)))
                        seg_spans.append((round(s_raw * 1000), round(e_raw * 1000)))
            if len(seg_spans) == len(caption_cues):
                for cue, (s_ms, e_ms) in zip(caption_cues, seg_spans, strict=True):
                    cue["spoken_start_ms"] = s_ms
                    cue["spoken_end_ms"] = e_ms
        except (OSError, ValueError):
            pass

    semantic_cues: list[dict[str, Any]] | None = None
    cues_path = ep_dir / "work" / "timeline_cues.json"
    if cues_path.is_file():
        try:
            cues_data = read_json(cues_path)
            offset_ms = 0
            flat: list[dict[str, Any]] = []
            for sc in cues_data.get("scenes") or []:
                for c in sc.get("cues") or []:
                    flat.append({
                        "id": f"{sc.get('slide_id', 's')}_{c.get('id', 'c')}",
                        "kind": c.get("kind", ""),
                        "start_ms": offset_ms + int(c.get("start_ms", 0)),
                        "end_ms": offset_ms + int(c.get("end_ms", 0)),
                    })
                offset_ms += int(sc.get("audio_duration_ms", 0))
            if flat:
                semantic_cues = flat
        except (OSError, ValueError):
            semantic_cues = None

    raw_meta = lesson.data.get("meta")
    meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
    subject = str(lesson.data.get("subject") or meta.get("subject") or meta.get("strategy_id") or "")
    if not subject and str(lesson.language or "").lower() == "mr":
        subject = "marathi"
    case_id = str(lesson.data.get("episode") or lesson.path.stem)
    g1b = evaluate_voiced_g1b(
        wav_path if wav_path.is_file() else None,
        spoken_text=spoken_text or None,
        displayed_text=displayed_text or None,
        caption_cues=caption_cues or None,
        semantic_cues=semantic_cues,
        transcript_source=transcript_source,
        case_id=case_id,
        subject=subject,
    )
    g1b_payload = {
        "status": g1b.status,
        "audio_checked": wav_path.is_file(),
        "defect_count": len(g1b.defects),
        "defects": [
            {
                "code": str(d.get("code") or ""),
                "stage": str(d.get("stage") or ""),
                "message": str(d.get("message") or ""),
            }
            for d in g1b.defects
        ],
    }

    struct_findings = check_lesson_structure_and_explanations(lesson.data)
    struct_blocking = [f for f in struct_findings if f.severity == "blocking"]
    struct_finding_dicts: list[dict[str, Any]] = [
        {
            "code": f.code,
            "severity": f.severity,
            "message": f.message,
        }
        for f in struct_findings
    ]
    lesson_structure_payload = {
        "status": "FAIL" if struct_blocking else "PASS",
        "passed": not struct_blocking,
        "finding_count": len(struct_findings),
        "blocking_count": len(struct_blocking),
        "findings": struct_finding_dicts,
    }

    from vlp.ai.ai_enhancer import advisory_educational_qa_findings

    advisory_qa = advisory_educational_qa_findings(
        lesson.data,
        deterministic_findings=struct_finding_dicts,
    )

    return {
        "g1a_numeric": g1a_payload,
        "g1b_voice_sync": g1b_payload,
        "lesson_structure": lesson_structure_payload,
        "advisory_qa": advisory_qa,
    }
