# Video Lesson Pipeline through All Exams & Polish

[Active next task](NEXT_TASK.md) · [Execution plan](vlp-2.0/19-execution-plan.md) · [Audit](autopilot/sprint-10/DOCUMENTATION_AUDIT.md) · [Open issues](autopilot/KNOWN_ISSUES.md) · [Learning](engineering-learning/README.md)

VLP helps teachers prepare students for configured examinations in languages including Marathi. The target planner starts with syllabus objectives and verified weightage. Textbooks explain concepts, previous papers show patterns, checked keys support answers, practice builds fluency and permitted visuals clarify difficult ideas. A practical task may need a rubric or model drawing.

Today a local Python CLI and English dashboard plan series, prepare structured lessons, render narrated or silent videos, run checks and support guarded publishing. Manual and deterministic paths remain available without an LLM. See [pipeline](PIPELINE.md), [backend](autopilot/ARCHITECTURE.md), [dashboard](dashboard/ARCHITECTURE.md) and [decisions](autopilot/DECISIONS.md).

## History at main, 7f1ff8f34d336c2bd4dad26df0c581451772994d

These milestones identify code and historical reports. Individual unchecked tasks retain their original status.

|Period|Evidence and scope|
|---|---|
|Original|dd51f43 gated pipeline, 940e4dc research, 5e58528 import and voice, 1798754 chunks, c798eda inbox, a770284 Fetch and b143dec board books. See [review fixes](REVIEW_FIXES.md).|
|Autopilot|984338c established the [plan](autopilot/MASTER_PLAN.md). [Phase records](autopilot/PROGRESS.md) cover 1 offline templates, 2 hybrid adapters, 3 LangGraph checkpoints, 4 bounded recovery, 5 Telegram and 6 dashboard/scheduling. Live services require separate evidence.|
|Dashboard|[Phase records](dashboard/PROGRESS.md) cover 5 production media and review (d79aeff, d91c725), 6 accessible UI (7c6b4d0), 7 operations and 8 readiness (planner integration 204d91c), 9 Studio generation and guarded publishing (3e25ab9, 3d5459b, merge 6d9f39e).|
|Sprints 1–7|5920b50 preview, 2f4e377 batch, ab2bdd7 editing, d4466e8 screens, d5ee9b5 guarded upload, a6fcffa series creation, c14a0cc textbook rules. See [dashboard history](dashboard/HANDOVER.md).|
|8|453655e [outlines](autopilot/sprint-8-outlines.md), 78038eb [8.1 refinement](autopilot/sprint-8.1-refinement.md), 23363c4 [follow-up](autopilot/sprint-8-follow-up.md), 200e830 [8.3 gate](autopilot/sprint-8.3-final-quality-gate.md). No separate 8.2 designation assumed.|
|9|6b446e3 through d1eea94 [structured generation](autopilot/sprint-9-video-generation.md), aac9260 through 55b9f5d [9.1 identity, fingerprints and duration corrections](autopilot/sprint-9.1-integration-corrections.md).|
|Original 10|7f1ff8f [crop mapping and Planner controls](autopilot/sprint-10-image-mapping.md). Browser, human crop and remote matrix evidence outstanding.|

## P0 — VLP 2.0: Content Intelligence & Rich Video Generation

**Highest-priority initiative** (**Owner-approved 22 Dec 2026**; mapped to **Sprints 13–18**; **Sprint 13 + 13.1 + 13.2 + 13.3 + 13.4 documentation complete**, readiness evidence and owner sign-off pending before Sprint 14 / Phase B): [VLP 2.0 Learning Studio](vlp-2.0/README.md) · [Phase A deliverables](vlp-2.0/phase-a/README.md). Current generated videos are short and text-heavy, textbook crops are not reliably visible (S10-02), and themes change appearance rather than teaching. VLP 2.0 builds deterministic content intelligence with optional free **local open-weight LLM** enrichment (Ollama / `llama.cpp`, ₹0 API cost, zero paid cloud AI), visual intelligence, editable scenes and educational QA. See the [handoff](vlp-2.0/17-development-handoff.md).

Non-critical feature expansion is paused until this foundation exists. Exceptions: critical security fixes, data-integrity issues and production-blocking defects.

## Delivery sequence

1. [Sprint 10](autopilot/sprint-10/README.md) implemented; retain transition/owner gates and resolve or document applicable blockers.
2. **P0 Phase A — Sprint 13 + 13.1 + 13.2 + 13.3 + 13.4:** approved roadmap consolidation, verified Wave 1 examination configuration and resource readiness (inherited R-11.1/2), actual source-mode eligibility and Q132/Q133 readiness, owner approval before runtime work.
3. **Sprint 14 — Content Intelligence:** syllabus coverage and independent subject strategies; first content pilots (inherited R-11.3/4).
4. **Sprint 15 — Visual Intelligence:** permitted crops and original generated diagrams, visual qualification and polish (inherited R-11.4/5).
5. **Sprint 16 — Rich Rendering and Animation:** actual voice/sync, timed visual explanation and representative video qualification (inherited R-11.4/5).
6. **Sprint 17 — Editable Production Workflow:** integrated Slide Editor (all former 12.1–3), Planner/Chunks QA and dashboard polish (R-11.6), no separate editor dependency.
7. **Sprint 18 — QA and Production Readiness:** complete all exam/level/paper/subject qualification, full performance/security/regression/release/operational handover (R-11.1–10 and editor evidence). Use inherited [release checklist](autopilot/sprint-11/RELEASE_CHECKLIST.md).

**Standalone Sprints 11 and 12 are retired by owner decision.** Retain original [all-exams specification](autopilot/sprint-11/README.md) and [editor specification](autopilot/sprint-12/README.md) for traceability only. See the authoritative [requirement transfer map](vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md) and [VLP 2.0 phase roadmap](vlp-2.0/14-implementation-roadmap.md). No implementation authorization from roadmap approval alone; each phase gate remains mandatory. Security, data integrity and production blockers handled throughout.

The roadmap owns sequence; the [VLP 2.0 execution plan](vlp-2.0/19-execution-plan.md) owns the start/stop protocol, ordered work packages and current entry checks. Sprint specifications own requirements and their ledgers own status. Architecture pages explain mechanisms, decisions record rationale, handovers preserve context and AGENTS.md governs agent conduct.


Sprint 13.1 requires syllabus-first subject strategies and [every configured exam/level/paper inventory](vlp-2.0/phase-a/07-syllabus-coverage-matrix.md); [readiness correction](vlp-2.0/phase-a/08-sprint-13.1-review.md) governs Sprint 14. All-exam validation is now required in Sprint 18 before universal release, not a separate sprint.

Sprint 13.2 [actual-video audit](vlp-2.0/phase-a/09-sprint-13.2-video-audit.md) strengthens the quality contract based on four VLP uploads: source-unit completeness, context, objective-specific assessment, visual mapping and stable frame/audio pacing checks. P0 still spans every subject/exam with verified syllabus; no implementation approval inferred.

Sprint 13.3 [syllabus-driven content and subject intelligence](vlp-2.0/phase-a/10-sprint-13.3-syllabus-driven-content.md) adds three proposed objective-scoped source modes, eligibility without a textbook where approved syllabus/teaching banks suffice, deterministic IQ/classification/number-letter patterns, source/solver provenance and original visual models. Five external references broaden benchmark inspiration (not source evidence); P0 remains all subjects/exams. No runtime implementation approved until readiness.
