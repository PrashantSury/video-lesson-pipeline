# Active task - Owner sign-off on Sprint 13 (VLP 2.0 Phase A) before Sprint 14 (Phase B)

**P0 — VLP 2.0: Content Intelligence & Rich Video Generation** is **owner-approved** (22 Dec 2026) and officially mapped to **Sprints 13–18** with free open-source tools + **local open-weight LLMs** in scope (₹0 paid cloud AI): [index](vlp-2.0/README.md) · [Phase A (Sprint 13)](vlp-2.0/phase-a/README.md) · [handoff](vlp-2.0/17-development-handoff.md) · [learning note](engineering-learning/sprint-notes/R-13.md).

Next: owner reviews the completed **Sprint 13 (Phase A)** deliverables — [baseline report](vlp-2.0/phase-a/01-baseline-measurement-report.md), [teacher rubric](vlp-2.0/phase-a/02-teacher-quality-rubric.md), [SVG storyboards](vlp-2.0/phase-a/03-storyboard-previews.md), [open-source + local LLM PoC plan](vlp-2.0/phase-a/04-technology-poc-plan.md), and [pilot list](vlp-2.0/phase-a/05-pilot-lesson-list.md) — and signs off on [Phase B readiness](vlp-2.0/phase-a/06-phase-b-readiness-prompt.md) before starting Sprint 14 (Phase B). Do not start production implementation before sign-off.

## Previous active items (still open)

### Active task - Sprint 10 complete (ready for owner review & Sprint 11)

[Planner Concept B (B.1–B.6)](planner-redesign/PROGRESS.md) is **complete** and pushed to `main` (`d1fd6db..a14eff8`). 70 focused pytest cases, all 10 Node DOM suites, Ruff, and mypy (107 files) pass. Owner manual browser checks remain open for additional widths, dark mode, zoom and assistive technology. No API or approval changes.

Dashboard follow-up — review the local [Batch History extension](dashboard/HANDOVER.md#batch-history) and [restart checks](dashboard/TESTING.md#batch-history). The previous push covered only the [Dedicated Batch view](dashboard/HANDOVER.md#dedicated-batch-view) and its [test results](dashboard/PROGRESS.md). Also review the [Planner drawer and bulk confirmation](dashboard/HANDOVER.md#planner-video-confirmation) on an existing draft with multiple placements. Try a theme and close without generating. See the [test ledger](dashboard/PROGRESS.md) for verification results.

All Sprint 10 implementation items (`10.0`, `R-10.1A`–`E`, `R-10.2A`–`K`, and `R-10.3`–`R-10.8`) are **implemented and tested** on `sprint-10` and synced to `main`. Preserve the local Marathi series YAML edit.

Read [rules](../AGENTS.md), [introduction](../README.md), [roadmap](ROADMAP.md), [plan](autopilot/sprint-10/README.md), [requirements](autopilot/sprint-10/REQUIREMENTS.md), [ledger](autopilot/sprint-10/PROGRESS.md), [decisions](autopilot/DECISIONS.md), [open issues](autopilot/KNOWN_ISSUES.md), and [handover](autopilot/HANDOVER.md).

Remaining owner/human review gates before Sprint 11 (`R-11.1`–`R-11.10`, currently `Proposed`):
- **R-10.4 storyboard review**: owner visual review of the three contextual layout families.
- **S10-01**: external live portal coverage limits (AISSEE HTTP `403`, MSCE Std 4/7 JS SPAs).
- **S10-02**: human verification of permitted textbook crops on real rendered episode frames.
- **S10-05**: edition/profile reconciliation for `jnvst/class-5` and `msce-scholarship/{class-4,class-7}` (input to Sprint `11.1`/`11.2`).

Do not start any `Proposed` Sprint 11 item without explicit owner approval.
