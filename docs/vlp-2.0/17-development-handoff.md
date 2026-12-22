# 17 — Development handoff

[Index](README.md) · Updated 22 Dec 2026 against `741b9cc`.

## Product vision
VLP becomes a Learning Studio that automatically produces accurate, curriculum-aligned, visually engaging, content-rich, editable exam-prep videos. See [01](01-product-vision.md).

## Current repository state
- `origin/main` at `741b9cc` (Sprint 12 Slide Editor plan documented, not implemented).
- Sprint 8, 9, 9.1 done; expanded Sprint 10 implemented and tested with owner review gates open; Planner Concept B, Batch view and Batch History on main.

## Decisions
- **Approved (existing):** D22–D41 in [DECISIONS](../autopilot/DECISIONS.md); no AI in lesson generation; human-only approval gates.
- **Proposed:** P0 priority for VLP 2.0; registries, scene schema, layouts, phases A–F ([16](16-risks-and-decisions.md#decisions-requiring-owner-approval)).

## Priority and phases
- Active priority: **P0 — VLP 2.0**.
- Completed VLP 2.0 phases: none (documentation baseline only).
- Pending: A (Sprint 13), B (14), C (15), D (16), E (17), F (18). See [14](14-implementation-roadmap.md).

## Relevant modules
`exam_profiles.py`, `exam_outline.py`, `exam_lesson.py`, `textbook_lesson.py`, `teaching.py`, `syllabus.py`, `lesson_segmentation.py`, `practice.py`, `educational_qa.py`, `image_mapping.py`, `visual_assets.py`, `crop.py`, `figures.py`, `chunks.py`, `render/*`, `tts.py`, `dashboard/planner.py`, `dashboard/batches.py`.

## Known defects / open issues
S10-01 live portal limits; S10-02 crop visibility unverified on real frames; S10-03 browser evidence; S10-04 Windows PDF rejection; S10-05 profile reconciliation ([KNOWN_ISSUES](../autopilot/KNOWN_ISSUES.md)).

## Test status
No tests run for this documentation-only change. Last recorded full runs are in the [Sprint 10 ledger](../autopilot/sprint-10/PROGRESS.md).

## Commands
```bash
pip install -e ".[youtube,sources,dev,orchestration]"
ruff check src tests && mypy src/vlp && pytest -q
```

## Reference assets
- Owner-confirmed references: `/workspace/voice-refs/ref1.mp4` (4:44, `3212b9f2`) and `/workspace/voice-refs/ref2.mp4` (6:51, `8c472733`) — on the agent box, not in the repo; full audio+visual analysis recorded in [03](03-reference-video-analysis.md).
- Baselines: `/workspace/vlp-e2e-1216/proj/output/class4-scholarship-marathi/{lesson-0201,lesson-0501,lesson-0801}/final.mp4`.
- Details: [03](03-reference-video-analysis.md).

## Next implementation task
**Phase A — Architecture and quality baseline (proposed Sprint 13)**, only after owner approval. Prompt: [18](18-phase-a-implementation-prompt.md).

## Acceptance criteria for Phase A
See [14 — Phase A](14-implementation-roadmap.md#phase-a--architecture-and-quality-baseline-p0-sprint-13).

## Open questions
1. ~~Are `ref1`/`ref2` the intended reference videos?~~ Confirmed by owner (22 Dec 2026).
2. Who performs teacher review for the benchmark?
3. Should Sprint 12 Slide Editor proceed in parallel with Phases B–C?
