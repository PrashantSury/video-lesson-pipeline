# Sprint 8.3: final quality gate

Branch: `sprint-8.3-final-quality-gate` (branched from `main` at `23363c4`).
Targets: `src/vlp/exam_outline.py`, `src/vlp/textbook_lesson.py`, `tests/test_exam_outline_quality_gate.py`.

## 1. The four independently reported defects

1. **Defect 1 — Quality validator false readiness:** A chapter containing only a page number (e.g., `"12"`) or only non-educational metadata produced a Hook / exam-type outline and received `Ready with warnings` instead of `Insufficient source content`. In addition, `validate_outline()` derived `Insufficient source content` by searching `"source"` or `"empty"` inside error strings.
2. **Defect 2 — Shared mutable `Source` provenance in poem notes (and profile metadata):** All `poem_notes` slides (poet, stanza count, refrain) shared the same `Source` instance; poet/refrain/stanza-count locations were conflated with `first_page`; stanza count lacked `"derived"` provenance and `derived_from`; `how_its_asked` slides also shared one mutable `Source` object across paginated slides; and multi-page poems without blank lines smeared page ranges across lines.
3. **Defect 3 — Misleading chapter coverage:** A single paragraph with three sentences could yield one key point while `CoverageReport` reported `beginning_covered=True`, `middle_covered=True`, `ending_covered=True` because `0 == total_paragraphs // 2 == total_paragraphs - 1`. In addition, `_safe_clauses()` split on `पण`/`म्हणून`/`त्यामुळे` inside single sentences, risking stripping negations or conditions, `CoverageReport` did not distinguish `not_found` vs `found_but_omitted` vs `unresolved` markers, and coverage was not recalculated after slide exclusion.
4. **Defect 4 — Ambiguous vocabulary MCQs and loose past-question matching:** When the textbook word list contained the same word with two conflicting definitions (`शब्द - पहिला अर्थ.` and `शब्द - दुसरा अर्थ.`), `build_outline()` generated two identical MCQ prompts with conflicting answers because it checked only duplicate meanings (`squash(m)`), not conflicting definitions per word (`_norm_vocab_key(w)`). Separately, `_matches()` matched past questions using tokens from `v.options` and common words, `validate_outline()` did not verify `answer_text` against selected options or reject conflicting MCQ prompts, and `add()` silently dropped over-limit items.

## 2. Root cause of each defect

1. **Quality validator:** `build_outline()` emitted `"No chapter text could be read from the textbook pages."` only as a warning while still building `hook` and `how_its_asked`. `validate_outline()` had no concept of meaningful source-backed educational content and inspected `"source" in e.lower() or "empty" in e.lower()` on error messages. It also checked `checksum` and `document_id` on `profile_source` / `quick_revision` items, causing even complete chapters to emit metadata warnings.
2. **Source provenance:** `poem_notes` created one `src = _source(chapter, first_page, None, poem, "whole poem")` and passed it to up to three `Item` instances; `ChapterText` did not record `author_page`, `title_page`, or per-line poem page indexes (`paragraph_line_pages`); and `how_its_asked` reused one `src` across slides.
3. **Chapter coverage:** `_key_point_candidates()` computed `beginning`, `middle`, `ending` purely from paragraph index `0` regardless of sentence count inside a single paragraph, ran before `add()` word-limit filtering, omitted markers whose sentences could not be shortened safely, and lacked per-marker state (`found_and_represented`, `found_but_omitted`, `not_found`, `unresolved`). `_safe_clauses()` split on Marathi conjunctions (`पण`, `म्हणून`, `त्यामुळे`) without checking whether doing so dropped negations, conditions, or contrast.
4. **Vocabulary MCQs & matching:** `build_outline()` filtered only duplicate meanings, compared distractors using raw string equality (`cand != m`), and did not group or reject conflicting definitions per word. `_matches()` scanned `v.prompt + " " + " ".join(v.options)` without stopword filtering or prompt-only relevance. `validate_outline()` did not cross-check `answer_text`, duplicate MCQ prompts, or non-official multi-answer items.

## 3. Reproduction test and baseline failure

Added four explicit reproduction tests in [test_exam_outline_quality_gate.py](../../tests/test_exam_outline_quality_gate.py) and ran them against commit `23363c4` before making source changes:

- `test_defect1_page_number_only_chapter_must_be_insufficient_source_content`: failed (`AssertionError: assert 'Ready with warnings' == 'Insufficient source content'`).
- `test_defect2_poem_notes_must_own_independent_source_objects`: failed (`AssertionError: assert Source(...) is not Source(...)` — all three `poem_notes` items aliased the same `Source`).
- `test_defect3_single_paragraph_with_one_selected_event_must_not_claim_full_coverage`: failed (`AssertionError: assert True is False` — `middle_covered` was `True` with only 1 sentence selected).
- `test_defect4_conflicting_vocabulary_definitions_must_not_produce_ambiguous_mcqs`: failed (`assert 5 == 4` — generated two `"'शब्द' या शब्दाचा अर्थ काय?"` questions with conflicting answers).

## 4. Corrected behavior and passing regression result

- **Task 1 (`validate_outline`):** Replaced string scraping with explicit issue categories (`insufficient_source_content`, `unsupported_language_extraction`, `invalid_mcq`, `duplicate_identifier`, `word_limit`, `missing_provenance`, `invalid_metadata`, `coverage_gap`, etc.) and structured output (`status`, `status_code`, `usable`, `issues`, `error_categories`, `warning_categories`, `meaningful_content`). Hook, page numbers, author-only poem notes, exam-profile metadata, and repetition do not qualify as meaningful educational content. Added malformed-metadata guards.
- **Task 2 (`Source` provenance):** Every item in every section owns an independent `Source` instance; added `location_precision` (`"exact"`, `"derived"`, `"approximate"`, `"unresolved"`). `ChapterText` now tracks `author_page`, `title_page`, and `paragraph_line_pages` for multi-page poems. Unknown author locations stay `"unresolved"` with `pdf_page=None`. Stanza-count slides use `verification_status="derived"`, `location_precision="derived"`, `exact_anchor=None`, and `derived_from` stanza IDs; refrain slides reference their exact stanza and text; grouped vocabulary and `quick_revision` slides preserve underlying `sources` dicts.
- **Task 3 (Coverage & shortening):** Coverage is computed from final retained `key_points` slides and exposed via `recalculate_coverage(outline)`. Single-paragraph multi-sentence chapters check sentence-level beginning/middle/ending coverage; key points sort chronologically; `CoverageReport` tracks `total_sentences`, `sentences_represented`, `selected_paragraphs`, `omitted_paragraphs`, `marker_status` (`found_and_represented`, `found_but_omitted`, `not_found`, `unresolved`), `educational_completeness="not_established"`, and `coverage_limitations`. `_safe_clauses()` splits only on strong sentence/semicolon boundaries and refuses to strip negations, conditionals, or causal/contrast links.
- **Task 4 (MCQ & official matching safety):** Conflicting definitions per normalized word are preserved in `words_and_meanings` and excluded from MCQs with a plain-English warning; identical definitions are deduplicated; distractors are normalized with `_norm_vocab_key()`; duplicate/inconsistent prompts, invalid option counts/indexes, and `answer_text` mismatches fail `validate_outline()` (`Needs review`). Official question matching (`_matches`) now inspects `v.prompt` only (never `v.options`), excludes common stopwords, and requires reliable chapter vocabulary/content hits.
- **Task 5 (Safety checks):** `add()` warns and records diagnostics when excluding over-limit items; `validate_outline()` detects duplicate `slide_id`s; Marathi-only extraction rejects non-Marathi chapters (such as `en`) honestly as `Insufficient source content` with actionable warnings; `Item.narration_kind` (`"copied_slide_text"` vs `"arithmetic_prompt"`) prevents claiming copied slide text is an independent explanation; and the 3-entry vocabulary overflow test passes within `<= 25` visible words per slide.

All 27 tests in `tests/test_exam_outline_quality_gate.py` and all 39 tests in `tests/test_exam_outline.py` pass (`66 passed`).

## 5. Real textbook comparison

Source: `sources/boards/balbharati/class-4/marathi/marathi/401060001.pdf` (using canonical contents-page titles).

| Lesson | Slides (Baseline -> Sprint 8.3) | Key content & coverage | Vocabulary & MCQs | Provenance & status |
|---|---:|---|---|---|
| `lesson-0101` (`हीच अमुची प्रार्थना (प्रार्थना)`, PDF p.11) | 11 -> 11 | 4/4 stanzas opening lines; poet + stanza count (derived) + refrain (stanza 1); max 22 words/slide | 0 words (none in book); 0 MCQs | 11/11 unique `Source` objects; `Ready with warnings` (no word list, no local verified key for Q2/Q8/Q18/Q20, 9 Marathi markers `not_found`) |
| `lesson-0201` (`सरावन मईन्यात (कविता)`, PDF pp.14–17) | 23 -> 23 | 5/5 couplets opening lines; poet (`p.14`); max 25 words/slide | 21/21 entries across 7 grouped slides; 6 book-word-list MCQs | 23/23 unique `Source` objects; `Ready with warnings` (no local verified key for Q2/Q8/Q18/Q20, 9 markers `not_found`) |
| `lesson-0301` (`कौतुकाची थाप`, PDF pp.18–23) | 18 -> 18 | 5/9 paragraphs, 5/41 sentences in chronological order (initial situation P1, storm P5, calf struggle P7, rescue P8 `pp.18,19`, outcome P9); 3 book exercise questions recorded; max 24 words/slide | 6/6 entries across 2 grouped slides; 6 book-word-list MCQs | 18/18 unique `Source` objects; `Ready with warnings` (`वाचव`/`सुटका` represented, `मदत`/`सांगितले` `unresolved` at 12-word key-point limit, 5 markers `not_found`, 4/9 paragraphs omitted, `completeness='not_established'`) |

## 6. Remaining known limitations

- Textbook cleaner (`clean_chapter`) supports Marathi (`mr`) only; English and other subjects require dedicated extractors in later sprints.
- Rule-based extraction cannot summarize or generate explanations; `lesson-0301` markers `मदत` and `सांगितले` sit inside a 13-word sentence exceeding `MAX_KEY_POINT_WORDS = 12` and are accurately flagged as `unresolved`, and P9 sentence 0 retains the PDF text-layer typo `"वाता"` as printed.
- Configured April 2026 Paper 1 past questions (`Q2`, `Q8`, `Q18`, `Q20`) still have no local verified answer key for these chapters (`Ready with warnings`).
- `validate_outline()` is ready for Sprint 9 integration but is intentionally not wired into video rendering or publishing yet.
- Full `pytest` on Windows requires running outside the sandbox (`BypassSandbox`) because `os.link` (`hardlink_to`) in `src/vlp/script/providers.py` fails with `WinError 5` inside the sandbox.

## 7. Sprint 8 acceptance criteria traceability

| Sprint 8.3 criterion | Implementation & verification |
|---|---|
| No empty/title-only/author-only/metadata-only lesson gets `Ready` | `validate_outline()` meaningful-content check + category status (`test_validator_*`, `test_defect1_*`) |
| Independent `Source` objects + exact/derived/unresolved distinction | Fresh `Source` per item, `location_precision`, `author_page`, `paragraph_line_pages`, `derived_from` (`test_defect2_*`, `test_all_sections_*`, `test_multipage_poem_*`, `test_unknown_author_*`) |
| Structural vs content coverage + chronological order + safe shortening | `_build_coverage`, `recalculate_coverage`, `_safe_clauses` negation/condition guard (`test_defect3_*`, `test_coverage_*`, `test_long_sentence_*`) |
| Conflicting/duplicate vocabulary MCQs rejected; prompt-only matching | `_norm_vocab_key`, conflicting-word exclusion, option/answer_text validation, stopword-aware prompt matching (`test_defect4_*`, `test_identical_*`, `test_validator_rejects_*`, `test_unrelated_official_*`) |
| Safety checks (no silent drops, stable IDs, language support, narration, 3-entry overflow) | `add()` warnings/diagnostics, duplicate `slide_id` check, Marathi-only guard, `narration_kind` (`test_task5_*`) |
| Three real textbook chapters verified (`lesson-0101`, `lesson-0201`, `lesson-0301`) | Verified directly against `401060001.pdf`; all counts, provenance, and limits confirmed |

## 8. Sprint 9 readiness assessment

**Decision: GO** — all four known correctness defects are reproduced, fixed, and covered by passing regression tests; all 1,132 non-skipped tests in the full `pytest` suite, `ruff check src tests`, `mypy src/vlp` (90 files), and `git diff --check` pass; and all three real Balbharati Class 4 Marathi outlines pass quality validation with accurate provenance and honest limitations. No rendering, publishing, or workflow files were altered.
