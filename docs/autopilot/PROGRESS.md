# Progress

Phases 3 through 5 are on feature/phase-3-langgraph at 9a9083e. Phase 6 is implemented on a separate continuation branch.
Windows Task Scheduler registration and missed-run behavior remain to be verified before accepting P6-04. Each checkbox records acceptance of one task. Use HANDOVER.md for partial work and evidence.

## [Phase 1 · Template lesson generation](phases/PHASE_1_TEMPLATE_ENGINE.md)

- [x] P1-01 Define structured input
- [x] P1-02 Resolve official answers
- [x] P1-03 Plan slides
- [x] P1-04 Compose lessons
- [x] P1-05 Build speech cues
- [x] P1-06 Connect CLI and review

## [Phase 2 · Hybrid providers](phases/PHASE_2_HYBRID_PROVIDERS.md)

- [x] P2-01 Define adapter interface
- [x] P2-02 Implement Codex CLI adapter
- [x] P2-03 Implement Ollama adapter
- [x] P2-04 Route tasks
- [x] P2-05 Bound fallback
- [x] P2-06 Check health
- [x] P2-07 Enforce timeouts
- [x] P2-08 Protect facts
- [x] P2-09 Expose configuration
- [x] P2-10 Exercise failure matrix
- [x] P2-11 Integrate with VLP
- [x] P2-12 Publish operator instructions

## [Phase 3 · LangGraph orchestration](phases/PHASE_3_LANGGRAPH.md)

- [x] P3-01 Persist runs
- [x] P3-02 Wrap pipeline stages
- [x] P3-03 Implement batch controls
- [x] P3-04 Recover after restart
- [x] P3-05 Stop at review

## [Phase 4 · Bounded recovery](phases/PHASE_4_RECOVERY.md)

- [x] P4-01 Classify failures
- [x] P4-02 Schedule retries
- [x] P4-03 Repair content
- [x] P4-04 Repair chunks
- [x] P4-05 Park unresolved work

## [Phase 5 · Telegram monitoring](phases/PHASE_5_TELEGRAM.md)

- [x] P5-01 Record events
- [x] P5-02 Deliver alerts
- [x] P5-03 Authorize commands
- [x] P5-04 Connect controls
- [x] P5-05 Document onboarding

## [Phase 6 · Dashboard and scheduling](phases/PHASE_6_DASHBOARD.md)

- [x] P6-01 Build dashboard
- [x] P6-02 Display previews
- [x] P6-03 Connect controls
- [ ] P6-04 Schedule startup
- [x] P6-05 Report production
- [x] P6-06 Rehearse handover

## Lesson planning extension

- [x] Local per-series topic registration, saved production order and next available silent batch.
  Windows dashboard, store, gate and node tests passed (23 passed, 1 skipped). Ruff and mypy passed.
- [x] Real HTTP start on isolated synthetic ex01 reached ready_for_review after six chunks and QA, zero retries.
  Browser layout inspection and cross-series scheduling remain separate.
