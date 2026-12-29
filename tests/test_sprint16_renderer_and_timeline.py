"""Sprint 16 Branch A: D1 renderer comparison harness and D2 timeline/cue contracts."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Any

import pytest

from vlp.lessons.pedagogy_plan import PedagogyBeat, SemanticCue, VisualIntent
from vlp.util import sha256_json
from vlp.visuals import renderer_benchmark as rb
from vlp.visuals import timeline_cues as tc

SHA_RE = re.compile(r"^[0-9a-f]{64}$")


# ===========================================================================
# D1 renderer benchmark
# ===========================================================================


def test_default_candidates_registry() -> None:
    ids = [c.candidate_id for c in rb.DEFAULT_CANDIDATES]
    assert ids == list(rb.CANDIDATE_IDS) == ["pillow_ffmpeg", "ffmpeg_filtergraph", "hyperframes", "manim"]
    by_id = {c.candidate_id: c for c in rb.DEFAULT_CANDIDATES}
    assert by_id["pillow_ffmpeg"].requires_d6_approval is False
    assert by_id["ffmpeg_filtergraph"].requires_d6_approval is False
    assert by_id["hyperframes"].requires_d6_approval is True
    assert by_id["manim"].requires_d6_approval is True
    assert by_id["hyperframes"].licence.startswith("Apache-2.0")
    assert by_id["manim"].licence == "MIT"
    for c in rb.DEFAULT_CANDIDATES:
        assert c.supports_legacy_fallback is True
        assert c.supports_windows_cpu and c.supports_linux_cpu
        assert set(c.to_dict()) == {
            "candidate_id", "display_name", "licence", "requires_d6_approval", "supports_windows_cpu",
            "supports_linux_cpu", "supports_devanagari", "supports_incremental_chunks",
            "supports_legacy_fallback", "binary_or_module_probe", "notes",
        }


def test_default_cases_cover_subjects_and_media() -> None:
    cases = rb.build_default_benchmark_cases()
    assert len(cases) >= 6
    subjects = {c.subject for c in cases}
    assert {"mathematics", "english", "iq", "science", "marathi_poetry"} <= subjects
    assert {c.medium for c in cases} == {"mr", "en", "hi"}
    assert any(c.has_devanagari for c in cases) and any(not c.has_devanagari for c in cases)
    assert any(c.has_practice_reveal for c in cases)
    assert any(c.has_svg_diagram for c in cases)
    assert len({c.scene_id for c in cases}) == len(cases)


STRICT_FIELDS = {
    "candidate_id", "scene_id", "availability", "elapsed_ms", "devanagari_ok",
    "incremental_chunk_ok", "fallback_available", "renderer_fingerprint", "notes",
}


def _by(report: rb.RendererComparisonReport, cid: str) -> list[rb.CandidateMeasurement]:
    return [m for m in report.measurements if m.candidate_id == cid]


def test_report_shape_and_matrix_complete() -> None:
    rep = rb.run_renderer_comparison()
    d = rep.to_dict()
    assert set(d) == {
        "schema_version", "candidates", "cases", "measurements", "recommended_default",
        "d6_pending_candidates", "config_digest", "warnings",
    }
    assert len(rep.measurements) == len(rep.candidates) * len(rep.cases)
    for m in d["measurements"]:
        assert set(m) == STRICT_FIELDS
        assert m["availability"] in rb.AVAILABILITY_STATES
        assert SHA_RE.match(m["renderer_fingerprint"])
    assert SHA_RE.match(rep.config_digest)
    json.dumps(d, ensure_ascii=False)


def test_baseline_available_with_real_timing_and_devanagari() -> None:
    rep = rb.run_renderer_comparison()
    for m in _by(rep, "pillow_ffmpeg"):
        assert m.availability == "available"
        assert m.elapsed_ms is not None and m.elapsed_ms >= 0
        assert m.incremental_chunk_ok is True
        assert m.fallback_available is True
    deva = [m for m in _by(rep, "pillow_ffmpeg") if m.scene_id != "nonnum-english-vocab"
            and m.scene_id != "numeric-english-steps"]
    assert all(m.devanagari_ok is True for m in deva)
    latin = [m for m in _by(rep, "pillow_ffmpeg") if m.scene_id in {"nonnum-english-vocab", "numeric-english-steps"}]
    assert all(m.devanagari_ok is None for m in latin)


def test_ffmpeg_filtergraph_devanagari_honestly_false_when_available() -> None:
    rep = rb.run_renderer_comparison()
    ms = _by(rep, "ffmpeg_filtergraph")
    if ms[0].availability == "available":
        assert all(m.devanagari_ok is False for m in ms if m.scene_id.endswith(("-mr", "-hi")) or "marathi" in m.scene_id)
    else:
        assert all(m.elapsed_ms is None for m in ms)


REQUIRED_D6 = {c.candidate_id for c in rb.DEFAULT_CANDIDATES if c.requires_d6_approval}


def test_unapproved_candidates_never_measured() -> None:
    rep = rb.run_renderer_comparison()
    assert set(rep.d6_pending_candidates) == REQUIRED_D6
    for cid in REQUIRED_D6:
        for m in _by(rep, cid):
            assert m.availability in {"unavailable_binary_missing", "unavailable_unapproved_dependency"}
            assert m.elapsed_ms is None
            assert m.devanagari_ok is None
            assert m.incremental_chunk_ok is False


def test_installed_but_unapproved_reports_unapproved_dependency() -> None:
    rep = rb.run_renderer_comparison(probe_overrides={"manim": {"installed": True}})
    ms = _by(rep, "manim")
    assert all(m.availability == "unavailable_unapproved_dependency" and m.elapsed_ms is None for m in ms)
    assert "manim" in rep.d6_pending_candidates


def test_approved_but_missing_reports_binary_missing() -> None:
    rep = rb.run_renderer_comparison(
        probe_overrides={"hyperframes": {"installed": False, "d6_approved": True}}
    )
    assert all(m.availability == "unavailable_binary_missing" for m in _by(rep, "hyperframes"))
    assert "hyperframes" not in rep.d6_pending_candidates


def test_missing_baseline_binary_reports_unavailable_and_no_fallback() -> None:
    rep = rb.run_renderer_comparison(probe_overrides={"pillow_ffmpeg": {"installed": False}})
    assert all(m.availability == "unavailable_binary_missing" and m.elapsed_ms is None
               for m in _by(rep, "pillow_ffmpeg"))
    assert all(m.fallback_available is False for m in rep.measurements)
    assert any("fallback unavailable" in w for w in rep.warnings)


def test_real_probe_matches_machine() -> None:
    import importlib.util
    import shutil

    by_id = {c.candidate_id: c for c in rb.DEFAULT_CANDIDATES}
    assert rb.probe_candidate_installed(by_id["ffmpeg_filtergraph"]) == (shutil.which("ffmpeg") is not None)
    assert rb.probe_candidate_installed(by_id["manim"]) == (importlib.util.find_spec("manim") is not None)


def test_injected_dry_run_is_used_only_for_available() -> None:
    calls: list[tuple[str, str]] = []

    def fake(cand: rb.RendererCandidate, case: rb.SceneBenchmarkCase) -> dict[str, Any]:
        calls.append((cand.candidate_id, case.scene_id))
        return {"ok": True}

    rep = rb.run_renderer_comparison(
        probe_overrides={
            "pillow_ffmpeg": {"dry_run_fn": fake, "check_devanagari": False},
            "manim": {"dry_run_fn": fake, "installed": True},
        }
    )
    assert {c for c, _ in calls} == {"pillow_ffmpeg"}
    assert len(calls) == len(rep.cases)
    assert all(m.elapsed_ms is None for m in _by(rep, "manim"))


def test_measurement_rejects_timing_for_unavailable() -> None:
    with pytest.raises(rb.RendererBenchmarkError):
        rb.CandidateMeasurement("manim", "s", "unavailable_binary_missing", 1.0, None, False, True, "a" * 64)
    with pytest.raises(rb.RendererBenchmarkError):
        rb.CandidateMeasurement("manim", "s", "bogus", None, None, False, True, "a" * 64)


def test_recommended_default_is_baseline_without_evidence() -> None:
    assert rb.run_renderer_comparison().recommended_default == "pillow_ffmpeg"


def _evidence(ms: float, **kw: Any) -> dict[str, Any]:
    base = {"kind": "real_render", "render_ms": ms, "scenes_identical": True,
            "quality_not_worse": True, "devanagari_ok": True}
    base.update(kw)
    return base


def test_unapproved_candidate_evidence_is_ignored() -> None:
    rep = rb.run_renderer_comparison(probe_overrides={
        "manim": {"installed": True, "evidence": _evidence(10)},
        "pillow_ffmpeg": {"evidence": _evidence(1000)},
    })
    assert rep.recommended_default == "pillow_ffmpeg"
    assert any("evidence ignored" in w for w in rep.warnings)


def test_approved_candidate_beats_baseline_only_with_real_evidence() -> None:
    approved = {"installed": True, "d6_approved": True, "check_devanagari": False}
    rep = rb.run_renderer_comparison(probe_overrides={
        "manim": {**approved, "evidence": _evidence(900)},
        "pillow_ffmpeg": {"evidence": _evidence(1000)},
    })
    assert rep.recommended_default == "manim"

    # dry-run evidence kind is not real render evidence
    rep = rb.run_renderer_comparison(probe_overrides={
        "manim": {**approved, "evidence": _evidence(10, kind="dry_run")},
        "pillow_ffmpeg": {"evidence": _evidence(1000)},
    })
    assert rep.recommended_default == "pillow_ffmpeg"

    # no baseline evidence -> cannot claim beating it
    rep = rb.run_renderer_comparison(probe_overrides={"manim": {**approved, "evidence": _evidence(10)}})
    assert rep.recommended_default == "pillow_ffmpeg"

    # slower than 2x baseline
    rep = rb.run_renderer_comparison(probe_overrides={
        "manim": {**approved, "evidence": _evidence(2500, quality_better=True)},
        "pillow_ffmpeg": {"evidence": _evidence(1000)},
    })
    assert rep.recommended_default == "pillow_ffmpeg"

    # Devanagari not confirmed
    rep = rb.run_renderer_comparison(probe_overrides={
        "manim": {**approved, "evidence": _evidence(500, devanagari_ok=False)},
        "pillow_ffmpeg": {"evidence": _evidence(1000)},
    })
    assert rep.recommended_default == "pillow_ffmpeg"


def test_renderer_fingerprint_canonical_and_sensitive() -> None:
    a = rb.compute_renderer_fingerprint("pillow_ffmpeg", {"fps": 24, "theme": "studio"})
    b = rb.compute_renderer_fingerprint("pillow_ffmpeg", {"theme": "studio", "fps": 24})
    assert a == b == sha256_json({"renderer_id": "pillow_ffmpeg", "config": {"fps": 24, "theme": "studio"}})
    assert a != rb.compute_renderer_fingerprint("pillow_ffmpeg", {"fps": 30, "theme": "studio"})
    assert a != rb.compute_renderer_fingerprint("ffmpeg_filtergraph", {"fps": 24, "theme": "studio"})
    assert rb.compute_renderer_fingerprint("x", None) == rb.compute_renderer_fingerprint("x", {})
    with pytest.raises(rb.RendererBenchmarkError):
        rb.compute_renderer_fingerprint("", {})


def test_config_digest_deterministic_and_changes_with_overrides() -> None:
    a = rb.run_renderer_comparison().config_digest
    b = rb.run_renderer_comparison().config_digest
    assert a == b
    c = rb.run_renderer_comparison(probe_overrides={"manim": {"installed": True}}).config_digest
    assert c != a


def test_case_mapping_input_and_invalid_inputs() -> None:
    rep = rb.run_renderer_comparison(cases=[{
        "scene_id": "x", "subject": "english", "medium": "English", "title": "Hi", "duration_ms": 5000,
        "layout_family": "concept_split",
    }])
    assert rep.cases[0].medium == "en"
    assert len(rep.measurements) == 4
    with pytest.raises(rb.RendererBenchmarkError):
        rb.run_renderer_comparison(cases=[])
    with pytest.raises(rb.RendererBenchmarkError):
        rb.run_renderer_comparison(candidates=[])
    with pytest.raises(rb.RendererBenchmarkError):
        rb.SceneBenchmarkCase("s", "iq", "fr", "t", False, False, False, 1000, "concept_split")
    with pytest.raises(rb.RendererBenchmarkError):
        rb.SceneBenchmarkCase("s", "iq", "en", "t", False, False, False, 0, "concept_split")
    with pytest.raises(rb.RendererBenchmarkError):
        rb.SceneBenchmarkCase("s", "iq", "en", "t", False, False, False, 10, "nope")
    dup = rb.build_default_benchmark_cases()[0]
    with pytest.raises(rb.RendererBenchmarkError):
        rb.run_renderer_comparison(cases=[dup, dup])


# ===========================================================================
# D2 timeline cues
# ===========================================================================

CONCEPT = {
    "beat_id": "b-concept",
    "stage": "concept",
    "title": "स्थानिक किंमत",
    "teaching_text": "३४५ म्हणजे तीनशे. चाळीस आणि पाच. मिळून तीनशे पंचेचाळीस.",
    "visual_intent": {"kind": "diagram"},
    "subject": "mathematics",
    "medium": "marathi",
}
PRACTICE = {
    "beat_id": "b-practice",
    "stage": "practice",
    "title": "सराव",
    "q": "पुढील संख्या कोणती? २, ४, ६, ?",
    "answer_text": "८",
    "rationale": "प्रत्येक वेळी दोनने वाढते.",
    "subject": "iq",
    "medium": "mr",
}
ENGLISH = {
    "beat_id": "b-en",
    "stage": "concept",
    "title": "Synonyms",
    "teaching_text": "Big and large mean the same.",
    "subject": "english",
    "medium": "en",
}


def _kinds(tl: tc.SceneTimeline) -> list[str]:
    return [c.kind for c in tl.cues]


def test_progressive_timeline_structure_and_tiling() -> None:
    tl = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000)
    assert _kinds(tl) == ["title_intro", "diagram_reveal", "concept_step", "concept_step", "concept_step", "highlight"]
    assert tl.cues[0].start_ms == 0
    assert tl.cues[-1].end_ms == tl.total_duration_ms == 12000
    for a, b in zip(tl.cues, tl.cues[1:], strict=False):
        assert a.end_ms == b.start_ms
    assert tl.medium == "mr" and tl.subject == "mathematics"
    assert tl.practice_schedule is None and tl.fallback_used is False
    assert tl.renderer_id == "pillow_ffmpeg"
    assert tc.validate_scene_timeline(tl) == []
    assert tl.warnings == ()
    prog = [c.progressive_index for c in tl.cues if c.kind in {"diagram_reveal", "concept_step"}]
    assert prog == sorted(prog) and prog[0] == 1


def test_pedagogy_beat_object_input_and_recap() -> None:
    beat = PedagogyBeat(
        beat_id="r1", stage="recap", role="recap", title="उजळणी",
        teaching_text="पहिला मुद्दा. दुसरा मुद्दा.",
        visual_intent=VisualIntent(kind="structured_text"),
        cues=[SemanticCue("c1", "reading", "पहिला", 3)],
    )
    tl = tc.build_scene_timeline(beat, audio_duration_ms=9000)
    assert "recap_point" in _kinds(tl)
    assert "diagram_reveal" not in _kinds(tl)
    assert tl.beat_id == "r1"
    assert tc.validate_scene_timeline(tl) == []


def test_english_no_title_and_single_step() -> None:
    tl = tc.build_scene_timeline({**ENGLISH, "title": ""}, audio_duration_ms=6000)
    assert _kinds(tl) == ["concept_step"]
    assert tl.medium == "en"
    assert tc.validate_scene_timeline(tl) == []


def test_timeline_deterministic() -> None:
    a = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000).to_dict()
    b = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000).to_dict()
    assert a == b


def test_practice_schedule_order_and_pause() -> None:
    tl = tc.build_scene_timeline(PRACTICE, audio_duration_ms=14000)
    assert _kinds(tl) == ["title_intro", "practice_prompt", "practice_pause", "answer_reveal", "rationale"]
    s = tl.practice_schedule
    assert s is not None
    assert s.prompt_start_ms < s.pause_start_ms < s.pause_end_ms <= s.reveal_start_ms < s.rationale_start_ms
    assert s.rationale_start_ms < s.rationale_end_ms == 14000
    assert s.pause_end_ms - s.pause_start_ms == 3000
    assert s.validate() == []
    assert tl.cues[-1].end_ms == 14000
    assert tc.validate_scene_timeline(tl) == []
    d = tl.to_dict()
    assert set(d) == {
        "schema_version", "scene_id", "beat_id", "subject", "medium", "total_duration_ms", "cues",
        "captions", "practice_schedule", "renderer_id", "fallback_used", "fingerprint", "warnings",
    }
    assert set(d["cues"][0]) == {
        "cue_id", "kind", "start_ms", "end_ms", "label", "target_region", "progressive_index", "editable", "metadata",
    }


def test_practice_custom_pause_and_detection_by_question() -> None:
    tl = tc.build_scene_timeline({**PRACTICE, "stage": "concept"}, audio_duration_ms=16000, practice_pause_ms=4000)
    assert tl.practice_schedule is not None
    assert tl.practice_schedule.pause_end_ms - tl.practice_schedule.pause_start_ms == 4000
    no_title = tc.build_scene_timeline({**PRACTICE, "title": ""}, audio_duration_ms=12000)
    assert _kinds(no_title)[0] == "practice_prompt"


def test_practice_short_audio_reduces_pause_and_flags() -> None:
    tl = tc.build_scene_timeline(PRACTICE, audio_duration_ms=6000)
    assert tl.cues[-1].end_ms == 6000
    assert any("practice pause reduced" in w for w in tl.warnings)
    assert any("pause too short" in w for w in tl.warnings)


def test_short_progressive_audio_flags_unreadable_dwell() -> None:
    tl = tc.build_scene_timeline(CONCEPT, audio_duration_ms=1500)
    assert tl.cues[-1].end_ms == 1500
    assert any("below readable minimum" in w for w in tl.warnings)


def test_semantic_cue_hints_flag_trailing_padding() -> None:
    beat = {**CONCEPT, "cues": [{"cue_id": "c1", "kind": "reading", "seconds": 4},
                               {"cue_id": "c2", "kind": "observation", "seconds": 4}]}
    ok = tc.build_scene_timeline(beat, audio_duration_ms=8500)
    assert not any("trailing padding" in w for w in ok.warnings)
    padded = tc.build_scene_timeline(beat, audio_duration_ms=12000)
    assert any("trailing padding" in w for w in padded.warnings)
    # cues still tile the audio; the padding is flagged, not hidden
    assert padded.cues[-1].end_ms == 12000




def test_invalid_build_inputs() -> None:
    for bad in (0, -5):
        with pytest.raises(tc.TimelineCueError):
            tc.build_scene_timeline(CONCEPT, audio_duration_ms=bad)
    with pytest.raises(tc.TimelineCueError):
        tc.build_scene_timeline(CONCEPT, audio_duration_ms=1.5)  # type: ignore[arg-type]
    with pytest.raises(tc.TimelineCueError):
        tc.build_scene_timeline(CONCEPT, audio_duration_ms=True)
    with pytest.raises(tc.TimelineCueError):
        tc.build_scene_timeline(CONCEPT, audio_duration_ms=5000, practice_pause_ms=-1)
    with pytest.raises(tc.TimelineCueError):
        tc.build_scene_timeline(CONCEPT, audio_duration_ms=5000, renderer_id="")
    with pytest.raises(tc.TimelineCueError):
        tc.build_scene_timeline("nope", audio_duration_ms=5000)  # type: ignore[arg-type]
    with pytest.raises(tc.TimelineCueError):
        tc.build_legacy_fallback_timeline(CONCEPT, audio_duration_ms=0)


def test_legacy_fallback_timeline() -> None:
    tl = tc.build_legacy_fallback_timeline(PRACTICE, audio_duration_ms=7000)
    assert tl.fallback_used is True
    assert _kinds(tl) == ["legacy_static"]
    assert tl.cues[0].start_ms == 0 and tl.cues[0].end_ms == 7000
    assert tl.cues[0].editable is False
    assert tl.renderer_id == "pillow_ffmpeg"
    assert tl.practice_schedule is None
    assert tc.validate_scene_timeline(tl) == []
    rich = tc.build_scene_timeline(PRACTICE, audio_duration_ms=7000)
    assert rich.fingerprint.combined_digest != tl.fingerprint.combined_digest


def test_cue_roundtrip() -> None:
    tl = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000)
    for c in tl.cues:
        assert tc.CueEvent.from_dict(c.to_dict()) == c
    assert len(tc.CUE_KINDS) == 10


# --- validation edge cases -------------------------------------------------


def _refresh(tl: tc.SceneTimeline) -> tc.SceneTimeline:
    fp = tc.compute_chunk_fingerprint(CONCEPT, "", tl.cues, tl.renderer_id, None, chunk_id=tl.fingerprint.chunk_id)
    return replace(tl, fingerprint=fp)


def test_validate_detects_overlap_gap_bounds_and_padding() -> None:
    tl = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000)
    cues = list(tl.cues)

    overlap = _refresh(replace(tl, cues=tuple([cues[0], replace(cues[1], start_ms=cues[1].start_ms - 100), *cues[2:]])))
    assert any("overlaps" in i for i in tc.validate_scene_timeline(overlap))

    gap = _refresh(replace(tl, cues=tuple([cues[0], replace(cues[1], start_ms=cues[1].start_ms + 100), *cues[2:]])))
    assert any("gap" in i for i in tc.validate_scene_timeline(gap))

    oob = _refresh(replace(tl, cues=tuple([*cues[:-1], replace(cues[-1], end_ms=12500)])))
    assert any("out of bounds" in i for i in tc.validate_scene_timeline(oob))

    padded = _refresh(replace(tl, cues=tuple([*cues[:-1], replace(cues[-1], end_ms=11000)])))
    assert any("trailing padding" in i for i in tc.validate_scene_timeline(padded))

    small_tail = _refresh(replace(tl, cues=tuple([*cues[:-1], replace(cues[-1], end_ms=11500)])))
    assert not any("trailing padding" in i for i in tc.validate_scene_timeline(small_tail))

    late = _refresh(replace(tl, cues=tuple([replace(cues[0], start_ms=50), *cues[1:]])))
    assert any("instead of 0" in i for i in tc.validate_scene_timeline(late))

    empty = replace(tl, cues=())
    assert any("no cues" in i for i in tc.validate_scene_timeline(empty))

    unknown = _refresh(replace(tl, cues=tuple([replace(cues[0], kind="sparkle"), *cues[1:]])))
    assert any("unknown kind" in i for i in tc.validate_scene_timeline(unknown))

    dup = _refresh(replace(tl, cues=tuple([cues[0], replace(cues[1], cue_id=cues[0].cue_id), *cues[2:]])))
    assert any("duplicate cue_id" in i for i in tc.validate_scene_timeline(dup))

    zero = _refresh(replace(tl, cues=tuple([replace(cues[0], end_ms=cues[0].start_ms), *cues[1:]])))
    assert any("after start_ms" in i for i in tc.validate_scene_timeline(zero))


def test_validate_detects_bad_practice_order_and_stale_fingerprint() -> None:
    tl = tc.build_scene_timeline(PRACTICE, audio_duration_ms=14000)
    s = tl.practice_schedule
    assert s is not None
    bad = replace(tl, practice_schedule=replace(s, pause_end_ms=s.pause_start_ms - 10))
    assert any("order invalid" in i for i in tc.validate_scene_timeline(bad))
    mismatch = replace(tl, practice_schedule=replace(s, rationale_end_ms=s.rationale_end_ms - 5))
    assert any("does not match practice schedule" in i for i in tc.validate_scene_timeline(mismatch))
    no_sched = replace(tl, practice_schedule=None)
    assert any("without a practice schedule" in i for i in tc.validate_scene_timeline(no_sched))

    edited = replace(tl, cues=tuple([replace(tl.cues[0], label="edited"), *tl.cues[1:]]))
    assert any("stale after edit" in i for i in tc.validate_scene_timeline(edited))

    broken_fp = replace(tl, fingerprint=replace(tl.fingerprint, asset_digest="xyz"))
    assert any("asset_digest is not a valid SHA-256" in i for i in tc.validate_scene_timeline(broken_fp))

    fb = tc.build_legacy_fallback_timeline(PRACTICE, audio_duration_ms=7000)
    assert any("fallback_used is False" in i for i in tc.validate_scene_timeline(replace(fb, fallback_used=False)))


def test_practice_schedule_validation_messages() -> None:
    s = tc.PracticeRevealSchedule(0, 2000, 5000, 5000, 7000, 9000)
    assert s.validate() == []
    assert tc.PracticeRevealSchedule.from_dict(s.to_dict()) == s
    assert any("prompt dwell" in i for i in tc.PracticeRevealSchedule(0, 500, 4000, 4000, 6000, 8000).validate())
    assert any("pause too short" in i for i in tc.PracticeRevealSchedule(0, 2000, 3000, 3000, 5000, 8000).validate())
    assert any("reveal dwell" in i for i in tc.PracticeRevealSchedule(0, 2000, 5000, 5000, 5500, 8000).validate())
    assert any("rationale dwell" in i for i in tc.PracticeRevealSchedule(0, 2000, 5000, 5000, 7000, 7500).validate())
    assert any("order invalid" in i for i in tc.PracticeRevealSchedule(0, 2000, 5000, 4500, 7000, 9000).validate())


# --- captions --------------------------------------------------------------


def test_caption_sync_links_and_preserves_devanagari() -> None:
    tl = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000)
    text = "क्षेत्रफळ ३४५ आणि क्ष त्र ज्ञ"
    caps = [
        {"segment_id": "c1", "start_ms": 100, "end_ms": 1400, "text": text, "medium": "mr"},
        {"start_ms": tl.cues[2].start_ms + 10, "end_ms": tl.cues[2].end_ms - 10, "text": "चाळीस", "medium": "Marathi"},
    ]
    synced, warns = tc.sync_captions_to_cues(tl.cues, caps)
    assert warns == []
    assert synced[0].cue_id == tl.cues[0].cue_id
    assert synced[0].text == text
    assert synced[0].spoken_numbers == ("३४५",)
    assert synced[1].cue_id == tl.cues[2].cue_id
    assert synced[1].segment_id == "cap02"
    assert synced[1].medium == "mr"


def test_caption_sync_drift_warnings() -> None:
    cues = (
        tc.CueEvent("a", "title_intro", 5000, 7000, "", "title"),
        tc.CueEvent("b", "concept_step", 7000, 9000, "", "body"),
    )
    synced, warns = tc.sync_captions_to_cues(cues, [{"segment_id": "late", "start_ms": 9500, "end_ms": 9800,
                                                    "text": "x", "medium": "en"}])
    assert synced[0].cue_id == "b"
    assert any("drift 500 ms" in w for w in warns)
    _, ok = tc.sync_captions_to_cues(cues, [{"segment_id": "near", "start_ms": 9100, "end_ms": 9300,
                                            "text": "x", "medium": "en"}])
    assert ok == []
    _, lead = tc.sync_captions_to_cues(cues, [{"segment_id": "lead", "start_ms": 4000, "end_ms": 6000,
                                              "text": "x", "medium": "en"}], max_drift_ms=250)
    assert any("drift 1000 ms" in w for w in lead)
    _, loose = tc.sync_captions_to_cues(cues, [{"segment_id": "late", "start_ms": 9500, "end_ms": 9800,
                                               "text": "x", "medium": "en"}], max_drift_ms=1000)
    assert loose == []
    none_synced, none_warn = tc.sync_captions_to_cues((), [{"start_ms": 0, "end_ms": 10, "text": "t"}])
    assert none_synced[0].cue_id is None and none_warn
    with pytest.raises(tc.TimelineCueError):
        tc.sync_captions_to_cues(cues, [], max_drift_ms=-1)


def test_build_with_captions_attaches_links_and_warnings() -> None:
    caps = [{"segment_id": "s1", "start_ms": 0, "end_ms": 1500, "text": "स्थानिक किंमत"}]
    tl = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000, caption_segments=caps)
    assert tl.captions[0].cue_id == tl.cues[0].cue_id
    assert tl.captions[0].medium == "mr"
    d = tl.to_dict()["captions"][0]
    assert set(d) == {"segment_id", "start_ms", "end_ms", "text", "medium", "cue_id", "spoken_numbers"}
    bad = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000, caption_segments=[
        {"segment_id": "s2", "start_ms": 13000, "end_ms": 13500, "text": "उशीरा"}])
    assert any("drift" in w for w in bad.warnings)
    linked_bad = replace(tl, captions=(replace(tl.captions[0], cue_id="ghost"),))
    assert any("unknown cue" in i for i in tc.validate_scene_timeline(linked_bad))


# --- fingerprints & diff ---------------------------------------------------


def test_chunk_fingerprint_contract() -> None:
    tl = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000, asset_digest="ab" * 32,
                                 renderer_config={"fps": 24})
    fp = tl.fingerprint
    d = fp.to_dict()
    assert list(d) == ["chunk_id", "scene_digest", "asset_digest", "cue_digest", "renderer_digest",
                       "config_digest", "combined_digest"]
    assert all(SHA_RE.match(d[k]) for k in d if k != "chunk_id")
    assert fp.chunk_id == "b-concept"
    assert fp.asset_digest == "ab" * 32
    assert fp.scene_digest == sha256_json(CONCEPT)
    assert fp.renderer_digest == rb.compute_renderer_fingerprint("pillow_ffmpeg", {"fps": 24})
    assert fp.config_digest == sha256_json({"fps": 24})
    assert tc.ChunkFingerprint.from_dict(d) == fp
    empty_asset = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000).fingerprint
    assert SHA_RE.match(empty_asset.asset_digest)
    non_hex = tc.compute_chunk_fingerprint(CONCEPT, "asset-1", tl.cues, "pillow_ffmpeg", None)
    assert SHA_RE.match(non_hex.asset_digest)


def test_fingerprint_changes_with_each_input() -> None:
    tl = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000)
    base = tl.fingerprint
    assert tc.build_scene_timeline({**CONCEPT, "title": "बदल"}, audio_duration_ms=12000).fingerprint.scene_digest \
        != base.scene_digest
    assert tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000, asset_digest="cd" * 32).fingerprint.asset_digest \
        != base.asset_digest
    assert tc.build_scene_timeline(CONCEPT, audio_duration_ms=13000).fingerprint.cue_digest != base.cue_digest
    other_renderer = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000, renderer_id="ffmpeg_filtergraph")
    assert other_renderer.fingerprint.renderer_digest != base.renderer_digest
    other_cfg = tc.build_scene_timeline(CONCEPT, audio_duration_ms=12000, renderer_config={"fps": 30})
    assert other_cfg.fingerprint.config_digest != base.config_digest
    for other in (other_renderer, other_cfg):
        assert other.fingerprint.combined_digest != base.combined_digest
    with pytest.raises(tc.TimelineCueError):
        tc.compute_chunk_fingerprint(CONCEPT, "", tl.cues, "", None)


def test_diff_changed_chunks_all_categories() -> None:
    def fp(cid: str, dur: int) -> tc.ChunkFingerprint:
        return tc.build_scene_timeline({**CONCEPT, "beat_id": cid}, audio_duration_ms=dur).fingerprint

    prev = [fp("a", 12000), fp("b", 12000), fp("c", 12000)]
    curr = [fp("a", 12000), fp("b", 12500), fp("d", 12000)]
    assert tc.diff_changed_chunks(prev, curr) == {
        "added": ["d"], "changed": ["b"], "unchanged": ["a"], "removed": ["c"],
    }
    assert tc.diff_changed_chunks([], []) == {"added": [], "changed": [], "unchanged": [], "removed": []}

    prev_map = {f.chunk_id: f for f in prev}
    curr_map = {f.chunk_id: f.to_dict() for f in curr}
    assert tc.diff_changed_chunks(prev_map, curr_map)["changed"] == ["b"]
    digest_map_prev = {f.chunk_id: f.combined_digest for f in prev}
    digest_map_curr = {f.chunk_id: f.combined_digest for f in curr}
    assert tc.diff_changed_chunks(digest_map_prev, digest_map_curr) == {
        "added": ["d"], "changed": ["b"], "unchanged": ["a"], "removed": ["c"],
    }
    timelines_prev = [tc.build_scene_timeline({**CONCEPT, "beat_id": x}, audio_duration_ms=12000) for x in "abc"]
    assert tc.diff_changed_chunks(timelines_prev, curr)["removed"] == ["c"]
    with pytest.raises(tc.TimelineCueError):
        tc.diff_changed_chunks([fp("a", 12000), fp("a", 13000)], [])


def test_no_new_imports_outside_stdlib_and_repo() -> None:
    import ast
    import sys
    from pathlib import Path

    for mod in (rb, tc):
        tree = ast.parse(Path(mod.__file__ or "").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module.split(".")[0]]
            for n in names:
                assert n in sys.stdlib_module_names or n in {"vlp", "PIL"}, n
