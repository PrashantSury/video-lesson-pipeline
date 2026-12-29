"""Sprint 14 B3: PedagogyBeat/PedagogyPlan serialization, stage arc, coverage ledger, budgets, visual intent."""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest

from vlp.lessons.depth_profiles import STAGES
from vlp.lessons.pedagogy_plan import (
    CoverageEntry,
    Finding,
    PedagogyBeat,
    PedagogyPlan,
    PedagogyPlanError,
    SemanticCue,
    VisualIntent,
    build_coverage_ledger,
    is_valid,
    validate_budget,
    validate_coverage,
    validate_plan,
    validate_stage_order,
)

UNITS = ["u1", "u2", "u3"]


def _beat(stage: str, n: int, seconds: int, units: list[str], **kw: Any) -> PedagogyBeat:
    return PedagogyBeat(
        beat_id=f"{stage}-{n}",
        stage=stage,
        role=kw.pop("role", stage),
        teaching_text=kw.pop("teaching_text", f"Explain {stage}"),
        source_unit_ids=list(units),
        duration_seconds=seconds,
        visual_intent=kw.pop("visual_intent", VisualIntent("structured_text", f"show {stage}", list(units))),
        **kw,
    )


def make_plan(profile: str = "standard") -> PedagogyPlan:
    per_stage = {"quick": 40, "standard": 50, "deep": 65}[profile]
    beats = [
        _beat("hook", 1, per_stage, ["u1"]),
        _beat("concept", 1, per_stage, ["u1", "u2"]),
        _beat("guided_application", 1, per_stage, ["u2", "u3"]),
        _beat("misconception", 1, per_stage, ["u3"]),
        _beat("practice", 1, per_stage, ["u3"]),
        _beat("recap", 1, per_stage, UNITS),
    ]
    if profile in {"standard", "deep"}:
        beats.insert(2, _beat("concept", 2, per_stage, ["u2"]))
    if profile == "deep":
        beats.insert(4, _beat("guided_application", 2, per_stage, ["u3"]))
        beats.insert(-1, _beat("practice", 2, per_stage, ["u3"]))
    plan = PedagogyPlan(
        objective_id="OBJ-1",
        depth_profile=profile,
        subject="mathematics",
        medium="marathi",
        source_mode="textbook",
        source_unit_ids=list(UNITS),
        beats=beats,
    )
    plan.coverage = build_coverage_ledger(UNITS, beats)
    return plan


def codes(findings: list[Finding]) -> set[str]:
    return {f.code for f in findings}


def blocking(findings: list[Finding]) -> set[str]:
    return {f.code for f in findings if f.severity == "blocking"}


# --- positive ---------------------------------------------------------------------------


@pytest.mark.parametrize("profile", ["quick", "standard", "deep"])
def test_valid_plan_passes_all_checks(profile: str) -> None:
    plan = make_plan(profile)
    findings = validate_plan(plan)
    assert is_valid(findings), findings
    assert plan.total_duration_seconds == len(plan.beats) * {"quick": 40, "standard": 50, "deep": 65}[profile]


def test_round_trip_dict_and_json() -> None:
    plan = make_plan()
    plan.beats[4].cues = [
        SemanticCue("c1", "question", "Q?", 10),
        SemanticCue("c2", "pause", "...", 5),
        SemanticCue("c3", "answer", "A", 5),
        SemanticCue("c4", "reason", "because", 10),
    ]
    plan.beats[1].visual_intent.semantic = {"labels": ["a", "b"], "n": 3}
    plan.findings = [Finding("x", "info", "note")]
    plan.seed = 42
    data = plan.to_dict()
    again = PedagogyPlan.from_dict(json.loads(json.dumps(data, ensure_ascii=False)))
    assert again.to_dict() == data
    assert PedagogyPlan.from_json(plan.to_json()).to_dict() == data
    assert again.total_duration_seconds == plan.total_duration_seconds


def test_serialization_is_deterministic_and_unicode_safe() -> None:
    plan = make_plan()
    plan.topic_title = "मराठी कविता"
    assert plan.to_json() == plan.to_json()
    assert "मराठी कविता" in plan.to_json()
    assert plan.to_json().encode("utf-8")


def test_beat_round_trip() -> None:
    b = _beat("concept", 1, 30, ["u1"], literal_text="literal")
    assert PedagogyBeat.from_dict(b.to_dict()).to_dict() == b.to_dict()


def test_from_dict_rejects_non_object() -> None:
    with pytest.raises(PedagogyPlanError):
        PedagogyPlan.from_dict([1, 2])  # type: ignore[arg-type]
    with pytest.raises(PedagogyPlanError):
        PedagogyBeat.from_dict({"visual_intent": "bad"})
    with pytest.raises(PedagogyPlanError):
        VisualIntent.from_dict({"semantic": "bad"})
    with pytest.raises(PedagogyPlanError):
        PedagogyBeat.from_dict({"source_unit_ids": 5})


# --- stage arc --------------------------------------------------------------------------


def test_stage_order_accepts_repeated_adjacent_stages() -> None:
    plan = make_plan()
    plan.beats.insert(2, _beat("concept", 2, 30, ["u2"]))
    assert validate_stage_order(plan.beats) == []


def test_out_of_order_stage_rejected() -> None:
    plan = make_plan()
    plan.beats[1], plan.beats[3] = plan.beats[3], plan.beats[1]
    assert "stage_out_of_order" in blocking(validate_stage_order(plan.beats))
    assert not is_valid(validate_plan(plan))


def test_missing_stage_rejected() -> None:
    plan = make_plan()
    plan.beats = [b for b in plan.beats if b.stage != "misconception"]
    found = validate_stage_order(plan.beats)
    assert "stage_missing" in blocking(found)


def test_unknown_stage_rejected() -> None:
    plan = make_plan()
    plan.beats[2].stage = "summary"
    assert "stage_unknown" in blocking(validate_stage_order(plan.beats))


def test_hook_first_and_recap_last() -> None:
    beats = make_plan().beats
    rotated = beats[1:] + beats[:1]
    found = codes(validate_stage_order(rotated))
    assert "stage_hook_not_first" in found and "stage_recap_not_last" in found


def test_required_stages_constant() -> None:
    assert STAGES == ("hook", "concept", "guided_application", "misconception", "practice", "recap")


# --- coverage ledger --------------------------------------------------------------------


def test_ledger_marks_covered_units() -> None:
    plan = make_plan()
    assert [(c.unit_id, c.status) for c in plan.coverage] == [(u, "covered") for u in UNITS]
    assert plan.coverage[0].beat_ids


def test_ledger_records_omission_with_reason_and_missing() -> None:
    beats = [_beat("concept", 1, 30, ["u1"])]
    ledger = build_coverage_ledger(UNITS, beats, omitted={"u2": "quick revision: detail not needed"})
    assert [(c.unit_id, c.status) for c in ledger] == [("u1", "covered"), ("u2", "omitted_with_reason"), ("u3", "missing")]
    assert ledger[1].reason
    assert ledger[2].reason


def test_silently_dropped_unit_is_blocking() -> None:
    plan = make_plan()
    plan.coverage = [c for c in plan.coverage if c.unit_id != "u2"]
    assert "coverage_unit_dropped" in blocking(validate_coverage(plan))


def test_omission_without_reason_is_blocking() -> None:
    plan = make_plan()
    plan.coverage[1] = CoverageEntry("u2", "omitted_with_reason", "")
    assert "coverage_omission_reason_missing" in blocking(validate_coverage(plan))


def test_omission_with_reason_is_accepted() -> None:
    plan = make_plan()
    for b in plan.beats:
        b.source_unit_ids = [u for u in b.source_unit_ids if u != "u2"]
        b.visual_intent.source_unit_ids = [u for u in b.visual_intent.source_unit_ids if u != "u2"]
    plan.coverage = build_coverage_ledger(UNITS, plan.beats, omitted={"u2": "extension beyond objective"})
    assert is_valid(validate_coverage(plan))


def test_missing_unit_blocks_unless_allowed() -> None:
    plan = make_plan()
    plan.coverage[2] = CoverageEntry("u3", "missing", "extraction failed")
    assert "coverage_missing" in blocking(validate_coverage(plan))
    relaxed = validate_coverage(plan, allow_missing=True)
    assert "coverage_missing" not in blocking(relaxed)
    assert "coverage_missing" in codes(relaxed)


def test_unknown_status_duplicate_and_foreign_entries() -> None:
    plan = make_plan()
    plan.coverage[0].status = "skipped"
    assert "coverage_status_unknown" in blocking(validate_coverage(plan))
    plan = make_plan()
    plan.coverage.append(CoverageEntry("u1", "covered"))
    assert "coverage_duplicate" in blocking(validate_coverage(plan))
    plan = make_plan()
    plan.coverage.append(CoverageEntry("u9", "covered"))
    assert "coverage_unknown_unit" in blocking(validate_coverage(plan))


def test_covered_but_unreferenced_and_beat_unknown_unit() -> None:
    plan = make_plan()
    for b in plan.beats:
        b.source_unit_ids = [u for u in b.source_unit_ids if u != "u2"]
    assert "coverage_covered_unreferenced" in blocking(validate_coverage(plan))
    plan = make_plan()
    plan.beats[0].source_unit_ids.append("ghost")
    assert "beat_unknown_unit" in blocking(validate_coverage(plan))
    plan = make_plan()
    plan.coverage[0].beat_ids.append("no-such-beat")
    assert "coverage_unknown_beat" in blocking(validate_coverage(plan))


def test_expected_unit_ids_override() -> None:
    plan = make_plan()
    assert "coverage_unit_dropped" in blocking(validate_coverage(plan, expected_unit_ids=[*UNITS, "u4"]))


def test_ordered_units_reordering_detected_but_revisit_allowed() -> None:
    kinds = {u: "line" for u in UNITS}
    plan = make_plan()
    assert is_valid(validate_coverage(plan, ordered_unit_kinds=kinds))
    bad = make_plan()
    bad.beats[1].source_unit_ids = ["u2", "u1"]
    assert "source_order_violation" in blocking(validate_coverage(bad, ordered_unit_kinds=kinds))
    swap = make_plan()
    swap.beats[1].source_unit_ids = ["u3"]
    swap.beats[2].source_unit_ids = ["u2"]
    assert "source_order_violation" in blocking(validate_coverage(swap, ordered_unit_kinds=kinds))
    revisit = make_plan()
    revisit.beats[4].source_unit_ids = ["u1"]
    assert is_valid(validate_coverage(revisit, ordered_unit_kinds=kinds))
    unordered = make_plan()
    unordered.beats[1].source_unit_ids = ["u2", "u1"]
    assert is_valid(validate_coverage(unordered, ordered_unit_kinds={u: "concept" for u in UNITS}))


# --- budgets ----------------------------------------------------------------------------


def test_budget_duration_too_long_or_short() -> None:
    plan = make_plan("quick")
    for b in plan.beats:
        b.duration_seconds = 60
    assert "duration_out_of_budget" in blocking(validate_budget(plan))
    plan = make_plan("deep")
    for b in plan.beats:
        b.duration_seconds = 30
    assert "duration_out_of_budget" in blocking(validate_budget(plan))
    plan.short_complete_note = "Short complete topic"
    assert "duration_out_of_budget" not in blocking(validate_budget(plan))
    assert "duration_short_complete" in codes(validate_budget(plan))


def test_budget_boundaries_inclusive() -> None:
    plan = make_plan("quick")
    for b in plan.beats:
        b.duration_seconds = 30  # 180
    assert is_valid(validate_budget(plan))
    for b in plan.beats:
        b.duration_seconds = 50  # 300
    assert is_valid(validate_budget(plan))


def test_beat_count_budget() -> None:
    plan = make_plan("quick")
    plan.beats.insert(2, _beat("concept", 2, 10, ["u2"]))
    plan.beats.insert(3, _beat("concept", 3, 10, ["u2"]))
    plan.beats.insert(5, _beat("guided_application", 2, 10, ["u3"]))
    found = blocking(validate_budget(plan))
    assert "beat_count_out_of_budget" in found
    assert "stage_beat_count_out_of_budget" in found


def test_per_beat_duration_sanity() -> None:
    plan = make_plan()
    plan.beats[0].duration_seconds = 0
    plan.beats[5].duration_seconds = 65
    assert "beat_duration_invalid" in blocking(validate_budget(plan))
    plan = make_plan()
    plan.beats[0].duration_seconds = 5
    assert "beat_too_short" in blocking(validate_budget(plan))
    plan = make_plan("quick")
    plan.beats[1].duration_seconds = 80
    assert "beat_too_long" in blocking(validate_budget(plan))


def test_unknown_depth_profile_in_plan() -> None:
    plan = make_plan()
    plan.depth_profile = "masterclass"
    assert "depth_profile_unknown" in blocking(validate_budget(plan))
    plan.depth_profile = "detailed"
    assert "depth_profile_not_canonical" in codes(validate_budget(plan))


# --- visual intent, cues, misc ----------------------------------------------------------


def test_visual_intent_validation() -> None:
    plan = make_plan()
    plan.beats[0].visual_intent.kind = "hologram"
    assert "visual_kind_unknown" in blocking(validate_plan(plan))
    plan = make_plan()
    plan.beats[0].visual_intent.purpose = " "
    assert "visual_purpose_missing" in blocking(validate_plan(plan))
    plan = make_plan()
    plan.beats[0].visual_intent = VisualIntent("text_only", "narration only")
    assert "visual_fallback_reason_missing" in codes(validate_plan(plan))
    plan.beats[0].visual_intent.fallback_reason = "no visual needed for hook"
    assert "visual_fallback_reason_missing" not in codes(validate_plan(plan))
    plan = make_plan()
    plan.beats[1].visual_intent = VisualIntent("number_array", "array", crop_required=True)
    assert "visual_crop_conflict" in blocking(validate_plan(plan))
    plan = make_plan()
    plan.beats[1].visual_intent = VisualIntent("text_only", "x", crop_required=True, fallback_reason="r")
    assert "visual_crop_conflict" in blocking(validate_plan(plan))
    plan = make_plan()
    plan.beats[1].visual_intent.source_unit_ids = ["ghost"]
    assert "visual_unknown_unit" in blocking(validate_plan(plan))


def _practice_cues(plan: PedagogyPlan, kinds: list[str]) -> None:
    plan.beats[4].cues = [SemanticCue(f"c{i}", k, k, 5) for i, k in enumerate(kinds)]


def test_question_pause_answer_reason_sequence() -> None:
    plan = make_plan()
    _practice_cues(plan, ["question", "pause", "answer", "reason"])
    assert is_valid(validate_plan(plan))
    _practice_cues(plan, ["question", "answer", "reason"])
    assert "answer_without_pause" in blocking(validate_plan(plan))
    _practice_cues(plan, ["answer", "reason"])
    assert "answer_without_question" in blocking(validate_plan(plan))
    _practice_cues(plan, ["question", "pause", "answer"])
    assert "answer_without_reason" in codes(validate_plan(plan))
    _practice_cues(plan, ["dance"])
    assert "cue_kind_unknown" in blocking(validate_plan(plan))


def test_cues_cannot_exceed_beat_duration() -> None:
    plan = make_plan()
    plan.beats[0].cues = [SemanticCue("c1", "reading", "x", 500)]
    assert "cues_exceed_beat" in blocking(validate_plan(plan))
    plan.beats[0].cues = [SemanticCue("c1", "reading", "x", -1)]
    assert "cue_seconds_invalid" in blocking(validate_plan(plan))


def test_beat_content_and_enum_checks() -> None:
    plan = make_plan()
    plan.beats[0].teaching_text = ""
    assert "beat_empty" in blocking(validate_plan(plan))
    plan = make_plan()
    plan.beats[0].pacing = "sprint"
    assert "pacing_unknown" in blocking(validate_plan(plan))
    plan = make_plan()
    plan.beats[0].evidence_origin = "web"
    assert "evidence_origin_unknown" in blocking(validate_plan(plan))
    plan = make_plan()
    plan.beats[1].literal_text = plan.beats[1].teaching_text
    assert "bare_source_as_explanation" in codes(validate_plan(plan))
    plan = make_plan()
    plan.beats[1].beat_id = plan.beats[0].beat_id
    assert "beat_id_duplicate" in blocking(validate_plan(plan))
    plan = make_plan()
    plan.objective_id = ""
    assert "objective_id_missing" in blocking(validate_plan(plan))
    plan = make_plan()
    plan.status = "done"
    assert "plan_status_unknown" in blocking(validate_plan(plan))


def test_non_teaching_statuses() -> None:
    plan = make_plan()
    plan.status = "blocked"
    assert "non_planned_has_beats" in blocking(validate_plan(plan))
    plan.beats = []
    plan.coverage = [CoverageEntry(u, "omitted_with_reason", "blocked") for u in UNITS]
    assert "non_planned_reason_missing" in blocking(validate_plan(plan))
    plan.findings = [Finding("source_mode_blocked", "blocking", "blocked")]
    assert is_valid(validate_plan(plan))


def test_coverage_entry_round_trip() -> None:
    c = CoverageEntry("u1", "omitted_with_reason", "why", ["b1"])
    assert CoverageEntry.from_dict(c.to_dict()) == c
    f = Finding("a", "review", "m", "b", "u")
    assert Finding.from_dict(f.to_dict()) == f
    cue = SemanticCue("c", "pause", "...", 3)
    assert SemanticCue.from_dict(cue.to_dict()) == cue
    vi = VisualIntent("worked_steps", "p", ["u"], semantic={"k": 1})
    assert VisualIntent.from_dict(vi.to_dict()) == vi


def test_deepcopy_independence() -> None:
    plan = make_plan()
    other = copy.deepcopy(plan)
    other.beats[0].duration_seconds = 1
    assert plan.beats[0].duration_seconds != 1
