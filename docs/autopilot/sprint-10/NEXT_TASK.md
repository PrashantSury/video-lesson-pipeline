# Active task · Sprint 10.0 owner review

Baseline main at 7f1ff8f34d336c2bd4dad26df0c581451772994d. Last committed milestone is original image mapping. Last documentation check is recorded in [validation](VALIDATION.md). Only documentation and validation were authorized. No implementation is approved.

Read [rules](../../../AGENTS.md), [introduction](../../../README.md), [roadmap](../../ROADMAP.md), [plan](README.md), [requirements](REQUIREMENTS.md), [ledger](PROGRESS.md), [audit](DOCUMENTATION_AUDIT.md), [backend](../ARCHITECTURE.md), [decisions](../DECISIONS.md), [dashboard](../../dashboard/ARCHITECTURE.md) and both [backend](../HANDOVER.md) and [dashboard](../../dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Owner review should confirm roadmap boundaries, proposed sequence, unknowns and acceptance gates. Verify navigation, inventory, evidence and Markdown-only scope. Record corrections or acceptance. Without further authorization stop here.

Recommended subsequent design is R-10.1A. Operators need selection and production numbering to survive filtering and refresh. Inspect src/vlp/dashboard/static/js/planner.js, views.js, dashboard/planner.py and tests/test_dashboard.py. Ask the owner to sketch what happens to selected lessons 10 and 11 after sorting, moving one across a page and receiving a refresh. Which state belongs to the API? Discuss stable identity, pagination and stale requests after their attempt. Require unit ordering checks, API integration and manual cross-page acceptance from the specification. Resolve selection semantics, then obtain approval for a focused implementation prompt. Historical crop, source and CI gaps remain open.
