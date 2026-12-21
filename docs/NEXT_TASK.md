# Active task - Sprint 10.2J Backward-compatible migration and regression testing

Owner requested the source engine next. 10.1B-E remain planned. Preserve the local Marathi series YAML edits.

Read [rules](../AGENTS.md), [introduction](../README.md), [roadmap](ROADMAP.md), [plan](autopilot/sprint-10/README.md), [requirements](autopilot/sprint-10/REQUIREMENTS.md), [ledger](autopilot/sprint-10/PROGRESS.md), [audit](autopilot/sprint-10/DOCUMENTATION_AUDIT.md), [backend](autopilot/ARCHITECTURE.md), [decisions](autopilot/DECISIONS.md), [dashboard](dashboard/ARCHITECTURE.md) and both [backend](autopilot/HANDOVER.md) and [dashboard](dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../AGENTS.md#sprint-10-branch-workflow).

Read [D29](autopilot/DECISIONS.md#d29-examination-resource-library-and-readiness-model), [library contract](autopilot/sprint-10/10.2I-library.md), [indexing](autopilot/sprint-10/10.2H-indexing.md), [answer associations](autopilot/sprint-10/10.2G-answer-links.md), [upload and ingest](autopilot/sprint-10/10.2F-upload-ingest.md), [catalog](autopilot/sprint-10/10.2D-catalog.md) and [10.2J requirements](autopilot/sprint-10/REQUIREMENTS.md#102j--backward-compatible-migration-and-regression-testing). Keep S10-01 open pending real-exam coverage validation in 10.2K and S10-05 for 11.1 and 11.2.

Trace legacy `sources/` layout, `source_catalog.py`, `source_destinations.py`, `sources.py`, `answer_links.py`, and `dashboard/library.py`. Ask the owner to attempt the 10.2J design exercise (existing source inventory, migration dry run against a disposable legacy copy, path compatibility, stable source references, conflict detection, rollback/recovery, idempotent migration, and regression testing without moving actual source PDFs) before proposing alternatives or implementing. Wait for approval.
