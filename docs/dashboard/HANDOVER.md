# Dashboard handover

## Dashboard phases 6B–8 implementation pass (2026-12-14)

The remaining UI and operations work is implemented behind existing read-only boundaries:

- Board sorting is deterministic across series and episode IDs.
- Live polling has backoff and switch-view cleanup; browser notifications are opt-in and deduplicated.
- Workflow event summaries are bounded to 200 records and expose only sanitized type, time, episode, stage
  and recovery-code fields.
- Human review summaries combine media, captions, metadata, QA, open review items and terminal next steps.
- No approval, signoff, verification, upload or external notification server action was added.

Validation: dashboard suite 26 passed and 3 skipped; JavaScript syntax passed; Ruff passed.
The skips include unavailable Windows symlinks and optional browser/dependency checks.
No browser visual or mobile matrix result was recorded in this session, and large-fixture profiling remains open.
The exact test command was:
`PYTHONPATH=src python -m pytest -q tests/test_dashboard.py tests/test_dashboard_media.py tests/test_dashboard_views.py tests/test_dashboard_design.py`

## Dashboard 6A started (2026-12-14)

Phase 5 was fast-forwarded to main at 4b1e7a9. Phase 6A adds SVG navigation and refresh icons, focus indicators, badge contrast, loading feedback and retry controls. Dashboard suite gave 21 passed and 2 Windows symlink skips. Ruff, palette tests and simulated theme, player and retry checks passed. Next visually compare the four modes and keyboard focus in Chrome before accepting 6A. The separate feature/dashboard-phase-6a branch updates static/index.html, css/base.css, css/themes.css and js/app.js. tests/test_dashboard_design.py checks contrast and icon labels. Local port 8767 served all six updated assets. Browser connection was unavailable. Keep Phase 5A visual checks on the acceptance list.

## Dashboard 5C through 5F (2026-12-14)

Integrated real chunk inspection, quota, local diagnostics and episode details. Dashboard tests gave 19 passed and 2 symlink skips. The full run gave 827 passed, 5 skips and one Windows path failure. The failing scaffold test passed in a short temporary directory. Ruff, mypy and wheel checks passed. Next start 6A. Browser playback and fullscreen acceptance for 5A remain open. See dashboard/artifacts.py, snapshot.py, media.py, app.py, static/js/views.js, app.js, base.css and tests/test_dashboard*.py. The bounded POST read fixed the planner connection reset. Live HTTP reads returned 11 and 6 slides. Simulated JS controls verified both final seek targets, details, quota, player cleanup and QA. Chrome previously showed the Board and Details. The browser host was unavailable for remaining visual checks. Tesseract, RAQM and Windows symlinks account for the skips.

## Dashboard 5B (2026-12-14)

Phase 5B adds recorded checks, warnings, layout findings and open human review items. Dashboard and media tests gave 15 passes and 2 Windows symlink skips. Ruff, dashboard mypy, JS syntax and simulated UI checks passed. The feature branch starts with d79aeff for Phases 1–5A. See dashboard/artifacts.py, media.py, app.py, static/js/app.js, static/css/base.css and tests/test_dashboard_media.py. Two local HTTP responses each returned 13 recorded checks. QA reads saved reports without rehashing video or upload metadata. Restart old servers before using the new endpoint.

## Dashboard 5A (2026-12-14)

Phase 5A is implemented pending browser and symlink acceptance. Dashboard, media and workflow regression run gave 29 passed and 2 Windows symlink skips. The subsequent media run including FFmpeg seek and audio/video decoding gave 5 passed and 1 symlink skip. Ruff, dashboard mypy, Node syntax and simulated selection, switching, timing, errors and cleanup passed. Next verify playback, seeking, fullscreen, keyboard and narrow layouts in a browser and rerun the symlink checks on a capable host. Updated dashboard/media.py, app.py, snapshot.py, static/js/app.js, static/css/base.css and tests/test_dashboard_media.py. Use the restarted server on port 8765. The previous Phase 4 process lacks media endpoints. The snapshot reported two playable episodes. QA shows recorded state and review counts only. No approvals were changed.

## 2026-12-14 baseline

The working tree includes uncommitted dashboard routes, planner links, snapshot, packaging, tests and static assets. Preserve all five static files. Board reads real manifests. Health uses local checks. Chunks, Approval and Quota began as samples. The browser showed the Board before the previous session stopped. Dashboard and workflow store, gate and node tests gave 25 passed and one symlink skip on Windows. Ruff passed.
