# 12 — Dashboard integration

## Current integration direction — 24 Dec 2026

Planner independently selects style, theme, depth, authoring and renderer; auto recommendations, mixed preview, per-concept batch overrides and capability warnings. Reuse existing UI and shared CLI service. See [20](20-educational-quality-wiring.md).


[Index](README.md) · Proposed. UI wording stays plain English, ChaiCode theme, no terminal commands.

## Planner (Concept B stays the central workspace)

- Content-depth profile selection.
- Teaching strategy selection (default from subject strategy).
- Visual richness and animation options.
- Estimated duration with explanation.
- Storyboard preview and planned visual assets.
- Missing asset / unverified crop warnings.
- Single and bulk generation.

## Integrated Slide Editor (Sprint 17; inherited [12.1–3 requirements](../autopilot/sprint-12/README.md))

- Edit content and narration.
- Replace textbook crops with another verified crop.
- Insert generated diagrams.
- Change teaching layout.
- Adjust visual elements and animations.
- Preview a scene, re-render changed scenes, re-stitch.
- Restore previous revisions.

No standalone Sprint 12. Phase E implements the complete single editor and inherited 12.1–3 scope after B–D schema/render/voice contracts; approval still pending. [Complete editor and R-11.6 UX contract](phase-a/11-sprint-13.4-roadmap-consolidation.md#3-sprint-17--one-integrated-editor-and-dashboard): core API (auth, lock, SHA, eligibility, no-op, changed chunk/artifacts), supported scene/kind forms and quick actions, source/figure read-only context plus authorized asset/layout edits, Planner return state, manual edit/voice persistence, accessibility/mobile/keyboard/full journey and regression. No editor mutation bypassing verification or protected fields. Full stabilization/acceptance in 18.

## Batch view

- Generation progress with content, visual-asset and rendering stages.
- Quality warnings per lesson.
- Failed scene identification, retry and recovery.
- Processed batch history (existing Batch History).

## Quality assurance

Content coverage, source accuracy, visual relevance, audio completeness, narration sync, mathematical correctness, and human educational review.

## Approval boundary

The dashboard never signs off, approves or uploads automatically. Existing human gates and publishing safeguards stay unchanged.

## Curriculum coverage workspace (planned Sprint 17)

Reuse the existing guided Planner, not a competing generator. Filter board/exam, year/edition, class, medium, paper/section, subject and objective. Show verified syllabus denominator and counts by planned, generated, QA passed, human-approved and published; report unknown, blocked, unsupported and stale separately. Drill from objective to source/page, planned scenes, video revision and quality evidence. Single/bulk generation use the same strategy contract. Empty or unverified syllabus must show unknown coverage, not zero or 100%. No dashboard sign-off/approval/upload automation; edits invalidate affected evidence and follow existing human gates.

## Sprint 13.2 reviewability (future Phase E)

Use existing Planner/Batch/Chunks QA and future approved editor, not an unrelated content workflow. Surface objective/unit coverage (missing/blocked), generic-practice warnings, actual visual assignment/trace/fallback, timings and audio evidence status with scene ID and seek timestamp from [Q132 regression criteria](phase-a/09-sprint-13.2-video-audit.md). Let the owner edit an approved scene and selectively re-render; maintain revisions and approval invalidation; don't auto-verify sources, figures, answers or human gates. No UI implemented in Sprint 13.2.

## Sprint 13.3 — Source-mode visibility (future approved UI)

Show verified source mode and evidence for each objective/lesson; distinction between textbook not applicable and missing required syllabus, book, bank, unsupported generator or key/review gap. Planner preview should expose concept coverage, original vs official practice, visual plan and review flags; batch progress and Chunks QA show generator validation/actual-frame/audible status with seekable scene references. Source selection must preserve existing sources catalog and approval/rights. Keep existing legacy flow and no new dashboard UI until approved phase. [Q133-08](phase-a/10-sprint-13.3-syllabus-driven-content.md).
