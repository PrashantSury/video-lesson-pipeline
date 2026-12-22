# 01 — Product vision

[Index](README.md)

## Evolution

**Current VLP**

`Source → Lesson JSON → Slides → Narration → Rendering → Video`

**Target VLP (Learning Studio)**

`Approved Sources → Examination Profile → Subject Strategy → Educational Content Intelligence → Pedagogical Planning → Visual Intelligence → Editable Scenes → Narration and Animation → Rendering → Quality Assurance → Human Review → Video`

## Goal

VLP should automatically produce educationally rich, visually engaging, editable and examination-oriented videos across subjects and examinations, while keeping its own visual identity. It moves from "narrated slides" to "taught lessons".

## Principles

1. **Teaching first.** Depth, worked examples, practice and revision matter more than decoration.
2. **Deterministic by default.** Rules, templates and source text generate content. No mandatory LLM or paid service. Any AI assistance is a separate, owner-approved decision.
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
