# Dashboard handover

## Planner SPA integration follow-up

Planner is now the sixth dashboard view, with the same theme, navigation and responsive layout. The no-run root
redirects to `/ui/`; `/plan` redirects to `/ui/#planner` and preserves a requested series. The new
`GET /api/planner` returns an ordered, bounded queue snapshot. `POST /api/planner` applies add, reorder or silent
start using the existing CSRF token, exact loopback Host/Origin, revision check, project lock and child-worker
guard. Legacy `POST /plan` remains available. Topics and IDs are inserted through DOM text nodes. The existing
`pagehide` and visibility handlers for notification polling are now registered once rather than accumulating
on each poll.

Validation:

- `PYTHONPATH=src python -m pytest tests/test_dashboard.py -q`: passed (9 passed, 2 skipped).
- `python -m ruff check src/vlp/dashboard tests/test_dashboard.py`: passed.
- `node tests/dashboard_ui.mjs`: passed planner navigation, token/revision submission, add/start flows and markup-like
  topic rendering without creating HTML elements.
- Initial pytest attempt without `PYTHONPATH=src` could not import the source package; rerunning with the project
  source path passed.

## Dashboard Phase 8 release audit (2026-12-14)

8A boundary regression, 8B workstation scale profile, 8C regression matrix and 8D synthetic offline rehearsal
passed. 8E is partially validated; clean dependency-environment and cross-platform installs remain.

Measurements on this Windows workstation:

- Browser Board filtering/sorting: 1,200 rows 23.20 ms / 3.02 MiB RSS delta; 10,000 rows 33.53 ms /
  4.58 MiB; 50,000 rows 140.61 ms / 13.50 MiB.
- Backend `board_snapshot`: 1,200 registered synthetic episodes, 2,078 ms, 5.53 MiB tracemalloc peak,
  138,023-byte state manifest.
- Workflow snapshot: 1,200 jobs, 44.76 ms, 413,696-byte SQLite database.
- Bounded event snapshot: limit 50, one returned event, 0.88 ms.
- Existing media concurrency test streams a 32 MiB fixture while a health request completes.
- 128 MiB sparse synthetic MP4 served over HTTP in 4.14 s; process RSS peak delta 0.51 MiB. A concurrent
  health request returned 200.

Because snapshot construction is comparatively expensive, notification-only polling now runs every 30 seconds,
backs off to five minutes, and pauses for hidden tabs. A browser pass at 390/640 CSS px checked all five
views, three theme palettes and first keyboard focus; no horizontal page overflow was observed. This does not replace
screen-reader, true 200% zoom or media playback acceptance.

Using the same 1,200-episode snapshot timing, the former unconditional five-second poll interval implies
about 29.4% wall-time spent constructing snapshots (2.078 s work per 7.078 s cycle). The new opt-in,
visible-tab 30-second interval implies 6.5% (2.078 s per 32.078 s cycle), about 4.5x lower; disabled or
hidden tabs do no polling. This is a workload estimate from one Windows machine, not a cross-platform SLO.

The 8D rehearsal uses template-generated synthetic material, `--offline`, and forced silent TTS. It runs plan,
script, review, render, chunk listing, QA and dashboard preview/summary reads, then stops at human review. No
signoff, approval, upload, figure verification or provider request is run.

Remaining gaps: Phase 6A four-mode acceptance and Phase 6E screen-reader/enlarged-zoom; Phase 7 visible
worker-stage monitoring, diagnostics-log UI and completion/failure/quota notifications; and a clean
dependency-environment/cross-platform install.

Validation:

- `PYTHONPATH=src python -m pytest -q -ra`: passed; 11 skips for unavailable Tesseract, Windows symlink
  privileges, optional LangGraph checkpoint package, and Pillow RAQM.
- `python -m ruff check src tests`: passed.
- `PYTHONPATH=src python -m mypy src/vlp`: passed, 74 source files.
- `node --input-type=module -e "import('./tests/dashboard_ui.mjs')..."`: passed Board filtering, stable ordering,
  routes, mocked player interactions, notification opt-in, 30-second polling and deduplication.
- `node --check` for all five shipped JS modules: passed.
- `git diff --check`: passed.
- Wheel built and installed with `pip --target` into a disposable directory; all 9 dashboard static assets
  were present. The isolated wheel inventory found no output/source/secret entries.

The browser pass checked all five views and no horizontal overflow at 390 and 640 CSS px; tested light, dark
and high-contrast palettes and first Tab focus. No screen-reader, 200% zoom, actual media playback or
cross-platform browser test was performed.

## Dashboard phases 6B–8 implementation pass (2026-12-14)

The preceding changes added features behind existing read-only boundaries:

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
