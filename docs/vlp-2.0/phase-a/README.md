# VLP 2.0 — Phase A (Sprint 13): Architecture & Quality Baseline

[VLP 2.0 Index](../README.md) · [Roadmap](../../ROADMAP.md) · [Handoff](../17-development-handoff.md) · [Learning Note](../../engineering-learning/sprint-notes/R-13.md)

**Next action:** [pre-Sprint 14 execution checklist](../19-execution-plan.md) / [NEXT_TASK](../../NEXT_TASK.md). Complete open readiness, not repeat the completed documentation project. Baseline CI must be reconciled and green before B implementation.

**Sprint:** Sprint 13 (VLP 2.0 Phase A, Priority **P0**)  
**Status:** Sprint 13 documentation delivered; Sprint 13.1 cross-subject correction and Sprint 13.2 actual-video audit and Sprint 13.3 syllabus-driven content specification and Sprint 13.4 roadmap consolidation delivered. Phase A evidence/readiness gate remains OPEN; Sprint 14 not approved.  
**Baseline commit audited:** `7c2b47e` on `origin/main` (22 Dec 2026)  
**Code / dependency changes:** None (strictly within Phase A scope; zero production code, zero runtime dependencies, zero `.github/workflows/` edits).

## Owner-Approved Scope Locked in Sprint 13 (22 Dec 2026)

1. **P0 Priority & Sprint Mapping Approved:** VLP 2.0 Phases A–F officially map to **Sprints 13–18** (`Sprint 13 = Phase A`, `Sprint 14 = Phase B`, `Sprint 15 = Phase C`, `Sprint 16 = Phase D`, `Sprint 17 = Phase E`, `Sprint 18 = Phase F`). Completed Sprints 8–10 retain their numbers/status. Standalone Sprints 11/12 were subsequently retired by the owner; all their requirements transferred to VLP 2.0 per [13.4](11-sprint-13.4-roadmap-consolidation.md).
2. **Free Open-Source + Local Open-Weight LLM Scope Approved:** Paid cloud AI APIs remain strictly forbidden (zero ongoing API cost). Free open-source tools **and local open-weight LLM models** (such as Ollama / `llama.cpp` running locally on the owner's machine) are approved in scope alongside deterministic rule-based fallbacks.
3. **Reference Videos Confirmed:** `/workspace/voice-refs/ref1.mp4` (4:44) and `/workspace/voice-refs/ref2.mp4` (6:51) are owner-confirmed byte-for-byte matches for the two benchmark videos ([03-reference-video-analysis.md](../03-reference-video-analysis.md)).

## Phase A Deliverables

| # | Deliverable | Purpose |
|---|---|---|
| 1 | [01 — Baseline Measurement Report](01-baseline-measurement-report.md) | Real `ffprobe` & `qa.json` metrics for `ref1.mp4`, `ref2.mp4`, and 3 existing box Version A renders; honest missing-PDF gap; matched voiced baseline collection protocol |
| 2 | [02 — Teacher Quality Rubric](02-teacher-quality-rubric.md) | 10-dimension educational quality scoring sheet + hard pass/fail gates (including semantic script and actual-audio validation) |
| 3 | [03 — Storyboard Previews](03-storyboard-previews.md) | Original 6 plus 12 cross-subject SVG scenes covering Hook/Roadmap, Concept+Diagram, Digital Rough-Work Table, Exam Trap, Worked Step-by-Step, and Practice Challenge |
| 4 | [04 — Technology PoC Plan](04-technology-poc-plan.md) | Zero-cost open-source + local LLM PoC matrix (Ollama/`llama.cpp`, deterministic fallback, SVG/Pillow/Manim/FFmpeg motion, local TTS vs `edge-tts`) |
| 5 | [05 — Pilot Lesson List](05-pilot-lesson-list.md) | 19 candidate pilots across subject strategies; verified scope required |
| 6 | [06 — Phase B Readiness & Prompt](06-phase-b-readiness-prompt.md) | Owner sign-off gate checklist and ready-to-run Sprint 14 (Phase B) implementation prompt |

## Phase A Acceptance Gate (Before Sprint 14 / Phase B)

- [x] Repository audited against `origin/main` (`7c2b47e`) with zero production code or workflow changes.
- [x] Reference videos (`ref1.mp4`, `ref2.mp4`) measured with `ffprobe` and linked to full audio-visual analysis.
- [x] Existing box Version A baseline renders measured from real `final.mp4`, `qa.json`, and `metadata.json` artifacts (no invented scores).
- [x] Missing Balbharati Class 4/5 Marathi Maths PDFs on the agent box explicitly flagged with baseline collection protocol.
- [x] Teacher rubric, original and expanded SVG storyboards, PoC plan, and cross-subject pilot matrix delivered.
- [x] Sprint 13 engineering learning note added under [R-13.md](../../engineering-learning/sprint-notes/R-13.md).
- [ ] **Owner sign-off required:** Approve rubric thresholds/schema, review storyboard direction (D8 formal layout adoption before Sprint 15), Wave 1 pilot list, verified syllabus evidence and matched voiced legacy baseline capture/pinned blocked plan before starting Sprint 14 (Phase B).


## Sprint 13.1 additions

- [07 — Syllabus coverage inventory](07-syllabus-coverage-matrix.md): all configured exam families, levels and papers; gaps explicitly blocked.
- [08 — Review and correction record](08-sprint-13.1-review.md): fixes, outstanding evidence and readiness.
- [Engineering learning note](../../engineering-learning/sprint-notes/R-13.1.md).

## Sprint 13.2 additions

- [09 — Actual VLP video audit](09-sprint-13.2-video-audit.md): four uploaded Marathi MP4s, measured durations and timestamped evidence, Q132-01–08 proposed acceptance contract across all subject strategies.
- [Engineering learning note](../../engineering-learning/sprint-notes/R-13.2.md).
- [ ] Owner links these uploads to source/edition, objective, generation revision, lesson JSON, actual voice and QA/chunk artifacts and reviews the proposed regressions; unknowns remain BLOCKED/NOT TESTED. Wave 1 must contain a poetry and prose vertical slice or explicit unavailable-source blockers plus synthetic fixtures. No Sprint 14 approval inferred.

## Sprint 13.3 additions

- [10 — Syllabus-driven content and subject intelligence](10-sprint-13.3-syllabus-driven-content.md): five external reference uploads (two mathematics, two IQ, one reading-comprehension), metadata, timestamped teaching observations, code gap, three proposed source modes, versioned approved banks, candidate IQ generators and Q133-01–08 acceptance cases.
- [Engineering learning note](../../engineering-learning/sprint-notes/R-13.3.md).
- [ ] Owner supplies/identifies verified IQ syllabus PDF/edition/paper/medium/objectives and approved teaching evidence/banks for textbook-independent pilots; approves mode contract, schema/validation/review design and P5a/b/c scope. A missing non-required textbook does not block; missing required evidence does. All earlier readiness and human gates remain open. No implementation approval inferred.

## Sprint 13.4 — Roadmap consolidation

- [11 — Owner-approved requirement transfer map](11-sprint-13.4-roadmap-consolidation.md) preserves R-11.1–10 and 12.1–3 as open evidence IDs, not independent sprints. No new runtime milestone.
- [ ] R-11.1/2 scoped Wave 1 configuration and required-resource readiness, applicable R-11.3 objective mapping and preceding gates; approve actual scope/source-mode/strategy, schema/rubric, reference/baseline evidence before 14. Full all-exam closure in 18.
- [Learning note](../../engineering-learning/sprint-notes/R-13.4.md). Phase E implementation remains subject to design approval; no separate 12 gate.
