# Active task - Sprint 10.1C Theme management and re-rendering

Sprint 10.2 (`R-10.2A`–`R-10.2K`) and `R-10.1B` are complete. Per owner order, continue with `R-10.1C`–`R-10.1E`, followed by `R-10.3`–`R-10.8`. Preserve the local Marathi series YAML edits.

Read [rules](../AGENTS.md), [introduction](../README.md), [roadmap](ROADMAP.md), [plan](autopilot/sprint-10/README.md), [requirements](autopilot/sprint-10/REQUIREMENTS.md), [ledger](autopilot/sprint-10/PROGRESS.md), [audit](autopilot/sprint-10/DOCUMENTATION_AUDIT.md), [backend](autopilot/ARCHITECTURE.md), [decisions](autopilot/DECISIONS.md), [dashboard](dashboard/ARCHITECTURE.md) and both [backend](autopilot/HANDOVER.md) and [dashboard](dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../AGENTS.md#sprint-10-branch-workflow).

Read [D32](autopilot/DECISIONS.md#d32-unknown-remote-upload-outcomes-and-queue-controls), [10.1B learning](engineering-learning/sprint-notes/R-10.1B.md), [10.1C requirements](autopilot/sprint-10/REQUIREMENTS.md#101c--theme-management-and-re-rendering) and [open issues](autopilot/KNOWN_ISSUES.md). Keep S10-01 open for external live portal coverage limits and S10-05 for 11.1 and 11.2.

Design and implement theme management and re-rendering (`R-10.1C`): theme selector/gallery/preview, series vs. lesson override precedence, current rendered theme vs. selected theme, stale render detection, individual & bulk re-render, preservation of previous successful renders, and reapproval after material changes. Ask the owner to attempt the 10.1C design exercise before proposing alternatives or implementing. Wait for approval.
