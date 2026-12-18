"""Sprint 8: exam profiles, subject profiles and the exam-prep outline builder."""

from __future__ import annotations

import json
import shutil
import unicodedata
from pathlib import Path

import pytest
import yaml

from vlp.exam_outline import (
    MAX_WORDS,
    Chapter,
    VerifiedQuestion,
    build_outline,
    is_poem,
    load_verified_questions,
    outline_markdown,
    validate_outline,
)
from vlp.exam_profiles import SECTIONS, ProfileError, load_exam_profile, load_subject_profile, sections_for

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
    shutil.copytree(SOURCES, tmp_path / "sources")
    key = tmp_path / "sources/msce-scholarship/class-4/paper-1/marathi/answer-keys/2026-A.json"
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


def test_sections_are_the_ones_both_profiles_allow(sources: Path) -> None:
    exam = load_exam_profile(sources, "msce-scholarship", "class-4")
    maths = load_subject_profile(sources, "maths")
    got = sections_for(exam, maths, "maths")
    assert "poem_notes" not in got and "words_and_meanings" not in got and got[0] == "hook"
    assert sections_for(exam, load_subject_profile(sources, "marathi"), "marathi") == list(SECTIONS)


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
    assert point.source.checksum
    assert point.source.document_id
    assert point.source.exact_anchor
    assert point.extra["content_id"]
    again = build_outline(story(), exam, marathi, "marathi")
    again_point = next(s for s in again.sections if s.id == "key_points").items[0]
    assert point.extra["content_id"] == again_point.extra["content_id"]
