# 09 — Original VLP Learning Studio design system

[Index](README.md) · Proposed. Builds on the existing [dashboard design system](../dashboard/DESIGN_SYSTEM.md) and themes (`render/theme.py`, `render/chai.py`).

## Four separate concepts

| Concept | Meaning | Changes |
|---|---|---|
| **Theme** | Colours, typography, branding | Appearance only |
| **Teaching layout** | Educational presentation structure (where concept, visual, steps, question sit) | How content is taught visually |
| **Scene** | Content + visuals + narration + timing | What one unit teaches |
| **Animation** | Progressive visual explanation | When elements appear |

Choosing a theme never changes the teaching layout.

## Proposed teaching layouts

| Layout | Use | Key elements |
|---|---|---|
| Concept Explorer | Introduce a concept | Title, definition, labelled visual, key idea |
| Visual Discovery | Learn from a picture/figure | Large visual, callouts revealed in order |
| Step-by-Step Solver | Worked examples | Problem, numbered steps, highlighted current step, answer |
| Real-Life Story | Context and word problems | Scene illustration, characters/objects, question |
| Textbook Focus | Explain a textbook page/figure | Verified crop, zoom/highlight on referenced part |
| Compare and Contrast | Two ideas side by side | Two columns, difference callouts |
| Exam Arena | Practice questions | Question, options in printed order, thinking timer, reveal, explanation |
| Common Mistakes | Typical errors | Wrong vs right, reason |
| Poetry and Language Explorer | Poems, vocabulary, grammar | Stanza lines, word meanings, audio pacing |
| Quick Revision | Recap | Key points grid, mini-quiz |

Existing layout families (`illustrated_classroom`, `concept_board`, `exam_challenge`, D37) map onto these: classroom → Poetry/Language, Visual Discovery; board → Step-by-Step Solver, Concept Explorer; challenge → Exam Arena.

## Guidelines

- **Marathi and English typography:** bundled fonts with full Devanagari coverage; consistent heading/body scale.
- **Devanagari rendering:** HarfBuzz shaping (already used); never split conjuncts; test matras and virama.
- **Readability:** short lines, limited words per scene, large body text for mobile.
- **Contrast:** meet WCAG AA contrast for text on backgrounds.
- **Visual hierarchy:** one focal point per scene; highlight only what is narrated.
- **Mobile viewing:** safe margins; avoid small labels inside figures.
- **Illustrations:** original or permitted assets only; no copied third-party art.
- **Mathematical notation:** aligned columns for operations, clear operators, Devanagari or Latin digits per series setting.
- **Motion:** purposeful reveals synced to narration; no distracting loops; respect reduced motion in previews.
- **Branding:** consistent VLP header/footer and colours across subjects.

## Representative design previews

[Phase A storyboards](phase-a/03-storyboard-previews.md) now include the original six and cross-subject static previews; owner review pending. Add layout families for annotated passage/poetry, language comparison, non-verbal pattern, labeled scientific process, timeline, schematic map, civic relationship, economic concept, dated fact card and progressive practical demonstration. Route by verified teaching objective and assessment type; theme only changes appearance. Static wireframes are not actual animations or approved render evidence.

## Sprint 13.2 layout acceptance

[Observed actual outputs](phase-a/09-sprint-13.2-video-audit.md) use multiple themes with similar single-line cards/grid quizzes. Retain typography and progress cues; select layout from source-linked teaching role, not theme. Poetry: complete stanza + highlighted phrase + meaning + relevant imagery where needed; prose: contextual passage, character/event relationships and evidence-based prompt; choose equivalent independent layouts for other subject strategies. Distinguish purposeful reveal whitespace from persistent empty template rows. Verify stable frames and legibility, then timed reveal; changing theme must not alter content, source coverage, question order, answer timing or semantic cues. Do not copy reference platform artwork/design. Q132-05/06/07 remain proposed.

## Sprint 13.3 original reasoning layouts

[Reference audit](phase-a/10-sprint-13.3-syllabus-driven-content.md) adds classification comparison board, number/letter strip, rule/difference line, shape transformation grid, question + ordered options + explanatory reveal, evidence-clue flow for comprehension. Use original VLP colors/typography, visual geometry tied to actual problem data, stable labels and read/think/reveal timing. Textbook-driven/combined optional crop does not change layout selection; for textbookless IQ, original diagrams are purposeful teaching evidence. Not copied from third-party videos and no rendered acceptance yet.
