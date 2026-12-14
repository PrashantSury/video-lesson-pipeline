# Phase 5 — Real production data

Read [the plan](../MASTER_PLAN.md), [security](../SECURITY.md) and [tests](../TESTING.md) first. Record evidence in [handover](../HANDOVER.md) before checking [progress](../PROGRESS.md).

## 5A — Video preview

Add media.py, snapshot eligibility, Board actions and Approval selection. Serve GET and HEAD, ranges, posters and native playback.

**Acceptance**

Verify seeking, duration, fullscreen, new tab, missing media, concurrent reads and release on navigation. Match episodes by series and ID. Preserve state.

## 5B — QA results

Read qa.json and layout.json with recorded review items. Show measured values, errors, warnings, captions, fonts and overflow where available.

**Acceptance**

Pass, fail, missing and stale fixtures must be distinguishable. Only report checks actually run.

## 5C — Chunks QA

Read chunk manifests, contact sheet, timing, narration and cached, dirty or custom state. Seek selected slides. Keep theme previews local.

**Acceptance**

Check slide IDs and start times against the rendered episode. Missing chunks and custom clips have explicit states.

## 5D — Quota and uploads

Read local quota ledger, queue, history, privacy, audience settings and known video links.

**Acceptance**

Check period boundaries, missing configuration, partial uploads and unlisted defaults without network calls.

## 5E — Diagnostics

Extend local checks for FFprobe, Python packages, fonts, free disk space and sanitized configuration errors.

**Acceptance**

Simulate missing tools, stale leases and low disk space. Provide fixes without revealing secrets.

## 5F — Episode details

Join metadata, recorded hashes, history, artifact links, errors and review requirements in a drawer.

**Acceptance**

Verify duplicate IDs, imported episodes and changed or absent artifacts. Keep all details read-only.
