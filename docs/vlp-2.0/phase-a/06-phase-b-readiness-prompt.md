# 06 — Phase B (Sprint 14) Readiness Gate & Implementation Prompt

[Phase A Index](README.md) · [Implementation Roadmap](../14-implementation-roadmap.md) · [Risks & Decisions](../16-risks-and-decisions.md)

## Owner Sign-Off Checklist Before Starting Sprint 14 (Phase B)

Phase A (Sprint 13) stops here cleanly. Please confirm these 4 items before starting Sprint 14:

1. **Rubric & Thresholds (V2-D4):** Approve the [02 — Teacher Quality Rubric](02-teacher-quality-rubric.md) (Hard Gates G1–G6 + ≥ 40/50 pilot pass threshold).
2. **Storyboards (V2-D8):** Approve the 6 Learning Studio layouts in [03 — Storyboard Previews](03-storyboard-previews.md) (or note any tweaks).
3. **Pilot List:** Approve Wave 1 pilots (**P1** Number Sense, **P2** Place Value, **P3** Marathi Synonyms) in [05 — Pilot Lesson List](05-pilot-lesson-list.md).
4. **Optional PC Baseline:** Run the Windows PC commands in [01 — Baseline Measurement Report](01-baseline-measurement-report.md#5-reproducible-windows-pc-commands-for-same-topic-version-a-baselines) whenever convenient so we have same-topic Version A numbers alongside `ref1.mp4` / `ref2.mp4`.

---

## Ready-to-Use Sprint 14 (Phase B) Implementation Prompt

```text
VLP 2.0 — Phase B (Sprint 14): Educational Content Intelligence

Repository: https://github.com/PrashantSury/video-lesson-pipeline
Read first: AGENTS.md, docs/ROADMAP.md, docs/NEXT_TASK.md,
docs/vlp-2.0/06-content-intelligence.md, docs/vlp-2.0/11-editable-scene-schema.md,
docs/vlp-2.0/phase-a/README.md, docs/vlp-2.0/phase-a/02-teacher-quality-rubric.md,
docs/vlp-2.0/phase-a/04-technology-poc-plan.md.

Goal
Implement the VLP 2.0 Educational Content Intelligence engine so lessons generate
structured, multi-stage exam-ready teaching plans (hook, roadmap, concept explanation,
worked examples with step-by-step rough work, exam traps / common mistakes, thinking
pauses, recap, and unworked practice challenge) with deterministic validation and
optional local open-weight LLM enrichment (Ollama / llama.cpp, ₹0 API cost).

Scope
1. Add content-depth profiles (Quick 3-5 min, Standard 5-8 min, Deep 8-12 min) and
   backward-compatible lesson/scene metadata fields.
2. Build deterministic pedagogical planners for Mathematics (worked rough-work steps,
   carry/borrow verification, common-mistake generators) and Marathi (vocabulary/poem
   comprehension structure).
3. Implement an optional local open-weight LLM adapter (Ollama local HTTP endpoint,
   disabled by default / auto-fallback to deterministic rules when unavailable) with
   strict Pydantic/JSON schema validation. No paid cloud AI APIs.
4. Implement automated Hard Gate G1 (spoken-vs-displayed numeric consistency checker)
   inside educational_qa.py so audio/visual number mismatches (like ref2.mp4 01:35)
   fail QA automatically.
5. Add focused unit + integration tests covering deterministic planning, local LLM
   mocked adapter + offline fallback, G1 numeric-sync failures, and backward
   compatibility with all existing lesson JSON files.
6. Add Sprint 14 engineering learning note under docs/engineering-learning/sprint-notes/R-14.md.

Out of scope
Paid cloud AI APIs, new visual renderers (Phase C/D), Slide Editor UI (Sprint 12/Phase E),
.github/workflows changes, approval/publishing gate changes.

Rules
- Local-first, ₹0 API cost, deterministic fallback mandatory, backward compatible.
- Every commit authored and committed as Prashant Suryawanshi <prashant1993ds@gmail.com>.
- Push to main only as a fast-forward after review; never force-push or use --no-verify.
- Run: ruff check src tests && mypy src/vlp && pytest -q
```
