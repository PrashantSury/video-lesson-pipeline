# Phase 7 — Workflow operations

Read [the plan](../MASTER_PLAN.md), [security](../SECURITY.md) and [tests](../TESTING.md) first. Record evidence in [handover](../HANDOVER.md) before checking [progress](../PROGRESS.md).

## 7A — Live monitoring

Poll status with backoff or evaluate SSE for heartbeat, stage and elapsed updates.

**Acceptance**

Disconnect, reconnect and switch views without duplicate subscriptions or fictitious progress.

## 7B — Planner integration

Reuse add, reorder, missing-input checks, reservations and silent starts. Render the planner as a first-class
dashboard view rather than a separate page; keep `/plan` as a redirect for older bookmarks.

**Acceptance**

Verify dashboard navigation, safe rendering, stale revisions and concurrent submissions against temporary series.

## 7C — Job management

Show pending, running, failed, parked and retry history. Reuse pause and safe resume.

**Acceptance**

Prove a duplicate worker cannot start. Respect explicit pauses and protected episodes.

## 7D — Diagnostics log

Expose bounded episode and worker summaries with severity filters and sanitized copy.

**Acceptance**

Inject synthetic secrets and verify they never reach responses or clipboard.

## 7E — Notifications

Report completion, failure, missing input, review and quota warnings locally. Keep external delivery opt-in.

**Acceptance**

Exercise deduplication and disabled delivery with test doubles.

## 7F — Human review

Summarize media, rights, figures, review items, metadata, captions and next terminal instructions.

**Acceptance**

Check blocked and ready states. No approval, verification or upload actions from the server.
