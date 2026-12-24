# 05 — System architecture

## Current integration direction — 24 Dec 2026

Current integration flow: verified objective/source → concept strategy → style selection → authoring provider → validated pedagogy/scene contract → visual/timeline → renderer adapter → FFmpeg → ASR/QA/human review. CLI and Dashboard share orchestration; see [20](20-educational-quality-wiring.md).


[Index](README.md)

## Target flow

```text
Verified syllabus registry + approved sources (sources/, boards/)
  → Examination Profile Registry      (exam_profiles.py, exam-profile.yaml)
  → Edition-specific objective ledger (D36)
  → Subject Strategy Registry         (sources/subjects/*.yaml + new strategies)
  → Source-mode resolver + approved concept/rule bank (proposed, objective-scoped)
  → Educational Content Intelligence  (extends exam_outline.py / exam_lesson.py)
  → Pedagogical planning              (plan: objectives, scene roles, depth profile)
  → Visual Intelligence               (figure registry, matcher, SVG diagrams)
  → Editable scene specification      (lesson JSON + optional scene fields)
  → Narration and animation timeline  (tts.py cues → scene timeline)
  → Rendering                         (existing Pillow renderer; optional adapter after PoC)
  → Quality assurance                 (qa.py, educational_qa.py + new checks)
  → Human review / approval           (unchanged gates)
  → Video
```

## Components

| Component | Responsibility | Existing base | New? |
|---|---|---|---|
| Examination Profile Registry | Exam structure, papers, subjects, patterns from official sources | `exam_profiles.py`, `exam_registry.py` | Extend |
| Subject Strategy Registry | Teaching pattern per subject family | `sources/subjects/*.yaml` | Extend |
| Content Intelligence | Rich, source-backed content blocks | `exam_outline.py`, `exam_lesson.py`, `textbook_lesson.py` | Extend |
| Pedagogical planner | Lesson-level plan and depth profile | `teaching.py`, `syllabus.py`, `lesson_segmentation.py` | New thin layer |
| Visual Intelligence | Asset registry, matching, diagrams, visual QA | `crop.py`, `figures.py`, `image_mapping.py`, `visual_assets.py`, `figure_provenance.py` | Extend + diagram module |
| Scene specification | Editable source of truth | `lesson.py` schema v1/v2 | Optional additive fields |
| Renderer | Frames, chunks, stitching | `render/*`, `chunks.py`, `pipeline.py` | Keep; adapter only after PoC |
| QA | Technical + educational | `qa.py`, `educational_qa.py`, `review.py` | Extend |
| Dashboard | Planner, Batch, Chunks QA, future Slide Editor | `dashboard/*` | Extend |

## Rules

- Add stages **inside** the existing pipeline; no parallel rendering pipeline.
- Every new stage writes provenance and is covered by input fingerprints so unchanged scenes reuse caches.
- Manual edits are protected (existing approved/user-authored protection in generation).
- A new exam or subject is added by configuration, not renderer changes.

## Cross-subject boundary

Resolve the exam/level/medium/edition and objective first; derive strategy by subject and objective, not by hardcoded exam. Planning may emit visual intent without a renderer dependency. Strategy produces semantic content and assessment data, including practical/drawing formats (D40); renderer consumes scene specification only. Validation uses subject-specific invariants and universal source/rights/approval checks. Persist objective coverage, provenance, warnings and dependency fingerprints in the existing lesson/state mechanisms, not a separate incompatible pipeline. See [strategy contract](08-subject-exam-architecture.md) and [coverage ledger](phase-a/07-syllabus-coverage-matrix.md).

## Sprint 13.3 source-mode extension (proposed)

[Specification and Q133](phase-a/10-sprint-13.3-syllabus-driven-content.md). Resolve verified objectives before attempting textbook lookup. Use the existing registry/scoped evidence, with distinct source-mode selector for textbook, syllabus plus approved bank, and combined. For the syllabus-only path call strategy to produce semantic teaching/practice data and checked rule proof without a PDF chapter; do not synthesize a textbook or repurpose syllabus page as factual proof. Existing provider selection remains separate. Shared core builds existing lesson/chunk scene plan; original question ID/recipe is distinct from official key/ref, validated against bank and human review contract. Include source/strategy/bank/generator version, seed/parameters, mode, asset, language and cues in existing dependency fingerprints; invalidate impacted evidence/change approval safely. No new source tree, pipelines, renderer or dependencies approved.
