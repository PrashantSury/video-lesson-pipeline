# 17 — Development handoff

## Current controlling checkpoint — 25 Dec 2026

Follow the [mandatory lifecycle integration and execution order](20-educational-quality-wiring.md#mandatory-lifecycle-integration-and-execution-order--25-dec-2026) and [retrospective wiring audit on `6c73cec`](20-educational-quality-wiring.md#retrospective-wiring-audit--25-dec-2026-baseline-6c73cec). Baseline `main` is **`6c73cec`** (synced with `origin/main`), incorporating Milestone 1 (`fd4e327`), Milestone 2 (`ab3f5b6`), generalized new-series auto-prep (`11c8fbc`), and the video-quality benchmark pass (`6c73cec`). Completed contextual layouts, `pair_card_grid`, progressive reveals, MCQ per-option walkthrough, Marathi speech normalization, series initialization hook, and voice-sync QA fixes are on `main` and must be preserved.

**Next step:** Owner review and scoped approval of the retrospective wiring audit findings before runtime implementation of: Automatic Lesson Prep defaults & UI bug fixes, teaching-style registry & semantic scene orchestration (plus independent practice & revision), Dashboard existing-video upgrade modes, `st-2-2` Dashboard runtime qualification with listening/visual evidence, and platform-wide Marathi/English/Math/IQ integration. Release remains blocked; preserve the local unstaged edit in `content/series/class4-scholarship-marathi.yaml`.


**Mandatory integration gate (24 Dec 2026):** Follow the [architecture integration and traceability gate](20-educational-quality-wiring.md#mandatory-architecture-integration-and-traceability-gate-all-eq-packages). EQ-00 must inventory all earlier components and requirements, trace actual callers/consumers and establish end-to-end evidence; each package must prove upstream/downstream wiring. No isolated feature completion or duplicate engines.


## Current integration direction — 25 Dec 2026 (baseline `55abde5`)

The six owner tasks are wired in `origin/main` (`55abde5`) and stabilized across two parallel branches pending merge and owner review:
- **Zumi (`fix/zumi-six-task-integration`):** Connected `build_syllabus_concept_lesson` / `build_syllabus_episode_lesson` to `pedagogy_plan`, `source_mode`, `subject_strategies`, `depth_profiles`, and `educational_qa`; enforced `check_lesson_structure_and_explanations` in runtime `sprint16_wiring` / `qa.py`; fixed `Pipeline.script` state advancement and `sprint17_workflow.rerender_dirty_chunks_workflow` stale-approval persistence & render-block handling; verified CLI/Dashboard parity and end-to-end render/QA/slide-edit/selective-chunk-rerender/restitch workflow; reconciled docs and the Traceability Matrix in [20](20-educational-quality-wiring.md#reconciled-six-task-architecture-integration-and-traceability-matrix--25-dec-2026).
- **Lumi (`fix/lumi-six-task-verification`):** Parallel verification of baseline, Task 1 answer-key order, Task 2 syllabus/sources, Task 5 duration planning, and Task 6 sample 2.2 gate.
- **Release & approval status:** Release remains **blocked**; all six tasks remain **pending owner review**; Task 6 sample video for विरुद्धार्थी शब्द (2.2) remains blocked pending the teacher-written template `templates/st-2-2.syllabus-lesson.json`. The verified answer is present on the box (`answer-keys/2026-A.json`, Q8 = option 3). Always follow [NEXT_TASK](../NEXT_TASK.md) and [20](20-educational-quality-wiring.md).


## Sprints 13-18 local review (23 Dec 2026)

Main f74eb1c contains Sprint 14-18 packages. The earlier status below is historical. Phase A and production exit evidence remain open. Use [the live checkpoint](../NEXT_TASK.md) and [local verification](../autopilot/PROGRESS.md).

[Index](README.md) · [Execution plan](19-execution-plan.md) · 22 Dec 2026 (execution plan reviewed at `a1f9ec53`).

## Product vision
VLP becomes a Learning Studio that automatically produces accurate, curriculum-aligned, visually engaging, content-rich, editable exam-prep videos. See [01](01-product-vision.md).

## Current repository state
- Execution-plan base `origin/main` at `a1f9ec53` (13.4 docs-only consolidation; standalone 11/12 retired; editor not implemented). Reconcile current remote before acting.
- Sprint 8, 9, 9.1 done; expanded Sprint 10 implemented and tested with owner review gates open; Planner Concept B, Batch view and Batch History on main.

## Decisions
- **Approved:** D22–D41 in [DECISIONS](../autopilot/DECISIONS.md); **V2-D1** (P0 + Sprints 13–18 mapping), **V2-D2** (`ref1.mp4` & `ref2.mp4` confirmed), **V2-D3** (₹0 paid cloud AI; free open-source tools + local open-weight LLMs with deterministic fallback); human-only approval gates unchanged.
- **Awaiting sign-off:** Phase A rubric thresholds (V2-D4), storyboard layouts (V2-D8), scene schema (V2-D5), rendering PoC deps (V2-D6), integrated Phase E editor design/implementation (V2-D7; sequencing decided) ([16](16-risks-and-decisions.md#decisions-requiring-owner-approval)).

## Priority and phases
- Active priority: **P0 — VLP 2.0**.
- Completed VLP 2.0 phases: none (documentation baseline only).
- **Documentation complete; evidence and readiness open:** Phase A (Sprint 13 + 13.1 + 13.2 + 13.3 + 13.4) — [deliverables](phase-a/README.md) & [R-13 learning note](../engineering-learning/sprint-notes/R-13.md).
- **Pending:** B (Sprint 14), C (15), D (16), E (17), F (18). See [14](14-implementation-roadmap.md).

## Relevant modules
`exam_profiles.py`, `exam_outline.py`, `exam_lesson.py`, `textbook_lesson.py`, `teaching.py`, `syllabus.py`, `lesson_segmentation.py`, `practice.py`, `educational_qa.py`, `image_mapping.py`, `visual_assets.py`, `crop.py`, `figures.py`, `chunks.py`, `render/*`, `tts.py`, `dashboard/planner.py`, `dashboard/batches.py`.

## Known defects / open issues
S10-01 live portal limits; S10-02 crop visibility unverified on real frames; S10-03 browser evidence; S10-04 Windows PDF rejection; S10-05 profile reconciliation ([KNOWN_ISSUES](../autopilot/KNOWN_ISSUES.md)).

## Test status
No local runtime tests run for the documentation-only execution-plan update; direct Git HTTPS certificate verification failed. Reviewed remote [CI run 51132916325](https://github.com/PrashantSury/video-lesson-pipeline/actions/runs/51132916325): Ruff/mypy passed, pytest failed on all four jobs (V2-PREFLIGHT-01). Previous [Sprint 10 ledger](../autopilot/sprint-10/PROGRESS.md) records historical test evidence only. Refresh actual CI before start.

## Commands
```bash
pip install -e ".[youtube,sources,dev,orchestration]"
ruff check src tests && mypy src/vlp && pytest -q
```

## Reference assets
- Owner-confirmed references: `/workspace/voice-refs/ref1.mp4` (4:44, `3212b9f2`) and `/workspace/voice-refs/ref2.mp4` (6:51, `8c472733`) — on the agent box, not in the repo; historical observations recorded; independent audio review pending in [03](03-reference-video-analysis.md).
- Baselines: `/workspace/vlp-e2e-1216/proj/output/class4-scholarship-marathi/{lesson-0201,lesson-0501,lesson-0801}/final.mp4`.
- Details: [03](03-reference-video-analysis.md).

## Next implementation task
**Immediate action: A-READY-01, read-only preflight and Phase A readiness**, per [execution plan](19-execution-plan.md) / [NEXT_TASK](../NEXT_TASK.md). Latest reviewed CI run 51132916325 failed on all four jobs with two default-theme pytest assertions; Ruff/mypy passed; the previous revision was also red. See V2-PREFLIGHT-01. Reproduce and propose smallest authorized stabilization; no local full suite executed (checkout unavailable). **Phase B — Educational Content Intelligence (Sprint 14)** is next only after readiness, green baseline and explicit scope approval. Use [06-phase-b-readiness-prompt.md](phase-a/06-phase-b-readiness-prompt.md), B1 first. No independent 11/12.

## Acceptance criteria for Phase A
See [14 — Phase A](14-implementation-roadmap.md#phase-a--architecture-and-quality-baseline-p0-sprint-13).

## Open questions
1. ~~Are `ref1`/`ref2` the intended reference videos?~~ Confirmed by owner (22 Dec 2026).
2. Who performs teacher review for the benchmark?
3. ~~Should standalone Sprint 12 proceed in parallel?~~ No; owner transferred full editor into Sprint 17, Phase E design/approval pending.


Sprint 13.1: [review and open evidence](phase-a/08-sprint-13.1-review.md) · [coverage matrix](phase-a/07-syllabus-coverage-matrix.md). Required: resolve scope conflicts, verify official objectives and asset rights, preserve matched voiced A, select independent strategies, no silent/unknown/incomplete scope counted as passed.

## Sprint 13.2 resume point

[Audit](phase-a/09-sprint-13.2-video-audit.md) records 4 actual Marathi MP4 outputs and Q132-01–08, duration, displayed slides, timestamps, strengths and scope limitations; source/revision/voice/QA not verified. Evidence observations are not benchmark scores. Owner to recover source/lesson/voice/QA/chunk metadata locally, reconcile syllabus and review proposed unit fidelity, teaching depth, contextual assessments, visual need/placement, timing and regression contract across all applicable strategies. Include poetry/prose in Wave 1 or explicit blocked real cases plus synthetic fixtures. Re-read updated [Sprint 14 gate/prompt](phase-a/06-phase-b-readiness-prompt.md) after owner approval. No production code, dependency or workflow changes. Full verification unavailable in this session (no checkout; direct Git HTTPS certificate error); only documentation checks. Do not commit outputs/source text or bypass human gates.

## Sprint 13.3 resume point

[Source-mode and five-reference analysis](phase-a/10-sprint-13.3-syllabus-driven-content.md) records actual code gap: auto exam lesson generation relies on PDF chapter lookup; intelligence subject profile has empty MCQ templates; existing D36 syllabus and D40 practice are foundations only. Proposed Q133-01–08 require textbook/syllabus/combined modes, validated local banks, deterministic original IQ questions with truthful provenance and teaching layouts, actual no-textbook pilot, geometry/audio/quality checks, edit/review/invalidation. Owner identifies exact IQ syllabus edition/paper/medium/objectives, verifies permitted concept banks and decides schema/QA/human review scope; retain S10-05, Q132, all independent subject strategies and matched-baseline protocol. Review [Sprint 14 readiness](phase-a/06-phase-b-readiness-prompt.md); do not start runtime work without explicit approval. No local checkout (direct Git HTTPS certificate error); full tests not run. Docs-only validation and remote SHA verification, no runtime/source/dependency/workflow change.

## Sprint 13.4 resume point

Owner retired standalone Sprints 11/12; all 13 groups transferred and open. [Authoritative ownership map](phase-a/11-sprint-13.4-roadmap-consolidation.md) supersedes old scheduling. Before 14 verify Wave 1 R-11.1/2 plus objective planning and prior gates, not whole-population certification. 14 coverage; 15–16 visuals/voice polish; 17 integrated editor (12.1–3) and full dashboard UX; 18 all-exams and release (inherited checklist). No separate sprint approvals; each phase design and implementation approval required. No runtime suite run (no checkout, Git HTTPS certificate failure), no actual evidence pass. Next: [Sprint 14 readiness](phase-a/06-phase-b-readiness-prompt.md).
