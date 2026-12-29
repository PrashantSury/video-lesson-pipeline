"""Sprint 8.3: comprehensive regression tests for quality validation, provenance, coverage, MCQ safety, and checks."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

import pytest

from test_exam_outline import POEM_PAGES, profiles, sources, story  # noqa: F401
from vlp.lessons import exam_outline
from vlp.lessons.exam_outline import (
    MAX_WORDS,
    Chapter,
    Item,
    Outline,
    Section,
    Source,
    VerifiedQuestion,
    build_outline,
    recalculate_coverage,
    validate_outline,
)
from vlp.lessons.textbook_lesson import ChapterText


# ---------------------------------------------------------------- Task 1: Quality validator
def test_defect1_page_number_only_chapter_must_be_insufficient_source_content(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    chapter = Chapter("lesson-page-only", "कौतुकाची थाप", [(18, "12")], 10)
    out = build_outline(chapter, exam, marathi, "marathi")
    result = validate_outline(out)
    assert result["status"] == "Insufficient source content"
    assert result["status_code"] == "insufficient_source_content"
    assert result["usable"] is False
    assert result["meaningful_content"]["has_meaningful_content"] is False


@pytest.mark.parametrize("pages", [
    [],
    [(18, "")],
    [(18, "   \n12\n ")],
    [(18, "३. कौतुकाची थाप\n")],
])
def test_validator_rejects_empty_page_number_and_title_only_chapters(sources: Path, pages: list[tuple[int, str]]) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    chapter = Chapter("lesson-empty", "कौतुकाची थाप", pages, 10)
    out = build_outline(chapter, exam, marathi, "marathi")
    result = validate_outline(out)
    assert result["status"] == "Insufficient source content"
    assert "insufficient_source_content" in result["error_categories"]


def test_validator_rejects_hook_plus_exam_metadata_only(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    out = Outline(
        lesson_id="lesson-meta-only",
        exam_profile=exam.id,
        subject_profile=marathi.id,
        poem=False,
        sections=[
            Section("hook", "प्रास्ताविक", [
                Item("lesson-meta-only-hook-01", ["कौतुकाची थाप"], Source(pdf_page=18, note="chapter title"),
                     "आजचा पाठ", slide_id="s1", narration=["कौतुकाची थाप"]),
            ]),
            Section("how_its_asked", "परीक्षेत प्रश्न कसे विचारतात?", [
                Item("lesson-meta-only-how-01", ["व्याकरण"],
                     Source(note="exam profile", source_path=str(exam.path), verification_status="profile_source"),
                     "परीक्षेत प्रश्न कसे विचारतात?", slide_id="s2", narration=["व्याकरण"]),
            ]),
        ],
        warnings=[],
        title="कौतुकाची थाप",
        language="mr",
    )
    result = validate_outline(out)
    assert result["status"] == "Insufficient source content"
    assert result["meaningful_content"]["non_qualifying_only"] is True


def test_validator_rejects_author_only_poem(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    chapter = Chapter("lesson-author-only", "पावसाची कविता (कविता)", [(11, "१. पावसाची कविता\n- कवी नाव\n")], 10)
    out = build_outline(chapter, exam, marathi, "marathi")
    result = validate_outline(out)
    assert result["status"] == "Insufficient source content"
    assert result["usable"] is False


def test_validator_allows_valid_lesson_without_optional_word_list_as_ready_with_warnings(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    chapter = Chapter("lesson-0101", "हीच अमुची प्रार्थना (प्रार्थना)", POEM_PAGES, 10)
    out = build_outline(chapter, exam, marathi, "marathi")
    result = validate_outline(out)
    assert result["status"] == "Ready with warnings"
    assert result["usable"] is True
    assert result["meaningful_content"]["key_points_count"] >= 1


def test_validator_can_return_ready_for_complete_valid_outline(sources: Path, tmp_path: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    subject = replace(marathi, key_point_markers=["मदत"])
    source_file = tmp_path / "marathi-book.pdf"
    source_bytes = b"synthetic marathi book"
    source_file.write_bytes(source_bytes)
    chapter = Chapter(
        "lesson-mr-ready",
        "कौतुकाची थाप",
        [
            (18, "३. कौतुकाची थाप\nपहिली घटना घडली.\n\nमधली घटना मदत करून झाली.\n\nशेवटची घटना पूर्ण झाली.\n"),
            (20, "नवीन शब्द शिकू या.\n"
                 "दावणी - जागा. हंबरणे - आवाज. पाचट - पाचोळा. दावे - दोरी.\n"),
        ],
        10,
        "mr",
        source_document_id="marathi-book",
        source_path=str(source_file),
        source_checksum=hashlib.sha256(source_bytes).hexdigest(),
    )
    out = build_outline(chapter, exam, subject, "marathi")
    result = validate_outline(out)
    assert result["status"] == "Ready"
    assert result["status_code"] == "ready"
    assert result["errors"] == []
    assert result["warnings"] == []
    assert result["usable"] is True


def test_validator_flags_invalid_mcq_and_handles_malformed_metadata(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    out = build_outline(story(), exam, marathi, "marathi")
    mcqs = next(s for s in out.sections if s.id == "practice_mcqs").items
    mcqs[0].extra["answer"] = "not-a-list"
    mcqs[0].extra["answer_text"] = 123
    mcqs[0].extra["question_ref"] = "bad-ref"
    res = validate_outline(out)
    assert res["status"] == "Needs review"
    assert "invalid_mcq" in res["error_categories"]

    # Should not crash on malformed list/lines/extra shapes either.
    mcqs[0].extra["answer"] = [True]  # type: ignore[list-item]
    mcqs[0].lines = []
    res2 = validate_outline(out)
    assert res2["status"] == "Needs review"


# ---------------------------------------------------------------- Task 2: Independent source provenance
def test_defect2_poem_notes_must_own_independent_source_objects(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    chapter = Chapter("lesson-0101", "हीच अमुची प्रार्थना (प्रार्थना)", POEM_PAGES, 10)
    out = build_outline(chapter, exam, marathi, "marathi")
    notes = next(s for s in out.sections if s.id == "poem_notes").items
    assert len(notes) == 3
    assert notes[0].source is not notes[1].source
    assert notes[1].source is not notes[2].source
    assert notes[0].source is not notes[2].source
    notes[0].source.note = "mutated"
    assert notes[1].source.note != "mutated"
    assert notes[2].source.note != "mutated"
    assert notes[1].source.verification_status == "derived"
    assert notes[1].source.location_precision == "derived"
    assert notes[1].source.exact_anchor is None
    assert notes[1].source.derived_from
    assert notes[2].source.exact_anchor is not None and "ध्रु" in notes[2].source.exact_anchor
    assert notes[2].source.stanza == 1
    assert notes[2].source.verification_status == "source_text"


def test_all_sections_own_independent_source_objects(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    out = build_outline(story(), exam, marathi, "marathi")
    all_items = [item for section in out.sections for item in section.items]
    source_ids = [id(item.source) for item in all_items]
    assert len(source_ids) == len(set(source_ids))


def test_multipage_poem_retains_accurate_per_stanza_and_author_pages(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    pages = [
        (11, "१. पावसाची कविता\nपहिली ओळ आहे\nदुसरी ओळ आहे ॥ ध्रु ॥\n"),
        (12, "तिसरी ओळ आहे\nचौथी ओळ आहे ॥१॥\n- कवी नाव\n"),
    ]
    chapter = Chapter("lesson-mp", "पावसाची कविता (कविता)", pages, 10)
    out = build_outline(chapter, exam, marathi, "marathi")
    points = next(s for s in out.sections if s.id == "key_points").items
    assert points[0].source.pdf_pages == [11]
    assert points[1].source.pdf_pages == [12]
    notes = next(s for s in out.sections if s.id == "poem_notes").items
    poet_note, stanza_note, refrain_note = notes
    assert poet_note.source.pdf_page == 12
    assert poet_note.source.location_precision == "exact"
    assert stanza_note.source.pdf_pages == [11, 12]
    assert stanza_note.source.verification_status == "derived"
    assert refrain_note.source.pdf_pages == [11]
    assert refrain_note.source.stanza == 1


def test_unknown_author_location_is_not_guessed(sources: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    fake_text = ChapterText(
        paragraphs=[["पहिली ओळ आहे", "दुसरी ओळ आहे ॥१॥"]],
        author="अज्ञात कवी",
        poem=True,
        paragraph_pages=[[0]],
        paragraph_line_pages=[[0, 0]],
        author_page=None,
    )
    monkeypatch.setattr(exam_outline, "clean_chapter", lambda pages, title: fake_text)
    chapter = Chapter("lesson-no-author-page", "पावसाची कविता (कविता)", [(11, "x")], 10)
    out = build_outline(chapter, exam, marathi, "marathi")
    poet_note = next(s for s in out.sections if s.id == "poem_notes").items[0]
    assert poet_note.source.pdf_page is None
    assert poet_note.source.printed_page is None
    assert poet_note.source.pdf_pages == []
    assert poet_note.source.location_precision == "unresolved"


# ---------------------------------------------------------------- Task 3: Chapter coverage
def test_defect3_single_paragraph_with_one_selected_event_must_not_claim_full_coverage(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    pages = [(
        18,
        "३. कौतुकाची थाप\n"
        "पावसाळ्याचे दिवस होते. "
        "अचानक सोसाट्याचा वारा सुटल्यामुळे झाडांच्या फांद्या हलू लागल्या आणि आभाळात काळे ढग जमा होऊ लागले. "
        "शेवटी मुलांनी गोठ्यात जाऊन अडकलेल्या वासराला वाचवले आणि गावकऱ्यांनी त्यांचे भरभरून कौतुक केले.",
    )]
    out = build_outline(story(pages=pages), exam, marathi, "marathi")
    points = next(s for s in out.sections if s.id == "key_points").items
    assert len(points) == 1
    assert out.coverage is not None
    assert out.coverage.total_paragraphs == 1
    assert out.coverage.total_sentences == 3
    assert out.coverage.sentences_represented == 1
    assert out.coverage.beginning_covered is True
    assert out.coverage.middle_covered is False
    assert out.coverage.ending_covered is False
    assert out.coverage.educational_completeness == "not_established"


def test_coverage_distinguishes_found_omitted_not_found_and_unresolved_markers(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    subject = replace(marathi, key_point_markers=["म्हणून", "त्यामुळे", "शेवटी", "मदत", "वाचव"])
    pages = [(
        18,
        "३. कौतुकाची थाप\n"
        "सुरुवातीचा छोटा प्रसंग घडला.\n\n"
        "अचानक सोसाट्याचा वारा सुटला.\n\n"
        "त्यामुळे पालापाचोळा उडाला.\n\n"
        "म्हणून मुले गोठ्याकडे धावली.\n\n"
        "शेवटी वासराची सुटका झाली.\n\n"
        "मुलांनी वेळेवर मदत केली.\n\n"
        "आणखी एक साधा प्रसंग घडला.\n\n"
        "गावकऱ्यांनी मुलांचे खूप कौतुक केले पण ज्यांनी अजिबात लक्ष दिले नाही आणि मदत नाकारली ते तिथून निघून गेले.",
    )]
    # Here 'वाचव' is not found, multiple short marker paragraphs compete with budget (omitted),
    # and if a marker is only inside an unshortenable sentence it is unresolved.
    pages2 = [(
        18,
        "३. कौतुकाची थाप\n"
        "पावसाळ्याचे दिवस होते.\n\n"
        "त्यामुळे पालापाचोळा उडाला.\n\n"
        "म्हणून मुले धावली.\n\n"
        "शेवटी पाऊस थांबला.\n\n"
        "मदत मिळाल्यामुळे आनंद झाला.\n\n"
        "मुलांनी अडकलेल्या वासराला संकटातून बाहेर काढून त्याचा जीव वाचवला पण संपूर्ण गोठ्याचे छप्पर कोसळले नाही.\n\n"
        "गावकऱ्यांनी मुलांचे कौतुक केले.\n\n"
        "शेवटचा प्रसंग पूर्ण झाला.",
    )]
    out = build_outline(story(pages=pages2), exam, subject, "marathi")
    assert out.coverage is not None
    assert "वाचव" in out.coverage.markers_unresolved
    assert out.coverage.marker_status["वाचव"] == "unresolved"
    # Test omitted vs not_found with a long marker list exceeding MAX_KEY_POINTS:
    many_markers = replace(marathi, key_point_markers=["म्हणून", "त्यामुळे", "शेवटी", "मदत", "सुटका", "उपाय", "वाचव"])
    out_many = build_outline(story(pages=pages), exam, many_markers, "marathi")
    assert out_many.coverage is not None
    assert out_many.coverage.marker_status["वाचव"] == "not_found"
    assert "वाचव" in out_many.coverage.markers_not_found
    assert any(status == "found_and_represented" for status in out_many.coverage.marker_status.values())
    assert len(out_many.coverage.omitted_paragraphs) >= 1


def test_coverage_recalculated_after_slide_exclusion(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    pages = [(
        18,
        "३. कौतुकाची थाप\n"
        "पहिली घटना घडली.\n\n"
        "मधली घटना मदत करून झाली.\n\n"
        "शेवटची घटना पूर्ण झाली.",
    )]
    out = build_outline(story(pages=pages), exam, marathi, "marathi")
    kp = next(s for s in out.sections if s.id == "key_points")
    assert len(kp.items) == 3
    assert out.coverage is not None and out.coverage.middle_covered is True
    assert out.coverage.marker_status["मदत"] == "found_and_represented"

    # Exclude the middle slide and recalculate coverage.
    kp.items.pop(1)
    updated = recalculate_coverage(out)
    assert updated is not None
    assert updated.paragraphs_represented == 2
    assert updated.middle_covered is False
    assert updated.marker_status["मदत"] == "found_but_omitted"
    assert 2 in updated.omitted_paragraphs


def test_long_sentence_with_negation_or_condition_is_not_shortened(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    pages = [(
        18,
        "३. कौतुकाची थाप\n"
        "मुले मैदानात खेळायला गेली होती, पण अचानक आलेल्या जोरदार वादळामुळे ती वेळेत घरी परतू शकली नाहीत.",
    )]
    out = build_outline(story(pages=pages), exam, marathi, "marathi")
    assert not any(s.id == "key_points" for s in out.sections)
    assert any("reliable shortening" in warning for warning in out.warnings)


# ---------------------------------------------------------------- Task 4: Ambiguous MCQs & matching
def test_defect4_conflicting_vocabulary_definitions_must_not_produce_ambiguous_mcqs(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    pages = [
        (18, "३. कौतुकाची थाप\nपावसाळ्याचे दिवस होते.\n"),
        (
            20,
            "नवीन शब्द शिकू या.\n"
            "शब्द - पहिला अर्थ.\n"
            "शब्द - दुसरा अर्थ.\n"
            "तिसरा - तिसरा अर्थ.\n"
            "चौथा - चौथा अर्थ.\n"
            "पाचवा - पाचवा अर्थ.\n",
        ),
    ]
    out = build_outline(story(pages=pages), exam, marathi, "marathi")
    mcqs = [item for s in out.sections if s.id == "practice_mcqs" for item in s.items]
    prompts = [item.lines[0] for item in mcqs]
    assert len(prompts) == len(set(prompts))
    assert not any("'शब्द'" in prompt for prompt in prompts)
    vocab_entries = [line for s in out.sections if s.id == "words_and_meanings" for item in s.items for line in item.lines]
    assert any("पहिला अर्थ" in line for line in vocab_entries)
    assert any("दुसरा अर्थ" in line for line in vocab_entries)
    assert any("शब्द" in warning and "conflicting" in warning.lower() for warning in out.warnings)


def test_identical_word_definitions_are_deduplicated_for_mcqs(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    pages = [
        (18, "३. कौतुकाची थाप\nपावसाळ्याचे दिवस होते.\n"),
        (
            20,
            "नवीन शब्द शिकू या.\n"
            "शब्द - समान अर्थ.\n"
            "शब्द  -  समान  अर्थ .\n"
            "तिसरा - तिसरा अर्थ.\n"
            "चौथा - चौथा अर्थ.\n"
            "पाचवा - पाचवा अर्थ.\n",
        ),
    ]
    out = build_outline(story(pages=pages), exam, marathi, "marathi")
    mcqs = [item for s in out.sections if s.id == "practice_mcqs" for item in s.items]
    prompts = [item.lines[0] for item in mcqs]
    assert prompts.count("'शब्द' या शब्दाचा अर्थ काय?") == 1
    assert len(prompts) == 4


def test_validator_rejects_duplicate_normalized_options_inconsistent_answers_and_answer_text(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    out = build_outline(story(), exam, marathi, "marathi")
    mcqs = next(s for s in out.sections if s.id == "practice_mcqs").items

    # 1. Duplicate normalized options
    dup_out = build_outline(story(), exam, marathi, "marathi")
    dup_mcq = next(s for s in dup_out.sections if s.id == "practice_mcqs").items[0]
    dup_mcq.lines = [dup_mcq.lines[0], "(1) बातमी.", "(2) बातमी", "(3) पाचोळा.", "(4) प्रशंसा."]
    dup_mcq.extra["answer_text"] = ["बातमी."]
    assert validate_outline(dup_out)["status"] == "Needs review"

    # 2. Answer text inconsistent with selected option
    mismatch_out = build_outline(story(), exam, marathi, "marathi")
    mismatch_mcq = next(s for s in mismatch_out.sections if s.id == "practice_mcqs").items[0]
    mismatch_mcq.extra["answer_text"] = ["चुकीचा मजकूर"]
    assert validate_outline(mismatch_out)["status"] == "Needs review"

    # 3. Identical questions with different answers
    conflict_out = build_outline(story(), exam, marathi, "marathi")
    conflict_mcqs = next(s for s in conflict_out.sections if s.id == "practice_mcqs").items
    conflict_mcqs[1].lines[0] = conflict_mcqs[0].lines[0]
    conflict_mcqs[1].extra["answer"] = [4]
    conflict_mcqs[1].extra["answer_text"] = [conflict_mcqs[1].lines[4].split(") ", 1)[1]]
    assert validate_outline(conflict_out)["status"] == "Needs review"

    # 4. Invalid answer index
    bad_idx_out = build_outline(story(), exam, marathi, "marathi")
    bad_idx_mcq = next(s for s in bad_idx_out.sections if s.id == "practice_mcqs").items[0]
    bad_idx_mcq.extra["answer"] = [99]
    assert validate_outline(bad_idx_out)["status"] == "Needs review"
    assert mcqs


def test_unrelated_official_question_with_common_option_words_is_rejected_and_multi_answer_preserved(
    sources: Path,  # noqa: F811
) -> None:
    exam, marathi = profiles(sources)
    # Option contains chapter vocabulary/words ('दावणी', 'हंबरणे', 'मुले', 'शाळा'), prompt is unrelated.
    unrelated = VerifiedQuestion(
        "k", 12, "महाराष्ट्राची राजधानी कोणती आहे?", ["दावणी", "हंबरणे", "मुंबई", "पुणे"], [3], "src"
    )
    multi = VerifiedQuestion(
        "k", 14, "कौतुकाची थाप पाठात दावणी आणि हंबरणे कोणत्या प्रसंगाशी संबंधित आहेत?",
        ["गोठा", "शहर", "वासरू", "विमान"], [1, 3], "src", question_source="paper-src"
    )
    out = build_outline(story(), exam, marathi, "marathi", [unrelated, multi])
    mcqs = next(s for s in out.sections if s.id == "practice_mcqs").items
    prompts = [m.lines[0] for m in mcqs]
    assert unrelated.prompt not in prompts
    assert multi.prompt in prompts
    multi_item = next(m for m in mcqs if m.lines[0] == multi.prompt)
    assert multi_item.extra["answer"] == [1, 3]
    assert multi_item.extra["answer_text"] == ["गोठा", "वासरू"]
    assert validate_outline(out)["status"] in ("Ready", "Ready with warnings")


def test_insufficient_vocabulary_after_rejections_warns_clearly(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    pages = [
        (18, "३. कौतुकाची थाप\nपावसाळ्याचे दिवस होते.\n"),
        (
            20,
            "नवीन शब्द शिकू या.\n"
            "एक - अर्थ एक.\n"
            "एक - अर्थ दोन.\n"
            "दोन - अर्थ तीन.\n"
            "तीन - अर्थ चार.\n",
        ),
    ]
    out = build_outline(story(pages=pages), exam, marathi, "marathi")
    assert not any(s.id == "practice_mcqs" for s in out.sections)
    assert any("Too few unambiguous vocabulary entries" in w or "fewer than four usable word meanings" in w
               for w in out.warnings)


# ---------------------------------------------------------------- Task 5: Safety checks
def test_task5_silent_content_loss_is_reported(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    # A verified question exceeding MAX_WORDS is reported, not silently lost.
    long_q = VerifiedQuestion(
        "k", 9,
        "दावणी आणि हंबरणे आणि पाचोळा " + " ".join(["शब्द"] * 22),
        ["पर्याय एक", "पर्याय दोन", "पर्याय तीन", "पर्याय चार"],
        [1],
        "src",
    )
    out = build_outline(story(), exam, marathi, "marathi", [long_q])
    assert any("longer than" in w or "exceeded" in w for w in out.warnings)


def test_task5_stable_ids_survive_unrelated_insertion_and_duplicates_are_detected(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    base_pages = [
        (18, "३. कौतुकाची थाप\nपहिली घटना घडली.\n\nशेवटची घटना घडली.\n"),
        (20, "नवीन शब्द शिकू या.\nदावणी - जागा. हंबरणे - आवाज.\n"),
    ]
    inserted_pages = [
        (18, "३. कौतुकाची थाप\nनवीन मधली घटना येथे जोडली आहे.\n\nपहिली घटना घडली.\n\nशेवटची घटना घडली.\n"),
        (20, "नवीन शब्द शिकू या.\nनवा - अर्थ. दावणी - जागा. हंबरणे - आवाज.\n"),
    ]
    base_out = build_outline(story(pages=base_pages), exam, marathi, "marathi")
    ins_out = build_outline(story(pages=inserted_pages), exam, marathi, "marathi")

    base_first = next(
        item for s in base_out.sections if s.id == "key_points" for item in s.items
        if item.lines[0] == "पहिली घटना घडली."
    )
    ins_first = next(
        item for s in ins_out.sections if s.id == "key_points" for item in s.items
        if item.lines[0] == "पहिली घटना घडली."
    )
    assert base_first.slide_id == ins_first.slide_id
    assert base_first.extra["content_id"] == ins_first.extra["content_id"]

    # Unchanged vocabulary entry IDs remain identical when a new entry is inserted before them.
    base_vocab_ids = next(s for s in base_out.sections if s.id == "words_and_meanings").items[0].extra["entry_ids"]
    ins_vocab_ids = next(s for s in ins_out.sections if s.id == "words_and_meanings").items[0].extra["entry_ids"]
    assert all(eid in ins_vocab_ids for eid in base_vocab_ids)

    # Duplicate slide_id detection in validator.
    kp_items = next(s for s in ins_out.sections if s.id == "key_points").items
    kp_items[1].slide_id = kp_items[0].slide_id
    res = validate_outline(ins_out)
    assert res["status"] == "Needs review"
    assert "duplicate_identifier" in res["error_categories"]


def test_task5_unsupported_english_extraction_reports_honest_status(sources: Path) -> None:  # noqa: F811
    exam = profiles(sources)[0]
    english = profiles(sources, "english")[1]
    chapter = Chapter(
        "lesson-en-01",
        "The Wise Crow",
        [(1, "1. The Wise Crow\nOnce upon a time a thirsty crow found a pitcher with very little water.\n")],
        0,
        language="en",
    )
    out = build_outline(chapter, exam, english, "english")
    res = validate_outline(out)
    assert res["status"] == "Insufficient source content"
    assert "unsupported_language_extraction" in res["error_categories"]
    assert any("Marathi" in warning for warning in out.warnings)


def test_task5_narration_distinguishes_copied_slide_text_and_three_entry_overflow(sources: Path) -> None:  # noqa: F811
    exam, marathi = profiles(sources)
    # Three entries whose combined word count overflows 25 words must all survive across slides <= 25 words.
    pages = [
        (18, "३. कौतुकाची थाप\nपावसाळ्याचे दिवस होते.\n"),
        (
            20,
            "नवीन शब्द शिकू या.\n"
            "पहिलेपहिले - एक दोन तीन चार पाच सहा.\n"
            "दुसरेदुसरे - सात आठ नऊ दहा अकरा बारा.\n"
            "तिसरेतिसरे - तेरा चौदा पंधरा सोळा सतरा अठरा.\n",
        ),
    ]
    out = build_outline(story(pages=pages), exam, marathi, "marathi")
    words_section = next(s for s in out.sections if s.id == "words_and_meanings")
    assert all(item.words() <= MAX_WORDS for item in words_section.items)
    assert len(words_section.items) >= 2
    visible = "\n".join(line for item in words_section.items for line in item.lines)
    assert "पहिलेपहिले" in visible and "दुसरेदुसरे" in visible and "तिसरेतिसरे" in visible
    assert all(item.narration_kind == "copied_slide_text" for item in words_section.items)
