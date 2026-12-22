# 06 — Sprint 14 readiness gate & implementation prompt (revised Sprint 13.1 + 13.2 + 13.3 + 13.4)

[Phase A](README.md) · [Roadmap](../14-implementation-roadmap.md) · [Decisions](../16-risks-and-decisions.md) · [Execution plan and current start gate](../19-execution-plan.md)

## Required before implementation

- Begin with A-READY-01–06 in the [execution plan](../19-execution-plan.md) and the [live next task](../../NEXT_TASK.md). Baseline CI is red at reviewed `a1f9ec53` (V2-PREFLIGHT-01); reproduce and stabilize with explicit owner authorization, preserve intended defaults and verify green before production feature work. Read-only readiness work may proceed. Record actual Phase A exit and explicit B scope approval before executing B1–B4. Do not treat this prompt as permission.

- [Owner-approved consolidation](11-sprint-13.4-roadmap-consolidation.md): standalone Sprints 11 and 12 retired. Verify scoped R-11.1/2 official exam/edition/preparation/admission level/paper/section/subject/medium/pattern/required resource readiness for Wave 1 and R-11.3 mapped objectives/prerequisites; textbook N/A only for eligible Q133 modes. Preserve Sprint 10 applicable transition gates and explicit blocked scopes. Do not wait for irrelevant whole-population checks; every later wave verifies its required evidence first; Sprint 18 full all-exam closure. Editor and dashboard UX in 17 after B–D, not a prerequisite to 14.

- Owner approves D4 rubric/depth and D5 additive schema, Wave 1 strategy scope, syllabus hierarchy/evidence rules and sources. D8 storyboard approval required before Phase C; D6 separate approval before dependency/PoC adoption.
- Resolve S10-05 for affected Wave 1 profiles and verify source/edition/paper/subject/objectives; explicitly block unavailable scope. Inventory alone is not certification.
- Capture matched voiced legacy A baselines before engine changes, or pin legacy SHA/source/config and get owner approval for deferred capture with blocked comparison. Never waive the baseline for graduation.
- Review cross-subject storyboards, learning exercise, [pilot plan](05-pilot-lesson-list.md) and [Sprint 13.2 actual-output audit](09-sprint-13.2-video-audit.md). Approve Q132-01–08 acceptance contract, including source-unit, objective-specific assessment and locale/age pacing review; link four current MP4s to local source/edition/objective/revision/lesson JSON/QA/chunks/voice evidence, or explicitly record unavailable evidence and preserve approved pinned capture plan. Actual audio NOT TESTED. No implicit implementation approval from Sprint 13.1–13.4 documentation.
- Review [Sprint 13.3 source modes and five external references](10-sprint-13.3-syllabus-driven-content.md). Verify owner-local IQ syllabus PDF (exact authority/edition/level/medium/paper/objectives), approve concept/rule bank, teaching evidence/rights, generated-question origin/verification design and source-mode/typed evidence schema; select eligible classification/number/letter P5a/b/c in addition to earlier independent strategies. A missing non-required textbook is N/A; missing required syllabus/bank/source/strategy blocks. Attempt legacy without textbook or pin explicit blocked comparison with owner-approved deferral. No actual IQ source or voice verified in the review.

## Sprint 14 prompt (use only after approval)

```text
VLP 2.0 Phase B — Educational Content Intelligence, Sprint 14
Read AGENTS.md, docs/NEXT_TASK.md, docs/vlp-2.0/README.md,
docs/vlp-2.0/19-execution-plan.md (A-READY-01–06 complete, B owner
approval recorded; execute B1–B4 in order), the
Sprint 13.1 review, Sprint 13.2 video audit (Q132-01–08), Sprint 13.3
source-mode specification (Q133-01–08), Sprint 13.4 roadmap consolidation
and inherited R-11.1–10/12.1–3 ownership, syllabus matrix,
strategy registry, rubric, baseline,
pilot plan, scene schema, roadmap, testing strategy and PoC plan.

Goal: P0 syllabus-driven content engine across all configured exams and
subjects, not a math-specific content generator. Reuse existing exam/source
registries, D36 objective mapping, teaching, practice, QA, chunks and lesson JSON.

1. Reconcile approved Wave 1 R-11.1/2 configuration/resource readiness and
   applicable R-11.3 objective mapping before content; preserve evidence, unknowns,
   N/A and blockers. Do not implement editor/whole-exam polish here; 17 and 18
   own those transferred groups. Validate authoritative exam → level → paper → subject/strand → syllabus
   objective → source/edition/evidence. Unknown, conflicting or missing
   mappings block qualification; preserve provenance and actual assessment types.
   Add objective-scoped source-mode resolution (textbook-based, syllabus-based,
   combined-source); for verified textbookless eligibility use approved versioned
   teaching/rule bank + syllabus, not a textbook lookup or fake chapter/page.
   Missing required source, syllabus, bank, unsupported strategy or conflict
   blocks; a non-required textbook is N/A. Preserve legacy behavior and D36;
   source mode is independent of AI provider. Add only approved typed evidence
   and stable original-generated question IDs, never fake official references.
2. Define a configurable subject strategy contract and independent strategies
   for Wave 1 mathematics, Marathi, English, reasoning, science; include
   both Marathi poetry and prose/reading stress cases (P4/P19), classification
   and number/letter sequence P5a/b/c (textbookless), plus practical fixtures
   where appropriate. Use verified scope and approved versioned concept/rule
   banks; original generated assessment uses seeded bounded rule solver,
   unique supported option within declared rule family, rationale, locale,
   category fact checks and human review. Keep official question/key order,
   withhold disputed/missing answers; no fake PYQ or human approval. Missing required approved evidence =
   synthetic mechanics only; real production qualification BLOCKED. Scaffold remaining strategies
   explicitly NOT IMPLEMENTED, never generic math/default as qualified coverage.
3. Select meaningful hook, concept explanation, guided application,
   misconception, practice/recap where appropriate to the objective. Preserve
   required ordered source units (stanza/line, passage/paragraph/sentence, concept/
   step) and official options; separate literal dialect/source from paraphrase. Build
   a source-unit coverage ledger; test dropped line and mid-sentence extraction.
   Explain meaning/why/how, guided context and objective-specific practice with
   rationale; flag generic repeated exam lists and recall-only practice for a
   comprehension objective (not a recall-only objective). Recap objective takeaways.
   Plan visual intent and timed reading/observation/question/reason beats.
   For IQ emit original semantic geometry/arrays/letter grids/solution data
   for Phase C (no textbook crop required if N/A); real visual/frame, motion,
   actual voice in C/D/F. Preserve same semantic values, source or approved
   bank/rule digest, locale, parameter/seed and cache/approval invalidation. Show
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
   Add synthetic Q132 and Q133 negative/positive fixtures and per-objective
   regression manifest; positive no-textbook B-content; attach R-11.3/4 content
   pilot and inherited readiness evidence by original ID, not whole-exam pass; negatives missing
   syllabus/bank, wrong source mode/ref, unverified category, impossible or
   ambiguous patterns/options, unknown locale, stale bank, deterministic seeded
   replay and supported question types. Attempt real owner-local verified IQ
   B-content; record legacy baseline unavailable/blocked (never fake A).
   Verify independent other-subject pilots; do not commit source text or MP4s.
7. Update ledger, handoff, decisions, open issues and engineering learning R-14.
   Run ruff check src tests && mypy src/vlp && pytest -q. Report actual results.

Out of scope: new renderer/animation, new dependencies without D6, source YAML
mass changes, Slide Editor UI, paid cloud AI, .github/workflows and human gate
changes. Do not commit/push without explicit owner direction for Sprint 14.
```
