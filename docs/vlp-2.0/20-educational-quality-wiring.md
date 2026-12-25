# 20 — Syllabus-driven whiteboard teaching: integration and qualification
Date: 24 Dec 2026. Owner-requested documentation and execution overlay for existing Sprints 13.3–18; no Sprint 19 or VLP 3.0. Code packages landed, production qualification remains open. This documentation does not authorize runtime changes, new dependencies, human gates or release.

## Owner execution sequence (controlling order) — 24 Dec 2026

Owner instruction (24 Dec 2026): keep the extra parts already in this document, add the agreed owner details below, and put the work in the correct execution sequence. The extra parts (architecture integration gate, traceability matrix, teaching styles, optional local AI capability, HyperFrames/Whisper/yt-dlp/Manim evaluation, EQ-00–EQ-10 packages) are kept unchanged below. Where an extra part differs from an owner detail in this section, the owner detail in this section controls for the six tasks; the extra part stays as later or optional work.

### Goal
- One video is enough to clear one exam concept. A concept is one sub-topic of the official syllabus.
- Keep the current video generation. No unnecessary development. No new dependencies.
- The plan is for all exams, but start with MSCE Scholarship, Class 4, first language (Marathi) only.

### Official syllabus weights — MSCE Class 4 Marathi
| Unit | Weight |
|---|---|
| आकलन | 24% |
| शब्दसंपत्ती | 40% |
| कार्यात्मक व्याकरण | 32% |
| भाषाविषयक सामान्यज्ञान | 4% |

The official Class 4 Marathi syllabus has 28 sub-topics. विरुद्धार्थी शब्द is sub-topic 2.2.

### Known problems (owner-reported)
| Problem | Fixed in |
|---|---|
| Correct MCQ answers rotate 1, 2, 3, 4 in auto-generated lessons. | Task 1 |
| Episodes follow textbook chapters, not the official syllabus. Only 3 of 28 sub-topics have any lesson (1.2, 2.1, 2.12). Grammar (32%) has none. | Task 2 |
| OCR/text errors in lessons; `lesson-0201` and `lesson-0302` are duplicates (both सरावन मईन्यात). | Task 2 (and checked again before the Task 6 sample) |
| The Dashboard needs `sources/.../templates/<series>.syllabus.json`; lessons without template files stay at "Planned". | Task 3 |
| Most narration just reads the slides. Wrong options are never explained. | Task 4 |
| Nine lessons share a filler "how questions are asked" slide (परीक्षेत प्रश्न कसे विचारतात?). | Task 4 |
| Length does not follow syllabus weight. | Task 5 |

### Execution sequence — the owner's six tasks, one at a time
Stop after each task for owner review. Do not start the next task before the owner approves the previous one. Finish each task with: changed files, real test output, and what is still not done.

| Step | Owner task | Scope | Exit check |
|---|---|---|---|
| 1 | Fix the MCQ answer order in the generator and add a test. | Keep the option order printed in the source paper. Do not rotate the correct answer through positions 1, 2, 3, 4. | Test shows printed option order is preserved; existing lessons still load. |
| 2 | One video per syllabus sub-topic. | The official syllabus decides the videos; textbook chapters are only examples. Include grammar (32%). Also fix the OCR/text errors and the duplicate `lesson-0201` / `lesson-0302`, reusing existing code; no new implementation is designed here. | Every syllabus sub-topic is listed once; no duplicate lesson; OCR errors listed and fixed. |
| 3 | Dashboard grouping and automatic series. | Group videos by exam > class > paper > subject > syllabus topic. Show source files. Create the series automatically from `sources/`. Read the official syllabus in `sources/` instead of depending on `templates/<series>.syllabus.json`. | Dashboard shows the grouping and source files; no lesson stays "Planned" only because a template syllabus file is missing. |
| 4 | Lesson structure. | concept → examples → common mistake → MCQs with the method, why the right option is right and why each other option is wrong. Remove the shared filler "how questions are asked" slide. Narration explains; it does not read the slides. | Sample lesson JSON and narration follow this structure; filler slide gone. |
| 5 | Length follows syllabus weight. | Usually 3–6 minutes, without padding. | Duration reflects the sub-topic weight; no filler added to reach a length. |
| 6 | One sample video: विरुद्धार्थी शब्द (syllabus 2.2). | Before writing it, produce the source list (see Source rules). Render only if every required explanation is present in a teacher-written template. No other videos before the owner reviews this sample. | Source list with file and page; real rendered sample; owner review. |

### How the EQ packages fit
- The six tasks above are the execution order. EQ-00–EQ-10 do not replace them.
- The extra EQ integration requirements (the mandatory architecture integration and traceability gate below) are a cross-cutting gate on each of the six tasks.
- EQ-00 (read-only audit of existing components and callers) runs as the first step inside Task 1, before any code change, and its findings are reused by Tasks 2–6. It does not add a separate phase before Task 1.
- Each task must reuse, extend or integrate the existing component it belongs to; no parallel implementation without a documented reason.

| Owner task | Existing components to reuse | Related EQ packages (as gate) |
|---|---|---|
| 1 MCQ answer order | exam_lesson, textbook_lesson, practice, answer_keys | EQ-00 audit |
| 2 One video per sub-topic | syllabus, exam_registry, objective_ledger, source_catalog, page_extraction | EQ-01 |
| 3 Dashboard | dashboard/, Planner, Batch, Library, syllabus | EQ-07 |
| 4 Lesson structure | subject_strategies, pedagogy_plan, exam_lesson, tts, educational_qa | EQ-02, EQ-03 |
| 5 Length by weight | depth_profiles, pedagogy_plan, syllabus | EQ-03 |
| 6 Sample विरुद्धार्थी शब्द | existing renderer, chunks, QA, Library | EQ-04, EQ-05, EQ-06 |

### Later or optional work (after the Task 6 sample and owner review)
- Teaching style registry and style-aware scenes (EQ-02C, EQ-03/04), rendering one concept in two or more styles.
- Evaluation of HyperFrames, Whisper, yt-dlp and Manim (EQ-05A/B/C). Any new dependency still needs D6 approval.
- Dashboard style controls, remaining Class 4 Marathi objectives at scale (EQ-07, EQ-08).
- Other exams and subjects (EQ-09) and release readiness (EQ-10).
- This later work must not override, reorder or delay the six tasks.

### Content rules
- Use the official syllabus, government textbook, practice papers and past papers.
- Do not copy the textbook word for word.
- Content comes from templates or source documents, not AI generation.
- If an explanation is missing from the sources, mark it `MISSING` and ask the owner.
- Never invent answers.
- Never run signoff, approve or upload.

### Source rules
- Before writing a video, list for its sub-topic what was found in the syllabus, textbook, practice papers and previous-year papers, with file and page. Mark anything not found as `MISSING`.
- Take real questions from previous and practice papers, with a paper reference.
- Use only official or human-checked answers.
- Use the textbook for facts and scope. Do not copy its explanations or use its sentences as slides.
- Quote a poem line only when a question needs it.
- Explanations come from a teacher-written template. AI must not write them.
- Do not render if a required explanation is `MISSING`.

### Local LLM option
- VLP already has an optional local LLM through Ollama (`ollama` and `hybrid` providers; default `manual`, for example in `config/llm.example.yaml`, CLI `--provider ollama` / `--provider hybrid`).
- Keep this existing option. Do not remove it and do not add a new one.
- Lesson explanations are teacher-written templates. AI must not write them. The optional AI capability described in EQ-02B stays available, but it is not used to write lesson explanations for the six tasks.

### Sample video
- The sample video is विरुद्धार्थी शब्द (syllabus 2.2), not कविता आकलन.
- EQ-06 below (qualify one Marathi comprehension concept, then Unit 1) and the Unit 1 candidates in the Marathi pilot stay documented for later work; they do not replace the Task 6 sample.

## Product contract
One video clears one independently assessable concept; combined revision videos are optional. Official syllabus determines exam/class/paper/subject/medium/unit/objective and weightage. Preserve single/multiple/nested paper structures. Discover local sources and resolve existing series internally, with no mandatory manual series creation for configured scopes. Preserve IDs, old JSON, existing source master, CLI, Planner, Batch, Library, chunk editor and approval workflow. Use NotebookLM reference videos only as visual/pedagogical benchmarks, not copied assets or authoritative content. Uploaded reference files were reported identical; spoken narration was not verified. Deterministic-first, AI-optional: support manual, deterministic and source-grounded AI-assisted authoring through existing provider interfaces. Local open-weight models (Ollama/llama.cpp) are optional; preserve the existing zero-paid-cloud-API decision V2-D3. External processing requires separate explicit source authorization; no new paid service approval is implied. TTS and local ASR are permitted candidates subject to dependency gates. Do not copy textbook passages as explanations; use approved rules, original examples, permitted excerpts/crops and verified question keys. Syllabus alone is not sufficient teaching evidence. No mandatory new renderer, dependencies, cloud processing or workflow changes.

## Ordered work packages
| ID | Wire / validate | Exit evidence |
|---|---|---|
| EQ-00 | Read AGENTS, execution plan, NEXT_TASK, phase specs, decisions, known issues, progress and handoff. Reconcile latest main and local worktree. Trace actual CLI and dashboard call graphs, distinguish implemented vs reachable vs qualified. Run baseline. | File/function/caller matrix, gaps, test outputs, approved scoped design; no production edits before approval. |
| EQ-01 | Reuse syllabus.py, exam registry and source master; reconcile independent official expected scope IDs, normalize medium and objective IDs (S14-IMP-01). Discover existing local syllabus and series, idempotent resolution/creation via existing mechanisms; no guessed mappings. | Verified objective ledger, missing/conflicting/unsupported states, old series preserved; tests for single/multi-paper, duplicates, missing PDFs. |
| EQ-02 | Reuse source_mode.py, subject_strategies and sprint14_pipeline.py; wire deterministic and optional source-grounded authoring through exam_lesson.py and CLI (S14-IMP-02). Select textbook, syllabus+approved bank or combined mode per objective. | Real source-to-objective provenance; validated rule/example bank; official questions linked to verified keys; original practice labeled; missing evidence blocks generation. |
| EQ-03 | Wire approved pedagogy/depth plans into actual lesson JSON: hook, concept, method, worked examples, student attempt, all-option MCQ explanation, recap. Narration explains rather than reads; flexible 3–6 minute target, longer/shorter when justified. | Real Marathi script and scene JSON; D4/D5 review; G1a numeric checks on real lessons (S14-IMP-03); backward compatibility. |
| EQ-04 | Connect sprint15_visual_pipeline.py to actual scene composition. Reuse contextual layouts, asset registry, original diagrams and permitted source crops; correct scene IDs, visual relevance, Devanagari shaping, no clipping. | Real contact sheets, asset provenance, D8 review, S10-02 human crop verification. |
| EQ-05 | Connect sprint16_render_pipeline.py to existing renderer/chunk lifecycle. Cue-driven reveals, highlighting, arrows, sequencing, diagrams, pauses and synchronized TTS; retain pillow_ffmpeg fallback. | Actual voiced MP4, timeline, captions, QA, cache fingerprints, matched legacy comparison or explicitly blocked comparison; teacher listening review; D6 before any new dependency. |
| EQ-06 | Qualify one Marathi comprehension concept end-to-end, then remaining verified Unit 1 concepts. | Teacher-reviewed real videos, storyboard, source ledger, contact sheets, audio and QA; no synthetic-only pass. |
| EQ-07 | Connect sprint17_workflow and existing /api/v2 routes to Guided Workspace Planner, coverage, preview, editor and Batch. Use same generation service as CLI; source and video mapping visible; preserve manual edits and revision checks. | Browser/DOM and API tests; D7 owner UX review; edit one scene, rerender affected chunk(s), restitch, revoke stale approval. |
| EQ-08 | Qualify remaining verified Class 4 Marathi objectives. | Objective-level coverage ledger, no duplicated or silently omitted topics, real reviewed examples per strategy. |
| EQ-09 | Qualify maths, IQ, English, science and other configured exam scopes using independent strategies and actual resources. | Scope-specific evidence; missing resources remain BLOCKED; no universal claims. |
| EQ-10 | Reuse sprint18_release_readiness.py for regression, batch resume, backup, security, mock publish, workload and release packet. | Full baseline + focused tests, real workload evidence, S14-IMP-04 ledger sync, owner release decision. |

Dependencies: follow the revised ordered subpackages below.

Execution order note (24 Dec 2026): the owner's six tasks in [Owner execution sequence](#owner-execution-sequence-controlling-order--24-dec-2026) are the execution order. The EQ packages in this table are kept and act as a cross-cutting integration gate on those tasks. Read-only UI/source investigation may overlap; do not scale production before benchmark acceptance. Existing phase gates remain controlling. Scope-specific approval does not waive unrelated gates or establish universal release.

## Teaching style and authoring contract (normative integration requirements)
Separate syllabus objective (what), concept strategy (pedagogical sequence), teaching style (delivery), visual theme (appearance), depth (quick/standard/deep), authoring mode (manual/deterministic/AI-assisted), and renderer (execution). Do not create a class per syllabus topic or equate a theme with pedagogy. Reuse the existing Strategy pattern and registry. At reviewed main 014a3ff4fb7d0cfb48377c7d0bbb549ab5a921b2, six registered strategies exist: mathematics, Marathi poetry/prose, English, science and IQ; IQ initially supports number series, letter series and classification. Marathi grammar, vocabulary, dialogue, advertisement and paragraph sequencing have no dedicated registry entries. Audit other code before adding anything. Existing run_objective produces PedagogyPlan and accepts lesson/transcript for QA; verify actual CLI/dashboard callers and scene conversion before claiming runtime integration.

### EQ-02A: concept strategy selection
Extend existing registry with stable concept-family IDs and explicit syllabus mapping, not title guesses alone. Marathi: passage, poetry, dialogue, advertisement, paragraph sequencing, word comparison/contextual meaning, idioms/proverbs, word classification, sentence transformation, rule/exception. Maths: number concepts, arithmetic, geometry, measurement, word problems. IQ: series, classification, analogy, figure patterns, mirror/water images, spatial reasoning. Science: process, structure/function, cause/effect, experiment. English and other configured subjects use independently verified concept families. These are proposed reusable families, not official syllabus assertions. Unsupported concepts remain explicitly blocked; implement pilot families first.

### EQ-02B: authoring
Manual, deterministic and AI-assisted providers share a typed, validated lesson contract. Hybrid means deterministic objective/strategy/answer/QA controls with optional AI drafting of explanations, examples, narration and visual plans. No provider may invent official facts, questions, keys or source rights. Require provenance, label original questions, validate all options, reject malformed/unsupported output, record provider/model/version and source digest without secrets, and require human review of AI drafts. Local provider failures surface clearly; deterministic fallback only when sufficient approved teaching material exists, otherwise block. Treat source text and model output as untrusted data; no arbitrary code execution or tool commands from drafts. No paid cloud APIs; any policy change needs separate owner decision.

### EQ-02C: teaching style registry
Support whiteboard, storytelling, visual explainer, conversational, quiz-based, problem-solving, quick revision and mixed delivery. Define stable IDs, compatible concept families, required assets/cues/voice capabilities, defaults and explicit unsupported reasons. Auto-select by verified concept and strategy; allow per-lesson override and batch defaults with per-concept overrides. Mixed style is an ordered beat-level plan, not random theme changes. Example: storytelling hook → visual explanation → whiteboard worked method → quiz with thinking time → recap. Conversational style supports speaker roles and optional multiple voices; single-voice fallback must remain intelligible and explicit. Quiz videos simulate interaction through pauses and reveals, not clickable MP4 controls. Style changes cannot alter required objective coverage, source facts, answer keys or assessment accuracy.

### EQ-03/04: style-aware scene contract
Propose additive fields teaching_strategy, teaching_style, beat-level style, authoring_mode, visual_theme, depth_profile, renderer, speaker_role, semantic cues, asset refs and timing. Reuse existing schema names where possible; D5 approval before schema change. Legacy JSON loads/renders unchanged. Persist resolved config and strategy/style versions in revision and chunk fingerprints; only affected chunks invalidate, restitch and revoke stale approval. Style-aware narration must explain rather than read, use contextual assets and maintain coherent pacing. No arbitrary executable HTML/JS from AI; renderer templates are trusted, data is escaped.

### EQ-05A/B/C: tools and evidence
HyperFrames: candidate HTML-based animation adapter; verify exact upstream project, license, pinned version, API, Windows/WSL, offline requirements, Devanagari shaping, security and integration. Compare matched lesson/narration/assets using existing renderer vs candidate, separately measure content/style improvements to avoid confounding. D6 approval before new dependency adoption; preserve pillow_ffmpeg fallback and chunk contract. FFmpeg remains composition/encoding/stitching infrastructure. Whisper or compatible local ASR: evaluate actual Marathi/English audio, timestamps, number words, pronunciation and transcript comparison; ASR uncertainty is review, never automatic accuracy proof. Keep human listening. yt-dlp: optional authorized reference acquisition only, comply with rights and platform terms; no bypass, no automatic download in generation, no copied reference assets. Tesseract/OCR reuse for scanned sources; SVG for original diagrams; Manim only if a demonstrated specialized need and approved PoC. Record performance, memory, rendering time, sync, visual quality, editability, recovery and dependency failures.

### EQ-06/07: benchmark and user workflow
Qualify one verified Marathi concept first, render same concept in at least two compatible styles with matched content, then mixed style; compare actual voiced outputs against pinned legacy and reference techniques. Evaluate accuracy, explanation, visuals, narration, meaningful motion, all-option rationale, readability and pacing using existing teacher rubric; proposed 85/100 threshold requires D4 approval and cannot waive hard gates. Planner shows auto recommendation, style/theme/depth/authoring/renderer controls independently, preview, capability warnings and batch overrides. Preserve existing Guided Workspace, Batch history, Library, editor and shared CLI service. No manual series creation for already configured scopes. Do not scale until benchmark acceptance.

### Revised ordered subpackages
EQ-00 → EQ-01 → EQ-02A → EQ-02B → EQ-02C → EQ-03 → EQ-04 → EQ-05A → EQ-05B → EQ-05C → EQ-06 → EQ-07 → EQ-08 → EQ-09 → EQ-10.

Execution order note (24 Dec 2026): this subpackage order is kept for the later or optional work. It does not replace the owner's six tasks; see [Owner execution sequence](#owner-execution-sequence-controlling-order--24-dec-2026). Each package has the parent table's gates plus the requirements above. EQ-00 audits provider, style/theme, renderer and ASR capabilities and produces file/function/caller/requirement/test matrix; no production edits until scoped approval. Test strategy dispatch, unsupported combinations, style override precedence, mixed beat order, source/answer invariance, provider unavailable/malformed output, schema compatibility, speaker fallback, escaping, renderer fallback, ASR uncertainty, chunk invalidation, batch resume and human gate preservation. Record actual evidence, not synthetic-only qualification.

## Mandatory architecture integration and traceability gate (all EQ packages)
The owner requires connecting all earlier development, not building isolated features. This is a cross-cutting acceptance gate, not another sprint. Audit the entire existing architecture and historical requirements (including transferred Sprints 8–12 and 13.3–18), not only new modules. The inventory below names files verified to exist on main b1a2890; their runtime connectivity is not asserted. EQ-00 must expand it to every relevant module, dashboard route, CLI command, persistence contract, configuration, test and historical acceptance item. Every item must have a disposition: reused, extended, integrated, already verified, explicitly deferred with owner approval, or not applicable with rationale. No silent omissions or duplicate engines.

| Boundary | Existing candidates to trace | Required observable outcome |
|---|---|---|
| Source intake and catalog | fetch, ingest, importer, sources, source_catalog, source_destinations, source_migration, boards, textbook, page_extraction, pdf_lines | Uploaded/local source discoverable, correct scope, provenance and rights retained |
| Exam and syllabus | exam_registry, exam_profiles, exam_reconciliation, syllabus, objective_ledger, config | Stable verified objective and series mapping, coverage and missing-source states |
| Teaching and assessment | exam_outline, exam_lesson, textbook_lesson, teaching, practice, answer_keys, answer_links, source_mode, subject_strategies, pedagogy_plan, depth_profiles, marathi_numbers, sprint14_pipeline | Actual lesson consumes strategy/style and source evidence; all-option rationale and numeric checks |
| Scene and visual | lesson, lesson_segmentation, contextual_layouts, figures, crop, figure_marks, figure_preview, figure_provenance, figure_quality, image_mapping, visual_assets, sprint15_visual_pipeline | Correct scene/asset association, rights and crop gates, editable structured scenes |
| Audio and animation | tts, speech, audio, timeline_cues, voice_sync_qa, sprint16_pipeline candidates (actual sprint16_render_pipeline and sprint16_wiring), renderer_benchmark, render/ | Actual voiced output, cue synchronization, renderer fallback and audio review |
| Orchestration and persistence | cli, pipeline, plan, manifest, v2_adapter, chunks, dashboard/ | Shared generation contract, revision and cache integrity, selective rerender, batch history and recovery |
| Quality and release | educational_qa, qa, verification, review, quality_regression_matrix, production_readiness, sprint18_release_readiness, publish, upload | Evidence linked to exact revision, stale approval revoked, human gates preserved, mock publish only until authorized |

For each requirement maintain a traceability matrix: historical requirement ID → existing module/function → caller and callee → input/output schema and stable IDs → persistence/artifact → actual consumer → gap/disposition → change → unit/contract/integration/end-to-end test → actual evidence → owner gate. Include negative paths and legacy compatibility. A green unit test, isolated API, synthetic fixture or generated JSON is not proof of runtime wiring. Trace both CLI and Dashboard paths to the same underlying service; no duplicate logic. Do not force unrelated components into every run: conditional branches (source mode, style, renderer, provider) must have explicit selection, fallback/blocking and coverage.

Every EQ package must demonstrate its upstream input and downstream consumer with a real or representative integration fixture, record before/after call paths, preserve existing functionality, and update the matrix and handoff. EQ-06 must produce a real voiced Marathi concept from verified local sources through actual generation, QA and artifact registration. EQ-07 must demonstrate the same objective through Planner → preview → generate → Batch → Library → edit one scene → selective rerender → restitch → QA → stale approval invalidation, plus CLI equivalence. EQ-08/09 extend this to qualified scopes; EQ-10 exercises bulk, restart/resume, failure and fallback, regression and human-gated mock publishing. Record objective/source/lesson/revision/scene/chunk/run IDs and artifact paths or hashes so the entire chain is traceable. No automatic signoff, approval, upload or crop verification. No claim of release or quality parity until actual evidence and teacher/owner gates pass. Missing local sources or dependencies are explicit blockers, never fabricated. Start EQ-00 only; obtain scoped runtime approval before changes. Controlling order (24 Dec 2026): the owner's six tasks in [Owner execution sequence](#owner-execution-sequence-controlling-order--24-dec-2026).

## Marathi pilot
Owner-provided planning example (not independently verified): Class 4 Scholarship Paper I Marathi प्रथम भाषा, आकलन 24%, शब्दसंपत्तीवरील प्रभुत्व 40%, कार्यात्मक व्याकरण 32%, भाषाविषयक सामान्यज्ञान 4%. Verify against local official syllabus and paper before registering. Unit 1 candidates: उतारा आकलन (owner reports existing Studio video; inspect/map before regenerating), कविता आकलन, संवाद आकलन, जाहिरात आकलन, सुसंगत वाक्यांचा परिच्छेद. Start with one verified concept with sufficient source evidence. Preserve every relevant stanza/line where applicable; highlight clues, explain reasoning, show original practice and each option's rationale. Do not assert the supplied 2026 question numbers until checked against paper and key.

Sample note (24 Dec 2026): the first sample video is विरुद्धार्थी शब्द (syllabus 2.2, Task 6), not a Unit 1 comprehension concept.

## Quality gate
Each benchmark must have accurate syllabus mapping and provenance; age-appropriate original explanation; natural Marathi pronunciation and spoken-number rules; contextual visuals with permitted reuse; purposeful synchronized animation; readable text; verified answers and every option explained; adaptive duration; editable scenes; successful QA and human teacher review. Compare to matched legacy render and reference for pedagogy, visual clarity, audio and pacing; do not claim parity solely from tests. A student independently solving a new concept question is the desired learning outcome; teacher review and optional learner trial are evidence, not automatic guarantees.

## Agent execution / handoff
Follow AGENTS and 19-execution-plan.md. Run vlp doctor, ruff check src tests, mypy src/vlp, pytest -q and existing affected Node DOM suites. Record actual exit codes, base SHA, changed files, real evidence paths (local only), open gates, approvals and exact next package in NEXT_TASK, progress, known issues and handoff. No source PDFs, videos, outputs, secrets or extracted text committed. No changes to .github/workflows, source YAML or existing approval boundaries. Never run human signoff/approve/crop verification/upload. Do not fabricate missing syllabi, answers or source rights. Owner reports local syllabus gaps for MSCE Class 7 maths, Homi Bhabha and NMMS; verify local inventory rather than assuming remote absence or completeness. Keep Q132/Q133 and unresolved D4–D8 and Phase F decisions open. Start EQ-00 only; present audit and obtain scoped runtime approval before implementation. Controlling order (24 Dec 2026): follow the owner's six tasks in [Owner execution sequence](#owner-execution-sequence-controlling-order--24-dec-2026); the EQ-00 audit is the read-only first step inside Task 1, and scoped runtime approval is still required before implementation.

## Reconciled six-task architecture integration and traceability matrix — 25 Dec 2026

Verified against `origin/main` (`55abde5`) and local stabilization branch `fix/zumi-six-task-integration`. Lumi's parallel verification branch (`fix/lumi-six-task-verification`) owns baseline verification, Task 1 answer-key verification, Task 2 syllabus/source verification, Task 5 duration planning, and Task 6 sample 2.2 gate; those items are explicitly marked as owned by Lumi and not claimed complete here.

### Component connection inventory (Step 4 audit)

| Earlier component | Status on syllabus-concept path | Actual callers / wiring evidence |
|---|---|---|
| `depth_profiles.py` | **Reused** | `build_syllabus_concept_lesson` calls `duration_budget_for_syllabus_weight`; records `meta.depth_profile` and `meta.duration_budget`. |
| `pedagogy_plan.py` / `lesson.PEDAGOGY_STAGES` | **Connected (wired in Zumi's half)** | `build_syllabus_concept_lesson` tags every slide with canonical `pedagogy_stage` (`concept`, `guided_application`, `misconception`, `practice`) and records `meta.pedagogy_stages`, consumed by `sprint16_wiring.build_lesson_cues_summary`, `render/v2_layouts.py`, and `dashboard/slide_editor.py`. |
| `source_mode.py` | **Connected (wired in Zumi's half)** | `build_syllabus_concept_lesson` records honest `source_mode` (`syllabus`, `combined`, or `blocked`) using `SOURCE_MODES` vocabulary; textbook-chapter lessons use full `resolve_source_mode` via `v2_adapter` -> `sprint14_pipeline.run_objective`. |
| `subject_strategies/` | **Partially connected (wired in Zumi's half)** | `build_syllabus_concept_lesson` calls `resolve_strategy` and records `meta.strategy_id`. Marathi vocabulary/grammar currently resolves honestly to `scaffold:marathi_unknown_genre`; dedicated Marathi concept strategies stay deferred per owner scope. |
| `educational_qa.py` | **Connected (wired in Zumi's half)** | `check_lesson_structure_and_explanations` now runs at build time in `build_syllabus_concept_lesson` AND at runtime in `sprint16_wiring.run_v2_qa_checks` -> `qa.py` (blocking QA pass on banned filler headings, `MISSING` fields, missing stages, or incomplete MCQ option explanations). `check_g1a_numeric_consistency` runs via `sprint16_wiring.run_v2_qa_checks`. |
| `sprint14_pipeline.py` & `objective_ledger.py` | **Partially connected** | Called by `v2_adapter.enrich_exam_lesson_v2` for textbook-chapter lessons in `build_exam_lesson`. Syllabus-concept lessons bypass `v2_adapter` (to preserve teacher-template text verbatim) and connect directly to `depth_profiles`, `source_mode`, `subject_strategies`, and `educational_qa`. |
| `sprint15_visual_pipeline.py` | **Standalone facade (live visuals via `render/v2_layouts.py`)** | Zero runtime callers in `src/vlp/`; live compositor uses `render/layouts.py` -> `render/v2_layouts.py`; slide editor/quick actions use `contextual_layouts.LAYOUT_FAMILIES`. |
| `sprint16_render_pipeline.py` | **Standalone facade (live render cues/QA via `sprint16_wiring.py`)** | Zero runtime callers in `src/vlp/`; live `Pipeline.render` calls `sprint16_wiring.build_lesson_cues_summary` -> `timeline_cues.py`, and `qa.py` calls `sprint16_wiring.run_v2_qa_checks` -> `educational_qa.py` + `voice_sync_qa.py`. |
| Dashboard & chunk workflows (`planner.py`, `generation_worker.py`, `slide_editor.py`, `edit_persistence.py`, `sprint17_workflow.py`, `chunks.py`) | **Reused & fixed (Zumi's half)** | CLI (`Pipeline.script`), autopilot (`orchestrator/graph.py`), and Dashboard (`generation_worker.py` -> `exam_lesson.build_exam_lesson`) all route syllabus sub-topics to `build_syllabus_episode_lesson` -> `build_syllabus_concept_lesson`. `Pipeline.script` advances complete syllabus lessons to `scripted`; `rerender_dirty_chunks_workflow` safely resolves `Series`, blocks render-blocked lessons, re-renders only dirty chunks, restitches, and persists stale-approval rollback. |
| New teaching styles / HyperFrames / Whisper / Manim | **Intentionally deferred** | Kept deferred per owner constraint (no new dependencies, no new teaching styles before Task 6 owner review). |

### Six-task traceability matrix

| Task | Requirement | Existing components | Actual upstream & downstream callers | Implementation status | Integration evidence | Tests executed & actual results | Remaining blockers | Owner review status |
|---|---|---|---|---|---|---|---|---|
| **Task 1 — MCQ answer order** | Keep printed option order from source paper; never rotate correct answer through 1, 2, 3, 4. | `exam_outline.order_generated_options`, `exam_lesson.py`, `textbook_lesson.py`, `practice.py`, `answer_keys.py`, `v2_adapter.py`. | Upstream: `exam_lesson.build_exam_lesson`, `v2_adapter.enrich_exam_lesson_v2`, `build_syllabus_concept_lesson`. Downstream: Lesson JSON MCQ slides, `render/layouts.py`, `qa.py`. | **Owned by Lumi (in baseline `55abde5`, verification in progress by Lumi).** | Baseline unit test `tests/test_mcq_option_order.py` passes; Lumi owns full answer-key verification on `fix/lumi-six-task-verification`. | `pytest tests/test_mcq_option_order.py` included in verified suite (passed; see PROGRESS.md). | Lumi's answer-key verification & real-source audit; owner review. | **Pending owner review** |
| **Task 2 — One video per syllabus sub-topic & OCR/dedup cleanup** | Official syllabus defines 28 Class 4 Marathi sub-topics (incl. 32% grammar); remove duplicate `lesson-0302` and OCR title errors. | `syllabus.py`, `textbook.py`, `exam_registry.py`, `objective_ledger.py`, `source_catalog.py`, `content/series/class4-scholarship-marathi.yaml`. | Upstream: `dashboard/series_setup.discover_series_from_sources`, `syllabus.curriculum`. Downstream: `dashboard/planner.py`, `exam_lesson.build_syllabus_episode_lesson`. | **Owned by Lumi (in baseline `55abde5`, verification in progress by Lumi).** | `class4-scholarship-marathi.yaml` lists 28 sub-topics without `lesson-0302`; Lumi owns full syllabus/source verification. | `tests/test_syllabus_subtopics_and_dedup.py` & `tests/test_six_tasks_runtime_wiring.py` passed. | Lumi's syllabus/source verification against real local PDFs; owner review. | **Pending owner review** |
| **Task 3 — Dashboard grouping & automatic series from `sources/`** | Group by exam > class > paper > subject > syllabus topic; show source files; auto-discover series from `sources/` without needing `templates/<series>.syllabus.json`. | `dashboard/planner.py`, `dashboard/series_setup.py`, `dashboard/app.py`, `dashboard/static/js/planner.js`, `dashboard/static/js/setup.js`, `syllabus.py`. | Upstream: `GET /api/planner` -> `discover_series_from_sources`, `POST /api/setup/series` -> `ensure_series_from_sources`. Downstream: Planner UI (`planner.js`), `generation_worker.py`. | **Implemented & verified in runtime wiring** (Planner load-time caching fix separately in progress on `/workspace/vlp-six-tasks`). | `GET /api/planner` creates/discovers series from `sources/` and returns `grouped_videos` + `source_files`. | `tests/test_dashboard_syllabus_grouping.py`, `tests/test_six_tasks_runtime_wiring.py`, and `node tests/dashboard_six_tasks_ui.mjs` passed. | Planner loading performance fix on separate worktree; real browser walkthrough; owner review. | **Pending owner review** |
| **Task 4 — Lesson structure & earlier architecture connection** | `concept` -> `examples` -> `common_mistake` -> `mcqs` (method, why_right, why_wrong per distractor); no filler slide; narration explains; reuse earlier VLP 2.0 components. | `exam_lesson.py`, `pedagogy_plan.py`, `source_mode.py`, `subject_strategies/`, `educational_qa.py`, `sprint16_wiring.py`, `qa.py`, `pipeline.py`, `dashboard/sprint17_workflow.py`. | Upstream: CLI `Pipeline.script`, autopilot `orchestrator/graph.py`, Dashboard `generation_worker.py` -> `exam_lesson.build_exam_lesson` -> `build_syllabus_episode_lesson`. Downstream: `Pipeline.review`, `Pipeline.render`, `Pipeline.qa` -> `sprint16_wiring.run_v2_qa_checks`, `dashboard/slide_editor.py`, `sprint17_workflow.rerender_dirty_chunks_workflow`. | **Implemented & wired (Zumi's half complete on `fix/zumi-six-task-integration`).** | Connected canonical `pedagogy_stage`, `source_mode`, `subject_strategies`, and build+runtime `educational_qa.check_lesson_structure_and_explanations`; fixed CLI `script` -> `scripted` state transition and `rerender_dirty_chunks_workflow` stale-approval persistence & render-block handling. | `tests/test_zumi_six_task_integration.py` (5/5 passed), `tests/test_lesson_structure_and_weight.py`, `tests/test_six_tasks_runtime_wiring.py`, `tests/test_sprint14–18_*.py` (full run verified below), `ruff` (0), `mypy` (0). | Dedicated Marathi vocabulary/grammar `subject_strategies` deferred; real teacher-written content review; owner review. | **Pending owner review** |
| **Task 5 — Length follows syllabus weight** | Target usually 3–6 min based on syllabus weight without padding. | `depth_profiles.duration_budget_for_syllabus_weight`, `exam_lesson.py`, `qa.py`. | Upstream: `build_syllabus_concept_lesson`. Downstream: `meta.duration_budget`, `meta.depth_profile`, `qa.py` duration check. | **Owned by Lumi (in baseline `55abde5`, verification in progress by Lumi; `meta.depth_profile` wired by Zumi).** | `build_syllabus_concept_lesson` records `duration_budget` and `depth_profile`; `qa.py` checks `duration_budget.max_seconds`. | `tests/test_lesson_structure_and_weight.py` and `tests/test_zumi_six_task_integration.py` passed. | Lumi's duration-planning verification on real voiced audio; owner review. | **Pending owner review** |
| **Task 6 — One sample video: विरुद्धार्थी शब्द (2.2)** | Source list with file and page; render only if every required explanation is in a teacher-written template; no other videos before owner review. | `exam_lesson.py` (`render_block_reason`, `syllabus_source_inventory`), `pipeline.py`, `chunks.py`, `qa.py`, `dashboard/sprint17_workflow.py`, `dashboard/library.py`. | Upstream: `build_exam_lesson` / `Pipeline.script` -> `Pipeline.review` -> `Pipeline.render` -> `Pipeline.qa` -> `sprint17_workflow`. Downstream: `final.mp4`, `work/timeline_cues.json`, Approval Gate (human-only). | **Blocked by missing owner input (runtime workflow verified on synthetic template; real 2.2 sample NOT rendered).** | Render block enforced in both `Pipeline.render` and `rerender_dirty_chunks_workflow`; full render/QA/slide-edit/selective-chunk-rerender/restitch/stale-approval workflow verified with silent TTS on a synthetic template in `tests/test_zumi_six_task_integration.py`. Lumi owns the real 2.2 sample gate. | `tests/test_sample_subtopic_2_2_gate.py` and `tests/test_zumi_six_task_integration.py` passed. | **Blocked:** teacher-written template `templates/st-2-2.syllabus-lesson.json` for विरुद्धार्थी शब्द (2.2) not yet supplied (practice papers and notes also missing; the verified answer is present on the box in `answer-keys/2026-A.json`, Q8 = option 3); real voiced render and owner review pending. | **Pending owner review (Blocked)** |

### Combined stabilization branch — 25 Dec 2026 (`fix/vlp-six-task-stabilization`, local, not pushed)

Lumi's half (`fix/lumi-six-task-verification`, `5fe6f35`) and Zumi's half (`fix/zumi-six-task-integration`, `76838ef`) are merged locally on `fix/vlp-six-task-stabilization`. Owner review is **pending** for all six tasks; nothing here marks a task complete.

- **Conflicts resolved:** `src/vlp/exam_lesson.py` keeps Lumi's answer-key verification (`sources_root`, `_verify_syllabus_mcq_answer`, `answer_verification`, `answer_verification_errors`, multi-option answers) together with Zumi's `subject` argument, `pedagogy_stage` tags, `source_mode`, `strategy_id`, `depth_profile`, and build-time educational QA. `src/vlp/source_pages.py` keeps Lumi's index-based page loop (equivalent to Zumi's type-comment fix; mypy clean).
- **Test fixture adjustment:** three synthetic-fixture tests in `tests/test_zumi_six_task_integration.py` were blocked by the new answer-verification gate. Their synthetic MCQ now carries a clearly labelled synthetic `paper_ref` and synthetic human-verification marker. The gate itself is unchanged.
- **Task 6 (2.2):** The 2.2 answer key is **present** on the box: `/workspace/vlp-six-tasks/sources/msce-scholarship/class-4/paper-1/marathi/answer-keys/2026-A.json` records Q8 = option 3 (official MSCE PSE Class 4 April 2026 Set A final answer key). It is a local, untracked source file, so it is not inside this worktree's checkout. The verified answer is therefore **not** missing. The required missing input for the sample is the teacher-written template `templates/st-2-2.syllabus-lesson.json` (teacher-written `concept.explanation`, `examples.items`, `examples.explanation`, `common_mistake.explanation`, and MCQ `method`, `why_right`, `why_wrong`). Practice papers and notes are also missing. No sample video was rendered.
- The separate Planner loading fix is not part of this branch.

### Milestone 1 Step G traceability (25 Dec 2026, `feat/m1-dashboard-review-bulk`, local)

| Step / Requirement | Module / File | Runtime Wiring & Status |
| --- | --- | --- |
| Step G: Guided Teacher-Review Workspace (7-step flow, 9 field statuses, missing-content report, inline field edits, `save_to_bank`, render-eligibility guard) | `src/vlp/dashboard/prep_workspace.py`, `src/vlp/dashboard/app.py` (`/api/v2/prep/*`), `src/vlp/dashboard/static/js/prep.js` | Implemented & tested (`tests/test_m1_prep_workspace.py`, `tests/dashboard_m1_prep_ui.mjs`). Delegates directly to `vlp.lesson_prep` when merged; honest local fallback keeps missing fields `MISSING`. |
| Step G: Batch Bulk Preparation (`prepare_series_bulk`, resume/retry, per-objective error isolation, never auto-render blocked objectives) | `src/vlp/dashboard/batches.py` (`prepare_series_batch`, `load_bulk_prep_status`), `src/vlp/dashboard/static/js/batch-history.js` (`#batch/prep`) | Implemented & tested (`tests/test_m1_prep_workspace.py`, `tests/dashboard_m1_prep_ui.mjs`). Persists summary to `output/bulk_prep/<series>.json`; `auto_render_triggered` is always `False`. |
| Human-gate preservation (Signoff, Approve, Upload remain terminal-only) | `src/vlp/dashboard/prep_workspace.py` (`human_gate_flags`), `src/vlp/dashboard/app.py`, `src/vlp/dashboard/static/js/prep.js` | Enforced in API (`approve_enabled: False`, `signoff_enabled: False`, `upload_enabled: False`) and UI (Signoff/Approve buttons permanently disabled). Pending merge with `feat/m1-source-prep-core` and owner review. |
