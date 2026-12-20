# Active task - Sprint 10.2C destination design

Owner requested the source engine next. 10.1B-E remain planned. Preserve the local Marathi series YAML edits.

Read [rules](../../../AGENTS.md), [introduction](../../../README.md), [roadmap](../../ROADMAP.md), [plan](README.md), [requirements](REQUIREMENTS.md), [ledger](PROGRESS.md), [audit](DOCUMENTATION_AUDIT.md), [backend](../ARCHITECTURE.md), [decisions](../DECISIONS.md), [dashboard](../../dashboard/ARCHITECTURE.md) and both [backend](../HANDOVER.md) and [dashboard](../../dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../../../AGENTS.md#sprint-10-branch-workflow).

Read the [registry contract](10.2B-registry.md) and [10.2C requirements](REQUIREMENTS.md#102c--source-master-directory-and-destination-resolver). Keep S10-04 for 10.2F and S10-05 for 11.1 and 11.2.

Trace sources_worker.py and existing board storage. Ask the owner where one shared textbook and one combined question paper should live when several subjects refer to them. Review path confinement, ambiguous scope, collisions and legacy paths before proposing implementation. Wait for approval. Keep SQLite work in 10.2D.
