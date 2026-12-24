# 04 — Functional requirements

## Current integration direction — 24 Dec 2026

Additional integration requirements EQ-02A/B/C: concept-family dispatch, manual/deterministic/optional local AI authoring, seven teaching styles plus mixed beat-level delivery, auto recommendation and overrides; EQ-05 tool PoCs and EQ-06 matched style benchmarks. Normative details and acceptance: [20](20-educational-quality-wiring.md).


[Index](README.md)

## Functional requirements

| ID | Requirement | Priority | Phase |
|---|---|---|---|
| FR-01 | Build a pedagogical plan per lesson: objectives, prerequisites, concept sequence, checks | P0 | B |
| FR-02 | Generate detailed explanations, real-life examples, worked examples, common mistakes, practice, answer explanations and revision from sources and templates | P0 | B |
| FR-03 | Offer content-depth profiles (below) chosen in the Planner | P0 | B |
| FR-04 | Keep source provenance for every generated content block | P0 | B |
| FR-05 | Validate arithmetic in generated examples and answers deterministically | P0 | B |
| FR-06 | Validate language-specific rules (e.g. Marathi spoken-number rules, poem integrity) | P0 | B |
| FR-07 | Discover textbook figures, register metadata (source, page, bounding box, rights, verification) | P0 | C |
| FR-08 | Match concepts to figures and place them automatically; flag uncertain matches for human review | P0 | C |
| FR-09 | Generate original SVG diagrams for mathematics, reasoning, science and timelines where useful | P0 | C |
| FR-10 | Confirm a figure is visible in its intended rendered scene | P0 | C |
| FR-11 | Subject Strategy Registry and Examination Profile Registry, config-driven | P0 | B |
| FR-12 | Teaching layouts independent of theme | P1 | C/D |
| FR-13 | Scene timelines with progressive animation and narration sync | P1 | D |
| FR-14 | Editable scene specification, backward compatible with lesson JSON v1/v2 | P1 | D/E |
| FR-15 | Storyboard preview, scene editing, asset replacement, revisions, selective re-render | P1 | E |
| FR-16 | Educational QA: coverage, depth, visual relevance, sync, maths correctness | P0 start, P1 complete | A–F |
| FR-17 | Bulk generation with per-lesson content and asset warnings | P1 | F |
| FR-18 | Estimate duration from narration, concepts, animation, examples and questions | P0 | B |
| FR-19 | Versioned verified syllabus objective ledger; block unsupported/ambiguous subject or edition; trace objective → scene → QA | P0 | B–F |
| FR-20 | Subject-specific pedagogy, assessment, visual and validation strategies, including practical tasks | P0 | B–F |
| FR-21 | Profile-aware duration QA with legacy compatibility and no filler/truncation | P0 | B |
| FR-22 | Syllabus coverage view in Planner/dashboard with honest denominators and per-subject blockers | P1 (coverage data P0) | B/E |
| FR-23 | Full verified applicable curriculum coverage and subject-level graduation before all-exams release | P0 release gate | F |

## Content-depth profiles

| Profile | Guidance range | Typical content |
|---|---|---|
| Quick Revision (`quick`) | ~3–5 min | Key ideas, relevant recall/application, recap |
| Standard Learning (`standard`) | ~5–8 min | Explanation, subject-appropriate illustration, practice/recap |
| Detailed Learning (`deep`) | ~8–12 min | Prerequisites, deeper explanation, varied demonstrations and practice |
| Masterclass (`masterclass`, future opt-in) | ~15–25 min | Extended treatment where required |

Ranges are configurable guidance, **not** targets. Duration follows educational need; never pad with repeated points or stretched pauses. A short complete topic may stay short with an honest note (existing behaviour).

## Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-01 | Local-first; no mandatory paid service or LLM |
| NFR-02 | Backward compatible: existing lesson JSON loads and renders unchanged |
| NFR-03 | Deterministic output for identical inputs |
| NFR-04 | Existing renderer remains the fallback |
| NFR-05 | Human approval gates unchanged; no automatic sign-off, approval or upload |
| NFR-06 | Runs on Windows (owner's machine), Linux; WSL where tools allow |
| NFR-07 | Correct Devanagari shaping and readable text on mobile screens |
| NFR-08 | Incremental rendering: unchanged scenes reused from cache |
| NFR-09 | No unauthorised third-party media |
| NFR-10 | No changes to `.github/workflows` without owner approval |

## Duration policy (Sprint 13.1 proposal; V2-D4 approval needed)

The Phase A rubric/readiness profile ranges above are the proposed canonical ranges (supersede prior illustrative ranges); masterclass is deferred until supported. Estimates use narration plus cues/pause budgets, not a minimum text quota. Sprint 14 must keep legacy lesson behavior for absent profile metadata and explicitly respect existing `short_complete`/`single_segment_over_target` exceptions; reconcile D39 segmentation and technical `duration_180_420s` with a versioned policy. Valid deep/standard lengths must not fail the old 420s ceiling solely due to the range; short complete content may pass documented exceptions, long content segments at objective boundaries, never padded/truncated. Still enforce actual technical limits and QA. Test boundaries 179/180/420/421s, a 600s deep lesson, invalid profile, short complete, and long indivisible segment. Record duration estimate, actual, profile and reason. Do not change approval gates.

## Sprint 13.2 evidence-derived requirements (proposed)

See [Q132-01–08](phase-a/09-sprint-13.2-video-audit.md) for evidence, negative/positive scenarios and phases. These extend FR-01/02/04/06/16/18/19/20/21 rather than introducing a duplicate engine.

| ID | Requirement | Priority / phase |
|---|---|---|
| FR-24 | Required ordered source-unit coverage with source vs explanation separate; preserve dialect and full selected excerpts, account for exclusions | P0 / B |
| FR-25 | Objective- and strategy-specific guided explanation, assessment mapping, answer reasons and takeaways; detect bare excerpts, generic repeated lists and shallow recall for non-recall objectives | P0 / B |
| FR-26 | Evidence-based beat pacing plan, reading/observation/answer pause and rendered narration/answer timing, no arbitrary padding | P0 / B; D/F verification |
| FR-27 | Per-beat visual intent, human-verified crop/validated original visual, fallback reason and real-frame verification of required visuals | P0 / C |
| FR-28 | Regression evidence per artifact/scene/objective; distinguish plan, technical render, actual-audio and teacher pass | P0 / B–F |

All proposed criteria require relevant phase/decision approval; no new dependency, no automatic human approval.

## Sprint 13.3 syllabus-driven requirements (proposed)

[Q133-01–08](phase-a/10-sprint-13.3-syllabus-driven-content.md) extend FR-01–06/11/16/19/20/23–28. Mode B accepts verified syllabus and approved teaching/rule evidence without a dedicated textbook; only missing **required** evidence blocks.

| ID | Requirement | Priority / phase |
|---|---|---|
| FR-29 | Resolve textbook-based, syllabus-based or combined-source mode per verified objective; preserve legacy source behavior and explicit blocker/N/A reasons | P0 / B |
| FR-30 | Versioned, reviewed concept/rule/example/assessment bank with source/author/rights/locale and typed evidence, never fabricated official references | P0 / B |
| FR-31 | Deterministic subject-specific IQ/mental ability generators, seeded repeatability, bounded difficulty and unique supported solutions/options, clear original vs official question origin | P0 / B |
| FR-32 | Original semantic-data-derived reasoning diagrams and accessible rendered label/answer/cue validation; crop N/A when not appropriate, existing D38 otherwise | P0 / C/D |
| FR-33 | Verify actual textbook-independent quality through approved classification + number/letter-series pilots, per-objective coverage and matched or explicitly blocked comparative evidence; no math/IQ-only release | P0 / B–F |
| FR-34 | Expose source-mode, teaching-bank, generator/validation, source-availability status and revision fingerprints for Planner/Batch/QA and editable scenes | P0 data / B, Phase E UI/F |

All are proposed under pending owner approvals; no new mandatory model, dependency, fake source or human gate changes.
