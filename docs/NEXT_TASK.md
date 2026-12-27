# VLP — Current Direction & Next Tasks

Last updated: 2026-12-25 (branch `feat/lesson-studio-3stage`, branched off `origin/main` `44de19c`)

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
