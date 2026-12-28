# PDF evidence scenes

Use the Class 4 Marathi passage-comprehension objective to qualify a shared visual workflow. Students should see the original paragraph, attempt the question, and see the supporting line in context when the answer appears.

## Slide design

Use the side-by-side evidence design for the first lesson. Keep the original paragraph crop visible on the left and the question and choices on the right. Use the selected theme's evidence highlight and correct-answer colors. Boxed and open versions share the same data and timing. Introduce an arrow only when its placement stays clear of text. On long passages show the readable evidence region during the answer, with the full passage available on preceding reading slides.

## Execution order

1. Reuse the existing prepared figure and provenance line IDs. Tie the overlay directly to the existing answer cue and prove the timing with a synthetic PDF. The first implementation is in the shared figure validator and compositor. It uses the regular script, review, render, QA, and chunk paths.
2. Extend the shared lesson builder called by Lesson Prep and Studio. Start from the question's explicit passage source and official answer. Use existing source indexing, crop directives, provenance, and verification to produce the paragraph crop. Carry stable question and paragraph identities through preview, Batch, and regeneration. Preserve teacher edits and saved video revisions. Surface missing or ambiguous passage evidence in Lesson Prep.
3. For direct questions, prefer an unambiguous local match. For inference and scene suggestions, add a structured draft task to the existing provider wiring. Return candidate line IDs, a teaching explanation, and an allowlisted visual type. Validate IDs against the current source revision and the approved answer. Keep coordinates, asset paths, timings, and executable instructions in VLP. Send only the required excerpt to an explicitly configured cloud provider. Cache validated drafts and fall back to local matching, Ollama, or teacher review when a free quota is exhausted.
4. Qualify the same approved scene, voice, and theme with HyperFrames after the repository's renderer decision. Compare source legibility, cue timing, incremental rendering, and readability on a phone. Keep FFmpeg for chunk encoding, audio, and stitching. Evaluate Manim separately with a diagram-heavy lesson where animation carries instructional meaning.
5. Compare a complete VLP lesson with the NotebookLM reference. Evaluate passage grounding, distractor explanations, purposeful visual variation, Marathi narration, and pacing independently. Roll the workflow out to additional objectives after the real-PDF pilot passes.

## Pilot acceptance

Select an authorized PDF and a mapped MCQ in Lesson Prep. Build, preview, and render the lesson without manually entering crop coordinates. The correct source paragraph appears at readable size. The evidence is invisible before the answer and correctly positioned at reveal. An ambiguous match creates a review item. The figure verification and publishing gates continue to apply. Repeat the pilot with a scanned PDF, then regenerate the episode and update a single chunk to verify revision and cache behavior.

## Handoff

The first change supports provenance-backed answer highlights in prepared question slides. Automatic passage selection, crop creation from mapped question data, the connecting arrow, provider changes, and adapter work are subsequent milestones. The qualification fixture is synthetic. No actual exam source or model API is needed for the first change.

The local checkout passed Ruff, mypy, and the focused reading flow, figure layout, and crop suite (77 tests). The offline fixture renders a passage-question chunk, checks the answer follows the timer, and verifies that the overlay is transparent before the answer and uses the theme color at reveal.
The Studio, Slide Editor backend, and batch upgrade regression suites also passed (136 tests).

## Design A implementation

The `evidence` MCQ layout keeps choices as open text. The timer runs with the PDF hidden. The answer cue reveals the one- or two-line source crop, the theme-colored highlight, and the correct choice. A vector arrow connects the evidence to a single correct option. Existing verified crop mapping can attach an opted-in crop directive and supply the line marks. Removing that mapping also removes its evidence layout and marks. Automatic discovery and cropping from an unprepared question remain the next step.

Verified the before-and-after frames of the rendered synthetic passage question, plus the mapping and removal regression. This establishes the render path and does not qualify a real Marathi exam PDF.

## Hybrid design and official-source pilot

The evidence image sits inside one lightly bordered panel. The options stay as open text. The panel and its marks reveal together, and the renderer cache invalidates earlier versions of that evidence layout.

The Class 4 Marathi Paper 1 Set A paper dated 26 April 2026 and the matching MSCE final key were stored and indexed in their subject folders, with download URLs and checksums in the local provenance log. The pilot used PDF page 4, Q15. Set A keys option 3. The supporting passage shows that the bird improved before the mother gave it soaked dal. The source uses legacy Marathi font encoding. Marathi OCR recovered two evidence lines from explicit text anchors without selecting pixel coordinates. The crop is pending human verification.

For evidence directives, an anchor without an end anchor now selects just its matched lines. Longer, ambiguous, or unreadable selections require a narrower anchor or review. The next step is to derive the anchors from the mapped question in Lesson Prep and verify that long printed lines stay legible at phone size.

## Lesson Prep provenance milestone

Paper extraction now records the supporting passage's PDF page range and checksum separately from each question's location. The mapping survives template preparation and reaches the generated MCQ as provenance. On the April 2026 Set A paper, OCR located Q15 on page 4 and Q16–17 on page 5, and linked all three to the passage on page 4. A regression fixture covers the cross-page case.

Next, resolve candidate quotes only within that passage location and source revision. Use the existing crop directive when the evidence is unique. Keep a review item when quotes are absent, ambiguous, or span unsupported pages.

### Evidence quote resolution

Lesson Prep accepts an optional `evidence_quote` on a mapped MCQ. A supplied quote must occur only once in its mapped passage, and the question must match the official answer key. For a single-page passage, the builder adds a normal pending figure directive bound to the source checksum. The existing crop command resolves the quote on the PDF page and enforces the one- or two-line limit. An existing directive stays in place if the proposed evidence changes.

This slice takes a supplied quote. Automatically proposing the evidence quote and running the pending crop from Lesson Prep are subsequent steps. The existing human crop verification still applies.

Lesson Prep now also selects a unique verbatim answer for direct location questions with an official key match. It prepares matching pending crops and reports questions needing a quote, mismatched sources, and crops awaiting verification in the preview. A rebuild attaches an existing verified crop. Inference and negative questions still require an evidence quote.

### Adaptive wide evidence reveal (27 December 2026)

The shared compositor uses the same provenance-based text-size estimate as Lesson Prep and QA. When the side-by-side crop is below the acceptable threshold and a wider answer-only panel measurably improves it, the question is displayed across the ordinary canvas before the answer; at `@ans`, the choices give way to the wider original crop, its line marks and a visible correct-answer summary. The rationale remains visible below the evidence. The normal side-panel design and arrow are unchanged when readable, when evidence size is unknown, or when enlargement would not help. If the enlarged crop remains below the target, the readability warning is retained. No figure directive/schema change or approval is made.

The focused synthetic PDF tests exercised timing, estimated text size, the real FFmpeg chunk, and invalidation of the cached chunk and stitched key when evidence quality metadata changes. Frame inspection also caught a spurious overflow report on wide-evidence wrong-option `why_steps` labels (`fit()` height `30` vs 34px line height), fixed in `dc92086` (`40` px) and covered by regression tests before fast-forward merging to `main`. This is not a qualification of Q15 or a human-verified crop. The official PDF and local Windows project are not available in this checkout. A matched real-photo/Marathi voiced preview remains a separate gate.

### Structured evidence drafts (27 December 2026)

`src/vlp/evidence_drafter.py` adds structured evidence selection for inference and negative passage questions on top of the existing `ollama_explainer` and `cloud_explainer` providers. Direct location questions still run the deterministic local matcher first and never call AI; teacher-supplied `evidence_quote` values are preserved untouched.

- Prompts contain only the question stem, printed options, verified official answer number(s), numbered passage sentences (`L1`, `L2`, ...), and allowlisted visual types (`evidence_crop`, `evidence_with_distractor`, `contextual_layout`) — never file paths, checksums, coordinates, timings, or commands.
- Model responses are strictly validated (1–2 unique candidate IDs, non-empty plain-text explanation, allowlisted visual type). Consecutive lines resolve to their exact unique substring in the normalized passage; non-consecutive pairs keep separate `evidence_quotes` without synthesizing a misleading span.
- Cloud providers (`gemini`, `groq`) require explicit `consent=True`; HTTP 429/error/invalid output falls back to local Ollama when configured or returns a plain `needs_review` item. Valid drafts are cached under `<episode_dir>/evidence-draft-cache/` keyed by source checksum, page range, question, options, answer, provider, model, language, and passage, and refuse changed source PDFs.
- Wired into `POST /api/v2/prep/evidence-draft` (`prep_workspace.draft_evidence_for_objective`), `exam_lesson.py` provenance carry-through, and the Lesson Prep UI (`prep.js` `#prep-evidence-draft`, `.prep-evidence-box`, and editable `mcqs[n].evidence_quote` via `_MCQ_FIELDS`). Only MCQs with `field_statuses[mcqs.<idx>.answer] == "VERIFIED"` are drafted; all results stay `NEEDS_REVIEW` and never auto-verify crops or bypass human gates. Verified with `tests/test_evidence_draft_ui.mjs`, `ruff`, `mypy`, and the focused pytest suite.
