# 16 — Risks and decisions

## Current integration direction — 24 Dec 2026

Owner requested documentation for AI-optional production and multiple teaching styles on 24 Dec 2026. Preserve V2-D3 zero paid cloud APIs and D4–D8 gates. HyperFrames/Whisper adoption, schema and rubric remain subject to scoped review; AI hallucination, untrusted renderer data and reference rights are explicit risks. See [20](20-educational-quality-wiring.md).


[Index](README.md)

## Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Deterministic generation cannot add depth for prose topics | Thin Marathi/English lessons remain | Authored template banks; honest warnings; teacher edits |
| Few human-verified textbook crops | Visual coverage low | Generated diagrams; prioritise crop verification (S10-02) |
| Reference evidence incomplete | Baseline comparison weak | Owner confirms references; Phase A narration analysis |
| New renderer hurts Devanagari or performance | Regressions | PoC; keep existing renderer fallback |
| edge-tts needs internet | Offline renders fail | Evaluate local TTS; silent preview path exists |
| Schema changes break old lessons | Lost compatibility | Additive fields, compatibility tests |
| Scope growth / credit usage | Delays, cost | Small phases, approval gates |
| Exam profile gaps (S10-05, missing profiles) | Wrong exam framing | Resolve profiles before cross-exam rollout |

## Assumptions

1. ~~`/workspace/voice-refs/ref1.mp4` and `ref2.mp4` are the two named reference videos~~ — **Confirmed by owner** on 22 Dec 2026 (byte-for-byte SHA-256 match) with historical observations recorded in [03](03-reference-video-analysis.md).
2. "About three minutes" refers to current generated lessons such as the Sprint 9 acceptance runs.
3. VLP 2.0 phases take new sprint numbers 13–18; existing sprint numbers are unchanged.
4. ~~Rule-based generation remains mandatory (no AI)~~ — **Updated by owner on 22 Dec 2026 (V2-D3):** Paid cloud AI APIs remain forbidden (₹0 API cost), while **free open-source tools and local open-weight LLMs** (Ollama / `llama.cpp`) are approved in scope alongside mandatory deterministic fallback and validation.

## Missing evidence

- Independent actual-audio review/transcripts and sync evidence (reference identities already confirmed).
- Matched voiced baselines for all approved pilot subject strategies, including both reference maths topics.
- Static previews delivered; teacher/owner approval and rendered-frame validation pending.
- Technology performance/maintenance benchmarks and some licence details (Piper current repo, PyMuPDF distribution terms).
- Official syllabus re-verification for exams without profiles.

## Decisions requiring owner approval

| ID | Decision | Needed before |
|---|---|---|
| V2-D1 | ~~Approve P0 priority and Sprints 13–18 mapping~~ — **Approved by owner (22 Dec 2026)** | Done |
| V2-D2 | ~~Confirm reference video identity (`ref1.mp4`, `ref2.mp4`)~~ — **Confirmed by owner (22 Dec 2026)** | Done |
| V2-D3 | ~~Rules-only vs AI~~ — **Decided by owner (22 Dec 2026):** ₹0 paid cloud AI; free open-source tools + **local open-weight LLMs** approved with deterministic fallback | Done |
| V2-D4 | Approve content-depth profiles and benchmark thresholds | Phase B |
| V2-D5 | Approve scene schema approach (additive v3 vs optional v2 fields) | Before Phase B schema changes |
| V2-D6 | Approve any rendering PoC technology and any new dependency | Before any new dependency/PoC adoption |
| V2-D7 | Editor sequencing in Sprint 17 decided by owner via 13.4; approve integrated editor design/implementation (former 12.1–3, R-11.6) before Phase E | Phase E |
| V2-D8 | Approve Learning Studio layouts after storyboard review | Phase C |
| V2-D9 | **Required by owner (22 Dec 2026):** all subjects/exams syllabus-driven; no mathematics-first universal template; documentation correction approved, runtime work not approved | All phases |

Syllabus drift and undefined objectives block qualification; the [matrix](phase-a/07-syllabus-coverage-matrix.md) is a config inventory, not official syllabus certification. No verified evidence means no claim of coverage. Actual audio and profile-aware QA are open implementation requirements.

## Sprint 13.2 proposals and missing evidence

[Q132-01–08](phase-a/09-sprint-13.2-video-audit.md) proposed under pending V2-D4/D5, D6 for technology and D8 for layouts; not a newly Approved implementation decision. Source-unit omissions, context-free vocabulary and repeated generic practice risk weak syllabus alignment despite attractive renders. Visual absence can originate at extraction, rights, matching, layout or render; trace rather than guess. Fast slide changes may be intentional or too rushed: compare planned vs actual cues, voice and teacher judgement. Missing data: generation revision, source editions, lesson/chunk/QA/voice evidence and complete listening for all four uploads. No new dependencies or scope approvals.

## Sprint 13.3 proposed mode and bank decisions

[Q133-01–08](phase-a/10-sprint-13.3-syllabus-driven-content.md) refine V2-D9 syllabus-first and pending D4/D5; decision proposal: allow textbook-based, syllabus-based with approved bank and combined-source modes per objective. Missing required evidence fails closed; government textbook absence alone must not block eligible IQ generation. Risks: official syllabus mistaken for teaching evidence, factually bad reasoning category, ambiguous finite patterns/options, generator version drift, fake PYQ/source IDs, unreviewed bank rights and hidden fallback. Use bounded rules, versioned evidence and teacher/human review. Owner-reported IQ PDF not inspected; exact source/edition/paper and topic eligibility, human review scope, required bank evidence and mode/schema decisions still need approval. D6 tool/deps separate. No new Approved implementation decision.

## V2-D10 — Owner-approved roadmap consolidation (22 Dec 2026)

[Decision and transfer](phase-a/11-sprint-13.4-roadmap-consolidation.md): retire standalone Sprints 11/12, integrate all requirements into Phase A Wave 1 readiness, 14–16 content/visual/voice, 17 editor/UX, 18 all-exam QA/release. V2-D7 standalone sequence superseded, Phase E design and implementation approval still pending. No lost requirements, no new runtime permission, no gate waiver, no change to V2-D3 or pending D4/D5/D6/D8. Old specs retained, no source/workflow/dependency change.
