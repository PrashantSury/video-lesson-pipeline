# Research Design: Exam-Aligned Teaching Styles for VLP

Status: Draft protocol (30 December 2026) · Branch: `feat/style-policy-contract`

## 1. Research Questions

1. **RQ1 (Comprehension & Retention):** Does matching a video lesson's delivery policy (`stage_order`, `reveal_mode`, `visual_role`, `thinking_pause_sec`, `speech_rate_offset`) to the target exam group improve immediate understanding and 7-day retention compared to a single generic structure?
2. **RQ2 (Practitioner Alignment):** Which instructional techniques appear consistently across official government resources, peer-reviewed learning science, high-performing teacher YouTube lessons, and classroom teacher practice for each exam group?
3. **RQ3 (Accuracy Preservation):** Can VLP adopt diverse teaching styles while guaranteeing zero drift from official syllabi, textbooks, and answer keys?

## 2. Two-Layer Content-Truth Firewall

Every study artifact and resulting VLP style **must** enforce strict separation:

| Layer | Permitted Sources | Hard Rule |
|---|---|---|
| **Content Truth Layer** (facts, definitions, formulas, examples, answers, marking points) | Official exam notifications, syllabi, Balbharati/NCERT textbooks, SCERT/DIKSHA resources, official past papers & answer keys, board marking schemes | Sole source of truth. Never copy answers, definitions, or questions from YouTube or AI. Unkeyed facts remain `needs_review`. |
| **Delivery / Pedagogy Layer** (pacing, hook, stage sequence, visual rhythm, pause timing, hint ladder, trap framing) | High-completion public teacher YouTube lessons, practicing teacher interviews, peer-reviewed learning science | Analyze **how** concepts are delivered, never copy scripts, wording, or examples verbatim. Cite URL and access date for every reference. |

## 3. Exam Groups & Hypotheses to Test

| Exam group | Exams covered | Primary hypothesis | Comparison style |
|---|---|---|---|
| **Foundation (Classes 4–5)** | MSCE Class 4, JNVST Class 5, AISSEE Class 5 | One idea per lesson with familiar context, clear visual model, worked example, and short thinking pause improves recall. | `whiteboard` vs `quiz` (start here: MSCE Class 4 Place Value) |
| **Scholarship & Talent (Classes 7–10)** | MSCE Class 7, NMMS, MTSE | Prompting a question first and contrasting a tempting wrong option with the right method improves multi-step accuracy. | `exam_coaching` vs `whiteboard` |
| **Board Exams (Class 10)** | SSC, CBSE | Modelling a complete written answer against published step-marking schemes improves exam presentation and score. | `whiteboard` vs `contextual_hybrid` |
| **Olympiad (Class 10)** | IOQM | Longer thinking pause, staged hints, and comparing two solutions build deeper problem-solving habits than rushing to a formula. | `whiteboard` (problem-first) vs `quiz` |
| **Practical (Classes 7–8)** | Drawing Elementary, Drawing Intermediate | Stage-by-stage demonstration plus learner attempt improves composition; slide video alone must pair with human feedback. | `visual_concept` (demo) vs `exam_coaching` |

These remain **hypotheses** until supported by coded evidence and A/B learner results.

## 4. Controlled A/B Pilot Protocol (MSCE Class 4 Maths — Place Value)

1. **Identical Content Truth:** Author **one** verified teacher template (`number_system`, `place_value`, official/verified MCQs and answer key). Keep numbers, definitions, and questions 100% identical across both variants.
2. **Two Delivery Variants:**
   - **Variant A (`whiteboard`):** `reveal_mode="step_by_step"`, `visual_role="diagram_lead"`, `thinking_pause_sec=3.0`, stage order `concept -> examples -> common_mistake -> mcq -> practice -> revision`.
   - **Variant B (`quiz`):** `reveal_mode="prompt_then_reveal"`, `visual_role="minimal_prompt"`, `thinking_pause_sec=6.0`, stage order `concept -> mcq -> examples -> common_mistake -> practice -> revision`.
3. **Evaluation Measures (small comparable groups):**
   - **Pre-test** (baseline score on fresh place-value items)
   - **Immediate post-test** (same-day transfer score on fresh items)
   - **Delayed test** (~7 days later, retention score)
   - **Drop-off / confusion log** (timestamp where learner paused, asked for help, or stopped watching)
4. **Decision Rule:** Treat small-group results as **directional signal only**. Repeat on a second topic before locking a default style for the exam group.

## 5. Paper Structure (Target Output)

1. Abstract & Problem Statement
2. Literature Review & Official Government Frameworks
3. Methodology (two-layer firewall, sampling, coding rubric, inter-rater check)
4. Cross-Exam Findings (what differs in real teacher practice)
5. Pilot A/B Results & Retention Analysis
6. Mapping Validated Patterns to VLP's `DeliveryPolicy`
7. Limitations, Copyright/Ethics & Threats to Validity
8. Appendix (cited URLs + access dates, coded sheets, teacher checklist, anonymized scores)
