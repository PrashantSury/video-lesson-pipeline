# Literature & Official Government Frameworks

Status: Initial framework map (30 December 2026) · Fill exact URLs and access dates during Phase 2 research collection.

## 1. Tier 1 — Official Government & Board Sources (Content + Official Pedagogy)

Use these as the **primary baseline** for both factual correctness and officially recommended teaching methods:

| Source / Body | Relevant Exams | What to Extract | Citation Status |
|---|---|---|---|
| **SCERT Maharashtra / Balbharati** textbooks & teacher handbooks | MSCE Class 4 & 7, SSC Class 10 | Official terminology, Marathi medium phrasing, step order, prescribed diagrams, worked-example conventions | To cite URL + access date in web research notes |
| **MSCE Pune** official scholarship syllabus & past papers / answer keys | MSCE Class 4 & 7 | Unit weightage, question formats, official answer keys, time limits | Local repo metadata present; verify latest notification |
| **NCERT** textbooks, exemplar problems, & **NCF-FS / NCF-SE 2023** | CBSE, JNVST, AISSEE, NMMS, Homi Bhabha | Stage-appropriate pedagogy (Concrete–Pictorial–Abstract for foundational maths, inquiry for science, competency-based items) | To cite URL + access date |
| **DIKSHA / SWAYAM** official teacher-training & student modules | All school & scholarship exams | Official pacing, visual scaffolding patterns, bilingual/regional delivery conventions | To cite URL + access date |
| **CBSE / Maharashtra State Board** published marking schemes & sample papers | CBSE Class 10, SSC Class 10 | Step-marking allocation, expected written-answer structure, diagram labelling requirements | To cite URL + access date |
| **NVS / NTA / HBCSE / Directorate of Art** official brochures & past papers | JNVST, AISSEE, Homi Bhabha, IOQM, Drawing Elem/Inter | Official section mix, difficulty progression, grading rubrics | To cite URL + access date |

> **Hard rule:** Web notes must record URL, access date, provider, and verbatim/close snippet (`W1`, `W2`...). Content from web sources remains `needs_review` until checked by a human.

## 2. Tier 2 — Peer-Reviewed Learning Science Foundations

These principles explain *why* each VLP `DeliveryPolicy` field exists and keep style design evidence-based rather than stylistic preference:

| Principle | Key Idea | Maps to VLP `DeliveryPolicy` | Best Exam Fit |
|---|---|---|---|
| **Concrete–Representational–Abstract (CRA)** | Start with concrete/visual representations before abstract symbols (e.g., place-value chart → digits → expanded form). | `visual_role="diagram_lead"`, `reveal_mode="step_by_step"` | Foundation (MSCE 4, JNVST 5, AISSEE 5) |
| **Worked-Example Effect** | Novices learn faster from annotated worked steps than unguided problem solving early on. | `required_qa_checks=("worked_example",)` | Foundation, Board exams |
| **Dual Coding / Multimedia Principle** | Pairing short spoken narration with aligned, uncluttered visuals improves recall over text-only walls. | Visual router + Devanagari `fit()` + no overlapping text | All exams |
| **Retrieval Practice (Testing Effect)** | Actively recalling an answer with a real pause strengthens retention better than passive re-reading. | `thinking_pause_sec=6.0`, `visual_role="minimal_prompt"`, `reveal_mode="prompt_then_reveal"` | `quiz`, AISSEE, JNVST, MSCE |
| **Misconception / Error-Contrast Learning** | Explicitly comparing a tempting wrong option with the correct rule builds exam-trap immunity. | `required_qa_checks=("common_mistake",)` | MSCE 7, NMMS, MTSE, `exam_coaching` |
| **Productive Failure / Staged Scaffolding** | Letting older learners struggle briefly with a rich problem before staged hints improves deep transfer. | `reveal_mode="staged_hints"` (planned expansion) | IOQM, MTSE |
| **Modality & Segmentation** | Short sentences, one idea per reveal beat, and brief pauses reduce cognitive load (especially for Classes 4–5). | `speech_rate_offset`, cue-synced reveals | Foundation, Marathi/bilingual learners |

## 3. Research Hygiene Checklist

- [ ] Every factual claim traces to a Tier 1 official source or verified local textbook/key.
- [ ] Every cited web reference includes URL and access date.
- [ ] No textbook pages or copyrighted diagrams are reproduced without verified reuse terms.
- [ ] Disagreements between YouTube videos and official keys are resolved in favor of the official key (and logged as an error pattern only).
