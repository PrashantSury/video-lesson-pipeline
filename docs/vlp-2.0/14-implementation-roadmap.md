# 14 — Implementation roadmap

[Index](README.md) · **P0 & Sprint 13–18 mapping approved by owner (22 Dec 2026).** Phase A documentation (Sprint 13 + 13.1 + 13.2 + 13.3) is **complete; evidence/sign-off pending** ([deliverables](phase-a/README.md)); Phases B–F await phase-gate sign-off.

## Sprint numbering

Existing numbers stay: Sprint 8–10 (done/implemented), [Sprint 11 — All Exams & Polish](../autopilot/sprint-11/README.md) (proposed), [Sprint 12 — Slide Editor](../autopilot/sprint-12/README.md) (proposed). VLP 2.0 phases map to **new** numbers:

| Phase | Sprint | Priority | Status |
|---|---|---|---|
| A — Architecture and quality baseline | Sprint 13 + 13.1 + 13.2 + 13.3 | P0 | **Docs complete; readiness blocked** ([phase-a/](phase-a/README.md)) |
| B — Educational Content Intelligence | Sprint 14 | P0 | Blocked pending readiness gate ([prompt](phase-a/06-phase-b-readiness-prompt.md)) |
| C — Visual Intelligence | Sprint 15 | P0 | Planned |
| D — Rich rendering and animation | Sprint 16 | P1 | Planned |
| E — Editable production workflow | Sprint 17 (builds on Sprint 12) | P1 | Planned |
| F — QA and production readiness | Sprint 18 | P1 | Planned |

## Phases

### Phase A — Architecture and quality baseline (P0, Sprint 13)
- **Objectives:** confirm evidence, measure baseline, agree quality targets and design direction.
- **Scope:** repository audit refresh; reference video confirmation and narration analysis; same-topic baseline renders; educational quality rubric; storyboard previews; technology PoC plan; pilot selection.
- **Out of scope:** production feature code, new dependencies.
- **Dependencies:** owner confirms applicable official syllabus and sources across subject strategies; reference identity confirmed.
- **Deliverables:** baseline report with Version A measurements, rubric, storyboards, pilot list.
- **Proposed modules:** analysis scripts under a scratch/output folder only.
- **Acceptance:** matched voiced A baselines for approved Wave 1 or pinned legacy capture plan with blocked status; subject/exam matrix audited; rubric and strategy scope agreed.
- **Testing:** measurement scripts reproducible; no production code change.
- **Risks:** missing references; no teacher reviewer available.
- **Effort:** small–medium (estimate; not measured).
- **Exit:** owner approves baseline, rubric and Phase B scope.
- **Demo:** side-by-side baseline vs reference frames.

### Phase B — Educational Content Intelligence (P0, Sprint 14)
- **Objectives:** richer, source-backed lesson content.
- **Scope:** Subject Strategy Registry, pedagogical templates, concept coverage, worked examples, exam questions, depth profiles, provenance, maths checks.
- **Out of scope:** new visuals, animation, editor UI.
- **Dependencies:** Phase A rubric; exam profiles.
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
- **Scope:** asset registry, concept-to-figure matching, automatic textbook figure integration, SVG diagrams, contextual layouts, visual validation.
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
- **Scope:** renderer PoC, scene timelines, progressive animation, sync, rendering adapters, incremental rendering.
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
- **Scope:** storyboard preview, Planner integration, Slide Editor enhancements, asset replacement, scene revisions, selective re-render, syllabus coverage dashboard and per-subject blocked/review status.
- **Out of scope:** slide insertion/deletion/reordering unless separately approved.
- **Dependencies:** Sprint 12 Slide Editor; Phases B–D.
- **Acceptance:** manual edits persist through regeneration; only changed scenes re-render.
- **Testing:** revision/stale-edit tests, UI tests.
- **Risks:** Sprint 12 not yet approved.
- **Effort:** medium–large.
- **Exit:** edit → re-render → preview flow passes.
- **Demo:** edit one scene and re-stitch.

### Phase F — QA and production readiness (P1, Sprint 18)
- **Objectives:** reliable bulk production of rich videos.
- **Scope:** automated educational checks, visual QA, audio QA, cross-subject pilots, batch generation, performance benchmark, regression, production docs.
- **Dependencies:** B–E.
- **Acceptance:** every configured exam/level/paper/applicable subject strategy has verified syllabus and objective ledger evidence, matched voiced pilots pass G1a/G1b–G7 and teacher review, bulk warnings accurate.
- **Effort:** medium.
- **Exit:** owner release decision; Sprint 11 all-exam validation must be completed before universal release; may run in parallel once approved.
- **Demo:** bulk batch with QA report.

Minimum quality validation starts in Phase A and continues in every phase.

## Deferred, dependent and parallel items

| Item | Relation to P0 | Note |
|---|---|---|
| Sprint 10 owner review gates (R-10.4 storyboard, S10-01, S10-02, S10-05) | Parallel; S10-02 feeds Phase C | Human checks remain open |
| Sprint 11 — All Exams & Polish | Deferred / dependent | Resolve registry/profile conflicts before qualifying affected content; validate across exams after content foundation and before universal release |
| Sprint 12 — Slide Editor | Dependent; can run in parallel if approved | Phase E builds on it |
| Dashboard follow-ups (Batch History review, Planner checks) | Parallel, low priority | Owner review only |
| Non-critical feature expansion | Paused | Until content foundation exists |
| Security, data-integrity, production-blocking fixes | Exception | Always allowed |


Sprint 13.1 is a P0 documentation/readiness correction, not code implementation. Check [review](phase-a/08-sprint-13.1-review.md), [coverage matrix](phase-a/07-syllabus-coverage-matrix.md) and [Sprint 14 gate](phase-a/06-phase-b-readiness-prompt.md). No later sprint is authorized solely by this correction.

## Sprint 13.2 actual-output refinements

[Evidence and Q132 acceptance contract](phase-a/09-sprint-13.2-video-audit.md) extend Phase A. B (14): source-unit/line/passage integrity, contextual explanation, strategy/objective-specific assessment, semantic cues and beat budgets; include both poetry/prose alongside independent non-language strategies. C (15): visual-intent/rights/placement/frame traces and meaningful teaching layout; D (16): stable readable states, actual voice/interaction timing and rationale reveal with approved renderer PoCs; E (17): edit/seek/evidence and selective rerender; F (18): cross-subject regression, matched A/B/C/teacher graduation. Keep original sequencing, scope and P0 priority, no production authorization inferred. Source/voice/QA for supplied examples remain unverified.

## Sprint 13.3 — Source-mode refinement (Phase A)

[Five-reference audit and Q133 contract](phase-a/10-sprint-13.3-syllabus-driven-content.md) clarify that an eligible syllabus-based lesson can be rich without a textbook. B (14) implements objective-based source-mode resolver, approved concept/rule bank, original generated question validation, classification/number/letter sequence fixtures and cross-subject content pilots; C (15) handles original IQ geometry/diagrams and appropriate crop traces; D (16) verifies progressive visual cues, actual voice and reasoned reveal; E (17) surfaces source mode/evidence/edits and selective re-render; F (18) proves all applicable verified scope via matched/blocked baseline handling and teacher evaluation. Owner must review scope, syllabus PDF, banks, evidence, rubric/schema and PoC approvals; no implementation authorized by docs. P0 sequence and Sprint 11/12 dependencies unchanged.
