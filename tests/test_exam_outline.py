"""Sprint 8: exam profiles, subject profiles and the exam-prep outline builder."""

from __future__ import annotations

import hashlib
import json
import shutil
import unicodedata
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from vlp.lessons.exam_outline import (
    MAX_WORDS,
    Chapter,
    VerifiedQuestion,
    build_outline,
    is_poem,
    load_verified_questions,
    outline_markdown,
    validate_outline,
)
from vlp.lessons.exam_profiles import SECTIONS, ProfileError, load_exam_profile, load_subject_profile, sections_for

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "sources"

POEM_PAGES = [
    (11, "१. हीच अमुची प्रार्थना\nऐका.ऐका. म्हणा.म्हणा. वाचा.वाचा. हीच अमुची प्रार्थना\nअन् हेच अमुचे मागणे\n"
         "माणसाने माणसाशी\nमाणसासम वागणे ॥ ध्रु ॥\n\nभोवताली दाटला\nअंधार दुःखाचा जरी\nसूर्य सत्याचा उद्या\n"
         "उगवेल आहे खात्री\nतोवरी देई आम्हाला\nकाजव्यांचे जागणे\nमाणसाने माणसाशी\nमाणसासम वागणे ॥१॥\n-समीर सामंत\n"),
]
STORY_PAGES = [
    (18, "३. कौतुकाची थाप\nपावसाळ्याचे दिवस होते. शाळा सुटली. मुले घरी गेली.\n   अचानक सोसाट्याचा वारा सुटला.\n"
         "   वादळाची पर्वा न करता मुले गोठ्यात गेली.\n-अय्युब पठाण\n"),
    (20, "नवीन शब्द शिकू या.\nदावणी - जनावरांना बांधण्याची जागा. हंबरणे - गाय वासराचा आवाज. पाचट - पाचोळा. "
         "दावे - जनावरांना बांधण्याची दोरी. वार्ता - बातमी.\n"),
]


@pytest.fixture
def sources(tmp_path: Path) -> Path:
    target = tmp_path / "sources"
    required = [
        "msce-scholarship/class-4/exam-profile.yaml",
        "msce-scholarship/class-7/exam-profile.yaml",
        "jnvst/class-5/exam-profile.yaml",
        "subjects/marathi.yaml",
        "subjects/english.yaml",
        "subjects/maths.yaml",
        "subjects/intelligence.yaml",
    ]
    for relative in required:
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SOURCES / relative, destination)
    key = target / "msce-scholarship/class-4/paper-1/marathi/answer-keys/2026-A.json"
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(json.dumps({"exam": "x", "year": 2026, "set": "A", "source": "official",
                               "answers": {"2": 2, "8": 3}}), encoding="utf-8")
    return tmp_path / "sources"


def profiles(sources: Path, subject: str = "marathi"):
    return load_exam_profile(sources, "msce-scholarship", "class-4"), load_subject_profile(sources, subject)


def story(lesson_id: str = "lesson-0301", pages=None) -> Chapter:
    return Chapter(lesson_id, "कौतुकाची थाप", STORY_PAGES if pages is None else pages, 10)


# ---------------------------------------------------------------- profiles
def test_all_three_exam_profiles_and_subject_profiles_load(sources: Path) -> None:
    for exam, cls in (("msce-scholarship", "class-4"), ("msce-scholarship", "class-7"), ("jnvst", "class-5")):
        profile = load_exam_profile(sources, exam, cls)
        assert profile.papers and all(p.get("source", "").startswith("https://") for p in profile.papers)
    for subject in ("marathi", "english", "maths", "intelligence", "arithmetic", "mental-ability"):
        assert load_subject_profile(sources, subject).sections
    with pytest.raises(ProfileError, match="explicit supported lesson language"):
        load_subject_profile(sources, "language")
    assert load_subject_profile(sources, "language", language="en").id == "english"
    assert load_subject_profile(sources, "language", language="mr").id == "marathi"


def test_unknown_values_are_kept_and_listed(sources: Path) -> None:
    profile = load_exam_profile(sources, "msce-scholarship", "class-7")
    unknown = profile.unknowns()
    assert "papers[paper-1].marks" in unknown and "papers[paper-2].duration_minutes" in unknown
    assert load_exam_profile(sources, "jnvst", "class-5").unknowns() == []


@pytest.mark.parametrize("change", [
    {"version": 2},
    {"lesson_sections": {"marathi": ["hook", "summary"]}},
    {"lesson_sections": {"marathi": ["key_points", "hook"]}},
    {"lesson_sections": {"marathi": ["hook", "hook"]}},
    {"exam": "other"},
    {"papers": [{"id": "paper-1"}]},
    {"papers": [{"id": "paper-1", "source": "official", "questions": 0}]},
    {"verified_questions": [{"key": "bad", "items": [None]}]},
    {"question_types": {"marathi": {"source": "official", "types": [{"id": "x", "label": "X"},
                                                                        {"id": "x", "label": "Duplicate"}]}}},
])
def test_invalid_exam_profile_is_rejected(sources: Path, change: dict) -> None:
    path = sources / "msce-scholarship/class-4/exam-profile.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data.update(change)
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ProfileError):
        load_exam_profile(sources, "msce-scholarship", "class-4")


def test_missing_profile_is_rejected(sources: Path) -> None:
    with pytest.raises(ProfileError, match="not found"):
        load_exam_profile(sources, "nmms", "class-8")
    with pytest.raises(ProfileError, match="not found"):
        load_subject_profile(sources, "history")


def test_unsupported_math_generator_is_rejected(sources: Path) -> None:
    path = sources / "subjects/maths.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["mcq_templates"] = ["unsupported-generator"]
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ProfileError, match="unsupported"):
        load_subject_profile(sources, "maths")


def test_sections_are_the_ones_both_profiles_allow(sources: Path) -> None:
    exam = load_exam_profile(sources, "msce-scholarship", "class-4")
    maths = load_subject_profile(sources, "maths")
    got = sections_for(exam, maths, "maths")
    assert "poem_notes" not in got and "words_and_meanings" not in got and got[0] == "hook"
    assert sections_for(exam, load_subject_profile(sources, "marathi"), "marathi") == list(SECTIONS)
    jnv = load_exam_profile(sources, "jnvst", "class-5")
    english = load_subject_profile(sources, "language", language="en")
    assert sections_for(jnv, english, "language") == english.sections


# ---------------------------------------------------------------- outline rules
def test_poem_detection() -> None:
    assert is_poem("सरावन मईन्यात (कविता)") and is_poem("हीच अमुची प्रार्थना (प्रार्थना)")
    assert not is_poem("कौतुकाची थाप")


def test_poem_sections_and_conditional_sections(sources: Path) -> None:
    exam, marathi = profiles(sources)
    poem = build_outline(Chapter("lesson-0101", "हीच अमुची प्रार्थना (प्रार्थना)", POEM_PAGES, 10), exam, marathi, "marathi")
    ids = [s.id for s in poem.sections]
    assert poem.poem and "poem_notes" in ids
    assert "words_and_meanings" not in ids and "practice_mcqs" not in ids  # no word list: left out, not filled
    assert any("no word list" in w for w in poem.warnings)
    prose = build_outline(story(), exam, marathi, "marathi")
    assert not prose.poem and "poem_notes" not in [s.id for s in prose.sections]
    assert ids == [s for s in SECTIONS if s in ids]


def test_poem_key_points_use_each_stanza_opening_line(sources: Path) -> None:
    exam, marathi = profiles(sources)
    opening_lines = ["पहिले कडवे सुरू", "दुसरे कडवे सुरू", "तिसरे कडवे सुरू", "चौथे कडवे सुरू"]
    long_line = " ".join(["पाऊस"] * 25)
    endings = ["॥ ध्रु ॥", "॥१॥", "॥२॥", "॥३॥"]
    poem_text = "१. पावसाची कविता\n" + "\n".join(
        f"{opening}\n{long_line} {ending}" for opening, ending in zip(opening_lines, endings, strict=True)
    )
    chapter = Chapter("lesson-poem", "पावसाची कविता (कविता)", [(11, poem_text)], 10)

    out = build_outline(chapter, exam, marathi, "marathi")

    points = next(section for section in out.sections if section.id == "key_points").items
    assert [point.lines[0] for point in points] == opening_lines
    assert [point.source.stanza for point in points] == [1, 2, 3, 4]
    assert all(point.words() <= MAX_WORDS for point in points)
    assert out.coverage is not None
    assert out.coverage.total_paragraphs == out.coverage.paragraphs_represented == 4
    assert out.coverage.middle_covered


def test_poem_coverage_does_not_claim_a_missing_middle_stanza(sources: Path) -> None:
    exam, marathi = profiles(sources)
    long_opening = " ".join(["पाऊस"] * 26)
    poem_text = (
        "१. पावसाची कविता\n"
        "पहिले कडवे सुरू\nपहिल्या कडव्याची पुढची ओळ ॥ ध्रु ॥\n"
        f"{long_opening}\nमधल्या कडव्याची पुढची ओळ ॥१॥\n"
        "तिसरे कडवे सुरू\nतिसऱ्या कडव्याची पुढची ओळ ॥२॥"
    )
    chapter = Chapter("lesson-poem", "पावसाची कविता (कविता)", [(11, poem_text)], 10)

    out = build_outline(chapter, exam, marathi, "marathi")

    assert out.coverage is not None
    assert out.coverage.total_paragraphs == 3
    assert out.coverage.paragraphs_represented == 2
    assert out.coverage.beginning_covered and out.coverage.ending_covered
    assert not out.coverage.middle_covered


def test_vocabulary_comes_from_the_book_list(sources: Path) -> None:
    exam, marathi = profiles(sources)
    out = build_outline(story(), exam, marathi, "marathi")
    words = next(s for s in out.sections if s.id == "words_and_meanings")
    entries = [line for i in words.items for line in i.lines]
    assert entries[:2] == ["दावणी – जनावरांना बांधण्याची जागा.", "हंबरणे – गाय वासराचा आवाज."]
    assert all(i.source.pdf_page == 20 and i.source.printed_page == 10 for i in words.items)


def test_word_meaning_mcqs_use_the_book_meaning_as_answer(sources: Path) -> None:
    exam, marathi = profiles(sources)
    out = build_outline(story(), exam, marathi, "marathi")
    mcqs = next(s for s in out.sections if s.id == "practice_mcqs").items
    book = {"दावणी": "जनावरांना बांधण्याची जागा.", "हंबरणे": "गाय वासराचा आवाज.", "पाचट": "पाचोळा.",
            "दावे": "जनावरांना बांधण्याची दोरी.", "वार्ता": "बातमी."}
    assert mcqs
    for m in mcqs:
        word = m.lines[0].split("'")[1]
        options = [line.split(") ", 1)[1] for line in m.lines[1:]]
        assert len(options) == 4 and len(set(options)) == 4
        assert options[m.extra["answer"][0] - 1] == book[word]
        assert m.extra["origin"] == "book's word list"
        assert m.extra["derived_from"] == m.source.derived_from


def test_verified_questions_need_the_official_key(sources: Path) -> None:
    exam, _ = profiles(sources)
    got, warnings = load_verified_questions(exam, sources)
    assert [v.q for v in got] == [2, 8] and got[0].answer == [2]
    assert len(warnings) == 2  # Q18 and Q20 are not in this test key
    (sources / "msce-scholarship/class-4/paper-1/marathi/answer-keys/2026-A.json").unlink()
    got, warnings = load_verified_questions(exam, sources)
    assert got == [] and len(warnings) == 4


def test_past_question_used_only_when_it_matches_the_chapter(sources: Path) -> None:
    exam, marathi = profiles(sources)
    match = VerifiedQuestion("k", 5, "दावणी आणि हंबरणे आणि पाचोळा यांबद्दल?", ["a", "b", "c", "d"], [1], "src")
    other = VerifiedQuestion("k", 6, "कोकणची राणी कोणाला म्हटले आहे?", ["गाडी", "बाग"], [1], "src")
    out = build_outline(story(), exam, marathi, "marathi", [match, other])
    mcqs = next(s for s in out.sections if s.id == "practice_mcqs").items
    assert mcqs[0].extra["origin"] == "answer key" and mcqs[0].lines[0] == match.prompt
    assert mcqs[0].extra["question_ref"] == {"key": "k", "q": 5}
    assert all(m.lines[0] != other.prompt for m in mcqs)


def test_word_limit_stable_ids_and_provenance(sources: Path) -> None:
    exam, marathi = profiles(sources)
    out = build_outline(story(), exam, marathi, "marathi")
    ids = [i.id for s in out.sections for i in s.items]
    assert len(ids) == len(set(ids))
    assert all(i.words() <= MAX_WORDS for s in out.sections for i in s.items)
    assert ids[0] == "lesson-0301-hook-01"
    points = next(s for s in out.sections if s.id == "key_points").items
    assert points[0].source.paragraph == 1 and points[0].source.pdf_page == 18
    assert all(p.lines[0].endswith(".") for p in points)  # whole sentences, never cut


def test_same_input_gives_same_output(sources: Path) -> None:
    exam, marathi = profiles(sources)
    a = build_outline(story(), exam, marathi, "marathi").to_json()
    b = build_outline(story(), exam, marathi, "marathi").to_json()
    assert json.dumps(a, ensure_ascii=False) == json.dumps(b, ensure_ascii=False)


def test_marathi_unicode_is_preserved(sources: Path) -> None:
    exam, marathi = profiles(sources)
    out = build_outline(story(), exam, marathi, "marathi")
    text = outline_markdown(out)
    assert "कौतुकाची थाप" in text and "\ufffd" not in text
    assert unicodedata.is_normalized("NFC", text)


def test_missing_source_gives_warnings_not_invented_text(sources: Path) -> None:
    exam, marathi = profiles(sources)
    out = build_outline(story(pages=[(18, "12")]), exam, marathi, "marathi")
    assert any("No chapter text" in w for w in out.warnings)
    assert not any(s.id in ("key_points", "words_and_meanings", "practice_mcqs") for s in out.sections)
    empty = build_outline(story(pages=[]), exam, marathi, "marathi")
    assert empty.warnings


def test_long_sentences_are_not_cut(sources: Path) -> None:
    exam, marathi = profiles(sources)
    long = "एक दोन तीन चार पाच सहा सात आठ नऊ दहा अकरा बारा तेरा चौदा पंधरा सोळा."
    out = build_outline(story(pages=[(18, "३. कौतुकाची थाप\n" + long + "\n")]), exam, marathi, "marathi")
    assert not any(s.id == "key_points" for s in out.sections)
    assert any("reliable shortening" in w for w in out.warnings)


def test_beginning_middle_ending_key_point_coverage(sources: Path) -> None:
    exam, marathi = profiles(sources)
    pages = [(18, "पहिला महत्त्वाचा प्रसंग आहे.\nदुसरा मधला प्रसंग आहे.\nअंतिम परिणाम झाला.")]
    out = build_outline(story(pages=pages), exam, marathi, "marathi")
    assert out.coverage is not None
    assert out.coverage.total_paragraphs >= 1
    assert out.coverage.beginning_covered
    assert out.coverage.ending_covered


def test_source_event_markers_include_an_important_event_outside_even_sampling(sources: Path) -> None:
    exam, marathi = profiles(sources)
    pages = [(18, "३. कौतुकाची थाप\n"
                   "पहिली घटना घडली.\n\n"
                   "दुसरी घटना पुढे आली.\n\n"
                   "मुलांनी वासराला संकटातून बाहेर काढले आणि त्याचा जीव वाचवला.\n\n"
                   "पुढील प्रसंग सुरू झाला.\n\n"
                   "आणखी एक घटना घडली.\n\n"
                   "शेवटचा परिणाम दिसला.")]
    out = build_outline(story(pages=pages), exam, marathi, "marathi")
    points = [item.lines[0] for section in out.sections if section.id == "key_points" for item in section.items]
    assert any("वाचव" in point for point in points)
    assert out.coverage is not None and out.coverage.important_anchors_represented >= 1


def test_vocabulary_entries_group_in_threes_and_keep_provenance(sources: Path) -> None:
    exam, marathi = profiles(sources)
    out = build_outline(story(), exam, marathi, "marathi")
    section = next(s for s in out.sections if s.id == "words_and_meanings")
    assert len(section.items) <= 6
    assert all(i.words() <= MAX_WORDS for i in section.items)
    assert all(len(i.extra["sources"]) >= 1 for i in section.items)
    assert all(i.extra["content_id"] for i in section.items)


def test_marathi_section_titles_and_exam_types_are_localised(sources: Path) -> None:
    exam, marathi = profiles(sources)
    out = build_outline(story(), exam, marathi, "marathi")
    titles = {s.id: s.title for s in out.sections}
    assert titles["key_points"] == "महत्त्वाचे मुद्दे"
    assert titles["practice_mcqs"] == "सराव प्रश्न"
    how = next(s for s in out.sections if s.id == "how_its_asked")
    assert how.title == "परीक्षेत प्रश्न कसे विचारतात?"
    assert "अधोरेखित शब्दाचा अर्थ" in " / ".join(how.items[0].lines)


def test_outline_quality_validator_reports_ready_with_warnings(sources: Path) -> None:
    exam, marathi = profiles(sources)
    out = build_outline(story(), exam, marathi, "marathi")
    result = validate_outline(out)
    assert result["status"] in ("Ready", "Ready with warnings", "Needs review")
    assert isinstance(result["errors"], list)
    assert isinstance(result["warnings"], list)


def test_source_provenance_and_stable_content_id(sources: Path) -> None:
    exam, marathi = profiles(sources)
    out = build_outline(story(), exam, marathi, "marathi")
    point = next(s for s in out.sections if s.id == "key_points").items[0]
    assert point.source.checksum is None
    assert point.source.content_checksum
    assert point.source.document_id is None
    assert point.source.exact_anchor
    assert point.extra["content_id"]
    assert point.slide_id == point.extra["content_id"]
    again = build_outline(story(), exam, marathi, "marathi")
    again_point = next(s for s in again.sections if s.id == "key_points").items[0]
    assert point.extra["content_id"] == again_point.extra["content_id"]


def test_source_file_checksum_and_page_provenance(sources: Path, tmp_path: Path) -> None:
    exam, marathi = profiles(sources)
    source_file = tmp_path / "synthetic-book.pdf"
    source_bytes = b"synthetic source file"
    source_file.write_bytes(source_bytes)
    chapter = Chapter(
        "lesson-0301", "कौतुकाची थाप", STORY_PAGES, 10,
        source_document_id="synthetic-book", source_path=str(source_file),
    )
    out = build_outline(chapter, exam, marathi, "marathi")
    point = next(s for s in out.sections if s.id == "key_points").items[0]
    vocab = next(s for s in out.sections if s.id == "words_and_meanings").items[0]
    assert point.source.checksum == hashlib.sha256(source_bytes).hexdigest()
    assert point.source.pdf_page == 18
    assert point.source.pdf_pages == [18]
    assert vocab.source.pdf_page == 20
    assert vocab.source.pdf_pages == [20]
    assert point.source.content_checksum


def test_paragraph_provenance_keeps_every_pdf_page(sources: Path) -> None:
    exam, marathi = profiles(sources)
    pages = [
        (18, "३. कौतुकाची थाप\nपावसाळ्यात मुलांनी वासराला संकटातून बाहेर काढले"),
        (19, "आणि त्याचा जीव वाचवला."),
    ]
    out = build_outline(story(pages=pages), exam, marathi, "marathi")
    point = next(s for s in out.sections if s.id == "key_points").items[0]
    assert point.source.pdf_page == 18
    assert point.source.pdf_pages == [18, 19]


def test_outline_schema_includes_title_language_objectives_and_narration(sources: Path) -> None:
    exam, marathi = profiles(sources)
    out = build_outline(Chapter("lesson-0301", "कौतुकाची थाप", STORY_PAGES, 10, "marathi"),
                        exam, marathi, "marathi")
    data = out.to_json()
    assert data["schema_version"] == 1
    assert data["title"] == "कौतुकाची थाप"
    assert data["language"] == "mr"
    assert data["learning_objectives"]
    assert all(item["narration"] for section in data["sections"] for item in section["items"])
    assert all(item["slide_id"] for section in data["sections"] for item in section["items"])


def test_vocabulary_long_definitions_are_split_without_losing_words(sources: Path) -> None:
    exam, marathi = profiles(sources)
    subject = replace(marathi, vocabulary_max_words=12)
    meaning = "एक दोन तीन चार पाच सहा सात आठ नऊ दहा अकरा बारा तेरा चौदा पंधरा"
    chapter = story(pages=[(18, "३. कौतुकाची थाप\nपावसाळा.\n"),
                           (20, f"नवीन शब्द शिकू या.\nशब्द - {meaning}.\n")])
    out = build_outline(chapter, exam, subject, "marathi")
    section = next(s for s in out.sections if s.id == "words_and_meanings")
    visible = " ".join(line for item in section.items for line in item.lines)
    assert all(item.words() <= 12 for item in section.items)
    assert all(token in visible for token in meaning.split())
    assert len(section.items) > 1
    assert any("split across slides" in warning for warning in out.warnings)


def test_math_profile_warns_when_no_source_arithmetic_is_available(sources: Path) -> None:
    exam = load_exam_profile(sources, "msce-scholarship", "class-4")
    maths = load_subject_profile(sources, "maths")
    assert maths.mcq_templates == ["arithmetic"]
    out = build_outline(story(), exam, maths, "maths")
    assert any("No source-backed practice MCQs could be made" in warning for warning in out.warnings)


def test_arithmetic_mcqs_are_source_backed_and_programmatically_checked(sources: Path) -> None:
    exam = load_exam_profile(sources, "msce-scholarship", "class-4")
    maths = load_subject_profile(sources, "maths")
    chapter = Chapter(
        "lesson-math", "गणित सराव", [(32, "३ + ४ = ?\n५ - २ = ४\n")], 10, "mr"
    )
    out = build_outline(chapter, exam, maths, "maths")
    mcqs = next(section for section in out.sections if section.id == "practice_mcqs").items
    assert len(mcqs) == 1
    question = mcqs[0]
    options = [line.split(") ", 1)[1] for line in question.lines[1:]]
    assert len(options) == 4 and len(set(options)) == 4
    assert options[question.extra["answer"][0] - 1] == "7"
    assert question.source.exact_anchor == "३ + ४ = ?"
    assert question.source.pdf_page == 32
    assert question.extra["origin"] == "deterministic arithmetic"
    assert not any(character.isdigit() for line in question.narration for character in line)
    assert any("conflicts with calculation" in warning for warning in out.warnings)
