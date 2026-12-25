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
