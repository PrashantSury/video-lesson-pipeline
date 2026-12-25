# Active task - VLP 2.0 six-task integration stabilization

## Current controlling checkpoint — 25 Dec 2026

Follow the [mandatory lifecycle integration and execution order](vlp-2.0/20-educational-quality-wiring.md#mandatory-lifecycle-integration-and-execution-order--25-dec-2026). Baseline `main` is **`6c73cec`** (synced with `origin/main`), which already includes Milestone 1 (`fd4e327`), Milestone 2 (`ab3f5b6`), generalized new-series auto-prep (`11c8fbc`), and the video-quality benchmark pass (`6c73cec`: contextual layouts, `pair_card_grid`, progressive reveals, MCQ per-option walkthrough, Marathi speech normalization, series initialization hook, and `v2_g1b_voice_sync` QA fixes). Preserve all completed work; do not repeat it, create duplicate engines, or introduce a new sprint.

**Current step:** **Batches A–D implemented and pushed to `main`** (from baseline `6c73cec`):
- **Batch A (`e76d272`):** Fixed `prep.js` 0-based vs 1-based MCQ status lookup (`lookupFieldStatus`), honest source verification semantics (`status_label`, `mapped_count`, `verified_count`), collapsible `#prep-advanced-editor`, and surfaced `initialize_series_for_preparation()` failures in `series_setup.py`.
- **Batch B (`485cdc6`):** Added config-driven `src/vlp/teaching_styles.py` (6 styles + `auto` recommendation, unknown-style rejection, deferred capability report), extended `build_syllabus_concept_lesson` with style-aware stage ordering, narration framing, explicit semantic `cue_bindings`, independent practice slide (`timer`), and revision slide (`takeaway_checklist` aligned with `@p1..@pN`).
- **Batch C (`503767b`):** Added `UPGRADE_MODES` (`rebuild_rerender`, `render_only`, `selective_scene`, `qa_only`), non-destructive `backup_existing_revision()` / `list_episode_revisions()`, `plan_episode_upgrade()`, `/api/v2/prep/upgrade-plan`, `/api/v2/prep/backup-revision`, style dropdown in `prep.js`, and upgrade controls preserving human-only gates.
- **Batch D (this commit):** Fixed `s05-practice` / `s06-revision` cue names caught by `Lesson.load()` + `validate()`, added `tests/test_batch_d_platform_styles_e2e.py` verifying Marathi, English, Mathematics, and IQ through the shared pipeline. Local `output/class4-scholarship-marathi/st-2-2/` contains `final.mp4` and `final-refined-preview.mp4` (untracked).

**Remaining owner/human gates (not auto-completed):**
- Run the Dashboard upgrade of `st-2-2 विरुद्धार्थी शब्द` (using `Backup revision` + `Rebuild & Re-render` / `Render only`), inspect unique-scene contact sheets & animation stages, and perform **actual Marathi listening review** before accepting the benchmark for bulk production/upgrades.
- `signoff`, `approve`, `upload`, and textbook crop verification remain strictly human-only terminal gates.
- Pre-existing local-state note: `tests/test_dashboard_syllabus_workflow.py` fails locally when `sources/.../prepared/st-2-2.prepared.json` exists because its fixture removes `templates/` but not `prepared/`.

**Working tree note:** Preserve local unstaged edit in `content/series/class4-scholarship-marathi.yaml`. Release remains blocked. No runtime implementation or human gates are authorized until owner approves the scoped plan.


## Visual Asset Selection wiring (25 Dec 2026 — local branch `feat/visual-asset-selection`, not pushed)

- Added `src/vlp/visual_asset_router.py` and wired it into `build_syllabus_concept_lesson()`: per-slide priority **verified textbook crop** (via `visual_assets.classify_fallback` + rights/review status; unverified, missing-rights, restricted, stale or changed crops fall back, never auto-verified) > **code-generated diagram** (teacher-supplied or `pedagogy_plan` diagram spec validated by `visual_diagrams.generate_diagram`, drawn by the `render/v2_layouts.py` diagram panel) > **contextual layout** (`split_callout`, `pair_card_grid`, `exam_trap_callout`, `takeaway_checklist`).
- Each slide records `visual_asset_plan` (selected source, reason, fallback action, candidates, deferred `reusable_asset_library` / `optional_image_ai`); lesson `meta.visual_asset_plan` summarises counts. `visual_asset_plan` is a non-rendered slide key in `lesson.py`.
- `st-2-2` re-rendered outside git with Practice + Revision slides (`contextual_hybrid`, Edge TTS): `/workspace/st-2-2-review/refined-v2/final.mp4`, 6 slides, 183.0 s, `qa.json` `_pass: true`, 0 defects, 0 warnings.
- Verification: `ruff` clean, `mypy` clean, focused `pytest` 237 passed (incl. 37 in `tests/test_visual_asset_selection.py`).

## Video Quality Benchmark pass (25 Dec 2026 — merged on `main` at `6c73cec`)

- **Strategy & series setup:** Marathi vocabulary/grammar/comprehension topics resolve to `marathi_prose` instead of `scaffold:marathi_unknown_genre`; `create_series()` and `ensure_series_from_sources()` invoke `initialize_series_for_preparation()` when local syllabus sources are present.
- **Marathi speech normalization:** Context-aware ordinals (`इयत्ता ४ थी` -> `इयत्ता चौथी`), option/question labels (`पर्याय क्र. ३`, `प्र. ८`), and `×` (`विरुद्ध` in Marathi vocabulary context vs `गुणिले` in Mathematics) without altering displayed slide text.
- **Contextual visuals & progressive reveals:** Syllabus concept lessons emit sentence-synced `@b1..@bN` cues and strategy-driven `visual_intent` (`split_callout` for Concept, 2-column `pair_card_grid` with vector bidirectional arrows for word pairs, `exam_trap_callout` warning panel for Common Mistakes).
- **MCQ per-option walkthrough:** Emits `@method`, `@why_right`, and `@why_wrong_{i}` cues + `why_steps`; `render/layouts.py` highlights each wrong option in turn (active error frame + vector `×`) and updates the bottom rationale card in sync with narration.
- **`v2_g1b_voice_sync` QA fixes:** Recognizes `practice_prompt` as a practice question cue, excludes declared `practice_pause` timer windows from inter-caption dead-air gaps, aligns caption boundaries to `work/timeline.json`, and prevents standalone Marathi `लक्ष` ("attention") from parsing as `100000`.
- **Verification:** `st-2-2` refined preview rendered outside git with Edge TTS (`mr-IN-AarohiNeural`, 130.7 s, `qa.json` `_pass: true`, `v2_g1b_voice_sync: PASS`, 0 warnings). Ready for owner review and push approval.

## Milestone 1 — Automated Source-Driven Lesson Preparation (Steps A–H complete; pushed to `origin/main` as `fd4e327`)

- **Combined branch / worktree:** `feat/vlp-m1-source-driven-prep` at `/workspace/vlp-m1-merge` (branched from `origin/main` `de80e19`, merging `feat/m1-source-prep-core` `977cd40` and `feat/m1-dashboard-review-bulk` `9882111` plus live contract alignment and integration tests).
- **Implemented & integrated (Steps A–G):**
  - `src/vlp/source_intelligence.py`: Source extraction, checksum-keyed caching, classification, content-based question-to-objective mapping, and official answer-key verification (preserving printed option order).
  - `src/vlp/teaching_bank.py`: Scoped reusable teacher-reviewed teaching content store (`sources/_teaching_bank/bank.json`) with consumer tracking and stale-approval rollback on version bump.
  - `src/vlp/lesson_prep.py` + `src/vlp/exam_lesson.py`: Automatic template preparation (`prepare_objective`, `load_prepared_objective`, `save_teacher_field_edits`, `prepare_series_bulk`), 9-status field vocabulary, mandatory vs optional source separation (`practice-papers` and `notes` never block), syllabus-weight duration budget, and pedagogy/QA wiring.
  - `src/vlp/dashboard/prep_workspace.py`, `src/vlp/dashboard/batches.py`, `src/vlp/dashboard/app.py`, `src/vlp/dashboard/static/js/prep.js`: Guided 7-step Teacher-Review Workspace (`#prep`), Batch Bulk Prep (`#batch/prep`), `/api/v2/prep/*` CSRF-protected endpoints, live `vlp.lesson_prep` contract binding (`backend_mode: "lesson_prep"`), inline plain-text field edits (including `mcqs[N].*` -> `mcqs.{N-1}.*` translation), and disabled terminal-only human gates (`approve_enabled: False`, `signoff_enabled: False`, `upload_enabled: False`).
- **Step H pilot benchmark (objective `2.2` `विरुद्धार्थी शब्द`, real April 2026 Marathi Paper 1 PDF + `2026-A.json` + Balbharati textbook in isolated `/tmp/vlp-m1-pilot`):**
  - Auto-extracted and mapped Q8 (`विलंब > घाई`, option `3`, `VERIFIED` against `2026-A`, printed option order preserved), surfaced syllabus + textbook candidate pages (`[16, 21, 27, 32, 38, 67, 90]`), kept missing teacher explanations `MISSING` with `render_eligible == False`, and confirmed missing optional `practice-papers`/`notes` do not block.
  - After supplying reviewed Marathi fields with `save_to_bank=True`, `render_eligible == True`, 0 blocking fields, 3 reusable bank items saved, lesson built cleanly (`4` slides, `educational_qa` 0 blocking findings, syllabus-weight duration budget `315–360s` / estimated `155.6s`, printed option order preserved, `eligible == True` with `approve`/`signoff`/`upload` disabled).
  - Confirmed stale-approval rollback (`approved` -> `reviewed`) on both direct field edits and reusable teaching-bank version updates (which also mark the prepared record stale and block video production until re-reviewed).
- **Tests:** `tests/test_lesson_prep_core.py`, `tests/test_m1_prep_workspace.py`, `tests/test_m1_integration.py`, `tests/dashboard_m1_prep_ui.mjs`, `tests/dashboard_six_tasks_ui.mjs`.
- **Next:** Milestone 2 (Steps I–J), completed below.

## Milestone 2 — Bulk Preparation Across 28 Marathi Objectives & Regression (Steps I–J complete locally; not pushed)

- **Branch / worktree:** `feat/vlp-m2-bulk-prep-regression` at `/workspace/vlp-m2-bulk-prep`, from `origin/main` `fd4e327`.
- **Step I (real sources, temporary copy):** `prepare_series_batch` prepared all **28** Marathi objectives: 0 failed, 0 render-ready, `auto_render_triggered: False`, `missing_sources: 0`. All 4 official units are present (आकलन 24%, शब्दसंपत्ती 40%, कार्यात्मक व्याकरण 32%, भाषाविषयक सामान्यज्ञान 4%).
  - April 2026 Paper 1: **25** Marathi questions extracted (Q1–Q25), every one with 4 printed options. **24** mapped to objectives and verified against `2026-A.json`. Q13 is unmapped because its wording names no objective.
  - 18 objectives `partially_prepared`, 10 `blocked` with no mapped question (1.3, 1.4, 1.5, 2.1, 2.4, 2.7, 2.10, 3.1, 3.4, 3.9). 0 unsupported concept families.
  - Resume skipped all 28 without touching a teacher edit; `force=True` kept teacher-supplied fields; one simulated failure (`st-3-4`) did not stop the other 27.
- **Bugs fixed:** Q11 lost because OCR read `11.` as `1.` (and its text was glued into Q10's options); Q19/Q21 option markers damaged by OCR; trailing-noise cleanup deleting a real final `व`; long source blocks truncated at 600 characters (later syllabus rows and textbook page 45 were lost); generic title words attaching unrelated textbook pages; passage questions Q16/Q19 drifting to 3.3; Q5, Q9 and Q2 wording not matched.
- **Step J:** `tests/test_m2_bulk_prep_regression.py` (synthetic fixtures always run; real-source checks only when the local sources exist). Traceability updated in `docs/vlp-2.0/20-educational-quality-wiring.md`.
- **Steps I–J — New-Series Automatic Preparation Generalisation (`feat/new-series-auto-prep`, based on `origin/main` `aa69d70`; committed locally, not pushed):**
  - Configuration-driven subject & concept-family strategy resolution in `src/vlp/source_intelligence.py` (Marathi, Mathematics, IQ/Reasoning, English, Science) with explicit `unsupported_subject` / `unsupported_concept_family` reporting and no silent fallback.
  - Deterministic source/answer-key SHA-256 checksum invalidation in `src/vlp/lesson_prep.py` (`prepare_series_bulk(..., resume=True)` never reuses stale prep records, preserves valid teacher-reviewed fields, flags changed MCQs for re-review, and rolls back stale video approvals via `StateStore`).
  - Dynamic `source_mode` (`textbook_based`, `syllabus_based` / `textbookless_iq`, `combined`) + automatic series initialization (`initialize_series_for_preparation`) surfaced in `#prep` without auto-rendering or bypassing human approval gates.
  - Cross-series acceptance suite: `tests/test_new_series_auto_prep.py` (Scenarios A–E, unsupported reporting, checksum invalidation, no auto-render; synthetic fixtures clearly distinguished from real-source Marathi verification).
- **Next owner action:** sync the PC with this branch after review, then review objective `2.2` in the Teacher-Review workspace, supply the teacher-written explanations, and render the `2.2` sample video. Approve, signoff, and upload stay terminal-only.

## Current status — 25 Dec 2026 (baseline `origin/main` `55abde5`)

Owner review is **pending** across all six owner tasks. Release remains **blocked** and no human approval, signoff, or upload has been run.

The six-task integration stabilization was divided in parallel off `origin/main` (`55abde5`):
- **Zumi's half (branch `fix/zumi-six-task-integration`, local, not pushed):**
  - **Architecture connection (Step 4):** Connected `build_syllabus_concept_lesson` / `build_syllabus_episode_lesson` to `pedagogy_plan` canonical `pedagogy_stage` values, `source_mode` vocabulary, `subject_strategies.resolve_strategy`, `depth_profiles.duration_budget_for_syllabus_weight`, and `educational_qa.check_lesson_structure_and_explanations`. Wired `check_lesson_structure_and_explanations` into runtime `sprint16_wiring.run_v2_qa_checks` and `qa.py`.
  - **Runtime workflow verification (Step 6):** Verified CLI (`Pipeline.script`) and Dashboard (`generation_worker` / `exam_lesson.build_exam_lesson`) share `build_syllabus_episode_lesson` -> `build_syllabus_concept_lesson`. Fixed `Pipeline.script` so complete syllabus lessons advance from `planned` to `scripted`, and fixed `dashboard/sprint17_workflow.rerender_dirty_chunks_workflow` so `Series` labels resolve without crashing, `render_block_reason` / `LessonError` return `status: "blocked"`, and stale `approved` state rolls back persistently on slide edit. Added end-to-end integration tests (`tests/test_zumi_six_task_integration.py`) covering build, review, render (silent TTS), QA, guarded slide edit, selective chunk re-render, restitch, and stale-approval invalidation.
  - **Baseline lint/type cleanup & docs reconciliation (Step 8):** Resolved baseline `ruff` (2 errors) and `mypy` (11 errors) issues; reconciled `NEXT_TASK.md`, `PROGRESS.md`, `KNOWN_ISSUES.md`, `17-development-handoff.md`, and the Architecture Integration and Traceability Matrix in `20-educational-quality-wiring.md`.
- **Lumi's half (parallel branch `fix/lumi-six-task-verification`, owned by Lumi):**
  - Baseline verification, Task 1 answer-key verification, Task 2 syllabus/source verification, Task 5 duration planning, and Task 6 sample gate (विरुद्धार्थी शब्द, syllabus objective 2.2). Not verified by Zumi; do not treat as complete until Lumi reports and owner reviews.

**Next step:** Merge Lumi's and Zumi's stabilization branches, obtain owner review of Tasks 1–5, and supply the teacher-written template `templates/st-2-2.syllabus-lesson.json` for syllabus objective 2.2 (विरुद्धार्थी शब्द) to unblock Task 6 real sample rendering. The verified answer is not missing: the box answer key `answer-keys/2026-A.json` records Q8 = option 3.

**Controlling rules:** Follow the [owner execution sequence](vlp-2.0/20-educational-quality-wiring.md#owner-execution-sequence-controlling-order--24-dec-2026) and the [architecture integration and traceability gate](vlp-2.0/20-educational-quality-wiring.md#mandatory-architecture-integration-and-traceability-gate-all-eq-packages). No new dependencies, no AI-generated lesson explanations, no duplicate pedagogy or rendering engines, no HyperFrames/Whisper/new teaching styles, and no bypass of human approval.

## Combined stabilization branch — 25 Dec 2026 (`fix/vlp-six-task-stabilization`, local, not pushed)

Lumi's half (`fix/lumi-six-task-verification`, `5fe6f35`) and Zumi's half (`fix/zumi-six-task-integration`, `76838ef`) are merged locally on `fix/vlp-six-task-stabilization`. Owner review is **pending** for all six tasks; nothing here marks a task complete.

- **Conflicts resolved:** `src/vlp/exam_lesson.py` keeps Lumi's answer-key verification (`sources_root`, `_verify_syllabus_mcq_answer`, `answer_verification`, `answer_verification_errors`, multi-option answers) together with Zumi's `subject` argument, `pedagogy_stage` tags, `source_mode`, `strategy_id`, `depth_profile`, and build-time educational QA. `src/vlp/source_pages.py` keeps Lumi's index-based page loop (equivalent to Zumi's type-comment fix; mypy clean).
- **Test fixture adjustment:** three synthetic-fixture tests in `tests/test_zumi_six_task_integration.py` were blocked by the new answer-verification gate. Their synthetic MCQ now carries a clearly labelled synthetic `paper_ref` and synthetic human-verification marker. The gate itself is unchanged.
- **Task 6 (2.2):** The 2.2 answer key is **present** on the box: `/workspace/vlp-six-tasks/sources/msce-scholarship/class-4/paper-1/marathi/answer-keys/2026-A.json` records Q8 = option 3 (official MSCE PSE Class 4 April 2026 Set A final answer key). It is a local, untracked source file, so it is not inside this worktree's checkout. The verified answer is therefore **not** missing. The required missing input for the sample is the teacher-written template `templates/st-2-2.syllabus-lesson.json` (teacher-written `concept.explanation`, `examples.items`, `examples.explanation`, `common_mistake.explanation`, and MCQ `method`, `why_right`, `why_wrong`). Practice papers and notes are also missing. No sample video was rendered.
- The separate Planner loading fix is not part of this branch.

## Historical checkpoint — Six owner tasks runtime wiring (24 Dec 2026, merged in `55abde5`)

- Task 3: `GET /api/planner` calls `discover_series_from_sources`, creating or finding a series for every `sources/` scope with an official syllabus and syncing one episode per sub-topic; `POST /api/setup/series` uses `ensure_series_from_sources`.
- Task 2: `class4-scholarship-marathi.yaml` lists the 28 syllabus sub-topics; duplicate `lesson-0302` removed; OCR title fixed via `deduplicate_episode_entries`.
- Tasks 4 and 5: `build_exam_lesson` builds syllabus sub-topic lessons from a teacher template via `build_syllabus_concept_lesson`; QA uses the syllabus-weight duration budget.
- Task 6: render is blocked while required explanations are `MISSING`. No teacher template for 2.2 exists on the box, so the sample video is not rendered.

## Sprints 13-18 local review (23 Dec 2026)

Release remains **blocked**. See [verification](autopilot/PROGRESS.md) and [integration gaps](autopilot/KNOWN_ISSUES.md).

Next, reconcile Phase A exam, level, paper, subject, medium, assessment and objective records. Establish an independent source of expected scope IDs before using the release packet. Keep Q132/Q133 and unverified sources open.

## Checkpoint — 23 Dec 2026

- **V2-PREFLIGHT-01 fixed** in `b66ec1b`: `content/lessons/example/ex01.json` restored to `"theme": "chai_hybrid"` (no test, default or precedence change).
- **Sprint 14 (Phase B) packages B1–B4 implemented and verified** on branch `sprint-14-integrated` (built from `b66ec1b`; Branch A `15ebc11` B1 + B4 G1a/G1b QA and Branch B `898a32b` B2/B3 depth profiles, pedagogy plans and subject strategies merged with zero conflicts; B4 end-to-end wiring in `src/vlp/sprint14_pipeline.py`). **Pushed fast-forward to `origin/main` per owner instruction (23 Dec 2026).**
- Learning note: [R-14](engineering-learning/sprint-notes/R-14.md).
- **Sprint 14 follow-up improvements (tracked for owner review — do not miss):**
  1. **S14-IMP-01 (B1 ↔ B2 contract cleanup):** Unify short/long medium codes (`mr`/`marathi`, `en`/`english`, `hi`/`hindi`) and separate `scope_units` vs `teaching_units` directly inside `src/vlp/source_mode.py` and `src/vlp/subject_strategies/` instead of translating in `src/vlp/sprint14_pipeline.py`.
  2. **S14-IMP-02 (CLI / `exam_lesson.py` V2 wiring + optional local Ollama hook):** Wire `sprint14_pipeline.py` as an opt-in V2 generation path in `exam_lesson.py` / CLI with deterministic fallback and optional local-only Ollama adapter.
  3. **S14-IMP-03 (`G1a` stress-test on real repo lessons):** Run `check_g1a_numeric_consistency` across all existing Marathi/English lesson JSONs and tighten Marathi fractions, percentages, and compound number words.
  4. **S14-IMP-04 (Ledger sync):** Keep `docs/autopilot/PROGRESS.md` synchronized as Sprint 14 real-content qualification items close.
- **Real-content qualification remains BLOCKED** on owner inputs: Balbharati Maths textbook PDFs, the IQ syllabus PDF, a voiced legacy Version A render (or owner approval of a blocked comparison), and D4 (depth/rubric) / D5 (schema) sign-off. Synthetic fixtures prove contracts only and are not coverage evidence.
- **Sprint 15 (Phase C) packages C1–C4 implemented and verified** on branch `sprint-15-integrated` (built from `origin/main` `41abf71`; Branch A `a6fcd27` C1 asset registry + C3 contextual layouts and Branch B `8e0e23d` C2 original diagrams merged with zero conflicts; C4 end-to-end wiring in `src/vlp/sprint15_visual_pipeline.py` with `tests/test_sprint15_integration.py`). **Pushed fast-forward to `origin/main` (`fde39ff`) per owner instruction (23 Dec 2026).**
- Learning note: [R-15](engineering-learning/sprint-notes/R-15.md).
- **Sprint 15 human gates (not auto-approved):** S10-02 human verification of permitted textbook crops on real rendered frames, and D8 owner visual review of layouts/contact sheets. Unverified, rejected, restricted or missing crops are surfaced as `blocked_unverified_crop`. Real-content visual qualification (real frame/contact-sheet evidence on owner textbooks) remains pending owner inputs.
- **Sprint 16 (Phase D) packages D1–D4 implemented and verified** on branch `sprint-16-integrated` (built from `origin/main` `fde39ff`; Branch A `278c4a8` D1 renderer comparison + D2 editable timeline cues and Branch B `79ee4d0` D3 voiced G1b / pronunciation / sync QA merged with zero conflicts; D4 end-to-end wiring in `src/vlp/sprint16_render_pipeline.py` with `tests/test_sprint16_integration.py`). **Pushed fast-forward to `origin/main` (`a810c6c`) per owner instruction (23 Dec 2026).**
- Learning note: [R-16](engineering-learning/sprint-notes/R-16.md).
- **Sprint 16 human/owner gates (not auto-approved):** D6 owner approval before adopting any new renderer dependency (HyperFrames, Manim, etc.; pipeline falls back to `pillow_ffmpeg`), teacher listening review of real voiced outputs, and R-11.4/5 comparative audio/animation evidence on real C-voiced renders. Synthetic WAV fixtures prove contracts only (no false audio pass, changed-chunk cache/resume, fallback) and are not voiced-render evidence. Phase E handoff fingerprints (scene/asset/cue/renderer/config/combined) are produced per chunk.
- **Sprint 17 (Phase E) packages E1–E4 implemented and verified** on branch `sprint-17-integrated` (built from `origin/main` `a810c6c`; Branch A `76ef3f9` E1 guarded slide editor + E3 manual-edit persistence/recovery and Branch B `939176a` E2 quick actions, read-only evidence, storyboard context & curriculum coverage workspace merged with zero conflicts; E4 dashboard orchestration in `src/vlp/dashboard/sprint17_workflow.py`, additive `/api/v2/*` routes in `src/vlp/dashboard/app.py`, and `tests/test_sprint17_integration.py`). **Pushed fast-forward to `origin/main` (`85ce798`) per owner instruction (23 Dec 2026).**
- Learning note: [R-17](engineering-learning/sprint-notes/R-17.md).
- **Sprint 17 human/owner gates (not auto-approved):** D7 visual/UX dashboard review and owner acceptance of the guarded slide editor, storyboard return context, and coverage workspace. Approval, sign-off, upload, and `S10-02` crop verification remain strictly human-gated (`approve_enabled=False`, `signoff_enabled=False`, `upload_enabled=False`).
- **Sprint 18 (Phase F) packages F1–F4 implemented and verified** on branch `sprint-18-integrated` (built from `origin/main` `85ce798`; Branch A `e4a7a55` F1 all-exam reconciliation + F2 quality/regression matrix and Branch B `e2898ac` F3 security boundary audit, backup/restore, mock-publish idempotency/retry guardrails and workload measurement merged with zero conflicts; F4 unified release-readiness packet and operator handover in `src/vlp/sprint18_release_readiness.py` with `tests/test_sprint18_integration.py`). Landed on main at f74eb1c. Phase acceptance remains open.
- Learning note: [R-18](engineering-learning/sprint-notes/R-18.md).
- **Sprint 18 release status (honest):** automated code readiness can be green, but **universal real-content qualification is NOT met** and the owner release decision stays `PENDING_OWNER_REVIEW`; scoped residual risk is never reported as universal qualification.
- **Remaining owner/human items after Sprint 18 (not auto-approved):**
  1. The 4 Sprint 14 post-review follow-ups `S14-IMP-01..04` listed above.
  2. Real textbook PDFs (Balbharati Maths) for textbook-backed scopes.
  3. IQ syllabus PDF and rule bank.
  4. Real voiced renders and teacher listening review (including R-11.4/5 comparative audio/animation evidence).
  5. `S10-02` human verification of permitted textbook crops on real rendered frames.
  6. `D4` / `D5` sign-off, `D6` renderer dependency approval, `D7` dashboard UX review and `D8` visual review.
  7. Final Phase F owner release decision (universal release approval, scoped residual-risk acceptance, or rejection).
- Episode verification, sign-off, approval and upload remain separate, strictly human-controlled gates.

## Earlier checkpoint (pre-Sprint 14 readiness, superseded above)

**P0 — VLP 2.0** Sprint 13.4 consolidation completed. [Owner-approved requirement transfer](vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md) · [Source-mode specification and five-reference review](vlp-2.0/phase-a/10-sprint-13.3-syllabus-driven-content.md) · [Sprint 13.3 learning](engineering-learning/sprint-notes/R-13.3.md) · [Actual VLP video audit](vlp-2.0/phase-a/09-sprint-13.2-video-audit.md) · [Sprint 13.2 learning](engineering-learning/sprint-notes/R-13.2.md) · [Sprint 13.1 review](vlp-2.0/phase-a/08-sprint-13.1-review.md) · [Coverage inventory](vlp-2.0/phase-a/07-syllabus-coverage-matrix.md) · [Sprint 14 readiness & prompt](vlp-2.0/phase-a/06-phase-b-readiness-prompt.md) · [Learning](engineering-learning/sprint-notes/R-13.1.md).

## Historical Phase A checklist (superseded)

Read the [single execution plan](vlp-2.0/19-execution-plan.md) first after AGENTS.md and the roadmap. It provides the current gate/checklist, ordered work packages and exit criteria for each Sprint 14–18, plus resume protocol. No restart of 11/12 or of completed Phase A documentation.

**Checkpoint:** Phase A / pre-Sprint 14 / A-READY-01. **State: BLOCKED for runtime implementation; read-only preflight and evidence collection may proceed.** Owner has approved documentation/roadmap consolidation only; D4/D5/Wave 1 source-mode/strategy and B implementation approval remain pending. Reviewed remote base `a1f9ec53`; no local checkout or test run (Git HTTPS certificate error). Reconcile latest main and actual working tree before work.

1. **First:** verify actual repo/CI baseline. [V2-PREFLIGHT-01](autopilot/KNOWN_ISSUES.md): previous CI run [51132916325](https://github.com/PrashantSury/video-lesson-pipeline/actions/runs/51132916325) failed two theme-default assertions on all four Windows/Linux Python jobs; Ruff/mypy passed. Reproduce, trace desired default/fixture/precedence, propose minimal owner-approved stabilization, run full verification and confirm green CI. Do not change theme behavior or test expectations without confirming intended contract.
2. Collect and verify independent Wave 1 syllabus/edition/paper/medium/objectives/required resource rights, Q133 IQ syllabus/bank/source-mode and original question validation, plus poetry and prose, maths, English and science. Resolve affected S10-05; N/A only where textbook is non-required. Record missing scopes as BLOCKED, never claim coverage from fixtures.
3. Recover Q132 uploaded-video source/lesson/revision/QA/chunks/voice evidence, actual matched voiced A or get owner-approved pinned legacy capture plan marked BLOCKED; review storyboard direction, D4/D5/rubric/schema and Q132/Q133 acceptance contracts. Follow all A-READY-02–06 in the execution plan; D8 layout adoption before 15, D6 before PoC/dependency adoption; S10-02 real crop proof before visual qualification.
4. Present Phase A readiness results and learning/design proposal; obtain explicit owner approval for B after mandatory scoped gates and baseline are satisfied. Then use the [Sprint 14 implementation prompt](vlp-2.0/phase-a/06-phase-b-readiness-prompt.md), starting with B1, not visuals/editor. Record approvals and the next exact package.
5. Follow 14 → 15 → 16 → 17 → 18, accepting each phase before starting the next. Do not interpret roadmap approval as runtime approval; full all-exams closure in 18. Existing human gates, source YAML, workflow, dependency and compatibility constraints remain.

## Previous active items (still open)

### Historical Sprint 10 completion and remaining owner gates (applied to VLP 2.0)

[Planner Concept B (B.1–B.6)](planner-redesign/PROGRESS.md) is **complete** and pushed to `main` (`d1fd6db..a14eff8`). 70 focused pytest cases, all 10 Node DOM suites, Ruff, and mypy (107 files) pass. Owner manual browser checks remain open for additional widths, dark mode, zoom and assistive technology. No API or approval changes.

Dashboard follow-up — review the local [Batch History extension](dashboard/HANDOVER.md#batch-history) and [restart checks](dashboard/TESTING.md#batch-history). The previous push covered only the [Dedicated Batch view](dashboard/HANDOVER.md#dedicated-batch-view) and its [test results](dashboard/PROGRESS.md). Also review the [Planner drawer and bulk confirmation](dashboard/HANDOVER.md#planner-video-confirmation) on an existing draft with multiple placements. Try a theme and close without generating. See the [test ledger](dashboard/PROGRESS.md) for verification results.

All Sprint 10 implementation items (`10.0`, `R-10.1A`–`E`, `R-10.2A`–`K`, and `R-10.3`–`R-10.8`) are **implemented and tested** on `sprint-10` and synced to `main`. Preserve the local Marathi series YAML edit.

Read [rules](../AGENTS.md), [introduction](../README.md), [roadmap](ROADMAP.md), [plan](autopilot/sprint-10/README.md), [requirements](autopilot/sprint-10/REQUIREMENTS.md), [ledger](autopilot/sprint-10/PROGRESS.md), [decisions](autopilot/DECISIONS.md), [open issues](autopilot/KNOWN_ISSUES.md), and [handover](autopilot/HANDOVER.md).

Remaining Sprint 10 owner/human review gates and applicable inputs to consolidated Phase A–F:
- **R-10.4 storyboard review**: owner visual review of the three contextual layout families.
- **S10-01**: external live portal coverage limits (AISSEE HTTP `403`, MSCE Std 4/7 JS SPAs).
- **S10-02**: human verification of permitted textbook crops on real rendered episode frames.
- **S10-05**: edition/profile reconciliation for `jnvst/class-5` and `msce-scholarship/{class-4,class-7}` (input to Wave 1 readiness, then each new wave; inherited R-11.1/2 final closure in 18).

Do not start standalone Sprints 11 or 12. All requirements transferred to their [owning VLP 2.0 phases](vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md); pending phase-level implementation approval and evidence. Sprint 17 owns full editor and dashboard UX; Sprint 18 owns universal qualification/release.
