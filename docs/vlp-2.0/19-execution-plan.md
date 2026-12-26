# 19 — VLP 2.0 execution plan (start here)

## Current controlling checkpoint — 25 Dec 2026

### Mandatory Educational Depth and Adaptive Video Duration (26 Dec 2026 overlay)

No new sprint is created and completed development is preserved. Across the remaining
applicable work (**Depth Profiles**, **Pedagogy Planner**, **Teaching Bank**, **lesson
composition**, **narration**, **assessment**, **optional LLM orchestration**, and
**Dashboard workflows**):

- Videos typically range from **3–6 minutes (180–360s)** and **may exceed 6 minutes** when
  educationally justified by concept complexity, syllabus weight, source length, worked
  demonstrations, or independent practice.
- Include sufficient complete passages, poem stanza explanations, worked examples, and
  unseen independent practice according to the concept's complexity — never truncate
  essential teaching content to hit a cap and never add filler padding to reach a minimum.
- Verify through **actual generated videos** during the existing qualification phase
  (`st-1-1`, `st-1-2`, `st-2-2`, plus representative grammar, Maths, English, and IQ
  lessons).

Follow the [mandatory lifecycle integration and execution order](20-educational-quality-wiring.md#mandatory-lifecycle-integration-and-execution-order--25-dec-2026) and the [retrospective wiring audit on `6c73cec`](20-educational-quality-wiring.md#retrospective-wiring-audit--25-dec-2026-baseline-6c73cec). Baseline `main` is **`6c73cec`** (synced with `origin/main`), which includes Milestone 1 (`fd4e327`), Milestone 2 (`ab3f5b6`), generalized new-series auto-prep (`11c8fbc`), and the video-quality benchmark pass (`6c73cec`). Do not repeat completed work, create duplicate engines, or introduce a new sprint.

Remaining execution order (scoped approval required before runtime changes):
- **Order 2 (done):** Retrospective five-dimensional wiring audit on `6c73cec` with concrete bug findings and integration gaps.
- **Order 3 (pending approval):** Remaining educational quality and capability integration across existing modules:
  - *Automatic Lesson Prep:* Default objective + optional style flow; connect Source Master, `source_intelligence`, objective ledger, question mapping, `teaching_bank`, `subject_strategies`, and `lesson_prep`; fix `prep.js` 1-based vs 0-based MCQ key lookup (`populated fields marked Missing`) and `prep_workspace.py` `"Available & verified"` wording when no questions are mapped; move manual teaching fields into an optional Advanced Content Editor; surface `initialize_series_for_preparation()` failures instead of `contextlib.suppress(...)`.
  - *Teaching styles & semantic scene orchestration:* Add a teaching-style registry (auto-recommendation + whiteboard, visual concept learning, storytelling, exam coaching, quiz, contextual hybrid) that changes teaching structure, narration, visuals, and animation (not just theme); extend scene planning for contextual illustrations, verified crops, reusable characters, semantic concept animations, and subject-specific layouts where supported; explicit semantic narration-to-visual cue associations; solving guidance before answer reveal; independent practice and revision; respect documented deferrals.
  - *Dashboard & existing-video upgrades:* Wire into Lesson Prep, Planner, Library, Batch, and chunk workflows with preview, style/theme/voice controls, Rebuild & Re-render, render-only, selective scene/audio regeneration, QA-only revalidation, revision preservation, and stale-approval invalidation — without terminal commands for normal workflows.
  - *Platform-wide integration:* Apply the shared architecture across existing and newly discovered supported series (Marathi, English, Mathematics, IQ).
- **Order 4–5 (after Order 3):** Upgrade existing `st-2-2 विरुद्धार्थी शब्द` via the real Dashboard workflow (baseline `final(8).mp4` and latest refined preview where available); capture unique-scene contact sheets, animation-stage evidence, timestamps, static-scene analysis, capability utilization report, renderer-consumption proof, and actual Marathi listening verification.
- **Order 6 (owner acceptance):** Owner accepts improved benchmark before bulk production or bulk upgrades.
- **Order 7 (Steps I–J qualification):** Reconcile remaining objectives and qualify supported series (Marathi, English, Maths, IQ).

Release remains blocked. Preserve local edits, verified sources, reviewed teaching content, dependency limits, CI workflows, and human-only gates (`signoff`, `approve`, `upload`, crop verification).


**Mandatory integration gate (24 Dec 2026):** Follow the [architecture integration and traceability gate](20-educational-quality-wiring.md#mandatory-architecture-integration-and-traceability-gate-all-eq-packages). EQ-00 must inventory all earlier components and requirements, trace actual callers/consumers and establish end-to-end evidence; each package must prove upstream/downstream wiring. No isolated feature completion or duplicate engines.


## Current integration direction — 24 Dec 2026

Current execution overlay: [20 — EQ-00–10](20-educational-quality-wiring.md) supersedes historical start instructions, not requirements or gates. Start read-only EQ-00; runtime approval remains separate. Execution order (24 Dec 2026): the owner's six tasks in the [owner execution sequence](20-educational-quality-wiring.md#owner-execution-sequence-controlling-order--24-dec-2026) control; EQ packages are a cross-cutting gate, and EQ-00 is the read-only audit inside Task 1.


## Sprints 13-18 local review (23 Dec 2026)

Main f74eb1c contains Sprint 14-18 packages. The earlier status below is historical. Phase A and production exit evidence remain open. Use [the live checkpoint](../NEXT_TASK.md) and [local verification](../autopilot/PROGRESS.md).

[Index](README.md) · [Live next task](../NEXT_TASK.md) · [Delivery roadmap](14-implementation-roadmap.md) · [Transferred requirements](phase-a/11-sprint-13.4-roadmap-consolidation.md) · [Decisions](16-risks-and-decisions.md)

**Updated 22 Dec 2026; reviewed main `a1f9ec53`.** Owner requested an unambiguous execution plan following Sprint 13.4. This document translates approved sequencing into work packages, entry/exit checks and a repeatable agent handoff; it does not approve unapproved designs, dependencies, source use, runtime work, or release. The existing requirements, human gates and acceptance criteria control. No new numbered sprint is introduced.

## 1. What to start now

**Current action: Phase A readiness / pre-Sprint 14.** Sprint 13–13.4 documentation is delivered, not Phase A acceptance. Sprint 14 is the next implementation sprint; do not start standalone 11 or 12, restart completed Sprint 10 or rerun the Phase A documentation project.

| Stage | Current state | Start only when |
|---|---|---|
| Phase A (13–13.4) | Docs delivered; readiness OPEN | Start read-only preflight and evidence collection now |
| B / Sprint 14 | BLOCKED, implementation approval pending | Phase A scoped entry checklist complete, green baseline and explicit owner approval |
| C / Sprint 15 | NOT STARTED | Sprint 14 exit accepted, D8 layouts approved and visual scope approved |
| D / Sprint 16 | NOT STARTED | Sprint 15 exit accepted; D6 PoC/adoption/dependencies separately approved where applicable |
| E / Sprint 17 | NOT STARTED | Sprint 16 exit accepted; D7 integrated editor design and phase implementation approved |
| F / Sprint 18 | NOT STARTED | Sprint 17 exit accepted; QA/release validation scope approved; final release decision separate |

Read the live [NEXT_TASK](../NEXT_TASK.md) and [progress](../autopilot/PROGRESS.md) on latest main: this table is the initial snapshot, update it as evidence/approvals change. If a later agent sees newer code or approval, reconcile instead of blindly replaying tasks. Code wins over outdated docs, signed-off decisions govern scope. The roadmap owns sequence; this plan owns how to start, execute, stop and hand off; phase specs own technical requirements; progress and evidence records own actual status.

## 2. Start-of-session protocol (all agents, every sprint)

1. Locate the existing VLP checkout; run `git status --short`, `git diff`, `git diff --cached`, `git branch --show-current`, `git rev-parse HEAD`, and `git fetch origin` then compare `origin/main`. Inspect untracked files separately; preserve owner edits, local source library, secrets and outputs. Do not reset/stash/delete or switch branches with unrelated work without agreement. If checkout/network is unavailable, report it; read-only repo inspection can continue, no local test or implementation claim.
2. Read [AGENTS](../../AGENTS.md), [root README](../../README.md), [active task](../NEXT_TASK.md), [VLP 2.0 index](README.md), this plan, [handoff](17-development-handoff.md), [decisions](../autopilot/DECISIONS.md), [known issues](../autopilot/KNOWN_ISSUES.md), [learning method](../engineering-learning/README.md) and the active phase's specifications below. Reconcile the ledger with real code/test/remote state. Record base SHA, branch and working tree status.
3. Recheck the previous phase gate, approval reference, applicable input/rights/source evidence and tests. If no runtime approval, do only read-only investigation, scope/design proposal and permitted evidence collection. Clearly distinguish ready for owner review from authorized for production code. Do not wait for unrelated exams if Wave 1 scope is verified; do not call blocked topics qualified. Receive exact approval of the implementation scope and unresolved decisions; do not invent approvals or force tests to pass.
4. Run existing baseline verification before production changes (commands below). If red, reproduce, isolate, propose a minimal approved stabilization task; never mix unrelated fixes into a feature package, hide a regression or change product decisions just to get green. Production/security/data-integrity blockers may be addressed as authorized exceptions. Once green and approved, use an owner-agreed implementation branch based on reviewed main. The historical `sprint-10` standing push rule does not extend to 14–18. No assumed commit/push permission for runtime work.
5. Follow Learn by Building: explain the business problem and existing code flow with Java/Spring Boot analogies; give design exercise and wait for the owner's attempt/review; then propose alternatives, concrete file boundaries, acceptance tests, risks and focused implementation prompt. Reuse approved prior work; do not repeat settled design decisions or ask for already recorded approvals.
6. Execute the first incomplete **authorized** work package in the current sprint. Package labels below are checklist IDs, not new sprints; dependencies indicate order, not authorization. Test new behavior plus negative paths and existing contracts; demonstrate real outputs when required. Record failures, reviewer/approval, remaining evidence, exact next package. If interrupted, another agent resumes from the recorded checkpoint, not the beginning.
7. On exit, run full verification, review the intended diff, update ledgers, handoff and NEXT_TASK, present evidence and obtain phase acceptance before starting next sprint. Commit/push only with explicit owner authorization for this scope, never force-push, never bypass CI or change workflows. Verify the remote SHA and actual CI. Red/queued/unavailable CI is not a pass.

Baseline/final commands (run in actual checkout, with existing project environment):

```bash
python -m pip install -e ".[youtube,sources,dev,orchestration]"
vlp doctor
ruff check src tests
mypy src/vlp
pytest -q
```

Use existing affected Node DOM suites for dashboard changes, as specified in [testing strategy](15-testing-strategy.md); report actual outputs/exit codes, environment and revision. Do not add dependencies without D6 approval. Keep local-first, deterministic, backwards-compatible behavior; no paid cloud AI, no unapproved external processing, no source YAML/content/workflow change, never run human signoff/approve/crop verify/upload gates on the owner's behalf.

## 3. Pre-Sprint 14 entry checklist

Use the detailed [Sprint 14 readiness gate and prompt](phase-a/06-phase-b-readiness-prompt.md) as normative. Mark each item with evidence or BLOCKED, not a guessed pass.

| ID | Action, in order (independent read-only checks may overlap) | Required exit evidence / owner action | Current status |
|---|---|---|---|
| A-READY-01 | Reconcile repo and verify baseline | Base SHA, clean/reconciled working tree; full verified baseline; resolve or investigate existing red CI | BLOCKED: theme assertions below; local checkout unavailable |
| A-READY-02 | Select Wave 1 real pilots and independently verify R-11.1/2 exam configuration and required resources; applicable R-11.3 objectives and prerequisites | Exact authority, exam/level/preparation/admission, paper/section/subject/medium, edition, objective and source/rights; record blockers, resolve affected S10-05 | OPEN |
| A-READY-03 | Confirm Q133 source-mode and bank eligibility; P5a/b/c plus independent maths/Marathi poetry and prose/English/science pilots | Owner-approved per-objective modes, verified IQ syllabus PDF and concept/rule bank, original assessment validation and official key rules, approved strategy scope; missing textbook N/A only where eligible | OPEN |
| A-READY-04 | Collect matched voiced legacy A before engine edits; reconcile Q132/Q133 uploaded-video evidence | Source/revision/config/lesson JSON/QA/chunks/voice evidence, reproducible measurements and teacher/reference review; or owner-approved pinned legacy capture plan with BLOCKED comparison; no actual audio pass without listening/transcript checks | OPEN |
| A-READY-05 | Resolve relevant Sprint 10 transition checks (R-10.4, S10-01/02/03/05); review Phase A storyboard direction, lesson/quality/schema decisions | Owner approves Wave 1, V2-D4 depth/rubric, V2-D5 schema, Q132/Q133 contracts and scoped Phase A acceptance. Review storyboard direction/R-10.4 now; V2-D8 layout adoption before Sprint 15, D6 only before any PoC/dependency adoption. S10-02 real crop proof remains a 15 gate; preserve applicable non-waivable evidence; scope-specific deferrals only with recorded owner approval and residual risks | OPEN |
| A-READY-06 | Prepare focused Sprint 14 work package and review learning design | Owner confirms Phase A scoped exit and approves Sprint 14 implementation on reviewed revision; record scope and approved decisions in ledger | NOT AUTHORIZED |

No real content generation or production implementation on unsupported/missing required source evidence. If applicable evidence is unavailable, report the exact blocking item and ask for only what the owner must supply; explicit synthetic fixtures may test mechanics within subsequently approved scope, never certify real coverage. Scope approval may permit qualifying verified independent Wave 1 work while other scopes remain blocked, not omit independent strategies or claim all-exam release. A pinned comparison remains BLOCKED until actual matched voiced evidence is obtained.

### Existing CI blocker — preflight stabilization (not a new sprint)

GitHub Actions [run 51132916325](https://github.com/PrashantSury/video-lesson-pipeline/actions/runs/51132916325) on `a1f9ec53`: Ruff and mypy passed on Windows/Linux × Python 3.11/3.12; pytest failed in all four jobs with the same two tests in `tests/test_render_looks.py`:

- `test_switching_theme_changes_every_chunk_hash`: expected default `chai_hybrid`, actual `whiteboard`.
- `test_render_and_chunks_accept_theme_and_reject_unknown`: dry-run expected `chai_hybrid`, actual `whiteboard`.

The preceding [run 51129560805](https://github.com/PrashantSury/video-lesson-pipeline/actions/runs/51129560805) on `116ea5e` also failed on all four jobs; its inspected Windows 3.11 log shows the identical two assertions. Sprint 13.4 changed only Markdown, so this is an existing baseline blocker, not evidence of a regression from the consolidation. Root cause and intended default are still unconfirmed. Reproduce locally, trace existing default/series/theme precedence and fixtures, obtain owner's intended contract if ambiguous, propose the smallest code/test/config correction within authorization (no wholesale theme change), run focused and full suites and verify all CI jobs. Do not weaken assertions or silently switch the default. Record resolution of V2-PREFLIGHT-01 in [known issues](../autopilot/KNOWN_ISSUES.md). Read-only evidence collection can continue in parallel; do not start production features against an unresolved red baseline.

## 4. Implementation packages (ordered within each approved sprint)

Each package begins with an approved focused plan. Module names in roadmap/handoff are starting points; verify actual code paths rather than creating duplicate services. Test and document incrementally; finish gates below before moving to the next phase. The full requirements, Q132/Q133 and inherited R-11/12 acceptance exercises remain mandatory in owning phases.

### Sprint 14 / B — Educational Content Intelligence (P0)

Read [B prompt](phase-a/06-phase-b-readiness-prompt.md), [functional requirements](04-functional-requirements.md), [content intelligence](06-content-intelligence.md), [subject architecture](08-subject-exam-architecture.md), [scene schema](11-editable-scene-schema.md), [Q132](phase-a/09-sprint-13.2-video-audit.md), [Q133](phase-a/10-sprint-13.3-syllabus-driven-content.md). Entry: §3, accepted Phase A, approved B scope.

| Package | Delivery order and tangible evidence |
|---|---|
| B1 | Reuse exam/source/profile registries and D36; objective ledger and source-mode resolver, honest missing/unsupported/conflict states, approved typed provenance and backward-compatible schema. Test multi/single/nested paper, edition, alias, N/A, old JSON and no-textbook positive/negative fixtures. |
| B2 | Implement approved independent subject strategy and teaching-unit contracts; ordered poetry/prose fidelity, contextual language, mathematics worked steps, science concept/process, IQ strategy and practical/non-numeric mechanics. Validate rules/solutions, original seeded questions and official keys separately. |
| B3 | Build rich pedagogical plan, examples, misconception/practice/reasoned answer and recap appropriate to each objective. Source-unit coverage, beat budgets, semantic cues and visual intent; profile-aware duration/legacy QA; minimal approved Planner depth selection. |
| B4 | Integrate educational QA, provenance/fingerprint checks, offline deterministic fallback, cross-subject B-content pilots and teacher review against A/pinned baseline. No new renderer, generated illustrations, general dashboard redesign, or editor. Optional local model experiment only after specific approval. |

**Exit:** Phase B rubric/depth/provenance and Q132/Q133 semantic checks pass on approved scope, B-content and objective ledger documented; reviewer accepts independent subject content and blocked cases are visible. Comparative graduation remains blocked if A unavailable. Existing lesson JSON and renderer preserved; full tests and owner acceptance. Hand off scene and visual-intent contract to C. Inherited R-11.3/4 content evidence attached.

### Sprint 15 / C — Visual Intelligence (P0)

Read [visual intelligence](07-visual-intelligence.md), [design system](09-learning-studio-design-system.md), [storyboards](phase-a/03-storyboard-previews.md). Entry: B accepted, D8 approved, actual source/rights and scoped R-11.1/2 for new wave; human crop verification for real assigned crops (S10-02).

| Package | Delivery order and tangible evidence |
|---|---|
| C1 | Asset registry, source/page/bounds/rights/review state; integrate existing cropping and mapping, deterministic concept-to-figure matching with uncertain/missing assets surfaced. |
| C2 | Original diagrams/geometry and relevant visual models from semantic data, independent subject strategies (including IQ, language, science, maps/timelines, practical); truthful labels and golden tests. |
| C3 | Approved contextual layouts independent of cosmetic theme; integrate actual assets in rendered B-visual frames, readable typography, crop placement and visual intent trace; no unnecessary image quotas. |
| C4 | Compare real frame/contact sheet evidence, cross-subject Wave 2 scoped verification and visual pilots; teacher review and regression (including wrong/invisible/rejected crop). |

**Exit:** actual intended verified crop is visible, original diagrams are accurate, relevant visual needs met or explicitly blocked, layout legible and legacy pipeline intact; R-11.4/5 visual evidence, full tests and owner acceptance. Hand off asset/layout contract to D; do not implement animation/editor here.

### Sprint 16 / D — Rich rendering and animation

Read [technology evaluation](10-technology-evaluation.md), [PoC plan](phase-a/04-technology-poc-plan.md), [scene schema](11-editable-scene-schema.md), [benchmark](13-video-quality-benchmark.md). Entry: C accepted, D6 approval before adopting any new technology/dependency; scoped Wave 2 sources and visual rights verified.

| Package | Delivery order and tangible evidence |
|---|---|
| D1 | Compare existing renderer with approved candidates (e.g. FFmpeg, HyperFrames, Manim) on identical representative scenes; licence, Windows/Linux CPU, Devanagari, timings, incremental rendering/fallback; owner selects approach based on evidence, not popularity. |
| D2 | Add approved editable timelines/cues, progressive explanation, timed practice → reveal → rationale; stable readable states and voice/caption synchronization without arbitrary padding. Keep compatible renderer fallback. |
| D3 | Actual voiced G1b and pronunciation/sync/semantic cue checks; approved local ASR/TTS PoC only where authorized; real C-voiced comparative pilots across numeric/non-numeric strategies, including IQ, language and practical. |
| D4 | Verify timing/cache/resume, fallback and measured resource use; teacher review of real outputs, R-11.4/5 audio/animation evidence. |

**Exit:** actual C-voiced render/cue/voice evidence and accepted PoC outcome, no false audio pass, fallback and changed-chunk contracts tested, owner acceptance. Hand off stable scene/asset/cue/renderer/config fingerprints to E.

### Sprint 17 / E — Editable production workflow and dashboard

Read [dashboard integration](12-dashboard-integration.md), [scene schema](11-editable-scene-schema.md), [complete transferred editor contract](phase-a/11-sprint-13.4-roadmap-consolidation.md), [original 12.1–3 spec](../autopilot/sprint-12/README.md). Entry: B–D contracts accepted, D7 design/implementation approved. Only one editor, using existing Planner Concept B and Chunks QA.

| Package | Delivery order and tangible evidence |
|---|---|
| E1 | Former 12.1: guarded per-slide API, revision/lock/no-op/conflict checks, allowed fields, core text/MCQ/narration editor, actual changed-chunk-only rendering/restitch, artifact refresh and approval invalidation. |
| E2 | Former 12.2: remaining supported kinds and deterministic quick actions; read-only source/figure evidence, approved constrained asset/layout controls, storyboard/preview and Planner return preserving context; unsupported types read-only. |
| E3 | Former 12.3: manual-edit persistence across retries/resume/regeneration, render/voice/theme provenance, cache dependency and mismatch/recovery tests, fresh QA after changes. |
| E4 | R-11.6: end-to-end dashboard UX/accessibility, sources/syllabus coverage and honest blockers, search/filter/pagination/bulk, errors/loading/recovery, responsive/keyboard review and full supported workflow regression. |

**Exit:** full migrated 12.1–3 and R-11.6 implementation evidence; edit one scene and re-render only dirty chunk(s), preview/restitch actual artifacts, preserve manual changes and old lesson compatibility. No insertion/deletion/reordering or human gate changes unless separately approved. Full tests and owner acceptance; hand off release evidence to F.

### Sprint 18 / F — All-exam QA and production readiness

Read [testing strategy](15-testing-strategy.md), [benchmark](13-video-quality-benchmark.md), [inherited release checklist](../autopilot/sprint-11/RELEASE_CHECKLIST.md), [R-11 evidence ledger](../autopilot/sprint-11/PROGRESS.md). Entry: B–E accepted; approve full validation scope. No separate Sprint 11/12 activation.

| Package | Delivery order and tangible evidence |
|---|---|
| F1 | Full configured exam/level/paper/applicable subject/assessment/objective reconciliation (R-11.1–3), verified sources and mode/rights evidence including legitimate textbookless IQ, explicit N/A/BLOCKED, no inflated denominator. |
| F2 | All representative voiced A/B/C teacher comparisons and Q132/Q133, G1a/G1b–G7, visual/source-unit/assessment fidelity and legacy/editor regression (R-11.4–6, 12.1–3). |
| F3 | Measured workload/performance and recovery; security, path/provider/credentials/provenance/human gates, mock publish/duplicate/retry behavior; full CLI/dashboard/source and CI regression (R-11.7–9). |
| F4 | Installation/onboarding, backup/restore/recovery, operator documentation/learning/handover (R-11.10), known limitations and final release review. |

**Exit:** all applicable verified scope, representative real evidence, full mandatory acceptance and green CI, explicit owner release decision. Scoped residual-risk decision cannot be represented as universal qualification. Episode verification/signoff/approve/upload remain separate human-controlled actions.

## 5. Checkpoint and next-agent handoff

Use approved [progress ledger](../autopilot/PROGRESS.md), inherited ID ledgers, [handoff](../autopilot/HANDOVER.md), [VLP handoff](17-development-handoff.md), [NEXT_TASK](../NEXT_TASK.md), decisions, known issues and learning notes. Update after each meaningful part and before any interruption; no duplicate independent task trackers.

Record one actionable checkpoint in NEXT_TASK:

```text
Phase / sprint / package:
State: NOT STARTED | BLOCKED | READY FOR REVIEW | AUTHORIZED | IN PROGRESS | IMPLEMENTED (review pending) | ACCEPTED
Owner authorization (reference, scope, date; none if pending):
Base / branch / HEAD / remote SHA / working tree changes:
Completed IDs and files, inherited requirements and evidence:
Tests (command, environment, outcome); manual/teacher evidence and limitations:
Open blockers, exact affected scope, owner input needed:
Next concrete action, phase-exit gate status:
```

Scope-level evidence statuses (PASS/FAIL/BLOCKED/NOT TESTED/evidenced N/A) are separate from implementation status. ACCEPTED requires actual required evidence and owner review; phase advancement requires previous accepted exit and next approved scope. Do not change the next task to a later sprint merely because code exists or the owner says "continue"; reconcile evidence first. If blocked, record why and proceed only with explicitly permitted independent readiness work. Do not change learning status based on test results alone.

## 6. Copy-ready start instruction

For any new Codex/agent session, the owner may say simply **"Continue the next authorized VLP 2.0 task from docs/NEXT_TASK.md and docs/vlp-2.0/19-execution-plan.md."** To start the next sprint, use this same instruction with the sprint number; first reconcile all entry gates, present exact missing approvals/evidence or focused proposal, then implement only the authorized package. Do not jump to 11/12 or another phase; if Sprint 14 is still blocked, complete preflight/readiness first. Existing Sprint 14 prompt is the specific implementation brief **after** entry approval. For later sprints derive the focused prompt from the relevant packages and full linked contracts, not from guessed functionality.
