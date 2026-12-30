# VLP — Current Direction & Next Tasks

## Priority 1 + 2 runtime unblock (30 Dec 2026, on top of `9433cb9`)
- **Problem:** (1) `Make video` was blocked by stale paused batches even after an episode reached `rendered`/`qa_passed` (`planner.py`). (2) `class4-scholarship-marathi / st-1-1` showed an empty `Reading passage (उतारा) — Missing` box in Lesson Prep even though both MCQs carried `supporting_passage` (591 chars) and the built lesson JSON had `s00-source-1..3` (`stage == "source_material"`).
- **Change:**
  - `src/vlp/dashboard/planner.py`: In `Plan.readiness()`, stale paused/parked batch records no longer block `rendered` or `qa_passed` episodes (active running batches, `approved`/`uploaded`/`imported` episodes, and unrendered paused episodes remain blocked).
  - `src/vlp/dashboard/prep_workspace.py`: Added read-only `_recover_source_passage_from_lesson()` and top-level supporting-material backfill in `_enrich_objective_payload()` (prefers MCQ `supporting_passage`, falls back to lesson `source_material` slides; never overwrites an explicit teacher-saved value). Sets `passage_recovered_from_lesson: True` and promotes `MISSING`/unset status to `NEEDS_REVIEW`.
  - `tests/test_priority_runtime_unblock.py`: Added 7 regression tests covering stale paused batch unblocking, protected/active/unrendered guards, lesson `source_material` recovery, MCQ `supporting_passage` backfill, and teacher-value preservation.
- **Evidence:** Live check on `class4-scholarship-marathi / st-1-1` via `inspect_objective()` returned `WS_RECOVERED: True`, `WS_PASSAGE_LEN: 591`, `WS_STATUS: NEEDS_REVIEW`, `MISSING_DIAG: []`.
- **Remaining / next action:** Optional re-render of `class4-scholarship-marathi / st-1-1` with `--theme light_whiteboard --force` to replace the earlier wobbly `d6c480a` audio with steady `cc30436` voice; owner final review still needed on Marathi `st-1-1` Slide 8 (`निळा`) and Maths `st-1-2` Slide 4 (`52,311` vs `25,311`).

## Dashboard P0 loading work (29 Dec 2026, main at 12f2498)

Planner, Studio and Board now show an episode index while full details load.
See [the Dashboard handover](dashboard/HANDOVER.md#dashboard-loading-p0--29-dec-2026)
for measurements, constraints and verification. Final release checks passed on 30 Dec 2026
with 2,768 passed, 23 skipped and one fitz deprecation warning. Both Dashboard DOM checks passed.
P1 option C for initial screen reads is implemented locally on top of 864420f.
The post-change suite passed on 30 Dec with 2,768 passed, 23 skipped and one warning.
See the Dashboard handover for recovery checks. P1 scalability is also implemented locally.
The final scale suite passed with 2,774 passed, 23 skipped and one fitz warning.
See [scale results](dashboard/HANDOVER.md#p1-dashboard-scalability--30-dec-2026).
The P1 changes remain separate from the published P0 commit. Next release check is
a live browser walkthrough with representative series and source discovery enabled.
The existing educational quality and production priorities below remain unchanged.

## 0A. Latest verified continuation (28 Dec 2026 — `main` `74eca85`)
- `fix/contact-sheet-bugs` has been merged into `main`; the worktree was clean at the start of this slice.
- Shared editor diagnostics now consume `educational_qa.check_lesson_structure_and_explanations()` through
  `dashboard/sprint17_workflow.load_lesson_editor_payload()`. The editor payload exposes blocking/review counts,
  actionable messages and slide targets; the UI can open an affected slide. No approval, signoff or upload behavior changed.
- Follow-up verification on 28 Dec covered legacy slides, wrapped chunks, beats and scenes. The editor uses
  its own canonical slide IDs for shared QA and suppresses unresolved navigation targets. Default-template
  tests isolate subject configuration from local teacher templates. Production template priority is unchanged.
- Full tracked working-copy snapshot yielded 2,714 passed and 25 skipped. Ruff, mypy (166 files), JS syntax,
  doctor and a Node simulated-DOM navigation probe passed. Browser layout remains unverified.
- **Next action:** extend the same shared diagnostics contract to missing-content repair actions and dynamic editor
  fields, then run a synthetic dialogue/MCQ repair flow through save, rebuild, render and QA.

Last updated: 2026-12-26 (branch `main`, HEAD `3b07f4d`, unstaged local edit preserved in `content/series/class4-scholarship-marathi.yaml`)

## 0. Controlling Execution Checkpoint (26 Dec 2026 — `main` `3b07f4d`)
- Baseline verified locally: `ruff check src tests` **PASS**, `mypy src/vlp` **PASS (161 source files)**, `vlp doctor` **OK** (only YouTube OAuth client missing in sandbox).
- Full **Capability Utilization Matrix** and live runtime caller audit recorded in [20-educational-quality-wiring.md](vlp-2.0/20-educational-quality-wiring.md#capability-utilization-matrix--26-dec-2026-baseline-main-3b07f4d).
- **Critical real-world defects caught in rendered `output/class4-scholarship-marathi/st-1-1/qa.json` (`_pass: true` false positive!):**
  1. **Passage shown on two scenes (`00:35–01:31`), but evidence-based teaching missing during MCQ** on `उतारा आकलन` (`st-1-1`) — passage disappeared during the question without redisplay, evidence highlighting, or event-order comparison.
  2. **OCR garbage passed QA** in displayed text and speech (e.g. stray `क` / `कः` / `र`, `अर्थारा` typo, `२ %६> ४४६: ४४६)`).
  3. **Self-contradictory / generic MCQ explanations** (e.g. Slide 6 states option 4 `हळू` is correct AND then says it is wrong; Slide 5 marks options 1 & 2 correct and only explains 3 options; no passage citations).
  4. **Generic filler content** on concept/examples/common-mistake slides (`"छोटा लेख वाचून विचारलेल्या प्रश्नांची उत्तरे शोधणे"` repeats instruction rather than giving concrete example).
  5. **Disconnected / standalone facades:** `sprint15_visual_pipeline.py` (0 callers), `sprint16_render_pipeline.py` (0 callers), `sprint18_release_readiness.py` (0 callers), `quality_regression_matrix.py` / `production_readiness.py` (only called by `sprint18_release_readiness.py`).
  6. **Partial syllabus-concept path:** `objective_ledger` / `sprint14_pipeline` / `v2_adapter` run only on textbook-chapter lessons, not `build_syllabus_concept_lesson`.
  7. **Duplicated `displayed` text in pronunciation advisories** (`st-1-1` and `st-2-2` QA advisories).
  8. **Optional AI layer (`cloud_explainer.py` + `ollama_explainer.py`)**: wired for drafting missing prose/lists in Prep/Studio, but lacks unified shared AI enhancement layer, response caching (objective/digest/style/model), rate/quota tracking, and advisory QA / visual / layout / animation recommendations.
- **Implemented on working tree (uncommitted, ready for owner review):**
  1. **Step 2 — Educational QA & advisory dedup:** `src/vlp/educational_qa.py` now catches OCR artifacts (`ocr_artifact_detected`, blocking), self-contradictory MCQ `why_right` rationales on positive stems (`contradictory_rationale`, blocking), instruction-only filler examples (`filler_example`, review), and missing passages on comprehension lessons (`missing_source_passage`, review). `src/vlp/qa.py` (`_slide_display_text`) deduplicates `body`/`points` so pronunciation advisories no longer repeat bullets twice.
  2. **Steps 3–4 — Concept family & language visual integration:** `src/vlp/exam_lesson.py` resolves and populates `concept_family` via `source_intelligence.resolve_concept_family(...)` before calling `resolve_teaching_style` and `apply_visual_asset_selection`. `src/vlp/visual_asset_router.py` now accepts pedagogically relevant structural/process/comparison diagrams (`language_structure`, `science_cycle`, `comparison`, `concept_flow`, `cause_effect`, `timeline`) for language subjects while still ignoring math-only kinds (`fraction_bar`, `number_line`, etc.).
  3. **Steps 5–9 — Shared AI enhancement layer & Dashboard capability endpoint:** Added `src/vlp/ai_enhancer.py` (`deterministic`, `local_hybrid`, `cloud_hybrid`) with consent gating, persistent response cache (`output/.cache/ai-enhancer/`), conservative daily free-tier quota tracking, provenance, and advisory educational QA (deterministic gates remain authoritative). Wired into `src/vlp/dashboard/prep_workspace.py` (`fill_missing_explanations_with_cloud` / `fill_missing_explanations_with_ollama`), `src/vlp/sprint16_wiring.py` (`advisory_qa` in `_v2_qa`), and `src/vlp/dashboard/app.py` (`GET /api/v2/capabilities`, enriched `GET /api/ai/status`).
  4. **Tests:** Added `tests/test_execution_order_integration.py` covering all changes above.
  5. **Package A & B (26 Dec 2026) — Source-Dependent Integrity, Revision Fix & OpenRouter:**
     - `src/vlp/exam_lesson.py`: preserves `passage`/`poem`/`dialogue`/`advertisement` as visible `s00-source-*` slides before dependent MCQs with `source_excerpt` linked onto each MCQ; stops copying raw `common_mistake` points verbatim into `s06-revision` (uses explicit `revision_tip` or localized `"टाळा: "`/`"Avoid: "` framing).
     - `src/vlp/educational_qa.py`: upgraded `missing_source_passage` to **`blocking`** for comprehension lessons; added `mistake_as_revision_takeaway` (**`blocking`**).
     - `src/vlp/cloud_explainer.py`: added **OpenRouter** (`openrouter`) as a first-class free-tier provider alongside Gemini & Groq (`OPENROUTER_API_KEY`, `openrouter/free` default, `:free`-only slug guard, `require_parameters: true`, bounded retry on 429/5xx, explicit 402/401/429 messages).
     - `src/vlp/ai_enhancer.py`: added OpenRouter quota cap (50 RPD), `validate_engine_recommendations`, and cached/consent-gated `recommend_pedagogy_and_visuals`.
     - `src/vlp/dashboard/static/js/{prep,studio}.js`: added OpenRouter Free Tier option alongside Groq, Gemini, and Ollama.
  6. **Symmetry wiring & review pass (26 Dec 2026 — committed as `62d5390`):**
     - `src/vlp/dashboard/prep_workspace.py`: aligned `fill_missing_explanations_with_cloud` and `fill_missing_explanations_with_ollama` so both back up `teacher-template.json` + `lesson.json`, record `meta.cloud_drafted` / `meta.ollama_drafted` provenance when copying into `teacher_tpl`, and return `cached`, `provenance`, and (for local Ollama) `style_recommendation`.
     - `src/vlp/teaching_styles.py` & `src/vlp/exam_lesson.py`: replaced generic agenda-style Marathi narration leads (`"आपण संकल्पना, उदाहरणे..."`, `"आता या जोड्यांमधून नियम स्पष्ट करूया."`, `"एका दृष्टीक्षेपात"`) with conversational, concept-family-aware hooks/transitions.
     - Verified: `ruff check src tests` **PASS**, `mypy src/vlp` **PASS (163 source files)**, `node --check` on all 4 modified JS files **PASS**.
     - Targeted pytest batches: `test_execution_order_integration.py` + `test_instruction_evidence.py` (**28/28 PASS**); `test_lesson_studio.py` + `test_ollama_explainer.py` + `test_m1_prep_workspace.py` + `test_visual_asset_selection.py` + `test_qa_pronunciation_wiring.py` (**73/73 PASS**); `test_lesson_prep_core.py` + `test_reading_flow.py` + `test_tts_word_boundaries.py` + `test_sprint15_visual_assets.py` + `test_render_{looks,text,theme}.py` (**112 passed, 2 skipped**); `test_batch_c_upgrade_modes.py` + `test_batch_d_platform_styles_e2e.py` + `test_chunks.py` + `test_cloud_explainer.py` + `test_cross_exam_e2e.py` + `test_content.py` (**61/62 passed**; 1 Windows sandbox `PermissionError` on `os.link` in `test_chunks.py::test_workspace_audio_reuses_unchanged_speech`). In `test_six_tasks_*` / `test_zumi_six_task_integration.py`, 5 assertions failed only because this machine already has a local `st-2-2` teacher template in `sources/` (they expect `st-2-2` to be missing).
  7. **Phase 3 — Automatic concept-stage diagram wiring (26 Dec 2026, uncommitted on top of `62d5390`):**
     - `src/vlp/visual_asset_router.py`: added `auto_concept_diagrams()` so `comprehension_*` lessons automatically get a validated `timeline` solving-steps diagram and `antonyms`/`synonyms`/`vocabulary_pairs` lessons automatically get a validated `language_structure` diagram built from the lesson's real first example pair on `s01-concept` (never overriding teacher-supplied diagrams, never inventing words).
     - Verified: `ruff` **PASS**, `mypy` **PASS**, `test_visual_asset_selection.py` (**40/40 PASS**), `test_execution_order_integration.py` + `test_visual_asset_render_wiring.py` (**PASS**).
- **Mandatory Educational Depth & Adaptive Video Duration (26 Dec 2026):** Typical lessons target **3–6 minutes (180–360s)** and **may exceed 6 minutes (up to 720s)** when justified by concept complexity, syllabus weight, complete passages/poems, worked examples, or unseen independent practice (no truncation, no filler padding). Implemented in `depth_profiles.py` + `exam_lesson.py` and documented in `SKILL.md`, `19-execution-plan.md`, and `20-educational-quality-wiring.md`; verify during actual benchmark regeneration/qualification.
- **Immediate next action (Step 10/11 — Owner Review & Benchmark Regeneration):** Review the uncommitted changes, supply verified clean source passages/poems for `st-1-1` (`उतारा आकलन`) and `st-1-2` (`कविता आकलन`), regenerate `st-1-1` and `st-2-2` (`विरुद्धार्थी शब्द`) via the Dashboard Rebuild & Re-render workflow, perform human Marathi listening & teacher review, and decide whether to commit/push.

## 1. Unified VLP Direction (No VLP 1.0 vs 2.0 Split)
- There is **one unified VLP** across UI, docs, and pipeline—no separate "VLP 1.0" vs "VLP 2.0" labels or modes.
- Every new video and every regenerated/upgraded video runs through the single latest pipeline: syllabus-scoped preparation, optional local Ollama explanation auto-fill, teaching styles, visual asset router, 21-icon Pillow vector library, smooth slide animations, Practice spoiler-free 5s timer, Marathi voiceover, and automated QA.

## 2. User vs Admin UI Split
- **Default User View — Ultra-Minimal 3-Stage VLP Lesson Studio (`#studio`, ChaiCode warm dark theme):**
  - Top bar: `VLP Lesson Studio`, local Ollama status pill, compact **Settings** popover (Teaching Style + Ollama auto-fill toggle/model), and top-right **Admin ▾** toggle.
  - **Stage 1 — Select Lesson (Series-first):** Left panel shows syllabus-wise Series with topic/rendered counts and **+ New Series** modal (Exam, Class, Paper, Subject, Language + Syllabus/Textbook/Practice PDF uploads that auto-build `sources/` and initialize the series); right panel shows only the clean Topic List with plain status badges (`Not started`, `Ready`, `Rendered`) and one button (`Generate Video →` / `View / Regenerate →`).
  - **Stage 2 — Generate & Preview Video:** Inline HTML5 `<video>` player, **Edit Text / Tweak Style** drawer (concept/mistake edit, teaching style, Ollama auto-fill), **Regenerate Video** (backs up prior revision + full unified rebuild/render), 5-step plain-English pipeline status, and green/amber Quality Check banner.
  - **Stage 3 — Review & Publish:** Editable auto-generated YouTube Title, Description, Visibility/Playlist, Thumbnail preview, plain QA + syllabus checklist, lock notice, and **disabled** `Approve & Signoff (Locked)` and `Publish to YouTube` buttons.
- **Admin Mode (via top-right `Admin ▾` button):**
  - Admin sees **both** the 3-stage Lesson Studio (top nav item `Lesson Studio`) and all developer/operations tabs: `Board`, `Chunks QA`, `Approval`, `Quota`, `Health`, `Lesson Prep`, `Planner`, `Batch`, `Sources`, and the full Advanced Content Editor. When the Admin sidebar is collapsed via the toggle button, it shrinks into a **compact icon rail** (58px) with tooltips so Studio, Board, Chunks QA, Approval, Quota, Health, Prep, Planner, Batch, and Sources icons remain visible and clickable.

## 3. Studio Endpoints & Files Added in `feat/lesson-studio-3stage`
- Backend: `src/vlp/dashboard/studio.py` + thin routes in `src/vlp/dashboard/app.py`:
  - `GET /api/studio/series` — auto-discovers `sources/` series and returns clean syllabus series + topic statuses.
  - `POST /api/studio/series/create` — validates & saves uploaded PDFs into standard `sources/<exam>/<class>/<paper>/<subject>/` folders and initializes the series.
  - `POST /api/studio/topics/run` — runs unified Prepare → Ollama auto-fill → backup (on regenerate) → Rebuild → Render queue.
  - `GET /api/studio/topics/status` — returns Stage 2 5-step pipeline state, video/thumbnail URLs, and QA summary.
  - `GET /api/studio/topics/publish-preview` — returns editable YouTube metadata, thumbnail URL, checklist, and locked signoff flags.
- Frontend: `src/vlp/dashboard/static/css/studio.css`, `src/vlp/dashboard/static/js/studio.js`, wired into `index.html`, `navigation.js`, and `app.js`.
- Tests: `tests/test_lesson_studio.py`.

## 4. Already Merged & Pushed on `origin/main` (`44de19c`)
- `0967b5b` — Visual asset selection router
- `68f095a` — 21-icon Pillow vector library, smooth slide animations, Slide 5 Practice spoiler fix (`refined-v3/final.mp4` verified 0 defects, -14.0 LUFS)
- `44de19c` — Local Ollama explanation auto-drafting (`src/vlp/ollama_explainer.py`) and Dashboard Prep controls (507/507 pytest passing)

## 5. Remaining Next Steps
0. **Immediate Next Milestone — Role-Based Login (Admin vs. User):**
   - Add a clean **Login page** with separate **Admin** and **User** credentials (configured safely via environment variables / local auth store—never hardcoded secrets in git).
   - **Logged-in User:** sees **only** the minimal 3-stage Lesson Studio (no `Admin` toggle or developer tabs visible at all).
   - **Logged-in Admin:** sees both the 3-stage Lesson Studio and the top-right `Admin` toggle/tabs (`Board`, `Health`, `Chunks QA`, raw QA, full `Lesson Prep` / Advanced Editor).
1. **Review & Push `feat/lesson-studio-3stage`:** Prashant reviews the live 3-stage Studio screenshots; once approved, fast-forward merge & push to `origin/main`.
2. **Sync Windows PC Dashboard:** Once Prashant's Windows PC is back online, `git pull` latest `main`, restart local Dashboard, and copy `refined-v3/final.mp4` for playback check.
3. **Ollama Model Setup on Windows PC:** Ensure local Ollama is running (`ollama serve`) with a Marathi-capable model (`ollama pull qwen2.5:7b` or `ollama pull gemma3:4b`).
4. **Final `st-2-2` Signoff:** Prashant reviews `st-2-2` (Antonyms) end-to-end before unlocking bulk series production.

## Wiring status (25 Dec 2026, refined-v4 pass)
- Wired: Marathi narration clarity (TTS pause after उलट before अर्थ/अर्थाचा/असतात) and both-words opposite-pair rule in the Ollama prompt; st-2-2 Slide 2 explains रात्र, दुःख and घाई.
- Wired: ChaiCode stage colours (concept amber/cream, examples amber vs indigo pair pills, common mistake rose, MCQ/practice navy + emerald reveal, recap amber) in the shared renderer.
- Wired: word-synced pair reveal on Examples slides (left word + icon pops when spoken, right word + icon when spoken; unspoken pairs appear on the last cue). Word times are estimated from segment timing (character offset), not true word timestamps.
- Wired: slide renderer reads slide.visual_asset_plan (render/asset_plan.py via compositor): verified textbook crop pasted into the right visual panel when the image exists; code diagrams (number_line, place_value, fraction_bar, geometry, bar_chart, cycle/process, comparison, vector_icons) drawn with Pillow; missing/unreadable crop or no free panel falls back to the contextual layout.
- Wired: qa.gate() runs voice_sync_qa.check_pronunciation() per slide and writes a "pronunciation" entry in qa.json. Unexpanded symbols/markup/URLs and missing speech are defects; spoken vs displayed number-word differences are advisory (narration explains rather than reads).
- Wired: true word-level timestamps via Edge TTS `boundary="WordBoundary"` (`src/vlp/tts.py` sidecar `.words.json` aligned to trimmed WAV, shifted onto timeline segments in `src/vlp/audio.py`, consumed by `src/vlp/render/compositor.py._word_time()` with character-offset fallback for legacy/silent/non-edge caches).
- Open: Role-Based Login (Admin vs User); Admin Prompt Library.

## PDF evidence pilot

See [PDF evidence scenes](vlp-2.0/21-passage-evidence-scenes.md) for the scoped design, acceptance checks, and execution order. The first slice puts the answer-timed overlay in the shared renderer. Continue with the common Lesson Prep and Studio builder so it can create and attach source-bound passage crops for new and regenerated videos.

### Passage evidence continuation (27 December 2026)

- Adaptive wide evidence reveal (`c1da329` + `dc92086` fixing the 26pt `why_steps` wrong-option label `fit()` height from `30` to `40` px to remove spurious overflow) passed `ruff`, `mypy`, `test_reading_flow.py`, `test_figure_quality.py`, `test_chunks.py`, all 5 previously ffmpeg-blocked tests, and the tail suite (778/778) and is pushed to `main` (`dc92086`).
- Structured evidence drafts (`src/vlp/evidence_drafter.py`, `POST /api/v2/prep/evidence-draft`, provenance carry-through in `exam_lesson.py`) and Lesson Prep UI wiring (`#prep-evidence-draft`, `.prep-evidence-box`, editable `mcqs[n].evidence_quote`, refreshed workspace payload, `tests/test_evidence_draft_ui.mjs`) now support inference and negative passage questions with excerpt-only prompts, strict candidate line-ID & allowlisted visual-type validation, official-key/VERIFIED guard, explicit cloud consent, source-revision-bound caching, and Ollama/teacher-review fallback. All drafts stay `NEEDS_REVIEW` and never verify crops.
- Remaining (external/gated): real official Q15 end-to-end local check with Marathi voice and phone-size review (requires local gitignored MSCE PDFs on the owner's machine), and optional HyperFrames comparison (gated behind separate D6 approval in `renderer_benchmark.py`).

## Source review implementation

See [source review and rollout](SOURCE_REVIEW.md) for the Batch A–E integration, shadow defaults, test scope and remaining qualification.
