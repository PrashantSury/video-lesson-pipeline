# Lumi Stabilization Status — VLP 2.0 Six-Task Verification

- **Branch:** `fix/lumi-six-task-verification` (from `origin/main` `55abde5`)
- **Scope:** Lumi's half — Items 1 (baseline), 2 (answer-key verification), 3 (syllabus & source verification), 5 (duration planning), and 7 (Task 6 sample 2.2 inventory & gate).
- **Out of scope (Zumi's half):** Items 4 (earlier educational architecture wiring), 6 (complete runtime workflow), and 8 (full documentation & traceability matrix reconciliation).

## 1. Baseline Verification (`55abde5`, 7 commits after `2451905`)
- **Commits inspected:** `9246d7b`, `aaebe44`, `a67dfea`, `c5e47dd`, `95ae9e2`, `f937e95`, `55abde5`.
- **Baseline `ruff check src tests`:** Failed (2 errors: E501 in `src/vlp/dashboard/planner.py:1159`, B007 in `src/vlp/exam_lesson.py:1915`). **Fixed.**
- **Baseline `mypy src/vlp`:** Failed (11 errors: `src/vlp/source_pages.py:98` and `src/vlp/exam_lesson.py`). **Fixed.**
- **Baseline `pytest -q`:** Failed on 2 tests (`test_planner_shows_syllabus_status_sources_and_default_template` and `test_default_template_covers_missing_sources_and_keeps_found_sources`) because they assumed untracked local PDFs existed in `REPO/sources`. **Fixed with deterministic `tmp_path` fixtures.**
- **Baseline `node --test tests/dashboard_six_tasks_ui.mjs`:** Passed (1/1).
- **Baseline `vlp doctor`:** Failed only on local gitignored `config/channel.yaml` (expected in a clean worktree).

## 2. Answer-Key Verification (Fixed)
- **Finding confirmed:** `build_syllabus_concept_lesson` accepted any integer `1 <= ans <= len(options)` without requiring `paper_ref`/`question_ref` or official/human answer verification, and `educational_qa.check_lesson_structure_and_explanations` did not block unverified or mismatched answers.
- **Fix implemented:**
  - Added `_verify_syllabus_mcq_answer` in `src/vlp/exam_lesson.py` wired to `answer_keys.check_slide` when `question_ref` is supplied, or explicit human verification (`answer_verified: True` + `verified_by` or `answer_verification.status == "human_verified"`) with `paper_ref`.
  - Preserves exact printed option order and supports multi-option official answers.
  - Blocks rendering (`render_blocked=True`, `render_block_reason`) and `educational_qa` release (`missing_paper_ref`, `unverified_answer`, `answer_key_mismatch`) whenever verification is missing, key is missing, question ref is mismatched/disputed, or answer contradicts the key.
  - Added negative tests in `tests/test_lumi_stabilization_verification.py`.

## 3. Syllabus & Source Verification (Fixed)
- **Findings confirmed:**
  - `syllabus_source_inventory` marked a missing official syllabus PDF as `status: "FOUND"` when `discovered_from_sources` was true.
  - `OFFICIAL_SYLLABI` had an OCR typo in sub-topic 2.9 (`अपूर्ण` instead of `अर्थपूर्ण`) and minor wording differences in 2.4 and 3.2 vs `pse-std4-marathi-medium-first-language-syllabus.pdf`.
  - Source inventory did not distinguish `available_file`, `candidate_page_match`, and `verified_evidence`, nor `registered_only` vs `verified_local_source`.
  - `class4-scholarship-marathi.yaml` contains duplicate local textbook episodes `lesson-0309`/`lesson-0310` (repeating `lesson-0307`/`lesson-0308`) committed in `55abde5`; left intact per owner's note that he plans to clean the repo, while verifying `deduplicate_episode_entries` and non-regeneration of existing lessons (`force=False -> step: kept`).
- **Fix implemented:**
  - `syllabus.py` distinguishes `verification_status: "registered_only"` vs `"verified_local_source"` based on actual local files in `sources/.../syllabus/`.
  - Reconciled sub-topics 2.4 (`शब्दसमूहाबद्दल एक शब्द`), 2.9 (`अक्षर जुळवून अर्थपूर्ण शब्द तयार करणे`), and 3.2 (`शब्दकोशाप्रमाणे शब्दांचा क्रम लावणे`) in `src/vlp/syllabus.py` and `content/series/class4-scholarship-marathi.yaml`.
  - `syllabus_source_inventory` never marks a missing official PDF as `FOUND` and tags every source with `evidence_level` (`missing`, `registered_only`, `available_file`, `candidate_page_match`, `verified_evidence`).
  - Preserved existing `source_pages.py`, `textbook.py`, and `source_catalog.py` architecture.

## 5. Duration Planning (Fixed)
- **Findings confirmed:**
  - `syllabus.py` fabricated per-subtopic weights (`unit_weight / len(subtopics)`) even though the official syllabus provides only unit weights (24%, 40%, 32%, 4%).
  - `duration_budget_for_syllabus_weight` ignored `subtopic_weight_pct`, concept complexity, and teaching depth.
- **Fix implemented:**
  - Removed fabricated per-subtopic weights in `src/vlp/syllabus.py` (`weight: None`, `weight_source: "unit_only"`) and `content/series/class4-scholarship-marathi.yaml`.
  - Enhanced `duration_budget_for_syllabus_weight` in `src/vlp/depth_profiles.py` to use verified `subtopic_weight_pct` when present, `concept_complexity` (`low`/`medium`/`high`), and `depth_profile` while keeping `no_padding=True` and `allow_short_without_padding=True`.
  - Actual sample video duration cannot be measured yet because Task 6 rendering is blocked on missing teacher explanations.

## 7. Task 6 Sample — विरुद्धार्थी शब्द (Objective 2.2)
Verified against local files on box (read-only inspection of `/workspace/vlp-six-tasks/sources/`):
- **Official syllabus:** `sources/msce-scholarship/class-4/paper-1/marathi/syllabus/pse-std4-marathi-medium-first-language-syllabus.pdf`, **page 1** (Unit 2 शब्दसंपत्तीवरील प्रभुत्व 40%, sub-topic 2.2 विरूध्दार्थी शब्द) — *verified local file*.
- **Textbook:** `sources/boards/balbharati/class-4/marathi/marathi/401060001.pdf`, **candidate pages 16, 21, 27, 32, 38, 67, 90** (exercise sections "खेळू या शब्दांशी — विरुद्धार्थी शब्द लिहा") — *candidate page matches*.
- **Previous paper:** `sources/msce-scholarship/class-4/paper-1/marathi/previous-papers/0101_4th_MarathiI-P-1_26_A.pdf`, **page 3, Q8** ("पुढीलपैकी विरूद्ध अर्थाच्या शब्दांची योग्य जोडीचा पर्याय निवडा.") — *candidate page match, printed options: (1) करूण्य–ममत्व, (2) नियंत्रण–संयम, (3) विलंब–घाई, (4) भान–लक्ष*.
- **Official answer key:** `sources/msce-scholarship/class-4/paper-1/marathi/answer-keys/2026-A.json`, **Q8 = option 3** (MSCE PSE Class 4 April 2026 Set A Final Answer Key) — *verified official key*.
- **Missing prerequisites (blocking render):**
  1. `teacher-template` (`templates/st-2-2.syllabus-lesson.json`) — `MISSING` (required teacher-written `concept.explanation`, `examples.items`, `examples.explanation`, `common_mistake.explanation`, and MCQ `method`, `why_right`, `why_wrong` for options 1, 2, 4).
  2. `practice-papers` — `MISSING`.
  3. `notes` — `MISSING`.
- **Gate status:** Stopped before rendering. No AI-generated explanations written.
