# 18 — Historical Phase A implementation prompt (Sprint 13)

[Index](README.md) · **Historical baseline brief — not the active task.** Sprint 13–13.4 documentation delivered; do not restart it. Use [execution plan](19-execution-plan.md) and [NEXT_TASK](../NEXT_TASK.md) for unresolved Phase A readiness; use [Sprint 14 readiness/prompt](phase-a/06-phase-b-readiness-prompt.md) only as directed there. Initial prompt retained for traceability.

```text
VLP 2.0 — Phase A: Architecture and Quality Baseline (proposed Sprint 13)

Repository: https://github.com/PrashantSury/video-lesson-pipeline
Read first: AGENTS.md, docs/ROADMAP.md, docs/NEXT_TASK.md, docs/vlp-2.0/README.md,
docs/vlp-2.0/17-development-handoff.md, docs/vlp-2.0/03-reference-video-analysis.md,
docs/vlp-2.0/13-video-quality-benchmark.md, docs/vlp-2.0/14-implementation-roadmap.md.

Goal
Establish a measured, honest quality baseline and agree the educational quality targets
for VLP 2.0 before any production feature work.

Scope
1. Refresh the repository audit against the latest origin/main.
2. Use the owner-confirmed reference videos (/workspace/voice-refs/ref1.mp4 and ref2.mp4, already analysed in 03-reference-video-analysis.md) as the
   two reference videos (place value & basic operations; number types 1–100). If originals
   are supplied, use those.
3. Extract representative frames with FFmpeg; if transcription is approved and available,
   use faster-whisper or Whisper for narration transcripts. Record what was and was not analysed.
4. Render Version A baselines for the two reference topics from approved sources, using the
   existing pipeline only, in an isolated output folder. Do not approve or upload anything.
5. Measure Version A: duration, scene count, visuals per scene, worked examples, practice
   questions, render time, file size. Do not invent scores.
6. Draft the teacher rubric (curriculum coverage, accuracy, depth, visual relevance,
   worked examples, exam relevance, narration, readability, engagement).
7. Prepare static storyboard previews for the proposed Learning Studio layouts across
   Mathematics, Marathi, Reasoning and Science using synthetic or permitted content.
8. Write a technology PoC plan (existing renderer vs candidates) without adding dependencies.
9. Propose pilot lessons across subjects.

Out of scope
Production feature code, new dependencies, AI/LLM content generation, .github/workflows,
approval/publishing changes.

Rules
- Local-first, deterministic, backward compatible; keep human gates unchanged.
- Every commit authored and committed as Prashant Suryawanshi <prashant1993ds@gmail.com>.
- Push to main only as a fast-forward after review; never force-push or use --no-verify.
- Run: ruff check src tests && mypy src/vlp && pytest -q

Deliverables
- docs/vlp-2.0/phase-a/ baseline report, rubric, storyboard index, PoC plan, pilot list.
- Updated docs/vlp-2.0/17-development-handoff.md, docs/NEXT_TASK.md and progress ledger.

Acceptance
- Version A measured for both reference topics with recorded commands and outputs.
- References identified or listed as missing evidence.
- Rubric and thresholds proposed for owner approval.
- Stop and wait for owner approval before Phase B.
```
