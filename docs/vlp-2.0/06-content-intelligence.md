# 06 — Educational Content Intelligence Engine

[Index](README.md) · Sprint 14 (Phase B — local open-weight LLM + deterministic fallback approved)

## Approved Generation Scope (Owner Decision V2-D3, 22 Dec 2026)

- **Paid cloud AI APIs:** Strictly forbidden (₹0 ongoing API cost).
- **Free open-source + local open-weight LLMs:** Approved in scope (e.g., Ollama / `llama.cpp` running locally on the owner's machine) as an optional pedagogical drafting/enrichment layer.
- **Deterministic fallback & validation (mandatory):** Every arithmetic calculation, carry/borrow step, MCQ answer key, and spoken-vs-displayed number (Hard Gate G1) is validated deterministically in Python. When a local LLM is unavailable, VLP falls back cleanly to deterministic rule-based templates.


## Responsibilities

| Area | Deterministic approach | Reuse |
|---|---|---|
| Concept extraction | Headings, definitions, bold terms, worked-example markers from chapter text | `exam_outline.py`, `textbook.py` |
| Learning objectives | Syllabus objectives / chapter outcomes mapped to concepts | `syllabus.py`, exam profiles |
| Curriculum coverage | Coverage checklist per objective; warn on gaps | `lesson_segmentation.py` |
| Prerequisites | Subject strategy lists prerequisite concepts | Subject Strategy Registry |
| Pedagogical templates | Per subject × scene role templates (explain, example, worked steps, mistake, question, recap) | Subject YAMLs |
| Detailed explanations | Source paragraph + structured expansion slots (what / why / example) filled from source sentences | `exam_lesson.py` |
| Real-life examples | Template banks per concept with verified, authored examples | New authored template files |
| Worked examples | Step templates for arithmetic/problem types; computed values checked | `practice.py` |
| Common mistakes | Authored mistake patterns per concept | New |
| Exam-oriented questions | Past-paper questions with verified keys; original questions flagged `needs_review` | `answer_keys.py`, `practice.py` |
| Thinking pauses | Existing `{"timer": n}` before answer reveal | Lesson format |
| Answer explanations | Source-backed `why`; key wins on conflict | Review rules |
| Revision | Recap built from objectives and key points | Existing `recap` |
| Source provenance | Page/line references per block | Existing provenance fields |
| Mathematical validation | Recompute arithmetic results; reject mismatches | New checker |
| Language validation | Spoken-number rules, transliteration, poem integrity | `speech.py`, `marathi_numbers.py`, `visual_assets.check_poem_integrity` |

## Without LLMs

Rules locate source material; templates decide **where** explanation, example, practice and revision go; authored banks supply reusable examples and mistake patterns; computed checks verify maths. Output stays deterministic and reviewable.

## Limits of deterministic generation

- Cannot reliably write new explanations for prose-heavy topics (stories, poems, history narratives) beyond the source text.
- Cannot judge whether an explanation is pedagogically clear; teacher review stays required.
- Real-life examples and common mistakes need authored banks; empty banks mean the slot is skipped with a warning, never invented.
- Original questions need human answer verification.

## Human-authored or review-needed cases

Poetry and literary interpretation, open-ended comprehension, disputed or missing answer keys, low-confidence OCR text, drawing/practical tasks.

## Optional AI

Any AI-assisted content generation is a **separate architectural decision requiring owner approval**. It is not part of the VLP 2.0 baseline.
