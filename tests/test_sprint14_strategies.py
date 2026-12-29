"""Sprint 14 B2/B3: subject strategies, scaffolds, B1->B2 contract, source modes, Q132/Q133 fixtures."""

from __future__ import annotations

import copy
import json
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from vlp.lessons.depth_profiles import STAGES, DepthProfileError
from vlp.lessons.pedagogy_plan import PedagogyPlan, is_valid, validate_plan
from vlp.subject_strategies import (
    CONTRACT_FIELDS,
    NOT_IMPLEMENTED,
    SourceUnit,
    StrategyInput,
    StrategyNotImplementedError,
    list_scaffolds,
    list_strategies,
    plan_objective,
    require_strategy,
    resolve_strategy,
)
from vlp.subject_strategies.iq import (
    solve_classification,
    solve_letter_series,
    solve_number_series,
)
from vlp.subject_strategies.mathematics import MathCheckError, check_worked_steps, evaluate

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "sprint14" / "objectives.json").read_text(encoding="utf-8"))


def fx(name: str, **changes: Any) -> dict[str, Any]:
    data = copy.deepcopy(FIXTURES[name])
    data.update(changes)
    return data


def codes(plan: PedagogyPlan) -> set[str]:
    return {f.code for f in plan.findings}


def blocking(plan: PedagogyPlan) -> set[str]:
    return {f.code for f in plan.findings if f.severity == "blocking"}


def assert_plan_sound(plan: PedagogyPlan) -> None:
    """Generated teaching plans pass stage order, budget and coverage validation."""
    assert plan.status in {"planned", "needs_review"}, plan.findings
    assert not blocking(plan), plan.findings
    stages = [b.stage for b in plan.beats]
    assert set(stages) == set(STAGES)
    assert [STAGES.index(s) for s in stages] == sorted(STAGES.index(s) for s in stages)
    assert stages[0] == "hook" and stages[-1] == "recap"
    assert {c.unit_id for c in plan.coverage} == set(plan.source_unit_ids)
    assert all(c.status != "missing" for c in plan.coverage)
    kinds = None
    assert is_valid(validate_plan(plan, ordered_unit_kinds=kinds))
    for beat in plan.beats:
        assert beat.visual_intent.kind and beat.visual_intent.purpose


# --- registry ---------------------------------------------------------------------------


def test_registry_lists_six_concrete_strategies() -> None:
    assert set(list_strategies()) == {"mathematics", "marathi_poetry", "marathi_prose", "english", "science", "iq"}


@pytest.mark.parametrize(
    ("fixture", "strategy"),
    [
        ("math_textbook_standard", "mathematics"),
        ("q132_poetry_marathi", "marathi_poetry"),
        ("q132_prose_marathi", "marathi_prose"),
        ("english_grammar", "english"),
        ("science_process", "science"),
        ("q133_iq_number_series", "iq"),
        ("q133_iq_letter_series", "iq"),
        ("q133_iq_classification", "iq"),
    ],
)
def test_fixture_resolves_to_expected_strategy(fixture: str, strategy: str) -> None:
    assert resolve_strategy(fx(fixture)).strategy_id == strategy


def test_marathi_genre_resolution() -> None:
    assert resolve_strategy(fx("q132_prose_mid_sentence")).strategy_id == "marathi_prose"
    assert resolve_strategy(fx("q132_poetry_marathi", subject="marathi_poetry")).strategy_id == "marathi_poetry"
    data = fx("q132_poetry_marathi", topic_title="कविता", genre="prose")
    assert resolve_strategy(data).strategy_id == "marathi_prose"
    unknown = fx("q132_poetry_marathi", topic_title="मराठी", source_units=[])
    plan = plan_objective(unknown)
    assert plan.status == "not_implemented" and plan.strategy_id == "scaffold:marathi_unknown_genre"


# --- B1 -> B2 contract ------------------------------------------------------------------


def test_contract_fields_exact() -> None:
    assert CONTRACT_FIELDS == (
        "objective_id",
        "exam_id",
        "class_level",
        "paper",
        "subject",
        "medium",
        "topic_title",
        "source_mode",
        "source_units",
        "provenance_digest",
        "depth_profile",
    )
    data = fx("math_textbook_standard")
    assert set(CONTRACT_FIELDS) <= set(data)


def test_strategy_input_round_trip_and_plan_carries_contract() -> None:
    data = fx("math_textbook_standard")
    inp = StrategyInput.from_dict(data)
    assert inp.to_dict() == data
    assert StrategyInput.from_dict(inp) is inp
    plan = plan_objective(data)
    for key in ("objective_id", "exam_id", "class_level", "paper", "subject", "medium", "topic_title", "source_mode"):
        assert getattr(plan, key) == data[key]
    assert plan.provenance_digest == data["provenance_digest"]
    assert plan.depth_profile == "standard"
    assert plan.source_unit_ids == [u["unit_id"] for u in data["source_units"]]


def test_dataclass_and_b1_like_object_inputs() -> None:
    data = fx("english_grammar")
    from_dict = plan_objective(data).to_dict()
    assert plan_objective(StrategyInput.from_dict(data)).to_dict() == from_dict

    @dataclass
    class B1Objective:
        payload: dict[str, Any] = field(default_factory=dict)

        def to_dict(self) -> dict[str, Any]:
            return self.payload

    assert plan_objective(B1Objective(data)).to_dict() == from_dict


def test_source_unit_round_trip() -> None:
    u = SourceUnit("u", "line", "t", "text", "p.1", "d")
    assert SourceUnit.from_dict(u.to_dict()) == u
    assert SourceUnit.from_dict(u) is u


def test_plan_json_round_trip_from_strategy() -> None:
    plan = plan_objective(fx("q132_poetry_marathi"))
    assert PedagogyPlan.from_json(plan.to_json()).to_dict() == plan.to_dict()


def test_default_depth_when_absent() -> None:
    data = fx("english_grammar")
    del data["depth_profile"]
    assert plan_objective(data).depth_profile == "standard"


def test_unknown_depth_profile_rejected() -> None:
    with pytest.raises(DepthProfileError):
        plan_objective(fx("english_grammar", depth_profile="masterclass"))


# --- every strategy x every depth -------------------------------------------------------

ALL = [
    "math_textbook_standard",
    "q132_poetry_marathi",
    "q132_prose_marathi",
    "english_grammar",
    "science_process",
    "q133_iq_number_series",
    "q133_iq_letter_series",
    "q133_iq_classification",
]


@pytest.mark.parametrize("fixture", ALL)
@pytest.mark.parametrize("depth", ["quick", "standard", "deep"])
def test_every_strategy_and_depth_produces_sound_plan(fixture: str, depth: str) -> None:
    plan = plan_objective(fx(fixture, depth_profile=depth))
    assert_plan_sound(plan)
    assert plan.depth_profile == depth


@pytest.mark.parametrize("fixture", ALL)
def test_planning_is_deterministic(fixture: str) -> None:
    assert plan_objective(fx(fixture)).to_json() == plan_objective(fx(fixture)).to_json()


@pytest.mark.parametrize("fixture", ALL)
def test_deeper_profiles_have_more_or_equal_beats_and_time(fixture: str) -> None:
    plans = [plan_objective(fx(fixture, depth_profile=d)) for d in ("quick", "standard", "deep")]
    beats = [len(p.beats) for p in plans]
    secs = [p.total_duration_seconds for p in plans]
    assert beats[0] <= beats[1] <= beats[2]
    assert secs[0] < secs[1] < secs[2]


@pytest.mark.parametrize(("medium", "marker"), [("marathi", "आज"), ("english", "Today"), ("hindi", "आज हम")])
def test_medium_aware_prompts(medium: str, marker: str) -> None:
    plan = plan_objective(fx("science_process", medium=medium))
    assert plan.beats[0].teaching_text.startswith(marker)


def test_unknown_or_missing_medium_blocks() -> None:
    plan = plan_objective(fx("english_grammar", medium="french"))
    assert plan.status == "blocked" and "medium_unknown" in blocking(plan) and plan.beats == []
    plan = plan_objective(fx("english_grammar", medium=""))
    assert plan.status == "blocked" and "medium_missing" in blocking(plan)


# --- mathematics ------------------------------------------------------------------------


def test_math_evaluator() -> None:
    assert evaluate("27 + 15") == 42
    assert evaluate("6 x 7") == 42
    assert evaluate("84 ÷ 2") == 42
    assert evaluate("(2 + 3) * 4") == 20
    assert evaluate("2 ^ 3") == 8
    for bad in ("", "abc", "1/0", "2 ** ** 3", "__import__('os')", "2 ^ 99"):
        with pytest.raises(MathCheckError):
            evaluate(bad)


def test_math_worked_steps_recomputed() -> None:
    units = [SourceUnit("m", "step", "", "27 + 15 = 42 and 9 - 4 = 6")]
    steps, findings = check_worked_steps(units)
    assert [s["matches"] for s in steps] == [True, False]
    assert findings[0].code == "math_step_mismatch"


def test_math_wrong_source_step_needs_review() -> None:
    plan = plan_objective(fx("math_wrong_step"))
    assert plan.status == "needs_review"
    assert "math_step_mismatch" in codes(plan)
    assert_plan_sound(plan)


def test_math_guided_beat_uses_worked_steps_visual() -> None:
    plan = plan_objective(fx("math_textbook_standard"))
    guided = plan.beats_in_stage("guided_application")
    assert any(b.visual_intent.kind == "worked_steps" for b in guided)
    assert any(b.visual_intent.semantic.get("steps") for b in guided)


def test_math_practice_has_question_pause_answer_reason() -> None:
    plan = plan_objective(fx("math_textbook_standard"))
    practice = plan.beats_in_stage("practice")[0]
    assert [c.kind for c in practice.cues] == ["question", "pause", "answer", "reason"]


# --- Marathi poetry / prose (Q132) ------------------------------------------------------


def test_poetry_preserves_literal_lines_in_order() -> None:
    data = fx("q132_poetry_marathi")
    plan = plan_objective(data)
    reading = next(b for b in plan.beats if b.role == "read_literal_source")
    assert reading.literal_text.split("\n") == [u["text"] for u in data["source_units"]]
    assert reading.source_unit_ids == [u["unit_id"] for u in data["source_units"]]
    assert reading.visual_intent.kind == "source_excerpt" and reading.visual_intent.crop_required
    assert reading.pacing == "reading"


def test_poetry_dropped_line_is_visible_as_missing() -> None:
    data = fx("q132_poetry_marathi")
    data["source_units"][1]["text"] = ""  # second line lost in extraction
    plan = plan_objective(data)
    entry = next(c for c in plan.coverage if c.unit_id == "s1-l2")
    assert entry.status == "missing"
    assert plan.status == "blocked" and "coverage_missing" in blocking(plan)


def test_prose_mid_sentence_extraction_flagged_for_review() -> None:
    plan = plan_objective(fx("q132_prose_mid_sentence"))
    assert "mid_sentence_extraction" in codes(plan)
    assert plan.status == "needs_review"


def test_prose_deep_has_inference_and_two_practices() -> None:
    plan = plan_objective(fx("q132_prose_marathi"))
    assert len(plan.beats_in_stage("practice")) == 2
    assert "inference_from_passage" in {b.role for b in plan.beats}


def test_language_practice_is_comprehension_not_recall_only() -> None:
    for name in ("q132_poetry_marathi", "q132_prose_marathi"):
        plan = plan_objective(fx(name))
        practice = plan.beats_in_stage("practice")[0]
        assert practice.role == "comprehension_practice"
        assert [c.kind for c in practice.cues] == ["question", "pause", "answer", "reason"]


# --- English / science ------------------------------------------------------------------


def test_english_roles() -> None:
    plan = plan_objective(fx("english_grammar"))
    roles = {b.role for b in plan.beats}
    assert "vocabulary_or_rule" in roles
    assert all(not b.visual_intent.crop_required for b in plan.beats)


def test_science_process_order_and_visuals() -> None:
    plan = plan_objective(fx("science_process"))
    guided = plan.beats_in_stage("guided_application")
    assert any(b.visual_intent.kind == "process_diagram" for b in guided)
    assert any(b.visual_intent.kind == "labelled_diagram" for b in plan.beats_in_stage("concept"))
    steps = [s["unit_id"] for b in guided for s in b.visual_intent.semantic.get("steps", [])]
    assert steps == sorted(steps)


def test_science_conflicting_facts_flagged() -> None:
    data = fx("science_process")
    data["source_units"].append(
        {
            "unit_id": "c4",
            "kind": "concept",
            "title": "Evaporation",
            "text": "Water freezes into ice.",
            "page_ref": "",
            "provenance_digest": "x",
        }
    )
    plan = plan_objective(data)
    assert "science_fact_conflict" in codes(plan)


# --- IQ (Q133) --------------------------------------------------------------------------


def test_number_series_squares_answer_36() -> None:
    sol = solve_number_series("4, 9, 16, 25, ?")
    assert sol.answer == "36" and sol.rule == "consecutive_squares" and sol.solved
    assert sol.origin == "original_generated"


def test_number_series_other_rules() -> None:
    assert solve_number_series("3, 6, 9, 12, ?").answer == "15"
    assert solve_number_series("2, 6, 18, 54, ?").answer == "162"
    assert solve_number_series("1, 1, 2, 3, 5, ?").answer == "8"
    assert solve_number_series("1, 8, 27, 64, ?").answer == "125"


def test_number_series_ambiguous_and_unsolvable() -> None:
    amb = solve_number_series("2, 4, 8, ?")
    assert not amb.solved and "iq_ambiguous_pattern" in {f.code for f in amb.findings}
    none = solve_number_series("7, 3, 9, 2, ?")
    assert not none.solved
    few = solve_number_series("3, 5, ?")
    assert "iq_too_few_terms" in {f.code for f in few.findings}
    mid = solve_number_series("3, ?, 9, 12")
    assert "iq_unsupported_blank" in {f.code for f in mid.findings}
    two = solve_number_series("3, ?, ?, 12")
    assert "iq_multiple_blanks" in {f.code for f in two.findings}


def test_number_series_options_validation() -> None:
    ok = solve_number_series("4, 9, 16, 25, ?", ["36", "35", "30"])
    assert ok.solved
    dup = solve_number_series("4, 9, 16, 25, ?", ["36", "36", "30"])
    assert "iq_duplicate_options" in {f.code for f in dup.findings}
    miss = solve_number_series("4, 9, 16, 25, ?", ["35", "30"])
    assert "iq_options_answer_mismatch" in {f.code for f in miss.findings}


def test_letter_series_latin_and_devanagari() -> None:
    assert solve_letter_series("B, D, F, H, ?").answer == "J"
    assert solve_letter_series("A, C, F, J, ?").answer == "O"
    dev = solve_letter_series("अ, आ, इ, ?")
    assert dev.answer == "ई" and dev.rule_family == "letter_devanagari"
    bad = solve_letter_series("A, 1, c, ?")
    assert "iq_unknown_alphabet" in {f.code for f in bad.findings}
    noblank = solve_letter_series("A, B, C")
    assert "iq_unsupported_blank" in {f.code for f in noblank.findings}


def test_classification_numbers_and_categories() -> None:
    assert solve_classification("Odd one out: 3, 5, 7, 9").answer == "9"
    facts = {"cow": "mammal", "goat": "mammal", "horse": "mammal", "crow": "bird"}
    sol = solve_classification("cow, goat, horse, crow", facts)
    assert sol.answer == "crow"
    unverified = solve_classification("cow, goat, horse, crow")
    assert "iq_unverified_category" in {f.code for f in unverified.findings}
    partial = solve_classification("cow, goat, horse, crow", {"cow": "mammal"})
    assert "iq_unverified_category" in {f.code for f in partial.findings}
    few = solve_classification("3, 5, 9")
    assert "iq_too_few_items" in {f.code for f in few.findings}


def test_textbookless_iq_plan_needs_review_and_uses_original_visuals() -> None:
    plan = plan_objective(fx("q133_iq_number_series"))
    assert plan.status == "needs_review"
    assert "original_generated_review" in codes(plan)
    assert_plan_sound(plan)
    hook = plan.beats[0]
    assert hook.visual_intent.kind == "number_array"
    assert hook.visual_intent.semantic["answer"] == "36"
    assert all(not b.visual_intent.crop_required for b in plan.beats)
    assert all(u["page_ref"] == "" for u in fx("q133_iq_number_series")["source_units"])


def test_iq_practice_variant_is_seeded_and_different() -> None:
    a = plan_objective(fx("q133_iq_number_series", depth_profile="deep"))
    b = plan_objective(fx("q133_iq_number_series", depth_profile="deep"))
    pa = [x.visual_intent.semantic for x in a.beats_in_stage("practice")]
    pb = [x.visual_intent.semantic for x in b.beats_in_stage("practice")]
    assert pa == pb
    assert pa[0]["prompt"] != a.beats[0].visual_intent.semantic["prompt"]
    assert pa[0]["answer"] == "49"
    c = plan_objective(fx("q133_iq_number_series", depth_profile="deep", seed=99))
    assert c.seed == 99


def test_iq_ambiguous_plan_flags_review_without_inventing_answer() -> None:
    plan = plan_objective(fx("q133_iq_ambiguous"))
    assert plan.status == "needs_review"
    assert "iq_ambiguous_pattern" in codes(plan)
    assert plan.beats[0].visual_intent.semantic["answer"] == ""


def test_iq_unsupported_type_blocked() -> None:
    data = fx("q133_iq_number_series", topic_title="Mirror images", iq_type="mirror_image")
    data["source_units"] = [
        {"unit_id": "q1", "kind": "question", "title": "", "text": "Mirror of shape", "page_ref": "", "provenance_digest": "x"}
    ]
    plan = plan_objective(data)
    assert plan.status == "blocked" and "iq_type_unsupported" in blocking(plan) and plan.beats == []


def test_textbookless_iq_rejects_page_ref_and_non_iq_subject() -> None:
    data = fx("q133_iq_number_series")
    data["source_units"][0]["page_ref"] = "p.4"
    plan = plan_objective(data)
    assert plan.status == "blocked" and "fabricated_page_ref" in blocking(plan)
    plan = plan_objective(fx("math_textbook_standard", source_mode="textbookless_iq"))
    assert plan.status == "blocked" and "wrong_source_mode" in blocking(plan)


def test_iq_textbook_mode_flagged_for_review() -> None:
    plan = plan_objective(fx("q133_iq_classification", source_mode="textbook"))
    assert "wrong_source_mode" in codes(plan)


# --- source modes -----------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["textbook", "syllabus", "combined"])
def test_teaching_source_modes_plan(mode: str) -> None:
    data = fx("english_grammar", source_mode=mode)
    if mode == "textbook":
        for u in data["source_units"]:
            u["kind"] = "sentence"
    plan = plan_objective(data)
    assert_plan_sound(plan)
    assert plan.source_mode == mode


def test_blocked_and_not_applicable_never_fabricate() -> None:
    for mode, status in (("blocked", "blocked"), ("not_applicable", "not_applicable")):
        plan = plan_objective(fx("math_textbook_standard", source_mode=mode))
        assert plan.status == status
        assert plan.beats == []
        assert len(plan.coverage) == 3
        assert all(c.status == "omitted_with_reason" and c.reason for c in plan.coverage)
        assert plan.findings
        assert is_valid(validate_plan(plan))


def test_unknown_source_mode_blocks() -> None:
    plan = plan_objective(fx("math_textbook_standard", source_mode="web"))
    assert plan.status == "blocked" and "source_mode_unknown" in blocking(plan)


def test_missing_source_units_block() -> None:
    for mode in ("textbook", "syllabus", "combined"):
        plan = plan_objective(fx("english_grammar", source_mode=mode, source_units=[]))
        assert plan.status == "blocked" and "source_units_missing" in blocking(plan)


def test_all_units_empty_blocks_without_invention() -> None:
    data = fx("english_grammar")
    for u in data["source_units"]:
        u["text"] = ""
    plan = plan_objective(data)
    assert plan.status == "blocked" and "source_text_missing" in blocking(plan) and plan.beats == []


def test_textbook_mode_with_syllabus_unit_is_wrong_ref() -> None:
    data = fx("english_grammar", source_mode="textbook")
    data["source_units"][0]["kind"] = "syllabus"
    plan = plan_objective(data)
    assert plan.status == "blocked" and "wrong_source_ref" in blocking(plan)


def test_duplicate_or_missing_unit_ids_and_objective_block() -> None:
    data = fx("english_grammar")
    data["source_units"][1]["unit_id"] = "e1"
    assert "unit_id_duplicate" in blocking(plan_objective(data))
    data = fx("english_grammar")
    data["source_units"][1]["unit_id"] = ""
    assert "unit_id_missing" in blocking(plan_objective(data))
    assert "objective_id_missing" in blocking(plan_objective(fx("english_grammar", objective_id="")))


# --- scaffolds --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "subject", ["hindi", "history", "geography", "evs", "social science", "gk", "drawing", "civics", "economics"]
)
def test_scaffold_subjects_are_not_implemented(subject: str) -> None:
    plan = plan_objective(fx("math_textbook_standard", subject=subject))
    assert plan.status == "not_implemented"
    assert plan.strategy_id.startswith("scaffold:")
    assert plan.beats == []
    assert "strategy_not_implemented" in blocking(plan)
    assert NOT_IMPLEMENTED in plan.findings[0].message
    assert all(c.status == "omitted_with_reason" for c in plan.coverage)


def test_unknown_subject_never_falls_back_to_mathematics() -> None:
    strategy = resolve_strategy(fx("math_textbook_standard", subject="astrology"))
    assert strategy.strategy_id == "scaffold:astrology"
    with pytest.raises(StrategyNotImplementedError):
        require_strategy(fx("math_textbook_standard", subject="astrology"))
    assert require_strategy(fx("math_textbook_standard")).strategy_id == "mathematics"


def test_list_scaffolds_metadata() -> None:
    infos = list_scaffolds()
    assert infos and all(i.status == NOT_IMPLEMENTED and not i.qualified_coverage for i in infos)
    assert "hindi" in {i.subject for i in infos}


# --- offline ----------------------------------------------------------------------------


def test_no_network_used(monkeypatch: pytest.MonkeyPatch) -> None:
    def deny(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", deny)
    monkeypatch.setattr(socket, "create_connection", deny)
    for name in ALL:
        plan_objective(fx(name))


def test_console_output_is_cp1252_safe_ascii_codes() -> None:
    for name in ALL:
        plan = plan_objective(fx(name))
        for f in plan.findings:
            f.code.encode("cp1252")
