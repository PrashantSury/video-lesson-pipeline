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
