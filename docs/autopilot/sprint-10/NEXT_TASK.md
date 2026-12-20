# Active task - Sprint 10.2H Unified indexing, text extraction and visual asset extraction

Owner requested the source engine next. 10.1B-E remain planned. Preserve the local Marathi series YAML edits.

Read [rules](../../../AGENTS.md), [introduction](../../../README.md), [roadmap](../../ROADMAP.md), [plan](README.md), [requirements](REQUIREMENTS.md), [ledger](PROGRESS.md), [audit](DOCUMENTATION_AUDIT.md), [backend](../ARCHITECTURE.md), [decisions](../DECISIONS.md), [dashboard](../../dashboard/ARCHITECTURE.md) and both [backend](../HANDOVER.md) and [dashboard](../../dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../../../AGENTS.md#sprint-10-branch-workflow).

Read [D27](../DECISIONS.md#d27-answer-document-associations-and-human-review), [answer associations](10.2G-answer-links.md), [upload and ingest](10.2F-upload-ingest.md), [Fetch](10.2E-fetch.md), [catalog](10.2D-catalog.md) and [10.2H requirements](REQUIREMENTS.md#102h--unified-indexing-text-extraction-and-visual-asset-extraction). Keep S10-01 open through library validation and S10-05 for 11.1 and 11.2.

Trace sources.py, source_catalog.py, ingest.py, fetch.py, dashboard/sources_worker.py and figure provenance. Ask the owner to attempt the 10.2H design exercise before proposing alternatives or implementing. Cover flat and nested sources, shared books, combined papers, OCR confidence, digest-bound page and figure references, interrupted bilingual extraction and reindexing changed bytes. Wait for approval.
