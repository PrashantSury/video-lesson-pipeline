from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path
from typing import Any

from vlp.config import DEFAULT_STYLE
from vlp.dashboard.editor_workflow import (
    rerender_dirty_chunks_workflow,
    save_slide_edit_workflow,
)
from vlp.lessons.lesson import Lesson
from vlp.qa.timeline_qa_adapter import build_lesson_cues_summary, parse_srt_cues, run_v2_qa_checks


def _write_tone_wav(path: Path, duration_s: float = 1.5, freq_hz: float = 440.0, sr: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n_samples = int(duration_s * sr)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n_samples):
            val = int(12000 * math.sin(2.0 * math.pi * freq_hz * i / sr))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))


def test_build_lesson_cues_summary_handles_concept_and_practice_slides(tmp_path: Path):
    lesson_data = {
        "episode": "s16-demo",
        "language": "mr",
        "theme": "chai_hybrid",
        "slides": [
            {
                "id": "intro",
                "kind": "concept",
                "title": "स्थानिक किंमत",
                "bullets": ["हजार स्थान", "शतक स्थान"],
                "say": ["@title स्थानिक किंमत समजून घेऊया."],
            },
            {
                "id": "mcq1",
                "kind": "mcq",
                "q": "५४९१ मध्ये ५ ची स्थानिक किंमत काय?",
                "options": ["५०", "५००", "५०००", "५"],
                "answer": 3,
                "why": "५ हजार स्थानी आहे.",
                "say": ["@q प्रश्न पहा.", "~5t", "@ans बरोबर उत्तर पाच हजार."],
            },
        ],
    }
    p = tmp_path / "lesson.json"
    p.write_text(json.dumps(lesson_data, ensure_ascii=False), encoding="utf-8")
    lesson = Lesson.load(p)
    timeline = {
        "total": 14.0,
        "slides": [
            {"start": 0.4, "end": 5.0, "cues": {"title": 0.4}, "timers": []},
            {"start": 5.35, "end": 14.0, "cues": {"q": 5.35, "ans": 11.5}, "timers": [(6.0, 11.0)]},
        ],
    }
    summary = build_lesson_cues_summary(lesson, timeline, DEFAULT_STYLE, "chai_hybrid")
    assert summary["slide_count"] == 2
    assert summary["valid"] is True
    assert summary["total_cues"] >= 4
    assert summary["scenes"][0]["slide_id"] == "intro"
    assert summary["scenes"][0]["has_practice_pause"] is False
    assert summary["scenes"][1]["slide_id"] == "mcq1"
    assert summary["scenes"][1]["has_practice_pause"] is True
    assert summary["scenes"][1]["fingerprint"]


def test_run_v2_qa_checks_catches_g1a_number_mismatch_and_honest_g1b(tmp_path: Path, monkeypatch: Any):
    from types import SimpleNamespace

    from vlp.audio import local_asr

    monkeypatch.setenv("VLP_ASR_MODEL", str(tmp_path))
    # Regression case: displayed 5491 vs spoken 4491
    lesson_data = {
        "episode": "g1a-mismatch",
        "language": "mr",
        "theme": "chai_hybrid",
        "slides": [
            {
                "id": "s1",
                "kind": "concept",
                "title": "संख्या ५४९१",
                "bullets": ["उत्तर ५४९१"],
                "say": ["आपली संख्या ४४९१ आहे."],
            }
        ],
    }
    p = tmp_path / "lesson.json"
    p.write_text(json.dumps(lesson_data, ensure_ascii=False), encoding="utf-8")
    lesson = Lesson.load(p)

    # Without final.wav, G1b MUST be BLOCKED (never a false pass)
    ep_dir = tmp_path / "ep"
    ep_dir.mkdir()
    qa_missing = run_v2_qa_checks(ep_dir, lesson, DEFAULT_STYLE)
    assert qa_missing["g1a_numeric"]["status"] == "FAIL"
    assert qa_missing["g1a_numeric"]["finding_count"] >= 1
    assert qa_missing["g1b_voice_sync"]["status"] == "BLOCKED"
    assert qa_missing["g1b_voice_sync"]["audio_checked"] is False

    # A WAV and script-derived captions are not a transcript of the rendered speech.
    _write_tone_wav(ep_dir / "work" / "final.wav", duration_s=2.0)
    (ep_dir / "captions.srt").write_text(
        "1\n00:00:00,000 --> 00:00:01,800\nआपली संख्या ४४९१ आहे.\n",
        encoding="utf-8",
    )
    cues = parse_srt_cues(ep_dir / "captions.srt")
    assert len(cues) == 1 and cues[0]["start_ms"] == 0 and cues[0]["end_ms"] == 1800

    qa_with_audio = run_v2_qa_checks(ep_dir, lesson, DEFAULT_STYLE)
    assert qa_with_audio["g1b_voice_sync"]["audio_checked"] is True
    assert qa_with_audio["g1b_voice_sync"]["status"] == "BLOCKED"
    assert qa_with_audio["g1b_voice_sync"]["transcript_source"] is None
    assert qa_with_audio["g1b_voice_sync"]["asr"]["status"] == "missing_model"

    for name in ("model.bin", "tokenizer.json"):
        (tmp_path / name).touch()

    def decode(audio: Any, **options: Any):
        assert len(audio) == 32000
        assert options["language"] == "mr"
        return iter([SimpleNamespace(text="123")]), None

    monkeypatch.setattr(local_asr, "_model", lambda _: SimpleNamespace(transcribe=decode))
    result = run_v2_qa_checks(ep_dir, lesson, DEFAULT_STYLE)["g1b_voice_sync"]
    assert result["transcript_source"] == "asr:faster_whisper"
    assert result["asr"]["text"] == "123"
    assert any(d["code"] == "SPOKEN_DISPLAYED_NUMBER_MISMATCH" for d in result["defects"])

    def broken():
        yield SimpleNamespace(text="123")
        raise RuntimeError("decode failed")

    for segments, status in [(broken(), "error"), (iter([]), "no_speech")]:
        backend = SimpleNamespace(transcribe=lambda *a, data=segments, **kw: (data, None))
        monkeypatch.setattr(local_asr, "_model", lambda _, model=backend: model)
        result = run_v2_qa_checks(ep_dir, lesson, DEFAULT_STYLE)["g1b_voice_sync"]
        assert result["status"] == "BLOCKED"
        assert result["transcript_source"] is None
        assert result["asr"]["status"] == status


def test_rerender_dirty_chunks_workflow_handles_unlinked_and_rendered_episodes(tmp_path: Path, monkeypatch: Any):
    lesson_path = tmp_path / "lessons" / "ep01.json"
    lesson_path.parent.mkdir(parents=True)
    lesson_data = {
        "episode": "ep01",
        "language": "mr",
        "theme": "chai_hybrid",
        "slides": [
            {
                "id": "intro",
                "kind": "hook",
                "title": "जुने शीर्षक",
                "bullets": ["बिंदू एक"],
                "say": ["@title जुने शीर्षक"],
            }
        ],
    }
    lesson_path.write_text(json.dumps(lesson_data, ensure_ascii=False), encoding="utf-8")

    # Apply a guarded edit first
    from vlp.dashboard.slide_editor import compute_lesson_revision

    rev = compute_lesson_revision(lesson_data)
    edit_res = save_slide_edit_workflow(
        lesson_path,
        "intro",
        {"title": "नवीन शीर्षक"},
        rev,
    )
    assert "intro" in edit_res["dirty_chunk_ids"]

    # Standalone / unlinked project returns honest not_linked status
    class _EmptyProject:
        def series_list(self) -> list[Any]:
            return []

    unlinked = rerender_dirty_chunks_workflow(_EmptyProject(), lesson_path, edit_res["dirty_chunk_ids"])
    assert unlinked["rerendered"] is False
    assert unlinked["status"] == "not_linked"
    assert unlinked["approve_enabled"] is False and unlinked["signoff_enabled"] is False

    # Linked & rendered episode triggers targeted chunk re-render + restitch
    render_calls: list[dict[str, Any]] = []

    class _FakeEp:
        state = "rendered"

        def at_least(self, target: str) -> bool:
            return target in {"reviewed", "rendered"}

    class _FakeStoreCtx:
        def __enter__(self) -> _FakeStoreCtx:
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def episode(self, ep_id: str) -> _FakeEp:
            return _FakeEp()

    class _FakeStore:
        def open(self, read_only: bool = False) -> _FakeStoreCtx:
            return _FakeStoreCtx()

    class _FakePipeline:
        def __init__(self, series: Any) -> None:
            self.store = _FakeStore()

        def sync(self, ep: Any) -> None:
            return None

        def render(self, ep_id: str, *, chunk: list[str] | None = None, no_stitch: bool = False) -> dict[str, Any]:
            render_calls.append({"ep_id": ep_id, "chunk": chunk, "no_stitch": no_stitch})
            return {"rendered": chunk or ["intro"], "reused": ["s2", "s3"], "stitched": not no_stitch}

    class _FakeSeries:
        key = "class4-mr"
        data = {"episodes": [{"id": "ep01"}]}

        def lesson_path(self, ep_id: str) -> Path:
            return lesson_path

    class _FakeProject:
        def series(self, key: str) -> _FakeSeries:
            return _FakeSeries()

        def series_list(self) -> list[_FakeSeries]:
            return [_FakeSeries()]

    import vlp.pipeline as pipeline_mod

    monkeypatch.setattr(pipeline_mod, "Pipeline", _FakePipeline)
    res = rerender_dirty_chunks_workflow(
        _FakeProject(),
        lesson_path,
        edit_res["dirty_chunk_ids"],
        series_key="class4-mr",
        episode_id="ep01",
    )
    assert res["rerendered"] is True
    assert res["status"] == "updated"
    assert res["rendered_chunks"] == ["intro"]
    assert res["reused_chunks"] == ["s2", "s3"]
    assert res["stitched"] is True
    assert render_calls == [{"ep_id": "ep01", "chunk": ["intro"], "no_stitch": False}]
