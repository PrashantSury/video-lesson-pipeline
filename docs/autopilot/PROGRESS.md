# Progress

## VLP 2.0 six-task integration stabilization — Zumi's half (25 Dec 2026, `fix/zumi-six-task-integration` off `55abde5`)

- **Educational architecture wiring (`src/vlp/exam_lesson.py`, `src/vlp/sprint16_wiring.py`, `src/vlp/qa.py`):**
  - `build_syllabus_concept_lesson` now tags each slide with its canonical `pedagogy_plan` `pedagogy_stage` (`concept`, `guided_application`, `misconception`, `practice`), resolves `source_mode` honestly (`syllabus`, `combined`, or `blocked`), reuses `subject_strategies.resolve_strategy` (recording `strategy_id`, e.g. `scaffold:marathi_unknown_genre` for Marathi vocabulary where no dedicated strategy exists yet), records `depth_profile` from `duration_budget_for_syllabus_weight`, and runs `educational_qa.check_lesson_structure_and_explanations` at build time (blocking on banned filler headings or `MISSING` fields).
  - Wired `educational_qa.check_lesson_structure_and_explanations` into runtime `sprint16_wiring.run_v2_qa_checks` and enforced `lesson_structure` in `qa.py` so `vlp qa` fails on banned filler slides, `MISSING` explanations, or incomplete MCQ option explanations.
- **Complete runtime workflow fixes (`src/vlp/pipeline.py`, `src/vlp/dashboard/sprint17_workflow.py`):**
  - `Pipeline.script` now advances complete (non-blocked) syllabus sub-topic lessons from `planned` to `scripted` in `StateStore`, unblocking `vlp script` -> `vlp review` -> `vlp render` -> `vlp qa`.
  - Fixed `rerender_dirty_chunks_workflow` to resolve `Series` labels safely without crashing (`series.key` `AttributeError`), enforce `render_block_reason` / catch `LessonError` with clean `status: "blocked"`, persist `pipe.sync(ep)` stale-approval rollback on disk (writable store open), and accept optional `tts_provider` for deterministic offline testing.
  - Resolved baseline `ruff` (2 errors in `dashboard/planner.py`, `exam_lesson.py`) and `mypy` (11 errors in `exam_lesson.py`, `source_pages.py`) issues.
- **Integration tests & docs:** Added `tests/test_zumi_six_task_integration.py` (5 end-to-end tests including real silent-TTS render, QA, guarded slide edit, selective 1-chunk re-render, restitch, and stale approval invalidation) and reconciled `docs/NEXT_TASK.md`, `docs/autopilot/KNOWN_ISSUES.md`, `docs/vlp-2.0/17-development-handoff.md`, and the Traceability Matrix in `docs/vlp-2.0/20-educational-quality-wiring.md`.
- **Owner review & Lumi's half:** Owner review remains pending for all six tasks. Baseline verification, Task 1 answer-key verification, Task 2 syllabus/source verification, Task 5 duration planning, and Task 6 sample 2.2 gate are owned by Lumi on `fix/lumi-six-task-verification`.

## Combined stabilization branch — 25 Dec 2026 (`fix/vlp-six-task-stabilization`, local, not pushed)

Lumi's half (`fix/lumi-six-task-verification`, `5fe6f35`) and Zumi's half (`fix/zumi-six-task-integration`, `76838ef`) are merged locally on `fix/vlp-six-task-stabilization`. Owner review is **pending** for all six tasks; nothing here marks a task complete.

- **Conflicts resolved:** `src/vlp/exam_lesson.py` keeps Lumi's answer-key verification (`sources_root`, `_verify_syllabus_mcq_answer`, `answer_verification`, `answer_verification_errors`, multi-option answers) together with Zumi's `subject` argument, `pedagogy_stage` tags, `source_mode`, `strategy_id`, `depth_profile`, and build-time educational QA. `src/vlp/source_pages.py` keeps Lumi's index-based page loop (equivalent to Zumi's type-comment fix; mypy clean).
- **Test fixture adjustment:** three synthetic-fixture tests in `tests/test_zumi_six_task_integration.py` were blocked by the new answer-verification gate. Their synthetic MCQ now carries a clearly labelled synthetic `paper_ref` and synthetic human-verification marker. The gate itself is unchanged.
- **Task 6 (2.2):** The 2.2 answer key is **present** on the box: `/workspace/vlp-six-tasks/sources/msce-scholarship/class-4/paper-1/marathi/answer-keys/2026-A.json` records Q8 = option 3 (official MSCE PSE Class 4 April 2026 Set A final answer key). It is a local, untracked source file, so it is not inside this worktree's checkout. The verified answer is therefore **not** missing. The required missing input for the sample is the teacher-written template `templates/st-2-2.syllabus-lesson.json` (teacher-written `concept.explanation`, `examples.items`, `examples.explanation`, `common_mistake.explanation`, and MCQ `method`, `why_right`, `why_wrong`). Practice papers and notes are also missing. No sample video was rendered.
- The separate Planner loading fix is not part of this branch.

## YouTube-style playback speed control (23 Dec 2026, `feat/vlp-2.0-tts-s16-s17`)

- **Playback speed (`playback-speed.js` -> Approval Gate player in `app.js`/`review.js`, Chunks QA player in `views.js`):** Added a **Playback speed** selector with the YouTube steps `0.25x`, `0.5x`, `0.75x`, `Normal (1x)`, `1.25x`, `1.5x`, `1.75x`, `2x` beside both dashboard video players. It uses the native `playbackRate` + `defaultPlaybackRate` of the muxed MP4 (picture and narration stay on one media clock) and sets `preservesPitch` (plus `moz`/`webkit` fallbacks) so Marathi voices keep their natural pitch. The saved choice is re-applied on `loadstart`, `loadedmetadata`, `canplay`, `play`, `playing` and `ratechange`, survives episode/chunk switches, and is remembered in `localStorage` (`vlp.ui.speed`, safe try/catch). Player-only: the rendered video file is not changed. Slide timelines seek and highlight from `video.currentTime`/media events, so speed changes never break A/V sequence. Approve and Signoff stay disabled.

## Marathi Spoken-Form TTS + Sprint 16–17 Production Wiring (23 Dec 2026, `feat/vlp-2.0-tts-s16-s17`)

- **Marathi spoken-form TTS normalization (`builtin:mr-spoken`, `speech.py`):** Added `MarathiSpokenNormalizer` running inside `speech.resolve()` after English-to-Devanagari transliteration, with Devanagari-safe boundaries (`(?<![\u0900-\u097F])`), visual symbol cleanup (`→` / `->` / `—`), layered overrides (`lesson.spoken_mr` > `style.translit.mr.spoken_words` > `builtin:mr-spoken`), opt-out flag (`spoken_normalize: false`), and `spoken_mr` chunk hash invalidation. Slides retain formal textbook Marathi while `edge-tts` receives natural spoken forms.
- **Sprint 16 production wiring (`sprint16_wiring.py` -> `pipeline.py`, `qa.py`):** `Pipeline.render()` now writes `work/timeline_cues.json` and records `v2_cues` metadata in `chunks/manifest.json`; `qa.gate()` runs Hard Gate G1a (`educational_qa.check_g1a_numeric_consistency`) and voiced G1b (`voice_sync_qa.evaluate_voiced_g1b`) into `qa["_v2_qa"]` and surfaces real defects in `_warnings`.
- **Sprint 17 Slide Editor & Coverage UI + dirty-chunk re-render (`sprint17_workflow.py`, `dashboard/app.py`, `slide-editor.js`, `planner.js`):** Added `POST /api/v2/editor/rerender` and `rerender=true` support on slide edits/quick actions to re-render only dirty chunks and restitch `final.mp4`; wired **Edit slides** drawer and **Curriculum coverage** panel into the Planner UI with plain-English labels and human-review gates kept disabled.
- **Engineering learning note:** Added [R-20](../engineering-learning/sprint-notes/R-20.md).

## VLP 2.0 production wiring (23 Dec 2026, `feat/vlp-2.0-wiring`)

Wired Sprints 14–15 into the live dashboard build and render path:
- **Sprint 14 content wiring (`v2_adapter.py` -> `exam_lesson.py`):** `build_exam_lesson` now runs `sprint14_pipeline.run_objective` deterministically (default-on V2 with `use_v2=False` / `pipeline_version: v1` opt-out and safe fallback), attaches schema-valid V2 metadata (`depth_profile`, `source_mode`, `provenance_digest`, `pedagogy_stage`, `visual_intent`), and replaces verbatim recap repetition with synthesized Key Takeaways.
- **Sprint 15 visual wiring (`render/v2_layouts.py` -> `render/layouts.py`):** Live compositor now renders pedagogy stage pills, 2-column vocabulary card grids, split-pane callout panels (Exam Tip / Exam Trap), numbered worked-step cards, Key Takeaways checklists, and 4 pure-Pillow diagram types (`place_value`, `number_line`, `fraction_bar`, `concept_flow`) with automatic dark/light contrast.
- **Devanagari split-matra fix (`textbook.py`, `render/text.py`):** Repaired Balbharati PDF span-split duplicate matras (`घमघमा   ाट` -> `घमघमाट`), thin spaces, and cross-script Bengali-to-Devanagari matra artifacts, plus wrap-time combining-mark guards.
- **Rebuild lesson support (`dashboard/app.py`, `generation_jobs.py`, `generation_worker.py`, `planner.js`):** Added `pipeline_version` to regeneration digests, honored `needs_regeneration` in `/api/generate`, and added a plain-English **Rebuild lesson** action in the Planner.
- **Engineering learning note:** Added [R-19](../engineering-learning/sprint-notes/R-19.md).

## Sprints 13-18 local review (23 Dec 2026)

Post-push check of `7feb8a0` on Linux: full pytest 2410 passed, 1 skipped; Ruff passed; mypy passed (144 source files); Node DOM suite passed. Two gaps remained and were fixed on `fix/post-review-regression`: `ObjectiveLedger.add`/load accepted `not_applicable` or `blocked` objectives recorded as PASS, and a lesson theme change could overwrite a concurrent guarded slide edit (theme writes now share the editor lock). After these fixes: full pytest 2422 passed, 1 skipped. Release remains blocked; see [known issues](KNOWN_ISSUES.md).

## VLP 2.0 execution plan (22 Dec 2026)

Owner requested execution instructions aligned with the 13.4 consolidation. [Execution plan](../vlp-2.0/19-execution-plan.md) documents preflight A-READY-01–06, ordered packages B1–F4, phase entry/exit, authorization checkpoints and resume instructions. Current pointer A-READY-01 in [NEXT_TASK](../NEXT_TASK.md). No production code or phase approval. Reviewed actual CI on `a1f9ec53`: four jobs red on two theme-default pytest assertions, Ruff/mypy pass; predecessor `116ea5e` also red. V2-PREFLIGHT-01 open; do not implement Sprint 14 until baseline and readiness resolved. No local tests (Git checkout certificate verification failed); Static validation: 18 Markdown files, 552 relative file links resolving (file paths, not heading anchors), balanced code-fence counts and 26/26 execution package/checklist IDs; no source, workflow or dependency edits.

## Sprint 13.4 — Roadmap consolidation (2026-12-22)

Owner removed standalone Sprints 11/12; [13-group transfer map](../vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md) retains every requirement, original evidence IDs and release checklist, assigns Wave 1 readiness and 14–18 ownership. All transferred implementation open; no independent stage in active roadmap. Original plan marked superseded, all-applicable exam gate retained in 18. Docs-only; no full runtime tests (no checkout, HTTPS certificate error), docs scope/link validation separately. Phase A evidence/sign-off pending.

## Sprint 13.3 — P0 syllabus-driven subject intelligence (2026-12-22)

Reviewed five external reference uploads (2 maths, 2 reasoning, 1 comprehension) and actual code/docs on `c7c252e`. [Specification](../vlp-2.0/phase-a/10-sprint-13.3-syllabus-driven-content.md) documents 720p/24 fps metadata, sampled timestamps, classification accuracy warning, auto exam textbook dependency, empty IQ MCQ template list and Q133-01–08 (three source modes, approved concept/rule bank, deterministic original questions, original visuals/voice and evidence). Owner-reported IQ syllabus PDF not inspected; actual audio NOT TESTED. Revised [Sprint 14 prompt](../vlp-2.0/phase-a/06-phase-b-readiness-prompt.md), pilots, rubric, testing/roadmap, learning. Docs-only; full runtime verification not run (no checkout; Git HTTPS cert failure). Phase A evidence/owner approvals open. No code/dependencies/workflows/source changes.

## Sprint 13.2 — P0 current-output evidence correction (2026-12-22)

Reviewed four user-provided actual VLP videos against main `047863a`; [audit](../vlp-2.0/phase-a/09-sprint-13.2-video-audit.md) records metadata, timestamped visual observations and proposed Q132-01–08, with revised [readiness prompt](../vlp-2.0/phase-a/06-phase-b-readiness-prompt.md). All four 1080p/30 fps; actual voice/source/QA/profile unverified, no matched score. Documentation only; tests planned, not executed. No local checkout (Git HTTPS certificate error), no Ruff/mypy/pytest run. Docs validation separate. Phase A evidence and owner sign-off open; Sprint 14 not approved. No runtime/dependency/workflow/source change.

## Sprint 13.1 — P0 syllabus-first correction (2026-12-22)

Documentation and static storyboard changes only: [review](../vlp-2.0/phase-a/08-sprint-13.1-review.md), [coverage matrix](../vlp-2.0/phase-a/07-syllabus-coverage-matrix.md), revised [Sprint 14 gate](../vlp-2.0/phase-a/06-phase-b-readiness-prompt.md). All configured subject/exam scope, matched voiced A, duration QA, G1a/G1b, technology PoC and 12 additional original SVG previews addressed in requirements. Evidence gaps remain open. No runtime code/dependencies/workflow/source YAML changed. Sprint 14 unapproved. Full runtime suite not run (no checkout); documentation validation performed separately.

## Sprint 13 — VLP 2.0 Phase A: Architecture & Quality Baseline (2026-12-22)

Owner approved **P0 VLP 2.0** mapped to **Sprints 13–18** and **free open-source + local open-weight LLM** scope (₹0 paid cloud AI, deterministic fallback mandatory). Completed [Phase A deliverables](../vlp-2.0/phase-a/README.md): real `ffprobe`/`qa.json` baseline measurements (`ref1.mp4`, `ref2.mp4`, and 3 box Version A Marathi renders + reproducible Windows PC commands for missing Balbharati maths PDFs), 10-dimension teacher quality rubric + Hard Gates G1–G6, 6 SVG Learning Studio storyboard wireframes, open-source + local LLM PoC plan, 8-lesson pilot matrix, Phase B readiness prompt, and [Sprint 13 learning note](../engineering-learning/sprint-notes/R-13.md). Documentation/preview only; zero production code, dependency, or workflow changes. Next: owner sign-off before Sprint 14 (Phase B).

## P0 VLP 2.0 documentation baseline (2026-12-22)

Documented [VLP 2.0 — Content Intelligence & Rich Video Generation](../vlp-2.0/README.md) as the highest-priority initiative (Proposed). Documentation only; no production code, dependencies or workflows changed. Existing sprint items are kept and marked deferred, dependent or parallel in the [roadmap](../ROADMAP.md). Next: owner review, then [Phase A](../vlp-2.0/18-phase-a-implementation-prompt.md) after approval.


[Roadmap](../ROADMAP.md) · [Active task](../NEXT_TASK.md) · [Current ledger](../autopilot/sprint-10/PROGRESS.md)

Historical checklist follows. Use the current ledger for expanded scope.

## Sprint 10 image placement (2026-12-18)

- [x] Add rule-based source matching, stable manual choices, warnings and the existing figure projection.
- [x] Add Planner assignment controls, PNG and placement previews, regeneration and stale-render checks.
- [x] Pass 25 Sprint 10 cases, earlier focused suites, Ruff, MyPy and JavaScript syntax checks.
- [x] Full pytest run passed 1,168 with 6 skips. Final expanded focused run passed 86 with 1 skip.
- [x] Exercise three isolated Marathi lessons via Planner HTTP and inspect the QA reports and contact sheets.
- [ ] Verify browser interactions and production placement after human crop verification. Confirm remote CI after push.
- [ ] Await independent Sprint 10 review. See the [report](sprint-10-image-mapping.md).

## Sprint 9.1 final stabilization (2026-12-18)

- [x] Fix QA/Planner mismatch (`src/vlp/qa.py`, `src/vlp/exam_lesson.py`): record authoritative incomplete-render `duration_note` (`"... — The rendered video is incomplete and needs review."`) and honor completeness/duration failures on older `qa.json` files without claiming concise textbook content.
- [x] Reproduce CI run `50275757891` failures (`test_exam_lesson.py` 6, `test_ingest.py` 2, `test_textbook_lesson.py` 2) under isolated `pymupdf==2.3` (`page.get_text(sort=True)` dropping Devanagari virama/vowel signs on synthetic & real PDFs) and constrain `pyproject.toml` `sources` extra to `pymupdf>=1.24,<2.3`.
- [x] Add Sprint 9.1 stabilization regression tests (`tests/test_sprint9_1_fixes.py`), re-verify `lesson-0101`/`lesson-0201`/`lesson-0301`, and pass focused suites (`78 passed`), full `pytest` (`1145 passed, 0 failed, 14 skipped`), `ruff`, `mypy`, and `.github/workflows/` unchanged check.

## Sprint 9.1 fixed-scope integration corrections (2026-12-18)

- [x] Reproduce all three reported integration defects against `d1eea94` in `tests/test_sprint9_1_fixes.py` (`9 failed` on baseline).
- [x] Preserve authoritative Sprint 8.3 stable `content_id`s, `outline_slide_id`, deterministic split child/parent IDs, and duplicate `content_id` rejection across `exam_lesson.py`, `lesson.py`, and `TEMPLATES.md`.
- [x] Complete generation & render-plan fingerprints (exam-scoped answer keys, `thinking_seconds`, dynamic `theme` + `render_key` in `reconcile()`, `TEXTBOOK_MISSING` guard without legacy template fallback).
- [x] Evaluate `qa.gate()` short-duration eligibility from measured video duration + `_exam_prep_completeness()` and unify `qa.json` / Planner explanations via `measured_duration_note()`.
- [x] Pass `tests/test_sprint9_1_fixes.py` (`9 passed`), full `pytest` (`1143 passed, 0 failed, 14 skipped`), `ruff`, `mypy`, `node --check`, verify all 3 Balbharati Class 4 Marathi real lessons + live Planner HTTP API, and publish [Sprint 9.1 integration corrections](sprint-9.1-integration-corrections.md).

## Sprint 9 exam-prep video generation (2026-12-18)

- [x] Implement deterministic `exam_lesson` integration: automatic exam/subject profile selection, canonical contents-page title resolution, Sprint 8.3 `build_outline()` + `validate_outline()` quality gate, and atomic `schema_version: 2` Lesson JSON generation.
- [x] Preserve legacy v1 compatibility (`LESSON_SCHEMA_VERSIONS = {1, 2}`), separate short `SLIDE_ID` vs stable `content_id` and Sprint 10 provenance metadata, enforce 4-phase MCQ timing & multi-answer support, and honor natural 3–7 minute duration rules without padding.
- [x] Connect Planner, `generation_worker`, `Pipeline`, and orchestrator lifecycle (stale input regeneration, approved & user-authored protection, ChaiCode UI exam profile/quality/duration metadata).
- [x] Verify end-to-end real textbook video rendering with Edge TTS on `401060001.pdf` (`lesson-0101` 55.7s, `lesson-0201` 211.8s, `lesson-0301` 204.5s — all `qa.json _pass: true`), full `pytest` (`1134 passed, 14 skipped`), `ruff`, `mypy`, and publish [Sprint 9 video generation report](sprint-9-video-generation.md).

## Sprint 8.3 final quality gate (2026-12-18)

- [x] Reproduce the four baseline defects (`Insufficient source content` false readiness, shared `Source` objects in `poem_notes`, misleading single-paragraph full coverage, conflicting vocabulary MCQs) against `23363c4`.
- [x] Fix structured quality validation, independent source provenance, coverage/safe-clause shortening, MCQ/official-matching validation, and Sprint 8 safety checks in `exam_outline.py` and `textbook_lesson.py`.
- [x] Verify all three real Balbharati Class 4 Marathi outlines (`lesson-0101`, `lesson-0201`, `lesson-0301`) from `401060001.pdf` and pass full `pytest` (1,132 passed, 6 skipped), `ruff check src tests`, `mypy src/vlp`, and `git diff --check`.
- [x] Publish [Sprint 8.3 final quality gate](sprint-8.3-final-quality-gate.md) with Sprint 9 readiness assessment (`GO`).

## Sprint 8 exam-outline follow-up (2026-12-18)

- [x] Audit the original Sprint 8 requirements and implement missed outline, provenance, profile-validation,
  vocabulary, arithmetic and language-selection behavior.
- [x] Regenerate all three outlines from the local textbook; correct the source-availability report and preserve
  all four stanza opening lines in lesson-0101.
- [x] Add poem stanza coverage regressions. Focused outline/textbook/board/eBalbharati tests, Ruff and mypy passed.
- [x] Complete the full pytest run and final handover review. Leave the follow-up branch unmerged/unpublished.

## Dashboard 6A started (2026-12-14)

Phase 5 was fast-forwarded to main at 4b1e7a9. Phase 6A adds SVG navigation and refresh icons, focus indicators, badge contrast, loading feedback and retry controls. Dashboard suite gave 21 passed and 2 Windows symlink skips. Ruff, palette tests and simulated theme, player and retry checks passed. Next visually compare the four modes and keyboard focus in Chrome before accepting 6A.

## Dashboard 5C through 5F (2026-12-14)

Integrated real chunk inspection, quota, local diagnostics and episode details. Dashboard tests gave 19 passed and 2 symlink skips. The full run gave 827 passed, 5 skips and one Windows path failure. The failing scaffold test passed in a short temporary directory. Ruff, mypy and wheel checks passed. Next start 6A. Browser playback and fullscreen acceptance for 5A remain open.

## Dashboard 5B (2026-12-14)

Phase 5B adds recorded checks, warnings, layout findings and open human review items. Dashboard and media tests gave 15 passes and 2 Windows symlink skips. Ruff, dashboard mypy, JS syntax and simulated UI checks passed.

## Dashboard 5A (2026-12-14)

Phase 5A is implemented pending browser and symlink acceptance. Dashboard, media and workflow regression run gave 29 passed and 2 Windows symlink skips. The subsequent media run including FFmpeg seek and audio/video decoding gave 5 passed and 1 symlink skip. Ruff, dashboard mypy, Node syntax and simulated selection, switching, timing, errors and cleanup passed. Next verify playback, seeking, fullscreen, keyboard and narrow layouts in a browser and rerun the symlink checks on a capable host.

## Dashboard development (2026-12-14)

See [the dashboard guides](../dashboard/README.md) and [tracking](../dashboard/PROGRESS.md). Phase 4 added local health checks. Dashboard and workflow regression tests gave 25 passed and one symlink skip. Browser review remains partial.

## Dashboard Phase 3 (2026-12-14)

Phase 3 adds sample Approval and Quota views. Dashboard tests passed (7 passed, 1 skipped), along with Ruff and simulated navigation checks.

## Pipeline Board and Chunks QA (2026-12-14)

Phase 2 adds a read-only board snapshot and a sample slide inspector. Dashboard tests gave 7 passes and 1 skip. Ruff passed.

Phases 3 through 5 are on feature/phase-3-langgraph at 9a9083e. Phase 6 is implemented on a separate continuation branch.
Windows Task Scheduler registration and missed-run behavior remain to be verified before accepting P6-04. Each checkbox records acceptance of one task. Use HANDOVER.md for partial work and evidence.

## [Phase 1 · Template lesson generation](phases/PHASE_1_TEMPLATE_ENGINE.md)

- [x] P1-01 Define structured input
- [x] P1-02 Resolve official answers
- [x] P1-03 Plan slides
- [x] P1-04 Compose lessons
- [x] P1-05 Build speech cues
- [x] P1-06 Connect CLI and review

## [Phase 2 · Hybrid providers](phases/PHASE_2_HYBRID_PROVIDERS.md)

- [x] P2-01 Define adapter interface
- [x] P2-02 Implement Codex CLI adapter
- [x] P2-03 Implement Ollama adapter
- [x] P2-04 Route tasks
- [x] P2-05 Bound fallback
- [x] P2-06 Check health
- [x] P2-07 Enforce timeouts
- [x] P2-08 Protect facts
- [x] P2-09 Expose configuration
- [x] P2-10 Exercise failure matrix
- [x] P2-11 Integrate with VLP
- [x] P2-12 Publish operator instructions

## [Phase 3 · LangGraph orchestration](phases/PHASE_3_LANGGRAPH.md)

- [x] P3-01 Persist runs
- [x] P3-02 Wrap pipeline stages
- [x] P3-03 Implement batch controls
- [x] P3-04 Recover after restart
- [x] P3-05 Stop at review

## [Phase 4 · Bounded recovery](phases/PHASE_4_RECOVERY.md)

- [x] P4-01 Classify failures
- [x] P4-02 Schedule retries
- [x] P4-03 Repair content
- [x] P4-04 Repair chunks
- [x] P4-05 Park unresolved work

## [Phase 5 · Telegram monitoring](phases/PHASE_5_TELEGRAM.md)

- [x] P5-01 Record events
- [x] P5-02 Deliver alerts
- [x] P5-03 Authorize commands
- [x] P5-04 Connect controls
- [x] P5-05 Document onboarding

## [Phase 6 · Dashboard and scheduling](phases/PHASE_6_DASHBOARD.md)

- [x] P6-01 Build dashboard
- [x] P6-02 Display previews
- [x] P6-03 Connect controls
- [ ] P6-04 Schedule startup
- [x] P6-05 Report production
- [x] P6-06 Rehearse handover

## Lesson planning extension

- [x] Local per-series topic registration, saved production order and next available silent batch.
  Windows dashboard, store, gate and node tests passed (23 passed, 1 skipped). Ruff and mypy passed.
- [x] Real HTTP start on isolated synthetic ex01 reached ready_for_review after six chunks and QA, zero retries.
  Browser layout inspection and cross-series scheduling remain separate.

## 27 December 2026 — Adaptive passage evidence & structured evidence drafts

- Verified `dot/wide-evidence` (`c1da329`) with `ffmpeg 6.1.1` installed; fixed a spurious overflow bug caught on rendered wide-evidence frames (`layouts.py` `fit()` height `30` → `40` for 26pt `why_steps` wrong-option labels) with a regression test (`dc92086`), then fast-forward merged and pushed to `main`.
- Implemented structured evidence drafting (`src/vlp/evidence_drafter.py`, `draft_evidence_for_objective` in `prep_workspace.py`, `POST /api/v2/prep/evidence-draft` in `app.py`, `evidence_draft` provenance in `exam_lesson.py`), Lesson Prep UI (`prep.js` `#prep-evidence-draft`, `.prep-evidence-box`, editable `mcqs[n].evidence_quote`, `base.css`, `tests/test_evidence_draft_ui.mjs`), and re-prepare preservation (`lesson_prep.py`). All drafts stay `NEEDS_REVIEW`.
- Fixed three slide quality/correctness gaps: `review.evidence_items()` now surfaces `provenance.evidence_draft`, `evidence_review`, and undersized `evidence_readability` in review output; `layouts._truncate_single_line()` prevents silent mid-sentence truncation on wide-evidence wrong-option `why_steps` labels; and `Compositor.build_slide()` now validates overflow and glyphs across all `why_steps` variants, not only variant 0 (`tests/test_slide_evidence_quality.py`).
- Remaining: real official Q15 crop and Marathi voiced preview (ignored PDFs live on the owner's machine) and D6-gated HyperFrames benchmark comparison. See [passage evidence scenes](../vlp-2.0/21-passage-evidence-scenes.md) and [NEXT_TASK](../NEXT_TASK.md).

## Source review batches A–E

Local implementation and verification are recorded in [Source review](../SOURCE_REVIEW.md). All 193 final targeted tests passed. Production rollout remains in shadow mode.
