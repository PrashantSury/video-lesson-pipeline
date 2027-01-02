"""Integration tests verifying syllabus lessons actually execute subject strategies and PedagogyPlan."""

from __future__ import annotations

from vlp.qa.educational_qa import check_strategy_plan_executed
from vlp.subject_strategies.base import SourceUnit, StrategyInput
from vlp.subject_strategies.english import EnglishStrategy, is_phonics_objective
from vlp.subject_strategies.iq import IQStrategy, detect_iq_type, solve_instruction_following


def test_iq_instruction_following_conjunct_strategy_executes() -> None:
    inp = StrategyInput(
        objective_id="1.1",
        subject="intelligence",
        medium="marathi",
        topic_title="सूचनापालन: जोडाक्षरे, शब्द, अक्षर",
        source_mode="syllabus",
        depth_profile="standard",
        source_units=[
            SourceUnit("u1", "question", "Q1", "पुस्तक कमळ घर नळ"),
            SourceUnit("u2", "options", "Options", "पुस्तक, कमळ, घर, नळ"),
        ],
    )
    assert detect_iq_type(inp) == "instruction_following"
    sol = solve_instruction_following("पुस्तक कमळ घर नळ", ["पुस्तक", "कमळ", "घर", "नळ"])
    assert sol.solved
    assert sol.answer == "पुस्तक"
    plan = IQStrategy().plan(inp)
    assert plan.strategy_id == "iq"
    assert len(plan.beats) >= 5


def test_iq_number_series_strategy_executes_with_beats() -> None:
    inp = StrategyInput(
        objective_id="1.2",
        subject="intelligence",
        medium="marathi",
        topic_title="संख्यामालिका",
        source_mode="syllabus",
        depth_profile="standard",
        source_units=[SourceUnit("u1", "question", "Series", "3, 6, 9, 12, ?")],
    )
    assert detect_iq_type(inp) == "number_series"
    plan = IQStrategy().plan(inp)
    assert plan.strategy_id == "iq"
    assert len(plan.beats) >= 5
    assert any(b.stage == "guided_application" for b in plan.beats)


def test_iq_figure_classification_strategy_executes_with_geometry() -> None:
    inp = StrategyInput(
        objective_id="2.2",
        subject="intelligence",
        medium="marathi",
        topic_title="वर्गीकरण — आकृत्या",
        source_mode="syllabus",
        depth_profile="standard",
        source_units=[SourceUnit("u1", "question", "Odd one out", "त्रिकोण, चौकोन, पंचकोन, वर्तुळ")],
    )
    assert detect_iq_type(inp) == "classification"
    plan = IQStrategy().plan(inp)
    assert plan.strategy_id == "iq"
    assert len(plan.beats) >= 5
    assert any(
        (b.visual_intent.semantic or {}).get("answer") == "वर्तुळ"
        for b in plan.beats
        if b.stage == "guided_application"
    )


def test_english_phonics_strategy_builds_letter_sound_beats() -> None:
    inp = StrategyInput(
        objective_id="1.1",
        subject="english",
        medium="english",
        topic_title="Associating the name of a letter with its sound",
        source_mode="syllabus",
        depth_profile="standard",
        source_units=[
            SourceUnit("u1", "concept", "Concept", "Look at the letter 'S' and say the word 'Sun'."),
            SourceUnit("u2", "concept", "Concept", "Look at the letter 'B' and say the word 'Ball'."),
        ],
    )
    assert is_phonics_objective(inp) is True
    plan = EnglishStrategy().plan(inp)
    assert plan.strategy_id == "english"
    assert len(plan.beats) == 6
    pairs = plan.beats[1].visual_intent.semantic.get("pairs") or []
    assert any(p["letter"] == "S" and p["sound"] == "/s/" and p["word"] == "Sun" for p in pairs)


def test_check_strategy_plan_executed_flags_bare_strategy_id() -> None:
    bare = {
        "meta": {
            "lesson_mode": "syllabus_concept",
            "strategy_id": "iq",
        }
    }
    findings = check_strategy_plan_executed(bare)
    assert len(findings) == 1
    assert findings[0].code == "strategy_plan_not_executed"

    executed = {
        "meta": {
            "lesson_mode": "syllabus_concept",
            "strategy_id": "iq",
            "pedagogy_plan": {"executed": True, "beat_count": 6},
        }
    }
    assert check_strategy_plan_executed(executed) == []
