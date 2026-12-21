# Active task - Sprint 10.1B Activity and upload queue

Sprint 10.2 (`R-10.2A`–`R-10.2K`) is complete. Per owner order, execute `R-10.1B`–`R-10.1E` next, followed by `R-10.3`–`R-10.8`. Preserve the local Marathi series YAML edits.

Read [rules](../AGENTS.md), [introduction](../README.md), [roadmap](ROADMAP.md), [plan](autopilot/sprint-10/README.md), [requirements](autopilot/sprint-10/REQUIREMENTS.md), [ledger](autopilot/sprint-10/PROGRESS.md), [audit](autopilot/sprint-10/DOCUMENTATION_AUDIT.md), [backend](autopilot/ARCHITECTURE.md), [decisions](autopilot/DECISIONS.md), [dashboard](dashboard/ARCHITECTURE.md) and both [backend](autopilot/HANDOVER.md) and [dashboard](dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../AGENTS.md#sprint-10-branch-workflow).

Read [D31](autopilot/DECISIONS.md#d31-cross-topology-validation-and-evidence-separation), [10.2K validation](autopilot/sprint-10/10.2K-validation.md), [10.1A learning](engineering-learning/sprint-notes/R-10.1A.md), [10.1B requirements](autopilot/sprint-10/REQUIREMENTS.md#101b--activity-and-upload-queue) and [open issues](autopilot/KNOWN_ISSUES.md). Keep S10-01 open for external live portal coverage limits and S10-05 for 11.1 and 11.2.

Design and implement the Activity and Upload Queue view (`R-10.1B`), including how unknown remote upload outcomes are surfaced and reconciled safely without auto-retrying or bypassing human signoff/approval gates. Ask the owner to attempt the 10.1B design exercise before proposing alternatives or implementing. Wait for approval.
