# Sprint 9.1 — Fixed-Scope Integration Corrections

Date: 2026-12-18  
Baseline commit: `d1eea94` (`Sprint 9: add regression tests, real acceptance verification, and docs`)  
Branch: `sprint-9.1-integration-corrections`

---

## 1. Three Independently Reported Defects

Following independent review of the Sprint 9 integration (`d1eea94`), three fixed-scope defects were identified and reproduced:

1. **Defect 1 (Critical) — Stable slide content identifiers lost in `exam_lesson._convert_item()`:**
   `sl["content_id"] = item.id` copied `item.id` (which is a sequential positional string such as `lesson-key-points-01`) instead of Sprint 8.3's deterministic content hash (`item.slide_id` / `item.extra["content_id"]`). Inserting or reordering unrelated slides changed `content_id` on untouched educational content, breaking future Sprint 10 crop-to-slide stability. Split slides also lacked deterministic non-global child identities and parent linkage.
2. **Defect 2 (Critical) — Incomplete regeneration and artifact invalidation fingerprints:**
   - `compute_fast_digest()`, `compute_input_digest()`, and `needs_regeneration()` excluded official answer-key inputs, `labels`, `speech_rules`, `translit`, and `thinking_seconds`, leaving generated lessons stale when answer keys were added, edited, or removed or when thinking time changed.
   - `outline_to_lesson()` hardcoded `"theme": series.style()["theme"]` inside generated Lesson JSON and `reconcile()` did not compare `hashes.get("render")` against `Pipeline._plan(name)["key"]`, preventing clean visual-theme and voice-config render invalidation without unnecessarily rewriting Lesson JSON.
   - `perform(stage="script")` in `src/vlp/orchestrator/graph.py` could fall back past missing textbook sources to legacy templates even for exam-prep target series.
3. **Defect 3 (High) — QA short-duration check driven by pre-render estimates instead of measured duration:**
   `qa.gate()` previously relied on `meta.stats.duration_short_justified` (pre-computed from `estimated_seconds < 180`). A valid complete lesson whose pre-render estimate was `>= 180s` (`195s`) but measured `170s` failed `duration_180_420s`, whereas an incomplete lesson with an estimate `< 180s` missing narration or MCQ answer reveal could falsely pass `duration_180_420s`. Planner and `qa.json` duration explanations could also diverge.

---

## 2. Root Cause of Each Defect

| Defect | Module(s) | Root Cause |
|---|---|---|
| Defect 1 | `src/vlp/exam_lesson.py`, `src/vlp/lesson.py` | `_convert_item()` assigned positional `item.id` to `sl["content_id"]` instead of authoritative `item.slide_id`; split revision slides shared no `parent_content_id` / local deterministic child ID; `validate()` and `outline_to_lesson()` did not reject duplicate `content_id` values. |
| Defect 2 | `src/vlp/exam_lesson.py`, `src/vlp/orchestrator/graph.py`, `src/vlp/orchestrator/repairs.py`, `src/vlp/dashboard/inputs.py` | Fingerprints omitted exam-scoped answer-key digests and style/timing keys; generated JSON froze `"theme"` statically; `reconcile()` skipped checking `hashes["render"] != plan["key"]`; `inputs()` omitted answer keys; `perform("script")` checked generic fallback before `is_exam_prep_target()`. |
| Defect 3 | `src/vlp/qa.py`, `src/vlp/exam_lesson.py` | `qa.gate()` read `stats["duration_short_justified"]` instead of verifying measured `dur < q["duration_min"]` paired with post-render educational/media completeness (`Speech`, `@q`/options/`timer`/`@ans`, untruncated `timeline.json` and `chunks/manifest.json`), and did not recompute the shared plain-English note from measured `dur`. |

---

## 3. Regression Tests Demonstrating Baseline Failures

`tests/test_sprint9_1_fixes.py` was authored before implementing any fix and run against baseline commit `d1eea94` (`9 failed, 0 passed`):

| Test | Baseline (`d1eea94`) Failure |
|---|---|
| `test_defect1_stable_content_id_survives_unrelated_insertion_and_reorder` | Returned positional `'lesson-01-key-points-02'` instead of `'lesson-01:key_points:f4574529f492'` (`assert ':' in slides_a[1]['content_id']` failed). |
| `test_defect1_split_revision_slides_have_deterministic_child_and_parent_ids` | Split slides lacked `parent_content_id` and deterministic local child IDs; shifted with unrelated prefix items. |
| `test_defect1_duplicate_content_id_rejected` | Duplicate `content_id` values passed conversion and validation without error. |
| `test_defect2_answer_keys_invalidate_only_relevant_lessons` | `needs_regeneration()` returned `False` after adding/editing/removing an official answer key in `sources/msce-scholarship/class-4/.../answer-keys/`. |
| `test_defect2_theme_voice_and_thinking_time_artifact_invalidation` | Visual theme change left stale `chai_hybrid` inside Lesson JSON (`plan_theme['theme'] == 'chai_hybrid'`) and `reconcile()` returned `done` instead of `render`. |
| `test_defect2_no_stale_legacy_template_fallback_when_source_missing` | Missing PDF raised/fell through differently without explicit `TEXTBOOK_MISSING` guard via `is_exam_prep_target()`. |
| `test_defect3_measured_duration_decides_short_qa_regardless_of_estimate` | Scenario B (est `195.0s`, actual `170.0s`) failed QA (`_pass == False`, `duration_180_420s.pass == False`). |
| `test_defect3_incomplete_or_defective_short_video_cannot_use_short_exception` | Video missing narration on slide 2 with est `150.0s` / actual `170.0s` falsely passed `duration_180_420s` (`_pass == True`). |
| `test_defect3_planner_and_qa_duration_explanation_consistent` | `qa.json` failed Scenario B while Planner reported stale pre-render `estimated_seconds` note (`195s`). |

---

## 4. Corrected Implementation

1. **Defect 1 (`src/vlp/exam_lesson.py`, `src/vlp/lesson.py`, `docs/autopilot/TEMPLATES.md`):**
   - Preserved `parent_cid = str(item.slide_id or extra.get("content_id") or "").strip() or str(item.id)` and `sl["outline_slide_id"] = str(item.id)`.
   - Retained `sl["id"]` as a short `SLIDE_ID`-compatible renderer identifier (`<= 40` chars).
   - For multi-slide split items (`quick_revision`), assigned `sl["parent_content_id"] = parent_cid` and deterministic content-hashed local child identity `f"{parent_cid}:part-{offset + 1:02d}-{child_digest}"` independent of global slide count.
   - Enforced uniqueness of `content_id` in both `outline_to_lesson()` (raising `TextbookLessonError`) and `lesson.validate()`.
2. **Defect 2 (`src/vlp/exam_lesson.py`, `src/vlp/orchestrator/graph.py`, `src/vlp/orchestrator/repairs.py`, `src/vlp/dashboard/inputs.py`):**
   - Added `_answer_keys_fingerprint(profile, sources_root)` hashing sorted relative paths and SHA-256 contents of exam/class/paper/subject-relevant `answer-keys/*.json` files (excluding unrelated classes/exams).
   - Included `answer_keys`, `labels`, `speech_rules`, `translit`, and `thinking_seconds` in `compute_fast_digest()` and `compute_input_digest()`.
   - Omitted hardcoded `"theme"` from generated exam-prep JSON so `Pipeline.theme()` dynamically resolves `series -> style -> chai_hybrid`; added `hashes.get("render") != pipe._plan(name)["key"]` check in `reconcile()` so theme, voice, pause, and TTS changes trigger re-render without unnecessary Lesson JSON regeneration.
   - Included relevant answer-key inputs in `repairs.inputs()` and `dashboard.inputs.inputs_changed_at()`.
   - Added `is_exam_prep_target()` gating `perform(stage="script")` so missing textbook sources fail explicitly (`TEXTBOOK_MISSING`) rather than falling back to stale Sprint 7 templates.
3. **Defect 3 (`src/vlp/qa.py`, `src/vlp/exam_lesson.py`):**
   - Added `_exam_prep_completeness()` in `src/vlp/qa.py` validating post-render educational completeness: usable `quality_gate`, non-empty `meaningful_content`, presence of slides, `Speech` commands in every slide, complete MCQ sequence (`@q`, options, positive `timer` before `@ans`), minimum rendered floor (`>= max(10.0, len(slides) * 1.5)`), and consistency against `work/timeline.json` and `chunks/manifest.json` when present.
   - Evaluated `short_justified = bool(is_exam_prep and dur < q["duration_min"] and exam_complete)` from measured `dur`, never from pre-render `estimated_seconds`.
   - Extracted shared `measured_duration_note()` used by both `qa.gate()` (`_warnings` `duration_note` and `_info.actual_seconds` / `estimated_seconds`) and `exam_lesson.inspect_lesson_row()` so `qa.json` and Planner stay consistent while preserving legacy non-`exam_prep` QA behavior unchanged.

---

## 5. Passing Regression Results

After all code changes and `TEMPLATES.md` schema reconciliation:

- `tests/test_sprint9_1_fixes.py`: **9 passed, 0 failed** (`......... [100%]`).
- Full `pytest` suite (`PYTHONPATH=src python -m pytest -q -o addopts="-rs -q" --basetemp=output/pytest-s91-full -p no:cacheprovider` outside sandbox on Windows): **1,143 passed, 0 failed, 14 skipped** (environment skips: missing `tesseract`, missing Pillow `raqm`, Windows symlink privilege x4, missing optional `langgraph` x7, missing `google_auth_oauthlib`).
- `ruff check src tests`: `All checks passed!`.
- `mypy src/vlp`: `Success: no issues found in 91 source files`.
- `node --check src/vlp/dashboard/static/js/planner.js`: passed cleanly.
- `.github/workflows/`: zero changes (`git diff --stat .github` empty).

---

## 6. Actual Textbook Verification

Re-verified against `sources/boards/balbharati/class-4/marathi/marathi/401060001.pdf` (`class4-scholarship-marathi`) in isolated `output/sprint9-real-acceptance/` using live Edge TTS and FFmpeg:

| Lesson | Profile | Quality Gate | Slides | MCQs | Vocab Rows | Est (s) | Actual (s) | QA `_pass` | Planner / QA Duration Note |
|---|---|---|---:|---:|---:|---:|---:|:---:|---|
| `lesson-0101` (`हीच अमुची प्रार्थना`) | `msce-scholarship-class-4` v1 | `ready_with_warnings` | 11 | 0 | 0 | 80.89 | 55.7 | `true` | `56 sec — This poem/prayer has no verified practice questions or word list in the textbook. Nothing was added just to increase the length.` |
| `lesson-0201` (`सरावन मईन्यात`) | `msce-scholarship-class-4` v1 | `ready_with_warnings` | 24 | 6 | 21 (7 slides) | 261.03 | 211.8 | `true` | `3 min 32 sec — Natural lesson duration within the 3–7 minute range.` |
| `lesson-0301` (`कौतुकाची थाप`) | `msce-scholarship-class-4` v1 | `ready_with_warnings` | 18 | 6 | 6 (2 slides) | 236.71 | 204.5 | `true` | `3 min 24 sec — Natural lesson duration within the 3–7 minute range.` |

Additional real-lesson checks:

- All slide `content_id` values are unique stable hashes; split recap slides in `lesson-0201` (`s22-recap`, `s23-recap`) share `parent_content_id: lesson-0201:quick_revision:c494166e0814` and `outline_slide_id: lesson-0201-quick-revision-01` with deterministic local child hashes (`:part-01-093f4b88`, `:part-02-d3ac4665`).
- `lesson-0301` includes rescue-event content on `s05-kp` (`मुलांनी वासराला अगदी वेळेत संकटातून बाहेर काढले आणि त्याचा जीव वाचवला.`) and `s17-recap`.
- Visual inspection of `lesson-0201/contact-sheet.png` and `lesson-0301/contact-sheet.png` confirmed clean Devanagari rendering, visible thinking-time countdown prior to reveal, green highlight + answer text only on `@ans`, and zero overlapping or clipped labels.
- Second call to `build_exam_lesson()` on all three lessons returned `"kept"` (no unnecessary regeneration).

---

## 7. Browser Acceptance Results

- **HTTP Planner UI & API verified:** Started live `create_server()` on loopback HTTP against `output/sprint9-real-acceptance`: `GET /ui/?series=class4-scholarship-marathi#planner` returned HTTP 200 with ChaiCode theme CSS intact, and `GET /api/planner?series=class4-scholarship-marathi` returned `exam_profile`, `quality_status`, `slide_count`, `mcq_count`, `actual_seconds`, `estimated_seconds`, and `duration_note` matching `qa.json` verbatim across all three lessons.
- **Limitation:** Interactive Chrome DevTools driving of `"Make videos"` could not be executed because Chrome remote debugging (`DevToolsActivePort`) and `playwright` were not active/installed on this host. Planner client JS passed `node --check` and full `tests/test_dashboard*.py` regression coverage.

---

## 8. Remaining Limitations

- Live Chrome DevTools browser screenshots/click-through of the running UI remain uncaptured on this host (`DevToolsActivePort` inactive), although HTTP endpoints, ChaiCode templates, JS syntax, and dashboard test suites are verified.
- Windows host test environment lacks `tesseract`, Pillow `raqm`, symlink elevation, optional `langgraph`, and `google_auth_oauthlib` (14 environment skips, zero failures).
- Automatic crop-to-slide image placement remains unimplemented (deferred to Sprint 10).

---

## 9. Sprint 10 Readiness Assessment

**GO** (pending explicit user review and merge approval for `sprint-9.1-integration-corrections`).  
All three fixed-scope defects (stable content IDs + split child/parent linkage, complete regeneration & render-plan fingerprints, and measured-duration completeness QA + consistent Planner notes) are resolved, covered by regression tests, verified on all three Balbharati Class 4 Marathi lessons, and strictly scoped without touching `.github/workflows/` or starting Sprint 10 work.
