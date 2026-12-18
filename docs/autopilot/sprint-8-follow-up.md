# Sprint 8 follow-up audit

This follow-up compares the original Sprint 8 requirements in the exam-oriented video-generation prompt with the
implementation on `main` after Sprint 8.1. It addresses gaps within Sprint 8 only; Sprint 9–11 requirements remain
deferred by the original sprint boundaries.

## What Sprint 8 missed

| Requirement | Finding | Follow-up |
|---|---|---|
| Outline metadata and structure | The output lacked a schema version, title, language, learning objectives, narration-ready material, and standard question references. | Added these fields while retaining existing item and section identifiers. |
| Stable identities | The only slide identity was position-based. | Added stable `slide_id`/`content_id`; kept the legacy positional `id` for compatibility. |
| Source provenance | Document IDs fell back to the lesson ID, and content text was presented as an exact anchor. Paragraph and vocabulary page locations were reconstructed after cleaning. | Removed the fabricated document-ID fallback; added extracted paragraph and word page indexes; use explicit source text anchors; compute a source-file checksum only when a source path is supplied. |
| Vocabulary limits | The configured visible-word limit was not used, and `add()` silently removed an over-limit vocabulary slide. | Group using the configured limit, split long definitions into consecutive chunks, preserve entry IDs and source references, and report when splitting occurs. |
| Arithmetic question capability | The Mathematics profile advertised an `arithmetic` generator, but the outline builder implemented only vocabulary questions. | Implemented deterministic arithmetic MCQs from explicit source expressions. Results are recomputed, inconsistent printed results are rejected, and options are checked for distinct values. Unsupported template names are rejected. |
| Language profile selection | A generic `language` subject could resolve to Marathi without knowing the student's selected language. | Generic language profiles now require an explicit supported language; English and Marathi map to their own profiles. |
| Profile validation | Validation checked a small subset of fields and could fail unclearly on malformed nested question data. | Validate profile identity, paper and section numeric data, question-type records, answer-key question shapes, options and answer indexes. |
| Poem key-point coverage | A long stanza could be dropped because the builder tried to shorten the entire stanza as one prose unit. Coverage also treated any selected stanza as middle coverage. | Use each stanza's source opening line, preserve stanza provenance, and measure poem coverage by stanza with an actual midpoint check. |

## Why these were missed

The Sprint 8 review prioritized exam-profile loading, conditional sections, simple vocabulary MCQs, word limits and
PDF/printed-page display. It did not translate every requirement in the original prompt into a test or a requirement
trace. In particular, output-shape/provenance requirements were treated as future needs even though Sprint 8
explicitly called them out. The earlier acceptance review also relied on synthetic outline tests that did not test
long vocabulary entries, source-file checksums, generic-language selection or malformed nested profile data.

The Sprint 8.1 comparison also searched for per-lesson extracted records rather than inventorying the shared
Balbharati Class 4 Marathi textbook PDF. The PDF was present and contains all three chapters; treating the first two
as unavailable left their real-source acceptance checks undone. The initial rerun also used the chapter-page
heading, which omits the poem/prayer category printed in the contents. Passing the canonical contents title gives
the builder the metadata it requires to classify those chapters. The real prayer then exposed the dropped-stanza
case, which synthetic poem coverage had not exercised.

The original prompt also contained Sprint 9, 10 and 11 requirements. Automatic outline approval/conversion, Planner
integration, rendering, figure matching and end-to-end dashboard work were explicitly assigned to those later
sprints; they were not Sprint 8 omissions and were not started here.

## Remaining limitations

- Arithmetic generation is intentionally narrow: it accepts explicit integer equations in source text using `+`,
  `-`, `×`, or exact `÷`, and rejects conflicting or non-integer results. It does not infer word problems or formulas.
- Source-document identity and checksum are only available if the caller supplies `source_document_id` and/or
  `source_path`. A checksum of extracted chapter text is retained separately and is not represented as a PDF checksum.
- Generated vocabulary distractors are checked for textual duplication, not semantic equivalence. The builder does
  not claim that rule-based lexical comparison can identify every equivalent meaning.
- The outline's narration-ready field contains source-backed text already present in the outline, not an independently
  authored explanation. No unsupported explanation is generated.
- The configured April 2026 questions Q2, Q8, Q18 and Q20 have no local verified answer key and are not used.
  `lesson-0101` has no printed word list, so no vocabulary section or practice MCQ is fabricated.
- Exam profiles still do not provide verified difficulty expectations or a complete supported-language catalog for
  every exam. Unknown official information remains unknown rather than being inferred.
- Real-source checks validate outline generation only; no lesson video was rendered or sent through review/QA.

## Validation performed

The real textbook PDF at `sources/boards/balbharati/class-4/marathi/marathi/401060001.pdf` was checked using its
contents-page titles and printed-page mapping: `lesson-0101` (PDF p.11), `lesson-0201` (PDF pp.14–17), and
`lesson-0301` (PDF pp.18–23). The generated outlines were `Ready with warnings`; warnings retain the missing-key
and no-word-list limitations above. `lesson-0101` represented all four stanzas, and `lesson-0301` represented both
configured event markers.

The full pytest suite passed (exit 0, with environment-dependent skips), as did the focused outline, textbook
extraction, board and eBalbharati tests, `python -m ruff check src tests`, `python -m mypy src/vlp`, and
`git diff --check`. Source-page tracking is stored alongside `ChapterText.paragraphs` and vocabulary entries to
preserve existing text/template behavior. The current handover records the branch state and test command.
