# VLP 2.0 — Learning Studio: Content Intelligence & Rich Video Generation

## Current integration direction — 24 Dec 2026

Current implementation and qualification entry point: [20 — Educational quality wiring](20-educational-quality-wiring.md). Sprints 14–18 code landed; earlier status statements are historical. Start EQ-00. Deterministic-first, optional local AI, concept strategies and independent teaching styles; release remains blocked. Execution order (24 Dec 2026): the owner's six tasks in the [owner execution sequence](20-educational-quality-wiring.md#owner-execution-sequence-controlling-order--24-dec-2026); EQ packages are a cross-cutting gate.


**Status:** **P0 Approved (22 Dec 2026)** · **Sprint 13 + 13.1 + 13.2 + 13.3 + 13.4 documentation complete; Phase A evidence and sign-off pending** (four actual VLP outputs and five external reference uploads reviewed; Sprint 13.3 code/docs audit at `c7c252e`; Sprint 14 not approved). Zero production code or dependency changes in Phase A.
**Priority:** **P0 — VLP 2.0: Content Intelligence & Rich Video Generation**, the highest-priority development work in the [active roadmap](../ROADMAP.md).
**Scope Locked (22 Dec 2026):** Mapped to **Sprints 13–18**; **₹0 paid cloud AI APIs** — free open-source tools + optional **local open-weight LLMs** (Ollama / `llama.cpp`) alongside deterministic fallbacks. See [Phase A deliverables](phase-a/README.md) and [decisions](16-risks-and-decisions.md#decisions-requiring-owner-approval).

## Why P0

VLP already plans, renders, checks and guards videos well, but the output itself is the weak point:

- Reported and measured videos are short: the Sprint 9 acceptance runs were **56 s, 3 min 32 s and 3 min 24 s**; box baseline renders measured **3 min 13 s, 1 min 25 s and 2 min 8 s** ([analysis](03-reference-video-analysis.md)).
- Explanations are thin: sampled generated Marathi slides repeat the same source sentence under one word, with no worked reasoning ([current state](02-current-state-assessment.md)).
- Textbook crops are extracted and traceable, but not reliably visible in generated videos (open issue **S10-02**).
- Themes change appearance, not teaching quality.
- Relevant diagrams and illustrations are not generated automatically.
- Narration/visual synchronisation and exam-oriented teaching structure need improvement.
- Bulk generation should produce content-rich videos without extensive manual fixing.

Non-critical feature expansion is paused until this content-quality foundation exists. **Exceptions:** critical security fixes, data-integrity issues and production-blocking defects.

## Documents

| # | Document | Covers |
|---|---|---|
| 01 | [Product vision](01-product-vision.md) | Current vs target pipeline, principles, non-goals |
| 02 | [Current-state assessment](02-current-state-assessment.md) | Documentation audit, capability inventory, **current-to-target capability matrix** |
| 03 | [Reference video analysis](03-reference-video-analysis.md) | Reference videos vs current VLP output, evidence and gaps |
| 04 | [Functional requirements](04-functional-requirements.md) | Functional and non-functional requirements, content-depth profiles |
| 05 | [System architecture](05-system-architecture.md) | Target components, data flow, reuse map |
| 06 | [Educational Content Intelligence](06-content-intelligence.md) | Deterministic content engine, templates, limits |
| 07 | [Visual Intelligence](07-visual-intelligence.md) | Figure lifecycle, matching, SVG diagrams, visual QA |
| 08 | [Subject and examination architecture](08-subject-exam-architecture.md) | Registries, **exam and subject coverage matrix** |
| 09 | [Learning Studio design system](09-learning-studio-design-system.md) | Theme vs layout vs scene vs animation, 10 layouts, guidelines |
| 10 | [Technology evaluation](10-technology-evaluation.md) | Open-source options, licences, recommendations |
| 11 | [Editable scene schema](11-editable-scene-schema.md) | Lesson JSON extensions, examples, migration |
| 12 | [Dashboard integration](12-dashboard-integration.md) | Planner, Slide Editor, Batch view, QA |
| 13 | [Video quality benchmark](13-video-quality-benchmark.md) | A/B/C benchmark plan, metrics, thresholds |
| 14 | [Implementation roadmap](14-implementation-roadmap.md) | Phases A–F, sprint mapping, **deferred items**, phase acceptance |
| 15 | [Testing strategy](15-testing-strategy.md) | Automated vs teacher-reviewed checks per phase |
| 16 | [Risks and decisions](16-risks-and-decisions.md) | Risks, assumptions, missing evidence, approvals needed |
| 17 | [Development handoff](17-development-handoff.md) | Resume point for the next developer or agent |
| 18 | [Historical Phase A implementation prompt](18-phase-a-implementation-prompt.md) | Original baseline brief; do not restart completed documentation |
| 19 | [Execution plan — START HERE](19-execution-plan.md) | Current preflight, ordered Sprint 14–18 packages, entry/exit gates, handoff and resume instruction |

## Reading order for a new session

1. [AGENTS.md](../../AGENTS.md) → [roadmap](../ROADMAP.md) → [active task](../NEXT_TASK.md)
2. This index → [execution plan](19-execution-plan.md) → [handoff](17-development-handoff.md) → [roadmap phases](14-implementation-roadmap.md)
3. The phase-specific documents named in the handoff.

## Honesty notes

- Both reference videos were supplied by the owner on 22 Dec 2026, confirmed byte-for-byte identical to `/workspace/voice-refs/ref1.mp4` (`3212b9f2`, 4:44) and `ref2.mp4` (`8c472733`, 6:51), with historical observations recorded; actual audio claims are provisional pending independent listening/transcript evidence. See [03](03-reference-video-analysis.md).
- No narration was transcribed (Whisper is not installed on the box) and no audio was listened to.
- No quality scores or benchmark measurements are claimed beyond the measurements recorded in [03](03-reference-video-analysis.md).


## Sprint 13.1 — Syllabus-first across subjects

[Correction record](phase-a/08-sprint-13.1-review.md) · [Configured exam/paper coverage inventory](phase-a/07-syllabus-coverage-matrix.md) · [Revised Sprint 14 readiness](phase-a/06-phase-b-readiness-prompt.md). Mathematics references are quality inspiration, not the template for every subject. Verify the actual followed syllabus and assessment for each exam/level/paper/subject. No universal release before Sprint 18 all-exam reconciliation and full per-subject qualification.

## Sprint 13.2 — Actual VLP output audit

[Timestamped audit of four VLP Marathi outputs](phase-a/09-sprint-13.2-video-audit.md): 2:18–3:32, 14–24 displayed slides, 1080p/30fps, audio streams present (speech unverified). They already render countdowns, text progression and themes, yet sampled prose/poetry teaching is fragment/glossary-heavy, generic exam slides repeat, and no explanatory visual is observed in sampled teaching frames. Q132-01–08 require source-unit fidelity, unique teaching roles, objective-specific assessments, pacing, actual visual placement, purposeful layouts, actual voice and regression evidence. Proposed acceptance criteria strengthen Sprint 14–18, without changing approved syllabus-first breadth, dependencies or human gates. No comparative benchmark or quality victory claimed.

## Sprint 13.3 — Syllabus-driven content & subject intelligence

[Five-reference evidence and source-mode specification](phase-a/10-sprint-13.3-syllabus-driven-content.md). VLP must work without a dedicated textbook where eligible: A textbook-driven, B syllabus-driven plus approved teaching/rule bank, C combined-source. Mode selection is objective-scoped; verified syllabus proves scope, not automatically teaching correctness. The current auto exam lesson path still reads a textbook chapter, and intelligence MCQ templates are empty. Q133-01–08 propose a real textbook-independent path, versioned knowledge and generator banks, original-question validation, visuals derived from a common semantic record, and comparable evidence. Wave 1 requires textbookless IQ classification and number/letter patterns conditional on verified objectives, alongside all Sprint 13.2 subject pilots. Source-mode and schema/review design remain for owner approval before Sprint 14. No code/dependency/approval changes.

## Sprint 13.4 — Consolidation (owner-approved)

[Requirement transfer map](phase-a/11-sprint-13.4-roadmap-consolidation.md) retires standalone Sprints 11/12 and integrates their complete scope in Sprints 13–18. Verify Wave 1 exam/resource readiness before 14; content/coverage in 14; media/video polish 15–16; full editor + UX in 17; all-exams QA/security/performance/release 18. No requirements removed, original specs preserved as records, no runtime authorization. Next: [readiness gate](phase-a/06-phase-b-readiness-prompt.md).
