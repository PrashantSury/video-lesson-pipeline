# Decision log

## Sprints 13-18 local review (23 Dec 2026)

Owner authorized local bug fixes and regression tests and waived the design exercise for this work. No architecture, dependency, source use, human gate or release decision changed.

## Execution-plan clarification (22 Dec 2026; no new technical approval)

At owner request, [19 — Execution plan](../vlp-2.0/19-execution-plan.md) operationalizes approved V2-D10: preflight then readiness, followed by scoped 14 → 15 → 16 → 17 → 18 and owner phase exits. Existing design and dependency decisions remain pending as recorded (D4/D5 before relevant B implementation, D8 before C layout adoption, D6 before PoC/dependency adoption, D7 before E). No implementation/push/release authority is granted by this clarification. Work package labels are internal checklist IDs only.

## V2-D10 — Approved roadmap sequencing (owner, 22 Dec 2026)

Remove Sprints 11 and 12 as standalone milestones; consolidate all R-11.1–10 and 12.1–3 into VLP 2.0 [transfer map](../vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md). Pre-14 scoped config/resource readiness; 14 content; 15–16 media/voice; 17 integrated editor/UX; 18 full all-exams and release. Original detailed specs/acceptance/IDs retained as historical traceability. Supersedes standalone sequence and V2-D7 scheduling question; Phase E editor design/implementation approval still pending, all other decisions/gates unchanged. Scheduling/documentation approved only; do not infer runtime approval or mark transferred requirements done.

## VLP 2.0 Sprint 13.3 (22 Dec 2026; proposed refinements)

Owner requests documentation of high-quality subjects without dedicated textbooks (IQ syllabus available per owner) and push. [Q133-01–08](../vlp-2.0/phase-a/10-sprint-13.3-syllabus-driven-content.md) propose objective-scoped textbook/syllabus/combined mode, independently approved content/rule bank, generated question provenance and validation separate from official key, and original geometry/voice evidence. This clarifies V2-D9: missing required evidence blocks; a textbook is not universally required. No schema/implementation decision approved beyond documentation; V2-D1–D3, D9, D36–D41 and pending D4/D5/D6/D7/D8 intact. No new paid/mandatory AI, provider changes, dependencies, source registry edits or human gate changes.

## VLP 2.0 Sprint 13.2 (22 Dec 2026; proposed refinements)

Owner requested review of four actual VLP videos and correction of documentation. [Q132-01–08](../vlp-2.0/phase-a/09-sprint-13.2-video-audit.md) propose content, pacing, visual and rendered artifact requirements with objective-level traceability. This is documentation only; V2-D1–D3, D9 and D36–D41 unchanged. No new implementation decisions Approved; D4/D5/D6/D7/D8 still pending, and Sprint 14 awaits explicit owner approval. No migration, dependency or human gate change.

## VLP 2.0 Sprint 13.1 (owner direction, 22 Dec 2026)

**V2-D9 Required:** follow verified syllabus for every configured exam/level/paper/subject; independent subject strategies and evidence; do not qualify unsupported mappings or impose a numerical teaching template. V2-D1–D3 unchanged; D4/D5/D6/D7/D8 approvals still pending. See [decisions](../vlp-2.0/16-risks-and-decisions.md) and [matrix](../vlp-2.0/phase-a/07-syllabus-coverage-matrix.md). Documentation and static previews authorized only.

**Approved · Planner drawer · 2026-12-22**

The owner requested a lesson drawer and live theme previews. Use the same confirmation and per-lesson saves for one lesson and a batch. A preview may override the theme in memory only. Keep image matching automatic and retain advanced image details. The four study palettes use Chai layouts with the existing chai_hybrid Mukta fonts. Keeping the global font map unchanged preserves existing render hashes.


**Approved · Planner confirmation · 2026-12-21**

The owner chose per-lesson theme saves on confirmation. Leave series defaults, unselected lessons and the generation pipeline unchanged. PDF management belongs in the Resource Library.

Phase 0 proposals dated 2026-12-14. Append superseding decisions with rationale, affected tasks and migration impact.

| ID | Decision | Reason |
|---|---|---|
| D01 | Keep manual as default. Add opt-in templates and hybrid routing. | Preserve current scripts and limit model usage. |
| D02 | Permit Codex or Ollama for either enrichment task. | Model choice can change independently of hardware and lesson structure. |
| D03 | Disable automatic paid fallback. Require explicit permission for external processing. | Avoid unexpected cost and source disclosure. |
| D04 | Keep the manifest authoritative. Store worker progress separately. | Existing invalidation and approval rules remain in force. |
| D05 | Stop unattended processing after QA and preview. | Human verification, sign-off and publishing stay separate. |
| D06 | Start with one local worker and one render. | Simplifies recovery and avoids duplicate writes. Revisit after contention tests. |
| D07 | Hybrid planning stays deterministic. Limit rewriting to explanations and eligible Marathi narration. | Preserve official wording, options and answer reveals. Direct authoring remains an explicit separate choice. |
| D08 | Require HTTPS for remote Ollama and native Codex account authentication. | Avoid plaintext remote prompts and accidental fallback to an API key. Local loopback HTTP is supported. |


## Sprint 10 register

Required denotes an owner constraint for future work. Proposed entries require design review. Earlier D01–08 remain historical. The final column gives acceptance evidence to collect.

|ID and title|Status|Context|Decision|Alternative|Rationale|Consequence|Risk|Validation|
|---|---|---|---|---|---|---|---|---|
|D09 Runtime|Required|Existing CLI|Keep Python and local storage|Java rewrite or hosted service|Protect installed workflows|Maintain local backups|Disk loss|Restore synthetic project offline|
|D10 Authoring|Required|Restricted sources|Keep deterministic manual/template paths|Mandatory LLM|Control disclosure|Opt in per provider|Limited enrichment|Generate fixture without model|
|D11 Registry|Required|Levels vary|Evolve existing YAML|Parallel registry|Preserve references|Optional dimensions|Ambiguous defaults|Legacy and staged fixtures|
|D12 Intake|Proposed|Split job records|One ingestion policy for Fetch, upload and import|Per-channel rules|Consistent outcomes|Adapt workers|Lock contention|Race same input|
|D13 Identity|Proposed|Paths change|Stable IDs and SHA-256 deduplication with separate provenance|Path keys|Retain references|Reconcile bytes and catalog|Orphans|Interrupt and replay|
|D14 Scope|Proposed|Combined papers and shared books|One file with multiple associations|Physical copies|Avoid drift|Scope-aware lookup|Wrong subject|Inspect two views and one digest|
|D15 Migration|Required|Legacy paths in lessons|Preserve paths and preview changes|Bulk relocation|Protect user data|Compatibility reads|Stale indexes|Dry run, restore and repeat|
|D16 Presentation|Required|Mixed teaching intents|Separate layout from theme|One template per combination|Reuse pedagogy|Storyboard review|Clipping|Compare reveals across themes|
|D17 Evidence|Required|Conflicting keys|Record provenance and require human verification|Trust filenames|Avoid false answers|Park disputes|Wrong version|Reject mismatched set|
|D18 Rights|Required|Textbook reuse|Check permission and human crop verification|Attribution alone|Protect restricted material|Block unverified reuse|Stale crop|Change PNG and check invalidation|
|D19 Duration|Required target|Long lessons|Default 3–6 minutes and split by objective|Truncate content|Keep essential teaching|Review exceptions|Fragmentation|Time voiced segments and check coverage|
|D20 Authority|Required|Material changes|Human-only verification, signoff and approval, explicit publishing authorization|Auto-publish after QA|Protect channel|Reapproval on change|Stale approval|Mock deny after artifact edit|

## D21 Source catalog storage and configuration ownership

**Owner approved 2026-12-20.** This resolves the storage choice left open after Sprint 10.0. D13 identity and deduplication details still require design review.

- Context. Shared books and combined papers can serve several educational contexts. Static definitions and runtime evidence change at different rates.
- Decision. Retain YAML as the authority for static exam definitions and applicable resource requirements. Start with SQLite for dynamic source metadata, relative storage references, provenance and relationships between actual resources and configured scopes. PDF files stay on the local filesystem. No change to existing series, workflow or approval storage.
- Alternatives. Existing separate records require reconciliation across readers. A JSON catalog needs explicit concurrent write coordination. PostgreSQL requires server administration. Dual database support increases the test surface. Revisit PostgreSQL if measured needs justify it.
- Rationale and consequences. SQLite supports local transactional updates without a server. R-10.2B must read configuration independently of catalog availability. R-10.2D owns schema and recovery design. Avoid a second editable copy of exam definitions in the database.
- Risks and validation. SQLite cannot roll back a filesystem move. Test interrupted writes, duplicate ingestion, stale references after YAML changes and backup restoration. Confirm legacy configuration loads without database initialization.

## D22 Read-only examination registry

2026-12-20. Owner authorized the 10.2B reader scope. Keep existing folder references, optional stages and separate planning profiles under [D21](#d21-source-catalog-storage-and-configuration-ownership). The [reader](sprint-10/10.2B-registry.md) distinguishes repeated display names by stage. Synthesizing a default stage would assert unsupported exam structure. Review conflicts before downstream adoption.

## D23 Source master directory and destination ownership

2026-12-20. Owner reviewed the 10.2C five-case destination exercise and approved implementation. Keep shared board textbooks owned once under `boards/<board>/<level>/<medium>/<subject>/` (`board_book`) with exams referencing them rather than duplicating PDFs. Store combined multi-subject papers once at paper scope (`<exam>/<level>/<paper>/<kind>/...`) independent of subject order, and separate provisional, final and revised keys under `version-<v>` without inferring official authority. Keep destination planning read-only (`vlp.source_destinations`), check every path component for traversal, Windows reserved names, symlinks and reparse points, normalize new filenames to NFC `.pdf` while preserving original spellings, and distinguish SHA-256 `duplicate` from `conflict`. Wire `dashboard/sources_worker.py` to `legacy_subject_path` while preserving existing subject paths; defer SQLite catalog relationships and multi-channel ingestion to R-10.2D under [D21](#d21-source-catalog-storage-and-configuration-ownership).

## D24 Unified source catalog and promotion recovery

2026-12-20. Under [D21](#d21-source-catalog-storage-and-configuration-ownership), [source_catalog.py](../../src/vlp/source_catalog.py) separates physical file identity (`sources` keyed by stable `source_id` and unique `sha256`), many-to-many applicability (`source_scopes`), append-only channel history (`source_provenance`), and directed resource links (`source_relationships`, including `answers_for`, `solutions_for`, `supersedes`, `shared_with`, `derived_from`, `references`). Concurrent writers serialize via a catalog `FileLock` plus SQLite `BEGIN IMMEDIATE` and a two-phase `source_promotions` intent table (`promoting` -> atomic `.part` replace -> `sources` commit) so interrupted promotions reconcile cleanly on recovery without duplicate files or silent overwrites. Read-only queries (`create=False`) never initialize an empty database, and ingested answer documents default to `verification_status="unverified"`. `Fetch` adopted this catalog in [D25](#d25-fetch-discovery-rate-limiting-and-catalog-adoption), and `ingest`/dashboard uploads adopted it in [D26](#d26-manual-upload-bulk-preview-and-ingest-integration); answer-key linking, unified indexing and library UI adoption remain scoped to 10.2G–10.2J.

## D25 Fetch discovery, rate limiting, and catalog adoption

2026-12-20. Under [D23](#d23-source-master-directory-and-destination-ownership) and [D24](#d24-unified-source-catalog-and-promotion-recovery), [fetch.py](../../src/vlp/fetch.py) and [cli.py](../../src/vlp/cli.py) integrate with [exam_registry.py](../../src/vlp/exam_registry.py), [source_destinations.py](../../src/vlp/source_destinations.py) and [source_catalog.py](../../src/vlp/source_catalog.py):
- **Politeness and bounded retries**: `UrllibClient` tracks rate limits per host (`_last_by_host`), caps `Retry-After` waits via `max_retry_delay`, retries only transient errors (`TRANSIENT_HTTP_STATUSES` `{429, 500, 502, 503, 504}` and `TransportError("timeout")`) up to `max_retries`, preserves `_Guard` off-domain redirect rejection, and runs `catalog.reconcile()` on non-dry runs including `--resume`.
- **Year, medium and set gap matching**: `build_targets`, `_matching_local_files`, `_catalog_hits`, and `boards.resolve_exam_book_sources(..., medium=...)` require explicit year, set (`SET_KINDS`) and non-conflicting medium (`MEDIUM_SENSITIVE_KINDS`) so existing Set A or another medium never masks absent Set B. `FetchResult.missing_targets()` and `report()` (`still missing:`) surface unsatisfied gaps.
- **Combined papers vs ambiguity**: `_resolve_combined_paper()` routes multi-subject candidates to `scope="paper"` via `resolve_destination` and multi-scope `SourceCatalog` registration only when `exam_registry.load_level` identifies a single matching paper covering all candidates within `scope.subjects`; ambiguous papers, years or sets remain staged.
- **Authorities and key versions**: `AUTHORITIES` adds `supplementary_approved` (accepted for practice/notes across the 11 `FETCH_KINDS`), while `answer-keys` and `marking-schemes` remain restricted to `exam_authority`. `detect_version()` routes `provisional` and `revised` keys to `version-<v>` paths with `verification_status="unverified"`.
- **Indexing compatibility**: `vlp sources fetch` defaults `--index` to `True` with `--no-index` opt-out and records `indexing_status` in `SourceCatalog`; direct Python callers to `fetch()` preserve `index=False` by default for backward compatibility.

## D26 Manual upload, bulk preview, and ingest integration

2026-12-20. Under [D23](#d23-source-master-directory-and-destination-ownership), [D24](#d24-unified-source-catalog-and-promotion-recovery) and [D25](#d25-fetch-discovery-rate-limiting-and-catalog-adoption), [ingest.py](../../src/vlp/ingest.py), [cli.py](../../src/vlp/cli.py), [source_jobs.py](../../src/vlp/dashboard/source_jobs.py), [sources_worker.py](../../src/vlp/dashboard/sources_worker.py), [app.py](../../src/vlp/dashboard/app.py), and [planner.js](../../src/vlp/dashboard/static/js/planner.js) unify manual PDF uploads, CLI `ingest`, and `Fetch` intake:
- **Two-step preview before confirmation**: `/api/sources/upload` validates `%PDF-` / PyMuPDF / page bounds and stages PDFs in `sources/inbox/dashboard/<id>/`, returning classification and planned destination (`build_upload_preview`, `inspect_source`). Operators can edit detected classification via `POST /api/sources/preview` before committing via `POST /api/sources/batch/confirm`.
- **Resource scope over UI selection**: `build_upload_preview` and `sources_worker` route by actual PDF content/metadata and `exam_registry.load_level` (combined `paper` scope, `board_book` via `read_exam_book_sources`, or matching paper/subject) and fall back to the active series only when no specific subject/paper is detected. Uploaded items always enter `SourceCatalog` with `verification_status="unverified"`.
- **Cooperative partial batch cancellation and failed-only retry**: `POST /api/sources/batch/cancel` cancels only `uploaded`/`queued` items and removes their staged copies while `sources_worker.process_batch` checks cancellation between items, preserving committed `ready` files. `POST /api/sources/batch/retry` resets only `failed` items.
- **S10-04 Windows rejection drain**: `reject_upload()` drains bounded request payloads (`<= 1 MiB`) and flushes across all pre-body rejections in `upload_source()` so Windows loopback clients receive clean HTTP `400`/`403`/`413`/`415` JSON rather than `WinError 10053`.

## D27 Answer document associations and human review

2026-12-20. [10.2G](sprint-10/10.2G-answer-links.md) uses explicit catalog IDs and matching paper and subject scopes. A relationship alone carries no verification. Store human transcriptions by medium and paper family, with a complete review history inside the subject's key JSON. Require exam-authority Fetch evidence and a final or revised release. Preserve the active key until a human explicitly replaces it. Withhold disputed questions without falling back to an older answer. Keep legacy references separate. The owner requested implementation directly. These conservative policy choices were made during implementation.

## D28 Page checkpoints and index publication

2026-12-20. [10.2H](sprint-10/10.2H-indexing.md) uses one index per physical subject, paper or board-book folder. Retain the four existing top-level fields. Store extraction metadata on documents and pages. Bind page checkpoints to the PDF digest, physical page and extraction recipe. Checkpoint assets before publishing their page and atomically replace the index after validating all inputs. Research validates current bytes before serving new-format records. Keep prior cache directories for recovery.

The owner requested implementation following the exercise. The initial review threshold is a minimum OCR word score below 80, with missing or damaged text also flagged. It remains uncalibrated on real exam papers. OCR stays local and opt-in. Question candidates, images and vector regions require human review. Extraction never verifies a figure, answer or reuse licence.

## D29 Examination Resource Library and readiness model

2026-12-21. [10.2I](sprint-10/10.2I-library.md) turns `#sources` into a read-only projection ([library.py](../../src/vlp/dashboard/library.py), [library.js](../../src/vlp/dashboard/static/js/library.js)) across `SourceCatalog`, uncatalogued legacy PDFs (parsing path and filename year/set/medium tags), `SourceStore` upload jobs (`list(series=None)`), `index.json` freshness/assets, and saved Fetch `run.json` history/gaps.
- **No fabricated readiness denominator**: Report exact counts (`known`, `ready`, `missing`, `failed`) without inventing expected exam totals or percentages. `ready` means indexed for local search; answer verification and reuse rights stay separate human gates.
- **Single combined identity**: Multi-subject resources retain one `source_id` with multiple `scopes`, matching consistently across all 12 views and 15 metadata filters.
- **Integrity-checked previews and read-only safety**: `GET /api/library` opens SQLite stores with `create=False` and validates migration versions. `GET /api/library/preview` verifies relative path confinement and SHA-256 digests before serving PNG pages or extracted `.vlp-pages/*.png` assets.
- **Reclassification and retry**: Staged/failed uploads expose inline reclassification (`POST /api/sources/preview` including `exam` and `level`/`class`) and retry (`POST /api/sources/process/<id>/retry`, incrementing `retry_count`).

## D30 In-place legacy source migration and backup rollback

2026-12-21. [10.2J](sprint-10/10.2J-migration.md) implements [source_migration.py](../../src/vlp/source_migration.py) and `vlp sources migrate` to inventory and register legacy `sources/` PDFs (flat subject trees, paper-level folders, and flat `boards/` folders) **in place** into `SourceCatalog` using `ingestion_method="migration"`, `source_authority="unknown"`, and `verification_status="unverified"`.
- **No relocation or mutation of existing files**: PDFs, lesson JSONs, series YAMLs, existing `index.json` files, answer-key JSONs, and `.verification.json` files are never moved, renamed, overwritten, or deleted.
- **Read-only dry run**: `plan_migration()` uses `SourceCatalog(..., create=False)` and creates no SQLite DB or backup files.
- **Backup and rollback**: Before mutating an existing catalog, `backup_catalog()` saves a consistent `sqlite3.Connection.backup()` snapshot; any error mid-run calls `rollback_migration()` to restore the prior snapshot (or remove a newly created DB).
- **Idempotency and conflicts**: Re-running returns `already_registered` with identical `source_id`s and zero duplicate provenance rows; digest mismatches and duplicate bytes across distinct paths are reported as conflicts while preserving every file on disk.

## D31 Cross-topology validation and evidence separation

2026-12-21. [10.2K](sprint-10/10.2K-validation.md) validates the completed source engine (`10.2B`–`10.2J`) across all six examination topologies (single-paper, multi-paper, subject-specific, multi-stage, combined paper, and shared textbook) in [test_cross_exam_e2e.py](../../tests/test_cross_exam_e2e.py), enforcing five strictly separated evidence tiers: automated fixtures, read-only real configuration validation (`15` levels, `5` known `S10-05` conflicts), read-only real PDF inventory (`103` PDFs indexed, `0` unindexed), previously recorded live provider checks (`10.2A`), and human-only educational review.
- **Registry paper/stage fallback in Fetch**: `_match_registry_paper()` in [fetch.py](../../src/vlp/fetch.py) matches unique non-numeric registry paper IDs (such as `theory`/`practical`) or stage tokens (`stage-1`/`stage-2`) when heuristic `paper-<n>` detection finds none, and flags multiple matches as ambiguous rather than guessing.
- **Evidence honesty**: Synthetic fixture passes never close live portal reachability constraints (e.g. AISSEE HTTP `403`, MSCE JS SPAs) or human-owned gates (answer-key verification, figure verification/reuse terms, OCR threshold calibration, episode signoff/approval).

## D32 Unknown remote upload outcomes and queue controls

2026-12-21. `R-10.1B` hardens upload retries and unifies Activity/Upload Queue controls without altering any human approval, signoff, or privacy gate.
- **Unknown remote outcome vs. safe resumable failure**: In [publish_worker.py](../../src/vlp/dashboard/publish_worker.py) and [artifacts.py](../../src/vlp/dashboard/artifacts.py), a resumable checkpoint with `session_uri` and **no** confirmed `video_id` is classified as `unknown_outcome` (`OUTCOME_UNKNOWN`) because the remote insert may have succeeded before the response dropped. `retry_episodes()` strictly excludes `unknown_outcome`, blocking blind duplicate `videos.insert` calls until a human checks YouTube Studio. When `video_id` is already recorded (e.g. thumbnail/caption step failed post-insert), the episode remains safely resumable as `failed`.
- **Pre-pagination queue controls and grouped activity**: `showQuota` in [views.js](../../src/vlp/dashboard/static/js/views.js) reuses `list-controls.js` for search, filter, sort, pagination (`10/25/50/100`), pre-pagination status counts, and persisted cross-page selection. [publish.js](../../src/vlp/dashboard/static/js/publish.js) groups upload job results by lesson while preserving open `<details>` history across 10s polls.

## D33 Video theme management and stale render detection

2026-12-21. `R-10.1C` adds dashboard management of video visual themes without adding dependencies or touching existing rendered videos.
- **Recorded rendered theme**: [pipeline.py](../../src/vlp/pipeline.py) records `theme` in `chunks/manifest.json` and `manifest["stitched"]`.
- **Override precedence & safe writes**: [themes.py](../../src/vlp/dashboard/themes.py) reuses `vlp.render.theme.resolve_theme` (`lesson > series > style > default`), validates against `check_theme()`, edits only the top-level `theme:` line in series YAML (preserving comments via PyYAML), protects `uploaded` lessons (`409`), and caches PNG gallery previews rendered by `vlp.render.gallery.render_scene`.
- **Stale detection & reapproval**: Comparing `selected_theme` against `rendered_theme` and the render hash key flags `render_stale` and `needs_reapproval` while keeping previous `final.mp4` intact. Re-rendering through the pipeline already rolls back to `reviewed`, requiring fresh QA and human approval.
- **Oversized control drain**: `do_POST()` in [app.py](../../src/vlp/dashboard/app.py) routes body-limit rejections through `reject_upload(..., content_type="text/plain")` to eliminate the Windows loopback `WinError 10053` seen on `POST /pause`.

## D34 Structured workspace import and narration reuse

2026-12-21. R-10.1D. Owner requested direct proposal and implementation.

- The Planner accepts one lesson JSON with a matching episode ID and its referenced still PNGs. The browser sends file contents. Server paths, imported render manifests, approval records and external audio caches are outside this contract. Finished media stays in the existing import flow.
- The project lock, queue revision and episode state protect the destination. Stage and review first, link new assets, then publish the JSON with a create-only hard link. A simultaneous file creation fails without replacement. Ordinary failures roll back newly linked assets. A process crash between links may leave an asset folder for inspection.
- Generate audio starts the existing single-episode workflow with Edge after confirmation. Render identity includes the provider and style. The local phrase cache keys resolved text, provider, voice, rate, pitch, volume, style and lift. Editing one phrase can reuse other phrases even on the same slide. QA and human gates remain in force.

## D35 Dashboard stabilization

2026-12-21. R-10.1E. Keep the Planner page contract at 10, 25, 50 or 100 rows with selections keyed by episode. Build crop controls on expansion and request placement only on demand. Wrapping labels and images keeps Marathi warnings visible on phones. If a crop fails to load, show the source check and leave the assignment intact.

## D36 Opt-in syllabus mapping and stale evidence checks

2026-12-21. `R-10.3` maps source-backed syllabus objectives to template slides without fabricating weights or silently dropping unparseable lines.
- **Opt-in mapping file**: `templates/<series>.syllabus.json` references one local UTF-8 `.txt`/`.md` or text-layer `.pdf` under `syllabus/`, numbered objectives with optional printed weights (`weight: None` when absent), DAG prerequisites (`TopologicalSorter`), and per-slide evidence paths/pages under `sources_root`.
- **Fail-loud validation & invalidation**: Duplicate IDs, missing parents, weights `> 100%`, cycles, missing pages, or stale SHA-256 digests block generation/review and downgrade coverage back to `Planned`/`Generated` while preserving existing files and all human approval gates.
- **Separate from R-10.4**: Contextual slide layout families (`teaching.py`, `test_teaching_layouts.py`) remain staged for `R-10.4`.

## D37 Contextual educational slide layout families

2026-12-21. `R-10.4` assigns one of three reusable layout families based on teaching intent *before* any theme, font, or colour is resolved.
- **Three layout families**: [teaching.py](../../src/vlp/teaching.py) maps `reading`/`poem`/`story`/`vocabulary`/`comprehension` to `illustrated_classroom` (`text`), `concept`/`worked_example`/`demonstration` to `concept_board` (`steps`/`flow`), and `practice`/`mcq`/`layout="question"` to `exam_challenge`.
- **Fail-loud validation & theme independence**: `teaching.prepare()` rejects `figure_layout="full"` on concept boards and unsupported intents; [lesson.py](../../src/vlp/lesson.py) validates that declared `layout_family` matches slide structure and excludes `teaching_intent`, `layout_family`, and `objective_refs` from rendered-text checks. Switching themes preserves identical cue sequences and progressive reveals.
- **Owner storyboard review**: Visual storyboard signoff stays with the owner alongside existing human-only gates.

## D38 Four-stage visual asset trace and text-only rights fallback

2026-12-21. `R-10.5` adds [visual_assets.py](../../src/vlp/visual_assets.py) on top of [image_mapping.py](../../src/vlp/image_mapping.py) to make crop visibility auditable without relaxing any human-only figure verification or reuse-rights gate.
- **Four-stage trace**: `trace_assets()` reports `source -> chosen_slide -> projection -> rendered_frame` read-only, verifying `chunks/manifest.json` and `final.mp4` SHA-256 alignment before marking `visible_in_render: True`.
- **Fail-closed fallback**: Unverified (`unverified_or_missing_rights`), missing/stale (`missing_or_stale_asset`), or unassigned/changed crops always fall back to `text_only` — never decorative filler imagery.
- **Poem stanza integrity**: `check_poem_integrity()` flags blank or ellipsis-truncated lines on `teaching_intent == "poem"` slides without altering dialect wording.
- **S10-02**: Synthetic trace and frame verification passed; real-episode human verification against actual rendered frames remains tracked in `S10-02`.

## D39 Objective-based lesson segmentation and timed MP4 interactivity

2026-12-21. `R-10.6` adds [lesson_segmentation.py](../../src/vlp/lesson_segmentation.py) to split long topics before orchestration instead of omitting educational content.
- **Default 3–6 minute target & exception policy**: `TARGET_MIN_SECONDS = 180.0`, `TARGET_MAX_SECONDS = 360.0`. Short complete topics return 1 part with `duration_exception="short_complete"` (never padded); indivisible segments exceeding `target_max` return `single_segment_over_target` (never truncated).
- **Zero omissions & objective coverage**: Contiguous slides are grouped by `objective_refs` / `section_id`, each part receives a `hook` intro, `recap`, `coverage_objectives`, and `teaching.classify()` layout assignment.
- **MP4 interactivity contract**: Every part records `interactivity_mode="timed_prompts_and_reveals"` (narrated prompts, countdowns, and progressive reveals — not clickable UI).

## D40 Multi-format practice without invented options or unverified rubrics

2026-12-21. `R-10.7` adds [practice.py](../../src/vlp/practice.py) to model six examination assessment formats honestly without inventing MCQ options or overriding disputed/missing keys.
- **Format-strict validation**: `mcq` requires at least 2 real options; `descriptive`, `math_solution`, `practical`, `drawing`, and `model_answer` reject invented `options`.
- **Withheld answers & rubric authority**: `disputed` and `missing` items set `answer_withheld=True` and `needs_review=True` (`disputed` rejects any non-null `answer`). Rubrics and model answers require `rubric_authority="exam_authority"` to clear `needs_review`.

## D41 Combined educational QA gate and blocking severities

2026-12-21. `R-10.8` adds [educational_qa.py](../../src/vlp/educational_qa.py) as a read-only release gate combining technical QA with educational integrity checks across three severities:
- **`blocking` (`release_allowed=False`)**: `qa_failed`, `layout_overflow`, `missing_glyphs`, `answer_key_conflict`, `unverified_or_blocked_asset`, `stale_syllabus_evidence`, and `interrupted_job_recovery`.
- **`review` (human signoff required)**: `disputed_or_missing_answer`, `poem_stanza_issue`, and `ocr_low_confidence`.
- **`info`**: `duration_exception` (e.g. `short_complete`).
Passing `educational_qa` never replaces human-only `signoff`, `approve`, figure verification, or answer verification gates.

## Source review rollout candidate

Proposed for qualification only. Start in shadow mode, preserve teacher sign-off and require measured accuracy before increasing automation. See [configuration and rationale](../SOURCE_REVIEW.md).
