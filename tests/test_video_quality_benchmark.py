"""Focused tests for the st-2-2 Video Quality Benchmark pass (Areas 1-5)."""

from __future__ import annotations

from pathlib import Path

from vlp.audio.marathi_numbers import spell_digits, spell_ordinals
from vlp.audio.speech import normalize_marathi_spoken_context
from vlp.audio.voice_sync_qa import check_caption_sync, check_pronunciation, check_semantic_cue_alignment
from vlp.config import Project
from vlp.dashboard.series_setup import create_series
from vlp.lessons.exam_lesson import build_syllabus_concept_lesson
from vlp.lessons.lesson import known_cues
from vlp.qa.educational_qa import find_spoken_numbers
from vlp.render.layouts import Ctx, build
from vlp.render.text import FontBook
from vlp.render.theme import make_theme
from vlp.subject_strategies import ScaffoldStrategy, resolve_strategy


def _sample_template() -> dict:
    return {
        "id": "st-2-2",
        "title": "विरुद्धार्थी शब्द",
        "concept": {
            "heading": "विरुद्धार्थी शब्द म्हणजे काय?",
            "points": [
                "जे दोन शब्द एकमेकांच्या अगदी उलट अर्थ दाखवतात, त्यांना विरुद्धार्थी शब्द म्हणतात.",
                "विरुद्धार्थी जोडी दाखवण्यासाठी × हे चिन्ह वापरतात.",
                "परीक्षेत एका शब्दाचा उलट अर्थ असलेला अचूक पर्याय ओळखायचा असतो.",
            ],
            "explanation": (
                "जेव्हा दोन शब्दांचे अर्थ एकमेकांच्या अगदी उलट असतात, तेव्हा त्यांना विरुद्धार्थी शब्द म्हणतात. "
                "जसे वर आणि खाली, किंवा उजेड आणि अंधार. "
                "परीक्षेत प्रश्न वाचताना आपल्याला समान अर्थाचा नाही तर अगदी उलट अर्थाचा शब्द निवडायचा असतो."
            ),
        },
        "examples": {
            "heading": "सोपी उदाहरणे (इयत्ता ४ थी अभ्यासक्रमातून)",
            "items": ["दिवस × रात्र", "आनंद × दुःख", "खरे × खोटे", "विलंब × घाई"],
            "explanation": (
                "ही उदाहरणे नीट पहा. दिवस म्हणजे उजेडाची वेळ आणि त्याचा उलट अर्थ रात्र. "
                "आनंद म्हणजे सुख आणि त्याचा उलट अर्थ दुःख. विलंब × घाई ही विरुद्धार्थी जोडी आहे."
            ),
        },
        "common_mistake": {
            "heading": "विद्यार्थी कुठे चुकतात?",
            "points": [
                "विरुद्धार्थी विचारले असताना समानार्थी जोडी निवडणे.",
                "सर्व चारही पर्याय न वाचता उत्तर निवडणे.",
            ],
            "explanation": (
                "सर्वात मोठी चूक म्हणजे विरुद्धार्थी विचारले असताना समानार्थी जोडी निवडणे. "
                "सर्व पर्यायांचे अर्थ तपासूनच उत्तर निवडा."
            ),
        },
        "mcqs": [
            {
                "q": "पुढीलपैकी विरुद्ध अर्थाच्या शब्दांची योग्य जोडी निवडा.",
                "options": ["कारुण्य – ममत्व", "नियंत्रण – संयम", "विलंब – घाई", "भान – लक्ष"],
                "answer": 3,
                "answer_verified": True,
                "verified_by": "teacher",
                "method": "प्रत्येक पर्यायातील दोन्ही शब्दांचा अर्थ पाहा.",
                "why_right": "पर्याय ३ मध्ये विलंब म्हणजे उशीर आणि घाई म्हणजे तातडी, म्हणून ही विरुद्धार्थी जोडी आहे.",
                "why_wrong": {
                    "1": "पर्याय १ मध्ये कारुण्य आणि ममत्व हे समानार्थी शब्द आहेत.",
                    "2": "पर्याय २ मध्ये नियंत्रण आणि संयम हे समानार्थी शब्द आहेत.",
                    "4": "पर्याय ४ मध्ये भान आणि लक्ष हे समानार्थी शब्द आहेत.",
                },
                "thinking_seconds": 5,
            }
        ],
    }


# --- Area 1: Strategy resolution & create_series auto-init ---

def test_marathi_vocabulary_objective_resolves_concrete_strategy() -> None:
    strat = resolve_strategy({
        "objective_id": "2.2",
        "subject": "marathi",
        "medium": "mr",
        "topic_title": "विरुद्धार्थी शब्द",
        "source_mode": "combined",
        "depth_profile": "standard",
    })
    assert not isinstance(strat, ScaffoldStrategy)
    assert strat.strategy_id == "marathi_prose"

    # Truly ambiguous generic Marathi title with no units still yields the explicit scaffold.
    unknown = resolve_strategy({
        "objective_id": "0.0",
        "subject": "marathi",
        "medium": "mr",
        "topic_title": "मराठी",
        "source_mode": "syllabus",
        "depth_profile": "standard",
    })
    assert isinstance(unknown, ScaffoldStrategy)
    assert unknown.strategy_id == "scaffold:marathi_unknown_genre"


def test_create_series_auto_initializes_when_local_syllabus_present(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    (root / "config").mkdir(parents=True)
    (root / "content" / "series").mkdir(parents=True)
    syl_dir = root / "sources" / "demo-exam" / "class-4" / "paper-1" / "marathi" / "syllabus"
    syl_dir.mkdir(parents=True)
    (root / "sources" / "demo-exam" / "exam.yaml").write_text(
        'name: "Demo Exam"\nmedium: marathi\n', encoding="utf-8"
    )
    (root / "sources" / "demo-exam" / "class-4" / "class.yaml").write_text(
        "papers: [paper-1]\nsubjects: [marathi]\n", encoding="utf-8"
    )
    (root / "sources" / "demo-exam" / "class-4" / "paper-1" / "paper.yaml").write_text(
        "subjects: {}\n", encoding="utf-8"
    )
    (syl_dir / "syllabus.txt").write_text("1.1 आकलन\n2.2 विरुद्धार्थी शब्द\n", encoding="utf-8")

    project = Project(root)
    key, created, _ = create_series(project, "demo-exam", "class-4", "paper-1", "marathi", "mr")
    assert created is True
    series = project.series(key)
    assert isinstance(series.data.get("episodes"), list)


# --- Area 2: Context-aware Marathi speech normalization ---

def test_marathi_ordinals_and_context_aware_times_normalization() -> None:
    assert spell_ordinals("इयत्ता ४ थी अभ्यासक्रमातून") == "इयत्ता चौथी अभ्यासक्रमातून"
    assert spell_digits("इयत्ता ४ थी") == "इयत्ता चौथी"
    assert spell_digits("१ ली आणि २ री") == "पहिली आणि दुसरी"

    # Vocabulary context: × between Devanagari words -> विरुद्ध
    assert "दिवस विरुद्ध रात्र" in normalize_marathi_spoken_context("दिवस × रात्र", subject="marathi")
    # Mathematics context: × -> गुणिले
    assert "गुणिले" in normalize_marathi_spoken_context("४ × ५", subject="mathematics")
    assert "गुणिले" in spell_digits(normalize_marathi_spoken_context("४ × ५", subject="mathematics"))
    # Option & question abbreviations
    assert spell_digits(normalize_marathi_spoken_context("पर्याय क्र. ३", subject="marathi")) == "पर्याय क्रमांक तीन"
    assert spell_digits(normalize_marathi_spoken_context("प्र. ८", subject="marathi")) == "प्रश्न आठ"


# --- Areas 3 & 4: Contextual visuals, progressive reveals & MCQ per-option walkthrough ---

def test_syllabus_concept_lesson_visual_intents_cues_and_mcq_walkthrough() -> None:
    lesson = build_syllabus_concept_lesson(
        _sample_template(),
        syllabus_row={"id": "2.2", "topic": "शब्दसंपत्ती", "objective": "विरुद्धार्थी शब्द", "unit_weight": 40.0},
        source_inventory=[{"kind": "syllabus", "status": "FOUND", "file": "syl.pdf", "page": "-"}],
        language="mr",
        subject="marathi",
    )
    assert lesson["meta"]["strategy_id"] == "marathi_prose"
    s_concept, s_examples, s_mistake, s_mcq = lesson["slides"][:4]

    # Contextual visual intents with required 'purpose'
    assert s_concept["visual_intent"]["layout_family"] == "split_callout"
    assert s_concept["visual_intent"]["purpose"]
    assert s_examples["visual_intent"]["layout_family"] == "pair_card_grid"
    assert s_examples["visual_intent"]["purpose"]
    assert s_mistake["visual_intent"]["layout_family"] == "exam_trap_callout"
    assert s_mistake["visual_intent"]["purpose"]

    # Progressive @b1..@bN cues on concept/examples/mistakes
    assert any(str(line).startswith("@b1 ") for line in s_concept["say"])
    assert any(str(line).startswith("@b2 ") for line in s_concept["say"])
    assert any(str(line).startswith("@b1 ") for line in s_examples["say"])
    assert any("विलंब विरुद्ध घाई" in str(line) for line in s_examples["say"])

    # MCQ per-option cues & why_steps
    say_text = " ".join(str(x) for x in s_mcq["say"])
    for cue in ("@method", "@why_right", "@why_wrong_1", "@why_wrong_2", "@why_wrong_4"):
        assert cue in say_text
    assert {"method", "why_right", "why_wrong_1", "why_wrong_2", "why_wrong_4"}.issubset(known_cues(s_mcq))
    assert len(s_mcq["why_steps"]) == 5

    # Render layouts and verify option variant transitions & rationale card switching
    style = Project(Path(__file__).resolve().parents[1]).style()
    book = FontBook(style, "chai_light")
    theme = make_theme("chai_light", book, 1920, 1080)
    ctx = Ctx(theme, {})

    for slide in (s_concept, s_examples, s_mistake, s_mcq):
        els = build(slide, ctx)
        assert els, f"expected rendered elements for {slide['id']}"
        for el in els:
            im = el.image(0)
            assert im.width > 0 and im.height > 0

    mcq_els = {el.name: el for el in build(s_mcq, ctx)}
    cues = {
        "q": 0.0, "o1": 3.0, "o2": 5.0, "o3": 7.0, "o4": 9.0,
        "ans": 15.0, "method": 18.0, "why_right": 22.0,
        "why_wrong_1": 28.0, "why_wrong_2": 34.0, "why_wrong_4": 40.0,
    }
    # At why_wrong_1: option 3 stays green (2), option 1 gets active wrong highlight (4), option 4 is dimmed (3)
    assert mcq_els["o3"].variant_at(29.0, cues) == 2
    assert mcq_els["o1"].variant_at(29.0, cues) == 4
    assert mcq_els["o4"].variant_at(29.0, cues) == 3
    assert mcq_els["o1"].image(4).width > 0
    # At why_wrong_4: option 4 gets active wrong highlight (4) and rationale card switches to step index 4
    assert mcq_els["o4"].variant_at(41.0, cues) == 4
    assert mcq_els["why"].variant_at(19.0, cues) == 0  # method
    assert mcq_els["why"].variant_at(23.0, cues) == 1  # why_right
    assert mcq_els["why"].variant_at(29.0, cues) == 2  # why_wrong_1
    assert mcq_els["why"].variant_at(41.0, cues) == 4  # why_wrong_4
    for v in range(5):
        assert mcq_els["why"].image(v).width > 0


# --- Area 5: v2_g1b_voice_sync QA fixes ---

def test_standalone_laksha_not_parsed_as_100000() -> None:
    # Standalone 'लक्ष' means 'attention/focus', not 100,000
    nums = [n.value for n in find_spoken_numbers("पर्याय चार: भान – लक्ष. लक्ष द्या.")]
    assert "100000" not in nums
    # Explicit numeric multiplier 'एक लक्ष' or 'पाच लक्ष' STILL parses as 100,000 / 500,000
    assert "100000" in [n.value for n in find_spoken_numbers("एक लक्ष रुपये")]
    assert "500000" in [n.value for n in find_spoken_numbers("पाच लक्ष लोकसंख्या")]


def test_voice_sync_qa_accepts_practice_prompt_and_intentional_timer_pause() -> None:
    semantic_cues = [
        {"id": "c1", "kind": "practice_prompt", "start_ms": 0, "end_ms": 10000},
        {"id": "c2", "kind": "practice_pause", "start_ms": 10000, "end_ms": 15000},
        {"id": "c3", "kind": "answer_reveal", "start_ms": 15000, "end_ms": 17000},
    ]
    sem = check_semantic_cue_alignment(semantic_cues, audio_duration_ms=20000, practice_expected=True)
    assert sem.status == "PASS"

    caption_cues = [
        {"id": "cap_1", "start_ms": 0, "end_ms": 9900, "spoken_start_ms": 0, "spoken_end_ms": 9900},
        {"id": "cap_2", "start_ms": 15350, "end_ms": 19500, "spoken_start_ms": 15350, "spoken_end_ms": 19500},
    ]
    # With the declared 5s practice_pause window, the 5450 ms gap passes!
    cap_ok = check_caption_sync(caption_cues, audio_duration_ms=20000, allowed_pause_windows=((10000, 15000),))
    assert cap_ok.status == "PASS"
    # Without a declared pause window, a 5450 ms gap still fails as dead air.
    cap_fail = check_caption_sync(caption_cues, audio_duration_ms=20000)
    assert cap_fail.status == "FAIL"

    # Language-subject pronunciation check ignores conversational small word counts but catches real numeric mismatches
    p_ok = check_pronunciation(
        "ही सहा उदाहरणे नीट पहा. पर्याय तीन बरोबर आहे. भान आणि लक्ष.",
        "सोपी उदाहरणे (इयत्ता ४ थी) (3) विलंब – घाई (4) भान – लक्ष",
        subject="marathi",
    )
    assert p_ok.status == "PASS"
    p_bad = check_pronunciation("उत्तर चार हजार चारशे एक्याण्णव आहे.", "उत्तर ५४९१", subject="marathi")
    assert p_bad.status == "FAIL"
