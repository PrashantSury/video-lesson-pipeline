# Active task - Sprint 10.2E VLP Fetch discovery and classification

Owner requested the source engine next. 10.1B-E remain planned. Preserve the local Marathi series YAML edits.

Read [rules](../../../AGENTS.md), [introduction](../../../README.md), [roadmap](../../ROADMAP.md), [plan](README.md), [requirements](REQUIREMENTS.md), [ledger](PROGRESS.md), [audit](DOCUMENTATION_AUDIT.md), [backend](../ARCHITECTURE.md), [decisions](../DECISIONS.md), [dashboard](../../dashboard/ARCHITECTURE.md) and both [backend](../HANDOVER.md) and [dashboard](../../dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../../../AGENTS.md#sprint-10-branch-workflow).

Read [D24](../DECISIONS.md#d24-unified-source-catalog-and-promotion-recovery), the [catalog contract](10.2D-catalog.md), [destination contract](10.2C-destinations.md) and [10.2E requirements](REQUIREMENTS.md#102e--vlp-fetch-discovery-and-classification-improvements). Keep S10-01 open through Fetch/library validation, S10-04 for 10.2F and S10-05 for 11.1 and 11.2.

Trace `fetch.py` (`discover`, `build_targets`, `_decide`, `html_links`), `exam_registry.py`, `source_destinations.py` and `source_catalog.py`. Ask the owner to attempt the 10.2E design exercise (shared classification across providers, year/medium/set-aware gap checks, off-domain redirect rejection, resume after timeout, rate limiting and staging ambiguous candidates without overwriting) before proposing alternatives or implementing. Wait for approval.
