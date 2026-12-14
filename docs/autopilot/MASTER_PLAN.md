# Master plan

Run unattended from structured sources through QA. Notify the owner when work stalls or is ready for review. Keep the existing manual workflow available. See [progress](PROGRESS.md) for task status and [handover](HANDOVER.md) for the latest validation results.

| Phase | Scope | Exit condition |
|---|---|---|
| [Phase 1 · Template lesson generation](phases/PHASE_1_TEMPLATE_ENGINE.md) | 6 tasks | Build a complete offline lesson from structured input. Start with one keyed MCQ before expanding coverage. |
| [Phase 2 · Hybrid providers](phases/PHASE_2_HYBRID_PROVIDERS.md) | 12 tasks | Allow either Codex CLI or Ollama for both creative explanations and Marathi narration. No hardware purchase or live credentials are prerequisites for mocked tests. |
| [Phase 3 · LangGraph orchestration](phases/PHASE_3_LANGGRAPH.md) | 5 tasks | Run a batch through QA with durable pause and recovery. Prove one episode can wait while another finishes. |
| [Phase 4 · Bounded recovery](phases/PHASE_4_RECOVERY.md) | 5 tasks | Correct supported failures without overwriting human work or changing official facts. |
| [Phase 5 · Telegram monitoring](phases/PHASE_5_TELEGRAM.md) | 5 tasks | Provide private progress updates and limited controls. Transport failure must leave production progress intact. |
| [Phase 6 · Dashboard and scheduling](phases/PHASE_6_DASHBOARD.md) | 6 tasks | Display local production status and resume scheduled work without duplicate workers. |

## Delivery sequence

Phase 0 defines the contracts and handover. Deliver one testable change at a time. The first unattended batch is the Phase 3 milestone. Remote monitoring arrives in Phase 5. Scheduling is opt-in in Phase 6.

For the final rehearsal, use synthetic episodes A and B. A has no answer key and waits for a person. B has a valid key. Simulate an unavailable provider, recover using an allowed alternative, interrupt rendering and restart. B must finish QA once, with its original answer and review obligations intact. Check a redacted alert and matching dashboard totals. No uploads or approvals.

## Boundaries

No automatic publishing, buying credits, downloading models, arbitrary PDF-to-question inference or changing human verification. Imported videos keep their existing import and QA route. Preserve manual defaults and existing CLI behavior throughout.
