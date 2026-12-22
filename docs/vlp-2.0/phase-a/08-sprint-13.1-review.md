# Sprint 13.1 — P0 cross-subject syllabus and quality correction

[Phase A](README.md) · [Coverage inventory](07-syllabus-coverage-matrix.md) · [Readiness](06-phase-b-readiness-prompt.md)

Owner direction (22 Dec 2026): VLP 2.0 must justify every subject and configured exam with the followed syllabus. Documentation and static storyboards only; preserve existing app, original six wireframes, source registry, runtime, dependencies, CI workflows and human gates.

Reviewed main revision `ef8b6504d95bbeb1d8bf4f2f65d1cb1e826a535b`. Static inventory: 11 exam families, 15 configured levels, 21 paper YAMLs; existing subject strategy coverage limited. Paper and profile discrepancies remain unresolved (S10-05); configuration names do not establish the official syllabus, edition, objective list, weights or licensed sources.

| Finding | Sprint 13.1 correction | Evidence still required |
|---|---|---|
| Maths-reference bias | Syllabus-first hierarchy, 13 strategy types, complete configured-paper inventory and expanded pilots | Official objectives/profile reconciliation; actual strategy implementation |
| Historical unmatched/silent A renders | Mandatory matched voiced baseline protocol, pinned legacy capture | Approved sources and real A/B/C renders |
| Duration conflict | Canonical quick/standard/deep profile-aware QA with legacy compatibility | Sprint 14 tests and measurement |
| G1 overclaim | Separate semantic script and actual-audio gates; multilingual ASR/listening | Actual audio evidence and acceptance |
| Thin non-math visual examples | Twelve original cross-subject SVG previews alongside original six | Owner mobile/subject review; Phase C/D render tests |
| HyperFrames/Whisper/yt-dlp ambiguity | Explicit candidate PoC, licenses/terms and fallback; zero paid APIs | D6 approval and measured PoC |
| Inconsistent roadmap and status | Sprint 14–18 gates, curriculum coverage dashboard, Sprint 11 cross-exam release dependency | Owner readiness approval and full quality graduation |
| Unverified crop integration | Existing D38 trace, human verification and fallback | Real-frame S10-02 evidence |

**Status:** Documentation correction complete; Phase A evidence and owner sign-off remain open; Sprint 14 not started or approved. No software quality improvement, verified official syllabus coverage, benchmark score, audio correctness or CI pass is claimed by the documentation. Review [teacher rubric](02-teacher-quality-rubric.md), [pilot plan](05-pilot-lesson-list.md), [storyboards](03-storyboard-previews.md) and [technology PoC](04-technology-poc-plan.md). All production work remains P0 sequenced by the [roadmap](../14-implementation-roadmap.md).

## Validation

Static checks: every changed Markdown relative file link resolves against the repository tree or the staged documentation set; all 21 paper configuration paths are included, 11 families / 15 levels; all 12 newly added SVGs parse as XML with 960×540 viewBox. All changed files are confined to docs/ (.md or .svg); the original six SVGs are unchanged. No full runtime suite was executed because this session has no local repository checkout or installed verification tools. No rendered-preview/mobile typography approval claimed. Remote CI, if triggered, is separate evidence.

## Follow-up

Sprint 13.2 independently audits four owner-supplied actual VLP videos: [timestamped findings and proposed quality corrections](09-sprint-13.2-video-audit.md). All Sprint 13.1 syllabus, matched-voice, technology and owner approval gates remain intact.

Schedule update: [13.4 consolidation](11-sprint-13.4-roadmap-consolidation.md) transfers the former Sprint 11 cross-exam work to Phase A readiness and Phases B–F, with all-exams closure in 18. Historical findings above unchanged.
