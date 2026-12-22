# Historical Slide Editor & Planner Integration specification (formerly Sprint 12)

**Status:** Standalone Sprint 12 retired by owner decision (22 Dec 2026). All 12.1–3 scope transferred to Sprint 17, with final regression/handover in Sprint 18. [Authoritative transfer map](../../vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md). All implementation remains OPEN and requires Phase E approval after B–D schema, assets, timing and renderer contracts. No separate editor sprint/dependency.
**Baseline reviewed:** `99ddcfd` on `main` (Sprint 10 complete, Planner Concept B complete, Batch History added).
**Historical numbering rationale (superseded):** `docs/autopilot/sprint-11/` is already reserved for *Sprint 11 — All Exams & Polish*.

## Purpose and scope boundary

This sprint adds a **post-render Slide Editor** integrated with Planner Concept B and Chunks QA so the user can open an already-rendered lesson, fix individual slide text/narration/MCQs in the dashboard without terminal commands, re-render **only** the modified chunk, re-stitch `final.mp4`, preview the result, and return to the Planner with context preserved.

> **Important:** This sprint does **not** generate lesson content and does **not** add AI/LLM authoring, slide insertion, slide deletion, or slide reordering. Use it for targeted fixes on lessons that are already rendered and mostly acceptable.

## Existing foundations to reuse (no parallel pipelines)

- `src/vlp/chunks.py` (`chunks_export()`, `chunks_apply()`, `base_sha256` revision protection, chunk render caching, video re-stitching, contact sheet, captions, timeline, layout report).
- `src/vlp/dashboard/app.py`, `planner.py`, `generation_jobs.py`, `generation_worker.py`, `artifacts.py`, `publish.py` (existing loopback/origin/token checks, project locks, job management, human signoff/approval gates, render voice provenance, visual asset tracing).
- `src/vlp/dashboard/static/js/planner.js`, `app.js`, `review.js`, `navigation.js` (Planner Concept B, Chunks QA, SPA routing, ChaiCode theme).
- Keep `src/vlp/dashboard/lesson_form.py` unchanged. Do not modify `.github/workflows/`.

## Retained requirement groups (3 internal Sprint 17 delivery groups; no standalone sub-sprints)

Original labels 12.1–3 / phases A–I below are traceability IDs only. Execute incrementally within approved Phase E, adapting to approved scene/visual/timeline contracts and final Phase F regression. Basic content edits preserve immutable metadata; any extended asset/layout operation needs separate authorized validation.

### 12.1 — Backend Slide API & Chunks QA Core Editor (Phases A–D)

- **Baseline & plan:** Verify tests, Ruff, mypy, and Node DOM suites before edits.
- **`GET /api/chunks/{series}/{episode}/{slide_id}`:** Reuse chunk lookup/export; return slide JSON, `index`, `kind`, `base_sha256`, `editable`, `reason`, `episode_state`, `editable_fields`, narration cues, figure/source info, and contact-sheet cell info without exposing unrestricted local paths.
- **`POST /api/chunks/{series}/{episode}/{slide_id}`:** Enforce existing auth/token/origin/loopback checks and project locks; recheck eligibility under lock; reject stale `base_sha256` (`409`) and conflicting generation/publishing jobs; preserve immutable fields (`id`, `kind`, `content_id`, `outline_slide_id`, `parent_content_id`, figures, source citations, layout/theme/exam metadata) server-side; validate full slide and lesson; call existing `chunks_apply()` without force flags; re-render only the changed chunk under unchanged render config/voice provenance; reuse unchanged cached chunks; re-stitch `final.mp4`; refresh dependent artifacts (captions, contact sheet, timeline, layout report, fingerprints); invalidate prior QA, signoff, and approval eligibility. Detect no-op submissions without re-rendering or revoking approvals.
- **Eligibility rules (server-enforced):** Reject imported finished MP4s, frozen episodes, uploaded episodes, unsupported slide kinds, custom replacement chunks, and episodes with conflicting active production or publishing jobs.
- **Chunks QA shared editor (v1):** Extend existing Chunks QA with a responsive side-panel/drawer editor for `text` and `mcq` slides plus structured `say` narration cue editing, field-level validation, unsaved-change protection, duplicate-submit guard, and accurate job stage feedback.
- **Tests:** Backend API, security, eligibility, stale-revision `409`, unchanged-chunk reuse, failure recovery/lock release, plus one real small local render integration test.

### 12.2 — Remaining Slide Kinds, Quick Actions & Planner Concept B Integration (Phases E–G)

- **Slide kinds:** Add schema-driven forms for `hook`, `steps`/`flow`, `practice`, `recap`, and other verified compatible kinds; show unsupported kinds read-only while preserving original JSON.
- **Deterministic quick actions (no AI):**
  - *Add tip* (only where schema supports a tip field).
  - *Add trap / common mistake* (only where a renderer-supported representation exists; otherwise disable and document).
  - *Highlight selected phrase* (`[[selected phrase]]` without duplicate/nested markers, only on highlight-capable fields).
- **Read-only Source & Figure tab:** Reuse existing figure and visual asset APIs to show cropped image, source doc, page, figure ref, placement, and verification status without altering verification/rights or adding upload/crop tools.
- **Planner Concept B integration:**
  - Add **Review & edit slides** in the individual lesson details panel (alongside preview/generation actions) opening Chunks QA pre-selected to that series and episode (no new permanent nav tab).
  - Add **Back to Planner** restoring series, search, filters, sort, pagination, selected rows, expanded details, and scroll position, then refreshing the edited lesson's status and artifacts.
- **Tests:** Frontend UI tests (`tests/dashboard_ui.mjs`) across desktop, tablet, and mobile viewports plus keyboard/accessibility checks.

### 12.3 — Persistence, Provenance, Stabilization & Handover (Phases H–I)

- **Manual correction persistence:** Ensure subsequent Planner generation, retry, and resume operations respect existing user-authored content protection and warn/confirm before overwriting manual edits.
- **Render & voice provenance:** Preserve recorded theme, resolution, TTS provider, voice settings, and silent-preview status; detect config mismatches instead of silently switching providers or regenerating unrelated chunks.
- **Human gates:** Editor must never sign off, approve, pass QA, or publish; edited lessons return to the rendered state requiring fresh QA and human approval.
- **Verification & docs:** Full regression suite (`pytest`, `ruff`, `mypy`, `tests/dashboard_ui.mjs`), real render cache-reuse verification, and handover/progress/decisions updates.

## Git & delivery rules

- Every commit must be authored and committed as `Prashant Suryawanshi <prashant1993ds@gmail.com>`.
- Fast-forward to `main` only after review and passing tests; never force-push or use `--no-verify`.
- Do not modify `.github/workflows/`.
