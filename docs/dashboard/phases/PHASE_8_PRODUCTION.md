# Phase 8 — Release readiness

Read [the plan](../MASTER_PLAN.md), [security](../SECURITY.md) and [tests](../TESTING.md) first. Record evidence in [handover](../HANDOVER.md) before checking [progress](../PROGRESS.md).

## 8A — Boundary regression

Review Host, Origin, CSRF, asset containment, content policy, credentials and human gates.

**Acceptance**

Record denial tests and confirm unchanged state after all read operations.

## 8B — Scale

Profile large collections, lazy thumbnails, long media, concurrent requests, memory and database costs.

**Acceptance**

Record fixture sizes, timings and peak memory. Compare before and after changes.

## 8C — Regression matrix

Run Python, JS, browser, theme, media, packaging and pipeline checks.

**Acceptance**

Record exact results and disposition for every failure or skip.

## 8D — End-to-end rehearsal

Use synthetic data from planning through script, review, render, chunk QA, QA and video preview.

**Acceptance**

Stop at human review. Confirm no publication, external processing or forged decisions.

## 8E — Release documentation

Verify setup, API reference, operator guide, troubleshooting, architecture and handover on a clean install.

**Acceptance**

Document supported environments, outstanding limitations and rollback steps before release.
