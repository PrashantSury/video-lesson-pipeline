# 14 — Implementation roadmap

## Current integration direction — 24 Dec 2026

Current post-implementation integration order is EQ-00–10 with subpackages in [20](20-educational-quality-wiring.md), within existing Sprints 13.3–18. No new sprint; historical status below is not current.


[Index](README.md) · **P0 & Sprint 13–18 mapping approved by owner (22 Dec 2026).** Phase A documentation (Sprint 13 + 13.1 + 13.2 + 13.3 + 13.4) is **complete; evidence/sign-off pending** ([deliverables](phase-a/README.md)); Phases B–F await phase-gate sign-off.

**Execution:** use [19 — Execution plan](19-execution-plan.md) for the immediate preflight, ordered packages, exact entry/exit and checkpoint protocol. [NEXT_TASK](../NEXT_TASK.md) is the live pointer. This roadmap does not authorize starting runtime work.

## Sprint numbering

Sprints 8–10 retain completed history. **Owner removed Sprints 11 and 12 as standalone milestones on 22 Dec 2026.** All their requirements transfer into Phase A readiness and B–F per [consolidation map](phase-a/11-sprint-13.4-roadmap-consolidation.md). Original specifications remain historical acceptance records, not separate dependencies. VLP 2.0 phase numbers remain 13–18:

| Phase | Sprint | Priority | Status |
|---|---|---|---|
| A — Architecture and quality baseline | Sprint 13 + 13.1 + 13.2 + 13.3 + 13.4 | P0 | **Docs complete; readiness blocked** ([phase-a/](phase-a/README.md)) |
| B — Educational Content Intelligence | Sprint 14 | P0 | Blocked pending readiness gate ([prompt](phase-a/06-phase-b-readiness-prompt.md)) |
| C — Visual Intelligence | Sprint 15 | P0 | Planned |
| D — Rich rendering and animation | Sprint 16 | P1 | Planned |
| E — Editable production workflow | Sprint 17 (integrated editor + UX) | P1 | Planned |
| F — QA and production readiness | Sprint 18 | P1 | Planned |

## Phases

### Phase A — Architecture and quality baseline (P0, Sprint 13)
- **Objectives:** confirm evidence, measure baseline, agree quality targets and design direction.
- **Scope:** repository audit refresh; reference video confirmation and narration analysis; same-topic baseline renders; educational quality rubric; storyboard previews; technology PoC plan; pilot selection.
- **Out of scope:** production feature code, new dependencies.
- **Dependencies:** owner confirms applicable official syllabus and sources across subject strategies; reference identity confirmed.
- **Deliverables:** baseline report with Version A measurements, rubric, storyboards, pilot list.
- **Proposed modules:** analysis scripts under a scratch/output folder only.
- **Acceptance:** scoped verified configuration/resource readiness (former R-11.1/2; applicable topic/prerequisite mapping from R-11.3) before 14, including Q133 modes; mandatory Sprint 10 transition checks, matched voiced A baselines for Wave 1 or owner-approved pinned legacy capture plan with blocked status; rubric and strategy scope agreed. Other waves verify required evidence before their own generation, all-exam closure in 18.
- **Testing:** measurement scripts reproducible; no production code change.
- **Risks:** missing references; no teacher reviewer available.
- **Effort:** small–medium (estimate; not measured).
- **Exit:** owner approves baseline, rubric and Phase B scope.
- **Demo:** side-by-side baseline vs reference frames.

### Phase B — Educational Content Intelligence (P0, Sprint 14)
- **Objectives:** richer, source-backed lesson content.
- **Scope:** Subject Strategy Registry, pedagogical templates, concept coverage, worked examples, exam questions, depth profiles, provenance, maths/reasoning checks, objective source-mode resolver and banks (Q132/Q133), inherited R-11.3 content coverage and R-11.4 content pilots. Each new wave first verifies R-11.1/2 for its scope.
- **Out of scope:** new visuals, animation, editor UI.
- **Dependencies:** Phase A readiness/rubric; exact verified pilot profiles, actual applicable resource evidence, approved strategy/source-mode/schema; no separate legacy sprint dependency.
- **Deliverables:** content engine producing Version B content (without new visuals), depth profiles in Planner (minimal).
- **Proposed modules:** extend `exam_outline.py`, `exam_lesson.py`; new strategy/template files.
- **Acceptance:** pilot lessons meet depth rubric targets; existing lessons unchanged unless regenerated; provenance on every block.
- **Testing:** unit tests per template, compatibility tests, benchmark B-content comparison.
- **Risks:** deterministic limits on prose subjects.
- **Effort:** medium–large.
- **Exit:** teacher review accepts cross-subject pilot content; registry denies unknown/unsupported mappings; no claimed syllabus coverage without evidence.
- **Demo:** before/after independent maths, language, reasoning and science strategies; add practical/non-numeric fixture.

### Phase C — Visual Intelligence (P0, Sprint 15)
- **Objectives:** relevant visuals appear automatically.
- **Scope:** asset registry, concept-to-figure matching, automatic permitted textbook figure integration, original IQ/subject-specific geometry/diagrams, contextual layouts, actual frame validation, R-11.4 visual pilots and R-11.5 visual polish (typography/readability/theme/crops).
- **Out of scope:** animation timelines, new upload/crop tools.
- **Dependencies:** Phase B scenes; human crop verification (S10-02).
- **Deliverables:** Version B videos with visuals.
- **Proposed modules:** extend `image_mapping.py`, `visual_assets.py`; new diagram module.
- **Acceptance:** every assigned verified figure is visible in its intended scene; uncertain matches flagged.
- **Testing:** `trace_assets` on rendered frames, golden images for diagrams.
- **Risks:** few verified crops; rights limits.
- **Effort:** medium–large.
- **Exit:** visual coverage target met per subject, including poem, map, timeline, science and practical demo; real permitted crop traces.
- **Demo:** lesson with textbook figure and generated diagram.

### Phase D — Rich rendering and animation (P1, Sprint 16)
- **Objectives:** progressive visual explanation synced with narration.
- **Scope:** renderer PoC, scene timelines, progressive animation, sync, rendering adapters, incremental rendering, R-11.4 voiced pilots and R-11.5 audio/pronunciation/animation polish. Test relevant reliability/security/compatibility boundaries throughout.
- **Out of scope:** replacing the renderer without PoC approval.
- **Dependencies:** Phase C; technology decision.
- **Deliverables:** Version C videos; PoC report.
- **Acceptance:** cue timing within tolerance; existing renderer still works as fallback.
- **Testing:** frame timing, compatibility, performance.
- **Risks:** performance on Windows CPU; Devanagari in browser rendering.
- **Effort:** large.
- **Exit:** owner accepts PoC outcome.
- **Demo:** animated teaching beats across numeric, language, science and practical/social studies examples; actual voiced sync.

### Phase E — Editable production workflow (P1, Sprint 17)
- **Objectives:** edit scenes in the dashboard without losing work.
- **Scope:** single integrated Slide Editor foundation, supported kinds, deterministic quick actions, Planner/Chunks QA edit and return, source/figure review, storyboard preview, authorized asset/layout changes, scene revisions, selective re-render, manual correction persistence, render/voice provenance, syllabus coverage dashboard/blocked status, end-to-end dashboard UX/accessibility/pagination/bulk/recovery (former 12.1–3 and R-11.6). See [complete migrated editor contract](phase-a/11-sprint-13.4-roadmap-consolidation.md#3-sprint-17--one-integrated-editor-and-dashboard).
- **Out of scope:** slide insertion/deletion/reordering unless separately approved.
- **Dependencies:** approved Phases B–D scene/asset/cue/renderer contracts, V2-D7 Phase E design/implementation approval, existing chunk export/apply and dashboard, no standalone Slide Editor sprint.
- **Acceptance:** manual edits persist through regeneration; only changed scenes re-render.
- **Testing:** revision/stale-edit tests, UI tests.
- **Risks:** Phase E design approval pending, stale revision/voice/cache invalidation; preserve eligibility, protected source/metadata and approval gates.
- **Effort:** medium–large.
- **Exit:** edit → re-render → preview flow passes.
- **Demo:** edit one scene and re-stitch.

### Phase F — QA and production readiness (P1, Sprint 18)
- **Objectives:** reliable bulk production of rich videos.
- **Scope:** full all-exams closure of inherited R-11.1–5 and 11.7–10, R-11.6/editor regression, actual resource/syllabus/objective coverage, education/visual/audio/teacher quality, all applicable representative lessons, bulk/fetch/upload/index/render performance and reliability, security/mock publishing/human gates, CLI/dashboard/legacy regression and CI, installation/onboarding/backup/restore/operator handover. Reuse [release checklist](../autopilot/sprint-11/RELEASE_CHECKLIST.md) and evidence ledger.
- **Dependencies:** B–E.
- **Acceptance:** every configured exam/level/paper/applicable subject strategy has verified syllabus and objective ledger evidence, matched voiced pilots pass G1a/G1b–G7 and teacher review, bulk warnings accurate.
- **Effort:** medium.
- **Exit:** Sprint 18 closes inherited all-exam requirements; full universal release requires every applicable verified scope and mandatory acceptance pass, actual CI/manual/teacher evidence and explicit owner release decision. Scoped deferral cannot masquerade as universal qualification.
- **Demo:** bulk batch with QA report.

Minimum quality validation starts in Phase A and continues in every phase.

## Deferred, dependent and parallel items

| Item | Relation to P0 | Note |
|---|---|---|
| Sprint 10 owner review gates (R-10.4 storyboard, S10-01, S10-02, S10-05) | Parallel; S10-02 feeds Phase C | Human checks remain open |
| Inherited R-11.1–10 (all exams/polish) | Integrated | Wave 1 readiness, B–E staged evidence, F final closure |
| Inherited 12.1–3 (editor) | Integrated | E/17 one editor; F/18 final regression, not independent prerequisite |
| Dashboard follow-ups (Batch History review, Planner checks) | Parallel, low priority | Owner review only |
| Non-critical feature expansion | Paused | Until content foundation exists |
| Security, data-integrity, production-blocking fixes | Exception | Always allowed |


Sprint 13.1 is a P0 documentation/readiness correction, not code implementation. Check [review](phase-a/08-sprint-13.1-review.md), [coverage matrix](phase-a/07-syllabus-coverage-matrix.md) and [Sprint 14 gate](phase-a/06-phase-b-readiness-prompt.md). No later sprint is authorized solely by this correction.

## Sprint 13.2 actual-output refinements

[Evidence and Q132 acceptance contract](phase-a/09-sprint-13.2-video-audit.md) extend Phase A. B (14): source-unit/line/passage integrity, contextual explanation, strategy/objective-specific assessment, semantic cues and beat budgets; include both poetry/prose alongside independent non-language strategies. C (15): visual-intent/rights/placement/frame traces and meaningful teaching layout; D (16): stable readable states, actual voice/interaction timing and rationale reveal with approved renderer PoCs; E (17): edit/seek/evidence and selective rerender; F (18): cross-subject regression, matched A/B/C/teacher graduation. Keep original sequencing, scope and P0 priority, no production authorization inferred. Source/voice/QA for supplied examples remain unverified.

## Sprint 13.3 — Source-mode refinement (Phase A)

[Five-reference audit and Q133 contract](phase-a/10-sprint-13.3-syllabus-driven-content.md) clarify that an eligible syllabus-based lesson can be rich without a textbook. B (14) implements objective-based source-mode resolver, approved concept/rule bank, original generated question validation, classification/number/letter sequence fixtures and cross-subject content pilots; C (15) handles original IQ geometry/diagrams and appropriate crop traces; D (16) verifies progressive visual cues, actual voice and reasoned reveal; E (17) surfaces source mode/evidence/edits and selective re-render; F (18) proves all applicable verified scope via matched/blocked baseline handling and teacher evaluation. Owner must review scope, syllabus PDF, banks, evidence, rubric/schema and PoC approvals; no implementation authorized by docs. P0 sequence retained; former standalone 11/12 dependencies superseded by [13.4 consolidation](phase-a/11-sprint-13.4-roadmap-consolidation.md).

## Sprint 13.4 — Consolidation decision (owner-approved scheduling)

[Full 13-group traceability map](phase-a/11-sprint-13.4-roadmap-consolidation.md). Standalone Sprints 11 and 12 removed, no requirement dropped. Before 14: scoped exam/profile/source readiness (R-11.1/2). 14: content/coverage. 15–16: representative visual/voice teaching and polish. 17: complete integrated editor and dashboard UX. 18: full all-exams performance/security/regression/release/handover. Existing numbered requirements retained only as evidence IDs; original detailed specs and checklist remain open and linked. No new implementation authorization, no change to human gates or tool/dependency approvals.
