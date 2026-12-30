# YouTube & Classroom Teacher Coding Rubric

Status: Ready for Phase 2 pilot (30 December 2026)

Use this standardized sheet to code **5–10 public teacher YouTube videos** and **3–5 practicing teacher interviews** per exam topic.

> **Firewall reminder:** Code **delivery techniques and structure only**. Never copy scripts, wording, questions, or answers from YouTube. If a video contains a factual error, flag it in `accuracy_audit` and exclude its content completely.

## 1. Per-Video Observation Sheet

Copy one row per video into your research log (keep raw web research notes in the gitignored `sources/.../web-research/` folder):

| Field | Values / Format | Notes |
|---|---|---|
| `ref_id` | `Y1`, `Y2`, ... | Matches research note entry |
| `url` | Full URL | Required for citation |
| `accessed_date` | `YYYY-MM-DD` | Required for citation |
| `exam_and_class` | e.g., `msce-scholarship / class-4` | Target exam |
| `subject_topic` | e.g., `maths / place_value` | Exact topic |
| `medium` | `mr`, `en`, `hi`, `bilingual` | Spoken language |
| `duration_sec` | Integer | Total video length |
| `hook_type` | `question` / `story` / `exam_weight` / `direct_rule` / `none` | First 30 seconds |
| `sec_to_first_concept` | Integer | Pacing speed |
| `sequence_pattern` | `concept_first` / `example_first` / `problem_first` / `story_first` | Core instructional flow |
| `worked_examples_count` | Integer | Fully solved step-by-step items |
| `visual_density` | `1` (text-only) to `5` (rich step diagrams) | Use of charts/diagrams/visuals |
| `trap_contrast_used` | `yes` / `no` | Compares tempting wrong option vs right |
| `thinking_pause_count` | Integer | Explicit "pause & try" moments |
| `avg_pause_sec` | Float / `none` | Actual silence or prompt time |
| `answer_reveal_style` | `option_elim` / `step_marking` / `direct_answer` / `hint_ladder` | How solution is revealed |
| `devanagari_clarity` | `1`–`5` / `N/A` | Legibility of Marathi/Hindi labels |
| `accuracy_audit` | `ok` / `minor_slip` / `wrong_answer` | Checked against official textbook/key |
| `transferable_technique` | 1–2 sentence original summary | **How** they taught it (no copied text) |

## 2. Classroom Teacher Interview Checklist (10 minutes)

Ask 3–5 practicing teachers for the target exam/class:

1. **Opening:** How do you introduce this topic in the first 2 minutes so students immediately connect to it?
2. **Visual anchor:** Which board diagram, chart, or physical object do you *always* draw first?
3. **Sequence:** Do you teach the rule first (`whiteboard`), show examples first (`visual_concept`), or ask a question first (`quiz` / `problem_first`)? Why?
4. **Top 2 mistakes:** What are the most common errors or distractor traps students fall for in the exam?
5. **Pacing & pause:** How long do you wait for students to try a question before giving a hint or the answer?
6. **Checking mastery:** What quick question tells you the student *truly* understood versus memorized?
7. **Medium challenge:** Are there any English/Marathi terms or digit formats (e.g., `४५२७` vs `4527`) that confuse students?

## 3. MSCE Class 4 Place Value — Pilot A/B Score Sheet Template

| Learner ID (anon) | Variant (`whiteboard` / `quiz`) | Pre-test | Immediate Post-test | 7-Day Delayed | Drop-off / Pause Notes | Confusing Step |
|---|---|---:|---:|---:|---|---|
| `L01` | `whiteboard` | /5 | /5 | /5 | | |
| `L02` | `quiz` | /5 | /5 | /5 | | |

*Record anonymized IDs only — no student names, schools, or personal data.*

## 4. Inter-Rater Reliability Check (Optional, Recommended for Paper)

Have a second reviewer independently code **20% of the sampled YouTube videos** using the same table. Report simple agreement % on `sequence_pattern`, `trap_contrast_used`, and `answer_reveal_style`.
