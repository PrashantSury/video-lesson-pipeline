# Active task - Sprint 10.2D unified source catalog design

Owner requested the source engine next. 10.1B-E remain planned. Preserve the local Marathi series YAML edits.

Read [rules](../../../AGENTS.md), [introduction](../../../README.md), [roadmap](../../ROADMAP.md), [plan](README.md), [requirements](REQUIREMENTS.md), [ledger](PROGRESS.md), [audit](DOCUMENTATION_AUDIT.md), [backend](../ARCHITECTURE.md), [decisions](../DECISIONS.md), [dashboard](../../dashboard/ARCHITECTURE.md) and both [backend](../HANDOVER.md) and [dashboard](../../dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../../../AGENTS.md#sprint-10-branch-workflow).

Read [D21](../DECISIONS.md#d21-source-catalog-storage-and-configuration-ownership), [D23](../DECISIONS.md#d23-source-master-directory-and-destination-ownership), the [destination contract](10.2C-destinations.md) and [10.2D requirements](REQUIREMENTS.md#102d--unified-source-catalog-and-resource-relationships). Keep S10-04 for 10.2F and S10-05 for 11.1 and 11.2.

Trace `dashboard/source_jobs.py` (`SourceStore`), `fetch.py` run/provenance records and `source_destinations.py`. Ask the owner to attempt the 10.2D design exercise (stable source IDs, SHA-256 deduplication vs provenance, resource relationships, concurrent multi-channel ingestion and reconciling interrupted file promotion since SQLite cannot atomically roll back filesystem writes) before proposing alternatives or implementing. Wait for approval.
