# Active task - Sprint 10.2G Official answer keys, practice answers and marking schemes

Owner requested the source engine next. 10.1B-E remain planned. Preserve the local Marathi series YAML edits.

Read [rules](../../../AGENTS.md), [introduction](../../../README.md), [roadmap](../../ROADMAP.md), [plan](README.md), [requirements](REQUIREMENTS.md), [ledger](PROGRESS.md), [audit](DOCUMENTATION_AUDIT.md), [backend](../ARCHITECTURE.md), [decisions](../DECISIONS.md), [dashboard](../../dashboard/ARCHITECTURE.md) and both [backend](../HANDOVER.md) and [dashboard](../../dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../../../AGENTS.md#sprint-10-branch-workflow).

Read [D26](../DECISIONS.md#d26-manual-upload-bulk-preview-and-ingest-integration), [D25](../DECISIONS.md#d25-fetch-discovery-rate-limiting-and-catalog-adoption), [D24](../DECISIONS.md#d24-unified-source-catalog-and-promotion-recovery), [upload/ingest contract](10.2F-upload-ingest.md), [fetch contract](10.2E-fetch.md), [catalog contract](10.2D-catalog.md) and [10.2G requirements](REQUIREMENTS.md#102g--official-answer-keys-practice-answers-and-marking-schemes). Keep [S10-01](../KNOWN_ISSUES.md#sprint-10-review-queue) open through answer-key linkage and library validation, and keep [S10-05](../KNOWN_ISSUES.md#s10-05-registry-and-profile-differences) for 11.1 and 11.2.

Trace `answer_keys.py`, `sources.py`, `source_catalog.py`, `fetch.py` and `ingest.py`. Ask the owner to attempt the 10.2G design exercise (linking previous-paper <-> answer-key and practice-paper <-> practice-answer via `source_relationships`, matching exam/year/paper/medium/set/version, enforcing `exam_authority` + human verification gates, preserving provisional/final/revised history, and revised vs disputed key policy) before proposing alternatives or implementing. Wait for approval.
