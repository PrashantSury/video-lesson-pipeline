# Cross-Exam Mapping, Live-Channel Comparison & Phase 5 Backlog

## 1. Exam-Group Mapping to VLP `DeliveryPolicy`

| Exam Group | Exams | Primary Style | `reveal_mode` | `visual_role` | Pause (s) | Status |
|---|---|---|---|---|---|---|
| **Foundation (4–5)** | MSCE 4, JNVST 5, AISSEE 5 | `whiteboard` (maths) / `storytelling` (lang) / `quiz` (recall) | `step_by_step` / `prompt_then_reveal` | `diagram_lead` / `minimal_prompt` | 3.0–6.0 | `evidence_backed` (NCF ELPS + MSCE 4 + Channel B; learner scores pending) |
| **Scholarship & Talent (7–10)** | MSCE 7, NMMS, MTSE | `exam_coaching` | `prompt_then_reveal` | `comparison_lead` | 4.0 | `evidence_backed` (Channel B live drill structure; profiles partial) |
| **Board Exams (10)** | SSC, CBSE | `whiteboard` / `contextual_hybrid` | `step_by_step` | `diagram_lead` | 3.0–4.0 | `evidence_backed` (Channel A mark-weightage & `n(S)` cues; `answer_frame` needed) |
| **Olympiad (10)** | IOQM | `whiteboard` (problem-first) | `staged_hints` (planned) | `diagram_lead` | ≥ 6.0 | `hypothesis_untested` |
| **Practical (7–8)** | Drawing Elem / Inter | `visual_concept` (demo) | `step_by_step` | `comparison_lead` | 3.0 | `hypothesis_untested` |

## 2. Live YouTube Benchmarks vs. VLP Asynchronous Advantages

| Dimension | Live Benchmark Channels (`@V_Maharashtra_9_10`, `@harishshindelaturkar`) | VLP Pipeline |
|---|---|---|
| Time to first concept/question | **0:54 to 4:09** (hype, app plugs, Zoom setup) | **< 10s** (direct content start) |
| Thinking pauses | Chat prompts / named Zoom calls (no silent timer) | Style-driven silent countdown (`3s` `whiteboard`, `6s` `quiz`) |
| Language accessibility | Hinglish (Channel A) / Bilingual MR+EN (Channel B) | Configurable per series (`mr`, `en`, `hi`; future bilingual MCQ option) |
| Content-truth safety | Relies on individual educator accuracy | Official-key firewall, `MISSING` gate on unverified answers, `G1a` numeric QA |
| Visual precision | Hand-drawn panel / PPT | Deterministic SVG/Pillow diagrams with `fit()`, 0 `overflow`, 0 `missing_glyphs` |

## 3. Prioritized Phase 5 Engineering Backlog

1. **P0 — Official `exam-profile.yaml` for the remaining 9 exams:** `aissee`, `nmms`, `mtse`, `ssc`, `cbse`, `homi-bhabha`, `ioqm`, `drawing-elementary`, `drawing-intermediate` (only `msce-scholarship` `class-4`/`class-7` and `jnvst` `class-5` have them today).
2. **P1 — Fix remaining Phase 3 polish items:** localize English corner pills (`Exam question`, `Recap`) on Marathi slides (**Defect C**), fix `G1a` `+` expression parsing (**Defect E**), add secondary diagrams on `examples`/`common_mistake` (**Defect D**).
3. **P2 — Wire verified `exam`/`class_level` defaults** into `recommend_teaching_style()` (falling back to current subject rules).
4. **P3 — New structural layouts (only after exam profile verification):** `answer_frame` (SSC/CBSE step marking), `problem_first` + `staged_hints` (IOQM/MSCE 7), `predict_observe` (Homi Bhabha), `demo_steps` (Drawing).
