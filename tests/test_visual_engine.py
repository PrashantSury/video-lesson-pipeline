"""Tests for optional subject-aware Visual Engine adapter (V2-D6)."""

from __future__ import annotations

from vlp.lessons import exam_lesson
from vlp.visuals import visual_engine


def test_parse_node_version() -> None:
    assert visual_engine.parse_node_version("v22.16.0") == (22, 16, 0)
    assert visual_engine.parse_node_version("22.19.1") == (22, 19, 1)
    assert visual_engine.parse_node_version("unknown") is None


def test_auto_routes_by_subject_with_safe_fallback() -> None:
    all_ready = {
        "pillow_ffmpeg": {"available": True, "unavailable_reason": ""},
        "hyperframes": {"available": True, "unavailable_reason": ""},
        "manim": {"available": True, "unavailable_reason": ""},
    }
    # Auto stays on the full Pillow+FFmpeg compositor until optional engines
    # implement visual_asset_plan, diagrams, icons, and full stage layouts.
    mr = visual_engine.resolve_visual_engine("auto", subject="marathi", availability=all_ready)
    assert mr["resolved"] == "pillow_ffmpeg"
    assert mr["preferred"] == "hyperframes"

    math = visual_engine.resolve_visual_engine("auto", subject="mathematics", availability=all_ready)
    assert math["resolved"] == "pillow_ffmpeg"
    assert math["preferred"] == "manim"

    # Explicit opt-in still selects the requested engine when available.
    opt_hf = visual_engine.resolve_visual_engine("hyperframes", subject="marathi", availability=all_ready)
    assert opt_hf["resolved"] == "hyperframes"
    assert opt_hf["fallback_used"] is False

    opt_manim = visual_engine.resolve_visual_engine("manim", subject="mathematics", availability=all_ready)
    assert opt_manim["resolved"] == "manim"
    assert opt_manim["fallback_used"] is False

    # Missing optional engine requested explicitly falls back safely to pillow_ffmpeg.
    pillow_only = {
        "pillow_ffmpeg": {"available": True, "unavailable_reason": ""},
        "hyperframes": {"available": False, "unavailable_reason": "Node.js >= 22.19.0 required (found 22.16.0)."},
        "manim": {"available": False, "unavailable_reason": "not installed"},
    }
    mr_fb = visual_engine.resolve_visual_engine("hyperframes", subject="marathi", availability=pillow_only)
    assert mr_fb["resolved"] == "pillow_ffmpeg"
    assert mr_fb["fallback_used"] is True
    assert "22.19.0" in mr_fb["fallback_reason"]


def test_unknown_engine_falls_back_to_pillow() -> None:
    res = visual_engine.resolve_visual_engine("nonexistent_engine", subject="marathi")
    assert res["resolved"] == "pillow_ffmpeg"
    assert res["fallback_used"] is True
    assert "Unknown visual engine" in res["fallback_reason"]


def test_render_hyperframes_html_escapes_and_preserves_devanagari() -> None:
    slide = {
        "stage": "concept",
        "heading": "घटनांचा <script>क्रम</script> — मुरली आणि पक्षी",
        "points": ["क्ष ज्ञ त्र श्री व्य प्र क्र", "उताऱ्यानुसार अयोग्य विधान ओळखा"],
    }
    doc = visual_engine.render_hyperframes_html(slide, language="mr")
    assert "<script>" not in doc
    assert "&lt;script&gt;" in doc
    assert "क्ष ज्ञ त्र श्री व्य प्र क्र" in doc
    assert "उताऱ्यानुसार अयोग्य विधान ओळखा" in doc


def test_exam_lesson_records_visual_engine_metadata() -> None:
    tpl = {
        "concept": {"heading": "संकल्पना", "points": ["मुख्य ओळ."], "explanation": "स्पष्टीकरण."},
        "examples": {"heading": "उदाहरणे", "items": ["दिवस × रात्र"], "explanation": "जोड्या."},
        "common_mistake": {"heading": "चूक", "points": ["घाई करू नका."], "explanation": "तपासा."},
        "mcqs": [],
    }
    lesson = exam_lesson.build_syllabus_concept_lesson(
        tpl,
        syllabus_row={"id": "2.2", "objective": "विरुद्धार्थी शब्द", "concept_family": "antonyms", "unit_weight": 40.0},
        source_inventory=[],
        language="mr",
        subject="marathi",
        visual_engine="auto",
    )
    ve = lesson["meta"]["visual_engine"]
    assert ve["requested"] == "auto"
    assert ve["preferred"] == "hyperframes"
    assert ve["resolved"] in {"hyperframes", "pillow_ffmpeg"}
    assert ve["available"] is True


def test_visual_engine_status_shape_for_dashboard() -> None:
    status = visual_engine.visual_engine_status()
    assert status["default_engine"] == "auto"
    assert status["fallback_engine"] == "pillow_ffmpeg"
    ids = [item["id"] for item in status["selectable"]]
    assert ids == ["auto", "pillow_ffmpeg", "hyperframes", "manim"]
    assert status["engines"]["pillow_ffmpeg"]["available"] is True


def test_try_render_optional_chunk_prefers_engine_and_falls_back(tmp_path: object, monkeypatch: object) -> None:
    from pathlib import Path
    from typing import Any

    mp: Any = monkeypatch
    root = Path(str(tmp_path))
    wav = root / "a.wav"
    out = root / "out.mp4"
    wav.write_bytes(b"")

    # 1. MCQ/practice slides always stay on pillow_ffmpeg for exact cue/timer sync.
    eng, reason = visual_engine.try_render_optional_chunk(
        {"kind": "mcq", "q": "Test?"},
        meta={"visual_engine": {"resolved": "hyperframes"}},
        frames=30, fps=30, wav_path=wav, out_path=out, work_dir=root,
    )
    assert eng == "pillow_ffmpeg"
    assert "mcq/practice" in reason

    # 2. HyperFrames success path uses hyperframes directly.
    mp.setattr(visual_engine, "render_hyperframes_chunk", lambda *a, **kw: (True, ""))
    eng, reason = visual_engine.try_render_optional_chunk(
        {"kind": "text", "stage": "concept", "heading": "H", "points": ["A"]},
        meta={"visual_engine": {"resolved": "hyperframes"}},
        frames=30, fps=30, wav_path=wav, out_path=out, work_dir=root,
    )
    assert eng == "hyperframes"
    assert reason == ""

    # 3. HyperFrames failure falls back cleanly to pillow_ffmpeg with honest reason.
    mp.setattr(visual_engine, "render_hyperframes_chunk", lambda *a, **kw: (False, "boom"))
    eng, reason = visual_engine.try_render_optional_chunk(
        {"kind": "text", "stage": "concept", "heading": "H", "points": ["A"]},
        meta={"visual_engine": {"resolved": "hyperframes"}},
        frames=30, fps=30, wav_path=wav, out_path=out, work_dir=root,
    )
    assert eng == "pillow_ffmpeg"
    assert "hyperframes failed" in reason and "boom" in reason

    # 4. Manim success path uses manim directly.
    mp.setattr(visual_engine, "render_manim_chunk", lambda *a, **kw: (True, ""))
    eng, reason = visual_engine.try_render_optional_chunk(
        {"kind": "text", "stage": "concept", "heading": "Math", "points": ["1+1=2"]},
        meta={"visual_engine": {"resolved": "manim"}},
        frames=30, fps=30, wav_path=wav, out_path=out, work_dir=root,
    )
    assert eng == "manim"
    assert reason == ""
