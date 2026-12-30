# VLP next tasks

[AGENTS.md](../AGENTS.md) controls local production. This documentation update changes
no runtime behavior. The next task is **VLP — Output Quality and Autonomous Production
(M0–M6)**. The working sequence below follows AGENTS.md. Use the separate production
prompt for exact milestone definitions and acceptance criteria.

## Starting point on main at 884b8c3

- Planner discounts stale paused records for rendered and QA-passed episodes. Active
  runs, protected episodes and unfinished paused jobs retain guards. Prep can recover
  missing passage text from MCQs or source slides while preserving teacher edits.
  The earlier Marathi ST-1-1 inspection recovered 591 characters as NEEDS_REVIEW.
  This establishes neither on-screen evidence nor answer accuracy.
- The visual router still requires human verification and permitted rights to select
  a crop. Check whether fallback layouts actually teach the required content.
  Trace missing answers separately from valid unkeyed questions through Prep,
  Studio and QA before changing eligibility.
- Existing work includes Dashboard loading improvements, editor diagnostics, passage
  evidence drafts, diagram rendering, word timing with an estimated fallback and
  steadier voice settings (cc30436). See the [Dashboard handover](dashboard/HANDOVER.md)
  for historical measurements. No fresh test, browser or media run in this update.

## Execution priorities

| Phase | Work and evidence |
| --- | --- |
| M0 | Preserve baseline revisions for Class 4 Maths ST-1-1 and ST-1-3 and Marathi ST-1-1. Inspect final.mp4, contact-sheet.png, review.md, narration, timing and QA. Record reproducible defects and missing artifacts. |
| M1 | Align local eligibility across Prep, Studio, Planner, Batch and CLI. Separate machine validation, review warnings and critical failures. Recover stale jobs safely and continue unrelated episodes. |
| M2 | Trace syllabus coverage and restore complete supporting context. Clean OCR, check printed options against official keys, independently solve unkeyed items and replace unresolved exercises. |
| M3 | Replace filler with worked methods, mistake corrections, evidence for each option, validated unseen practice and revision. Test the syllabus-concept path as well as chapter lessons. |
| M4 | Validate crops and provenance automatically within documented rights. Use licensed alternatives or original diagrams as needed. Verify actual placement, labels and evidence in question and explanation frames. |
| M5 | Match spoken words and steps to reveals, preserve thinking time and check Marathi numbers, pronunciation and pacing. Compare voiced revisions at phone size. |
| M6 | Exercise new, bulk, full upgrade and selective regeneration paths. Check revisions, caches, restitching and QA. Repeat on poem, vocabulary and IQ lessons. Run release and applicable browser checks and record before/after evidence. |

## Regression targets from earlier reviews

Earlier Marathi ST-1-1 QA passed despite disappearing passage evidence, OCR noise,
contradictory option explanations and generic examples. Recheck slide 8 (निळा) and
Maths ST-1-2 slide 4 (52,311 versus 25,311) against source evidence. Verify official
Q15 with local PDFs and Marathi audio where available. These are historical leads,
not findings from a new render.

Repair and revalidate automatically. Isolate unresolved critical failures and label
previews. Only the owner confirms reuse rights and readiness during final review,
runs signoff and approval, and publishes. Pending review never stops other lessons.
