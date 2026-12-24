# 15 — Testing strategy

## Current integration direction — 24 Dec 2026

Add concept/style dispatch, provider failures, mixed beats, source/answer invariance, legacy schema, renderer/ASR failure, cache and batch override tests; real video and teacher evidence remain mandatory. See [20](20-educational-quality-wiring.md).


[Index](README.md)

## Standard verification (same as CI)

```bash
ruff check src tests && mypy src/vlp && pytest -q
```

Dashboard JavaScript: existing Node DOM suites (e.g. `node tests/dashboard_ui.mjs`).

## Per phase

| Phase | Automated | Teacher / human review |
|---|---|---|
| A | Reproducible measurement scripts; no code change | Rubric scoring of Version A and references |
| B | Template unit tests, provenance checks, maths checker tests, v1/v2 compatibility | Depth and accuracy rubric on pilots |
| C | Registry tests, matching fixtures, `trace_assets` frame checks, diagram golden images | Visual relevance rating |
| D | Cue timing checks, fallback renderer regression, performance recording | Motion and sync review |
| E | Revision persistence, stale-edit rejection, selective re-render fingerprints, UI tests | Editing workflow walkthrough |
| F | Full regression, batch warnings, cross-subject pilots | Educational review across subjects |

## Rules

- Test cases are exhaustive for edge cases: empty/missing sources, no verified crops, unverified rights, short complete topics, long topics, missing answer keys.
- Never claim a test passed that was not run; record commands and real output.
- Educational quality is judged by a teacher/owner, not only by automated checks.

## Sprint 13.1 additions (implementation tests planned)

- B: test resolver across single/multiple/nested/no-paper structures, language alias ambiguity, edition mismatches, missing/unknown weights and sources, D36 digest staleness, all configured families mapped or explicitly unsupported. At least maths, Marathi, English, reasoning and science/EVS vertical slices; judge each by applicable objectives. Unit tests for complete verses, grammar, original question review, calculations and practical format. G1a semantic cue positive/negative cases (unrelated numbers, multiple values, units and Devanagari normalization); profile-aware duration boundaries and old fixtures.
- C: cross-subject golden frames, correct source rights/placement, actual crop frame evidence, no unsupported diagrams or decoration. D: compare existing renderer/HyperFrames/Manim/FFmpeg on identical representative scenes, actual audio G1b with uncertain ASR review; test cache and Marathi/English/Hindi legibility.
- E: objective coverage counts/filters, invalidation, edit/re-render only dirty chunks, rollback/approval revocation. F: coverage matrix has no unsupported applicable subjects or unknown syllabus for full release; paired voiced A/B/C runs, teacher rubric with applicable anchors and all hard gates; pilot and per-exam regression, bulk consistency. Synthetic fixtures prove mechanics only, never curriculum verification.

## Sprint 13.2 regression scenarios (planned, not executed)

[Q132-01–08](phase-a/09-sprint-13.2-video-audit.md) derive synthetic tests from actual VLP frames without putting MP4s or source excerpts in Git.

- B: ordered required line/stanza and prose/paragraph coverage, clipped/OCR text review and intentional segmentation, source literal/dialect distinct from paraphrase. Reject/flag bare-excerpt explanation, generic repeated exam list and recall-only questions for comprehension; positive vocabulary-only objective. Preserve printed options and key conflict/withheld answers. Plan beat reading/think/answer/feedback durations, no arbitrary padding; legacy JSON/profile behavior unchanged.
- C: per-objective required visual trace, relevant permitted crop vs wrong page, missing/rejected/invisible/clipped crop, original illustration/diagram and justified text-only fallback; no raw image count metric.
- D: stable readable source lines, Devanagari and dialect preservation; timed prompt → options → neutral countdown → answer → rationale; distinguish introduction highlights; actual voice/caption and semantic alignment, rapid transitions, theme-invariance and chunk timing. G1b NOT TESTED unless actual audio evidence.
- E/F: local immutable artifact/scene manifest, edit invalidation, selective re-render, paired A/B/C teacher-scored cross-subject and per-objective coverage; no MP4/source commits, no hidden failed subject. Test thresholds only after owner approves rubric and age/language tolerances. No runtime tests run by the 13.2 audit itself.

## Sprint 13.3 regression plan (not executed)

[Q133-01–08](phase-a/10-sprint-13.3-syllabus-driven-content.md) add a positive no-textbook syllabus-mode fixture (verified synthetic scope + approved synthetic bank), and negative missing syllabus/edition/paper/locale/rights/bank/strategy, wrong-mode textbook requirement, fake page/ref and stale checksum. Legacy and combined-source cases preserve required lines and official option/key order; generated question identifiers/proofs separate, missing/disputed official keys withheld. Parameterized seeded classification and number/letter sequences: all terms/difficulty, bounded rule family and unique supported option, ambiguous patterns, duplicate options, biological category error, locale alphabet, invalid parameter range; future reflection/rotation/grid/coordinate/cube model invariants. Use original synthetic fixtures, no private PDF/MP4/source snapshots. Teacher review checks enrichment, reasoning evidence and meaningful practice. C/D actual visual geometry/labels/meaning and narration/caption/pause/reveal sync, crop N/A only where appropriate; F compare artifact manifests, offline determinism, edit/cache invalidation and full verified subject/exam coverage. Record baseline inability instead of fabricating A. Tests and dependency choices await approved phase.
