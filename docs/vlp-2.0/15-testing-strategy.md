# 15 — Testing strategy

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

