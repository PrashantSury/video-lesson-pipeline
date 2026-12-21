# Active task - Sprint 10.1D Audio generation and workspace import

Sprint 10.2 (`R-10.2A`–`R-10.2K`), `R-10.1B`, and `R-10.1C` are complete. Per owner order, continue with `R-10.1D`–`R-10.1E`, followed by `R-10.3`–`R-10.8`. Preserve the local Marathi series YAML edits.

Read [rules](../AGENTS.md), [introduction](../README.md), [roadmap](ROADMAP.md), [plan](autopilot/sprint-10/README.md), [requirements](autopilot/sprint-10/REQUIREMENTS.md), [ledger](autopilot/sprint-10/PROGRESS.md), [audit](autopilot/sprint-10/DOCUMENTATION_AUDIT.md), [backend](autopilot/ARCHITECTURE.md), [decisions](autopilot/DECISIONS.md), [dashboard](dashboard/ARCHITECTURE.md) and both [backend](autopilot/HANDOVER.md) and [dashboard](dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../AGENTS.md#sprint-10-branch-workflow).

Read [D33](autopilot/DECISIONS.md#d33-video-theme-management-and-stale-render-detection), [10.1C learning](engineering-learning/sprint-notes/R-10.1C.md), [10.1D requirements](autopilot/sprint-10/REQUIREMENTS.md#101d--audio-generation-and-workspace-import) and [open issues](autopilot/KNOWN_ISSUES.md). Keep S10-01 open for external live portal coverage limits and S10-05 for 11.1 and 11.2.

Design and implement audio generation and structured workspace import (`R-10.1D`): silent preview to audio-enabled video, compatible narration reuse, external structured lesson workspace validation/import, re-rendering from structured lesson sources, and refusing MP4-only editable reconstruction. Ask the owner to attempt the 10.1D design exercise before proposing alternatives or implementing. Wait for approval.
