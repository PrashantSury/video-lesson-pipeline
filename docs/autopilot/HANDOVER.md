# Development handover

## Sprints 13-18 local review (23 Dec 2026)

Read [current checkpoint](../NEXT_TASK.md), [test evidence](PROGRESS.md) and [remaining gaps](KNOWN_ISSUES.md). Base main f74eb1c includes the Sprint 18 push. Supply expected scope IDs independently of submitted results. Missing workload, missing comparison evidence, or mismatched reviewed and passing revisions prevent universal qualification.

## VLP 2.0 execution plan (22 Dec 2026)

Start at [NEXT_TASK](../NEXT_TASK.md) and [19 — Execution plan](../vlp-2.0/19-execution-plan.md). Current step A-READY-01 (baseline CI stabilization proposal and readiness). No Sprint 11/12 or repeat of completed Phase A docs. GitHub run 51132916325 on `a1f9ec53` failed two theme-default pytest assertions across all four jobs; predecessor red too. See V2-PREFLIGHT-01; intended default/root cause unresolved, no runtime fix authorized. Read-only scoped Wave 1 evidence may continue. Obtain approval for stabilization if necessary and green baseline; A-READY-02–06 and owner Phase B approval precede B1. Then B1–B4, C1–C4, D1–D4, E1–E4, F1–F4 in owning sprints with accepted phase exits. No separate implementation dependencies. No local test run (no checkout; Git HTTPS certificate error); doc update only.

## Sprint 13.4 — Consolidated roadmap (22 Dec 2026)

Owner-directed removal of standalone Sprints 11/12, all 13 requirement groups transferred ([mapping](../vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md)). Before Sprint 14: scoped R-11.1/2 readiness and prior Q132/Q133 gates; 14 content, 15–16 visual/audio/representative pilots, 17 editor/UX, 18 all-exams/QA/performance/security/operational release. Former source specs/ledger/checklist stay for evidence, not independent work. Phase E editor design approval pending, Phase B not approved. No runtime tests/no checkout; direct Git HTTPS cert failure. Docs only.

## Sprint 13.3 — Syllabus-driven content readiness (2026-12-22)

Base `c7c252e`; [five-reference/code audit and Q133](../vlp-2.0/phase-a/10-sprint-13.3-syllabus-driven-content.md) + [Sprint 14 gate](../vlp-2.0/phase-a/06-phase-b-readiness-prompt.md). Owner confirms IQ syllabus PDF available but dedicated govt book absent; no PDF inspected. Existing auto exam generation is textbook-based; D36 syllabus mapping and generic intelligence template do not establish textbookless content intelligence. Proposal: per-objective source mode A/B/C, reviewed concept/rule banks, generated vs official evidence, P5a/b/c classification/number/letter sequence validations, original diagram/voice checks, actual baseline failure recorded rather than fabricated. Owner to verify exact source/edition/profile and banks, approve mode/schema/rubric/review strategy and Wave 1; preserve Sprint 13.2 evidence, non-IQ strategies, V2-D3 and all human gates. No approved runtime work, no actual audio/teacher result, no local checkout; Git HTTPS cert failure, runtime suite not run. Documentation checks and remote SHA separate.

## Sprint 13.2 — Four VLP videos audited (2026-12-22)

[Evidence audit](../vlp-2.0/phase-a/09-sprint-13.2-video-audit.md) and [updated Sprint 14 gate](../vlp-2.0/phase-a/06-phase-b-readiness-prompt.md). Base: `047863a`. Q132-01–08 proposed to require ordered source-unit coverage, richer contextual explanation, objective-specific practice, beat pacing, actual visual placement, voice and artifact regression. Marathi examples are not universal subject evidence; other strategies remain required. Owner must retrieve matching generation/source/profile/QA/voice artifacts, verify syllabus, review Q132 and Wave 1 candidates, approve rubric/schema before Phase B. No runtime tests run, no local checkout, Git HTTPS failed cert verification. Docs-only; no new dependencies or source/workflow/gate changes. No Sprint 14 approval or measured quality improvement.

## Sprint 13.1 — Documentation correction (2026-12-22)

[Review](../vlp-2.0/phase-a/08-sprint-13.1-review.md) · [Matrix](../vlp-2.0/phase-a/07-syllabus-coverage-matrix.md) · [Readiness](../vlp-2.0/phase-a/06-phase-b-readiness-prompt.md). This supersedes the previous readiness status below: Phase A document delivery complete, official syllabus reconciliation and matched voiced baselines/sign-off pending. Do not start Sprint 14 without explicit approval. Standalone Sprints 11/12 subsequently retired per [13.4](../vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md); all mandatory all-exam validation closes in 18.

## Sprint 13 — VLP 2.0 Phase A Handover (2026-12-22)

- **Status:** Complete (docs, measurements, storyboards, PoC plan, and [R-13 learning note](../engineering-learning/sprint-notes/R-13.md)); awaiting owner sign-off before Sprint 14 (Phase B).
- **Decisions recorded:** V2-D1 (P0 mapped to Sprints 13–18), V2-D2 (`ref1.mp4` & `ref2.mp4` confirmed), V2-D3 (₹0 paid cloud AI; free open-source tools + local open-weight LLMs via Ollama/`llama.cpp` with deterministic fallback).
- **Next gate:** Review [Phase A Index](../vlp-2.0/phase-a/README.md) and sign off on [Phase B Readiness](../vlp-2.0/phase-a/06-phase-b-readiness-prompt.md).

## P0 VLP 2.0 documentation baseline (2026-12-22)

Documented [VLP 2.0 — Content Intelligence & Rich Video Generation](../vlp-2.0/README.md) as the highest-priority initiative (Proposed). Documentation only; no production code, dependencies or workflows changed. Existing sprint items are kept and marked deferred, dependent or parallel in the [roadmap](../ROADMAP.md). Next: owner review, then [Phase A](../vlp-2.0/18-phase-a-implementation-prompt.md) after approval.


The [Planner confirmation update](../dashboard/HANDOVER.md#planner-video-confirmation) is a separate owner-approved dashboard change. Former all-exam requirements now transferred to VLP 2.0; implementation pending.

[Roadmap](../ROADMAP.md) · [Active task](../NEXT_TASK.md) · [Current ledger](../autopilot/sprint-10/PROGRESS.md)

## R-10.8 Educational quality assurance and stabilization (Sprint 10 complete)

Implemented and tested [educational_qa.py](../../src/vlp/educational_qa.py) ([D41](DECISIONS.md#d41-combined-educational-qa-gate-and-blocking-severities), [learning](../engineering-learning/sprint-notes/R-10.8.md)). Combines technical QA with educational checks (`blocking` / `review` / `info`) and verifies blocked release on clipped Marathi (`overflow`/`missing_glyphs`), wrong answer key, unverified asset, stale syllabus evidence, and interrupted/uncertain bulk job recovery (`retry_episodes()` excludes `unknown_outcome`). 12-suite Sprint 10 regression (`test_sprint10_8_educational_qa.py`, `test_sprint10_7_practice.py`, `test_sprint10_6_segmentation.py`, `test_sprint10_5_visual_assets.py`, `test_sprint10_image_mapping.py`, `test_teaching_layouts.py`, `test_syllabus.py`, `test_sprint10_1b_activity_queue.py`, `test_sprint10_1c_themes.py`, `test_cross_exam_e2e.py`, `test_dashboard.py`, `test_dashboard_views.py`): `84 passed, 1 skipped` (`test_dashboard.py:257` symlinks unavailable); `node tests/dashboard_ui.mjs`, `ruff check src tests`, and `mypy src/vlp` (107 files) passed. **All Sprint 10 items (`10.0`, `10.1A–E`, `10.2A–K`, `10.3–10.8`) are now implemented and tested.** Remaining owner/human items: `10.4` storyboard review, `S10-01` external live portal limits, `S10-02` real-frame crop check, and `S10-05` registry/profile review for Sprint `11.1`/`11.2`. Preserve local Marathi series YAML edits.

## R-10.7 Competitive examination practice

Implemented and tested [practice.py](../../src/vlp/practice.py) ([D40](DECISIONS.md#d40-multi-format-practice-without-invented-options-or-unverified-rubrics), [learning](../engineering-learning/sprint-notes/R-10.7.md)). Models six assessment formats (`mcq`, `descriptive`, `math_solution`, `practical`, `drawing`, `model_answer`) with fail-loud validation: rejects invented options on non-choice formats, withholds `missing`/`disputed` answers, and keeps non-`exam_authority` rubrics/model answers flagged `needs_review`. Verified with `pytest` (`test_sprint10_7_practice.py`: `2 passed in 0.10s`), `ruff check src tests`, and `mypy src/vlp` (106 files). Preserve local Marathi series YAML edits. Next is [Sprint 10.8](../NEXT_TASK.md) (Educational quality assurance and stabilization — final Sprint 10 item).

## R-10.6 Automatic educational video generation

Implemented and tested [lesson_segmentation.py](../../src/vlp/lesson_segmentation.py) ([D39](DECISIONS.md#d39-objective-based-lesson-segmentation-and-timed-mp4-interactivity), [learning](../engineering-learning/sprint-notes/R-10.6.md)). Segments long topics (> 6 min) by `objective_refs` / `section_id` into numbered 3–6 min parts with intro `hook`, preserved teaching slides (zero omissions), timed prompts, `recap`, `coverage_objectives`, `teaching.classify()` layout assignment, and `interactivity_mode="timed_prompts_and_reveals"`. Short complete topics stay unpadded with `duration_exception="short_complete"`. Verified with `pytest` (`test_sprint10_6_segmentation.py`, `test_teaching_layouts.py`, `test_syllabus.py`: `18 passed in 5.88s`), `ruff check src tests`, and `mypy src/vlp` (105 files). Preserve local Marathi series YAML edits. Next is [Sprint 10.7](../NEXT_TASK.md) (Competitive examination practice).

## R-10.5 Educational visual assets

Implemented and tested [visual_assets.py](../../src/vlp/visual_assets.py) ([D38](DECISIONS.md#d38-four-stage-visual-asset-trace-and-text-only-rights-fallback), [learning](../engineering-learning/sprint-notes/R-10.5.md)). Adds read-only 4-stage crop tracing (`source -> chosen_slide -> projection -> rendered_frame`), fail-closed `text_only` fallback for unverified/missing/stale/unassigned crops (no decorative filler), and poem stanza integrity checks without altering dialect wording. Verified with `pytest` (`test_sprint10_5_visual_assets.py`, `test_sprint10_image_mapping.py`: `28 passed in 3.31s`), `ruff check src tests`, and `mypy src/vlp` (104 files). Keep `S10-02` open for human check on real rendered episode frames. Preserve local Marathi series YAML edits. Next is [Sprint 10.6](../NEXT_TASK.md) (Automatic educational video generation).

## R-10.4 Contextual educational slide designs

Reviewed and completed Codex's local `10.4` implementation ([D37](DECISIONS.md#d37-contextual-educational-slide-layout-families), [learning](../engineering-learning/sprint-notes/R-10.4.md)). Added [teaching.py](../../src/vlp/teaching.py) (`illustrated_classroom`, `concept_board`, `exam_challenge`), wired `classify()` / `prepare()` in [template.py](../../src/vlp/script/template.py) and [exam_lesson.py](../../src/vlp/exam_lesson.py), added metadata key exclusions and `layout_family` validation in [lesson.py](../../src/vlp/lesson.py), and verified cross-theme progressive reveals (`chai_hybrid` vs `chai_dark`, zero overflow, zero missing glyphs) in [test_teaching_layouts.py](../../tests/test_teaching_layouts.py). Verified with `pytest` (`test_teaching_layouts.py`, `test_syllabus.py`, `test_exam_lesson.py`: `25 passed in 10.29s`), `ruff check src tests`, and `mypy src/vlp` (103 files). Owner storyboard review remains pending. Preserve local Marathi series YAML edits. Next is [Sprint 10.5](../NEXT_TASK.md) (Educational visual assets).

## R-10.3 Syllabus-driven educational content engine

Reviewed and completed Codex's local `10.3` implementation ([D36](DECISIONS.md#d36-opt-in-syllabus-mapping-and-stale-evidence-checks), [learning](../engineering-learning/sprint-notes/R-10.3.md)). Added [syllabus.py](../../src/vlp/syllabus.py) and [test_syllabus.py](../../tests/test_syllabus.py) with opt-in `templates/<series>.syllabus.json` mapping, numbered/Devanagari extraction, unknown-weight preservation, prerequisite cycle detection (`TopologicalSorter`), PDF/text page validation, stale checksum invalidation across [pipeline.py](../../src/vlp/pipeline.py), [inputs.py](../../src/vlp/dashboard/inputs.py), and [repairs.py](../../src/vlp/orchestrator/repairs.py), Planner coverage panel ([planner.py](../../src/vlp/dashboard/planner.py), [planner.js](../../src/vlp/dashboard/static/js/planner.js)), and [TEMPLATES.md](TEMPLATES.md#optional-syllabus-coverage) docs. Verified with `pytest` (`test_syllabus.py`, `test_exam_lesson.py`, `test_sprint3_planner_handover.py`: `39 passed in 16.69s`), `node tests/dashboard_ui.mjs`, `ruff check src tests`, and `mypy src/vlp` (103 files). Kept `10.4` working-tree files (`src/vlp/teaching.py`, `tests/test_teaching_layouts.py`, `src/vlp/script/template.py`, `src/vlp/exam_lesson.py`, `src/vlp/lesson.py`) and local Marathi series YAML untouched. Next is [Sprint 10.4](../NEXT_TASK.md).

## R-10.1E Dashboard stabilization

Keep the Planner page contract at 10, 25, 50 or 100 rows with selections keyed by episode. Build crop controls on expansion and request placement only on demand. Wrapping labels and images keeps Marathi warnings visible on phones. If a crop fails to load, show the source check and leave the assignment intact. Windows Chrome with 101 synthetic lessons at 360 and 1440 px passed page navigation, retained selection, Marathi warning, crop and placement checks. Node DOM harness passed. The browser fixture substitutes generated images for private material. Phone dimensions were emulated. Page size bounds the rendered list, while the server still scans series state. Next is [Sprint 10.3](../NEXT_TASK.md).

## Sprint 10.1D - audio generation and workspace import

The Planner stages a lesson and its referenced PNGs in a temporary directory, reviews them, then publishes the JSON last without replacing files. Existing graph reconciliation and local TTS keys handle silent-to-voice rendering and selective reuse. The synthetic render test observed exactly one synthesis after a one-line Marathi edit. Three focused tests and the dashboard UI harness passed. See [test evidence](../autopilot/TESTING.md#r-101d-audio-and-workspace-acceptance) and [limits](../autopilot/KNOWN_ISSUES.md#r-101d-workspace-limits). Full Windows pytest with a fresh short `--basetemp` passed 1,299 tests with six environment skips. Default temp paths exceeded Windows limits in the same four source catalog tests before and after the change. External speech was not exercised. Preserve local Marathi YAML changes. Next is [10.1E](../NEXT_TASK.md).

[Sprint 10.1C](sprint-10/REQUIREMENTS.md#101c--theme-management-and-re-rendering) implemented and tested ([D33](DECISIONS.md#d33-video-theme-management-and-stale-render-detection), [learning](../engineering-learning/sprint-notes/R-10.1C.md)). Recorded `theme` in `chunks/manifest.json` and `manifest["stitched"]` in [pipeline.py](../../src/vlp/pipeline.py). Added [themes.py](../../src/vlp/dashboard/themes.py) (zero new dependencies, reusing PyYAML + `vlp.render.gallery.render_scene`) with `list_themes()`, cached `render_theme_preview()`, `episode_theme_status()` (`lesson > series > style > default`, stale render & reapproval detection), `set_series_theme()` (comment-preserving line update), and `set_lesson_theme()` (protects `uploaded` lessons). Wired `GET /api/themes`, `GET /api/themes/preview/<name>`, `POST /api/themes/series`, and `POST /api/themes/lesson` in [app.py](../../src/vlp/dashboard/app.py), routed oversized `do_POST` rejections through `reject_upload(..., content_type="text/plain")` to fix Windows loopback `WinError 10053`, and replaced the hardcoded 4-theme dropdown in [views.js](../../src/vlp/dashboard/static/js/views.js) (`showChunks`) with the live theme gallery, selectors, and stale/reapproval status. Verified with `pytest` (`test_sprint10_1c_themes.py`, `test_dashboard_views.py`, `test_dashboard.py`: `26 passed, 1 skipped` — `test_dashboard.py:257` symlinks unavailable), `node tests/dashboard_ui.mjs`, `ruff check src tests`, and `mypy src/vlp` (100 files). Preserve local Marathi series edits. Next is [R-10.1D](../NEXT_TASK.md) (Audio generation and workspace import).

[Sprint 10.1B](sprint-10/REQUIREMENTS.md#101b--activity-and-upload-queue) implemented and tested ([D32](DECISIONS.md#d32-unknown-remote-upload-outcomes-and-queue-controls), [learning](../engineering-learning/sprint-notes/R-10.1B.md)). Added `unknown_outcome` / `OUTCOME_UNKNOWN` in [publish.py](../../src/vlp/dashboard/publish.py) and `_has_unknown_upload_outcome()` in [publish_worker.py](../../src/vlp/dashboard/publish_worker.py) so a lost response after opening a `session_uri` without a confirmed `video_id` blocks blind retry (`retry_episodes()` excludes `unknown_outcome`), while post-insert failures with a known `video_id` stay safely resumable as `failed`. Exposed `has_checkpoint`, `outcome_uncertain`, and `eligible` in [artifacts.py](../../src/vlp/dashboard/artifacts.py). Upgraded `showQuota` in [views.js](../../src/vlp/dashboard/static/js/views.js) to reuse `list-controls.js` (pre-pagination counts, search, filter, sort, pagination `10/25/50/100`, persisted UI state and cross-page selection) and updated [publish.js](../../src/vlp/dashboard/static/js/publish.js) to group upload activity by lesson with `<details>` history preserved across 10s polls. Verified with `pytest` (`test_sprint10_1b_activity_queue.py`, `test_sprint5_approved_upload.py`, `test_dashboard_publish.py`, `test_dashboard_views.py`, `test_dashboard.py`: `73 passed, 1 skipped` — `test_dashboard.py:257` symlinks unavailable), `node tests/dashboard_ui.mjs`, `ruff check src tests`, and `mypy src/vlp` (99 files). Keep S10-01 open for external live portal coverage limits and S10-05 for `11.1`/`11.2`. Preserve local Marathi series edits. Next is [R-10.1C](../NEXT_TASK.md) (Theme management and re-rendering).

[Sprint 10.2K](sprint-10/10.2K-validation.md) implemented and tested ([D31](DECISIONS.md#d31-cross-topology-validation-and-evidence-separation), [learning](../engineering-learning/sprint-notes/R-10.2K.md)). Added [test_cross_exam_e2e.py](../../tests/test_cross_exam_e2e.py) covering six examination topologies (`single_paper`, `multi_paper`, `subject_specific`, `multi_stage`, combined paper + `answer_links`, and shared textbook across two exams) through `load_level` → `Fetch` → `index.json` → `CLI ingest` → `Dashboard upload` → `migration --dry-run` → `library()` identity invariance. Added `_match_registry_paper()` in [fetch.py](../../src/vlp/fetch.py) so multi-stage exams with non-numeric paper IDs (`theory`/`practical`) or stage tokens resolve cleanly without staging. Read-only checks on the workspace confirmed 15 configured levels loaded (5 known `S10-05` conflicts) and 103 real PDFs (`86` board books, `17` subject PDFs; `103` indexed, `0` unindexed). Focused pytest (`test_cross_exam_e2e.py`, `test_source_migration.py`, `test_source_catalog.py`, `test_source_destinations.py`, `test_dashboard_library.py`, `test_ingest.py`, `test_fetch.py`, `test_page_extraction.py`, `test_answer_links.py`): `165 passed, 1 skipped` (`test_source_destinations.py:161` linked folders unavailable); `ruff check src tests` and `mypy src/vlp` (99 files) passed. Live portal limits remain documented in S10-01 and S10-05 remains open for `11.1`/`11.2`. Preserve local Marathi series edits. Sprint `10.2` is complete; next is [R-10.1B](../NEXT_TASK.md) (Activity and upload queue) per owner execution order (`R-10.1B–10.1E` → `R-10.3–10.8`).

[Sprint 10.2J](sprint-10/10.2J-migration.md) implemented and tested ([D30](DECISIONS.md#d30-in-place-legacy-source-migration-and-backup-rollback), [learning](../engineering-learning/sprint-notes/R-10.2J.md)). Added [source_migration.py](../../src/vlp/source_migration.py) and `vlp sources migrate` (`--dry-run`, `--json`, `--catalog`, `--backup-dir`, `--rollback`) to inventory and register legacy subject, paper, and shared board PDFs in place into `SourceCatalog` without moving or modifying any PDF, lesson JSON, series YAML, `index.json`, key JSON, or verification file. Includes `sqlite3.Connection.backup()` pre-migration snapshot, automatic rollback on mid-run failure, conflict preservation (`path_digest_mismatch`, `duplicate_bytes_in_legacy_tree`), and strict idempotency (`already_registered`). Focused pytest (`test_source_migration.py`, `test_source_catalog.py`, `test_source_destinations.py`, `test_dashboard_library.py`, `test_ingest.py`, `test_fetch.py`, `test_page_extraction.py`, `test_answer_links.py`): `160 passed, 1 skipped` (`test_linked_folder` unavailable in sandbox); `ruff check src tests` and `mypy src/vlp` (99 files) passed. Keep S10-01 open pending real-exam coverage validation in `10.2K` and S10-05 for `11.1`/`11.2`. Preserve local Marathi series edits. Next is [R-10.2K](../NEXT_TASK.md) (end-to-end validation across all examinations).

[Sprint 10.2I](sprint-10/10.2I-library.md) implemented and tested ([D29](DECISIONS.md#d29-examination-resource-library-and-readiness-model), [learning](../engineering-learning/sprint-notes/R-10.2I.md)). Continued Codex's partial `#sources` redesign into a read-only Examination Resource Library (`library.py`, `library.js`, `/api/library`, `/api/library/preview`) with 12 views, 15 metadata filters, combined-paper single identity, filename year/set/medium parsing for legacy local PDFs, honest raw readiness counts (no fabricated percentages), SHA-256 verified PDF/asset previews, inline `Reclassify` (including `exam`/`level`), `Retry` (`retry_count` increment), and Fetch progress/gap visibility. Focused pytest (`test_dashboard_library.py`, `test_dashboard_design.py`, `test_dashboard.py`, `test_dashboard_sources.py`, `test_dashboard_views.py`, `test_source_catalog.py`, `test_ingest.py`, `test_fetch.py`): `132 passed, 1 skipped` (`test_dashboard.py:257` symlinks unavailable); `node tests/dashboard_ui.mjs`, `ruff check src tests`, and `mypy src/vlp` (98 files) passed. Keep S10-01 open pending real-exam coverage check in `10.2K` and S10-05 for `11.1`/`11.2`. Preserve local Marathi series edits. Next is [R-10.2J](../NEXT_TASK.md) (backward-compatible migration and regression testing).

[Sprint 10.2H](sprint-10/10.2H-indexing.md) implemented and tested ([D28](DECISIONS.md#d28-page-checkpoints-and-index-publication), [learning](../engineering-learning/sprint-notes/R-10.2H.md)). Fetch, ingest, shared books and dashboard retries now use a common index and resumable page extraction. Rebuild legacy indexes for digest checks. OCR is local and opt-in. Review scores below 80. Candidate questions and PNGs require review. The focused Windows run passed 380 tests across 17 suites and skipped three (two symlink privileges, one missing Tesseract). Ruff and mypy passed for the checked codebase (97 source files). Keep S10-01 open through the [10.2I library redesign](../NEXT_TASK.md) and S10-05 for 11.1/11.2. Preserve local Marathi series edits.

[Sprint 10.2G](sprint-10/10.2G-answer-links.md) implemented and tested ([D27](DECISIONS.md#d27-answer-document-associations-and-human-review), [learning](../engineering-learning/sprint-notes/R-10.2G.md)). Use `vlp sources answers list` and `link` for explicit paper associations. Human review records final or revised answers and question-specific disputes. Legacy references remain separate. Synthetic Windows tests passed (277 across 12 suites, short TEMP path), Ruff passed, mypy passed for 96 source files. No real keys verified. Keep S10-01 open for library validation and S10-05 for 11.1/11.2. Preserve local Marathi series edits. Next is [R-10.2H](../NEXT_TASK.md).

[Sprint 10.2F](sprint-10/10.2F-upload-ingest.md) implemented and tested ([D26](DECISIONS.md#d26-manual-upload-bulk-preview-and-ingest-integration); learning note [R-10.2F](../engineering-learning/sprint-notes/R-10.2F.md)). Unified `vlp.ingest`, `vlp.cli`, `vlp.dashboard.source_jobs`, `vlp.dashboard.sources_worker`, `vlp.dashboard.app`, and `planner.js` with filename/PDF/metadata inspection, exam-registry validation, pre-queue destination preview and manual classification overrides (`/api/sources/preview`), batch confirmation/cooperative partial cancellation/failed-only retry (`/api/sources/batch/{confirm,cancel,retry}`), `SourceCatalog` cross-channel deduplication across Fetch/CLI ingest/dashboard uploads, and shared board-book planning (`read_exam_book_sources`). Closed [S10-04](KNOWN_ISSUES.md#s10-04-windows-pdf-rejection-can-abort-the-connection) by routing all pre-body `upload_source()` denials through bounded `reject_upload()` draining. Focused pytest (`test_ingest.py`, `test_dashboard_sources.py`, `test_series_setup.py`, `test_source_catalog.py`, `test_source_destinations.py`, `test_exam_registry.py`, `test_fetch.py`): `164 passed, 1 skipped` (`test_linked_folder` skipped when OS blocks junction/symlink creation); `ruff check src tests` and `mypy src/vlp` (95 files) passed. Local check found 1 of 9 Class 4 Scholarship reference PDFs (`0101_4th_MarathiI-P-1_26_A.pdf`); 8 are unavailable locally. Keep S10-01 open through `10.2G`/`10.2I`, and S10-05 for `11.1`/`11.2`. Preserve `content/series/class4-scholarship-marathi.yaml`. Next is [R-10.2G](../NEXT_TASK.md) (official answer keys, practice answers, and marking schemes).

[Sprint 10.2E](sprint-10/10.2E-fetch.md) implemented and tested ([D25](DECISIONS.md#d25-fetch-discovery-rate-limiting-and-catalog-adoption); learning note [R-10.2E](../engineering-learning/sprint-notes/R-10.2E.md)). Updated `vlp.fetch`, `vlp.cli`, `vlp.source_catalog`, and `vlp.source_destinations` with per-host rate limiting and `Retry-After`/transient retry backoff, timeout recovery + `catalog.reconcile()` on `--resume`, explicit year/medium/set gap tracking (`SET_KINDS`, `MEDIUM_SENSITIVE_KINDS`, `FetchResult.missing_targets()`), paper-scope combined PDF routing via `_resolve_combined_paper`, `supplementary_approved` authority support (while keeping `answer-keys` and `marking-schemes` restricted to `exam_authority` and provisional/revised key versions separate), cross-channel SHA-256 deduplication, and default `--index` (`--no-index` opt-out) in `vlp sources fetch`. Focused pytest (`test_fetch.py`, `test_source_catalog.py`, `test_source_destinations.py`, `test_exam_registry.py`, `test_ingest.py`, `test_dashboard_sources.py`): `151 passed, 1 skipped` (`test_linked_folder` skipped when OS blocks junction/symlink creation); `ruff check src tests` and `mypy src/vlp` (95 files) passed. Keep S10-01 open through `10.2F`/`10.2I`, S10-04 for `10.2F`, and S10-05 for `11.1`/`11.2`. Preserve `content/series/class4-scholarship-marathi.yaml`. Next is [R-10.2F](../NEXT_TASK.md) (manual PDF upload and bulk import integration).

[Sprint 10.2D](sprint-10/10.2D-catalog.md) implemented and tested ([D24](DECISIONS.md#d24-unified-source-catalog-and-promotion-recovery)). Added `vlp.source_catalog` (`SourceCatalog`, `ScopeSpec`, `ProvenanceInput`, `reconcile`, `check_consistency`) with SQLite migrations, SHA-256 deduplication, multi-scope associations, directed relationships, and two-phase crash-recoverable promotion; added `validate_relative_path` in `vlp.source_destinations`. Focused pytest (`test_source_catalog.py`, `test_source_destinations.py`, `test_dashboard_sources.py`, `test_exam_registry.py`, `test_ingest.py`, `test_fetch.py`): `145 passed, 1 skipped` (`test_linked_folder` skipped when OS blocks junction/symlink creation); `ruff check src tests` and `mypy src/vlp` (95 files) passed. Preserve `content/series/class4-scholarship-marathi.yaml`. Next is [R-10.2E](../NEXT_TASK.md) (`vlp sources fetch` discovery and classification).

[Sprint 10.2C](sprint-10/10.2C-destinations.md) implemented and tested ([D23](DECISIONS.md#d23-source-master-directory-and-destination-ownership)). Added read-only `vlp.source_destinations` (`resolve_destination`, `board_book`, `legacy_subject_path`), wired `dashboard/sources_worker.py` through `legacy_subject_path`, and fixed the `exam_registry.py` tuple annotation for mypy. Focused pytest (`test_source_destinations.py`, `test_dashboard_sources.py`, `test_exam_registry.py`, `test_ingest.py`, `test_fetch.py`): 139 passed, 1 skipped (`test_linked_folder` skipped when OS blocks junction/symlink creation; reparse-point and symlink checks verified via monkeypatch); `ruff check src tests` and `mypy src/vlp` (94 files) passed. Preserve `content/series/class4-scholarship-marathi.yaml`. Next is the [R-10.2D](../NEXT_TASK.md) unified source catalog design walkthrough.

[Sprint 10.2B](sprint-10/10.2B-registry.md) implemented and tested. 142 passed, one symlink skip. S10-05 tracks five review items. Next is the 10.2C destination design exercise.

Sprint 10.2A prioritized by owner. [Source audit](sprint-10/10.2A-exam-audit.md) reproduces a shared textbook hit with zero Sources rows and a combined paper left in the inbox. Synthetic Fetch, engine and upload tests passed 64 with one symlink skip. Current authority evidence is partial. The owner completed the initial modelling exercise and selected YAML plus SQLite in [D21](DECISIONS.md#d21-source-catalog-storage-and-configuration-ownership). The [follow-up audit](sprint-10/10.2A-exam-audit.md#follow-up-audit-on-2026-12-20) checked 15 levels, traced synthetic provenance and reproduced missed discovery across sets and media. The [10.2A verification pass](sprint-10/10.2A-verification.md) covered 12 catalog entries. Nine responded and three returned 403. Focused tests passed 57 with one symlink skip. The split upload probe reproduced one Windows abort in five reserved-name trials. Current authority coverage and the S10-04 fix remain open. No runtime change.

Sprint 10.1A implemented in ef3f119 on the shared sprint-10 branch. See [dashboard evidence](../dashboard/HANDOVER.md#sprint-101a) and [active task](../NEXT_TASK.md). Synthetic Chrome checks passed. See S10-04 for the intermittent upload failure.

Historical entry of 2026-12-19 · Sprint 10.0 documentation review only. See [audit](../autopilot/sprint-10/DOCUMENTATION_AUDIT.md) and [validation](../autopilot/sprint-10/VALIDATION.md). Original crop mapping remains subject to review. No new implementation authorized. Earlier entries below are historical.

## Sprint 10 image placement (2026-12-18)

Started from 55b9f5d. The [implementation report](sprint-10-image-mapping.md)
covers the new image_mapping module, exam generation, Planner, figure metadata,
render checks and the 25-case regression suite. The focused suites and static
checks passed. Full pytest passed 1,168 with 6 skips before the last 10 cases
were added. Final focused tests passed 86 with 1 skip.
All three silent Marathi previews passed QA after resuming the
same batch following a stale workflow lease. See output/s10-local for evidence.
Review the draft placements and printed text. Browser click-through, human
crop verification and four-environment remote CI are outstanding. Preserve
the existing PyMuPDF bound and human gates. Await independent review before applicable VLP 2.0 work (formerly Sprint 11).

## Sprint 9.1 — Final stabilization (2026-12-18)

Resolved the two remaining post-merge issues on `main` after Sprint 9.1 without changing `.github/workflows/` or starting Sprint 10:

1. **Fix 1 — Authoritative QA completeness for Planner duration explanations (`src/vlp/qa.py`, `src/vlp/exam_lesson.py`):**
   - `qa.gate()` previously omitted `duration_note` in `_warnings` when an `exam_prep` render was `< 180s` and failed completeness, causing `inspect_lesson_row()` to fall back to `usable=True` outline status and report `"Available source content is concise."` instead of flagging the incomplete render.
   - Added `render_complete: bool = True` to `measured_duration_note()`, wrote `_info["exam_prep_complete"]` and authoritative `duration_note` in `qa.gate()` whenever `dur < duration_min` or `not exam_complete` (`"<label> — The rendered video is incomplete and needs review."`), and made `inspect_lesson_row()` check `exam_prep_completeness` / `exam_prep_complete` / failing `duration_*` / `_pass` even on older `qa.json` reports lacking `_warnings` `duration_note`.
2. **Fix 2 — PyMuPDF 2.3 Devanagari text-extraction regression (`pyproject.toml`):**
   - Reproduced all 10 GitHub Actions run `50275757891` failures (`tests/test_exam_lesson.py`: 6, `tests/test_ingest.py`: 2, `tests/test_textbook_lesson.py`: 2) directly under isolated `pymupdf==2.3` (`pymupdf4llm==2.3`, `pymupdf_layout==2.3`).
   - Verified empirically that `pymupdf 2.3`'s `page.get_text(sort=True)` drops Devanagari virama (`्`) and vowel signs (`ृ`, `ु`, `ं`) on both synthetic Marathi PDFs (`इयत्ता` → `इयतता`, `शिष्यवृत्ती` → `शिषयवतती`) and the real Balbharati PDF `401060001.pdf`, whereas `pymupdf 2.2` extracts them intact. Constrained `pyproject.toml` `[project.optional-dependencies].sources` to `pymupdf>=1.24,<2.3` with inline rationale.

Validation after Sprint 9.1 stabilization fixes:
- Verified against `pymupdf==2.2` (with regression test `test_fix2_marathi_pdf_extraction_preserves_conjuncts` and `test_fix1_incomplete_render_planner_and_qa_match_and_legacy_qa_compat`):
  - Focused Sprint 9 / Sprint 9.1 / ingest / textbook suites (`test_sprint9_1_fixes.py`, `test_exam_lesson.py`, `test_ingest.py`, `test_textbook_lesson.py`): `78 passed, 0 failed`.
  - Full `pytest` suite (`tests/`): `1145 passed, 0 failed, 14 skipped` (environment skips: `tesseract`, Pillow `raqm`, Windows symlink privilege x4, `langgraph` x7, `google_auth_oauthlib`).
  - `ruff check src tests`: `All checks passed!`; `mypy src/vlp`: `Success: no issues found in 91 source files`; `.github/workflows/`: unchanged.
- Re-verified `lesson-0101` (`55.7s`, `_pass: true`), `lesson-0201` (`211.8s`, `_pass: true`), and `lesson-0301` (`204.5s`, `_pass: true`) in `output/sprint9-real-acceptance/`: unique stable `content_id`s, provenance, MCQ timings, and matching QA/Planner `duration_note`s confirmed.
- Remote CI (`50275757891` successor) awaits push/run confirmation after user review. Sprint 10 readiness: **GO** (stopped after stabilization fixes pending explicit user approval).

## Sprint 9.1 — Fixed-scope integration corrections (2026-12-18)

Completed Sprint 9.1 on `sprint-9.1-integration-corrections` (from `main` at `d1eea94`), reproducing and fixing all three independently reported integration defects without expanding scope or implementing Sprint 10:

1. **Defect 1 — Stable slide content identities (`src/vlp/exam_lesson.py`, `src/vlp/lesson.py`, `docs/autopilot/TEMPLATES.md`):** Preserved Sprint 8.3 `item.slide_id` (`extra["content_id"]`) in `sl["content_id"]` while keeping positional `item.id` in `sl["outline_slide_id"]` and short `<= 40`-char renderer `sl["id"]`. Split revision slides preserve `parent_content_id` and receive deterministic non-global child hashes (`:part-NN-<hash8>`). Duplicate `content_id`s are rejected by `outline_to_lesson()` and `lesson.validate()`.
2. **Defect 2 — Regeneration & artifact fingerprints (`src/vlp/exam_lesson.py`, `src/vlp/orchestrator/{graph,repairs}.py`, `src/vlp/dashboard/inputs.py`):** Added exam-scoped `_answer_keys_fingerprint()`, `labels`, `speech_rules`, `translit`, and `thinking_seconds` to fast/full digests and repair inputs; omitted hardcoded `"theme"` from generated Lesson JSON and checked `hashes.get("render") != pipe._plan(name)["key"]` in `reconcile()` so visual-theme and voice changes re-render without rewriting Lesson JSON; gated `perform(stage="script")` via `is_exam_prep_target()` so missing PDFs fail with `TEXTBOOK_MISSING` instead of stale Sprint 7 template fallback.
3. **Defect 3 — Measured duration QA & Planner consistency (`src/vlp/qa.py`, `src/vlp/exam_lesson.py`):** Replaced estimate-driven short-duration justification in `qa.gate()` with `_exam_prep_completeness()` evaluated against measured `dur`, Slide `Speech`, MCQ reveal sequences, minimum rendered duration floor, `timeline.json`, and `chunks/manifest.json`. Shared `measured_duration_note()` keeps `qa.json` and Planner explanations identical while preserving legacy non-`exam_prep` QA unchanged.

Validation on `sprint-9.1-integration-corrections`:
- New Sprint 9.1 suite (`tests/test_sprint9_1_fixes.py`): `9 failed` against baseline `d1eea94` -> `9 passed` after fixes.
- Full `pytest` (outside sandbox due to Windows `os.link` `WinError 5`): `1143 passed, 0 failed, 14 skipped` (environment skips: `tesseract`, Pillow `raqm`, Windows symlink privilege, `langgraph`, `google_auth_oauthlib`).
- `ruff check src tests`: `All checks passed!`; `mypy src/vlp`: `Success: no issues found in 91 source files`; `node --check src/vlp/dashboard/static/js/planner.js`: passed; `.github/workflows/`: unchanged.
- Real textbook acceptance (`401060001.pdf` in `output/sprint9-real-acceptance/`): `lesson-0101` (`55.7s`, `_pass: true`), `lesson-0201` (`211.8s`, 21/21 vocab, deterministic split recap child IDs, `_pass: true`), `lesson-0301` (`204.5s`, 6/6 vocab, rescue event, `_pass: true`); live `/api/planner` HTTP 200 payload verified matching `qa.json` duration notes (interactive Chrome screenshots blocked by unavailable `DevToolsActivePort`).

Sprint 10 readiness: **GO** (awaiting user review and explicit approval before merging `sprint-9.1-integration-corrections` or starting Sprint 10). See [sprint-9.1-integration-corrections.md](sprint-9.1-integration-corrections.md).

## Sprint 9 — Exam-prep Lesson JSON and video generation (2026-12-18)

Completed Sprint 9 on `sprint-9-exam-prep-video-generation` (from `main` at `200e830`). Connected the Sprint 8.3 exam/subject profiles, `build_outline()`, and structured `validate_outline()` quality gate end-to-end into Lesson JSON authoring, 4-phase MCQ rendering/timing, narration, natural duration checks, Planner/worker generation, and QA:

1. **Profile & quality-gate enforcement:** Created `src/vlp/exam_lesson.py` (`resolve_profiles()`, `build_exam_lesson()`, `outline_to_lesson()`, `needs_regeneration()`, `inspect_lesson_row()`). Automatically selects versioned MSCE/JNVST exam profiles and subject profiles without guessing or falling back across exams/languages, uses canonical contents-page titles for poem detection, and blocks `Needs review` / `Insufficient source content` outlines cleanly before video generation.
2. **Schema v2 & compatibility:** Extended `src/vlp/lesson.py` (`LESSON_SCHEMA_VERSIONS = {1, 2}`) while preserving v1 loading/rendering unchanged; stores stable `content_id`, renderer-safe short `id`, full provenance, coverage, quality-gate state, and checksums; classifies `user_authored` vs `auto_legacy_template` vs `auto_exam_prep` to protect manual and approved/uploaded lessons and safely back up prior auto drafts before atomic replacement.
3. **4-phase MCQ timing, narration, and natural duration:** Enforced `@q -> @o1..@oN -> timer (6s) -> @ans (-> @why if supported)` across `lesson.py`, `render/layouts.py`, `answer_keys.py`, `script/hybrid.py`, and `publish.py` with full multi-answer support (`question_ref` verified); updated `qa.py` to keep justified short `exam_prep` lessons unpadded with honest plain-English duration notes in `_warnings`.
4. **Planner, worker & UI:** Connected `generation_worker.py` (`provider="textbook"`), `pipeline.py`, `orchestrator/{graph,recovery,repairs}.py`, `dashboard/{planner,reasons,inputs}.py`, and `planner.js`/`base.css` so Planner rows show exam profile, content quality status/warnings, slide & MCQ counts, estimated vs actual duration, and plain-English progress without exposing tracebacks or terminal commands.

Validation on `sprint-9-exam-prep-video-generation`:
- Full `pytest` (outside sandbox due to Windows `os.link` `WinError 5` in sandbox): `1134 passed, 0 failed, 14 skipped` (environment skips: `tesseract`, Pillow `raqm`, Windows symlink privilege, optional `langgraph`).
- Focused Sprint 9 suite (`tests/test_exam_lesson.py`): `10 passed`.
- `ruff check src tests`: `All checks passed!`.
- `mypy src/vlp`: `Success: no issues found in 91 source files`.
- `node --check src/vlp/dashboard/static/js/planner.js`: passed; `git diff --check`: clean; `.github/workflows/`: unchanged.
- Real textbook acceptance (`sources/boards/balbharati/class-4/marathi/marathi/401060001.pdf` in isolated `output/sprint9-real-acceptance/` with live Edge TTS + FFmpeg + `qa.gate()`):
  - `lesson-0101` (`हीच अमुची प्रार्थना`): 11 slides, 0 MCQs, actual `55.7s`, `_pass: true` (short duration justified honestly).
  - `lesson-0201` (`सरावन मईन्यात`): 24 slides (21/21 vocab preserved, 1 recap split to stay `<= 25` words), 6 MCQs, actual `211.8s` (`3m 32s`), `_pass: true`.
  - `lesson-0301` (`कौतुकाची थाप`): 18 slides (6/6 vocab, rescue markers `वाचव`/`सुटका` represented), 6 MCQs, actual `204.5s` (`3m 24s`), `_pass: true`.
- Limitation: Live Chrome Planner UI screenshots could not be captured because Chrome remote debugging (`DevToolsActivePort`) was unavailable on this host (live `/api/planner` HTTP 200 payload verified cleanly instead).

Sprint 10 readiness: **GO** (awaiting user review and explicit approval before merging `sprint-9-exam-prep-video-generation` or starting Sprint 10). See [sprint-9-video-generation.md](sprint-9-video-generation.md).

## Sprint 8.3 final quality gate (2026-12-18)

Completed Sprint 8.3 on `sprint-8.3-final-quality-gate` (from `main` at `23363c4`). Fixed the four remaining outline-builder defects in `src/vlp/exam_outline.py` and `src/vlp/textbook_lesson.py`:

1. **Structured quality validator:** Replaced error-text scraping (`"source"`/`"empty"`) with explicit issue categories, meaningful-content checks (rejecting empty, page-number-only, title-only, hook+profile-only, and author-only outlines as `Insufficient source content`), and crash-safe MCQ/metadata checks.
2. **Independent source provenance:** Every item in every section owns an independent `Source` object with `location_precision` (`exact`, `derived`, `approximate`, `unresolved`); `ChapterText` tracks `author_page`, `title_page`, and `paragraph_line_pages` for multi-page poems; stanza-count slides carry `"derived"` metadata and `derived_from` IDs without fabricated verbatim anchors; and unknown author locations stay `"unresolved"`.
3. **Honest coverage & safe shortening:** Coverage is computed from final retained `key_points` slides (with `recalculate_coverage()`), checks sentence-level coverage for single-paragraph chapters, preserves chronological event order, distinguishes `found_and_represented` / `found_but_omitted` / `not_found` / `unresolved` markers, and refuses to strip negations/conditions/contrast in `_safe_clauses()`.
4. **MCQ & matching safety:** Conflicting word definitions are preserved in `words_and_meanings` and excluded from context-free MCQs with plain-English warnings; identical definitions are deduplicated; distractors and validator options use `_norm_vocab_key()`; `answer_text` and duplicate/conflicting MCQ prompts are validated; official past-question matching uses prompt content tokens only; and `add()` reports word-limit exclusions instead of dropping items silently.

Validation on `sprint-8.3-final-quality-gate`:
- Focused outline + quality-gate tests: `66 passed` (`tests/test_exam_outline.py` + `tests/test_exam_outline_quality_gate.py`).
- Full `pytest` (outside sandbox due to Windows `os.link` `WinError 5` in sandbox): `1132 passed, 0 failed, 6 skipped` (Tesseract unavailable, Windows symlink privilege unavailable x3, Pillow without `raqm`).
- `ruff check src tests`: `All checks passed!`.
- `mypy src/vlp`: `Success: no issues found in 90 source files`.
- `git diff --check`: clean.
- Real textbook verification on `sources/boards/balbharati/class-4/marathi/marathi/401060001.pdf`: `lesson-0101` (11 slides, 4/4 stanzas, max 22 words), `lesson-0201` (23 slides, 21/21 vocabulary entries in 7 slides, 6 MCQs, max 25 words), `lesson-0301` (18 slides, 5/9 paragraphs in chronological order including storm, calf struggle, rescue, and outcome, 6/6 vocabulary entries, 6 MCQs, max 24 words), all `Ready with warnings` with 100% unique `Source` objects.

Sprint 9 readiness: **GO** (awaiting explicit approval before merging `sprint-8.3-final-quality-gate` or starting Sprint 9).

## Sprint 8 gap follow-up (2026-12-18)

Working on `sprint-8-missed-requirements`; this is an outline-quality follow-up, separate from the dashboard phase
tracker. The original Sprint 8 audit omissions are implemented and the real textbook check corrected the earlier
claim that lessons 0101 and 0201 had no local source. The shared Balbharati PDF contains all three lessons.

Real outline results: lesson-0101 has 11 slides and represents all four stanzas; lesson-0201 has 23 slides with
all 21 vocabulary entries grouped into seven slides and six book-word-list MCQs; lesson-0301 has 18 slides with
both configured event markers, six vocabulary entries grouped into two slides and six MCQs. All three are
`Ready with warnings`: the configured April 2026 questions have no local verified answer key, and lesson-0101 has
no printed vocabulary list. No video, review, QA, upload or approval was run.

The real prayer exposed a poem bug: long stanza text could be omitted as a key point. Key points now use each
stanza's first source line, and coverage counts stanzas and checks the actual midpoint. Added focused regression
tests for complete stanza coverage and a missing midpoint.

Validation: `python -m pytest -q -p no:cacheprovider --basetemp=C:\Users\PRASHA~1\AppData\Local\Temp\vlp-s8-e6a84585`
passed the full suite (exit 0, with environment-dependent skips). The focused outline/textbook/board/eBalbharati
tests passed; `python -m ruff check src tests`, `python -m mypy src/vlp`, and `git diff --check` passed. The
pre-existing edit to `content/series/class4-scholarship-marathi.yaml` remains untouched. This branch is not pushed
or merged.

Next: hand the validated branch back without merging or publishing it; wait for explicit direction before either.

## Dashboard 6A started (2026-12-14)

Phase 5 was fast-forwarded to main at 4b1e7a9. Phase 6A adds SVG navigation and refresh icons, focus indicators, badge contrast, loading feedback and retry controls. Dashboard suite gave 21 passed and 2 Windows symlink skips. Ruff, palette tests and simulated theme, player and retry checks passed. Next visually compare the four modes and keyboard focus in Chrome before accepting 6A. The separate feature/dashboard-phase-6a branch updates static/index.html, css/base.css, css/themes.css and js/app.js. tests/test_dashboard_design.py checks contrast and icon labels. Local port 8767 served all six updated assets. Browser connection was unavailable. Keep Phase 5A visual checks on the acceptance list.

## Dashboard 5C through 5F (2026-12-14)

Integrated real chunk inspection, quota, local diagnostics and episode details. Dashboard tests gave 19 passed and 2 symlink skips. The full run gave 827 passed, 5 skips and one Windows path failure. The failing scaffold test passed in a short temporary directory. Ruff, mypy and wheel checks passed. Next start 6A. Browser playback and fullscreen acceptance for 5A remain open. See dashboard/artifacts.py, snapshot.py, media.py, app.py, static/js/views.js, app.js, base.css and tests/test_dashboard*.py. The bounded POST read fixed the planner connection reset. Live HTTP reads returned 11 and 6 slides. Simulated JS controls verified both final seek targets, details, quota, player cleanup and QA. Chrome previously showed the Board and Details. The browser host was unavailable for remaining visual checks. Tesseract, RAQM and Windows symlinks account for the skips.

## Dashboard 5B (2026-12-14)

Phase 5B adds recorded checks, warnings, layout findings and open human review items. Dashboard and media tests gave 15 passes and 2 Windows symlink skips. Ruff, dashboard mypy, JS syntax and simulated UI checks passed. The feature branch starts with d79aeff for Phases 1–5A. See dashboard/artifacts.py, media.py, app.py, static/js/app.js, static/css/base.css and tests/test_dashboard_media.py. Two local HTTP responses each returned 13 recorded checks. QA reads saved reports without rehashing video or upload metadata. Restart old servers before using the new endpoint.

## Dashboard 5A (2026-12-14)

Phase 5A is implemented pending browser and symlink acceptance. Dashboard, media and workflow regression run gave 29 passed and 2 Windows symlink skips. The subsequent media run including FFmpeg seek and audio/video decoding gave 5 passed and 1 symlink skip. Ruff, dashboard mypy, Node syntax and simulated selection, switching, timing, errors and cleanup passed. Next verify playback, seeking, fullscreen, keyboard and narrow layouts in a browser and rerun the symlink checks on a capable host. Updated dashboard/media.py, app.py, snapshot.py, static/js/app.js, static/css/base.css and tests/test_dashboard_media.py. Use the restarted server on port 8765. The previous Phase 4 process lacks media endpoints. The snapshot reported two playable episodes. QA shows recorded state and review counts only. No approvals were changed.

## Dashboard development (2026-12-14)

See [the dashboard guides](../dashboard/README.md) and [tracking](../dashboard/PROGRESS.md). Phase 4 added local health checks. Dashboard and workflow regression tests gave 25 passed and one symlink skip. Browser review remains partial.

## Dashboard Phase 3 (2026-12-14)

Merged the Phase 3 views into dashboard/static/js/app.js and css/base.css while retaining the Phase 2 snapshot and inspector. The QA results and quota are examples. Video playback and live quota remain pending. Human controls stay disabled. Dashboard pytest gave 7 passed and 1 skipped (symlinks). Ruff and Node syntax checks passed. Simulated DOM checks passed for navigation, late responses, disabled buttons, checklist, quota gauge, queue and refresh.

## Pipeline Board and Chunks QA (2026-12-14)

The Phase 2 archive is merged into dashboard/static with the existing theme and planner fixes retained. dashboard/app.py and snapshot.py serve read-only recorded episode states. tests/test_dashboard.py gave 7 passed and 1 skipped (symlinks unavailable). Ruff passed. Chunks QA uses sample tiles. Theme changes stay in the preview. Browser layout checks remain pending.

## Lesson planner · 2026-12-14

Open the shared dashboard with `vlp autopilot dashboard` and select **Planner**; the old `/plan` URL redirects
to that view. See dashboard/planner.py,
dashboard/app.py, cli.py and tests/test_dashboard.py. New episodes append to YAML. Priority lives in ignored
output. Planner batches reserve available IDs in SQLite and launch the existing resume worker in silent mode.
The CLI limit semantics and human gates are unchanged. Both local series showed one QA-passed episode each.
No live series edits or batch starts were made during development.

Windows checks with pytest on test_dashboard, test_workflow_store, test_workflow_gate and test_workflow_nodes
gave 23 passed and 1 skipped. Ruff passed on src and tests. Mypy passed on 72 source files.
HTTP unit tests substitute the child process. A separate loopback POST launched the actual silent worker
in an isolated synthetic example project. It rendered six chunks, passed QA and reached ready_for_review
with zero retries. The temporary server thread reported an exception during harness teardown after success.
Next inspect browser layout. Windows schedule installation remains open.

Updated 2026-12-14 · Phase 6 continuation from feature/phase-3-langgraph at 9a9083e

## Current milestone

Implemented loopback dashboard, bounded previews, pause/resume, timezone-aware daily counts and Windows task definition export. The schedule reuses the worker lock, skips explicitly paused batches, and only resumes silent work. Unknown or unavailable provider usage is not estimated. The dashboard does not offer approval; publication exists only behind `--enable-publish` (dashboard Phase 9E). See [operator instructions](DASHBOARD.md).

On Linux Python 3.12 and FFmpeg 7.1, ran:

```text
python -m pytest tests/test_dashboard.py tests/test_workflow_store.py tests/test_workflow_nodes.py tests/test_workflow_gate.py tests/test_telegram.py tests/test_notification_events.py tests/test_recovery_retry.py tests/test_recovery_park.py --tb=short -ra
ruff check src tests
mypy src/vlp
git diff --check
```

66 focused tests passed. Tests cover an interrupted synthetic batch, a parked episode, successful restart, actual contact sheet and review summary, local HTTP requests, exact origin checks, duplicate worker protection, day boundaries, and scheduling XML. No live Telegram, provider generation, human approval or uploads were exercised. A real Windows Task Scheduler install, missed-trigger run, disable and removal remain pending; test those with a disposable silent batch. No schedule was installed.

## Phase 5 milestone

2026-12-14, P5-02 through P5-05 on 5fbf30e with pending Phase 3 and 4 changes. See src/vlp/notifications/{events,telegram}.py, orchestrator/{worker,checkpoints}.py, cli.py, .env.example and [the private monitor guide](TELEGRAM.md). Updated CLI, configuration, schema and event references. The monitor is a separate opt-in process bound to a run. Episode labels are positional aliases. Remote resume only restarts paused work and retains human review requirements. No live Telegram calls or messages were made.

Focused test evidence using .venv/Scripts/python -m pytest -q -p no:cacheprovider --tb=short --basetemp=output/w55a -o addopts= tests/test_notification_events.py tests/test_telegram.py tests/test_workflow_store.py tests/test_recovery_park.py tests/test_workflow_gate.py reached 50 passed. The first w52a run exposed two credential classification failures. Fixed ConfigError handling and verified 47 passing in w53a before adding setup, query redaction and 150-alert backlog checks. Ruff check src tests, mypy src/vlp (67 files), git diff --check, CLI help and documentation checks passed (26 files, 102 local links and 39 ordered task IDs).

## Earlier Phase 5 milestone

2026-12-14, P5-01, working tree on 5fbf30e. Added notifications/events.py and workflow schema v5 in orchestrator/checkpoints.py. Ran .venv/Scripts/python -m pytest -q -p no:cacheprovider --tb=short --basetemp=output/w51a -o addopts= tests/test_notification_events.py tests/test_workflow_store.py tests/test_recovery_park.py. All 15 passed including rollback, redaction, replay and deduplication. Next exercise private delivery with fake transports only.

## Phase 4 history

2026-12-14, P4-03 to P4-05 on 5fbf30e with pending Phase 3 changes. See src/vlp/orchestrator/repairs.py, graph.py, checkpoints.py, worker.py and src/vlp/pipeline.py. Updated the CLI reference, database schema and error contract. Automatic edits are limited to standalone Marathi digits in new template speech and one generated hook title reflow. The worker rechecks the lesson and source fingerprints before chunk replacement. It skips figures, custom clips, dirty caches, protected episodes and external speech for hook repair. Identical failures produce one local console notice per thread, stage, digest and code.

Focused runs used .venv/Scripts/python -m pytest -q -p no:cacheprovider --tb=short -o addopts= with the following fresh --basetemp values and selections.

- output/w43a tests/test_recovery_content.py tests/test_workflow_gate.py tests/test_chunks.py passed 27 including stale exports and approval invalidation. Injected a hook overflow QA diagnostic and compared actual chunk MP4 hashes. Only the hook changed. Inspected the repaired contact sheet, answer reveal, script and a later recap frame. Final QA passed without warnings, overflow or missing glyphs.
- output/w45a tests/test_recovery_park.py tests/test_recovery_retry.py tests/test_recovery_codes.py tests/test_workflow_store.py passed 51 including unsupported QA, repeated stale input, timed retries and notice deduplication.
- output/w4gg tests/test_recovery_content.py tests/test_recovery_park.py tests/test_recovery_retry.py tests/test_workflow_gate.py tests/test_workflow_nodes.py passed 22 after adding an actual layout overflow, source change after export and cached-chunk checks.

Ruff check src tests, mypy src/vlp (64 files) and git diff --check passed. Checked 25 Markdown files, 96 local links, balanced fences and 39 ordered task IDs. No live provider, external speech, notification, human verification or publication checks. Retry delays use synthetic signals. A physical process kill and cross-platform CI remain untested.

Windows full regression passed with 773 passed and 3 skipped using .venv/Scripts/python -m pytest -q -p no:cacheprovider --tb=short --basetemp=output/w4fg -o addopts= --disable-warnings. The w4gg focused run covers the final cached-chunk and validation digest changes and one additional real overflow test added after full collection. Next is P5-01 in [Telegram monitoring](phases/PHASE_5_TELEGRAM.md). Start with a local redacted outbox and replay tests using synthetic events. No live delivery was authorized.

## Earlier Phase 4 milestones

2026-12-14, P4-02 on 5fbf30e. Updated checkpoints.py, worker.py, graph.py, script/contract.py and hybrid.py. Ran .venv/Scripts/python -m pytest -q -p no:cacheprovider --tb=short --basetemp=output/w42a -o addopts= tests/test_recovery_retry.py tests/test_workflow_store.py tests/test_workflow_gate.py tests/test_workflow_nodes.py. All 23 passed including controlled-clock pause, restart and budget checks. No live quota calls. Next exercise scoped generation and chunk repairs.

2026-12-14, working tree on 5fbf30e with uncommitted Phase 3 changes. P4-01 complete. See src/vlp/orchestrator/recovery.py and graph.py, src/vlp/script/template.py and hybrid.py, tests/test_recovery_codes.py and test_workflow_gate.py. Updated the error contract and CLI reference. Typed failures distinguish official key issues, pending figures and provider decisions. The worker parks unsupported corrections and transient errors. Unknown errors fail only that episode.

Ran .venv/Scripts/python -m pytest -q -p no:cacheprovider --tb=short --basetemp=output/w41b -o addopts= tests/test_recovery_codes.py tests/test_workflow_gate.py tests/test_workflow_nodes.py tests/test_workflow_store.py tests/test_template_keys.py tests/test_hybrid_integrity.py tests/test_hybrid_integration.py tests/test_hybrid_routes.py. All 81 passed including the synthetic two-episode rehearsal. Ruff check src tests, mypy src/vlp (63 files) and git diff --check passed. No live calls or full Phase 4 regression run.

Next is P4-02 in [bounded recovery](phases/PHASE_4_RECOVERY.md). Test persisted retry eligibility, restart, known quota resets, attempt limits and cancellation with a controlled clock. Keep uncertain external effects parked.

## Phase 3 history

2026-12-14, working tree on 5fbf30e. P3-02 through P3-05 implemented. The existing unfinished worker changes were present at session start. See src/vlp/orchestrator/{graph,worker,checkpoints}.py, cli.py, pipeline.py, script/providers.py, pyproject.toml and .github/workflows/ci.yml. Operator steps and storage details are in [CLI reference](CLI_REFERENCE.md) and [database schema](DATABASE_SCHEMA.md).

Ran .venv/Scripts/python -m pytest -q -p no:cacheprovider --tb=short --basetemp=output/w31g -o addopts= tests/test_workflow_gate.py tests/test_workflow_nodes.py tests/test_workflow_store.py. All 17 passed. Windows required running pytest outside the sandbox after WinError 5. Fixed an incomplete synthetic import fixture and worker run ID typing. Ruff check src tests and mypy src/vlp passed (62 files).

Synthetic A waited for its key. B retained option two through lost worker acknowledgements after script, review, render and QA, plus interruption after a chunk. QA completed once. Inspected the silent rehearsal script, contact sheet and reveal, with no QA warnings, overflow or missing glyphs. No live models, external speech, publication or human actions. Interruptions were injected in process. An abrupt OS kill and power loss remain untested. New worker lessons use offline templates. Resume does not reopen completed review packets.

Full regression on Windows Python 3.13 passed with 727 passed and 3 skipped using .venv/Scripts/python -m pytest -q -p no:cacheprovider --tb=short --basetemp=output/w31f -o addopts= --disable-warnings. The focused w31g run includes the expanded interruption test added after full collection. CI matrix pending. Checked 25 autopilot Markdown files, 90 local links, balanced fences, 39 ordered task IDs and git diff --check. Next task is P4-01 in [bounded recovery](phases/PHASE_4_RECOVERY.md). Start with synthetic cases for each error code.

## P3-01 history

P3-01 implemented in src/vlp/orchestrator/checkpoints.py. WorkflowStore accepts a database path, reserves an ordered batch atomically, returns thread IDs through jobs(), and supports expiring worker leases. Only synthetic temporary databases were used. LangGraph, worker controls and the autopilot CLI are still pending.

Ran python -m pytest -p no:cacheprovider --tb=short with tests/test_workflow_store.py, tests/test_state.py and tests/test_provider_contract.py using a fresh short --basetemp under output. All 47 passed. Ruff check src tests and mypy src/vlp passed. Next implement P3-02 in phases/PHASE_3_LANGGRAPH.md. Reconcile each job against Pipeline and the manifest before deciding what can run. Keep stage side effects outside SQLite transactions. Require a current lease generation for future job updates.

## Phase 2 merge

All six jobs in [CI run 49205641362](https://github.com/PrashantSury/video-lesson-pipeline/actions/runs/49205641362) passed after the Windows test correction. Fast-forwarded main and pushed f72379e to origin/main. See [provider setup](PROVIDERS.md). Manual remains the default. No user configuration was changed.

Local regression with python -m pytest -p no:cacheprovider --tb=short -ra and a fresh short --basetemp passed 707 tests with 3 skips (Tesseract, symlink privilege and Pillow RAQM). It started before final hardening and the extra Marathi and transport cases. The focused run below covers those changes. At 1e1de23 Linux and macOS CI passed, while both Windows jobs failed inside the fake CLI. Replaced the fixture's path spelling comparison with samefile to handle equivalent Windows profile aliases. All eight local Codex and timeout tests passed after this change. Check the latest GitHub Actions run on the branch before merging.

Focused run passed 167 tests across Phases 1 and 2. Use python -m pytest -p no:cacheprovider with tests/test_codex.py, tests/test_ollama.py and all test_provider_*, test_hybrid_* and test_template_* modules under tests. On Windows provide a new disposable short --basetemp under output. Ruff check src tests and mypy src/vlp passed. Checked 91 local documentation links and 39 unique task IDs.

P2-08, P2-09, P2-11 and P2-12 cover the integrity checks, CLI, integration tests and guide. Local probes confirmed Codex CLI 0.177.4 account readiness and four installed Ollama tags without generating. No model was selected in VLP. No live model generation, external source transmission, downloads, voice evaluation or quota measurements were performed.

P2-04, P2-05, P2-06 and P2-10 implemented in script/hybrid.py. Tests for routing, fallback, health and failure matrix passed (32). External processing defaults off.

P2-02, P2-03 and P2-07 added codex.py, ollama.py, _ollama_http.py and transport.py under src/vlp/script at 6cf7868. The subsequent transport update uses temporary handles to enforce timeouts even when a Windows worker stops reading a large request.

P2-01 landed at b9f8044. The interface lives in src/vlp/script/contract.py. Read SECURITY.md before enabling any external processing.

Ran python -m pytest -p no:cacheprovider tests/test_provider_contract.py with 28 passing. Adding tests/test_template_input.py, tests/test_template_lesson.py, tests/test_template_plan.py and tests/test_template_speech.py gave 74 passing in total. Ruff check src tests and mypy src/vlp passed. No live requests or model downloads.

## Phase 1 merge

GitHub Actions push run 49187401562 succeeded for f149f94. Fast-forwarded main and pushed to origin/main. P1-03 through P1-06 landed in 52d421a. See [operator instructions](TEMPLATES.md) and [checklist](PROGRESS.md).

Regression command from the active virtual environment was `python -m pytest -p no:cacheprovider --tb=short --basetemp output/t8508049 -ra`. For any rerun choose a new disposable base directory. Result was 605 passed, 3 skipped in 732.88 seconds. Skips were Tesseract unavailable, missing Windows symlink privilege and Pillow without RAQM. This run started before final recap, chapter grouping and test refinements. The focused rerun below covers those edits.

The final focused run passed 65 tests. Use python -m pytest -p no:cacheprovider with the six tests/test_template_*.py files and a fresh short --basetemp under output. Ruff check src tests and mypy src/vlp passed. Confirmed all 39 task IDs and 76 local documentation links.

The parser, slide ordering, composition and speech builders live in src/vlp/script/template.py. TemplateProvider in script/providers.py implements the existing generate interface. Pipeline.script supplies local paths and verified inventory, validates before saving and retains authored source notes. Other changed surfaces include cli.py, review.py, publish.py and config/llm.example.yaml. The manual default is unchanged.

Verified saved-plan order, deterministic reruns, invalid input preservation, the Marathi config path, English and Marathi cue order, official references and template_script review. The synthetic mixed lesson rendered with silent TTS and a test-only one-second minimum. Inspected the contact sheet, answer reveal, script, review and work/layout.json. QA passed without warnings. No real voice, verified textbook asset or production-length lesson was exercised by this template demo.

## Earlier milestones

P1-02 complete on top of 46b524e.

The resolver in src/vlp/script/template.py uses answer_keys.load_key. A single valid official option overrides any proposed answer. Multiple accepted options need review because the current slide has one reveal. Missing or invalid data also returns no answer. Tests use synthetic keys only.

Ran python -m pytest tests/test_template_input.py tests/test_template_keys.py -p no:cacheprovider with a fresh short --basetemp under output. All 34 passed. Ruff check src tests and mypy src/vlp passed.

P1-01 complete at 46b524e. See src/vlp/script/template.py, tests/fixtures/template_questions.json and tests/test_template_input.py. The parser accepts structured records only. Python -m pytest tests/test_template_input.py passed 20 tests with a Windows pytest cache warning. Ruff check src tests and mypy src/vlp passed.

## Phase 0 history

Documentation and agent instructions pushed to origin/main at 984338c.

## Baseline evidence

Used the existing Windows .venv and commands in [testing](TESTING.md). Doctor reported no FAIL or WARN lines. Ruff passed and mypy passed on 51 files. The sandboxed pytest run encountered Windows access errors. A separate run uses a fresh output/phase0-<GUID> directory with -x -q --tb=short.

The separate run stopped at tests/test_render_looks.py::test_manual_scaffold_uses_style_theme with FileNotFoundError on a long temporary path. Retried from that test through the last six tests in that module and all subsequent test modules using python -m pytest --tb=short with a short unique output/tXXXXXXX base directory. Result: 179 passed, 1 skipped in that segment. Baseline covered in segments, no single uninterrupted green run.

Documentation validation passed for 23 files, 66 local links, balanced code fences and 39 unique task IDs matching the checklist in order. Git diff whitespace check passed.

## Update format

Keep the latest resume point at the top. For each milestone record date, revision, task ID, changed paths, actual commands and outcomes, unresolved issues, any live checks skipped and the first next action. Update PROGRESS.md in the same change. Never copy secrets or source content here.

## Source review on feature/source-review

See the [runtime wiring, test evidence and rollback notes](../SOURCE_REVIEW.md). Keep human gates and qualify the open performance and accuracy targets before expanding enforcement.
