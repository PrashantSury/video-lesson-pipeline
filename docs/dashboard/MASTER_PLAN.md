# Dashboard delivery plan

The goal is a local workstation for inspecting production, finding failed work and reviewing the correct episode before a person acts. Keep Python, existing workflow services, SQLite and native browser modules. No frontend build, CDN or additional runtime dependency.

| Stage | Outcome | Gate |
|---|---|---|
| 1–4 | Shell, themes, snapshot Board, sample review views and local health | Preserve existing interactions and separate examples from real results |
| [5](phases/PHASE_5_INTEGRATION.md) | Read-only media and production data | Every production view distinguishes missing, stale and verified data |
| [6](phases/PHASE_6_UI_UX.md) | Navigation, accessibility and review productivity | Complete a review with keyboard and narrow screen |
| [7](phases/PHASE_7_OPERATIONS.md) | Live status and bounded workflow controls | Duplicate workers and accidental state transitions are prevented |
| [8](phases/PHASE_8_PRODUCTION.md) | Release validation | Evidence for safety, scale, packaging and end-to-end behavior |
| [9](phases/PHASE_9_STUDIO.md) | PDF sources, bulk/single topics, offline generation, workflow progress and guarded publishing | Approval stays terminal-only; publishing is opt-in, private/unlisted and hash-bound |

Prioritize 5A, 5B, 5C and 5F together so media, QA and episode identity agree. Follow with 5D and 5E. Establish accessible components before adding live updates. Test guardrails at each stage. Release acceptance requires explicit evidence, including documented skips and residual risks.

Scope excludes automated approval, signoff, figure verification, external processing and editing generated artifacts directly. Publication is in scope only as the narrow Phase 9E policy (owner decision D-2): off unless the server starts with `--enable-publish`, private or unlisted only, terminal-approved and hash-matched episodes only, behind a dry-run preview and typed confirmation (see [SECURITY.md](SECURITY.md)). Keep the existing CLI and planner usable independently. If a new view regresses, keep its controls unavailable and preserve the underlying CLI workflow.
