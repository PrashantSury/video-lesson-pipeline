# Expanded Sprint 10 master plan

[Roadmap](../../ROADMAP.md) · [Audit](DOCUMENTATION_AUDIT.md) · [Requirements](REQUIREMENTS.md) · [Progress and dependencies](PROGRESS.md) · [Active task](../../NEXT_TASK.md)

R-10.0 establishes repository-only continuation. Accept when the [validation report](VALIDATION.md) accounts for history, scope, evidence, learning and gates. Documentation only. Original [image placement](../sprint-10-image-mapping.md) remains distinct.

## Design and acceptance contract for every requirement group

The ledger gives a proposed conservative delivery order. Dependencies establish review inputs, never authorization. Use the named component as the starting point. The listed behaviors define scope and acceptance, the exercise tests a specific failure or boundary. Exclude unrelated rewrites, changes to human authority and unapproved external processing. The same contract applies to inherited R-11 groups now assigned to VLP 2.0 by the [consolidation map](../../vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md).

|Groups|Design boundaries and risks to test|
|---|---|
|10.1A–E, 11.6|Preserve loopback UI, existing English ChaiCode direction and API contracts. Separate browser preferences from authoritative episode state. Reject stale mutations, preserve last successful media and recheck permissions.|
|10.2A–K, 11.1–2|Audit first, read-only for A. Keep YAML configuration authoritative. Separate metadata, bytes and index freshness. Preview changes, contain paths, restrict providers, recover without overwrites. Test legacy references through both CLI and dashboard.|
|10.3–7, 11.3–5|Keep lesson JSON and series readable. Carry source identity through layout, narration and review. Compare deterministic inputs twice. Stop on conflicting answers or missing permissions. Never shorten by dropping required teaching.|
|10.8, 11.7–10|Preserve manifests, approvals and workflow leases. Test interrupted jobs and stale artifacts. Exclude live publishing. Measure time, peak memory and disk on stated hardware before proposing budgets.|

For each group, document the data owner, API compatibility and failure recovery before code. Unit-test the exercise's rule and negative case, integrate it with adjacent components on synthetic fixtures, then manually inspect the named result with authorized evidence. For audit-only work substitute field-by-field checks, independent reconciliation and reviewer inspection. Apply [testing rules](../TESTING.md). Done requires all listed outcomes, passing relevant regression checks, reviewed evidence and limitations, updated decisions, ledger and handover, and owner acceptance. Track learning separately.

## Transition gate

Record pass, blocker or explicit owner-approved deferral with reason, risk, owner and revisit date per item. Unresolved mandatory failures block entry. No automatic start.

- [ ] 10.1 desktop/mobile production, queue, audio and stale render recovery demonstrated.
- [ ] 10.2A–D registry covers representative single, multiple, subject, stage, shared and combined structures. Safe storage, deduplication and catalog consistency demonstrated.
- [ ] 10.2E–K Fetch, manual PDF and local import converge. Check indexing, answer associations, dashboard visibility, rollback and compatibility.
- [ ] 10.3–7 verify syllabus planning, contextual layouts, visual rights and placement, automatic generation and competitive practice.
- [ ] 10.8 educational checks, approval invalidation, publishing safeguards, legacy regressions and CI evidence reviewed.
- [ ] Historical mapping review, documentation and [consolidated reconciliation](../../vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md) accepted. Record explicit owner decision, date and revision before authorizing applicable VLP 2.0 implementation; no standalone Sprint 11.

## Traceability index

Each child ID inherits this map. Existing files are inspection starting points at 7f1ff8f, never a pass for proposed work. Record new evidence by child ID in the relevant ledger.

|Group|Decisions|Component and regression starting point|Manual review|
|---|---|---|---|
|10.1, 11.6|D09, D20|dashboard/static/js/planner.js, tests/test_dashboard.py and test_dashboard_publish.py|Selection, interrupted bulk operation and approval|
|10.2A–F, 11.1–2|D11–15|fetch.py, dashboard/source_jobs.py, tests/test_fetch.py and test_dashboard_sources.py|S10-01 classification and preview|
|10.2G–K|D13–15, D17|sources.py, dashboard/sources_worker.py and tests/test_source_engine.py|Version conflict, shared lookup and rollback|
|10.3–4, 10.7, 11.3|D10, D16–17|exam_outline.py, exam_lesson.py and tests/test_exam_lesson.py|Compare cited objectives, questions and approved storyboard|
|10.5–6, 11.4–5|D16–19|image_mapping.py, pipeline.py and tests/test_sprint10_image_mapping.py|S10-02 frames and voiced playback|
|10.8, 11.7–10|D09, D15, D20|manifest.py, dashboard/publish.py and tests/test_dashboard_publish.py|S10-03 recovery, denial and operational rehearsal|
