# Dashboard progress

## Batch History · 2026-12-22

Local extension of `64a1ee1`. [Handover](HANDOVER.md#batch-history) and [verification steps](TESTING.md#batch-history).

- Added the validated read-only history index, shared run status rules, Active Batch and Batch History navigation, search, filters, pagination and saved list context. Historical controls use the same worker and require confirmation before Resume.
- The targeted restart test passed with 27 runs across two server instances. Covered missing database, newest-first ordering, filter validation, counts, pagination, missing media and unchanged worker jobs.
- Node DOM suite passed, including history selection isolation, date filters, previews, completed-run polling and Resume cancellation. Headless Chrome passed with an 11-run disposable database and the real history endpoint at 360 and 1440 px. Verified page-two refresh and return to the active run. The active layout was also exercised at 768 px. Browser navigation canceled some pending image transfers in the local server log.
- Full pytest with a short temporary path before the extension had 1,343 passed, six skipped and two failed. The extended suite had 1,344 passed, six skipped and the same two failures. Both are existing `tests/test_render_looks.py` assertions expecting `chai_hybrid` when the committed lesson selects `whiteboard`. Ruff passed. Mypy passed on 108 files.
- Next review the historical metadata limits and recovery wording with the owner. No live worker, real retry, approval or upload was used for this feature.

## Dedicated Batch view · 2026-12-22

Implemented locally on `main` at baseline `31ffb85`. [Handover](HANDOVER.md#dedicated-batch-view) records the control decisions and remaining limitations. Owner authorized push after review.

- Editable installation succeeded with isolated build dependencies. Ruff passed and mypy found no issues in 107 files.
- Focused pytest with `-k "dashboard or planner"` and a short disposable base directory passed 116 tests, skipped 2 symlink checks and deselected 1,233.
- Node DOM harness passed. Covered start success, rejection and invalid response, direct and remembered routes, empty and unavailable runs, counts, queue order, preview, history, controls, worker conflict, duplicate suppression, transient errors, stale responses, cleanup and terminal snapshots.
- Headless Chrome passed with synthetic production responses. Confirmed selection across pages, themes, placement previews, hash navigation, reload, Back to Planner, voice persistence and Batch width checks at 360, 768 and 1440 px. The local server logged canceled image transfers on navigation. Browser assertions passed.
- Full pytest in the sandbox encountered temporary-directory permission errors. The normal Windows path produced six failures. With the recommended short base directory, four path-sensitive failures cleared. Of 1,351 collected tests, 1,343 passed, six skipped and two failed. Both failures in `tests/test_render_looks.py` (lines 211 and 287) expect `chai_hybrid` despite the existing `whiteboard` override in `content/lessons/example/ex01.json` at HEAD. Left the fixture and rendering tests unchanged.
- Next review the [manual checks](TESTING.md#dedicated-batch-view) and reconcile the example theme expectations separately. No live production, human approval or upload exercised.

[Planner Concept B (B.1–B.6)](../planner-redesign/PROGRESS.md) is **complete** and pushed to `main` (`d1fd6db..a14eff8`). 70 focused pytest cases, all 10 Node DOM suites, Ruff, and mypy (107 files) pass. Owner manual browser checks remain open for additional widths, dark mode, zoom and assistive technology. No API or approval changes.

[Roadmap](../ROADMAP.md) · [Active task](../NEXT_TASK.md) · [Current ledger](../autopilot/sprint-10/PROGRESS.md)

## Planner drawer and study themes · 2026-12-22

Single-lesson and bulk confirmation share live placement previews. Added Forest Study, Clear Sky, Lilac Notes and Exam Focus. All 28 sample scenes rendered with no missing glyphs or overflow. Visually checked bilingual hook and steps samples, including the translucent circled answer.

The editable install succeeded. Ruff passed and mypy reported no issues in 107 files. Pytest passed 1,344 tests with six environment skips (Tesseract, symlinks, RAQM). Use a fresh short pytest base directory on Windows. The default temporary path produced four source promotion failures before this change. The offline DOM harness and synthetic 101-lesson Chrome checks passed at 360 and 1440 px. The browser fixture substitutes synthetic images. Real crop rendering and draft immutability are covered separately by the image mapping tests.

Next, inspect a draft with several eligible placements in the owner's preferred theme. No real generation or upload was started.

Historical checklist follows. Use the current ledger for expanded scope.

## Phase 9 Part 3 — 9E guarded publishing

9E is complete on `feature/vlp-studio-phase9e` (not pushed or merged). Publishing is off unless the server starts with `vlp autopilot dashboard --enable-publish`; while off every `/api/publish/*` route returns 403 and the Planner panel is disabled with instructions. A shared, read-only eligibility function (`dashboard/publish.py`) requires terminal approval, matching lesson, video and bundle hashes via `require_uploadable`, a publishable (non-silent) voice, valid metadata, no prior or unfinished upload and remaining quota. Preview is a dry run that returns a single-use, 5-minute confirmation bound to exact episodes, hashes, privacy and channel; start needs the typed `UPLOAD N VIDEOS` phrase. Uploads run in a child (`dashboard/publish_worker.py`) under the project lock and the one child slot, through `Pipeline.upload`, never interactively signing in. Private or unlisted only; retry offers failed or interrupted episodes only; every request and outcome is appended to `output/dashboard-publish-audit.jsonl`.

Validation: full pytest in four chunks 890 passed, 1 skipped (+27 new tests in `tests/test_dashboard_publish.py`, all with a mocked YouTube client); Ruff and mypy (81 source files) clean; `node --check` on all dashboard JS; DOM harness passed including the new publish panel checks; `git diff --check` clean. Not done: real browser check of the panel at 390 px and desktop in the three themes, and a real one-video unlisted upload by the owner.

## Phase 9 Part 2 — 9C generation and 9D render/review/QA progress

9C and 9D are complete. Planner generation runs in a child process with local offline `manual` or `template` providers, durable per-episode results, existing-lesson protection, plan-only/use-plan semantics, shared project locking and visible partial failures. The Planner also reads persisted workflow stage results from the existing workflow database for review, silent render and QA runs.

Render manifests, stitched video metadata and episode state now record resolved TTS provider provenance. Provider identity contributes to render/chunk keys and metadata bundle hashes. Silent renders are explicitly preview-only; missing or silent provenance fails closed at approval and actual upload, and the human-review summary blocks signoff guidance for them. The Planner polls every 30 seconds while visible, pauses while hidden, and backs off up to five minutes after errors.

Focused dashboard/generation/source/views/upload/review/render tests passed; the smoke render confirmed silent provenance and approval refusal. Full repository validation passed; the earlier `tests/test_visuals.py::test_generator` expectation failure was fixed in e597318. Full Ruff, mypy (79 source files), JavaScript syntax, DOM harness and `git diff --check` passed. No publishing, signoff, approval, figure verification or upload action was implemented or run. See [Phase 9](phases/PHASE_9_STUDIO.md), [API reference](API_REFERENCE.md) and [handover](HANDOVER.md).

## Phase 9 Part 2 — 9A PDF source management

9A is complete. The Planner supports bounded per-file PDF upload, source listing, processing/indexing through the existing ingest code, and retrying failed jobs. Staging and job records are project-local; uploads enforce loopback Host/Origin/token checks, PDF/name/path validation, duplicate handling, and safe source-mapping consistency. OCR is opt-in and local. The UI provides drag/drop, progress, source-kind selection, rights reminders, and processing actions. No human-only approval, figure-verification, or publishing controls were added.

The focused source/dashboard suite passed 29 tests with 3 environment-dependent skips (two Windows symlink checks and one optional LangGraph checkpoint check). Ruff, dashboard mypy, JavaScript syntax, DOM harness, and `git diff --check` passed. See [Phase 9](phases/PHASE_9_STUDIO.md) and [handover](HANDOVER.md).

## Phase 9 Part 2 — 9B modes, topics, and derived status

9B is complete. The Planner now supports Bulk and Single entry, topic-per-line input, editable case-insensitively unique ID previews, and a 96 KiB bounded topic API for multilingual requests. The server validates exact topic counts, unique IDs across series and persisted state, and safely appends records to YAML. The shared pure status mapper adds `display_status`, `source_readiness`, and `next_action` to Planner and Board data without replacing existing state fields. Existing lessons remain actionable when sources are missing.

The focused source/dashboard/design run passed 33 tests with 3 environment-dependent skips. Ruff, dashboard mypy, JavaScript syntax, DOM harness, and `git diff --check` passed. Next: implement 9C lesson generation. See [Phase 9](phases/PHASE_9_STUDIO.md) and [handover](HANDOVER.md).

## Planner SPA integration follow-up

The planner now lives in the dashboard navigation and uses the shared theme and layout. The no-run root opens
the SPA; `/plan` redirects to its Planner view. A bounded JSON snapshot and same-origin mutation API preserve
the existing revision, token, Host/Origin, project-lock and silent-worker safeguards. UI content is built with
text nodes, and legacy planner POSTs remain supported. The dashboard HTTP tests and DOM harness cover redirects,
CSRF/origin denial, add/start behavior and markup-like topics. No human approval, verification or upload action
was added. Live browser accessibility and 200% zoom checks remain outstanding.

## Dashboard Phase 8 audit (2026-12-14)

8A boundary tests, 8C full regression and 8D synthetic offline rehearsal passed. The rehearsal stops at human
review. Browser checks covered three theme palettes and all five views at 390 and 640 CSS px; no horizontal
page overflow, and Tab reached the skip link. This is not a screen-reader or 200% zoom audit.

Scale measurements: Board filtering/sorting of 1,200 / 10,000 / 50,000 rows took 23 / 34 / 141 ms with
approx. 3 / 5 / 14 MiB RSS deltas. A synthetic 1,200-episode server snapshot took 2.08 s and 5.53 MiB
tracemalloc peak; the workflow snapshot took 45 ms over a 404 KiB SQLite DB. This showed that frequent
background snapshots are expensive, so opt-in notification polling now runs every 30 s, backs off to 5 min,
and pauses while the tab is hidden. A synthetic 128 MiB media stream completed in 4.14 s with 0.51 MiB process
RSS peak delta while a concurrent health request returned 200. Against the 2.08 s snapshot fixture, old
unconditional 5-second polling used an estimated 29.4% of wall time; new opt-in 30-second polling is 6.5%
when enabled and visible (about 4.5x lower). Media code was unchanged, so no media before/after comparison applies.

The browser notification poll is opt-in and deduplicates persisted review-count keys. The UI reads views on
navigation/refresh; it does not display live worker stages. Phase 7 live-status UI, diagnostics-log UI, and
completion/failure/quota notifications remain incomplete. Phase 6A theme and keyboard acceptance and Phase 6E
screen-reader/enlarged-zoom checks also remain open.

## Dashboard 6A started (2026-12-14)

Phase 5 was fast-forwarded to main at 4b1e7a9. Phase 6A adds SVG navigation and refresh icons, focus indicators, badge contrast, loading feedback and retry controls. Dashboard suite gave 21 passed and 2 Windows symlink skips. Ruff, palette tests and simulated theme, player and retry checks passed. Next visually compare the four modes and keyboard focus in Chrome before accepting 6A.

## Dashboard 5C through 5F (2026-12-14)

Integrated real chunk inspection, quota, local diagnostics and episode details. Dashboard tests gave 19 passed and 2 symlink skips. The full run gave 827 passed, 5 skips and one Windows path failure. The failing scaffold test passed in a short temporary directory. Ruff, mypy and wheel checks passed. Next start 6A. Browser playback and fullscreen acceptance for 5A remain open.

## Dashboard 5B (2026-12-14)

Phase 5B adds recorded checks, warnings, layout findings and open human review items. Dashboard and media tests gave 15 passes and 2 Windows symlink skips. Ruff, dashboard mypy, JS syntax and simulated UI checks passed.

## Dashboard 5A (2026-12-14)

Phase 5A is implemented pending browser and symlink acceptance. Dashboard, media and workflow regression run gave 29 passed and 2 Windows symlink skips. The subsequent media run including FFmpeg seek and audio/video decoding gave 5 passed and 1 symlink skip. Ruff, dashboard mypy, Node syntax and simulated selection, switching, timing, errors and cleanup passed. Next verify playback, seeking, fullscreen, keyboard and narrow layouts in a browser and rerun the symlink checks on a capable host.

Phases 1–4 are integrated locally. Phase 4 added read-only Health. Full visual acceptance remains open. Track dashboard work independently of Autopilot. Check a box only after all acceptance checks pass.

## [Phase 5 — Real production data](phases/PHASE_5_INTEGRATION.md)

- [ ] 5A Video preview
- [x] 5B QA results
- [x] 5C Chunks QA
- [x] 5D Quota and uploads
- [x] 5E Diagnostics
- [x] 5F Episode details

## [Phase 6 — Professional interface](phases/PHASE_6_UI_UX.md)

- [ ] 6A Components
- [x] 6B Board productivity
- [x] 6C Navigation
- [x] 6D Review workspace
- [ ] 6E Accessibility

## [Phase 7 — Workflow operations](phases/PHASE_7_OPERATIONS.md)

- [ ] 7A Live monitoring
- [x] 7B Planner integration
- [x] 7C Job management
- [ ] 7D Diagnostics log
- [ ] 7E Notifications
- [x] 7F Human review

## [Phase 8 — Release readiness](phases/PHASE_8_PRODUCTION.md)

- [x] 8A Boundary regression
- [x] 8B Scale
- [x] 8C Regression matrix
- [x] 8D End-to-end rehearsal
- [ ] 8E Release documentation
