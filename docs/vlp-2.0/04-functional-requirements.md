# 04 — Functional requirements

[Index](README.md)

## Functional requirements

| ID | Requirement | Priority | Phase |
|---|---|---|---|
| FR-01 | Build a pedagogical plan per lesson: objectives, prerequisites, concept sequence, checks | P0 | B |
| FR-02 | Generate detailed explanations, real-life examples, worked examples, common mistakes, practice, answer explanations and revision from sources and templates | P0 | B |
| FR-03 | Offer content-depth profiles (below) chosen in the Planner | P0 | B |
| FR-04 | Keep source provenance for every generated content block | P0 | B |
| FR-05 | Validate arithmetic in generated examples and answers deterministically | P0 | B |
| FR-06 | Validate language-specific rules (e.g. Marathi spoken-number rules, poem integrity) | P0 | B |
| FR-07 | Discover textbook figures, register metadata (source, page, bounding box, rights, verification) | P0 | C |
| FR-08 | Match concepts to figures and place them automatically; flag uncertain matches for human review | P0 | C |
| FR-09 | Generate original SVG diagrams for mathematics, reasoning, science and timelines where useful | P0 | C |
| FR-10 | Confirm a figure is visible in its intended rendered scene | P0 | C |
| FR-11 | Subject Strategy Registry and Examination Profile Registry, config-driven | P0 | B |
| FR-12 | Teaching layouts independent of theme | P1 | C/D |
| FR-13 | Scene timelines with progressive animation and narration sync | P1 | D |
| FR-14 | Editable scene specification, backward compatible with lesson JSON v1/v2 | P1 | D/E |
| FR-15 | Storyboard preview, scene editing, asset replacement, revisions, selective re-render | P1 | E |
| FR-16 | Educational QA: coverage, depth, visual relevance, sync, maths correctness | P0 start, P1 complete | A–F |
| FR-17 | Bulk generation with per-lesson content and asset warnings | P1 | F |
| FR-18 | Estimate duration from narration, concepts, animation, examples and questions | P0 | B |

## Content-depth profiles

| Profile | Guidance range | Typical content |
|---|---|---|
| Quick Revision | ~2–4 min | Key points, one example, recap |
| Standard Learning | ~5–8 min | Explanation, examples, worked example, practice, recap |
| Detailed Learning | ~8–15 min | Prerequisites, deeper explanation, several worked examples, mistakes, practice |
| Masterclass | ~15–25 min | Full treatment with exam strategies and extended practice |

Ranges are configurable guidance, **not** targets. Duration follows educational need; never pad with repeated points or stretched pauses. A short complete topic may stay short with an honest note (existing behaviour).

## Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-01 | Local-first; no mandatory paid service or LLM |
| NFR-02 | Backward compatible: existing lesson JSON loads and renders unchanged |
| NFR-03 | Deterministic output for identical inputs |
| NFR-04 | Existing renderer remains the fallback |
| NFR-05 | Human approval gates unchanged; no automatic sign-off, approval or upload |
| NFR-06 | Runs on Windows (owner's machine), Linux; WSL where tools allow |
| NFR-07 | Correct Devanagari shaping and readable text on mobile screens |
| NFR-08 | Incremental rendering: unchanged scenes reused from cache |
| NFR-09 | No unauthorised third-party media |
| NFR-10 | No changes to `.github/workflows` without owner approval |
