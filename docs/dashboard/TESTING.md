# Verification playbook

## Batch History

Run `pytest tests/test_sprint4_simplify_screens.py -k batch_history` with the disposable short base path below. The test starts a server without a database, seeds 27 synthetic runs, restarts twice, compares the index with persisted details and verifies that reads leave an active worker's jobs unchanged. The DOM harness exercises the controls, remembered filters, navigation, preview links, missing videos, historical Resume confirmation and completed-run polling.

The Chrome exercise creates 11 finished runs in a temporary second series. It uses the real listing and historical detail APIs. Only the new production submission and simulated live snapshot are intercepted. Search, filter by exam, open page two, refresh, inspect a completed run without media, then switch to Active Batch and return to Planner. Check that the active run, voice and selected lessons survive.

## Dedicated Batch view

Run `node --experimental-default-type=module tests/dashboard_ui.mjs` for route, confirmation, control, progress and polling scenarios. The loopback control test in `tests/test_dashboard.py` uses a simulated child. The Chrome exercise below intercepts production and Batch calls with synthetic responses and checks the return to Planner. No live lesson or external service is required.

For manual review on a disposable project, select two eligible lessons with a silent voice. Cancel confirmation once and check the selection. Confirm, reload the Batch URL and inspect the active stage and waiting order. Pause, allow the current step to finish, then resume. Expand Details and History during a refresh. Inspect the connection warning while offline and reconnect. Open Watch for a rendered lesson. Return to Planner and check the series, voice, theme, selection and run link. Check an invalid ID and the empty state in a fresh browser profile. Inspect keyboard navigation, zoom and dark mode. Leave all human gates untouched.

## Sprint 10.1E

With local Chrome, Node and an existing playwright-core installation, set `NODE_PATH` to its
parent node_modules directory and run `.venv/Scripts/python tests/dashboard_101.py` from the root.
The disposable series uses the real Planner HTTP server. Synthetic crop and placement previews
exercise the UI independently of source rights. Inspect `output/101-360.png` and `output/101-1440.png`
for readable Marathi, unclipped images and warnings. Run `pytest tests/test_sprint10_image_mapping.py`
for the actual mapping and stale input rules and `node tests/dashboard_ui.mjs` for UI regression coverage.

Use synthetic projects and a unique disposable pytest directory. Never point --basetemp at an existing output directory. Run in PowerShell from the repository root. Keep the temporary path short on Windows because nested synthetic research filenames can exceed the Windows path limit.

```powershell
$tempPath = Join-Path $env:TEMP ("v" + [guid]::NewGuid().ToString("N").Substring(0,8))
.venv/Scripts/python.exe -m pytest tests/test_dashboard.py tests/test_dashboard_media.py tests/test_dashboard_views.py -ra --basetemp=$tempPath
.venv/Scripts/ruff.exe check src tests
.venv/Scripts/mypy.exe src/vlp
git diff --check
```

Run the full pytest suite before release. Verify package contents from a clean wheel. Node syntax checks are optional developer tools. No JS build is required.

## Browser matrix

1. Use a synthetic rendered MP4 with sound, poster and a second episode. Compare the selected series, title and state with the Board. Verify no autoplay, seek near the end, change volume, enter and exit fullscreen and open the independent media tab.
2. Switch between duplicate episode IDs in different series. Leave during load and during playback. Confirm silence and no stale UI. Delete only disposable fixture media to exercise missing poster, missing MP4 and failed playback.
3. Check all five views, Refresh, planner, keyboard focus, theme persistence, reduced motion, narrow and wide layouts. Confirm missing data stays unavailable and approval controls remain disabled.
4. Exercise full, open, suffix, invalid and out-of-bounds ranges, HEAD, missing assets, path escapes, cancelled transfers and concurrent status reads. Compare manifest bytes before and after reads.
5. Record OS, browser, commands, counts, skips, limitations and next action in HANDOVER.md. Keep screenshots and videos outside version control.

## R-10.1A Planner regression

The optional Node DOM harness uses happy-dom under ignored output/phase6-checks. Run with the following commands from the repository root when the package is available.

```powershell
node --experimental-default-type=module tests/dashboard_ui.mjs
```

For a browser walkthrough, use a disposable series of at least 12 editable lessons. Select positions 10 and 11 across two pages of 10, filter and sort by topic, then check Review IDs. Reset, move 10 Later and verify 11 replaces it on page one. Refresh the same origin and verify the same IDs remain selected. Move back from page two, test another series, open an editor and try switching pages. Check individual and bulk expansion, unique alerts, small screens and keyboard controls. Never start a real production or upload job for this check.
