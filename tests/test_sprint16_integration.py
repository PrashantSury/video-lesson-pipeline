"""Sprint 16 (Phase D, Package D4): end-to-end render / timeline / voice-QA integration tests."""

from __future__ import annotations

import ast
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

from test_sprint16_voice_sync_qa import CASES, write_wav
from vlp import sprint16_render_pipeline as s16
from vlp.sprint15_visual_pipeline import build_lesson_visual_plan
from vlp.sprint16_render_pipeline import (
    ChunkRenderPlan,
    LessonRenderPlan,
    RenderPipelineError,
    build_lesson_render_plan,
    resume_after_chunk_edit,
    validate_lesson_render_plan,
    verify_fallback_equivalence,
)
from vlp.visuals.timeline_cues import diff_changed_chunks
from vlp.visuals.visual_assets import AssetRecord, CropBounds, VisualAssetRegistry

SHA_RE = re.compile(r"^[0-9a-f]{64}$")
FP_FIELDS = ("chunk_id", "scene_digest", "asset_digest", "cue_digest", "renderer_digest", "config_digest",
             "combined_digest")
S15_FIXTURES = Path(__file__).parent / "fixtures" / "sprint15" / "diagram_specs.json"
SPECS: dict[str, dict[str, Any]] = {
    s["diagram_id"]: {k: v for k, v in s.items() if k != "expected_labels"}
    for s in json.loads(S15_FIXTURES.read_text(encoding="utf-8"))["specs"]
}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def audio_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    d = tmp_path_factory.mktemp("s16-audio")
    write_wav(d / "voiced.wav")
    write_wav(d / "silent.wav", silent=True)
    (d / "corrupt.wav").write_bytes(b"not a wav" * 8)
    (d / "zero.wav").write_bytes(b"")
    return d


def beats() -> list[dict[str, Any]]:
    return [
        {"beat_id": "b1", "stage": "concept", "title": "स्थानिक किंमत",
         "teaching_text": "३४५ म्हणजे तीनशे चाळीस आणि पाच.", "subject": "mathematics", "medium": "marathi",
         "visual_intent": "labelled_diagram", "diagram_spec": copy.deepcopy(SPECS["s15-number-line-mr"])},
        {"beat_id": "b2", "stage": "concept", "title": "Synonyms",
         "teaching_text": "Big and large mean the same.", "subject": "mathematics", "medium": "marathi"},
        {"beat_id": "b3", "stage": "concept", "title": "प्रकाशसंश्लेषण",
         "teaching_text": "वनस्पती प्रकाशसंश्लेषण करतात.", "subject": "mathematics", "medium": "marathi"},
        {"beat_id": "b4", "stage": "recap", "title": "उजळणी",
         "teaching_text": "आज आपण स्थानिक किंमत शिकलो.", "subject": "mathematics", "medium": "marathi"},
    ]


def lesson(bs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"lesson_id": "L-S16", "subject": "mathematics", "medium": "marathi", "beats": bs if bs is not None else beats()}


def track(audio_dir: Path, case: str = "clean_marathi_numeric", kind: str = "voiced", **over: Any) -> dict[str, Any]:
    c = CASES[case]
    paths = {"voiced": audio_dir / "voiced.wav", "silent": audio_dir / "silent.wav",
             "corrupt": audio_dir / "corrupt.wav", "zero": audio_dir / "zero.wav",
             "missing": audio_dir / "nope.wav"}
    t: dict[str, Any] = {
        "audio_path": str(paths[kind]) if kind != "none" else None,
        "spoken_text": c.get("spoken_text"),
        "displayed_text": c.get("displayed_text"),
        "caption_cues": copy.deepcopy(c.get("caption_cues")),
        "semantic_cues": copy.deepcopy(c.get("semantic_cues")),
        "key_terms": list(c.get("key_terms", [])),
        "transcript_source": "human",
    }
    t.update(over)
    return t


def tracks(audio_dir: Path, **over: Any) -> dict[str, Any]:
    return {b["beat_id"]: track(audio_dir, **over) for b in beats()}


def visual_plan(bs: list[dict[str, Any]] | None = None) -> Any:
    reg = VisualAssetRegistry([
        AssetRecord(asset_id="crop-ok", source_id="demo", page=1, bounds=CropBounds(0.1, 0.1, 0.4, 0.3),
                    rights_status="permitted", review_status="verified", concept_tags=["fraction"],
                    subject="mathematics", medium="mr", caption="fraction"),
    ])
    return build_lesson_visual_plan(lesson(bs), registry=reg)


def statuses(plan: LessonRenderPlan) -> dict[str, str]:
    return {c.chunk_id: c.cache_status for c in plan.chunks}


def by_id(plan: LessonRenderPlan) -> dict[str, ChunkRenderPlan]:
    return {c.chunk_id: c for c in plan.chunks}


# ---------------------------------------------------------------------------
# End-to-end D1 + D2 + D3 + D4 with Sprint 15 visual plan
# ---------------------------------------------------------------------------


def test_end_to_end_with_sprint15_visual_plan(audio_dir: Path) -> None:
    vp = visual_plan()
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir), visual_plan=vp)
    assert isinstance(plan, LessonRenderPlan)
    assert plan.lesson_id == "L-S16"
    assert [c.chunk_id for c in plan.chunks] == ["b1", "b2", "b3", "b4"]
    assert validate_lesson_render_plan(plan) == []
    frames = {f.beat_id: f for f in vp.frames}
    assert frames["b1"].visual_slot_state == "original_diagram"
    for c in plan.chunks:
        assert c.renderer_id == "pillow_ffmpeg"
        assert c.fallback_used is False
        assert c.cache_status == "miss_render"
        assert c.timeline.total_duration_ms == 6000  # measured from the synthetic WAV
        assert c.fingerprint.asset_digest == frames[c.beat_id].provenance_digest
        assert c.voiced_qa.status == "PASS", c.voiced_qa.defects
    assert plan.overall_audio_qa_status == "PASS"
    assert plan.renderer_report.recommended_default == "pillow_ffmpeg"
    json.dumps(plan.to_dict(), ensure_ascii=False)


def test_plan_dict_contract_keys(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir))
    d = plan.to_dict()
    assert {"lesson_id", "subject", "medium", "renderer_report", "chunks", "chunk_diff", "overall_audio_qa_status",
            "phase_e_fingerprints", "resource_measurement", "provenance_digest", "warnings"} <= set(d)
    assert set(d["chunks"][0]) == {
        "chunk_id", "scene_id", "beat_id", "timeline", "voiced_qa", "renderer_id", "fallback_used", "cache_status",
        "fingerprint", "resource_estimate_ms", "warnings",
    }
    assert set(d["resource_measurement"]) == {
        "wall_time_ms", "peak_rss_kb", "chunk_count", "cached_chunk_count", "rerendered_chunk_count",
        "fallback_chunk_count",
    }
    assert set(d["chunk_diff"]) == {"added", "changed", "unchanged", "removed"}


def test_sequence_of_beats_input_supported(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(beats(), audio_tracks=tracks(audio_dir))
    assert len(plan.chunks) == 4
    assert plan.subject == "mathematics"
    assert plan.lesson_id.startswith("lesson-")


def test_visual_plan_asset_digest_change_dirties_only_that_chunk(audio_dir: Path) -> None:
    vp = visual_plan()
    base = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir), visual_plan=vp)
    changed_beats = beats()
    changed_beats[0]["diagram_spec"] = copy.deepcopy(SPECS["s15-place-value-mr"])
    vp2 = visual_plan(changed_beats)
    after = resume_after_chunk_edit(base, lesson(), audio_tracks=tracks(audio_dir), visual_plan=vp2)
    f1 = {f.beat_id: f.provenance_digest for f in vp.frames}
    f2 = {f.beat_id: f.provenance_digest for f in vp2.frames}
    assert f1["b1"] != f2["b1"]
    assert statuses(after)["b1"] == "dirty_rerender"
    for cid in ("b2", "b3", "b4"):
        assert statuses(after)[cid] == "hit_cached"


def test_missing_visual_frame_warns(audio_dir: Path) -> None:
    vp = visual_plan()
    extra = [*beats(), {"beat_id": "b5", "stage": "concept", "title": "x", "teaching_text": "y"}]
    plan = build_lesson_render_plan(lesson(extra), audio_tracks=tracks(audio_dir), visual_plan=vp)
    assert any("no Sprint 15 visual frame" in w for w in by_id(plan)["b5"].warnings)


def test_blocked_crop_surfaced_in_chunk_warnings(audio_dir: Path) -> None:
    bs = beats()
    bs[1] = {"beat_id": "b2", "stage": "concept", "title": "पाठ्यपुस्तक आकृती", "visual_intent": "source_excerpt",
             "on_screen_text": "चित्र", "teaching_text": "चित्र पाहा", "asset_id": "crop-pending"}
    vp = build_lesson_visual_plan(
        lesson(bs),
        registry=VisualAssetRegistry([
            AssetRecord(asset_id="crop-pending", source_id="demo", page=1, bounds=CropBounds(0.1, 0.1, 0.4, 0.3),
                        rights_status="permitted", review_status="pending_human_review", concept_tags=["x"],
                        subject="mathematics", medium="mr", caption="x"),
        ]),
    )
    plan = build_lesson_render_plan(lesson(bs), audio_tracks=tracks(audio_dir), visual_plan=vp)
    frame = {f.beat_id: f for f in vp.frames}["b2"]
    assert frame.visual_slot_state == "blocked_unverified_crop"
    assert any("blocked_unverified_crop" in w for w in by_id(plan)["b2"].warnings)


# ---------------------------------------------------------------------------
# Strict no-false-audio-pass
# ---------------------------------------------------------------------------


def test_clean_voiced_passes(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir))
    assert plan.overall_audio_qa_status == "PASS"


@pytest.mark.parametrize("case", ["clean_english_non_numeric", "cross_script_match"])
def test_clean_other_cases_pass(audio_dir: Path, case: str) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir, case=case))
    assert plan.overall_audio_qa_status == "PASS", [c.voiced_qa.defects for c in plan.chunks]


def test_no_audio_tracks_blocked(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson())
    assert plan.overall_audio_qa_status == "BLOCKED"
    assert all(c.voiced_qa.status == "BLOCKED" for c in plan.chunks)


@pytest.mark.parametrize("kind", ["missing", "none"])
def test_missing_audio_blocked(audio_dir: Path, kind: str) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir, kind=kind))
    assert plan.overall_audio_qa_status == "BLOCKED"


def test_one_missing_chunk_blocks_lesson(audio_dir: Path) -> None:
    t = tracks(audio_dir)
    t["b3"] = track(audio_dir, kind="missing")
    plan = build_lesson_render_plan(lesson(), audio_tracks=t)
    assert by_id(plan)["b3"].voiced_qa.status == "BLOCKED"
    assert plan.overall_audio_qa_status == "BLOCKED"


def test_silent_wav_fails(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir, kind="silent"))
    assert plan.overall_audio_qa_status == "FAIL"
    assert all(c.voiced_qa.status == "FAIL" for c in plan.chunks)


@pytest.mark.parametrize("kind", ["corrupt", "zero"])
def test_corrupt_or_zero_byte_fails(audio_dir: Path, kind: str) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir, kind=kind))
    assert plan.overall_audio_qa_status == "FAIL"


def test_ref2_number_mismatch_fails(audio_dir: Path) -> None:
    t = tracks(audio_dir)
    t["b2"] = track(audio_dir, case="ref2_0135_defect")
    plan = build_lesson_render_plan(lesson(), audio_tracks=t)
    assert by_id(plan)["b2"].voiced_qa.status == "FAIL"
    assert "SPOKEN_DISPLAYED_NUMBER_MISMATCH" in {d["code"] for d in by_id(plan)["b2"].voiced_qa.defects}
    assert plan.overall_audio_qa_status == "FAIL"


def test_fail_dominates_blocked(audio_dir: Path) -> None:
    t = tracks(audio_dir)
    t["b1"] = track(audio_dir, kind="missing")
    t["b2"] = track(audio_dir, kind="silent")
    plan = build_lesson_render_plan(lesson(), audio_tracks=t)
    assert plan.overall_audio_qa_status == "FAIL"


def test_missing_captions_blocked(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir, caption_cues=None))
    assert plan.overall_audio_qa_status == "BLOCKED"


def test_missing_spoken_text_blocked(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir, spoken_text=None))
    assert plan.overall_audio_qa_status == "BLOCKED"


def test_plain_path_track_without_transcript_never_passes(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks={b["beat_id"]: str(audio_dir / "voiced.wav") for b in beats()})
    assert plan.overall_audio_qa_status != "PASS"


def test_validate_flags_overall_status_tampering(audio_dir: Path) -> None:
    from dataclasses import replace

    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir, kind="silent"))
    tampered = replace(plan, overall_audio_qa_status="PASS")
    assert any("overall_audio_qa_status" in i for i in validate_lesson_render_plan(tampered))


# ---------------------------------------------------------------------------
# Incremental cache / resume
# ---------------------------------------------------------------------------


def test_first_build_all_miss(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir))
    assert set(statuses(plan).values()) == {"miss_render"}
    assert plan.chunk_diff["added"] == ["b1", "b2", "b3", "b4"]


def test_resume_without_changes_all_cached(audio_dir: Path) -> None:
    base = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir), visual_plan=visual_plan())
    again = resume_after_chunk_edit(base, lesson(), audio_tracks=tracks(audio_dir), visual_plan=visual_plan())
    assert set(statuses(again).values()) == {"hit_cached"}
    assert again.phase_e_fingerprints == base.phase_e_fingerprints


def test_edit_one_beat_dirties_only_that_chunk(audio_dir: Path) -> None:
    vp = visual_plan()
    base = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir), visual_plan=vp)
    edited = beats()
    edited[2]["teaching_text"] = "वनस्पती सूर्यप्रकाशात अन्न तयार करतात."
    after = resume_after_chunk_edit(base, lesson(edited), audio_tracks=tracks(audio_dir), visual_plan=vp)
    assert statuses(after) == {"b1": "hit_cached", "b2": "hit_cached", "b3": "dirty_rerender", "b4": "hit_cached"}
    assert after.chunk_diff["changed"] == ["b3"]
    for cid in ("b1", "b2", "b4"):
        assert after.phase_e_fingerprints[cid] == base.phase_e_fingerprints[cid]
    assert after.phase_e_fingerprints["b3"]["combined_digest"] != base.phase_e_fingerprints["b3"]["combined_digest"]
    rm = after.resource_measurement
    assert (rm.cached_chunk_count, rm.rerendered_chunk_count, rm.fallback_chunk_count) == (3, 1, 0)
    assert validate_lesson_render_plan(after) == []


def test_renderer_config_change_dirties_all(audio_dir: Path) -> None:
    base = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir))
    after = resume_after_chunk_edit(base, lesson(), audio_tracks=tracks(audio_dir), renderer_config={"fps": 30})
    assert set(statuses(after).values()) == {"dirty_rerender"}


def test_added_and_removed_chunks(audio_dir: Path) -> None:
    base = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir))
    edited = [*beats()[:3], {"beat_id": "b5", "stage": "concept", "title": "नवीन", "teaching_text": "नवीन मजकूर"}]
    after = resume_after_chunk_edit(base, lesson(edited), audio_tracks=tracks(audio_dir))
    assert statuses(after)["b5"] == "miss_render"
    assert after.chunk_diff["added"] == ["b5"]
    assert after.chunk_diff["removed"] == ["b4"]


def test_previous_fingerprints_accept_plain_digest_map(audio_dir: Path) -> None:
    base = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir))
    digest_map = {k: v["combined_digest"] for k, v in base.phase_e_fingerprints.items()}
    again = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir), previous_fingerprints=digest_map)
    assert set(statuses(again).values()) == {"hit_cached"}


def test_resume_rejects_explicit_previous(audio_dir: Path) -> None:
    base = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir))
    with pytest.raises(RenderPipelineError):
        resume_after_chunk_edit(base, lesson(), previous_fingerprints={})


def test_duplicate_chunk_ids_rejected(audio_dir: Path) -> None:
    bs = beats()
    bs[1]["beat_id"] = "b1"
    with pytest.raises(RenderPipelineError):
        build_lesson_render_plan(lesson(bs))


# ---------------------------------------------------------------------------
# Fallback verification
# ---------------------------------------------------------------------------


def assert_legacy(plan: LessonRenderPlan) -> None:
    for c in plan.chunks:
        assert c.fallback_used is True
        assert c.renderer_id == "pillow_ffmpeg"
        assert c.cache_status == "fallback_render"
        assert [cue.kind for cue in c.timeline.cues] == ["legacy_static"]


def test_force_fallback_uses_legacy_static(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir), force_fallback=True)
    assert_legacy(plan)
    assert plan.overall_audio_qa_status == "PASS"
    assert validate_lesson_render_plan(plan) == []


@pytest.mark.parametrize("renderer", ["manim", "hyperframes"])
def test_unapproved_renderer_falls_back(audio_dir: Path, renderer: str) -> None:
    plan = build_lesson_render_plan(
        lesson(), audio_tracks=tracks(audio_dir), renderer_id=renderer,
        probe_overrides={renderer: {"installed": True}},
    )
    assert_legacy(plan)
    assert any("fell back" in w for w in plan.warnings)


def test_unavailable_renderer_falls_back(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(
        lesson(), audio_tracks=tracks(audio_dir), renderer_id="ffmpeg_filtergraph",
        probe_overrides={"ffmpeg_filtergraph": {"installed": False}},
    )
    assert_legacy(plan)


def test_unknown_renderer_falls_back(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir), renderer_id="not_a_renderer")
    assert_legacy(plan)


def test_fallback_preserves_failing_audio_qa(audio_dir: Path) -> None:
    t = tracks(audio_dir)
    t["b2"] = track(audio_dir, case="ref2_0135_defect")
    plan = build_lesson_render_plan(lesson(), audio_tracks=t, force_fallback=True)
    assert plan.overall_audio_qa_status == "FAIL"


def test_fallback_preserves_missing_audio_block(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson(), force_fallback=True)
    assert plan.overall_audio_qa_status == "BLOCKED"


def test_verify_fallback_equivalence_clean(audio_dir: Path) -> None:
    res = verify_fallback_equivalence(lesson(), audio_tracks=tracks(audio_dir), visual_plan=visual_plan())
    assert res["equivalent"] is True
    assert res["coverage_equal"] is True
    assert res["audio_qa_preserved"] is True
    assert res["fallback_all_legacy"] is True
    assert res["chunk_count"] == 4


@pytest.mark.parametrize("kind", ["silent", "missing"])
def test_verify_fallback_equivalence_keeps_bad_audio_bad(audio_dir: Path, kind: str) -> None:
    res = verify_fallback_equivalence(lesson(), audio_tracks=tracks(audio_dir, kind=kind))
    assert res["audio_qa_preserved"] is True
    assert res["normal_audio_qa_status"] != "PASS"


# ---------------------------------------------------------------------------
# Phase E fingerprints, determinism, resources
# ---------------------------------------------------------------------------


def test_phase_e_fingerprints_shape(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir))
    assert set(plan.phase_e_fingerprints) == {"b1", "b2", "b3", "b4"}
    for cid, fp in plan.phase_e_fingerprints.items():
        assert tuple(fp) == FP_FIELDS
        assert fp["chunk_id"] == cid
        for name in FP_FIELDS[1:]:
            assert SHA_RE.match(fp[name]), name
    assert SHA_RE.match(plan.provenance_digest)


def test_determinism_across_runs(audio_dir: Path) -> None:
    a = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir), visual_plan=visual_plan())
    b = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir), visual_plan=visual_plan())
    assert a.phase_e_fingerprints == b.phase_e_fingerprints
    assert a.provenance_digest == b.provenance_digest
    assert a.chunk_diff == b.chunk_diff


def test_fingerprint_matches_d2_diff(audio_dir: Path) -> None:
    a = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir))
    edited = beats()
    edited[0]["title"] = "बदललेले शीर्षक"
    b = resume_after_chunk_edit(a, lesson(edited), audio_tracks=tracks(audio_dir))
    assert b.chunk_diff == diff_changed_chunks(a.phase_e_fingerprints, b.phase_e_fingerprints)


def test_resource_measurement(audio_dir: Path) -> None:
    plan = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir))
    rm = plan.resource_measurement
    assert rm.wall_time_ms >= 0
    assert rm.peak_rss_kb is None or rm.peak_rss_kb > 0
    assert rm.chunk_count == 4
    assert rm.rerendered_chunk_count == 4
    assert rm.cached_chunk_count == 0
    fb = build_lesson_render_plan(lesson(), audio_tracks=tracks(audio_dir), force_fallback=True)
    assert fb.resource_measurement.fallback_chunk_count == 4
    assert fb.resource_measurement.rerendered_chunk_count == 4
    for c in plan.chunks:
        assert c.resource_estimate_ms is None or c.resource_estimate_ms >= 0


def test_invalid_inputs_rejected() -> None:
    with pytest.raises(RenderPipelineError):
        build_lesson_render_plan({"lesson_id": "x"})
    with pytest.raises(RenderPipelineError):
        build_lesson_render_plan({"lesson_id": "x", "beats": []})
    with pytest.raises(RenderPipelineError):
        build_lesson_render_plan(42)


def test_zero_new_third_party_imports() -> None:
    tree = ast.parse(Path(s16.__file__ or "").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names = [node.module.split(".")[0]]
        for n in names:
            assert n in sys.stdlib_module_names or n == "vlp", n


def test_same_duration_new_audio_invalidates_one_chunk(tmp_path, audio_dir):
    audio = tracks(audio_dir)
    path = tmp_path / "replacement.wav"
    data = (audio_dir / "voiced.wav").read_bytes()
    path.write_bytes(data)
    audio["b1"]["audio_path"] = str(path)
    before = build_lesson_render_plan(lesson(), audio_tracks=audio)
    path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    after = build_lesson_render_plan(lesson(), audio_tracks=audio, previous_fingerprints=before)
    assert [c.chunk_id for c in after.chunks if c.fingerprint != by_id(before)[c.chunk_id].fingerprint] == ["b1"]
