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
