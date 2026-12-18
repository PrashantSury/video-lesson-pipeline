# Sprint 9 — Exam-Prep Lesson JSON and Video Generation

Date: 2026-12-18  
Branch: `sprint-9-exam-prep-video-generation` (from `main` at `200e830`)

## 1. Previous video-generation flow

Before Sprint 9, textbook-backed lessons used Sprint 7's reading-template pipeline:

```text
Textbook PDF
  -> textbook_lesson.build_template() (templates/<ep>.json)
  -> TemplateProvider -> Lesson JSON (v1 reading/vocabulary slides)
  -> Render -> QA -> Review -> Approval
```

This flow did not select versioned exam or subject profiles, did not enforce the Sprint 8.3 `build_outline()` / `validate_outline()` quality gate, and relied on reading-template records rather than exam-prep outlines with `how_its_asked`, `poem_notes`, `practice_mcqs`, `quick_revision`, structured quality gates, or provenance-preserving Lesson JSON.

## 2. New exam-prep generation flow

```text
Textbook PDF + Canonical Contents Title
  -> exam_lesson.resolve_profiles() (exam-profile.yaml + subjects/<subject>.yaml)
  -> exam_outline.build_outline() + exam_outline.validate_outline()
  -> Quality Gate Enforcement (READY / READY WITH WARNINGS pass; NEEDS REVIEW / INSUFFICIENT SOURCE CONTENT park)
  -> Automatic Lesson JSON (schema_version: 2, generated_by: exam_prep)
  -> Slide Composition & 4-Phase MCQ Timing -> Edge TTS Narration -> FFmpeg Render -> QA & Contact Sheet
  -> Existing Human Review, Signoff, Approval & Publishing Safeguards (unchanged)
```

## 3. Integration points and files changed

| Component | File | Purpose |
|---|---|---|
| Core outline-to-lesson converter | [src/vlp/exam_lesson.py](../../src/vlp/exam_lesson.py) | Automatic profile resolution, canonical contents-title matching, quality-gate enforcement, `schema_version: 2` Lesson JSON generation, deterministic `input_digest` / `fast_input_digest`, honest duration summaries, Planner row inspection, atomic writes, and approved/user-authored lesson protection |
| Lesson schema & MCQ validation | [src/vlp/lesson.py](../../src/vlp/lesson.py) | Support `schema_version` `1` and `2`, non-rendered metadata key filtering, `accepted_answers()` for single/multiple-answer MCQs, strict 4-phase MCQ timer ordering (`@q`/`@o*` -> `timer` -> `@ans`/`@why`), official `question_ref` enforcement for multi-answer MCQs |
| Answer keys & hybrid checks | [src/vlp/answer_keys.py](../../src/vlp/answer_keys.py), [src/vlp/script/hybrid.py](../../src/vlp/script/hybrid.py) | Single and multi-answer (`list[int]`) validation against official keys |
| Rendering, chapters, review, QA | [src/vlp/render/layouts.py](../../src/vlp/render/layouts.py), [src/vlp/publish.py](../../src/vlp/publish.py), [src/vlp/review.py](../../src/vlp/review.py), [src/vlp/qa.py](../../src/vlp/qa.py) | Highlight all accepted options on reveal, 10s chapter spacing for `exam_prep`, multi-answer script markdown, `exam_prep_script` review item, preserve outline warnings and justified short-duration status in `qa.json` `_warnings` without padding |
| Pipeline & orchestrator | [src/vlp/pipeline.py](../../src/vlp/pipeline.py), [src/vlp/orchestrator/graph.py](../../src/vlp/orchestrator/graph.py), [src/vlp/orchestrator/recovery.py](../../src/vlp/orchestrator/recovery.py), [src/vlp/orchestrator/repairs.py](../../src/vlp/orchestrator/repairs.py) | Route `exam_prep` scripting, detect source/profile changes in `reconcile()`, park profile/quality blocks cleanly, ignore stale Sprint 7 `templates/<ep>.json` during exam-prep builds |
| Dashboard & Planner | [src/vlp/dashboard/generation_worker.py](../../src/vlp/dashboard/generation_worker.py), [src/vlp/dashboard/planner.py](../../src/vlp/dashboard/planner.py), [src/vlp/dashboard/reasons.py](../../src/vlp/dashboard/reasons.py), [src/vlp/dashboard/inputs.py](../../src/vlp/dashboard/inputs.py), [src/vlp/textbook_lesson.py](../../src/vlp/textbook_lesson.py) | Connect **Make videos** (`provider="textbook"`) to `exam_lesson.build_exam_lesson()`, expose exam profile, quality status, warnings, slide/MCQ counts, and estimated vs actual duration on Planner rows, isolate bulk failures |
| Planner UI | [src/vlp/dashboard/static/js/planner.js](../../src/vlp/dashboard/static/js/planner.js), [src/vlp/dashboard/static/css/base.css](../../src/vlp/dashboard/static/css/base.css) | Render plain-English stage messages, exam profile badge, quality note, counts, and duration metadata on each Planner row in the ChaiCode theme |
| Tests & Docs | [tests/test_exam_lesson.py](../../tests/test_exam_lesson.py), [tests/test_textbook_lesson.py](../../tests/test_textbook_lesson.py), [docs/autopilot/TEMPLATES.md](TEMPLATES.md) | Unit, timeline, compositor, QA, Planner, and lifecycle tests; documented v1 and v2 formats |

## 4. New Lesson JSON format (`schema_version: 2`)

- Top-level `schema_version: 2` alongside `id`, `slug`, `title`, `language`, `theme`, `header`, `labels`, `slides`, `thumb`, `youtube`, `meta`.
- Per-slide separation of renderer-compatible short `"id"` (`[a-z0-9][a-z0-9_-]{0,39}`) and full Sprint 8.3 `"content_id"`, `"outline_slide_id"`, `"section_id"`, `"section_title"`, `"narration_kind"`, `"narration_is_explanation"`, `"estimated_seconds"`, `"provenance"`, and optional `"derived_from"`, `"sources"`, `"thinking_seconds"`.
- Full metadata in `meta`: `generated_by: "exam_prep"`, `lesson_origin: "auto_exam_prep"`, `exam_profile_id`, `exam_profile_version`, `subject_profile_id`, `learning_objectives`, `sections`, `quality_gate` (structured status, status_code, usable, warnings, categories), `coverage`, `source` (document ID, relative path, PDF & extracted-text checksums), `stats`, `input_digest`, and `fast_input_digest`.

## 5. Legacy JSON compatibility

- `LESSON_SCHEMA_VERSIONS = {1, 2}` accepts legacy v1 JSONs (both explicit `schema_version: 1` and omitted `schema_version`) unchanged and rejects unsupported schema versions (`unsupported lesson schema version`).
- `classify_lesson_origin()` separates `user_authored`, `auto_legacy_template`, and `auto_exam_prep` so manual/agent-authored lessons and `approved`/`uploaded`/`imported` episodes are never silently overwritten.

## 6. Quality-gate behavior

- Calls `validate_outline(outline)` and reads its structured result (`status_code`, `usable`, `errors`, `warnings`, `error_categories`, `warning_categories`).
- **Ready** & **Ready with warnings** (`usable=True`): generate Lesson JSON and preserve non-blocking warnings in `meta.quality_gate.warnings`, `review.md`, `qa.json`, and Planner rows.
- **Needs review** (`OUTLINE_NEEDS_REVIEW`) & **Insufficient source content** (`INSUFFICIENT_SOURCE_CONTENT`, e.g., empty or page-number-only `"12"` chapter): block lesson creation and rendering cleanly, surface plain-English status on the Planner row, and allow unrelated lessons in bulk jobs to continue (`status="partial"`).

## 7. MCQ timing sequence

1. **Question** (`@q`): Displays and narrates prompt without revealing options' correctness.
2. **Options** (`@o1..@oN`): Displays and narrates all options in printed order with no highlight on the correct option.
3. **Thinking time** (`{"timer": 6}` default): Countdown timer starts after option narration finishes; `_question()` variant remains neutral (`v == 0`).
4. **Answer reveal** (`@ans` + optional source-backed `@why`): Highlights single (`int`) or verified multiple (`list[int]` with `question_ref`) accepted options (`v == 2`), narrates the answer(s), and checks captions/script order so answers never leak prematurely.

## 8. Natural-duration rules

- Targets natural pedagogical pacing without artificial duration padding, duplicate points, stretched pauses, or invented questions.
- **Estimated vs actual:** Pre-render estimated seconds come from `say` word pacing + pauses + timers; post-render actual seconds are read from `qa.json` (`duration_*`) and refreshed cleanly in `inspect_lesson_row()`.
- **Short lessons (`< 180s`):** Allowed to remain short when `quality_gate.usable` is `True`; records an honest plain-English explanation (e.g., prayer/poem with no verified MCQs or word list) preserved in `qa.json` `_warnings` and displayed on the Planner.
- **Long lessons (`> 420s`):** Emit an actionable warning without truncating educational slides.

## 9. Planner behavior

- Selecting textbook chapters and clicking **Make videos** invokes `GenerationWorker` -> `exam_lesson.build_exam_lesson()`, followed by the standard orchestrator `validate -> review -> render -> qa -> preview` flow stopping at `"Needs approval"` / `"Ready for review"`.
- Missing/unsupported exam profiles (`PROFILE_MISSING` / `PROFILE_UNSUPPORTED`) park the affected episode without fallback to another exam or defaulting unsupported subjects to Marathi.
- Unchanged inputs reuse existing valid artifacts (`step: "kept"`). Source PDF or profile edits trigger safe atomic regeneration with backup (`previous-lesson.json`) unless user-authored or approved/uploaded.

## 10. Real textbook video validation

Tested against `sources/boards/balbharati/class-4/marathi/marathi/401060001.pdf` for `class4-scholarship-marathi` in an isolated run directory (`output/sprint9-real-acceptance/`, gitignored) using live Edge TTS, FFmpeg rendering, and `qa.gate()`:

| Episode | Topic | Exam Profile | Quality Status | Slides (Outline -> Rendered) | MCQs | Est. Duration | Actual Duration (`qa.json`) | QA Result |
|---|---|---|---|---|---|---|---|---|
| `lesson-0101` | हीच अमुची प्रार्थना (प्रार्थना) | MSCE प्राथमिक शिष्यवृत्ती परीक्षा (PSE), इयत्ता 4 थी | Ready with warnings | 11 -> 11 (`4/4` stanzas, max 22 words) | 0 | 80.9s (1m 21s) | 55.7s (56s) | PASS (`_pass: true`; short duration justified honestly) |
| `lesson-0201` | सरावन मईन्यात (कविता) | MSCE प्राथमिक शिष्यवृत्ती परीक्षा (PSE), इयत्ता 4 थी | Ready with warnings | 23 -> 24 (`21/21` vocab in 7 slides, 1 recap split to stay <= 25 words; max 22 words) | 6 | 261.0s (4m 21s) | 211.8s (3m 32s) | PASS (`_pass: true`) |
| `lesson-0301` | कौतुकाची थाप | MSCE प्राथमिक शिष्यवृत्ती परीक्षा (PSE), इयत्ता 4 थी | Ready with warnings | 18 -> 18 (`6/6` vocab in 2 slides, rescue markers `वाचव`/`सुटका` represented; max 25 words) | 6 | 236.7s (3m 57s) | 204.5s (3m 24s) | PASS (`_pass: true`) |

Visual inspection of `contact-sheet.png` across all three episodes confirmed clean Marathi Devanagari rendering, zero clipped text (`glyphs_all_covered: pass`, `no_text_overflow: pass`), unhighlighted countdown thinking frames followed by green checkmark answer-reveal frames, and live `/api/planner` HTTP 200 payload serving all row fields. No videos were approved or published.

## 11. Regression-test evidence

- `ruff check src tests`: `All checks passed!`
- `mypy src/vlp`: `Success: no issues found in 91 source files`
- `node --check src/vlp/dashboard/static/js/planner.js`: passed cleanly
- Full `pytest` suite (`$env:PYTHONPATH="src"; python -m pytest -q --basetemp=output/pytest-final -p no:cacheprovider`, outside Windows sandbox due to `os.link` permission in sandbox): **`1134 passed, 0 failed, 14 skipped`** (skips due to missing optional environment tools/packages: `tesseract`, Pillow `raqm`, Windows symlink privilege, `langgraph.checkpoint.sqlite`).
- Focused Sprint 9 regression tests (`tests/test_exam_lesson.py`): `10 passed`.
- Existing `.github/workflows/`: unchanged (`git status -s .github` empty).

## 12. Known limitations

- **Browser screenshots:** Chrome remote debugging (`chrome://inspect/#remote-debugging` / `DevToolsActivePort`) was unavailable on this Windows host, and `playwright` is not installed; the live HTTP `/api/planner` response, `planner.js` syntax, and dashboard unit tests were verified, while live Chrome Planner screenshots could not be captured.
- **Optional dependencies:** `langgraph` and `tesseract` (`mar`) are not installed in this Python environment, so `autopilot` workflow runs rely on the direct orchestrator loop (`reconcile`/`perform`) and PDF text-layer extraction (which works cleanly on `401060001.pdf`).
- **Official past keys:** MSCE April 2026 Paper-1 `2026-A` Q2, Q8, Q18, Q20 still lack local verified answer-key matches and remain excluded with explicit warnings.
- **Extraction language scope:** Automatic textbook chapter extraction remains Marathi (`mr`) only until later sprints extend extraction for other subjects/languages.

## 13. Sprint 10 prerequisites

All slide records emitted by `exam_lesson` preserve `id` (renderer-compatible), `content_id` (Sprint 8.3 stable hash), `outline_slide_id`, `section_id`, and `provenance` (`document_id`, `source_path`, `checksum`, `content_checksum`, `pdf_page`, `printed_page`, `paragraph`/`stanza`, `exact_anchor`, `location_precision`, `verification_status`, `derived_from`) so Sprint 10 can attach user-cropped textbook visuals deterministically to exact slides.
