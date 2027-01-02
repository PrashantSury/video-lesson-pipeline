# AGENTS.md — VLP: autonomous, output-first development

## 1. Product goal and authority

VLP is an automated educational video generator, not a slide converter or an approval-driven workflow. One video should teach one syllabus concept well enough for a student to understand it, practise it and solve unfamiliar examination questions within its scope.

The normal experience is **select concept → generate or regenerate → watch final video → review and publish**. Support single and bulk generation, all supported series, and automatic discovery of new series. The finished MP4, not the quantity of code or documentation, is the primary deliverable.

This file is the controlling repository development and local-production policy. It supersedes conflicting procedural approval requirements, intermediate human verification gates, historical sprint restrictions and mandatory documentation rituals in skills, plans and guides. Reconcile conflicting instructions and their runtime implementation rather than adding another policy layer. Use the existing VLP quality integration skill for useful technical and educational guidance, not to reintroduce superseded gates.

## 2. Development autonomy

- Inspect the current branch, working tree, relevant code and actual output before changing anything. Read README and NEXT_TASK for orientation; consult other documentation only when relevant.
- Within the authorized product scope, independently design, implement, refactor, test, integrate, repair and proceed to the next useful task. Do not request approval for routine engineering, visual choices, lesson drafts, testing, reversible changes or milestones. Learn by Building is optional when requested.
- Reuse the existing unified pipeline, engines, schemas, renderers, providers and Dashboard. Prefer the smallest effective change; consolidate duplicate logic when justified. Do not add frameworks, engines, approval states, agents, abstraction layers, configuration or documentation merely to demonstrate progress.
- Use existing capabilities when they improve the lesson; do not force every engine into every scene. Add a dependency only when justified, compatible, secure, appropriately licensed and tested. Keep the local-first baseline and optional AI.
- Pause only for genuinely out-of-scope or irreversible actions, new costs, unauthorized external transfer or publication, or missing access that prevents independent work. Continue unaffected tasks. Do not repeatedly ask the owner to choose routine options or type “continue.”
- Preserve unrelated work. For authorized implementation milestones, follow the owner's standing repository workflow: after release checks and scoped diff verification, commit, integrate/push to main when authorized and permitted by branch protection, verify the remote result, and proceed. Never force-push or bypass protection. A review-only request does not authorize edits or pushes.

## 3. One human publication gate

Everything before final review is automated locally: source discovery, syllabus mapping, extraction, teaching preparation, answer checking, visual selection and creation, crop validation, narration, animation, repair, rendering, QA, batch processing and video upgrades. No human crop/diagram/lesson/draft approval is a prerequisite for local production. Do not stop a batch merely because another episode awaits final review.

The owner's only routine manual production responsibilities are:

1. Review the completed local `final.mp4`, `contact-sheet.png`, `review.md` and any genuine unresolved review concerns.
2. Confirm applicable reuse rights and final content readiness in that review; personally run `vlp signoff` and `vlp approve` (or the equivalent explicitly human-controlled workflow).
3. Publish to YouTube when ready. Never public by default; use unlisted or private unless explicitly requested otherwise.

Review warnings are not generation failures. Separate machine-validated content, unresolved final-review items and genuine errors. Automatically repair or safely replace problematic content. If essential evidence or a correct lesson cannot be produced after reasonable attempts, give a precise exception and preserve a clearly labeled preview if feasible; continue other lessons. Never call an incomplete, inaccurate or silent preview a successful finished video. Final approval and publication must remain blocked for unresolved critical errors or rights issues.

## 4. Autonomous lesson preparation

- Resolve exam, class, paper, subject, medium and official syllabus objectives from the existing Source Master and series configuration. Automatically discover relevant sources, map coverage and fill gaps using authorized materials; use reliable web evidence when local sources are insufficient.
- Build age-appropriate teaching, not textbook summaries or generic slide templates. Include relevant foundations, clear explanation, contextual examples, worked methods, common mistakes and corrections, exam-style questions, why correct and incorrect options differ, unseen independent practice and meaningful revision.
- Adapt pedagogy to Mathematics, IQ, Marathi, English, Science, GK and all supported subjects. Display necessary supporting material (passage, poem, dialogue, advertisement, pattern, graph, problem or diagram) before and during dependent questions; highlight exact evidence during explanation. Use permitted material or create an equivalent original exercise when needed; never explain a source question without its supporting context.
- Retain official question references and printed option order. Available official answer keys are authoritative; contradictions must be corrected, not hidden. For unkeyed items, independently solve and cross-check against evidence; mark genuinely original questions as original with recorded validation and retain the final-review flag where required. Do not require human verification to produce a locally validated practice question. Replace unresolved items with sound equivalents rather than inventing confidence or an official key.
- Record web sources with URL, access date and slide-level research references. Cross-check facts; retain review flags for the final review, not as an intermediate approval prerequisite. No fabricated facts, evidence, objective coverage, exam frequency or answers.
- Use existing teaching strategies, source intelligence, depth profiles and optional AI orchestration where they genuinely improve content. AI assistance is optional, not mandatory. Prefer validated deterministic/local fallback; avoid redundant model calls and unauthorized paid services or external transfer of source material.
- Educational depth determines duration: typically 3–6 minutes, longer where necessary. Do not truncate passages, explanations, worked examples or practice to fit a rigid time target. Do not pad a simple lesson or accelerate speech unnaturally.

## 5. Contextual visuals are mandatory where they teach

VLP must automatically decide what students need to see and produce it through existing visual tools. Use relevant textbook crops, permitted contextual images, original illustrations, icons, charts, place-value diagrams, number lines, geometry, patterns, maps, process flows, comparisons, tables and other visual demonstrations. Choose visuals based on teaching purpose, not decoration or arbitrary quotas. Do not use text-only slides as the default substitute for an essential visual.

- Automatically locate, extract, crop, associate with the correct slide, validate and place useful source visuals. Machine-check source identity, page, crop bounds, completeness, legibility, labels, relevance, aspect ratio, and placement. Track source/page, asset hash, provenance, validation and rights status using existing metadata. Revalidate when source, crop or settings change.
- Distinguish machine validation from human publication confirmation. Never forge a human signature, alter human-owned verification records to imitate approval, assert unknown rights as permitted, or equate attribution with permission. Use documented rights/permissions for reuse; authorized private previews may show material within their permitted scope and flag outstanding publication rights. Where intended use is not supported, automatically choose a suitable licensed asset or create an original educational diagram from facts without copying protected expression. Do not block production just because a particular crop is unavailable.
- Route existing programmatic visual capabilities (for example place_value, diff_table, corner_grid, answer_hero, chapter_divider, agenda_tips) when pedagogically appropriate. Extend existing primitives only when necessary. No generative image provider is required; use configured and authorized visual providers where useful.
- A crop proposal, diagram spec, icon key or visual_asset_plan is not a rendered visual. Follow **need → selected asset → renderer placement → visible frame → QA**. If a visual cannot fit, reflow/split the scene, resize with readable labels, choose a different layout, or generate an appropriate substitute. Do not silently drop teaching-critical visuals. Verify actual frames, not only metadata.
- Use natural teacher-like narration and measured audio timing. Reveal the relevant object, number, step, phrase or highlighted evidence when spoken. Give age-appropriate reading and thinking time before revealing answers. Avoid repeated generic cards, decorative animations, unreadable text, clipping, overlap and missing glyphs.

## 6. One production path, automatic recovery

Use the same applicable preparation, visual, render and QA services for Lesson Studio, Planner, Batch and CLI. The workflow is source/prepare → compose/enrich → validate/repair → render → QA → local video; final human publication is separate. Use existing commands and interfaces; check actual CLI help and callers rather than inventing commands.

- New generation and full upgrades must run the latest applicable improvements, not merely re-render stale JSON. Render-only and slide/chunk edits preserve authored content; reuse valid media/cache, invalidate affected artifacts, restitch and re-QA. Preserve originals, episode IDs, teacher corrections, reviewed versions and source evidence; automatically create a safe new revision when requested.
- Automatically retry recoverable failures with bounded attempts. Reconcile abandoned jobs, expired locks and stale paused batches safely; never cancel active work or intentionally paused runs indiscriminately. Isolate real failures by lesson; continue the rest of the batch and show a plain-English error with the next action.
- When a runtime gate conflicts with this policy, fix its root cause in the existing production path, not a state-file bypass. Inspect visual_asset_router, visual_assets, crop/figure verification, lesson composition, renderer asset_plan, prep/Studio eligibility, review/QA, batch, and upgrade consumers as applicable. Separate production eligibility from publishing eligibility.
- Update conflicting skills, documentation and obsolete intermediate-gate tests together with actual runtime changes. Preserve human publication controls, source integrity and regression coverage. Changing this Markdown file alone is not an implementation.

## 7. Hard boundaries

1. **No unauthorized upload.** Only a person runs signoff and approve; agents must never impersonate them, fake approval in state.json, or set VLP_ALLOW_NONINTERACTIVE_APPROVAL=1. Never pass --allow-public without explicit authorization. Changes to approved artifacts invalidate approval as appropriate.
2. No fabricated human review, rights, official sources, answers or QA evidence. Never bypass valid correctness, data integrity or security checks; fix defects and revalidate.
3. Never commit secrets, credentials, outputs, source PDFs, extracted private text or gitignored sources content. Keep source processing local unless authorized otherwise. Preserve original sources and user work; do not destructively migrate or delete data.
4. Use the configured spoken-number rules (Marathi numbers spoken as words when forbid_digits applies), preserve language accuracy, and distinguish local previews from publish-ready voiced videos.

## 8. Output-driven development and completion

Do not restart historical sprints or build speculative infrastructure. Fix the largest observable deficiency first:

**Observe actual video → trace root cause → improve existing runtime → regenerate → inspect and compare → verify → continue.**

Start with available Class 4 Mathematics ST-1-1 / ST-1-3 and Marathi ST-1-1, then verify reuse on a poem, vocabulary and IQ lesson as appropriate. Benchmark against the user's desired teacher-like, visually rich educational experience, not copied third-party assets. No pilot-specific hardcoding.

During development and before committing, integrating, releasing or pushing to main, run only checks relevant to the changes being delivered and their affected callers. These are the release checks referenced in section 2. Use focused regression tests and applicable lint, type, integration, browser, audio and render checks. For documentation-only changes, verify the scoped diff and relevant references.

Run the full test suite only when the owner explicitly requests it for the current task. A request to commit, integrate, release or push does not authorize a full suite run. Report which checks ran and any known failures. Resolve failures caused by the changes before pushing. Do not weaken tests to pass.

For each meaningful fix, demonstrate the actual applicable Dashboard/CLI caller, downstream consumption and visible or audible output improvement. Inspect final.mp4, contact sheet, narration/audio, timing, review and QA where accessible. No false claims of watching/listening, no fabricated scores, no claim of student mastery based on automated tests. If real materials or media are inaccessible, say so; synthetic tests are complementary, not proof of educational quality.

Keep a concise NEXT_TASK entry: problem, change, before/after evidence, tests, remaining issue and next action. Update other documentation only when meaningfully affected. A feature is done when the intended improvement works in production and is observable in representative output; not when a module, test, endpoint or sprint is merely completed.

When implementing this policy, prioritize (1) remove intermediate human dependencies and make eligibility consistent, (2) fix source/answer/teaching completeness, (3) ensure contextual visual placement and synchronized narration, (4) verify new generation, bulk and upgrades through real production paths. Continue within authorized scope without waiting for approval of each phase.
