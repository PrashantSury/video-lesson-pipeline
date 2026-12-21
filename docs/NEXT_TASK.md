# Active task - Sprint 10.2K End-to-end validation across all examinations

Owner requested the source engine next. 10.1B-E remain planned. Preserve the local Marathi series YAML edits.

Read [rules](../AGENTS.md), [introduction](../README.md), [roadmap](ROADMAP.md), [plan](autopilot/sprint-10/README.md), [requirements](autopilot/sprint-10/REQUIREMENTS.md), [ledger](autopilot/sprint-10/PROGRESS.md), [audit](autopilot/sprint-10/DOCUMENTATION_AUDIT.md), [backend](autopilot/ARCHITECTURE.md), [decisions](autopilot/DECISIONS.md), [dashboard](dashboard/ARCHITECTURE.md) and both [backend](autopilot/HANDOVER.md) and [dashboard](dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../AGENTS.md#sprint-10-branch-workflow).

Read [D30](autopilot/DECISIONS.md#d30-in-place-legacy-source-migration-and-backup-rollback), [migration contract](autopilot/sprint-10/10.2J-migration.md), [library contract](autopilot/sprint-10/10.2I-library.md), [indexing](autopilot/sprint-10/10.2H-indexing.md), [answer associations](autopilot/sprint-10/10.2G-answer-links.md), [upload and ingest](autopilot/sprint-10/10.2F-upload-ingest.md), [fetch contract](autopilot/sprint-10/10.2E-fetch.md), [catalog](autopilot/sprint-10/10.2D-catalog.md) and [10.2K requirements](autopilot/sprint-10/REQUIREMENTS.md#102k--end-to-end-validation-across-all-examinations). Keep S10-01 open pending real-exam coverage validation in 10.2K and S10-05 for 11.1 and 11.2.

Validate reusable architecture across representative examination topologies (single-paper, multiple-paper, subject-specific, multi-stage, combined papers, shared textbooks) through Fetch, manual upload, duplicate prevention, answer association, indexing, migration, dashboard visibility, and legacy lesson lookup. Clearly separate automated fixtures, configuration checks, live provider checks, real PDF checks, and manual educational review. Ask the owner to attempt the 10.2K design exercise before proposing alternatives or implementing. Wait for approval.
