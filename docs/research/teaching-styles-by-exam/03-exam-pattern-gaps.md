# Exam Pattern & Engine Capability Gap Audit

Status: Repo snapshot audit (30 December 2026) · Branch: `feat/style-policy-contract`

## 1. Configured Exams vs. Verified Exam Profiles

The repo has **11 exam directories** under `sources/` (excluding `boards`, `inbox`, `subjects`, `_teaching_bank`), each with an `exam.yaml`, but only **3 class-level `exam-profile.yaml` files** exist today:

| Exam folder | `exam.yaml` | `exam-profile.yaml` | Status for Style Automation |
|---|---|---|---|
| `msce-scholarship` | Yes | `class-4`, `class-7` | Partial profiles exist — **ready for Class 4 pilot first** |
| `jnvst` | Yes | `class-5` | Partial profile exists — good second pilot |
| `aissee` | Yes | Missing | Needs official pattern verification before style defaults |
| `nmms` | Yes | Missing | Needs official pattern verification |
| `mtse` | Yes | Missing | Needs official pattern verification |
| `ssc` | Yes | Missing | Needs official marking-scheme verification |
| `cbse` | Yes | Missing | Needs official marking-scheme verification |
| `homi-bhabha` | Yes | Missing | Needs official pattern verification |
| `ioqm` | Yes | Missing | Needs official pattern verification |
| `drawing-elementary` | Yes | Missing | Needs official grading rubric & demonstration workflow |
| `drawing-intermediate` | Yes | Missing | Needs official grading rubric & demonstration workflow |

> Verify every missing exam's current official pattern from its exam authority before converting any row from hypothesis to repo default.

## 2. Teaching-Style Engine Readiness

Before Wave 2 merges, `teaching_style` is consumed mainly by `exam_lesson.py`, `dashboard/`, and `ai_enhancer.py`. Downstream engines need the shared `DeliveryPolicy` contract (introduced in `src/vlp/lessons/teaching_styles.py` on `feat/style-policy-contract`):

| Engine / Module | Wave 0 Status | Target Owner | Needed Capability |
|---|---|---|---|
| `src/vlp/lessons/teaching_styles.py` | **Done (`ec6820d`)** | Agent 1 (this branch) | `DeliveryPolicy` + optional `exam`/`class_level` inputs |
| `src/vlp/lessons/exam_lesson.py` | Pending | Agent 2 (`feat/style-lesson-and-qa`) | Forward `exam`/`class_level`; stamp `delivery_policy` onto lesson & slides |
| `src/vlp/qa/educational_qa.py` | Pending | Agent 2 (`feat/style-lesson-and-qa`) | Non-blocking `"review"` checks for `required_qa_checks` |
| `src/vlp/visuals/visual_asset_router.py` | Pending | Agent 3 (`feat/style-visuals-and-audio`) | Respect `visual_role` & `reveal_mode` (keep teacher overrides + `number_system` auto-diagrams) |
| `src/vlp/audio/` | Pending | Agent 3 (`feat/style-visuals-and-audio`) | Deterministic `resolve_delivery_pacing()` helper for `thinking_pause_sec` & `speech_rate_offset` |
| `src/vlp/render/v2_layouts.py` | Pilot ready (`place_value` 6-digit + `fit()` done in `16e8183`) | Expansion wave (post-pilot) | New structural layouts only after evidence validates them: `answer_frame`, `hint_ladder`, `predict_observe_split`, `demo_sequence` |

## 3. Structural Lesson Patterns Not Yet in Repo

The 6 existing styles cover `concept`, `examples`, `common_mistake`, `mcq`, `practice`, and `revision`. Four patterns referenced in the hypothesis doc are **deferred until validated by Phase 2–3 research**:

1. **`problem_first`** (Scholarship Classes 7–10, IOQM) — rich prompt before rule.
2. **`staged_hints`** (IOQM) — multi-level reveal ladder with extended pauses.
3. **`answer_frame`** (SSC, CBSE Class 10) — written-answer modelling tied to official step marking.
4. **`demo_steps`** (Drawing Elementary & Intermediate) — stroke/stage demonstration paired with human feedback.

## 4. Recommended Sequence

1. Merge Agents 2 & 3 into `feat/style-policy-integration` and run full `ruff`, `mypy`, `pytest`.
2. Render and visually compare MSCE Class 4 Place Value (`whiteboard` vs `quiz`) using identical content truth.
3. Execute Phase 2 YouTube/teacher coding rubric + Phase 3 small-group A/B test.
4. Only then lock defaults for MSCE Class 4 and expand to the next exam group.
