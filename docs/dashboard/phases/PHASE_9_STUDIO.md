# Phase 9 - VLP Studio

Status: **Part 1 audit and prototype complete; Part 2 (9A–9D) complete and pushed; Part 3 9E guarded publishing complete on local branch `feature/vlp-studio-phase9e` (not pushed or merged). 9F browser checks and the owner's real-channel smoke test remain.**
Baseline branch: `feature/vlp-studio-phase9`
Baseline SHA: `4f61f3ba09c65e48806b0438973f6c7704f54c6b`

This document is the owner-approval gate for Parts 2 and 3. No production code, dashboard tests, state files, source files or dashboard security rules are changed by Part 1.

Part 2 proceeded using the Part 1 recommended defaults. Part 3 9E implemented the decision 9 recommendation (the owner left the overrides blank); approval, signoff and figure verification remain terminal-only.

## 1. Baseline and verification

### Test baseline

| Check | Result |
|---|---|
| Dashboard and workflow tests | 42 passed, 2 skipped |
| Source and figure tests | 80 passed, 2 skipped |
| Full suite | 846 tests collected; baseline run: 1 failed, 5 skipped, remainder passed (840 passed) |
| Ruff | `All checks passed!` |
| Mypy | `Success: no issues found in 74 source files` |

The full baseline failure is `tests/test_visuals.py::test_generator`: it expects `source={"page": 1}` but the implementation supplies `{"page": 1, "type": "pdf"}`. The five skips are environment-dependent:

- Tesseract unavailable
- Windows symlinks unavailable (dashboard, figures and source engine)
- Pillow without RAQM

These are baseline observations, not Phase 9 regressions.

## 2. Verified as-is

| Fact | Result | Evidence |
|---|---|---|
| Loopback stdlib dashboard, exact control security and one worker | **Confirmed** | `src/vlp/dashboard/app.py:95-126, 197-244, 246-329` uses `ThreadingHTTPServer(("127.0.0.1", port))`, Host/Origin/token/form checks, a global `controls` lock and `subprocess.Popen(command(...,"resume",run_id))`; `src/vlp/dashboard/app.py:306-327` takes `output/autopilot.db.lock` for start |
| Planner is a static SPA backed by `Plan` | **Confirmed** | `src/vlp/dashboard/static/js/planner.js:1-190`; `src/vlp/dashboard/planner.py:13-133` |
| `Plan.change` inserts, moves and starts existing lessons | **Confirmed** | `src/vlp/dashboard/planner.py:77-133`; start uses up to 100 ready lessons with `tts: silent` |
| Graph reconciler has a `script` stage for planned episodes without lessons | **Confirmed** | `src/vlp/orchestrator/graph.py:26-69`: missing lesson in `planned` becomes queued `script`; `graph.py:109-114` runs template/plan-based script |
| The existing Planner excludes planned episodes without lessons | **Confirmed** | `src/vlp/dashboard/planner.py:63-75` adds only available lessons or episode state; missing lessons fall to `Needs input` and are not in `ready` |
| Provider CLI supports manual, template, hybrid, codex, ollama, openai and gemini | **Confirmed** | `src/vlp/pipeline.py:250-375`; providers in `src/vlp/script/providers.py:242-255` |
| Manual is a draft scaffold, not complete lesson content | **Confirmed** | `src/vlp/script/providers.py:ManualProvider` writes a scaffold and the orchestrator marks missing or draft lessons as `needs_input` in `src/vlp/orchestrator/graph.py:42-48` |
| Research is local-first and supports offline/web modes | **Confirmed** | `src/vlp/pipeline.py:231-247`; `offline=offline or model` at `pipeline.py:275-276` |
| Sources tree and dashboard-safe folder kinds | **Confirmed** | `src/vlp/sources.py:26-32`; folders are syllabus, books, previous-papers, answer-keys, practice-papers and notes |
| Ingest classification and filing | **Confirmed** | `src/vlp/ingest.py:358-367` classifies filename plus first three PDF pages, applies overrides, then moves/copies to the detected destination |
| Ingest duplicate/conflict handling | **Confirmed** | `src/vlp/ingest.py:380-390`: byte-identical is duplicate, different same-name file is conflict unless `--force`; dashboard must never use force |
| Ingest indexes after filing | **Confirmed** | `src/vlp/ingest.py:405-413` rebuilds `index.json` once per touched subject |
| Series YAML supplies the source mapping | **Confirmed** | `src/vlp/ingest.py:349-400` needs exam, class, paper, subject and kind; dashboard can derive exam/class/paper/subject from series `sources:` and require the user to choose kind |
| `build_index` records pages, hashes and question numbers | **Confirmed** | `src/vlp/sources.py:112-135` |
| Publishing requires approval and matching hashes | **Confirmed** | `src/vlp/manifest.py:169-176`; `src/vlp/pipeline.py:888-938` |
| Quota and duplicate protection exist | **Confirmed** | `src/vlp/upload.py:53-105,182-239,241-280` |
| Public upload guard exists | **Confirmed** | `src/vlp/pipeline.py:893-897` and `src/vlp/cli.py:274-277` |
| The stored manifest does not currently record TTS provider | **Confirmed gap** | `src/vlp/pipeline.py:604-606` updates episode/fps/size/chunks; `src/vlp/pipeline.py:650-654` stores stitched hashes but no provider field |
| Silent preview currently may be approvable and uploadable | **Confirmed risk** | The silent provider is only a render setting in `src/vlp/dashboard/planner.py:78`; approval checks video/bundle hashes only in `manifest.py:110-127`, with no TTS provenance field |
| Existing live worker-stage UI is absent | **Confirmed** | [PROGRESS.md](../PROGRESS.md):27-30 says worker-stage UI remains incomplete; 7A is open at [PROGRESS.md](../PROGRESS.md):67-70 |
| Existing polling and bounded event data exist | **Confirmed** | `src/vlp/dashboard/app.py:164-178`; `src/vlp/dashboard/snapshot.py:246-249`; `docs/dashboard/PROGRESS.md:18-30` |

### a. Silent preview approval/upload risk

`Plan.change(start)` explicitly starts with `{"tts": "silent"}`. The worker render uses that provider setting, but neither `chunks/manifest.json` nor stitched metadata records provider provenance. Approval compares lesson/video/bundle hashes and open review items; it has no “publishable voice provider” check. Therefore a silent render can follow the existing QA and human approval path and `require_uploadable` will accept it. This must be closed before any dashboard publish implementation.

Recommended closing implementation:

1. Add a render manifest field such as `tts_provider: "silent" | "edge" | "google" | ...`.
2. Include the provider in the render key and approval bundle hash.
3. Record preview-only in derived status and reject preview-only in dashboard eligibility.
4. Consider requiring an explicit CLI override for approving preview renders.

### b. Job coexistence

The existing project lock is authoritative and the dashboard currently has at most one child. Source processing, lesson generation and publishing should therefore reuse one `subprocess.Popen` child slot, with separate durable job records and the existing project lock held for the life of each child. The existing source processing is short and could be resumed, but it should not run inside a request thread and must not hold the same lock that the worker holds for the full run.

Recommendation:

- Use one project-scoped child slot for worker, source, generation and publish jobs.
- Hold the project `FileLock` only for child job duration.
- Store source/generation/publish progress in tool-owned append/update records.
- Do not extend `autopilot.db` or create a new queue framework.
- Reuse `WorkflowStore` only for lesson-generation batches that use the existing `script` stage.

### c. Graph script stage

For a missing lesson on a planned episode, `graph.reconcile` sets stage `script` status `queued`. `perform(stage=script)` runs template provider offline with `--use-plan` if a slide plan exists and `create_only=True`. It does not turn a user-authored lesson into valid complete content. For a missing lesson on a non-planned episode it becomes `needs_input`; a draft lesson is also `needs_input`. The Planner explicitly filters all missing-lesson episodes out of `ready`, and no UI generation row exists.

### d. Source ingest filing

The dashboard can stage a validated PDF under `sources/inbox/<dashboard-run>/`. Processing calls the existing ingest code using:

`--exam`, `--class`, `--paper`, `--subject`, `--kind`

The first four come from the selected series mapping. Kind is selected by the user. The dashboard must not force replacement. Duplicate and conflict outcomes come from existing ingest behavior. Readiness is only true after `build_index` completes and `index.json` contains the SHA-256 and document entry.

### e. Minimum live-stage implementation

The smallest useful implementation is 7A without websockets:

- Persist a job row with `id`, type, status, current stage, episode outcomes, progress, last error and timestamps.
- Read existing workflow jobs/events or source/generation job records.
- Poll GET status every 30 seconds while visible, back off on failure, pause in hidden tabs.
- Return bounded events and preserve progress across dashboard restart.
- Restore a refresh by reading the job row and recent events, not browser memory.

## 3. Gap analysis

| Requirement | State | Missing |
|---|---|---|
| Bulk and Single modes | Missing | No mode choice or single-episode topic mode |
| Multi-line topic entry | Missing | Existing Planner accepts one topic and one ID |
| PDF upload/list/process/retry | Missing | No PDF routes or staged source records |
| Source readiness in queue | Missing | Snapshot has no source-readiness field |
| Lesson generation from UI | Missing | Existing CLI/worker script path exists, but no dashboard job/API |
| Derived statuses/next actions | Partial | Persisted state and row labels exist; no pure cross-input status mapper |
| Job progress | Partial | Workflow jobs/events exist; no generation/source/publishing UI |
| Review/QA/approval display | Partial | Read-only endpoints exist for QA, details and review |
| Publish panel | Missing | Publishing deliberately absent from dashboard |

## 4. Requirements

- FR-SRC-01: Upload one PDF per request; reject invalid, encrypted, oversized or ambiguous files.
- FR-SRC-02: Derive filing context from the selected series and explicit kind.
- FR-SRC-03: Stage, duplicate-check, process and index through existing source code.
- FR-SRC-04: List PDF readiness without re-extracting pages.
- FR-TOP-01: Bulk topic entry accepts one topic per line and previews IDs.
- FR-TOP-02: Single mode adds exactly one topic to an existing series.
- FR-TOP-03: Episode ID minting must be unique, editable and never reused.
- FR-STA-01: Status derivation is one pure function of persisted state, sources, lesson, job and preview data.
- FR-GEN-01: Generation is asynchronous, bounded, partial-success capable and persistent.
- FR-GEN-02: Existing lessons are never overwritten.
- FR-GEN-03: Manual output is draft, and complete output still enters normal review.
- FR-PUB-01: Publishing is opt-in and private/unlisted only.
- FR-PUB-02: Publishing requires terminal approval and exact fingerprint matching.
- FR-PUB-03: Confirmation is nonce-bound to exact episodes and hashes.

Acceptance: API, UI and tests implement the FR set without changing the persisted state machine or relaxation of loopback controls.

## 5. Decisions proposed

### 1 - PDF upload transport

- **Recommendation:** streamed raw-body per PDF, with series/kind/file name in the query string and token in the header. Existing stdlib transport and 4096-byte control limit make multipart unsuitable for bounded form controls.
- **Alternative:** multipart parser and form-style upload.
- **Trade-off:** multipart is familiar, but adds a parser and can blur existing control-body limits.

### 2 - Where the PDF lands

- **Recommendation:** stage a validated copy in `sources/inbox/dashboard/<job>/`, validate magic bytes and PyMuPDF readability, then call existing ingest with the series mapping and chosen kind, with no `--force`.
- **Alternative:** upload directly to the final source tree.
- **Trade-off:** direct filing hides the existing inbox/ingest workflow and makes retry/conflict handling harder.

### 3 - Source job tracking

- **Recommendation:** tool-owned source job records using the project lock only for the child, not a new queue framework.
- **Alternative:** extend `WorkflowStore`.
- **Trade-off:** extending it could confuse source jobs with episode workflow leases; a small source job record is clearer.

### 4 - Lesson generation

- **Recommendation:** expose existing `script` behavior as an asynchronous child job. Use a manual or template scaffold only, offline by default, with local sources first. `--plan-only` creates a plan, not a lesson; `--use-plan` consumes an existing plan and must finish with a lesson. Manual/template output is draft when content is not complete.
- **Alternative:** add a separate generation engine.
- **Trade-off:** reuse is lower risk and preserves answer-key/review rules, but provider output quality remains human-reviewed.

### 5 - Bulk episode IDs

- **Recommendation:** mint next free `<prefix>NN` from existing series IDs, case-insensitively unique with episodes and state, editable before submit.
- **Alternative:** UUID or topic slug.
- **Trade-off:** UUIDs avoid collision but are poor production identifiers.

### 6 - Single mode

- **Recommendation:** add one episode to an existing selected series. New series creation remains a one-time CLI/YAML operation.
- **Alternative:** create a series YAML from dashboard.
- **Trade-off:** dashboard series creation introduces scope and YAML migration concerns.

### 7 - Voice and preview semantics

- **Recommendation:** distinguish “Preview render (silent)” from “Publishable render (Edge TTS/external consent)”. Record TTS provider in the manifest. Mark previews preview-only and exclude dashboard publishing.
- **Alternative:** leave provider unrecorded.
- **Trade-off:** the alternative is unsafe because silent previews can be mistaken for final narrations.
- **Owner answer needed:** Should CLI `approve` and `upload` refuse previews unless an explicit test/override flag is supplied? Recommended yes.

### 8 - Derived status model

- **Recommendation:** derive one status from persisted state, source readiness, lesson availability and active job. Valid existing lessons are never blocked by missing PDFs.

Status precedence:

| Display status | Meaning |
|---|---|
| Needs sources | Planned or existing lesson but required sources are absent and generation is source-dependent |
| Sources processing | A source job is active |
| Needs lesson | No lesson and no complete generation result |
| Needs review | Draft or open review items |
| Ready to render | Valid lesson and no active job |
| In progress | Worker/source/generation/publish job active |
| Needs QA | Render exists but QA is incomplete |
| Needs approval | QA passed and human actions remain |
| Approved | Terminal approval and hash match recorded |
| Uploading | Upload child is active |
| Uploaded | Persisted uploaded state |
| Failed or action required | Terminal/actionable error |
| Preview only | Silent preview cannot be published |

### 9 - Publishing safeguards

- **Recommendation:** default publishing off behind `--enable-publish`; terminal-only approval; private/unlisted only; dry-run preview, nonce confirmation and exact-hash binding; child upload under the project lock; audit JSONL.
- **Alternative:** direct dashboard upload.
- **Trade-off:** direct upload is quicker but cannot preserve the human-only approval boundary.

Residual risk: loopback and token controls protect an ordinary browser but not another local process that can read the rendered page or token.

### 10 - Progress after refresh

- **Recommendation:** polling of persistent job and event records, not websockets. 30-second visible-tab poll; 5-minute backoff; hidden-tab pause.

## 6. Proposed API contracts

All mutation routes require exact loopback Host, exact loopback Origin, the per-process token, bounded body, the project lock and no absolute paths in errors. Unknown fields remain optional and additive.

### Sources

| Route | Request | Success | Errors |
|---|---|---|---|
| `POST /api/sources/upload` | Raw PDF body; query: `series, kind, filename`; header: token | 200/201 with `uploaded`, `duplicate` or `rejected`, SHA-256 and safe staged relative path | 400 invalid, 409 same name/different content, 413 oversize, 403 auth |
| `GET /api/sources?series=` | Read-only query | PDF name, size, kind, status, index, pages | 400 invalid series, 404 unknown |
| `POST /api/sources/process` | Form/JSON: series, names/ids, OCR optional | 202 job id | 409 conflict, 422 missing fields |
| `POST /api/sources/process/{id}/retry` | Retry token/source job id | 202 | 404/409 |
| `GET /api/jobs/{id}` | Read-only | status, stage, progress, outcome, last_error | 404 unknown |

Tests: valid/corrupt/magic-spoof/oversize/traversal/symlink/duplicate/conflict/concurrency/readiness/retry/auth.

### Topics and generation

| Route | Request | Success | Errors |
|---|---|---|---|
| `POST /api/planner/topics` | `{mode,series,topic lines/topic,editable_ids}` | Preview or add with episode IDs and collision protection | 400/409 |
| `POST /api/planner/generate` | `{series,episodes,provider,allow_web_search:false,audience?}` | 202 `{id,outcomes}` | 400 provider/series, 409 active/conflict, 422 invalid IDs |

Generation outcomes distinguish `draft`, `complete`, `skipped_existing`, `failed` and `retryable`.

`GET /api/planner?series=` additive rows:

```json
{
  "source_readiness": "ready",
  "lesson": {"exists": true, "valid": true, "draft": false},
  "persisted_state": "qa_passed",
  "display_status": "Needs approval",
  "next_action": "vlp signoff --series <series> <ep> --by NAME",
  "active_job": null,
  "progress": null,
  "last_error": null,
  "preview_only": false,
  "upload_eligibility": {"eligible": false, "reasons": ["not uploaded through publish"]}
}
```

### Publishing

All publish routes return 403 if server publishing is disabled.

| Route | Request | Success | Errors |
|---|---|---|---|
| `POST /api/publish/preview` | `{series,episodes,privacy}` | Eligible/ineligible, channel, privacy, made-for-kids, playlist, quota, rights and nonce | 400/403/422 |
| `POST /api/publish/start` | `{token,confirmation}` | 202 publish job | 400/403/409/410 |
| `GET /api/publish/status?id=` | Read-only | Per-episode outcomes and quota | 404 |
| `POST /api/publish/retry` | `{job_id,failed_only:true}` | 202 | 409/422 |

## 7. Workflow and sequence diagrams

### Bulk generation

```mermaid
sequenceDiagram
  actor User
  participant UI as Planner SPA
  participant API as Dashboard API
  participant Lock as Project Lock
  participant Job as Generation Child
  participant VLP as Existing Script/Research
  User->>UI: Enter topics and select provider
  UI->>API: POST /api/planner/topics
  API->>Lock: Preview/mint/validate
  UI->>API: POST /api/planner/generate
  API->>Lock: Reserve child
  API->>Job: Start generation
  Job->>VLP: Local source/research, script
  VLP-->>Job: Draft or complete lesson
  Job-->>API: Persist outcomes
  API-->>UI: 202 + job id
```

### Single generation

```mermaid
flowchart TD
  A[Choose existing series] --> B[Enter one topic]
  B --> C[Preview episode ID]
  C --> D[Add episode YAML]
  D --> E[Choose provider and web opt-in]
  E --> F{Existing lesson?}
  F -->|Yes| G[Skip - no overwrite]
  F -->|No| H[Generation job]
  H --> I[Draft or complete lesson]
  I --> J[Normal review and QA]
```

### Source failure/retry

```mermaid
sequenceDiagram
  participant UI
  participant API
  participant Inbox
  participant Ingest
  UI->>API: Upload PDF
  API->>Inbox: Stage and validate
  UI->>API: Process
  API->>Ingest: Existing ingest + index
  alt Index success
    Ingest-->>API: Ready
  else Missing/corrupt/conflict
    Ingest-->>API: Failed/safe reason
    API-->>UI: Retry action
  end
```

### Partial batch failure

```mermaid
flowchart LR
  A[Submit batch] --> B[Mint or reserve IDs]
  B --> C[Process episodes independently]
  C --> D[Success]
  C --> E[Failure]
  D --> F[Complete/draft outcome]
  E --> G[Retryable outcome]
  F --> H[Partial success summary]
  G --> H
```

### Approval invalidation

```mermaid
flowchart TD
  A[QA passes] --> B[Human signoff and approval]
  B --> C[Approval hashes recorded]
  C --> D{Lesson/video/bundle changes?}
  D -->|No| E[Eligible for upload]
  D -->|Yes| F[Rollback; approval lost]
  F --> G[Re-run review/QA/signoff/approval]
```

### Guarded upload and recovery

```mermaid
sequenceDiagram
  actor Human
  participant UI
  participant API
  participant Child
  participant Uploader
  Human->>UI: Preview publish
  UI->>API: POST preview
  API-->>UI: Eligibility + nonce
  Human->>UI: Type confirmation
  UI->>API: POST start
  API->>API: Recheck state/hashes/binding
  API->>Child: Start vlp upload
  Child->>Uploader: Existing resumable uploader
  alt Success
    Uploader-->>Child: Video id
  else Interrupted
    Uploader-->>Child: Checkpoint
    Child-->>API: Interrupted
  end
```

## 8. Files expected to change in implementation

Likely 9A-9F additions:

- `src/vlp/dashboard/status.py`
- `src/vlp/dashboard/source_jobs.py`
- `src/vlp/dashboard/generation_jobs.py`
- `src/vlp/dashboard/publish.py`
- `src/vlp/dashboard/app.py`
- `src/vlp/dashboard/planner.py`
- `src/vlp/dashboard/static/js/planner.js`
- `src/vlp/dashboard/static/css/base.css`
- `src/vlp/dashboard/static/css/themes.css`
- `src/vlp/pipeline.py`
- `src/vlp/manifest.py`
- `src/vlp/cli.py`
- `docs/dashboard/` conventions and phase document
- Dashboard and workflow tests plus Node DOM harness

## 9. Test strategy

- Security: Host, Origin, token, body bounds, traversal, symlinks, encoding and no raw exceptions.
- Sources: synthetic PDFs; corrupt, encrypted, oversized, duplicate, conflict and concurrent upload.
- Generation: mocked providers, local-only execution, web opt-in, partial success and restart recovery.
- UI: two modes, 390px and desktop layouts, text-node escaping and no human mutation controls.
- Publishing: mocked YouTube client/media, nonce, hashes, quota, interruption and audit log.

## 10. Risks and open questions

- PDF readability and OCR availability vary by machine.
- External provider and web fallback behavior must preserve explicit opt-in.
- Silent TTS provenance is currently missing and is a release blocker for publishing.
- Localhost is shared with local processes.
- Source and lesson copyrights remain the owner’s responsibility.
- Existing Windows path-length and symlink environment issues may affect tests.
- Browser notification may not be available; refresh polling remains the fallback.

## 11. Sub-phase plan

### 9A - PDF source management

Entry: Part 1 approved.
Exit: complete; focused source/dashboard, UI, lint and type checks passed.

The Planner now uploads streamed PDFs with per-file progress, stores dashboard-owned job records, lists staged and filed sources, and invokes existing ingest/index logic in a child process. Uploads require the loopback Host/Origin and token, use bounded lengths and PDF validation, reject unsafe names and symlinked paths, prevent name conflicts/overwrites, and capture the series source mapping so configuration changes fail closed. Optional OCR remains local and opt-in. Processing shares the existing project lock and child slot; GET listing creates no database and does not extract text.

Validation: the focused dashboard/source run passed **29 tests with 3 environment-dependent skips** (Windows symlink support unavailable twice; optional LangGraph checkpoint package unavailable once). Ruff, dashboard mypy, JavaScript syntax, DOM harness, and `git diff --check` passed. New source tests cover invalid/duplicate/conflicting PDFs, auth and bounds, concurrent duplicate uploads, truncated bodies, processing/indexing, and retry records.

### 9B - Modes, topics and status

Entry: 9A complete.
Exit: complete; bulk/single/topic/status tests pass and existing snapshot remains backward-compatible.

The Planner supports Bulk and Single modes, multiline topics, editable case-insensitively unique episode-ID previews, and a bounded multilingual topic request. Server-side validation enforces one topic in Single mode, at most 32 topics per request, ID uniqueness across configured and persisted episodes, and safe YAML insertion. A pure status mapper combines persisted state, lesson availability, source readiness, active jobs, review items, lesson drift, and errors into `display_status`, `source_readiness`, and `next_action`. Existing state fields and snapshot fields remain intact; derived fields are additive. Existing lessons remain actionable even when source PDFs are missing.

Validation: the focused dashboard/source/design run passed **33 tests with 3 environment-dependent skips** (Windows symlink support unavailable twice; optional LangGraph checkpoint package unavailable once). Ruff, dashboard mypy, JS syntax, DOM harness, and `git diff --check` passed.

### 9C - Lesson generation

Entry: 9B complete.
Exit: complete. Generation is asynchronous and durable, restricted to local offline providers, protects existing outputs and records per-episode outcomes, retries and failures.

### 9D - Render, review, QA and progress

Entry: 9C complete.
Exit: implementation complete. Resolved TTS provenance is recorded in render keys, manifests, metadata bundles and episode state. Silent previews and missing provenance fail closed for approval/upload eligibility. Workflow results are refreshable from persisted records; polling is 30 seconds, pauses while hidden and backs off to five minutes.

Validation: full Ruff and mypy (79 source files) passed; JavaScript syntax and DOM harness passed. The full pytest run's one unrelated `tests/test_visuals.py::test_generator` expectation failure was later fixed in e597318; all remaining tests passed or were environment-skipped. Focused dashboard, generation, source, view, upload, review and smoke-render suites passed.

### 9E - Guarded publishing

Entry: 9D complete and decision 9 approved.
Exit: complete. Publishing is default-off and all preview/confirm/status/recovery tests pass.

As built: `--enable-publish` (default off; all publish routes 403 otherwise) → Planner **Publish to YouTube** panel → `POST /api/publish/preview` (dry run through the shared eligibility function in `dashboard/publish.py`; nonce bound to episodes, video/bundle SHA-256, privacy, channel; 5 minutes, single use) → typed `UPLOAD N VIDEOS` → `POST /api/publish/start` (re-derive, compare, child slot and project lock, 409/410/422) → child `python -m vlp.dashboard.publish_worker` holding the project lock and calling `Pipeline.upload([ep], privacy, allow_public=False)` per episode → per-episode outcomes in `output/dashboard-publish.sqlite` and `output/dashboard-publish-audit.jsonl` → `GET /api/publish/status` with YouTube links, safe reasons, recovery commands and failed-only retry.

| Requirement | Code | Tests (`tests/test_dashboard_publish.py` unless noted) |
|---|---|---|
| Off by default, 403 | `app.py` publish routes, `cli.py` flag | `test_publishing_is_off_by_default...`, `test_cli_flag_is_opt_in`, DOM harness |
| Host/Origin/token/body bounds | `app.py` `control` | `test_publish_routes_require_host_origin_token...` |
| Private/unlisted only | `publish.eligibility` | `test_public_privacy_is_rejected`, DOM harness |
| Approval, hashes, silent, uploaded, unfinished | `publish.eligibility` | `test_mixed_batch...`, `test_changed_content_after_approval...`, `test_already_uploaded...` |
| Quota | `publish.eligibility`, worker | `test_quota_is_shown_and_enforced`, `test_quota_exceeded_during_upload...` |
| Nonce binding, reuse, expiry, phrase | `publish.Confirmations`, `binding` | `test_confirmations_are_single_use...`, `test_start_spawns_child_once...`, `test_expired_confirmation...`, `test_confirmation_is_bound_to_exact_hashes` |
| One child, project lock | `app.py`, `publish_worker.py` | `test_concurrent_publish...`, `test_project_lock_held...`, `test_project_busy_worker...` |
| Outcomes, interruption, retry failed-only, no duplicate | `publish_worker.py`, `PublishStore` | `test_worker_uploads...`, `test_interrupted_upload_retries...`, `test_dead_worker_is_reported_interrupted...`, `test_episode_changed_after_start...` |
| No interactive sign-in | `upload.build_client(interactive=False)` | `test_missing_sign_in_never_opens_browser`, `test_build_client_non_interactive...` |
| Audit log without secrets/paths | `publish.append_audit` | `test_worker_uploads...` |
| No approve/signoff/verify/abandon routes | `app.py` | `test_no_signoff_approve_verify_or_abandon...` |
| CLI upload unchanged | `pipeline.py` (unchanged) | `test_cli_upload_still_works_unchanged`, `tests/test_upload.py` |

Decisions and assumptions (safest option where P9-3 was ambiguous):

- The child is a small worker module calling `Pipeline.upload` per episode rather than a raw `vlp upload` subprocess, so it can hold the project lock, re-check each confirmed hash, record per-episode outcomes and refuse interactive OAuth.
- Retry is also two-step (preview, new confirmation and typed phrase), not a direct 202, and covers failed or interrupted episodes of that job only. Only then may an existing upload checkpoint for the same video and privacy be resumed; any other unfinished upload is terminal-only.
- A wrong typed phrase consumes the confirmation. Busy-slot and lock checks run before consuming it.
- If `default_privacy` in channel.yaml is public, the dashboard defaults to unlisted.
- Quota is checked against the local ledger with the full per-episode cost (captions included when configured).
- Terminal `vlp upload` does not take the project lock; concurrent terminal and dashboard uploads are still serialized per series by the state lock and protected from duplicates by the upload checkpoint.

Known limitations: confirmations live in server memory (a restart invalidates them); channel mismatch with the signed-in account is only detected by the uploader at upload time and reported as `CHANNEL_MISMATCH`; no live browser check yet.

### 9F - Documentation and release

Entry: 9E complete.
Exit: docs, full regression, ruff, mypy, DOM harness and synthetic rehearsal pass.

## 12. Decisions awaiting owner answers

1. Upload transport: approve raw per-file streamed request or choose multipart.
2. Source staging: approve `sources/inbox/dashboard/...` plus existing ingest.
3. Source job tracking: approve tool-owned job records, not extending WorkflowStore.
4. Lesson generation: approve existing script stage and draft/complete semantics.
5. Episode IDs: approve `<prefix>NN`, editable before submission.
6. Single mode: approve existing-series only.
7. Voice: approve manifest provenance and preview-only ineligibility.
8. Status mapping: approve the displayed status precedence and next-action model.
9. Publishing safeguards: approve opt-in flag, nonce and private/unlisted-only proposal.
10. Progress: approve 30-second poll/backoff/pause and persistent job/event records.

## 13. Prototype and screenshots

Prototype entry: [index.html](./../prototypes/phase9/index.html)
Headless Chromium desktop/mobile captures were rendered for setup, PDF, topics, queue, review, and all three publish states:

- [setup-desktop.png](./../prototypes/phase9/setup-desktop.png)
- [setup-mobile.png](./../prototypes/phase9/setup-mobile.png)
- [sources-desktop.png](./../prototypes/phase9/sources-desktop.png)
- [sources-mobile.png](./../prototypes/phase9/sources-mobile.png)
- [topics-desktop.png](./../prototypes/phase9/topics-desktop.png)
- [topics-mobile.png](./../prototypes/phase9/topics-mobile.png)
- [queue-desktop.png](./../prototypes/phase9/queue-desktop.png)
- [queue-mobile.png](./../prototypes/phase9/queue-mobile.png)
- [review-desktop.png](./../prototypes/phase9/review-desktop.png)
- [review-mobile.png](./../prototypes/phase9/review-mobile.png)
- [publish-disabled-desktop.png](./../prototypes/phase9/publish-disabled-desktop.png)
- [publish-disabled-mobile.png](./../prototypes/phase9/publish-disabled-mobile.png)
- [publish-ready-desktop.png](./../prototypes/phase9/publish-ready-desktop.png)
- [publish-ready-mobile.png](./../prototypes/phase9/publish-ready-mobile.png)
- [publish-confirm-desktop.png](./../prototypes/phase9/publish-confirm-desktop.png)
- [publish-confirm-mobile.png](./../prototypes/phase9/publish-confirm-mobile.png)
