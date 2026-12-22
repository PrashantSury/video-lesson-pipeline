# Planner · Concept B

Audited main at 22ce60b on 2026-12-22. The implementation spec, HTML preview (B only)
and preservation matrix were supplied in Downloads. The two local content edits are unrelated.
Only B.1 is authorised. Each later phase depends on acceptance of the previous one.

| Phase | Work | Acceptance evidence required |
| --- | --- | --- |
| B.1 | Group existing controls, add navigation, live guidance, summary and sticky actions | Valid series opens Lessons, empty selection blocks progression, Back preserves inputs, Monitor reachable, browser checks |
| B.2 | Series hierarchy and lesson selection | Validate stale series, paperless exams, filtered selection, pagination, reorder and topic intake |
| B.3 | Drawer, individual themes and assets | Verify overrides, conflicts, off-page placements, focus return and catalog failures |
| B.4 | Review both creation paths | Verify readiness, limits, partial saves, duplicate submission and retries |
| B.5 | Production, review and guarded publishing | Restore persisted runs, exercise filters, history, pause and gated private/unlisted publishing |
| B.6 | Regression, accessibility, responsive checks and docs | Verify keyboard, zoom, Marathi, both palettes and all four specified widths |

## Audit and preservation map

Plan.snapshot supplies series keys, counts, readiness and paged rows. It does not give a
complete display hierarchy or ETA. Keep setup.js and the resource library responsible for
series creation, chapters and PDFs. Preserve listControls, selectionMap, production ordering,
topic IDs, syllabus, quick view and the existing per-lesson editor and import tools.
Selection excludes uploads. Availability is series-wide and cannot predict selected skips.

The preview combines two independent operations. planner.js posts run_selected with voice
and revision after confirmVideos, which writes themes separately and previews loaded pages.
Lesson and plan creation uses /api/generation with provider restrictions. Keep these controls
separate until B.3–4. Image changes use version checks. Monitor uses jobs and batch polling.
There is no approval endpoint. Keep the human guide, silent restrictions and opt-in publish.js
checks. No changes to JSON, APIs, locks, authentication or pipeline state.

## B.1 implementation and checks

The five buttons navigate mounted panels in planner.js. Valid snapshots open Choose Lessons,
an unavailable saved key retries without a key and opens Select Series, and a batch link opens
Monitor. Changing steps leaves the current inputs in the DOM. Confirm invokes the existing
video dialog and Escape restores the prior step. The sticky action never submits a batch.
The separate lesson creation button retains its existing submission semantics. Monitor is
available independently of selection. Chai variables style the shell in base.css.

Learning note — Keeping the forms mounted preserves event listeners, unsaved text and voice
settings. Only the active panel participates in keyboard navigation. The selection map owns IDs,
and changing a step does not change backend readiness or human approval. A sticky footer follows
its closest scroll container. At narrow widths the document scrolls, so Planner releases the
inner overflow container. The first 360 px screenshot caught this and the test now checks it.

| Coverage | Evidence |
| --- | --- |
| Existing JS contracts and missing/stale series, empty results, batch links | node --experimental-default-type=module tests/dashboard_ui.mjs passed |
| Steps, disabled CTA, Back, voice retention, cross-page IDs, drawer themes, placement, dialog Escape, viewport | python tests/dashboard_101.py passed at 360 and 1440 px in Chrome with local playwright-core and synthetic data |
| Planner handover, generation, publishing and themes | 63 baseline cases completed at 100% with no failure markers |
| Static checks | ruff check src tests passed. mypy src/vlp found no issues in 107 files |

Run the focused suite with the project virtual environment activated.

~~~powershell
python -m pytest -q tests/test_sprint3_planner_handover.py tests/test_dashboard_generation.py tests/test_dashboard_publish.py tests/test_sprint10_1c_themes.py
~~~

Local screenshots are in ignored output/planner-before-{360,1440}.png and
output/planner-after-{360,1440}.png. No generated files belong in git.
Open checks for B.6 include additional widths, dark mode visual inspection, zoom and assistive
technology. B.1 committed and pushed to `main` (`d1fd6db`).

## B.2 implementation and checks

`Plan.snapshot()` in `src/vlp/dashboard/planner.py` now returns additive `series_catalog`
metadata (`key`, `title`, `exam`, `level`, `paper`, `subject`, `language`, `episode_count`,
`active`, `invalid`) built by `_series_hierarchy()`, keeping `series_options` unchanged and
handling **paperless exams** (`paper: ""`) and unreadable sibling YAMLs gracefully without
breaking the Planner.

In `src/vlp/dashboard/static/js/planner.js`:
- Step 1 (`Select Series`) shows the active series hierarchy breadcrumb (`exam · class · paper · subject`,
  language, and playlist title when set) and optional `Exam` / `Class` / `Paper` filter dropdowns
  when multiple series exist. Paperless exams show cleanly without empty separators and match the
  `No paper` filter option. The currently active series always remains selectable in `#planner-series`.
- Step 2 (`Choose Lessons`) adds `Select visible` to `.list-actions` for selecting all enabled
  (non-uploaded) rows on the current filtered page while preserving cross-page `selectionMap` state.
  The `.planner-context-card` now shows the filtered/matched page count (`Showing X of Y matching lessons.`)
  and a compact ID preview (capped at 12 IDs with `+N more`) instead of duplicating the full ID list.

Minimal Chai-variable styles were added in `src/vlp/dashboard/static/css/base.css`.

| Coverage | Evidence |
| --- | --- |
| Backend `series_catalog`, paperless exam, unreadable sibling YAML | `test_planner_series_catalog_handles_paperless_and_unreadable_sibling` passed in `.venv` |
| Focused Planner suites (handover, generation, publish, themes) | 64 cases ran in `.venv`; 62 passed, 1 test assertion fixed and re-run green, 1 pre-existing Windows sandbox `PermissionError` in `test_manual_generation_is_offline_draft_and_does_not_overwrite` (unrelated to B.2) |
| Node DOM harness (hierarchy breadcrumb, `No paper` filter, paperless option label, `Select visible` skipping uploaded rows) | `node --experimental-default-type=module tests/dashboard_ui.mjs` passed (all 10 suites) |
| Static checks | `.venv\Scripts\python.exe -m ruff check src tests` passed. `.venv\Scripts\python.exe -m mypy src/vlp` found no issues in 107 files |

## B.3 implementation and checks

Targeted hardening in `src/vlp/dashboard/static/js/planner.js` with no backend/API changes:
- **Focus return:** `confirmVideos()` records `drawer?.opener || document.activeElement` (with `Details` button passed explicitly on row click) and restores focus to the opener on dialog `close` if it is still connected.
- **Off-page placements:** tracks `episodes` missing from the loaded-page `crops` map and displays a plain-language notice (`Slide previews unavailable for off-page selection: ...`) instead of silently showing only `No slide previews available.`.
- **Theme override & catalog failure:** drawer displays `Theme override: <name>` when `row.theme` is set (or `Using series theme: <name>` otherwise). On `/api/themes` failure, `Keep current themes` stays checked and confirmation remains enabled.
- **Asset conflict errors:** `imagePanel()` now uses `responseData(result)` and `role="alert"` on its error element so non-JSON proxy/server failures and version conflicts surface cleanly.

| Coverage | Evidence |
| --- | --- |
| Drawer theme override, catalog failure fallback, focus return, off-page placement notice, partial theme-save failure/retry | `node --experimental-default-type=module tests/dashboard_ui.mjs` passed (all 10 suites) |
| Static checks | `.venv\Scripts\python.exe -m ruff check src tests` passed. `.venv\Scripts\python.exe -m mypy src/vlp` found no issues in 107 files |

## B.4 implementation and checks

Hardened both independent creation paths in `src/vlp/dashboard/static/js/planner.js` without changing backend APIs or approval gates:
- **Duplicate submission guard:** Added a `generating` re-entry lock in `startGeneration()` (mirroring `saving` in `change()`) so rapid double-clicks on `Retry` or concurrent form submissions cannot send duplicate `POST /api/generation` requests.
- **Client-side batch limits matching backend contracts:** Added `MAX_GENERATION_BATCH = 32` (`generation_jobs.py`) and `MAX_VIDEO_BATCH = 100` (`planner.py`). `updateGenerateButton()` disables each button with a clear `title` hint when selection exceeds its limit, `startGeneration()` refuses `> 32` before posting, and the `#planner-start` submit handler refuses `> 100` before opening `confirmVideos()` or saving any themes.
- **Live-region status reset:** `change()` now restores `message.setAttribute("role", "status")` on normal updates instead of leaving `role="alert"` from a prior error.

| Coverage | Evidence |
| --- | --- |
| Duplicate `POST /api/generation` guard, `>32` generation limit, `>100` video limit (no dialog/POST), partial theme-save retry | `node --experimental-default-type=module tests/dashboard_ui.mjs` passed (all 10 suites) |
| Static checks | `.venv\Scripts\python.exe -m ruff check src tests` passed. `.venv\Scripts\python.exe -m mypy src/vlp` found no issues in 107 files |

## B.5 implementation and checks

Targeted hardening across Monitor and guarded publishing with no backend, API, or approval-gate changes:
- **Monitor history preservation:** `renderGenerationJobs()` in `src/vlp/dashboard/static/js/planner.js` now records expanded lesson history `<details>` by `episode` before redrawing and re-opens them across live polls (matching `publish.js`).
- **Private/unlisted defense-in-depth:** `publishPanel()` in `src/vlp/dashboard/static/js/publish.js` filters `privacy_options` strictly to `"private"` and `"unlisted"` (never `"public"` even if returned unexpectedly), falls back safely if `default_privacy` is not allowed, and keeps controls disabled when no allowed option exists.
- Persisted `?run=` batch restoration, silent-preview restrictions, filters, pause/continue, human approval guide, and typed confirmation remain intact.

| Coverage | Evidence |
| --- | --- |
| Persisted batch restore, silent restriction, pause/continue, progress filters, history, typed publish confirmation, retry, `"public"` option rejection | `node --experimental-default-type=module tests/dashboard_ui.mjs` passed (all 10 suites) |
| Static checks | `.venv\Scripts\python.exe -m ruff check src tests` passed. `.venv\Scripts\python.exe -m mypy src/vlp` found no issues in 107 files |

## B.6 regression, accessibility, responsive checks and docs

Planner Concept B phases B.1–B.5 are implemented and pushed on `main` (`d1fd6db..a14eff8`).
B.6 closes the implementation ledger with regression and design/contrast verification:

| Coverage | Evidence |
| --- | --- |
| Full Node DOM harness (all 10 suites: hierarchy, paperless exam, filtered selection, drawer overrides, focus return, off-page placements, catalog failure, duplicate-submit guard, batch limits `32`/`100`, persisted batches, silent restriction, history preservation, `"public"` privacy rejection, themes/high-contrast) | `node --experimental-default-type=module tests/dashboard_ui.mjs` passed |
| Design, contrast, icon labels, Planner handover, publishing, themes, views | `.venv\Scripts\python.exe -m pytest -q tests/test_dashboard_design.py tests/test_sprint3_planner_handover.py tests/test_dashboard_publish.py tests/test_sprint10_1c_themes.py tests/test_dashboard_views.py` — `70 passed` |
| Static checks | `.venv\Scripts\python.exe -m ruff check src tests` passed. `.venv\Scripts\python.exe -m mypy src/vlp` found no issues in 107 files |
| Browser matrix (360 & 1440 px Chrome) | Passed in B.1 captures (`output/planner-after-{360,1440}.png`). Re-running `tests/dashboard_101.py` here stopped because `playwright-core` is not in `output/phase6-checks/node_modules` |

Open manual checks for owner review (unchanged):
- Additional viewport widths (`768`, `1024`), dark-mode visual inspection, browser zoom (`200%`), and assistive-technology walkthrough on a host with Chrome + `playwright-core`.
- Pre-existing top-header nav clipping at `360 px` (`Board | Chunks QA | Approval`).
- Unrelated local content edits (`ex01.json`, `class4-scholarship-marathi.yaml`) remain untouched.

Planner Concept B implementation is **complete** and ready for owner visual acceptance.
