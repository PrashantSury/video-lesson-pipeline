# Open issues

## Six-task integration stabilization — Zumi's half (25 Dec 2026, `fix/zumi-six-task-integration` off `55abde5`)

- **Fixed in `fix/zumi-six-task-integration`:**
  - `build_syllabus_concept_lesson` previously bypassed `pedagogy_plan` stages, `source_mode`, `subject_strategies`, and `educational_qa.check_lesson_structure_and_explanations`. Now connected without duplicating engines.
  - `educational_qa.check_lesson_structure_and_explanations` was previously uncalled in runtime `qa.py` / `sprint16_wiring.py`. Now enforced in runtime QA.
  - `Pipeline.script` previously left complete syllabus sub-topic lessons in state `planned`, breaking `vlp review` / `vlp render`. Now advances to `scripted`.
  - `dashboard/sprint17_workflow.rerender_dirty_chunks_workflow` previously accessed nonexistent `series.key` on real `Series` objects, did not catch `LessonError` / `render_block_reason`, and opened `StateStore` read-only so stale approval rollback was not persisted on disk. Now fixed.
  - Baseline `ruff` (2 errors) and `mypy` (11 errors) in `exam_lesson.py`, `dashboard/planner.py`, and `source_pages.py` resolved.
- **Still open / deferred:**
  - **Task 6 sample gate (विरुद्धार्थी शब्द, 2.2):** Blocked by the missing teacher-written template `templates/st-2-2.syllabus-lesson.json` (practice papers and notes are also missing). The verified answer is present on the box (`answer-keys/2026-A.json`, Q8 = option 3). Real voiced sample has not been rendered.
  - **Dedicated Marathi concept strategies:** Marathi vocabulary/grammar/dialogue/advertisement/paragraph sequencing currently resolve honestly to `scaffold:marathi_unknown_genre` in `subject_strategies`; new teaching styles remain deferred until after Task 6 owner review.
  - **Standalone VLP 2.0 facades:** `sprint15_visual_pipeline.py` and `sprint16_render_pipeline.py` remain standalone library facades (live rendering uses `render/v2_layouts.py` and `sprint16_wiring.py` -> `timeline_cues.py` + `voice_sync_qa.py`); `objective_ledger.py` is called via `sprint14_pipeline.py` / `v2_adapter.py` for textbook-chapter lessons and is not yet populated for syllabus-concept lessons.
  - **Lumi's half verification:** Answer-key verification (Task 1), syllabus/source verification (Task 2), duration planning (Task 5), and 2.2 sample gate (Task 6) are under Lumi's parallel verification branch and pending owner review.

## Sprints 13-18 local review (23 Dec 2026)

- A/B. Sprint 13 delivered specifications. Missing syllabus, rights and matched voiced evidence still block acceptance. The Sprint 14 planning path needs production CLI integration.
- C/D. A contact sheet with crop identifiers cannot prove visible placement. Render plans and smoke tests need actual media and listening evidence.
- E. Serialization protects one dashboard process. A failed ledger save restores the prior lesson, but a process crash between writes still needs recovery. The V2 route returns an invalidation and restitch plan. Verify actual dirty rendering, artifact refresh, persistent revocation and regeneration before acceptance.
- F. Expected IDs, voiced evidence and passing CI revision are supplied by callers. Independent inventory loading, evidence provenance, real workload/recovery and cross-platform CI remain open. Run symlink tests on a capable host.

## Current pre-Sprint 14 baseline blocker

**V2-PREFLIGHT-01 — RESOLVED (`b66ec1b`, 23 Dec 2026):** Restored `"theme": "chai_hybrid"` on `content/lessons/example/ex01.json` (regressed in `95a03df`); all 1,675 pytest tests, Ruff, mypy, and Node DOM checks pass. Original open record:

> Previous note: [CI run 51132916325](https://github.com/PrashantSury/video-lesson-pipeline/actions/runs/51132916325) on `a1f9ec53`: Ruff/mypy succeeded, pytest failed on all four Windows/Linux Python 3.11/3.12 jobs. Both `tests/test_render_looks.py::test_switching_theme_changes_every_chunk_hash` and `::test_render_and_chunks_accept_theme_and_reject_unknown` expect `chai_hybrid`, actual `whiteboard`. [Preceding run 51129560805](https://github.com/PrashantSury/video-lesson-pipeline/actions/runs/51129560805) on `116ea5e` also failed all four jobs; inspected Windows 3.11 log has identical failures. The 13.4 diff is Markdown-only. Investigate actual theme precedence/config/fixture and intended default; obtain owner authorization for smallest appropriate fix, do not blindly change tests/default; verify focused and full tests plus CI. **Blocks production implementation of Sprint 14, not read-only Phase A evidence.** [Execution plan A-READY-01](../vlp-2.0/19-execution-plan.md). No source change or resolution in this doc update.

## Sprint 14 follow-up improvements (open for owner review)

- **S14-IMP-01:** Unify medium codes (`mr`/`marathi`, `en`/`english`, `hi`/`hindi`) and separate `scope_units` vs `teaching_units` directly at the `source_mode.py` ↔ `subject_strategies/` boundary (currently bridged in `sprint14_pipeline.py`).
- **S14-IMP-02 (Wired in `feat/vlp-2.0-wiring`, 23 Dec 2026):** `v2_adapter.py` now wires `sprint14_pipeline.run_objective` into `exam_lesson.build_exam_lesson` (default-on V2 with `use_v2=False` / `pipeline_version: v1` opt-out and deterministic fallback), `render/v2_layouts.py` renders Sprint 15 contextual layouts & pure-Pillow diagrams in the live compositor, `textbook.py`/`render/text.py` fix Devanagari split-matra rendering (`घमघमाट`), and `Rebuild lesson` is wired in the dashboard. Optional local-only Ollama script enrichment remains a future opt-in step.
- **S14-IMP-03:** Stress-test `check_g1a_numeric_consistency` across all existing repo Marathi/English lessons and tighten Marathi fractions, percentages, and compound number words.
- **S14-IMP-04:** Sync `docs/autopilot/PROGRESS.md` when real-content qualification inputs (Balbharati Maths PDFs, IQ syllabus PDF, voiced A / blocked-comparison OK, D4/D5 signoff) are provided.

## Sprint 13.4 consolidation status

All earlier issues remain open/closed as recorded. Standalone Sprints 11/12 retired, not their defects or acceptance criteria. [Transfer map](../vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md) assigns S10-05 and required-resource checks to readiness; S10-02 to visual proof; transferred editor work to 17 and all-exam qualification to 18. No new evidence pass.

## Sprint 13.3 textbook-independent generation gaps (open)

- V2-13.3-01: auto exam builder requires chapter lookup/read; a generic intelligence profile with empty MCQ templates is not a textbookless generator. Q133-01; preserve existing manual/template paths.
- V2-13.3-02: owner reports IQ syllabus PDF available, not inspected; exact edition, scope, paper/medium, teaching bank rights/review and S10-05 unresolved. Missing non-required textbook N/A, missing required evidence BLOCKED. Q133-02/03.
- V2-13.3-03: original reasoning questions require bounded valid rule/option/rationale, locale checks and human review; scientific grouping error noted in external reference. Q133-04/05.
- V2-13.3-04: original semantic-data-derived visuals and actual voice evidence, comparison and fully qualified textbookless pilot pending. Q133-06/07/08; legacy A may be BLOCKED, not fabricated.

[Scope and evidence](../vlp-2.0/phase-a/10-sprint-13.3-syllabus-driven-content.md).

## Sprint 13.2 output-derived defects / evidence gaps (open)

- V2-13.2-01: sampled poetry/prose teaching shows short isolated fragments and glossary; ordered source-unit completeness, contextual meaning and exact dialect fidelity unverified. Q132-01/02.
- V2-13.2-02: repeated generic exam-category list and largely vocabulary MCQs in sampled frames; objective-specific practice and rationale need review. Q132-03.
- V2-13.2-03: rapid early slide progression and no meaningful crop/illustration in sampled teaching frames; exact pacing, crop lifecycle and visibility unknown. Q132-04/05/06; S10-02 open.
- V2-13.2-04: audio tracks present but actual narration not auditioned; no source/QA/voice/config/revision/chunks to establish matched A. Q132-07/08. All are open, not proven runtime root causes.

[Audit](../vlp-2.0/phase-a/09-sprint-13.2-video-audit.md).

## Sprint 13.1 evidence blockers (open)

- V2-13.1-01: verified current syllabi/objectives, weights and S10-05 reconciliation missing for affected scope; [inventory](../vlp-2.0/phase-a/07-syllabus-coverage-matrix.md) records configuration, not official proof.
- V2-13.1-02: matched voiced A/B/C and teacher scores not available; existing silent previews are technical evidence only.
- V2-13.1-03: legacy duration gate conflicts with proposed profiles; profile-aware compatibility tests needed in Sprint 14.
- V2-13.1-04: actual-audio validation, approved renderer/TTS/ASR PoCs, cross-subject storyboard owner review and real permitted-crop frame evidence remain open.
- V2-13.1-05: universal release requires evidence by each exam, level, paper, subject/assessment strategy and objective, not global averages.

[Correction and gate](../vlp-2.0/phase-a/08-sprint-13.1-review.md).

| Owner task | Uncertainty | Resolution |
|---|---|---|
| Planner previews | A draft may have fewer than three eligible placements. | Show only available placements and keep sample theme thumbnails accessible. Check saved crop details if a placement fails. |
| Planner confirmation | Per-lesson theme saves are independent. A missing lesson or a failed request can leave some themes saved. | The dialog reports the count and stops generation. Retry resumes with the first unsaved lesson. |
| P2-02 | CLI capabilities and ChatGPT login were checked locally. Live generation and allowance are unverified. | Check providers status per machine. Never assume a fixed reset interval or unlimited use. |
| P2-03 | Ollama hardware, speed and Marathi quality are unknown. | Use mocked tests first. Record model and human language evaluation separately. |
| P3-04 | Worker and VLP writes cannot commit atomically together. | Reconciliation passed injected lost acknowledgements and a partial render. Physical power loss remains untested. |
| P6-04 | Local processing stops during sleep or shutdown. | Test restart and document power requirements. |


## Sprint 10 review queue

- S10-01 · Owner reports missing resources. [Static audit](sprint-10/DOCUMENTATION_AUDIT.md) identifies distinct scopes and tracking. [10.2A reproduction](sprint-10/10.2A-exam-audit.md) confirms separate listing, classification and provider coverage gaps. The [controlled Fetch probe](sprint-10/10.2A-exam-audit.md#controlled-comparison-of-filed-staged-and-absent-records) confirms a year hit can mask a missing medium or set. [Live discovery](sprint-10/10.2A-verification.md) returned only grade 5/8 matches for Scholarship 4/7, broad NMMS and CBSE results and three AISSEE 403 responses. R-10.2E ([D25](DECISIONS.md#d25-fetch-discovery-rate-limiting-and-catalog-adoption)) implemented Fetch gap tracking (`still missing:`), and R-10.2F ([D26](DECISIONS.md#d26-manual-upload-bulk-preview-and-ingest-integration)) unified classification preview, manual overrides, batch confirm/cancel/retry, and `SourceCatalog` deduplication across upload and `ingest` (`164 passed, 1 skipped`); [10.2G](sprint-10/10.2G-answer-links.md) covers CLI linkage and withholding with synthetic fixtures. [10.2H](sprint-10/10.2H-indexing.md) covers nested and combined-paper indexing, board books and page recovery. OCR confidence is uncalibrated on real bilingual scans. Keep S10-01 open for live portal coverage limits (AISSEE HTTP `403`, MSCE Std 4/7 JS SPAs). The **source engine architecture** passed end-to-end validation in [10.2K](sprint-10/10.2K-validation.md) ([D31](DECISIONS.md#d31-cross-topology-validation-and-evidence-separation)): all 6 examination topologies passed offline E2E (`165 passed, 1 skipped`), all 15 configured levels loaded (5 known `S10-05` conflicts), and all 103 local PDFs are indexed (`0` unindexed). Synthetic library UI visibility for Fetch, uploads, combined papers, and gaps passed in [10.2I](sprint-10/10.2I-library.md).
- S10-02 · Owner reports invisible crops. [R-10.5](DECISIONS.md#d38-four-stage-visual-asset-trace-and-text-only-rights-fallback) added `visual_assets.trace_assets()` (4-stage read-only trace from source → slide → projection → rendered frame SHA-256) and `text_only` rights fallback (`28 passed` on synthetic fixtures). Keep open until a human verifies actual permitted crops on real rendered episode frames.
- S10-03 · Original mapping browser walkthrough, human checks and remote CI evidence outstanding. P6-04 remains unchecked in historical progress. Reconcile scheduling separately before claiming startup support.

### S10-04 Windows PDF rejection can abort the connection

**Closed in R-10.2F ([D26](DECISIONS.md#d26-manual-upload-bulk-preview-and-ingest-integration)).** Pre-body rejections in `upload_source()` (`SourceError` on reserved filenames like `CON.pdf`, unknown query fields, bad kind, unsafe staging paths) previously called `send()` directly without calling `reject_upload()`, and `reject_upload()` only drained up to 64 KiB, leaving unread request bytes on Windows loopback sockets to trigger TCP `RST` (`WinError 10053`).

Routing all early `upload_source()` rejections through `reject_upload()`, expanding its bounded drain to `1 MiB` (with `close_connection = True` when payloads exceed the drain cap), and flushing the response stream resolved the abort. Repeated Windows trials in `test_s10_04_repeated_rejected_uploads_deliver_clean_http_errors` (20 consecutive `CON.pdf` / `bad.txt` + five `413` rejections) passed alongside `164 passed, 1 skipped` in the focused regression suite (`ruff` and `mypy` 95 files passed).

## S10-05 Registry and profile differences

Open for inherited R-11.1/2 at scoped Phase A readiness and each later wave, full closure in Sprint 18. [Registry comparison](sprint-10/10.2B-registry.md) found both papers in Scholarship 4 and 7 list four subjects each while the profiles split them into pairs. JNVST 5 describes several language choices in prose while the registry selects Marathi. A selection can be valid within those choices. Review edition evidence before changing any mapping.

### R-10.1D workspace limits

The Planner file picker accepts up to 3 MiB in total. Still PNGs share a 24 megapixel budget. The destination filesystem must support hard links. After an interrupted import, inspect any orphaned episode asset folder before retrying. The importer refuses to replace it. Research sidecars, external narration, verification records and rendered clips are outside the portable format. Live Edge quality remains untested.

### R-10.1E limits

The browser fixture substitutes generated images for private material. Phone dimensions were emulated. Page size bounds the rendered list, while the server still scans series state.

## Resolved in `feat/vlp-2.0-tts-s16-s17` (23 Dec 2026)

- **Marathi TTS literal pronunciation:** Resolved via `builtin:mr-spoken` spoken-form normalization inside `speech.resolve()` (slides keep textbook spelling; TTS receives natural spoken Marathi).
- **Sprint 16–17 disconnected modules:** Resolved by wiring `timeline_cues`, G1a/G1b QA checks, the Planner **Edit slides** drawer + **Curriculum coverage** panel, and targeted dirty-chunk re-rendering (`/api/v2/editor/rerender`) into production.

## Source review qualification

The local browser benchmark exceeded cold and warm targets. Unmapped text, paraphrases and multi-page evidence still require inspection. See [measurements and limitations](../SOURCE_REVIEW.md).
