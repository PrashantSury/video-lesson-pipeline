# 06 — Sprint 14 readiness gate & implementation prompt (revised Sprint 13.1 + 13.2)

[Phase A](README.md) · [Roadmap](../14-implementation-roadmap.md) · [Decisions](../16-risks-and-decisions.md)

## Required before implementation

- Owner approves D4 rubric/depth and D5 additive schema, Wave 1 strategy scope, syllabus hierarchy/evidence rules and sources. D8 storyboard approval required before Phase C; D6 separate approval before dependency/PoC adoption.
- Resolve S10-05 for affected Wave 1 profiles and verify source/edition/paper/subject/objectives; explicitly block unavailable scope. Inventory alone is not certification.
- Capture matched voiced legacy A baselines before engine changes, or pin legacy SHA/source/config and get owner approval for deferred capture with blocked comparison. Never waive the baseline for graduation.
- Review cross-subject storyboards, learning exercise, [pilot plan](05-pilot-lesson-list.md) and [Sprint 13.2 actual-output audit](09-sprint-13.2-video-audit.md). Approve Q132-01–08 acceptance contract, including source-unit, objective-specific assessment and locale/age pacing review; link four current MP4s to local source/edition/objective/revision/lesson JSON/QA/chunks/voice evidence, or explicitly record unavailable evidence and preserve approved pinned capture plan. Actual audio NOT TESTED. No implicit approval from Sprint 13.1/13.2 documentation.

## Sprint 14 prompt (use only after approval)

```text
VLP 2.0 Phase B — Educational Content Intelligence, Sprint 14
Read AGENTS.md, docs/NEXT_TASK.md, docs/vlp-2.0/README.md, the
Sprint 13.1 review, Sprint 13.2 video audit (Q132-01–08), syllabus matrix,
strategy registry, rubric, baseline,
pilot plan, scene schema, roadmap, testing strategy and PoC plan.

Goal: P0 syllabus-driven content engine across all configured exams and
subjects, not a math-specific content generator. Reuse existing exam/source
registries, D36 objective mapping, teaching, practice, QA, chunks and lesson JSON.

1. Validate authoritative exam → level → paper → subject/strand → syllabus
   objective → source/edition/evidence. Unknown, conflicting or missing
   mappings block qualification; preserve provenance and actual assessment types.
2. Define a configurable subject strategy contract and independent strategies
   for Wave 1 mathematics, Marathi, English, reasoning, science; include
   both Marathi poetry and prose/reading stress cases (P4/P19), plus practical
   fixtures where appropriate. Missing approved sources = synthetic mechanics only;
   real production qualification BLOCKED. Scaffold remaining strategies
   explicitly NOT IMPLEMENTED, never generic math/default as qualified coverage.
3. Select meaningful hook, concept explanation, guided application,
   misconception, practice/recap where appropriate to the objective. Preserve
   required ordered source units (stanza/line, passage/paragraph/sentence, concept/
   step) and official options; separate literal dialect/source from paraphrase. Build
   a source-unit coverage ledger; test dropped line and mid-sentence extraction.
   Explain meaning/why/how, guided context and objective-specific practice with
   rationale; flag generic repeated exam lists and recall-only practice for a
   comprehension objective (not a recall-only objective). Recap objective takeaways.
   Plan visual intent and timed reading/observation/question/reason beats. Show
   evidence, not invented PYQs. Q132-01–04 and semantic part of Q132-07/08 in B;
   actual crop, motion and audio verification stay in C/D/F.
   Support Quick 3–5 / Standard 5–8 / Deep 8–12 min. Make duration QA profile-aware
   for opted-in lessons; preserve legacy duration_180_420s/completeness behavior,
   boundaries, cache invalidation and old JSON. No filler.
4. Add only approved backward-compatible scene/lesson fields and source-backed
   validators. G1a semantic script/scene integrity across languages and subjects;
   G1b actual voiced audio remains NOT TESTED until verified, never pass from
   script checks. Design actual-audio PoC with Whisper/faster-whisper, no dependency
   until D6. Enforce G2–G7 as applicable through existing educational QA.
5. Optional local open-weight LLM experiment only after separate D6 approval;
   disabled by default, strict schema and deterministic fallback, ₹0 paid APIs.
   Missing evidence blocks qualification even on fallback.
6. Produce B-content outputs against pinned A for Wave 1, teacher rubric and
   per-objective coverage ledger. Run tests for each strategy, unknown/missing
   source, profile conflict, all duration boundaries, old JSON and QA preservation,
   actual-audio status, every relevant assessment type and offline behavior.
   Add synthetic Q132 negative/positive fixtures and per-objective regression
   manifest; reproduce observed patterns without committing source text or MP4s.
7. Update ledger, handoff, decisions, open issues and engineering learning R-14.
   Run ruff check src tests && mypy src/vlp && pytest -q. Report actual results.

Out of scope: new renderer/animation, new dependencies without D6, source YAML
mass changes, Slide Editor UI, paid cloud AI, .github/workflows and human gate
changes. Do not commit/push without explicit owner direction for Sprint 14.
```
