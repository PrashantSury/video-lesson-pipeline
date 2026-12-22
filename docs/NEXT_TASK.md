# Active task — Consolidated VLP 2.0 readiness before Sprint 14

**P0 — VLP 2.0** Sprint 13.4 consolidation completed. [Owner-approved requirement transfer](vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md) · [Source-mode specification and five-reference review](vlp-2.0/phase-a/10-sprint-13.3-syllabus-driven-content.md) · [Sprint 13.3 learning](engineering-learning/sprint-notes/R-13.3.md) · [Actual VLP video audit](vlp-2.0/phase-a/09-sprint-13.2-video-audit.md) · [Sprint 13.2 learning](engineering-learning/sprint-notes/R-13.2.md) · [Sprint 13.1 review](vlp-2.0/phase-a/08-sprint-13.1-review.md) · [Coverage inventory](vlp-2.0/phase-a/07-syllabus-coverage-matrix.md) · [Sprint 14 readiness & prompt](vlp-2.0/phase-a/06-phase-b-readiness-prompt.md) · [Learning](engineering-learning/sprint-notes/R-13.1.md).

Next: perform scoped Wave 1 exam/configuration and actual required-resource readiness (inherited R-11.1/2), verify scope/edition/paper/medium/source/rights and source-mode eligibility; owner reviews Q133-01–08 and Q132-01–08, identifies verified IQ syllabus edition/paper/medium/objectives, approved concept/rule bank and generated/official assessment review contracts, selects applicable textbookless P5a/b/c, approves source-mode/typed schema (no dedicated textbook required where syllabus mode is eligible), retrieves metadata/source/QA/chunks/voice for four uploaded VLP examples (audio NOT TESTED), selects poetry and prose candidates in addition to independent other Wave 1 strategies (unavailable sources = BLOCKED), verifies official syllabus/objectives/edition for Wave 1, resolves relevant S10-05 conflicts, approves rubric/depth/schema/pilot scope, provides matched voiced baseline evidence or approves pinned legacy capture with blocked comparative status, and reviews storyboards. No production implementation or new dependencies until the relevant approval. Every subject/exam must qualify against its actual syllabus; no maths-only template. Preserve human gates and existing source YAMLs.

## Previous active items (still open)

### Historical Sprint 10 completion and remaining owner gates (applied to VLP 2.0)

[Planner Concept B (B.1–B.6)](planner-redesign/PROGRESS.md) is **complete** and pushed to `main` (`d1fd6db..a14eff8`). 70 focused pytest cases, all 10 Node DOM suites, Ruff, and mypy (107 files) pass. Owner manual browser checks remain open for additional widths, dark mode, zoom and assistive technology. No API or approval changes.

Dashboard follow-up — review the local [Batch History extension](dashboard/HANDOVER.md#batch-history) and [restart checks](dashboard/TESTING.md#batch-history). The previous push covered only the [Dedicated Batch view](dashboard/HANDOVER.md#dedicated-batch-view) and its [test results](dashboard/PROGRESS.md). Also review the [Planner drawer and bulk confirmation](dashboard/HANDOVER.md#planner-video-confirmation) on an existing draft with multiple placements. Try a theme and close without generating. See the [test ledger](dashboard/PROGRESS.md) for verification results.

All Sprint 10 implementation items (`10.0`, `R-10.1A`–`E`, `R-10.2A`–`K`, and `R-10.3`–`R-10.8`) are **implemented and tested** on `sprint-10` and synced to `main`. Preserve the local Marathi series YAML edit.

Read [rules](../AGENTS.md), [introduction](../README.md), [roadmap](ROADMAP.md), [plan](autopilot/sprint-10/README.md), [requirements](autopilot/sprint-10/REQUIREMENTS.md), [ledger](autopilot/sprint-10/PROGRESS.md), [decisions](autopilot/DECISIONS.md), [open issues](autopilot/KNOWN_ISSUES.md), and [handover](autopilot/HANDOVER.md).

Remaining Sprint 10 owner/human review gates and applicable inputs to consolidated Phase A–F:
- **R-10.4 storyboard review**: owner visual review of the three contextual layout families.
- **S10-01**: external live portal coverage limits (AISSEE HTTP `403`, MSCE Std 4/7 JS SPAs).
- **S10-02**: human verification of permitted textbook crops on real rendered episode frames.
- **S10-05**: edition/profile reconciliation for `jnvst/class-5` and `msce-scholarship/{class-4,class-7}` (input to Wave 1 readiness, then each new wave; inherited R-11.1/2 final closure in 18).

Do not start standalone Sprints 11 or 12. All requirements transferred to their [owning VLP 2.0 phases](vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md); pending phase-level implementation approval and evidence. Sprint 17 owns full editor and dashboard UX; Sprint 18 owns universal qualification/release.
