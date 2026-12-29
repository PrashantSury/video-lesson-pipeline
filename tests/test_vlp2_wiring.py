"""Tests for VLP 2.0 production pipeline wiring (Sprint 14 content + Sprint 15 layouts + Devanagari fix + Rebuild)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from vlp.config import DEFAULT_STYLE
from vlp.dashboard.generation_jobs import GenerationStore
from vlp.lessons import v2_adapter
from vlp.lessons.lesson import Lesson, validate
from vlp.render.compositor import Compositor
from vlp.render.text import FontBook, RenderReport, sanitize_display_text, wrap
from vlp.sources import textbook


def _sample_marathi_lesson() -> tuple[dict, object]:
    story_line = textbook.repair_text("हळूहळू जंगलातील झाडे बहरली. त्यांचा घमघमा   ाट पसरला.")
    lesson = {
        "id": "ep01",
        "title": "डोंगरदादा",
        "schema_version": 2,
        "language": "mr",
        "youtube": {"title": "डोंगरदादा", "description": "डोंगरदादा पाठ"},
        "header": {"primary": "MSCE शिष्यवृत्ती", "secondary": "मराठी · डोंगरदादा", "footer": "VLP 2.0"},
        "slides": [
            {
                "id": "s01-hook", "kind": "hook", "section_id": "hook",
                "title": "डोंगरदादा", "subtitle": "बालभारती इ. ४ थी", "badge": "शिष्यवृत्ती",
                "say": ["@title डोंगरदादा.", "@badge शिष्यवृत्ती."],
            },
            {
                "id": "s02-story", "kind": "text", "section_id": "story_or_poem",
                "heading": "जंगलाचा बहर",
                "body": [story_line, "सारे पक्षी वेगाने आले."],
                "say": [f"@b1 {story_line}", "@b2 सारे पक्षी वेगाने आले."],
            },
            {
                "id": "s03-vocab", "kind": "steps", "section_id": "words_and_meanings",
                "heading": "शब्दार्थ",
                "rows": [
                    {"pair": ["घमघमाट", "सगळीकडे सुगंध पसरणे"], "color": "blue"},
                    {"pair": ["थाट", "रुबाब, ऐट"], "color": "orange"},
                    {"pair": ["झुंबड उडणे", "गर्दी होणे"], "color": "green"},
                ],
                "say": ["@r1 घमघमाट म्हणजे सुगंध.", "@r2 थाट म्हणजे रुबाब.", "@r3 झुंबड उडणे म्हणजे गर्दी."],
            },
            {
                "id": "s04-mcq", "kind": "mcq", "section_id": "practice_mcqs",
                "q": "घमघमाट म्हणजे काय?",
                "options": ["सुगंध पसरणे", "अंधार होणे", "पाऊस पडणे", "वारा सुटणे"],
                "answer": 1,
                "say": [
                    "@q घमघमाट म्हणजे काय?", "@o1 सुगंध पसरणे", "@o2 अंधार होणे",
                    "@o3 पाऊस पडणे", "@o4 वारा सुटणे", {"timer": 6}, "@ans बरोबर उत्तर पर्याय एक.",
                ],
            },
            {
                "id": "s05-recap", "kind": "recap", "section_id": "revision",
                "heading": "उजळणी",
                "points": [story_line, "घमघमाट - सगळीकडे सुगंध पसरणे"],
                "say": ["@p1 जुनी ओळ.", "@p2 जुना शब्दार्थ."],
            },
        ],
    }
    outline = SimpleNamespace(
        chapter_title="डोंगरदादा",
        poem=False,
        sections=[
            SimpleNamespace(
                id="story_or_poem",
                items=[SimpleNamespace(id="i1", heading="जंगलाचा बहर", lines=[story_line], source=SimpleNamespace(page=43))],
            )
        ],
    )
    return lesson, outline


def test_devanagari_split_matra_and_cross_script_repair() -> None:
    assert textbook.repair_text("घमघमा   ाट") == "घमघमाट"
    assert textbook.repair_text("थाट\u2009-\u2009रुबाब. घमघमा   ाट") == "थाट - रुबाब. घमघमाट"
    assert textbook.repair_text("घमघम\u09beट") == "घमघमाट"
    assert textbook.repair_text("क   ाट") == "काट"
    assert sanitize_display_text("त्यांचा घमघमा   ाट पसरला.") == "त्यांचा घमघमाट पसरला."


def test_render_wrap_never_detaches_devanagari_matra() -> None:
    book = FontBook(DEFAULT_STYLE, "chai_hybrid")
    font = book.get(40)
    lines = wrap(font, "त्यांचा घमघमा   ाट सगळीकडे पसरला", 420)
    joined = " ".join(lines)
    assert "घमघमाट" in joined
    assert " ा" not in joined


def test_v2_adapter_enriches_metadata_and_eliminates_verbatim_recap(tmp_path: Path) -> None:
    lesson_data, outline = _sample_marathi_lesson()
    original_story = lesson_data["slides"][1]["body"][0]
    v2_adapter.enrich_exam_lesson_v2(
        lesson_data,
        exam="msce-scholarship",
        class_="class-4",
        subject="marathi",
        language="mr",
        outline=outline,  # type: ignore[arg-type]
        canonical_title="डोंगरदादा",
        pdf_checksum="b" * 64,
        depth_profile="standard",
    )
    assert lesson_data["depth_profile"] == "standard"
    assert lesson_data["source_mode"] == "textbook"
    assert len(lesson_data["provenance_digest"]) == 64
    assert lesson_data["meta"]["pipeline_version"] == "v2"

    recap = lesson_data["slides"][-1]
    assert recap["pedagogy_stage"] == "recap"
    assert recap["visual_intent"]["layout_family"] == "takeaway_checklist"
    assert original_story not in recap["points"]
    assert all(len(str(p).split()) <= 10 for p in recap["points"])

    # Must pass deterministic Lesson validation with zero errors
    lesson = Lesson(tmp_path / "lesson.json", lesson_data)
    errors = validate(lesson, DEFAULT_STYLE.get("speech_rules") or {}, DEFAULT_STYLE.get("voices") or {}, DEFAULT_STYLE)
    assert errors == []


@pytest.mark.parametrize("theme_name", ["chai_hybrid", "chalkboard", "editorial_cream"])
def test_v2_layouts_and_all_diagrams_render_cleanly(tmp_path: Path, theme_name: str) -> None:
    lesson_data, outline = _sample_marathi_lesson()
    v2_adapter.enrich_exam_lesson_v2(
        lesson_data,
        exam="msce-scholarship",
        class_="class-4",
        subject="marathi",
        language="mr",
        outline=outline,  # type: ignore[arg-type]
        canonical_title="डोंगरदादा",
        pdf_checksum="c" * 64,
    )
    # Add worked-step slides exercising all 4 Pillow diagram kinds
    for idx, spec in enumerate([
        {"kind": "place_value", "title": "स्थानिक किंमत", "number": 2456, "language": "mr"},
        {"kind": "number_line", "title": "संख्यारेषा", "min": 0, "max": 20, "highlight": [4, 11, 16]},
        {"kind": "fraction_bar", "title": "अपूर्णांक", "numerator": 3, "denominator": 5},
        {"kind": "concept_flow", "title": "पायऱ्या", "nodes": ["वाचन", "समज", "सराव"]},
    ], 1):
        lesson_data["slides"].append({
            "id": f"s9{idx}-diag",
            "kind": "steps",
            "heading": f"उदाहरण {idx}",
            "rows": [{"t": "पायरी एक", "color": "blue"}, {"t": "पायरी दोन", "color": "green"}],
            "pedagogy_stage": "guided_application",
            "visual_intent": {
                "purpose": "worked_steps",
                "layout_family": "worked_steps",
                "stage_label": "सोडवलेले उदाहरण",
                "accent": "green",
                "diagram_spec": spec,
            },
            "say": ["@r1 पायरी एक.", "@r2 पायरी दोन."],
        })

    lesson = Lesson(tmp_path / "v2.json", lesson_data)
    report = RenderReport()
    comp = Compositor(lesson, DEFAULT_STYLE, theme_name, report=report)
    cues = {**{f"r{k}": 0.1 * k for k in range(1, 6)}, **{f"b{k}": 0.1 * k for k in range(1, 6)},
            **{f"p{k}": 0.1 * k for k in range(1, 6)}, "title": 0.1, "badge": 0.2, "q": 0.1,
            "o1": 0.2, "o2": 0.3, "o3": 0.4, "o4": 0.5, "ans": 0.9}
    for i in range(len(lesson.slides)):
        built = comp.build_slide(i, {"start": 0.0, "end": 5.0, "cues": cues, "timers": []})
        im = comp.frame(built, 4.0)
        assert im.size == (1920, 1080)
    assert report.overflow == []
    assert report.missing_glyphs == {}


def test_generation_store_accepts_rebuild_only_for_textbook(tmp_path: Path) -> None:
    store = GenerationStore(tmp_path / "gen.db")
    job = store.create("marathi-4", ["lesson-01"], "textbook", "rebuild")
    assert job["action"] == "rebuild"
    assert job["provider"] == "textbook"
    with pytest.raises(ValueError):
        store.create("marathi-4", ["lesson-01"], "template", "rebuild")


def _fragmented_marathi_prose_lesson() -> tuple[dict, SimpleNamespace]:
    kp_lines = [
        "माझं आजचं आयुष्य इतरांच्या मानानं फार वेगळं आहे.",
        "बाबा गेल्यानंतर हा छंद माझ्या मदतीला धावून आला.",
        "कंपनीत माझा भटकेपणा सारखा चालू असे.",
        "कोल्हापूरला असताना आमची परिस्थिती तशी बिकटच होती.",
    ]
    vocab_pairs = [
        ("दिवंगत होणे", "निधन होणे."),
        ("स्नेही", "मित्र."),
        ("पाठबळ", "मदत."),
        ("राग", "संगीतातील विशिष्ट स्वररचना."),
        ("चिजा", "संगीतातील राग गायनासाठी तयार केलेली रचना."),
        ("निगडित", "संबंधित."),
        ("गतकाल", "मागील काळ."),
    ]
    slides: list[dict] = [
        {
            "id": "s01-hook",
            "kind": "hook",
            "section_id": "hook",
            "title": "माझ्या आठवणी",
            "badge": "आजचा पाठ",
            "content_id": "c-hook",
            "narration_kind": "copied_slide_text",
            "provenance": {"location_precision": "exact"},
            "say": ["@title hook:माझ्या आठवणी|0.4", "@badge hook:आजचा पाठ|0.4"],
        },
    ]
    for i, line in enumerate(kp_lines, 1):
        slides.append({
            "id": f"s0{i + 1}-kp",
            "kind": "text",
            "section_id": "key_points",
            "heading": "महत्त्वाचे मुद्दे",
            "body": [line],
            "content_id": f"c-kp-{i}",
            "narration_kind": "copied_slide_text",
            "provenance": {"location_precision": "exact"},
            "say": [f"@b1 n:{line}|0.4"],
        })
    # 3+3+1 fragmented vocab slides (stranding 7th word alone)
    for g_idx, grp in enumerate([vocab_pairs[:3], vocab_pairs[3:6], vocab_pairs[6:]], 1):
        slides.append({
            "id": f"s0{g_idx + 5}-vocab",
            "kind": "steps",
            "section_id": "words_and_meanings",
            "heading": "शब्द आणि अर्थ",
            "rows": [{"pair": [w, m], "color": "blue"} for w, m in grp],
            "content_id": f"c-v-{g_idx}",
            "narration_kind": "copied_slide_text",
            "provenance": {"location_precision": "exact"},
            "say": [f"@r{j} ex:{w} म्हणजे {m}|0.45" for j, (w, m) in enumerate(grp, 1)],
        })
    # Generic syllabus dump how_its_asked
    slides.append({
        "id": "s09-asked",
        "kind": "text",
        "section_id": "how_its_asked",
        "heading": "परीक्षेत प्रश्न कसे विचारतात?",
        "body": ["अधोरेखित शब्दाचा अर्थ", "व्याकरण", "वाक्प्रचार आणि म्हणी", "उताऱ्यावरील प्रश्न"],
        "content_id": "c-asked",
        "narration_kind": "copied_slide_text",
        "provenance": {"location_precision": "exact"},
        "say": ["@b1 n:अधोरेखित शब्दाचा अर्थ|0.4", "@b2 n:व्याकरण|0.4", "@b3 n:वाक्प्रचार आणि म्हणी|0.4", "@b4 n:उताऱ्यावरील प्रश्न|0.4"],
    })
    # 6 vocab-only MCQs with recycled options
    for m_idx, (w, m) in enumerate(vocab_pairs[:6], 1):
        others = [mm for _, mm in vocab_pairs if mm != m][:3]
        opts = [m, *others]
        slides.append({
            "id": f"s{m_idx + 9:02d}-mcq",
            "kind": "mcq",
            "section_id": "practice_mcqs",
            "q": f"'{w}' या शब्दाचा अर्थ काय?",
            "options": opts,
            "answer": 1,
            "answer_text": [m],
            "origin": "book's word list",
            "thinking_seconds": 6,
            "content_id": f"c-mcq-{m_idx}",
            "narration_kind": "copied_slide_text",
            "provenance": {"location_precision": "exact"},
            "say": [
                f"@q q:'{w}' या शब्दाचा अर्थ काय?|0.55",
                f"@o1 n:पर्याय एक: {opts[0]}|0.3",
                f"@o2 n:पर्याय दोन: {opts[1]}|0.3",
                f"@o3 n:पर्याय तीन: {opts[2]}|0.3",
                f"@o4 n:पर्याय चार: {opts[3]}|0.3",
                {"timer": 6},
                f"@ans ans:बरोबर उत्तर पर्याय एक, {m}|0.5",
            ],
        })
    # 2 duplicate quick_revision recap slides (triggers the 3:01-3:10 double-play bug before fix)
    for r_idx in (1, 2):
        slides.append({
            "id": f"s{15 + r_idx:02d}-recap",
            "kind": "recap",
            "section_id": "quick_revision",
            "heading": "झटपट उजळणी",
            "points": kp_lines[:2] if r_idx == 1 else [f"{w} – {m}" for w, m in vocab_pairs[:2]],
            "content_id": f"c-recap-{r_idx}",
            "narration_kind": "copied_slide_text",
            "provenance": {"location_precision": "derived"},
            "say": ["@p1 ex:उजळणी एक|0.35", "@p2 ex:उजळणी दोन|0.35"],
        })

    lesson_data = {
        "schema_version": 2,
        "id": "ch08",
        "title": "माझ्या आठवणी",
        "language": "mr",
        "slides": slides,
        "youtube": {"title": "माझ्या आठवणी — शिष्यवृत्ती"},
        "meta": {},
    }
    outline = SimpleNamespace(
        poem=False,
        title="माझ्या आठवणी",
        sections=[
            SimpleNamespace(
                id="key_points",
                items=[
                    SimpleNamespace(heading="महत्त्वाचे मुद्दे", lines=[line], source=SimpleNamespace(page=37))
                    for line in kp_lines
                ],
            ),
            SimpleNamespace(
                id="words_and_meanings",
                items=[
                    SimpleNamespace(
                        heading="शब्द आणि अर्थ",
                        lines=[f"{w} – {m}" for w, m in vocab_pairs],
                        source=SimpleNamespace(page=38),
                    ),
                ],
            ),
        ],
    )
    return lesson_data, outline


def test_recap_zero_duplication_and_single_slide_collapse(tmp_path: Path) -> None:
    lesson_data, outline = _fragmented_marathi_prose_lesson()
    v2_adapter.enrich_exam_lesson_v2(
        lesson_data,
        exam="msce-scholarship",
        class_="class-4",
        subject="marathi",
        language="mr",
        outline=outline,  # type: ignore[arg-type]
        canonical_title="माझ्या आठवणी",
        pdf_checksum="d" * 64,
    )
    recaps = [s for s in lesson_data["slides"] if s.get("kind") == "recap" or s.get("section_id") == "quick_revision"]
    assert len(recaps) == 1, "Multiple quick_revision slides must collapse into a single recap slide"
    recap = recaps[0]
    spoken_lines = [
        str(x).split(":", 1)[-1].split("|", 1)[0].strip()
        for x in recap["say"]
        if isinstance(x, str) and not x.startswith("~")
    ]
    assert len(spoken_lines) == len(set(spoken_lines)), f"Duplicate recap narration lines: {spoken_lines}"
    assert len(recap["points"]) == len(set(recap["points"]))
    assert "माझ्या आठवणी" in recap["visual_intent"]["callout"]["body"]

    lesson = Lesson(tmp_path / "recap.json", lesson_data)
    assert validate(lesson, DEFAULT_STYLE.get("speech_rules") or {}, DEFAULT_STYLE.get("voices") or {}, DEFAULT_STYLE) == []


def test_marathi_six_part_rebalance_story_vocab_worked_mixed_mcqs(tmp_path: Path) -> None:
    lesson_data, outline = _fragmented_marathi_prose_lesson()
    v2_adapter.enrich_exam_lesson_v2(
        lesson_data,
        exam="msce-scholarship",
        class_="class-4",
        subject="marathi",
        language="mr",
        outline=outline,  # type: ignore[arg-type]
        canonical_title="माझ्या आठवणी",
        pdf_checksum="e" * 64,
    )
    slides = lesson_data["slides"]

    # 1. Story Summary: consolidated into 1 slide with 3-4 bullets + chapter-specific callout (no boilerplate)
    kp_slides = [s for s in slides if s.get("section_id") == "key_points"]
    assert len(kp_slides) == 1
    assert 3 <= len(kp_slides[0]["body"]) <= 4
    assert kp_slides[0]["heading"] == "मुख्य भावार्थ"
    callout_body = kp_slides[0]["visual_intent"]["callout"]["body"]
    assert "महत्त्वाच्या घटना, पात्रे आणि कठीण शब्द लक्षात ठेवा" not in callout_body
    assert "माझ्या आठवणी" in callout_body

    # 2. Vocabulary: balanced even count (6 cards on 1 slide, no lonely 7th card) + pause tokens between cards
    vocab_slides = [s for s in slides if s.get("section_id") == "words_and_meanings"]
    assert len(vocab_slides) == 1
    assert len(vocab_slides[0]["rows"]) == 6
    pauses = [x for x in vocab_slides[0]["say"] if isinstance(x, str) and x.startswith("~")]
    assert len(pauses) == 5, "Expected explicit pause token between every consecutive vocab card"

    # 3. Exam pattern -> 1 worked example replacing generic syllabus dump
    how_slides = [s for s in slides if s.get("section_id") == "how_its_asked"]
    assert len(how_slides) == 1
    assert how_slides[0]["kind"] == "steps"
    assert how_slides[0]["visual_intent"]["layout_family"] == "worked_steps"
    assert len(how_slides[0]["rows"]) == 3

    # 4. Practice MCQs: 3-4 mixed questions (vocab + comprehension), distinct distractor sets
    mcqs = [s for s in slides if s.get("kind") in ("mcq", "practice")]
    assert 3 <= len(mcqs) <= 4
    vocab_mcqs = [m for m in mcqs if "अर्थ काय" in m["q"]]
    comp_mcqs = [m for m in mcqs if "रिकामी जागा भरा" in m["q"]]
    assert len(vocab_mcqs) == 2
    assert 1 <= len(comp_mcqs) <= 2
    option_sets = [frozenset(m["options"]) for m in mcqs]
    assert len(option_sets) == len(set(option_sets)), "MCQ option sets must not be recycled identically"

    # 5. Every slide <= 25 visible words and passes full Lesson validation
    for sl in slides:
        assert v2_adapter._slide_visible_words(sl) <= 25, f"Slide {sl['id']} exceeded 25 visible words"
    lesson = Lesson(tmp_path / "rebalanced.json", lesson_data)
    assert validate(lesson, DEFAULT_STYLE.get("speech_rules") or {}, DEFAULT_STYLE.get("voices") or {}, DEFAULT_STYLE) == []
