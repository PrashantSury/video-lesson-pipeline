# 06 — Educational Content Intelligence Engine

## Current integration direction — 24 Dec 2026

EQ-02A/B/C extends the existing registry and provider contracts, not a replacement engine. Manual, deterministic and optional local AI drafts share validation; mixed teaching styles preserve facts and coverage. V2-D3 zero paid cloud APIs remains. See [20](20-educational-quality-wiring.md).


[Index](README.md) · Sprint 14 (Phase B — local open-weight LLM + deterministic fallback approved)

## Approved Generation Scope (Owner Decision V2-D3, 22 Dec 2026)

- **Paid cloud AI APIs:** Strictly forbidden (₹0 ongoing API cost).
- **Free open-source + local open-weight LLMs:** Approved in scope (e.g., Ollama / `llama.cpp` running locally on the owner's machine) as an optional pedagogical drafting/enrichment layer.
- **Deterministic fallback & validation (mandatory):** Verify computable mathematics and answer keys deterministically; validate semantic narration-script values against the intended scene cue (G1a). Actual rendered speech is a separate G1b audio check with ASR/human review; neither schema nor text matching proves spoken accuracy. When a local LLM is unavailable, VLP falls back cleanly to deterministic rule-based templates.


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
- Original questions need human answer verification; deterministic solver/generator checks are necessary but not a replacement for the existing review path.

## Human-authored or review-needed cases

Poetry and literary interpretation, open-ended comprehension, disputed or missing answer keys, low-confidence OCR text, drawing/practical tasks.

## Optional AI

V2-D3 permits optional local open-weight LLM drafting (disabled by default), with model-specific licence, local endpoint, source-grounded schema/domain validation, bounded retry/timeouts and deterministic fallback. New dependencies, selected model and PoC outcome require their own approval. No paid cloud AI; no claim of factual correctness from valid JSON. Missing content banks or unsupported objectives remain explicitly blocked/review-needed, even in fallback.

## Sprint 14 non-Mathematics parity

Implement a versioned strategy contract and a representative content vertical slice for maths, Marathi poetry/vocabulary, English grammar/comprehension, reasoning and science/EVS. Validate approved syllabus objective mappings; permit explicit synthetic fixtures for unavailable sources, never pretend they are curriculum-approved. Extend Hindi, history, geography, civics, economics, GK and drawing through the same contract by the release gate. Derive question format and scene roles from subject objective rather than always adding mathematical worked steps, exam traps or fixed scene counts. Missing evidence/strategies block curriculum-verified generation or mark preview-only. See [strategy contract](08-subject-exam-architecture.md) and [pilots](phase-a/05-pilot-lesson-list.md).

## Sprint 13.2 content-quality contract

[Actual-output evidence and Q132-01–04/07/08](phase-a/09-sprint-13.2-video-audit.md) require explicit pedagogical planning, not merely the existing slide sequence with a longer narration.

Source evidence → required ordered units → syllabus objectives → independent subject strategy → teaching beats (literal source, explanation, guided example/interpretation, appropriate practice/rationale and takeaway) → visual intent and pacing plan → semantic QA → existing lesson/chunk renderer.

- Preserve source unit IDs and boundaries. Keep dialect/literal text separately from standard-language gloss/editorial explanation. Support split across scenes only when order and context remain intact; unknown OCR or missing unit blocks qualification.
- For each objective distinguish taught, guided, assessed, recapped and blocked/unavailable; a generic heading, title or glossary is not proof of an explained objective. For comprehension ask source-based inference/application with reason; vocabulary-only objectives may legitimately use word-meaning checks. Sourced options/answers remain unmodified.
- Detect duplicate generic exam lists across unrelated objectives, bare source lines masquerading as explanations, and meaningful assessment variety gaps; flag teacher review rather than treating token overlap as semantic proof. Recap concept meaning, not merely a compulsory duplicate of every source line.
- Plan readable beats including pause and answer rationale; actual frame/audio check later. Plan purposeful visual (or documented text-only) before choosing theme; do not add illustrations without teaching purpose.
- Use existing strategy, practice and QA surfaces. Add only approved optional metadata/validators, deterministic fallback and synthetic test doubles. Local LLM may enrich only under approved opt-in; do not invent examples/answers, silently drop required units or assert teacher pass. All subjects use their own pedagogy and syllabus evidence.

## Sprint 13.3 textbook-independent content strategy

[Q133-01–08](phase-a/10-sprint-13.3-syllabus-driven-content.md) clarify required evidence vs textbook availability. A verified syllabus plus approved concept/rule bank/other permitted teaching evidence and supported subject strategy permits textbookless generation. Missing syllabus, unsupported objective, empty/unreviewed bank, required source/key conflict or ambiguous output still blocks/needs review. Do not fabricate pedagogical explanations from syllabus headings alone.

1. Resolve source mode per verified objective: textbook-based → source-unit fidelity; syllabus-based → approved bank concept/rule + original computed examples; combined-source → both where applicable. Legacy chapter flow unchanged; no automatic switch around a missing required source.
2. Generate a semantically typed teaching plan: concept, guided rule discovery, worked solution, misconception where relevant, practice with rationale and takeaway. Use one versioned semantic record for values, diagram intents, narration and question options; no generic term glossary or forced MCQ.
3. Version approved local knowledge banks, source/author/licence/reviewer/digest and generator contracts/seed/parameters/locale/difficulty; represent official versus original-generated questions separately. Official keys win; withhold missing/disputed keys; original generated answers checked by solver and human review. No unknown source or license accepted.
4. Initial reasoning generator coverage: classification, number series and letter sequence; bounded rule families, option uniqueness/potential competing rule checks, locale-specific alphabet order, verified factual categories. Extend other candidate generators only for applicable approved scope. Maintain original maths, language, science and remaining strategies.
5. Plan visual intent and pedagogical pacing before render; C/D verify generated geometry, actual narration and frames; no crop required if not applicable. Local LLM enrichment optional under D6; deterministic fallback bank-based, not invented. All Q132 requirements continue.
