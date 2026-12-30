---
name: vlp-end-to-end-quality-integration
description: Enforces subject-agnostic educational quality, source integrity, integration of relevant capabilities, shared optional LLM orchestration, Dashboard functional integration, backward compatibility and output-based verification across the entire Video Lesson Pipeline. Use for backend, engine, schema, rendering, AI integration, Dashboard functionality, production lifecycle and educational QA development. Excludes pure frontend styling and unrelated feature development.
---

# VLP End-to-End Quality & Integration

[AGENTS.md](../../../AGENTS.md) controls repository development and local production.
It supersedes conflicting checkpoints and historical plans. Apply this guidance to
the requested scope. For local single and bulk generation, automatically prepare,
validate, repair, render and run QA. No intermediate human crop, lesson, answer,
draft or benchmark acceptance is required. Continue independent episodes while others
await final review. Respect active jobs and intentional pauses.

## 1. Primary Product Invariant

One VLP video must be sufficient for a student to understand, practise, remember and
independently solve examination questions relating to one official syllabus concept.

A successfully rendered video is not necessarily an educationally complete video.
Evaluate actual educational content, source evidence, teaching methodology, contextual
visuals, assessment and final rendered output.

## 2. Subject-Agnostic Architecture

- Keep shared engines parameterized across **Mathematics**, **Intelligence Tests (IQ)**,
  **Marathi**, **English**, **GK**, **Science** and other configured subjects for
  **MSCE Class 4/7 Scholarship**, **Navodaya (JNVST)**, **NMMS** and newly discovered
  supported exams.
- Never hardcode individual units, subjects, languages or exam assumptions into shared
  pipeline logic.
- Route subject-specific behaviour through existing subject strategies, concept-family
  mappings, teaching styles and pedagogical plans (`src/vlp/subject_strategies/`,
  `src/vlp/source_intelligence.py`, `src/vlp/teaching_styles.py`,
  `src/vlp/pedagogy_plan.py`).
- Unsupported concepts must be explicitly reported (`scaffold:*` /
  `unsupported_concept_family`) rather than silently falling back to inappropriate
  generic content.
- Preserve OCR extraction hygiene, source provenance, parser versioning
  (`source_intelligence.SCHEMA_VERSION`) and cache invalidation
  (`lesson_prep.extraction_schema_version`).

## 3. Integrate relevant capabilities

Inspect the current branch, worktree, README, NEXT_TASK and actual output before runtime
changes. Consult architecture and wiring guides where relevant.

Trace actual runtime callers, data contracts, downstream consumers and production
workflows. Ensure all applicable previous and recent enhancements work together across:

- Source Master (`src/vlp/sources.py`, `src/vlp/source_catalog.py`, `src/vlp/ingest.py`, `src/vlp/fetch.py`)
- Exam Registry and Syllabus Engine (`src/vlp/exam_registry.py`, `src/vlp/exam_profiles.py`, `src/vlp/syllabus.py`)
- Objective Ledger (`src/vlp/objective_ledger.py`)
- Source Intelligence (`src/vlp/source_intelligence.py`, `src/vlp/source_pages.py`)
- Teaching Bank (`src/vlp/teaching_bank.py`)
- Subject Strategies (`src/vlp/subject_strategies/`)
- Teaching Styles (`src/vlp/teaching_styles.py`)
- Pedagogy Planner (`src/vlp/pedagogy_plan.py`)
- Lesson Preparation (`src/vlp/lesson_prep.py`)
- Depth Profiles (`src/vlp/depth_profiles.py`)
- Visual Intelligence (`src/vlp/visual_asset_router.py`, `src/vlp/visual_assets.py`, `src/vlp/visual_diagrams/`, `src/vlp/image_mapping.py`)
- Contextual Layouts (`src/vlp/contextual_layouts.py`, `src/vlp/render/v2_layouts.py`, `src/vlp/render/asset_plan.py`, `src/vlp/render/figure_layout.py`)
- Narration and Animation (`src/vlp/speech.py`, `src/vlp/marathi_numbers.py`, `src/vlp/tts.py`, `src/vlp/audio.py`, `src/vlp/timeline_cues.py`, `src/vlp/sprint16_wiring.py`)
- Shared LLM Orchestration (`src/vlp/ai_enhancer.py`, `src/vlp/ollama_explainer.py`, `src/vlp/cloud_explainer.py`)
- Lesson Composition (`src/vlp/exam_lesson.py`, `src/vlp/textbook_lesson.py`, `src/vlp/exam_outline.py`, `src/vlp/v2_adapter.py`)
- Rendering and Chunks (`src/vlp/render/compositor.py`, `src/vlp/render/layouts.py`, `src/vlp/chunks.py`, `src/vlp/pipeline.py`)
- Educational QA (`src/vlp/educational_qa.py`, `src/vlp/voice_sync_qa.py`, `src/vlp/qa.py`, `src/vlp/lesson.py`)
- Dashboard and Library (`src/vlp/dashboard/`)

Reuse, extend or refactor existing components. Never create duplicate engines or parallel
production pipelines without explicit approval. A module, API, metadata field or passing
unit test does not establish successful integration.

## 4. Source-Dependent Teaching Integrity

Every question and teaching activity must identify its required supporting educational
material. Automatically resolve dependencies using existing Source Intelligence, Subject
Strategies, Pedagogy Planner and Lesson Preparation.

| Concept | Required Supporting Material |
|---|---|
| उतारा आकलन | Complete relevant passage |
| कविता आकलन | Relevant poem preserving line and stanza order |
| संवाद आकलन | Actual dialogue |
| जाहिरात आकलन | Original advertisement |
| Vocabulary | Target words and contextual examples |
| Grammar | Applicable rules and example sentences |
| Sequencing | Original events or statements |
| English comprehension | Original reading passage |
| Mathematics | Complete problem statement, given values and required expressions |
| Geometry | Relevant figures, dimensions and labels |
| Data interpretation | Original graph, chart or table |
| IQ | Required pattern, sequence, matrix or figures |
| Science | Relevant processes, diagrams and experimental context |
| Geography | Relevant maps and labels |
| History | Relevant facts, chronology and contextual evidence |

- Preserve supporting material throughout extraction, preparation, lesson JSON, scene
  composition, rendering and QA.
- Display the actual complete relevant source material before dependent questions.
- Keep or redisplay relevant evidence during worked examples and answer explanations.
- Highlight exact supporting words, poem lines, figure components or calculation steps.
- Split lengthy material into readable sequential scenes without losing essential information.
- Never explain a question using supporting material that the student has not been shown.
- Source information existing only in metadata is insufficient.
- Recover missing context or replace the whole exercise. Unresolved essential gaps preclude a finished lesson.

## 5. Pedagogical Composition

- Make verified syllabus objectives, concept-family strategies and actual pedagogical plans
  drive lesson composition. Do not use one generic slide sequence for every concept.
- Include, where pedagogically applicable:
  - Engaging introduction.
  - Clear conceptual explanation.
  - Contextual examples.
  - Solving methodology.
  - Concrete worked demonstrations.
  - Common mistakes and corrections.
  - Verified examination questions.
  - Evidence-based answer explanations.
  - Genuine independent practice.
  - Memorable revision.
- Examples must demonstrate the concept rather than repeat syllabus objectives or generic
  learning instructions.
- Independent practice must use new, unseen, verified or deterministically validated
  questions. Repeated questions may be used for revision but must not qualify as
  independent assessment.
- Never present an incorrect common mistake as a recommended revision takeaway.
- Preserve question_ref and printed option order. Check available official keys and
  resolve contradictions against them. Independently solve unkeyed questions and
  cross-check evidence. Label original practice, record validation and retain applicable
  final-review flags. Replace unresolved items with validated equivalents without
  inheriting official attribution. Never invent keys or human verification.
- Explain why the correct option is correct and why every incorrect option is incorrect.

### Mandatory Educational Depth and Adaptive Video Duration

- Videos typically range from **3–6 minutes (180–360s)** and **may exceed 6 minutes** when
  educationally justified by concept complexity, syllabus weight, source length, worked
  demonstrations, or independent practice requirements.
- Never truncate essential teaching material (complete passages, full poem stanza
  explanations, step-by-step worked demonstrations, or unseen independent practice) just to
  stay under 6 minutes, and never pad a simple complete concept to hit a minimum length.
- Apply this adaptive depth policy across **Depth Profiles** (`src/vlp/depth_profiles.py`),
  **Pedagogy Planner** (`src/vlp/pedagogy_plan.py`), **Teaching Bank**
  (`src/vlp/teaching_bank.py`), **lesson composition** (`src/vlp/exam_lesson.py`),
  **narration**, **assessment**, **optional LLM orchestration** (`src/vlp/ai_enhancer.py`),
  and **Dashboard workflows** (Prep, Studio, Planner, Batch, QA).
- Verify adaptive duration and educational depth through **actual generated videos** during
  the existing qualification phase, recording honest justification whenever a lesson runs
  shorter than 3 minutes (complete concise concept) or longer than 6 minutes (justified
  depth).

## 6. Slide Schema and Cue Integrity

- Preserve compatibility with existing supported slide kinds in `src/vlp/lesson.py`:
  `KINDS = ("hook", "steps", "flow", "mcq", "practice", "recap", "text")` and
  `QUESTION_KINDS = ("mcq", "practice")`. These are **supported scene types**, not
  mandatory teaching stages for every lesson.
- Extend existing schemas only when required by genuine pedagogical or visual needs.
- Preserve exact alignment between narration segments, semantic cues, visual elements,
  `figure_marks`, option reveals, thinking pauses and measured audio durations.
- Use existing supported cue conventions (`@r1..@rN`, `@o1..@oN`, `@p1..@pN`, `@b1..@bN`,
  `@ans`, `@method`, `@why`, `@why_right`, `@why_wrong_N`, figure marks) and validate
  their actual renderer consumption.
- Present non-spoiling solving guidance before revealing answers.
- Determine reading and thinking time from concept complexity, source length, question
  difficulty and student level. **Do not enforce a universal five-second timer.**
- Use appropriate localized spoken number forms (`src/vlp/speech.py`,
  `src/vlp/marathi_numbers.py`) and preserve numerical correctness.
- When modifying schemas, update validators, generators, templates, renderer consumers,
  editor contracts, documentation, backward-compatible handling and tests together.

## 7. Contextual Visual Intelligence

- Automatically locate and associate crops with slides. Machine-check source identity,
  page, bounds, completeness, legibility, labels, relevance, aspect ratio and placement.
  Record provenance, hash, validation and rights. Recheck when inputs or settings change.
  Machine validation never changes human verification records or grants permission.
  Require documented rights for the intended use. Flag private-only content for final
  rights review. When reuse is unsupported, use a licensed alternative or an original
  diagram drawn from facts. Reflow or split scenes if an essential visual cannot fit.
- Use the existing Visual Asset Router, asset registry, permitted figures,
  contextual layouts, programmatic diagrams, reusable illustrations (`src/vlp/render/icons.py`),
  teaching styles and renderer.
- Visual composition must be driven by pedagogical requirements rather than decorative themes.
- Support contextual storytelling, evidence highlighting, word comparisons, worked
  mathematical demonstrations, reasoning transformations, labelled diagrams, process
  explanations and visual revision.
- Prefer relevant permitted illustrations and verified figures. Use original deterministic
  diagrams where appropriate.
- Teach through meaningful visual demonstrations instead of repeatedly displaying generic
  text cards.
- Track: **Required visual → Selected asset → Actual placement → Visible rendered output → QA verification.**
- Missing essential visuals must not silently pass QA.
- Verify typography, clipping, overlap, missing glyphs, readability, visual relevance and
  age appropriateness.

## 8. Narration and Animation

- Reuse existing speech normalization, pronunciation rules, TTS (`src/vlp/tts.py`),
  measured audio timing (`src/vlp/audio.py`), word timestamps (`.words.json` /
  `Edge TTS WordBoundary`), semantic cues and progressive animation capabilities.
- Narration must explain rather than simply read displayed content.
- Synchronize narration with words and phrases, source evidence, contextual illustrations,
  diagram labels, mathematical solution steps, reasoning transformations, and option
  elimination / answer explanations.
- Avoid artificial duration padding, repetitive narration and meaningless animations.
- Verify actual audio and visual synchronization. Report unsupported timing or voice
  capabilities honestly.

## 9. Shared Optional LLM Orchestration

- Reuse and extend the existing shared provider architecture (`src/vlp/ai_enhancer.py`,
  `src/vlp/cloud_explainer.py`, `src/vlp/ollama_explainer.py`).
  - **Currently implemented in `src/vlp/`:** **Gemini** (`cloud_explainer.py`),
    **Groq** (`cloud_explainer.py`), **OpenRouter** free-tier (`cloud_explainer.py`:
    `openrouter/free` / `:free`-only guard, `OPENROUTER_API_KEY`), and **Ollama**
    (`ollama_explainer.py`).
- Do not introduce independent provider implementations inside individual educational engines.
- Allow validated LLM assistance for: source understanding, Teaching Bank drafting, subject
  strategy recommendations, pedagogical planning, contextual visual planning, natural
  narration, assessment suggestions, semantic animation planning, and advisory educational QA.
- Structured AI recommendations must be consumed by actual existing engines.
- Provide the model with verified source context, supported schemas, available visual assets
  and renderer capabilities.
- Validate AI recommendations before execution.
- Preserve deterministic-only production with zero LLM calls, including fallbacks.
- Enforce approved provider and model selection, secure credentials (environment variables
  only), external-processing consent, free-tier cost restrictions, caching (including
  editable input digest so teacher edits are never overwritten), quotas, timeouts, bounded
  retries, provenance and explicit fallback policies.
- Never silently switch to paid models or unauthorized providers.
- Never allow AI to fabricate official objectives, answers, evidence or unsupported assets.
- Never overwrite reviewed content with unreviewed AI drafts.
- Respect teacher corrections and validate locally. Reserve human judgment for final review.

## 10. Mandatory Dashboard Functional Integration

Dashboard functional integration **is within this skill's scope**. Pure CSS and unrelated
visual styling are outside its scope.

Verify applicable integrations with:
- Source Master (`src/vlp/dashboard/sources_worker.py`, `source_jobs.py`, `library.py`)
- Lesson Prep (`src/vlp/dashboard/prep_workspace.py`, `static/js/prep.js`)
- Lesson Studio (`src/vlp/dashboard/studio.py`, `static/js/studio.js`)
- Planner (`src/vlp/dashboard/planner.py`, `static/js/planner.js`)
- Batch (`src/vlp/dashboard/batches.py`, `static/js/batch-history.js`)
- Slide Editor (`src/vlp/dashboard/slide_editor.py`, `slide_quick_actions.py`, `edit_persistence.py`, `static/js/slide-editor.js`)
- Chunks QA (`src/vlp/dashboard/sprint17_workflow.py`, `static/js/views.js`)
- Library (`src/vlp/dashboard/library.py`, `static/js/library.js`)
- AI provider configuration (`GET /api/ai/status`, `GET /api/v2/capabilities` in `src/vlp/dashboard/app.py`)

Use shared production services for Dashboard and CLI workflows. Verify that actual
Dashboard actions invoke the relevant enhancement engines. Do not create disconnected API
endpoints, frontend-only controls, duplicated workflow logic or simulated reports.
Preserve existing UI functionality while extending its capabilities.

## 11. Existing-Video Upgrade and Production Lifecycle

Every applicable enhancement must work across:
- New video generation.
- Existing-video upgrades.
- Full lesson rebuild and re-render.
- Render-only regeneration.
- Selective scene and audio regeneration.
- Automatic restitching.
- QA-only revalidation.
- Single and bulk production.
- Newly discovered supported series.

A full rebuild must invoke the latest applicable enhancement engines and invalidate stale
derived artifacts when necessary. Render-only operations must not unnecessarily modify
reviewed teaching content or trigger AI calls. Preserve original revisions, episode
identities, teacher corrections, reviewed content and source provenance. Ensure correct
cache invalidation, dependency tracking and stale-approval invalidation.

## 12. Platform-Level Generalization

Develop reusable capabilities rather than lesson-specific, unit-specific or exam-specific
fixes. For supported new series, automatically resolve:
- Exam, class, paper, subject and medium.
- Official syllabus and objectives.
- Available source material and verified answer keys.
- Concept family and teaching strategy.
- Pedagogical and visual requirements.
- Optional AI authoring configuration.
- Production readiness and quality blockers.

Supported new objectives must not require separate Python development, manual slide
templates or Dashboard changes. Only genuinely unsupported concept families may require
reusable strategy extensions. Missing educational material must trigger explicit
teacher-input requirements. Use उतारा आकलन, कविता आकलन and विरुद्धार्थी शब्द as initial
qualification examples, not implementation boundaries.

## 13. Mandatory Educational Quality Gates

Extend existing validators and QA engines (`src/vlp/lesson.py`, `src/vlp/educational_qa.py`,
`src/vlp/voice_sync_qa.py`, `src/vlp/qa.py`) rather than introducing duplicate quality systems.

Repair defects before qualifying the affected output. Bound retries, revalidate
replacements and isolate failures by episode. If essential evidence or correctness
remains unresolved, report the precise error and next action. Keep a clearly labelled
preview when feasible. Never count silent or incomplete previews as finished videos.

Check for the following defects.
- Missing or unverified supporting material.
- Supporting material absent from the rendered output.
- Incomplete passages or poems that prevent comprehension.
- Missing diagrams, patterns, charts or tables required to solve a question.
- Unsupported or incorrect answer explanations.
- Missing worked examples.
- Missing genuine independent practice.
- Incorrect or misleading revision.
- Generic filler or repeated explanations.
- Unverified answers.
- OCR corruption affecting educational correctness (PDF footers, embedded next questions, mixed-script noise, oversized leaked options).
- Required visuals missing from rendered frames.
- Invalid semantic cues or audio synchronization.
- Unsupported or invalid AI-generated teaching content.

Use deterministic checks where reliable. AI QA is advisory. Carry subjective judgments
such as natural pronunciation into final review. Keep correctness errors blocking
and review warnings separate from failures.

## 14. Trace applicable capabilities

Trace the caller through lesson data and renderer consumption to output and QA.
Use the existing wiring guide when relevant. No separate matrix is required.

Distinguish: **Implemented** · **Runtime-reachable** · **Consumed** · **Rendered** ·
**Educationally qualified**. Do not mark a feature complete merely because a module exists,
an endpoint responds or synthetic tests pass.

## 15. Inspect → Change → Verify Workflow

### Inspect
- Read `AGENTS.md` and current execution checkpoints (`docs/NEXT_TASK.md`).
- Verify current branch, commit and local changes.
- Review existing implementations before creating new components.
- Trace actual Dashboard and CLI production callers (`vlp --help` / `python -m vlp --help` first when checking CLI flags).
- Inspect lesson JSON and prepared records across representative subjects.
- Identify schema, source, cache, rendering and lifecycle dependencies.

### Change
- Make focused root-cause corrections.
- Reuse existing engines and shared contracts.
- Integrate upstream and downstream consumers.
- Preserve backward compatibility.
- Update affected documentation, templates, validators, APIs, Dashboard workflows and tests together.
- Avoid unnecessary dependencies and unrelated development.

### Verify
Run focused regressions during iteration. At release milestones and before integration run
- `ruff check src tests`
- `mypy src/vlp`
- `pytest -q`
- Applicable Dashboard integration and browser/DOM tests (`tests/*.mjs` / `node --check`).

Inspect actual rendered outputs, contact sheets (`contact-sheet.png`), layout reports
(`work/layout.json`), timeline cues (`work/timeline_cues.json`), source traces, audio
evidence and QA reports (`qa.json`). Add negative tests that prove missing source
dependencies, invalid answers, incorrect revision, stale caches and disconnected workflows
cannot silently pass.

## 16. Mandatory Output-Based Qualification

Start with Class 4 Maths ST-1-1 and ST-1-3 and Marathi ST-1-1 through real production
callers. Check transfer to poetry, vocabulary and IQ as applicable. Compare preserved and
regenerated voiced final.mp4 revisions, contact-sheet.png, review.md, timing and QA.
Watch relevant frames and listen to narration. Inspect evidence during questions,
thinking time, answer reveals and phone readability. Use reference videos for comparison
only. Benchmark feedback never gates bulk generation.

## 17. Repository and Documentation Integrity

Follow AGENTS.md. Record the problem, change, before/after evidence, checks, limitations
and next action concisely in docs/NEXT_TASK.md. Update other references when affected.
Distinguish historical evidence from current observations. Report inaccessible media.

## 18. Hard Constraints

- Never weaken schema validation, educational QA or existing tests to make changes pass.
- Only the owner confirms rights and readiness at final review, runs `vlp signoff`
  and `vlp approve`, and publishes. Block approval and publication for unresolved
  critical errors or rights issues. Never fake review, set VLP_ALLOW_NONINTERACTIVE_APPROVAL=1
  or upload on behalf of the owner. Default to private or unlisted.
- Never fabricate educational sources, official questions or verified answers.
- Never overwrite teacher-reviewed explanations with unreviewed AI output.
- Never introduce mandatory AI dependencies or unauthorized paid services.
- Never commit secrets, API keys, private source PDFs or generated output artifacts.
- Preserve archived originals and create safe revisions for upgrades.
- Never create duplicate engines or disconnected production workflows.
- Follow the scoped Git workflow in AGENTS.md. Preserve unrelated work.

## Final Completion Rule

No VLP enhancement is complete until all applicable previous and recent developments are
correctly integrated through the actual production pipeline and Dashboard, backward
compatibility and educational correctness are verified, and the resulting output
demonstrates the intended improvement.
