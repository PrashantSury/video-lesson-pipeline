# Active task - Sprint 10.2J Backward-compatible migration and regression testing

Owner requested the source engine next. 10.1B-E remain planned. Preserve the local Marathi series YAML edits.

Read [rules](../../../AGENTS.md), [introduction](../../../README.md), [roadmap](../../ROADMAP.md), [plan](README.md), [requirements](REQUIREMENTS.md), [ledger](PROGRESS.md), [audit](DOCUMENTATION_AUDIT.md), [backend](../ARCHITECTURE.md), [decisions](../DECISIONS.md), [dashboard](../../dashboard/ARCHITECTURE.md) and both [backend](../HANDOVER.md) and [dashboard](../../dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../../../AGENTS.md#sprint-10-branch-workflow).

Read [D29](../DECISIONS.md#d29-examination-resource-library-and-readiness-model), [library contract](10.2I-library.md), [indexing](10.2H-indexing.md), [answer associations](10.2G-answer-links.md), [upload and ingest](10.2F-upload-ingest.md), [catalog](10.2D-catalog.md) and [10.2J requirements](REQUIREMENTS.md#102j--backward-compatible-migration-and-regression-testing). Keep S10-01 open pending real-exam coverage validation in 10.2K and S10-05 for 11.1 and 11.2.

Trace legacy `sources/` layout, `source_catalog.py`, `source_destinations.py`, `sources.py`, `answer_links.py`, and `dashboard/library.py`. Ask the owner to attempt the 10.2J design exercise (existing source inventory, migration dry run against a disposable legacy copy, path compatibility, stable source references, conflict detection, rollback/recovery, idempotent migration, and regression testing without moving actual source PDFs) before proposing alternatives or implementing. Wait for approval.
