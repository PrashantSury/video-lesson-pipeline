# Local HTTP contracts

Use URLs relative to the displayed loopback origin. HTML and JSON are uncached. Inspect HTTP status before decoding. Treat unknown fields as optional. Never use GET for production mutations.

| Method and path | Result |
|---|---|
| GET / and GET /ui/ | With no run selected, / redirects to the dashboard shell. The Planner is a SPA view. /ui redirects to /ui/. CSS and modules use explicit paths under /ui/ |
| GET /api/snapshot | Object with episodes and skipped_series count. Rows retain series, id, topic, language, state, open_review, hash and nullable drift, and add display_status, source_readiness, next_action and preview_only |
| GET /api/health | Array of name, status and note strings. OAuth is unchecked. Worker reports lease observations |
| GET /api/planner?series=KEY | Read-only queue snapshot: selected series, valid series options, revision, episode-ID prefix/previews and reserved IDs, source readiness, available/total counts, ordered rows and recent run IDs |
| GET /plan?series=KEY | Redirects to /ui/?series=KEY#planner for compatibility |
| GET /?run=ID and /status.json?run=ID | Batch HTML and status JSON |
| GET /preview/EP/ASSET?run=ID | Existing batch-bound thumbnail, contact sheet or review summary |
| POST /api/planner | Same-origin URL-encoded form with token, series, revision and action (single/bulk topic add, up, down or start). Bulk topics are one per line, up to 32 entries; IDs are editable previews and validated for uniqueness. This endpoint is bounded to 96 KiB for multilingual topic lines. Queue changes return a fresh plan; starts return a run ID. Conflicts require a fresh snapshot |
| POST /plan | Legacy planner form compatibility with the same token, origin and revision checks. Queue edits redirect to the Planner; starts redirect to the existing batch monitor |
| POST /pause, /resume | Same-origin form posts with token and run. Success redirects |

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
| POST `/api/generation` | Same-origin, token-protected URL-encoded form: `series`, JSON `episodes` (1–32 unique IDs), `provider` (`manual` or `template`) and `action` (`script`, `plan-only` or `use-plan`). Only local offline providers are accepted. Plan actions require the template provider. Existing lessons and conflicting plans are never overwritten. Returns 202 and a durable job ID. |
| GET `/api/jobs?series=KEY` | Includes recent generation jobs and existing pipeline workflow runs. The Planner refreshes every 30 seconds while visible, pauses when hidden, and exponentially backs off up to five minutes after errors. Refresh reads persisted records, so navigation and server restart do not erase status. |
| GET `/api/jobs/{id}` | Returns the same persisted job shape for a generation or workflow run; source-index job responses remain compatible. |

Generation writes manual output as a draft and records per-episode outcomes, including partial failures. Workflow runs use the existing child worker and project lock for review, silent preview rendering and QA; job history is read from the existing workflow store. These controls do not expose signoff, approval, figure verification or upload.

Generated render manifests and metadata record `tts_provider`, `tts_providers` and `preview_only`; provider provenance is included in render keys and the metadata bundle hash. Silent renders are preview-only. Approval fails closed when provider provenance is missing or silent, actual upload rejects silent or unproven generated media, and the dashboard review summary marks it ineligible. Imported videos retain their separate human-review path.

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

The event and human-review summary endpoints above are read-only. PDF source intake is not publishing: no dashboard approval, signoff, figure verification or YouTube upload endpoint exists.
