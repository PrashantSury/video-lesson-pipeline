# 02 — Current-state assessment

[Index](README.md) · Baseline: `origin/main` `741b9cc`

## Documentation audit

| Area | Where | Status |
|---|---|---|
| Entry points | [README](../../README.md), [AGENTS.md](../../AGENTS.md), [ROADMAP](../ROADMAP.md), [NEXT_TASK](../NEXT_TASK.md) | Current; roadmap updated by this change |
| Pipeline and lesson format | [PIPELINE](../PIPELINE.md), [LESSON_FORMAT](../LESSON_FORMAT.md) | Current; six slide kinds (`hook, steps, flow, mcq/practice, recap, text`), optional `figure` per slide |
| Textbook figures | [TEXTBOOK_VISUALS](../TEXTBOOK_VISUALS.md), [plan](../TEXTBOOK_VISUALS_PLAN.md) | Crop, provenance, human verification documented |
| Autopilot / backend | [ARCHITECTURE](../autopilot/ARCHITECTURE.md), [DECISIONS](../autopilot/DECISIONS.md) (D22–D41), [KNOWN_ISSUES](../autopilot/KNOWN_ISSUES.md) | D37–D41 define layout families, asset trace, segmentation, practice, educational QA |
| Sprint 8 | [outlines](../autopilot/sprint-8-outlines.md), [8.1](../autopilot/sprint-8.1-refinement.md), [follow-up](../autopilot/sprint-8-follow-up.md), [8.3 gate](../autopilot/sprint-8.3-final-quality-gate.md) | Done: exam profiles and outlines |
| Sprint 9 / 9.1 | [Sprint 9](../autopilot/sprint-9-video-generation.md), [9.1](../autopilot/sprint-9.1-integration-corrections.md) | Done: deterministic exam-prep lesson JSON and video generation |
| Sprint 10 (original and expanded) | [image mapping](../autopilot/sprint-10-image-mapping.md), [expanded Sprint 10](../autopilot/sprint-10/README.md), [ledger](../autopilot/sprint-10/PROGRESS.md) | Implemented and tested; owner review gates open (R-10.4 storyboard, S10-01, S10-02, S10-05) |
| Historical R-11.1–10 | [All Exams & Polish](../autopilot/sprint-11/README.md) | Standalone sprint retired; transferred and open (pre-14 readiness, 14–18), no implementation claim |
| Historical 12.1–3 | [Slide Editor & Planner Integration](../autopilot/sprint-12/README.md) | Standalone sprint retired; open in 17 with 18 regression; **Slide Editor not implemented** (only CLI chunk editing and Chunks QA exist) |
| Dashboard / Planner | [dashboard](../dashboard/README.md), [Planner redesign](../planner-redesign/PROGRESS.md) | Planner Concept B complete; Batch view and Batch History added |

## Capability inventory (from code on `741b9cc`)

| Capability | Modules | State |
|---|---|---|
| Exam profiles with official sources | `exam_profiles.py`, `sources/*/class-*/exam-profile.yaml` (3 profiles: MSCE class 4, MSCE class 7, JNVST class 5) | Implemented |
| Exam registry and sources | `exam_registry.py`, `source_catalog.py`, `syllabus.py` | Implemented (11 exam folders under `sources/`) |
| Subject outline rules | `sources/subjects/{english,intelligence,marathi,maths}.yaml`, `exam_outline.py` | Implemented for 4 subjects |
| Deterministic lesson generation | `exam_lesson.py`, `textbook_lesson.py` | Implemented; content mostly copied or lightly rephrased source text |
| Layout families | `teaching.py` (`illustrated_classroom`, `concept_board`, `exam_challenge`) | Implemented; owner storyboard review pending |
| Crop extraction and mapping | `crop.py`, `figures.py`, `figure_provenance.py`, `figure_quality.py`, `image_mapping.py`, `visual_assets.py` | Implemented; real-episode visibility unverified (S10-02) |
| Segmentation / duration | `lesson_segmentation.py` (target 180–360 s) | Implemented |
| Practice formats | `practice.py` (6 formats, no invented options) | Implemented |
| Educational QA | `educational_qa.py`, `qa.py`, `review.py` | Implemented (integrity checks; not depth/visual relevance) |
| Chunk rendering and selective edits | `chunks.py`, `render/*` (Pillow compositor, themes, layouts) | Implemented (CLI) |
| Narration / TTS | `tts.py`, `speech.py`, `audio.py` (edge-tts, online) | Implemented |
| Dashboard jobs, batch, history | `dashboard/generation_jobs.py`, `batches.py`, `planner.py` | Implemented |
| Human gates and publishing | `manifest.py`, `review.py`, `upload.py`, `publish.py` | Implemented |
| Animation, diagram generation, scene timelines | — | Not implemented |
| Slide Editor UI | — | Planned in Sprint 17 (transferred 12.1–3) |

## Current-to-target capability matrix

Legend — **Now**: implemented / partial / missing. Priority: P0 content foundation, P1 rich output and editing, P2 later.

| Capability | Current implementation | Current limitation | Target | Reuse | Architecture change | Priority | Depends on | Acceptance criteria | Validation |
|---|---|---|---|---|---|---|---|---|---|
| Content depth | Outline + lesson rules copy/condense source text | Thin explanations; repeated sentences; ~1–3.5 min videos | Depth profiles with explanation, examples, practice, revision | `exam_outline`, `exam_lesson` | Content Intelligence stage | P0 | Baseline | Each Standard lesson has explanation + ≥1 worked/real-life example + practice + recap where sources allow | Benchmark + teacher review |
| Pedagogical planning | Layout family chosen per slide | No lesson-level teaching plan | Pedagogical plan: objectives → scenes → checks | `teaching.py`, `syllabus.py` | Plan object in scene spec | P0 | Subject strategies | Plan lists objectives and scene roles | Unit tests + review |
| Automatic image selection | Rule-based crop mapping to stable slide IDs | Mapping exists; visibility unverified | Ranked concept-to-figure matching with auto placement | `image_mapping`, `visual_assets` | Asset registry + matcher | P0 | Human crop verification | Matched figure visible in intended scene | `trace_assets` on rendered frames |
| PDF figure integration | Crop, provenance, rights gates | Manual/Planner assignment; not used by generator by default | Generator consumes registry automatically | `crop`, `figure_provenance` | Registry | P0 | S10-02 | Verified crops appear in generated videos | Frame inspection |
| Diagram generation | Shapes in `render/shapes.py` | No concept diagrams | Deterministic SVG diagrams (number line, place-value chart, steps) | `shapes.py`, Pillow | SVG diagram module | P0 | Design system | Diagram matches values in lesson | Golden-image tests |
| Animation | Cue reveals (`@cue`) | Static otherwise | Progressive reveal, step highlight, draw-on | Cue system | Scene timeline | P1 | Renderer PoC | Steps appear in narration order | Frame timing checks |
| Narration | edge-tts, cues, pauses, timers | Online dependency; sync by cue | Scene-timed narration, optional local TTS | `tts.py`, `speech.py` | Timeline | P1 | TTS decision | Cues within tolerance of narration | Caption/cue alignment |
| Subtitle generation | `captions.srt` per episode | Not styled per scene | Scene-aware captions | Existing captions | Minor | P1 | Timeline | Captions match narration | Caption diff |
| Audio-visual synchronisation | Cue-based reveal | No measured sync metric | Measured cue-to-speech offset | Cue system | Sync report | P1 | Timeline | Offset ≤ threshold (set in Phase A) | Automated timing report |
| Adaptive video duration | Natural duration, 3–6 min segmentation target | Short lessons stay thin | Duration from content depth profile, no padding | `lesson_segmentation`, QA duration notes | Depth profiles | P0 | Content engine | Duration explained by content, not padding | QA report |
| Subject-specific strategies | 4 subject YAMLs | Other subjects fall back or unsupported | Strategy per subject family | Subject YAMLs | Subject Strategy Registry | P0 | Exam profiles | Each configured subject maps to a strategy or is flagged | Coverage matrix test |
| Examination-specific configuration | Exam profiles for 3 levels | Other exams lack profiles | Registry over all configured exams | `exam_profiles`, `exam_registry` | Examination Profile Registry | P0 | Official sources | No hardcoded counts/subjects | Config-driven tests |
| Editable scenes | Lesson JSON v1/v2, chunk export/apply | No scene metadata | Scene spec with layouts, assets, timeline | Lesson schema | Optional v3 fields | P1 | Schema decision | v1/v2 load unchanged | Compatibility tests |
| Selective re-rendering | Chunk cache, `base_sha256`, re-stitch | CLI only | Dashboard scene re-render | `chunks.py` | Integrated Slide Editor | P1 | Sprint 17 | Only changed scenes re-render | Fingerprint tests |
| Educational quality assurance | Integrity gate (D41) | No depth/visual-relevance checks | Coverage, depth, visual relevance, sync checks | `educational_qa.py` | New advisory checks | P0 (start) | Benchmark rubric | Warnings for thin/visual-poor lessons | Fixture tests + teacher review |
| Bulk generation | Planner bulk, Batch view, history | Produces current thin output | Bulk with content/visual stages and warnings | Batch infrastructure | Stage reporting | P1 | B, C | Bulk run reports content and asset warnings per lesson | Batch tests |

## Sprint 13.1 gap audit (ef8b650)

- 11 exam families / 15 levels / 21 paper configurations; only maths, marathi, english and intelligence strategy YAMLs present. The full [inventory](phase-a/07-syllabus-coverage-matrix.md) separates configuration from verified evidence, including MSCE and JNVST profile conflicts. D36 objective mapping is opt-in; make it the basis of syllabus-first planning, not a parallel system.
- Existing Phase A storyboard specimens and benchmarks are math-heavy; baseline renders are silent Marathi samples, not matched voiced comparisons. The rubric must be subject-sensitive. Existing QA `duration_180_420s` conflicts with proposed depth profiles; G1 must distinguish semantic script matching from actual voice checks.
- Local LLM policy, preview availability and PoC plans required reconciliation. No runtime change made; original capability inventory remains historical. This sprint adds proposals, not implemented strategies or verified syllabus coverage.

## Sprint 13.2 — Four actual VLP outputs

[Timestamped audit](phase-a/09-sprint-13.2-video-audit.md) examines four uploaded Std 4 Marathi MP4s. All 1080p/30 fps, 14–24 displayed slides, 2:18–3:32 and present audio tracks; actual speech, source completeness and QA NOT TESTED. Observed text/option progression and countdowns, glossary-heavy practice, isolated poetry/prose lines and the same generic exam category list across three sampled lessons. No explanatory visual observed in sampled teaching scenes; crop-stage failure not established. These supplement the code/document audit, not a matched benchmark or verified evidence of all subjects. Proposed Q132-01–08 make source-unit fidelity, guided context, objective-linked assessment, beat pacing, visual placement and audio/scene evidence explicit. Preserve independent subject strategies and all existing gates.

## Sprint 13.3 — Textbook-independent IQ gap

Static code review at `c7c252e`: `exam_lesson.build_exam_lesson` calls `textbook_lesson.find_chapter` and `read_pages` before auto exam-prep construction/fingerprinting; `exam_outline.build_outline` is chapter-oriented. `sources/subjects/intelligence.yaml` supplies generic sections but an empty `mcq_templates` list. D36 `syllabus.py` already extracts local syllabus and maps verified source evidence; D40 `practice.py` handles assessment/withholding, not a stand-alone puzzle generation engine. Other manual/template paths remain available. This identifies an actual gap in the automatic rich IQ path, not proof no IQ episode can be authored today. [Five external reference review and Q133-01–08](phase-a/10-sprint-13.3-syllabus-driven-content.md) propose objective-scoped textbook/syllabus/combined modes, approved teaching/rule banks, solver/visual checks and versioned evidence. Owner-reported IQ syllabus PDF not inspected; no actual textbookless pilot has been run.

[13.4 roadmap transfer](phase-a/11-sprint-13.4-roadmap-consolidation.md) changes scheduling, not the implemented capability inventory. Scope preserved, no runtime code changes.
