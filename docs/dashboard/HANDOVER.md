# Dashboard handover

## 28 Dec 2026 — shared editor diagnostics

The Slide Editor now consumes the existing deterministic educational validator through
`dashboard/sprint17_workflow.load_lesson_editor_payload()`. The `/api/v2/editor/lesson`
response includes `diagnostics.status`, blocking/review counts, messages, resolution guidance
and an optional affected `slide_id`; the UI renders a quality-diagnostics panel and can open a
targeted slide. This is additive and does not enable approval, signoff or upload.

Regression coverage checks second-slide navigation targets and corrected content on reload across
slides, wrapped chunks, beats and scenes. Both new and existing lesson files use the same read-only
diagnostic projection. No CLI, renderer, series-specific rule, approval or migration change was needed.
The packaged-default test now isolates project configuration from private templates.

Full suite in a tracked working-copy snapshot passed (2,714 passed, 25 skipped). Ruff, mypy, doctor,
JS syntax and a Node simulated-DOM click probe passed. Browser layout remains unverified.
The QA message prefix supplies optional navigation targets, so keep target tests aligned with wording.

[Planner Concept B (B.1–B.6)](../planner-redesign/PROGRESS.md) is **complete** and pushed to `main` (`d1fd6db..a14eff8`). 70 focused pytest cases, all 10 Node DOM suites, Ruff, and mypy (107 files) pass. Owner manual browser checks remain open for additional widths, dark mode, zoom and assistive technology. No API or approval changes.

## Batch History

Approved extension on local `main` after `64a1ee1`. See [usage](README.md#batch-history), [test playbook](TESTING.md#batch-history) and [progress](PROGRESS.md).

**Decision.** The jobs feed is limited to one series and 50 results. Use loopback-only `GET /api/batches` for complete history. Read SQLite with `mode=ro`, group by run and job status, release the connection, then resolve current metadata once per series. No migration, secondary store or worker changes. The shared run classifier prevents differences between the list and details. Reads use the existing local GET host check. Mutations retain origin, token, lock and worker checks.

**Implementation notes.** The endpoint validates page, size, search, status, exam, series, paper, from and to. Page numbers are zero-based. Date bounds apply to the IST start day. The shared list controls store the applied query separately from the remembered active ID. Request checks prevent late responses from replacing a newer page. Historical details reuse the live renderer without saving over Planner preferences. A review of an old run can include newer attempts, so history identifies other runs.

**Limits.** Each list request aggregates retained jobs and filters summaries in memory before slicing a page. The history endpoint never scans generated videos. Counts, voice and start are persisted. Current labels and media can change. No reliable historical theme, end time, elapsed duration or preflight exclusion list exists in these records. Review on a disposable project before any live retry.

## Dedicated Batch view

Owner authorized pushing the reviewed implementation on `main`. Start with [Planner and Batch](README.md#planner-and-batch) and the [test playbook](TESTING.md#dedicated-batch-view).

### Decisions and implementation notes

Keep Planner confirmation and theme/image editing intact. Use `#batch/<run_id>` and the existing navigation, settings, lesson history and preview helpers. Read the authoritative lesson list from `GET /api/batch?run=...`. The database enforces one episode per run and returns position order. Split the backend working group by status so queued rows are never counted as running. Other runs supply history only.

The live `POST /pause?run=...` route accepts a token and signals the worker even while its child slot is occupied. Planner mutations require an idle child, so use `POST /api/planner` with `action=continue` only for Resume. This keeps series ownership, changed-input checks, project lock and child exclusion on the server. No new API or worker. No production Stop, individual retry, approval or upload control was introduced.

### Known issues and next action

The snapshot exposes position and stage, without a retry deadline or stage percentage. Delayed retries may yield to eligible lessons. History is bounded and is not a per-step log. Episode previews refer to available media, without an archive per attempt. The existing optional Planner publishing feature remains outside Batch. Review the [verification ledger](PROGRESS.md) and try a synthetic run before deciding whether to accept the changes.

## Planner video confirmation

Click a lesson or Details for a single-lesson drawer. Quick view keeps inline expansion and the bulk controls available. The drawer moves the existing lesson controls into the dialog and restores them on close to preserve editor state. Make videos still uses the cross-page selection. Both views show up to three eligible placements from loaded pages and redraw them when a theme changes. A sample hook thumbnail is available even without crops.

Keep current themes skips writes. An explicit choice saves each selected lesson before the existing run_selected request. If a save fails, retry resumes at the failed lesson. Leaving after a partial save preserves earlier saves. Add PDF remains in the Resource Library, accessible via Open resource library.

The [verification ledger](PROGRESS.md) records 1,344 passing tests, six environment skips and the two Chrome widths. Regression coverage lives in tests/dashboard_ui.mjs and tests/dashboard_101.cjs. Next, check the dialog with the owner's preferred themes and confirm the selection before starting any real run.

Windows verification passed with `node --experimental-default-type=module tests/dashboard_ui.mjs` and `python tests/dashboard_101.py` using the local Playwright installation. Chrome loaded both placements and the theme thumbnails, kept Generate visible and preserved selection after Escape at 360 and 1440 px.

Default `pytest -q` reported four Windows path failures in combined-paper tests. On 2026-12-22 the full suite passed with a fresh short `--basetemp` under the user profile. Six tests skipped because Tesseract, symlink privileges or Pillow RAQM support were unavailable.

[Roadmap](../ROADMAP.md) · [Active task](../NEXT_TASK.md) · [Current ledger](../autopilot/sprint-10/PROGRESS.md)

## R-10.1E Dashboard stabilization

Keep the Planner page contract at 10, 25, 50 or 100 rows with selections keyed by episode. Build crop controls on expansion and request placement only on demand. Wrapping labels and images keeps Marathi warnings visible on phones. If a crop fails to load, show the source check and leave the assignment intact. Windows Chrome with 101 synthetic lessons at 360 and 1440 px passed page navigation, retained selection, Marathi warning, crop and placement checks. Node DOM harness passed. The browser fixture substitutes generated images for private material. Phone dimensions were emulated. Page size bounds the rendered list, while the server still scans series state. Next is [Sprint 10.3](../NEXT_TASK.md).

## Sprint 10.1D - audio generation and workspace import

Expand an empty Planner row to import one matching lesson JSON plus referenced PNGs through POST /api/workspace. Expand a runnable silent preview for Generate audio. Confirmation starts a single selected episode with Edge. The DOM harness covers cancellation, selected episode, request revision and MP4 rejection. Three focused tests and the dashboard UI harness passed. See [test evidence](../autopilot/TESTING.md#r-101d-audio-and-workspace-acceptance) and [limits](../autopilot/KNOWN_ISSUES.md#r-101d-workspace-limits). Full Windows pytest with a fresh short `--basetemp` passed 1,299 tests with six environment skips. Default temp paths exceeded Windows limits in the same four source catalog tests before and after the change. External speech was not exercised. Preserve local Marathi YAML changes. Next is [10.1E](../NEXT_TASK.md).

## Sprint 10.1A

Owner approved the Planner scope at main d59e0a6. Implementation ef3f119. See [S10-04](../autopilot/KNOWN_ISSUES.md#s10-04-windows-pdf-rejection-can-abort-the-connection). See [API](API_REFERENCE.md#planner-list-controls-r-101a), [UI boundaries](ARCHITECTURE.md#implemented-planner-list-behavior-101a) and [next task](../NEXT_TASK.md).

- Windows Python 3.13. pytest on test_dashboard.py, test_dashboard_design.py, test_dashboard_views.py, test_sprint3_planner_handover.py and test_sprint10_image_mapping.py passed 74 with 1 symlink skip. The sandbox initially denied the temporary fixture directory. The rerun used a unique disposable directory with access.
- Ruff check src tests passed. mypy src/vlp passed for 92 source files. Node 22.16.0 dashboard_ui.mjs passed with happy-dom 21.0.4. Three stale expected stage labels were aligned with existing UI text. Tests cover HTTP movement across pages and stale revisions, selection across remounts, series isolation, expansion, distinct alerts and editor protection.
- Headless Chrome 159.0.8154.108 passed on Windows with two synthetic 12-lesson series. Checked selection across pages, search and topic sorting, movement in both directions, reload, series isolation, keyboard expansion, editor protection and 390px width.
- Full local pytest reported 1,179 passed, 6 skipped and 1 failure. In tests/test_dashboard_sources.py:106 the client saw WinError 10053 before receiving the expected HTTP 400 for CON.pdf. All seven source tests passed together on retry, but the abort recurred on attempt 3 of 3 isolated reruns and attempt 10 of 10 against an independent archive of unchanged d59e0a6. No change to upload validation in this sprint. Remote CI pending. No live episode processing or publishing. Full snapshot work still scales with the series.

## Historical entries

2026-12-19 documentation review. See [audit](../autopilot/sprint-10/DOCUMENTATION_AUDIT.md) and [validation](../autopilot/sprint-10/VALIDATION.md). Browser placement checks remain open.

## Sprint 7 — lessons built from the textbook (branch sprint-7-textbook-lessons)

Goal: a lesson added from the textbook needs no typing. Select it, press Make videos, and the lesson is built from its chapter by fixed rules. No AI, no downloads, nothing made up.

- `src/vlp/textbook_lesson.py` finds the chapter (the pages stored by Sprint 6, else the contents page matched by title), reads its pages (repaired text layer; Tesseract `mar` only for damaged or empty pages), keeps the story or poem, the “नवीन शब्द शिकू या” word list and the book's own “विचार करा व सांगा” questions (read out, no answers), and drops titles, page numbers, teacher notes and exercises. It writes `templates/<lesson>.json` (reading and vocabulary records; never questions with answers, which still need an official key) and `templates/<lesson>.source.txt` (what it read). An existing template is never replaced (exclusive create). Digits are spelled as Marathi words (`src/vlp/marathi_numbers.py`). A chapter too long for one video is cut at a sentence and the row says so. A short poem is said a second time (“पुन्हा म्हणू या”).
- Steps shown on the lesson row (from `output/<series>/<lesson>/textbook.json`): Finding chapter in textbook → Reading pages → Template ready, or a plain reason: textbook not on this PC, chapter not found (with the topic), Marathi OCR isn't installed, pages unreadable. Each is a parked batch reason (`TEXTBOOK_*` codes in recovery/reasons), so Continue retries after the fix.
- Planner: a lesson with no lesson file and no template in a series whose textbook is on this PC shows **Ready (from textbook)** and can be started with Make videos. The batch script stage builds the template first. “How do you want to make the lesson?” offers **From textbook (automatic)** first when the series has a textbook (generation provider `textbook`, lesson only). Rows show “Textbook: Template ready — <chapter>, pages X–Y” and **View the text it read** (`GET /api/textbook-text`).
- Real book check (Class 4 Marathi, kept out of git): chapter 3 कौतुकाची थाप (pages 8–13) was read from the text layer in a few seconds (no OCR): 12 reading slides, the book's 3 discussion questions and 6 words. The batch with the real voice passed QA at 197 s (silent preview estimate 172 s, which is below 180 s; the real voice is slower). Chapter 2 (a 12-line poem) reaches 105 s even with the repeat and 15 words, so QA flags it as too short.

Windows: install Tesseract once with Marathi: `winget install UB-Mannheim.TesseractOCR`, and in the installer tick Marathi under “Additional language data” (or copy `mar.traineddata` into `C:\Program Files\Tesseract-OCR\tessdata`). `VLP_TESSERACT` can point at `tesseract.exe` if it is installed elsewhere. The Class 4 Marathi book does not need OCR, but other books may.

Validation: `tests/test_textbook_lesson.py` (synthetic books only) and the Sprint 7 block in `tests/dashboard_ui.mjs`.

## Sprint 6 — create a series and its lessons from the Planner (branch sprint-6-series-setup)

Goal: the first step on the Planner is clear: New series, tick chapters from the textbook, then Make videos. No files to edit and no AI.

- **Start here** at the top of the Planner, with three numbered steps and two buttons.
- **New series**: pick exam, class, paper and subject (read from `sources/*/exam.yaml`, `class.yaml`, `paper.yaml` and the subject folders) and the video language. The panel lists the textbooks the exam links for that subject (`book_sources`) with “✓ found on this PC” or “✗ not on this PC yet”. **Create series** writes `content/series/<exam>-<class>-<paper>-<subject>.yaml` with exclusive create (never overwrites). If a series for the same exam, class, paper and subject already exists, that one is selected instead. `src/vlp/dashboard/series_setup.py`, `POST /api/setup/series` (CSRF token like other POSTs), `GET /api/setup/catalog`.
- **Lessons from the textbook** (opens by itself after a new series): the linked textbook's contents page is read by fixed rules (`src/vlp/textbook.py`) and every chapter is listed with its pages, ticked unless it is already a lesson. **Add ticked lessons** adds episodes `lesson-01`… with `topic` = chapter title and `textbook: {ref, file, chapter, pages, pdf_pages}` (Sprint 7 uses the pages). Titles and pages are read again on the server; the browser only sends chapter refs. With a syllabus PDF or text in the series' `syllabus/` folder, chapters show “on the syllabus” / “not found in the syllabus” and syllabus topics with no chapter are listed. If the contents page can't be read the reason is shown and typed Add lesson still works. `GET /api/setup/chapters`, planner action `add_chapters`. Results are cached per PDF hash in `output/<series>/textbook-contents.json`.
- Balbharati text layers are broken for Marathi (doubled vowel signs, replacement glyphs). `repair_text` undoes those fixed patterns; pages that are still damaged or have no text are read with Tesseract (`mar`) when it is installed (`VLP_TESSERACT`, PATH or `C:\Program Files\Tesseract-OCR`). On the Class 4 Marathi book the contents page and all 20 chapters with page ranges are read from the repaired text layer in about 6 seconds, without OCR.
- **Add PDF** replaces “PDF sources (optional)”: only “What is this file?” (Textbook, Syllabus, Question paper, Answer key, Practice paper, Notes). Textbooks go straight into the shared `sources/boards/<board>/<class>/<medium>/<subject>/` folder the exam links (never a second copy); the rest go to the series' exam folder and are filed automatically. **Files this series uses** lists the linked textbooks and the exam-folder files (`GET /api/setup/files`). OCR settings and source-kind codes are gone from the page.

Validation: `tests/test_textbook.py`, `tests/test_series_setup.py` (synthetic PDFs from `tests/textbook_fixtures.py`; no real book in tests) and the Start here / Add PDF block in `tests/dashboard_ui.mjs`.

## Sprint 5 — upload approved videos from the Planner (branch sprint-5-approved-upload)

Goal: upload already-approved videos from the Planner in plain words, private or unlisted only, never automatically.

- The Planner panel is now **Upload approved videos**. Tick approved lessons, choose private or unlisted, check the list, then type the confirmation. Only the confirmed upload starts the worker. Nothing is uploaded when a lesson becomes ready for review or is approved.
- Uploading stays off unless the dashboard is started with `--enable-publish`. Public is refused by the preview, the confirmation and the worker.
- Plain status and next step: **Approved, not uploaded**, **Approved, upload not finished**, **Approved, needs a new video**, **Uploaded**. The Planner used to show an unchanged approved lesson as “Failed or action required”; it now compares the lesson with its approval.
- Terminal commands were removed from the upload panel, its messages and results, the review summary (“What to do next”) and the Health channel note.
- No approval or sign-off action was added. Approval stays with the person.

Validation: `tests/test_sprint5_approved_upload.py` (fake YouTube client only) and the Sprint 5 checks in `tests/dashboard_ui.mjs`.

## Sprint 4 — the remaining screen issues (branch sprint-4-simplify-screens)

Goal: track batches on the Planner, keep long lists short, and remove the last terminal steps from the screens.

- The batch page is on the Planner (`/ui/?series=KEY&run=ID#planner`), in the dashboard theme, with live tracking (5 s while working, 30 s otherwise), **Pause** and **Resume**. The old server-rendered "Video lesson queue" (`GET /?run=ID`) is removed; old links and legacy `POST /pause`, `/resume` redirect to the Planner. "Open batch", "Open workflow details" and recent batches link there. API: `GET /api/batch?run=ID`.
- One row per lesson, both in the batch view and in the Planner's progress list. Older attempts sit under **History**. Counts are shown above the list with filters (Working, Needs you, Ready for review, Failed, Done), so many lessons stay a short list instead of hundreds of cards.
- Resume (Continue) and Retry redo only lessons whose inputs changed since they stopped (`src/vlp/dashboard/inputs.py`). Inputs: lesson file, slide plan, template file, the subject's answer keys and the topic. Only content reasons count; network, quota and worker problems are always tried again, and paused lessons always continue. The worker takes `autopilot resume --redo a,b`.
- **Edit topic** on each Planner row changes only that topic in the series file (comments and layout kept). A written lesson keeps its own title.
- Source PDFs are never asked for: no "Needs sources" status, and the PDF section is folded away as "PDF sources (optional)".
- Preview ("Watch video") links appear only for videos that were actually rendered.
- Times on the Planner and Health are shown in IST (Asia/Kolkata); the dashboard's default `--timezone` is now Asia/Kolkata.
- The manual "brief" (`EP.brief.md`) is now a plain checklist instead of model instructions.
- "How to approve" is now **What to do next**: plain steps on the page (watch the video, check review notes, fix and make it again, then it is ready for your approval), with no terminal commands. Approval is not automatic and no approval or upload button was added.
- Not changed: approval, sign-off and upload (Sprint 5 and later). The publish panel stays off unless `--enable-publish`.

Validation: see the Sprint 4 commit message, `tests/test_sprint4_simplify_screens.py` and the Sprint 4 block in `tests/dashboard_ui.mjs`.

## Sprint 3 — finish a lesson on the Planner (branch sprint-3-planner-handover)

Goal: a non-technical user can finish a lesson without editing JSON or using the terminal. No AI lesson writing.

- Plain choices replace "Offline provider" / "Script action": **I'll write it myself** (manual draft) and **Build it from a template file**, with a one-line explanation of what each writes and what to do next. Slide-plan actions are only offered for the template choice.
- Every row shows one plain status and one next step (`derive_status` in `status.py`, used by the Planner and the Board). No codes, no `meta.status`, no `vlp` commands in row next steps.
- **Finish lesson** opens a form on the row: title, opening, explanation heading and points, practice question, two to four options, correct option, why, recap heading and points (`src/vlp/dashboard/lesson_form.py`). The person's own words are placed into the scaffold; nothing is generated. Saving part keeps the draft; saving every part removes the draft flag. Digits in spoken parts are warned. The form only opens drafts and lessons it saved before, and never approved/uploaded/imported ones.
- **Check lesson** shows empty parts of a draft or the lesson's validation problems in plain words (named by form part, e.g. "Opening: the spoken text has digits").
- Job cards show plain labels and the real reason; `/api/jobs` adds `retry_note` while the cause is unchanged, and **Retry** retries only lessons whose cause may be fixed ("Retry can't help yet" otherwise). While a retry runs, the row keeps "Trying again. Last time: …".
- An untouched manual draft that blocks a template build is explained on the row and in the generation reply; **Move draft aside** keeps a backup in `output/<series>/draft-backups/`. Edited or finished lessons are never moved or overwritten.
- lesson-01 case: QA passed but the older render has no voice record → "Needs a real-voice video" with the next step to make it again with the real voice (not "Failed or action required"). Approved lessons without a record still show as needing attention.
- **How to approve** on the Planner lists lessons that need sign-off or approval with the exact terminal commands. Approval stays human and terminal-only; nothing is approved automatically.
- The legacy `start` planner action no longer takes the first N available lessons; it needs the selected `episodes`, like "Make videos for selected lessons".
- Not changed: the separate `/?run=` page and one-row-per-lesson history (done in Sprint 4), upload (Sprint 5).
- Inputs still missing for class4-scholarship-marathi: template files, official answer keys and source content. They are not invented.

Validation: see the Sprint 3 commit message and `tests/test_sprint3_planner_handover.py`.

## Sprint 2 — automatic run from the Planner (branch sprint-2-automatic-run)

Goal: start finished lessons once from the Planner; LangGraph carries them to "Ready for your review".

- One button, **Make videos for selected lessons** (`action=run_selected`), replaces "batch size". It checks each selected lesson first (draft, missing lesson or template, template blockers, lesson validation like `vlp script`, already in a batch, approved/uploaded/imported, already QA-passed with a real voice) and starts only the ready ones, in Planner order. The others come back as `skipped[]` with one plain reason each; if none is ready the API returns 409 with the reasons.
- The voice defaults to the real voice (`edge`). Silent stays available and stays preview-only.
- LangGraph (`src/vlp/orchestrator`) already runs validate → review → render → QA → preview and stops at `ready_for_review`. New: in a real-voice run a silent or unrecorded render is rolled back to `reviewed` and rendered again, so the result can be approved.
- **Continue** (`action=continue`) resumes a parked or paused batch from the lesson row or the run card. It refuses, with the reason, while every waiting lesson is still a draft or missing. Rows show **Ready to continue** once a parked draft is finished. **Pause** (`action=pause`) is on the run card.
- Run cards on the Planner show each lesson's stage and status in plain words and refresh every 5 s while a run is moving (30 s otherwise).
- Planner refusals use `PlanError`, so the dashboard shows their message instead of the generic "Refresh the planner" text.
- Not changed: approval, sign-off and upload (only approved videos, private or unlisted, outside this sprint); the separate batch page; the generation form.

Validation: see the Sprint 2 commit message and `tests/test_sprint2_automatic_run.py`.

## Sprint 1 — pipeline blockers (branch sprint-1-pipeline-blockers)

Goal: one finished lesson can reach a preview, and one bad lesson does not stop a small batch.

- Drafts show **Needs content** (also when their batch job is parked as DRAFT), are not started by a new batch, and say what to do next.
- Generation results keep a plain message next to the code (`results[].message`). New codes: `TEMPLATE_MISSING`, `TEMPLATE_INVALID`, `KEY_MISSING`/`KEY_CONFLICT`, `SPEECH`. Logic: `src/vlp/dashboard/reasons.py`.
- Local template runs are checked first (template file, official answer keys, digits in a Marathi topic); the Planner row shows the same reason before any run.
- The template hook no longer speaks a leading topic number such as "2." (rule-based, on-screen title unchanged). Other digits are reported, never rewritten.
- Chapters on lessons started from the manual scaffold merge when less than 10 s apart, like template lessons. QA failures show the measured duration on the Planner and the batch page.
- Bulk generation skips lessons (or plans) that already exist, names them, and continues; if every selection exists the API returns 409 naming them.
- The Planner batch has a Voice choice: silent preview (default, never approvable) or real voice (`edge`, needs internet). Nothing is uploaded; sign-off, approval and upload are unchanged.
- Workflow results without a code no longer show `UNKNOWN`.

Validation: see the Sprint 1 commit message and `tests/test_sprint1_blockers.py`.

## Phase 9 Part 3 — 9E guarded publishing complete; local branch only

Branch `feature/vlp-studio-phase9e` (from `feature/vlp-studio-phase9`) adds opt-in dashboard publishing. New: `src/vlp/dashboard/publish.py` (eligibility, confirmations, job store, audit), `src/vlp/dashboard/publish_worker.py` (child uploader), `static/js/publish.js` (panel), `tests/test_dashboard_publish.py`; `--enable-publish` in `cli.py`; `build_client(..., interactive=False)` in `upload.py`. Routes: `GET /api/publish/status`, `POST /api/publish/preview|start|retry` (see [API_REFERENCE.md](API_REFERENCE.md)). Nothing was uploaded, approved or signed off; no network, OAuth or Edge TTS was used.

Validation: pytest 890 passed, 1 skipped (four chunks); Ruff, mypy (81 files), `node --check`, `node tests/dashboard_ui.mjs` and `git diff --check` passed. The DOM harness needs happy-dom under `output/phase6-checks/node_modules`.

Owner next steps: (1) open the Planner without the flag and confirm the disabled panel; (2) restart with `--enable-publish`, check the panel at 390 px and desktop in the three themes; (3) after `vlp auth` and approving one real video in a terminal, upload it **unlisted** from the dashboard, then check YouTube Studio and `output/dashboard-publish-audit.jsonl`; (4) restart without the flag.

## Phase 9 Part 2 — 9A–9D implementation complete; push pending

9C adds asynchronous, durable lesson generation using only offline `manual`/`template` providers. The worker rechecks series membership, frozen state and output conflicts under the project lock. It preserves plans and existing lessons, records per-episode draft/plan/failure outcomes and supports manual retries. The Planner lists generation and existing workflow jobs from durable storage.

9D adds render TTS provenance to chunk/render keys, the chunks manifest, stitched metadata, the metadata bundle hash and episode state. Silent renders are explicitly preview-only; approval and actual upload fail closed for preview-only or missing provenance. The read-only human-review panel blocks signoff guidance for those renders. Planner progress refresh is 30 seconds while visible, pauses while hidden and backs off exponentially to five minutes after errors.

No publishing, signoff, approval, figure verification or upload action was added or run. The existing Planner workflow is the only dashboard render path and it uses silent TTS, so its outputs cannot be approved or uploaded.

Validation:

- Focused dashboard, source, generation, media-view, upload, review and offline smoke-render tests passed.
- `python -m ruff check src tests`: passed.
- `PYTHONPATH=src python -m mypy src/vlp`: passed, 79 source files.
- JS syntax and `node tests/dashboard_ui.mjs`: passed generation submission, workflow status, 30-second polling, hidden-tab pause, 60-second retry backoff and recovery.
- `git diff --check`: passed.
- `PYTHONPATH=src python -m pytest -q -ra`: the `tests/test_visuals.py::test_generator` expectation failure noted at the time was fixed in e597318; other tests passed or were environment-skipped (13 skips for Tesseract, Windows symlinks, optional LangGraph checkpoint and Pillow RAQM).

Push the completed Phase 9 Part 2 changes to `feature/vlp-studio-phase9` as previously requested, preserving the unrelated baseline failure and stopping before 9E publishing.

## Phase 9 Part 2 — 9A–9B complete

The Planner now accepts streamed PDFs for an existing series, records them in `output/dashboard-sources.sqlite`, and stages them under `sources/inbox/dashboard/`. Source processing runs in a child process using the existing ingest/index implementation and project lock. The source mapping is stored with each job so a changed series configuration fails closed. Duplicate uploads are serialized safely; existing files are never overwritten. Optional OCR requires local Tesseract and is off by default. GET source listing does not create the database or re-extract text. Only source/intake controls were added; no approval, signoff, real figure verification, or publishing action exists.

Validation:

- `PYTHONPATH=src python -m pytest -q -ra tests/test_dashboard_sources.py tests/test_dashboard.py tests/test_dashboard_media.py tests/test_dashboard_views.py`: 29 passed, 3 skipped (Windows symlinks unavailable twice; optional LangGraph checkpoint dependency unavailable).
- `python -m ruff check src/vlp/dashboard tests/test_dashboard_sources.py`: passed.
- `PYTHONPATH=src python -m mypy src/vlp/dashboard`: passed, 9 source files.
- `node --check src/vlp/dashboard/static/js/planner.js` and `node tests/dashboard_ui.mjs`: passed.
- `git diff --check`: passed.

9B adds Bulk and Single topic entry, editable episode-ID previews and unique-ID validation, a 96 KiB cap for multilingual Planner topic requests, and a pure status mapper that adds derived status/source-readiness/next-action fields without replacing existing snapshot fields. Missing sources do not block episodes that already have lessons.

Validation:

- `PYTHONPATH=src python -m pytest -q -ra tests/test_dashboard_sources.py tests/test_dashboard.py tests/test_dashboard_media.py tests/test_dashboard_views.py tests/test_dashboard_design.py`: 33 passed, 3 skipped (same environment-dependent skips listed above).
- Ruff, dashboard mypy (10 source files), JS syntax, DOM harness, and `git diff --check`: passed.

Next: start 9C (lesson generation), preserving existing read-only and human-only boundaries. Stop after 9D; 9E publishing is not authorized by this implementation task.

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

## 27 December 2026 — Wider evidence reveal & structured evidence drafts

Lesson Prep, shared renderer and QA now use a single adaptive evidence placement calculation; long measured PDF lines reveal across the answer panel without changing stored figure directives or human verification. Existing readable side panels are retained. Verified with `ffmpeg 6.1.1`, fixed the 26pt `why_steps` wrong-option label `fit()` height (`30` → `40` px) caught in rendered frame inspection, and pushed to `main` (`dc92086`).

Structured evidence drafting is now wired end-to-end (`src/vlp/evidence_drafter.py`, `prep_workspace.draft_evidence_for_objective`, `POST /api/v2/prep/evidence-draft`, `exam_lesson.py` provenance carry-through, and Lesson Prep UI in `prep.js`/`base.css` with `#prep-evidence-draft`, `.prep-evidence-box`, and editable `mcqs[n].evidence_quote`). Direct location questions run local matching first; inference and negative questions can request excerpt-only drafts from local Ollama or consent-gated Gemini/Groq, cached by source revision and strictly validated against candidate line IDs and allowlisted visual types. All drafts stay `NEEDS_REVIEW`. Remaining (external/gated): local owner-side Q15 preview with the gitignored official PDF and Marathi voice, and D6-gated HyperFrames evaluation.


## Dashboard loading P0 ? 29 Dec 2026

Owner requested P0 phases 1?3. Planner reuses curriculum, directory listings and PDF page text
within a single Plan. Episode-specific evidence, matching and missing sections stay separate.
The Dashboard cache times hits/misses at debug level. Planner, Studio, Prep catalog and Board
check a project-wide file metadata fingerprint and skip publication after concurrent changes.
Manual Refresh bypasses the cache. A 60-second TTL bounds stale data for changes outside the
tracked roots, nested render scratch files, or edits preserving both timestamp and size.
The fingerprint cost scales with the number of files. It is deliberately conservative across series.

The three screens call /api/episode-index concurrently with full requests. Only Board uses
recorded state and the cached snapshot query. The other previews contain registered topics,
which may include series later filtered out of Studio. The full view owns readiness and actions.
An untouched picker preserves existing preferences. A detached placeholder ignores late responses.

Lifecycle coverage covers new lessons and existing recorded videos, configured series,
and shared Planner, Studio, Prep and Board readers. Approval and Chunks retain fresh snapshots.
No writes to lessons, reviewed revisions, video assets or gates are introduced. Rendering,
narration and educational schema changes are inapplicable to this display-only work.

Local backend sample, seconds, with source discovery excluded. Preview 0.015 for 73 topics,
0.007 for 17 recorded episodes. Cold/warm Planner 1.264/0.103, Studio 1.755/0.261,
Board 0.232/0.064. Earlier cold observations were 3.97, 1.55 and 0.64 respectively.
Studio cold latency remains a follow-up. These measurements exclude browser paint and are
sensitive to concurrent Windows test activity.

Ruff and mypy passed (170 files). Twelve focused Python checks passed including cache,
HTTP, syllabus status and views. Both Node dashboard_ui.mjs runs (full and --loading-only)
passed using the existing optional happy-dom harness. Updated its default route, numeric shortcuts
and selection expectation to match current navigation and the no-selection generation guard.
The sandbox denied pytest temporary locks. Stopped the duplicate baseline and ran post-change
pytest with normal temporary directory permissions. See output/p0-post.log for full results.


### Verification follow-up, 30 Dec 2026

The full run completed with 12 failures before follow-up edits. The original production PDF
reader call shape was restored. Missing-evidence tests now isolate templates, PDFs and keys,
and the Planner speed fixture exercises cold PDF hashing before timing both warmed series.
The 26-test focused rerun passed including nine previously failing cases. The Windows
review-history artifact test passed separately with a shorter temporary root.
Two unresolved checks remain. The installed Tesseract returns text in the scanned PDF test
that expects unavailable OCR. The real-paper integration expects page 3 for objective 2.2,
but inventory reports MISSING for the local previous paper. Keep the assertion and human
evidence gates intact. No complete suite rerun after the fixes. The full log is retained locally,
and both large test scratch directories were cleaned. No live browser paint timings were taken.


### Release verification ? 30 Dec 2026

The final run supersedes the earlier open failures. Removing Unicode shaping joiners from
candidate search copies made the previous-paper match on page 3 visible again without changing
source text or approving evidence. The no-OCR test now simulates unavailable local OCR.
The full suite passed with a short temporary path, 2,768 passed, 23 skipped, one fitz
deprecation warning in 43m30s. Ruff, mypy, git diff --check and both Dashboard UI harness
runs passed. Use a short Windows test root to accommodate nested history filenames.
The two pre-existing series YAML edits were present locally during verification and excluded
from the release. The requested next step is P1 read-request cancellation, timeout and retry
behavior. Keep production writes and human review actions out of automatic retries.


### P1 screen recovery ? 30 Dec 2026

Owner selected option C. The initial Planner, Studio and Board reads share a navigation
lifetime. Each detail attempt has 30 seconds including response decoding. Network errors,
timeouts, malformed success responses, 408 and 5xx responses trigger one automatic retry
after one second. Subsequent failures show a manual Retry button. The available preview
and picker remain while waiting. Other client errors retain the existing validation path.

Leaving or refreshing the view aborts pending browser reads and cancels retry waits.
A server handler that has already started may finish independently. Preview failures
remain non-blocking. No production writes, generation jobs, upgrades, approvals, media
operations or background polling use this retry policy. The same screen logic covers
all series and recorded videos. No changes to lesson content or rendering are involved.

Both dashboard_ui.mjs runs passed (full and --loading-only). The offline DOM harness
covers 1,200 rows, selected series retention, delayed previews, navigation cancellation,
503 recovery, timeout during response decoding, manual recovery and validation errors.
No live browser timing claim. Ruff, mypy (170 files), git diff --check and one P1
post-change suite passed. The local output/p1-screen-check.log records 2,768 passed,
23 skipped and one fitz deprecation warning in 36m19s. Future performance checks should
measure cold and warm loads across increasing series, lesson and source counts.


### P1 Dashboard scalability ? 30 Dec 2026

The owner selected request-local series reuse and selected-video QA. Studio and Prep share
one series object per cold catalog request. A cached Prep payload contains no live objects.
If Studio misses but Prep hits, Studio loads each series once without reopening the manifest.
Prep indexes recorded states once per series. Both catalog and Planner resolve lesson paths
from the configured entry, including custom lesson paths. Planner skips extracted text
path checks when there is no textbook status card to display.

Studio topics report qa_pending for rendered videos and keep qa_passed false until
the selected video returns recorded from /api/qa. The first selected video is checked
automatically. Navigation, changed selections and stale responses cannot mark another
video as passed. Other rows keep their render status without a QA badge. The existing
topic and publish endpoints still check authoritative QA. No rendering, upload, source
or approval workflow changed. New and imported episodes use the same readers.

Run python -m pytest -s tests/test_dashboard_scale.py for repeatable synthetic measurements.
The timing matrix uses a single configured series, planned state records, plain note files,
and no discovery, OCR, real media or browser paint. Cold means the first view load after
clearing Dashboard payload caches. Warm is the median of three subsequent reads.
Tests enforce counts, cache reuse and state integrity rather than machine-specific times.

| Episodes | Notes | Planner cold ms | Studio cold ms | Board cold ms | Preview cold ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 10 | 25 | 27 | 34 | 1 |
| 100 | 100 | 40 | 51 | 45 | 1 |
| 100 | 1,000 | 131 | 101 | 73 | 2 |
| 500 | 1,000 | 321 | 376 | 170 | 4 |
| 1,000 | 1,000 | 609 | 672 | 318 | 6 |

At 1,000 episodes the previous cold sample was Planner 1,447 ms, Studio 6,663 ms,
Board 236 ms. Board timings varied and its implementation was unchanged.
Warm medians were Planner 20.3 ms, Studio 11.0 ms, Board 14.5 ms.
The baseline profile attributed 18.8 of 22.7 instrumented Studio seconds to per-topic QA.
The new regression checks one series load, one manifest read and zero eager QA reads.
A second fixture covers colliding IDs across two series, a custom lesson and an imported video.
The offline UI harness covers delayed, stale and recorded QA, changing topics and drafts.
Limits include filesystem-dependent timings and full-list rendering on the client.

Verification on 30 Dec 2026 passed Ruff, mypy (170 files), both Dashboard DOM harness
runs and the full pytest suite. The local output/p1-scale-check.log reports 2,774 passed,
23 skipped and one fitz deprecation warning. The two local series YAML edits were present
during the run and remain outside the Dashboard changes. No human gates were exercised.
