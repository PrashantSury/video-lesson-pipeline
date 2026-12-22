# Local HTTP contracts

Use URLs relative to the displayed loopback origin. HTML and JSON are uncached. Inspect HTTP status before decoding. Treat unknown fields as optional. Never use GET for production mutations.

| Method and path | Result |
|---|---|
| GET /api/lesson-image?series=S&episode=E&crop=C&placement=1&theme=T | The optional registered theme affects this preview only. Omit it for normal theme resolution. |
| GET /api/themes | Lightweight catalog for the picker. The Planner snapshot includes the optional series_theme for labeling. |
| GET / and GET /ui/ | With no run selected, / redirects to the dashboard shell. The Planner is a SPA view. /ui redirects to /ui/. CSS and modules use explicit paths under /ui/ |
| GET /api/snapshot | Object with episodes and skipped_series count. Rows retain series, id, topic, language, state, open_review, hash and nullable drift, and add display_status, source_readiness, next_action and preview_only |
| GET /api/health | Array of name, status and note strings. OAuth is unchecked. Worker reports lease observations |
| GET /api/jobs?series=KEY | Generation and batch job cards. Sprint 3: generation jobs use the public shape; failed results always carry a plain `message` and, when the cause is still there (missing template file, answer key, digits in the topic), a `retry_note` saying a retry cannot help yet |
| GET /api/planner?series=KEY | Read-only queue snapshot: selected series, valid series options, revision, episode-ID prefix/previews and reserved IDs, source readiness, available/total counts, ordered rows and recent run IDs |
| GET /plan?series=KEY | Redirects to /ui/?series=KEY#planner for compatibility |
| GET /?run=ID | Sprint 4: the old server-rendered batch page is gone. Redirects (303) to the Planner, `/ui/?series=KEY&run=ID#planner` (series omitted for an unknown batch), so old links keep working |
| GET /status.json?run=ID | Batch status JSON |
| GET /api/batch?run=ID | Sprint 4, read-only live tracking for the Planner's batch view: `run_id`, `series`, `status`, `paused`, `voice`, `preview_only`, `created_utc`/`updated_utc` (ISO, Z; the page shows IST), `counts` {total, working, paused, needs_you, failed, ready, unchanged}, `can_pause`, `can_resume`, `active` and one `lessons[]` row per lesson (episode, topic, stage, status, group, attempt, worker_stale, message, updated_utc, `preview` only when a video was really rendered, `left_waiting` when Resume would leave it waiting because nothing changed, `history[]` with up to 5 older attempts from other batches). 404 JSON for an unknown batch, 400 for an invalid ID |
| GET /preview/EP/ASSET?run=ID | Existing batch-bound thumbnail, contact sheet or review summary |
| POST /api/planner | Same-origin URL-encoded form with token, series, revision and action (single/bulk topic add, up, down or start). Bulk topics are one per line, up to 32 entries; IDs are editable previews and validated for uniqueness. This endpoint is bounded to 96 KiB for multilingual topic lines. Queue changes return a fresh plan; starts return a run ID. Conflicts require a fresh snapshot. Sprint 2 adds `run_selected` (JSON `episodes`, `voice` `edge` by default or `silent`): checks each lesson, starts only the ready ones and returns `run_id`, `action` and `skipped` (episode and plain reason); `continue` and `pause` take a `run` of this series. Plain refusals return 409 with `error`. Planner rows add `continue_run` and `can_run`. Sprint 3: `start` also needs JSON `episodes` and starts only those rows (no more first-N); `check_lesson` (`episode`) returns `result` {`ok`, `problems`, `notes`} in plain words; `save_lesson` (`episode`, JSON `lesson` with title, hook, heading, points, question, options, answer, why, recap_heading, recap_points) returns `result` {`finished`, `missing`, `warnings`, `message`} and removes the draft flag only when every part is filled in; `move_draft` (`episode`) moves an untouched manual draft to `output/<series>/draft-backups/` and refuses edited or finished lessons. Rows add `form` (current form text, or null) and `can_move_draft` |
| POST /plan | Legacy planner form compatibility with the same token, origin and revision checks. Queue edits redirect to the Planner; starts redirect to the existing batch monitor |
| POST /pause, /resume | Same-origin form posts with token and run. Success redirects to the batch on the Planner. Sprint 4: /resume, like Continue, redoes only lessons whose inputs changed (`autopilot resume --redo`) |

Sprint 4 Planner changes: `pause` and `continue` no longer need the current revision (they are checked against the batch's series), so live tracking never has to refresh first. `continue` returns `skipped` for lessons left waiting because nothing changed since they stopped; the worker is started with `--redo` listing only the lessons that changed (paused lessons always continue). `run_selected` refuses a lesson whose last batch stopped for a content reason (draft, answer key, digits, QA, template…) when nothing it reads changed since (lesson file, slide plan, template file, answer keys, topic). `edit_topic` (`episode`, `topic`, 1–200 printable characters, whitespace collapsed) changes only that topic in the series YAML and records the time in `output/<series>/topic-edits.json`; refused for approved, uploaded, imported or running lessons. Rows add `can_edit_topic` and `preview`. Source PDFs never decide a row's status. Failed generation results get a `retry_note` when nothing changed since they failed.

The Planner token is injected into the uncached dashboard shell. All planner mutations validate the loopback Host, exact Origin, token, bounded form body, revision and project lock. The topic-entry API is capped at 96 KiB; legacy and other control forms remain capped at 4 KiB. Starting a batch retains the silent-audio default and existing worker checks.

## 9A PDF source intake

| Method and path | Contract |
|---|---|
| POST `/api/sources/upload?series=KEY&kind=KIND&filename=NAME.pdf` | One raw `application/pdf` body; exact loopback Host/Origin and `X-VLP-Token` required. Streams to `sources/inbox/dashboard/`, validates the PDF and records a safe relative path and SHA-256. Returns 201 for new, 200 for duplicate, 400 invalid, 403 origin/token, 409 name conflict, 413 over limit, 415 unsupported content type. |
| GET `/api/sources?series=KEY` | Read-only list of source name, size, kind, status, page count, indexing state and safe relative path. Reports the series' configured rights licence number when present. Does not create the source database or extract PDF text. |
| GET `/api/jobs?series=KEY` | Read-only last 50 generation and workflow jobs for the series, with per-episode outcomes, stage, attempt, progress and safe error codes. Workflow progress is persisted in the existing workflow database. |
| GET `/api/jobs/{id}` | Read-only source-index, generation or workflow job status and safe error codes. |
| POST `/api/sources/process` | Same-origin URL-encoded form with token, series and source `id`; optional OCR and language. Returns 202 when child processing starts. |
| POST `/api/sources/process/{id}/retry` | Same-origin form; retries a failed job only. |

Source processing uses the existing ingest/index implementation, does not overwrite existing files, and shares the project lock and dashboard child slot. OCR is opt-in and local. These endpoints do not sign off, approve, verify figures or publish.

## 9C lesson generation and 9D local workflow

| Method and path | Contract |
|---|---|
| POST `/api/generation` | Same-origin, token-protected URL-encoded form: `series`, JSON `episodes` (1–32 unique IDs), `provider` (`manual`, `template`, or `textbook` for lessons only) and `action` (`script`, `plan-only` or `use-plan`). Only local offline providers are accepted. Plan actions require the template provider. Existing lessons and conflicting plans are never overwritten. Returns 202 and a durable job ID. |
| GET `/api/jobs?series=KEY` | Includes recent generation jobs and existing pipeline workflow runs. The Planner refreshes every 30 seconds while visible, pauses when hidden, and exponentially backs off up to five minutes after errors. Refresh reads persisted records, so navigation and server restart do not erase status. |
| GET `/api/jobs/{id}` | Returns the same persisted job shape for a generation or workflow run; source-index job responses remain compatible. |

Generation writes manual output as a draft and records per-episode outcomes, including partial failures. Workflow runs use the existing child worker and project lock for review, silent preview rendering and QA; job history is read from the existing workflow store. These controls do not expose signoff, approval, figure verification or upload.

Generated render manifests and metadata record `tts_provider`, `tts_providers` and `preview_only`; provider provenance is included in render keys and the metadata bundle hash. Silent renders are preview-only. Approval fails closed when provider provenance is missing or silent, actual upload rejects silent or unproven generated media, and the dashboard review summary marks it ineligible. Imported videos retain their separate human-review path.

## 9E guarded publishing

Off by default. Start the server with `vlp autopilot dashboard --enable-publish` to enable it. While disabled, every route below returns 403 `{"error": "Uploading is turned off ...", "enabled": false}` (plain words, no command). POST routes require the exact loopback Host and Origin, the dashboard `token` field, `application/x-www-form-urlencoded`, a body of at most 4 KiB and exactly the listed fields (400 otherwise). Responses contain no tokens, OAuth data, absolute paths or raw exception text.

| Method and path | Contract |
|---|---|
| GET `/api/publish/status?series=KEY` | `enabled`, channel handle/ID, `made_for_kids`, `privacy_options` (`private`, `unlisted`), `default_privacy`, playlist, Pacific-day quota usage and limits, rights licence and reminder, `active` and the last 10 publish jobs. 400 unknown series, 503 invalid channel config. |
| GET `/api/publish/status?id=JOB` | One job: per-episode `uploaded` (with `https://youtu.be/ID`), `skipped`, `failed` or `interrupted` with a stable `error_code` and safe plain-words message, and `retry_possible`. A queued or running job with no live worker and a free project lock is reported `interrupted`. 404 unknown job. |
| POST `/api/publish/preview` | Fields `series`, JSON `episodes` (1–32 unique IDs), `privacy`. Dry run, no network, no state writes. 200 with `eligible` (episode, title, video and bundle SHA-256), `ineligible` (episode, reasons), channel, audience, privacy, playlist, quota with `estimated_units`, rights, and when anything is eligible a single-use `nonce`, `confirmation_phrase` (`UPLOAD N VIDEO(S)`) and `expires_in` (300 s). 400 invalid selection, 422 privacy other than private/unlisted. |
| POST `/api/publish/start` | Fields `nonce`, `confirmation`. Re-derives eligibility and compares episodes, hashes, privacy and channel with the preview. 202 `{id, status: "queued"}` and a child upload worker; 409 busy child slot, held project lock or anything changed; 410 expired, unknown or reused confirmation; 422 wrong phrase (the confirmation is consumed); 503 worker could not start. |
| POST `/api/publish/retry` | Field `job`. For a finished job's failed or interrupted episodes only, returns the same preview shape and a new confirmation (the existing upload checkpoint may be resumed without a duplicate); then call start. 404 unknown job, 409 nothing to retry. |

Example: preview body `token=T&series=example&episodes=%5B%22ex01%22%5D&privacy=unlisted`, then start body `token=T&nonce=N&confirmation=UPLOAD+1+VIDEO`. No route approves, signs off, verifies figures, abandons an upload, marks a video uploaded or signs in to YouTube.

## 5A media contract

Snapshot rows add preview (boolean) and poster (nullable thumbnail filename). GET or HEAD /api/preview/{series}/{episode}/{asset} accepts final.mp4, thumbnail.png, thumbnail.jpg or contact-sheet.png. Use the series stem, never a filesystem path. Full GET returns 200. Single byte ranges return 206 with Content-Range and exact Content-Length. Invalid or unsatisfiable ranges return 416 with bytes */size. HEAD returns full metadata without a body. Missing or ineligible media returns 404. Invalid Host returns 403.

## 5B recorded QA

GET /api/qa/{series}/{episode} returns status, checks (name, passed, value), warnings, review and layout for a registered playable episode. Unknown or unavailable episodes return 404. Report statuses include missing, invalid, failed, stale and recorded. Records over 2 MB are rejected and individual display values are limited to 500 characters.

A recorded pass requires a passing report matching the manifest QA hash and a post-render QA state. Newer video or layout timestamps flag old results. Lesson drift also marks results stale in the UI. This is a snapshot. It does not recompute video or bundle hashes, rerun checks or authorize publication.

## 5C–5F local views

| GET route | Response and limits |
|---|---|
| /api/chunks/{series}/{episode} | slides, sheet availability and message. Each slide carries an ID, title, kind, duration, status, custom flag, narration, layout flags, start and sheet cell. A null start disables seeking. |
| /api/details/{series}/{episode} | State, imported flag, selected metadata and hashes, transition times, review details, workflow error code and available media filenames. No upload session data. |
| /api/quota | Current channel defaults, Pacific-day counters and limits, message, skipped series count and local queue/history rows. Configuration and usage can be null. |
| /api/health | Includes FFprobe, local packages, font availability, channel validation and disk space in addition to the original health checks. |
| /api/events/{run}?limit=N | Bounded sanitized workflow events, with at, type, episode, stage and recovery code fields. Limit must be 1–200. Raw payloads and credentials are excluded. |
| /api/review/{series}/{episode} | Read-only human review summary: media, captions, metadata, QA, open review items, figure warnings, blocked state and terminal next steps. No mutation action is exposed. |

Unknown episodes or invalid asset requests return 404. An unavailable snapshot shows an error instead of substituting sample rows. Refresh takes a new snapshot.

The event and human-review summary endpoints above are read-only. PDF source intake is not publishing. No dashboard approval, signoff or figure verification endpoint exists; YouTube upload exists only as the opt-in 9E routes above.

## Sprint 6 series setup

- `GET /api/setup/catalog`: exams, classes, papers, subjects and linked textbooks (found or not).
- `POST /api/setup/series` (form: `token`, `exam`, `class`, `paper`, `subject`, `language`): creates `content/series/<key>.yaml` or selects the existing series for that subject. 201 created, 200 existing, 400 invalid choice, 403 bad token or origin.
- `GET /api/setup/chapters?series=KEY`: textbook chapters (`ref`, `number`, `title`, `pages`, `already`, `on_syllabus`), syllabus topics with no chapter, and a plain `problem`.
- `POST /api/planner` action `add_chapters` (`chapters` = JSON list of refs): adds the chapters as lessons.
- `GET /api/setup/files?series=KEY`: linked textbooks and exam-folder files.
- `GET /api/textbook-text?series=KEY&episode=ID`: the text read from the textbook for that lesson (`templates/<ID>.source.txt`) as UTF-8 plain text; 400 for an unknown series or lesson, 404 before it has been read.
- `POST /api/generation` accepts `provider=textbook` with `action=script`: builds the template from the textbook when the lesson has none, then the lesson from it.
- `POST /api/sources/upload?kind=textbook`: saves the PDF into the linked `sources/boards/...` folder (201 saved, 200 already there, 409 a different file with that name).

## Planner list controls (R-10.1A)

GET /api/planner?series=example&page=0&size=10&sort=position&direction=asc

Omit all list parameters for the legacy full snapshot. Any list parameter opts into paging. The same query parameters on POST /api/planner shape the returned plan. Keep the existing origin, form token, series, rev and action fields. Invalid list controls return 400 before mutation. A stale reorder returns 409. Refresh before retrying.

|Parameter|Meaning|
|---|---|
|page|Zero-based integer, default 0. Excess pages clamp to the final available page.|
|size|10 (default), 25, 50 or 100|
|search|Case-insensitive substring of topic or episode ID, up to 200 characters|
|status|Case-insensitive exact display status, up to 100 characters|
|sort|position (default), topic, episode or status|
|direction|asc (default) or desc. Equal values retain ascending production order.|

Filtering and stable sorting precede slicing. The existing rows field carries detailed page content. page, size, totalElements, totalPages, first and last describe the filtered result. With no matches page is 0, totalPages is 0 and both boundary flags are true. total_count remains series-wide. summary carries episode, topic, status, display_status and preview for every lesson in production order so that approval guidance and selection reconciliation still span pages.

Earlier and Later submit up and down against the episode ID in the complete production order. A hidden neighbor can move. The viewed page stays fixed even when the moved lesson leaves it. Sorting by topic can keep the lesson visually stationary while its position changes.
