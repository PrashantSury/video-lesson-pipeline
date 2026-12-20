# Active task - Sprint 10.2F Manual PDF upload and bulk import integration

Owner requested the source engine next. 10.1B-E remain planned. Preserve the local Marathi series YAML edits.

Read [rules](../../../AGENTS.md), [introduction](../../../README.md), [roadmap](../../ROADMAP.md), [plan](README.md), [requirements](REQUIREMENTS.md), [ledger](PROGRESS.md), [audit](DOCUMENTATION_AUDIT.md), [backend](../ARCHITECTURE.md), [decisions](../DECISIONS.md), [dashboard](../../dashboard/ARCHITECTURE.md) and both [backend](../HANDOVER.md) and [dashboard](../../dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../../../AGENTS.md#sprint-10-branch-workflow).

Read [D25](../DECISIONS.md#d25-fetch-discovery-rate-limiting-and-catalog-adoption), [D24](../DECISIONS.md#d24-unified-source-catalog-and-promotion-recovery), [fetch contract](10.2E-fetch.md), [catalog contract](10.2D-catalog.md), [destination contract](10.2C-destinations.md) and [10.2F requirements](REQUIREMENTS.md#102f--manual-pdf-upload-and-bulk-import-integration). Keep [S10-01](../KNOWN_ISSUES.md#sprint-10-review-queue) open through ingestion and library validation, target [S10-04](../KNOWN_ISSUES.md#s10-04-windows-pdf-rejection-can-abort-the-connection) in 10.2F, and keep [S10-05](../KNOWN_ISSUES.md#s10-05-registry-and-profile-differences) for 11.1 and 11.2.

Trace `ingest.py`, `dashboard/source_jobs.py`, `dashboard/sources_worker.py`, `source_destinations.py`, `source_catalog.py` and `fetch.py`. Ask the owner to attempt the 10.2F design exercise (multi-file drag-and-drop upload, classification & destination preview before queue commit, manual classification override, partial batch cancellation/retry, cross-channel duplicate detection, `S10-04` Windows HTTP 400 connection abort handling, and automatic indexing/catalog registration) before proposing alternatives or implementing. Wait for approval.
