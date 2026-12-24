# 01 — Product vision

## Current integration direction — 24 Dec 2026

Current product refinement: one independently assessable concept per video; distinct strategy, teaching style, theme, depth, authoring mode and renderer. Source-grounded optional local AI assists delivery, not authoritative facts. See [integration contract](20-educational-quality-wiring.md).


[Index](README.md)

## Evolution

**Current VLP**

`Source → Lesson JSON → Slides → Narration → Rendering → Video`

**Target VLP (Learning Studio)**

`Verified Syllabus & Approved Sources → Examination Profile → Objective Ledger → Subject Strategy → Educational Content Intelligence → Pedagogical Planning → Visual Intelligence → Editable Scenes → Narration and Animation → Rendering → Quality Assurance → Human Review → Video`

## Goal

VLP should automatically produce educationally rich, visually engaging, editable and examination-oriented videos across subjects and examinations, while keeping its own visual identity. It moves from "narrated slides" to "taught lessons".

## Principles

1. **Teaching first.** Depth, worked examples, practice and revision matter more than decoration.
2. **Deterministic by default.** Rules, templates and source text generate content. No mandatory LLM or paid service. Optional local open-weight enrichment is permitted under V2-D3; deterministic validation and fallback remain mandatory; paid cloud AI is excluded.
3. **Source-backed.** Every fact, figure and answer traces to an approved source; past-paper answers follow the answer key.
4. **Visuals must be real.** A crop counts only when it is visible in its intended rendered scene.
5. **Editable scenes are the source of truth.** Manual corrections survive regeneration.
6. **Local-first and backward compatible.** Existing lesson JSON keeps loading and rendering; the current renderer stays as fallback.
7. **Humans approve.** No automatic sign-off, approval or upload.

## Non-goals for VLP 2.0

- Copying third-party branding, designs, illustrations or narration from reference videos.
- A second rendering pipeline that replaces the existing one before a proof of concept.
- New approval or publishing behaviour.
- Mandatory AI content generation.

## Syllabus coverage is the release objective

Every configured examination and applicable subject gets the same standard of teaching quality, not the same slide template. Full verified curriculum coverage (not video count or runtime) is the release criterion. A missing syllabus, unsupported strategy or unverified source is an explicit blocker; mathematics reference films are inspiration only. See [syllabus inventory](phase-a/07-syllabus-coverage-matrix.md).

## Syllabus-driven, not textbook-dependent

[Sprint 13.3 source modes](phase-a/10-sprint-13.3-syllabus-driven-content.md) clarify that a dedicated government textbook is optional for objectives whose strategy can use the verified syllabus plus approved concept/rule banks or other permitted teaching evidence. Support textbook-based, syllabus-based and combined-source lessons; do not invent a source chapter, teaching fact or past question. Extend across all configured subjects and assessments according to verified objectives and evidence. The same original VLP visual identity, editable lessons and human gates apply.
