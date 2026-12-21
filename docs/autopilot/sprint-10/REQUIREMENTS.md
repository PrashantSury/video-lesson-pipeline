# Sprint 10 requirements

[Plan and shared acceptance rules](README.md) · [Evidence](PROGRESS.md) · [Decisions](../DECISIONS.md)

Every listed behavior needs evidence. Each group inherits the plan’s design, testing and completion rules.

## Sprint 10.1 — Dashboard usability and re-rendering

Use the following delivery groups.

## 10.1A — Shared dashboard components

**R-10.1A** · Planned · Depends on 10.0 · Learn REST APIs, state management and reusable components.

Selection can disappear on page changes. planner.js filters rows and reads checked inputs. **Proposed approach** — Separate episode IDs from displayed positions.

- Reusable search.
- Filtering.
- Sorting.
- Pagination.
- Page sizes of 10, 25, 50 and 100.
- Default collapsed lesson details.
- Individual expansion.
- Expand All and Collapse All.
- Cross-page selection.
- Global production numbering.
- Reordering across page boundaries.
- Preference persistence.
- Consolidated warning messages without hiding distinct defects.

**Acceptance exercise** — Move item 10 to 11 across pages and refresh with selected IDs intact. **Design question** — Stable ordering ties?

## 10.1B — Activity and upload queue

**R-10.1B** · Planned · Depends on 10.1A · Learn REST APIs, state management and reusable components.

Stale eligibility risks duplicates. publish.py and publish.js guard submissions. **Proposed approach** — Recheck target and approval at submission.

- Search and filters.
- Sorting before pagination.
- Counts before pagination.
- Group activity history by lesson.
- Preserve UI state during refresh.
- Cross-page selection.
- Upload eligibility validation.
- Upload confirmation.
- Destination and visibility confirmation.
- Retry.
- Duplicate upload prevention.

**Acceptance exercise** — Simulate lost response and confirm retry cannot publish twice. **Design question** — Unknown remote outcome?

## 10.1C — Theme management and re-rendering

**R-10.1C** · Planned · Depends on 10.1B · Learn REST APIs, state management and reusable components.

Preview may differ from artifact. views.js offers preview-only card themes. **Proposed approach** — Compare desired style with saved render inputs.

- Theme selector.
- Theme gallery.
- Theme preview.
- Series-level preferences.
- Lesson-level preferences.
- Current rendered theme versus selected theme.
- Stale render detection.
- Individual re-render.
- Bulk re-render.
- Preservation of previous successful renders.
- Reapproval after material changes.

**Acceptance exercise** — Fail one bulk job and inspect prior output, stale badge and reapproval on success. **Design question** — Lesson override precedence?

## 10.1D — Audio generation and workspace import

**R-10.1D** · Implemented and tested · Depends on 10.1C · Learn REST APIs, state management and reusable components.

Imported media lacks editable structure. planner.js offers silent and voice modes, CLI imports finished media. **Proposed approach** — Validate workspace references before audio reuse.

- Silent preview to audio-enabled video.
- Compatible narration reuse.
- External structured lesson workspace import.
- Workspace validation.
- Re-rendering from structured lesson sources.
- Do not assume an MP4 alone is sufficient for editable lesson reconstruction.

**Acceptance exercise** — Reject MP4-only editing and change one spoken line in a valid workspace. **Design question** — Voice cache invalidation?

## 10.1E — Dashboard stabilization

**R-10.1E** · Implemented, owner acceptance pending · Depends on 10.1D · Learn REST APIs, state management and reusable components.

Small fixtures hide regressions. Dashboard has phase prototypes and synthetic tests. **Proposed approach** — Exercise A–D together in existing shell.

- Large lesson collections.
- Desktop and mobile validation.
- Marathi rendering.
- Textbook crop validation.
- Existing quality gates.
- Existing CI environments.

Reconcile each requirement with current implementation before assigning its status.

**Acceptance exercise** — Navigate 101 lessons on mobile and desktop and check Marathi crop and warning visibility. **Design question** — Collection size budget?

## Sprint 10.2 — Universal Examination Source Engine

This is the foundation for syllabus-driven educational production.

The owner has reported that the current Sources dashboard does not consistently expose expected syllabuses, previous papers, related answer keys, practice sets and practice answers.

The existing Fetch and manual upload mechanisms must be audited before redesign.

## 10.2A — Official examination pattern and existing configuration audit

**R-10.2A** · Audit prioritized ahead of 10.1B-E by owner. See [findings](10.2A-exam-audit.md) · Learn Requirement analysis and domain modelling.

Expected resources appear absent. fetch.py and source_jobs.py expose different inventories. **Proposed approach** — Trace each configured paper from provider to screen.

Required behavior

- Official examination pattern verification.
- Current examination configurations.
- Existing paper and subject mappings.
- Current source providers.
- Provider-specific discovery adapters.
- Existing source links.
- Fetch discovery.
- Download handling.
- Classification.
- Existing local source inventory.
- Existing source directory structure.
- Dashboard source listing.
- Manual upload processing.
- Indexing.
- Missing educational resources.
- Staged and ambiguous resources.
- Existing provenance.
- Known limitations.

Inspect the actual implementation of Fetch, dashboard source jobs, source workers and indexing.

Previously identified areas requiring verification include:

- Combined-paper PDFs being staged instead of filed.
- Subject-scoped dashboard source listing.
- Separate Fetch and dashboard upload tracking mechanisms.
- Optional indexing after Fetch.
- Missing dedicated practice-answer categorization.
- Year, medium and set matching.
- Provider discovery limitations.

Treat these as investigation targets, not automatically confirmed defects in the latest code.

Official examination information must be supported by evidence.

Record unavailable local files and inaccessible official sources as limitations.

**Acceptance exercise** — Compare one staged, one filed and one absent record with provenance and mark unsupported claims unknown. **Design question** — Which dated authority governs each level?

## 10.2B — Universal examination schema

**R-10.2B** · Planned · Depends on 10.2A · Learn Abstraction and configuration-driven architecture.

Class folders conflate preparation and admission. exam_profiles.py reads profiles alongside existing YAML. **Proposed approach** — Extend current configuration reader with optional fields.

Required behavior

- Configuration-driven examination definitions.
- Flexible levels.
- Optional stages.
- Papers.
- Subjects.
- Sections.
- Preparation and admission class distinctions.
- Examination year.
- Academic year.
- Medium.
- Syllabus version.
- Question paper sets.
- Applicable resource requirements.
- Backward-compatible configuration evolution.

Do not introduce separate competing configuration systems.

**Acceptance exercise** — Load legacy YAML unchanged and distinguish two stages with same paper name. **Design question** — Defaults for missing stages?

## 10.2C — Source master directory and destination resolver

**R-10.2C** · Planned · Depends on 10.2B · Learn SOLID, Strategy, Factory and safe path resolution.

Combined papers span subjects. sources_worker.py derives a subject path. **Proposed approach** — Resolve validated scope under a trusted root.

Support educational resources at:

- Examination scope.
- Level scope.
- Stage scope.
- Paper scope.
- Subject scope.
- Shared board or textbook scope where appropriate.

Proposed logical structure:

```text
sources/
├── inbox/
├── boards/
└── <exam>/
    ├── exam.yaml
    ├── syllabus/
    └── <level>/
        ├── class.yaml
        ├── exam-profile.yaml
        ├── catalog.json
        ├── provenance.jsonl
        ├── syllabus/
        └── <paper>/
            ├── paper.yaml
            ├── previous-papers/
            ├── answer-keys/
            ├── practice-papers/
            ├── practice-answers/
            ├── marking-schemes/
            └── <subject>/
                ├── syllabus/
                ├── books/
                ├── previous-papers/
                ├── answer-keys/
                ├── practice-papers/
                ├── practice-answers/
                ├── notes/
                └── index.json
```

Support optional:

- Stage directories.
- Examination year directories.
- Medium directories.
- Set identifiers.
- Version identifiers.
- Practical guides.
- Model solutions.
- Shared textbooks.

This is a proposed logical hierarchy, not a mandatory identical physical layout for every examination.

Required behavior

- Safe destination resolution.
- Classification rules.
- Path traversal prevention.
- Filename normalization.
- Original filename preservation.
- Conflict handling.
- Combined-paper storage.
- Shared resource references.
- Existing path compatibility.

Store a combined PDF once and associate it with multiple applicable subjects rather than duplicating the physical document.

**Acceptance exercise** — Reject traversal and symlinks and resolve one combined file for two subjects. **Design question** — Shared board ownership?

## 10.2D — Unified source catalog and resource relationships

**R-10.2D** · Planned · Depends on 10.2C · Learn Data modelling, idempotency and consistency.

Two imports can describe one document. SourceStore tracks uploads separately from Fetch logs. **Proposed approach** — Separate file digest from identity and relationships.

Required behavior

- Stable source IDs.
- Examination metadata.
- Level metadata.
- Stage metadata.
- Paper metadata.
- Subject associations.
- Resource type.
- Resource scope.
- Medium.
- Examination year.
- Academic year.
- Set.
- Version.
- Original filename.
- Relative storage path.
- SHA-256.
- Ingestion method.
- Source authority.
- Verification status.
- Classification status.
- Indexing status.
- Provenance.
- Resource relationships.
- Duplicate detection.
- Concurrent ingestion.
- Failure recovery.
- Catalog consistency.

Resource relationships should support concepts such as:

- answers_for
- solutions_for
- supersedes
- shared_with
- derived_from
- references

[D21](../DECISIONS.md#d21-source-catalog-storage-and-configuration-ownership) records the alternatives and the subsequent owner decision to use SQLite initially.

Keep the catalog independent of static YAML ownership.

**Acceptance exercise** — Race identical bytes from two channels and recover one file with both provenance events. **Design question** — How should a file move be recovered if SQLite still records a pending upload?

## 10.2E — VLP Fetch discovery and classification improvements

**R-10.2E** · Planned · Depends on 10.2D · Learn HTTP, retries, provider adapters and rate limiting.

Discovery can miss sets. fetch.py registers html_links and supports resume. **Proposed approach** — Route adapter candidates through shared classification.

VLP Fetch must support discovery, download, validation, classification, storage and indexing of applicable educational resources.

Resource categories include:

- Syllabus.
- Textbooks.
- Previous-year papers.
- Official answer keys.
- Revised answer keys.
- Practice sets.
- Practice answers.
- Marking schemes.
- Practical guides.
- Model solutions.
- Educational references.

Required behavior

- Fetch All.
- Fetch Missing.
- Resource-specific Fetch.
- Year-specific Fetch.
- Medium-specific Fetch.
- Set-specific Fetch.
- Official and approved supplementary providers.
- Provider-specific adapters.
- Existing local resource detection.
- Download validation.
- Duplicate detection.
- Retry.
- Resume.
- Provenance.
- Ambiguous resource staging.
- Conflict handling.
- Automatic indexing.
- Missing-resource reporting.
- Authorized source access.

Preserve existing Fetch safeguards.

Never invent downloadable URLs or claim successful discovery without evidence.

**Acceptance exercise** — Resume after timeout, reject off-domain redirect and report absent Set B despite Set A. **Design question** — Provider rate limits?

## 10.2F — Manual PDF upload and bulk import integration

**R-10.2F** · Planned · Depends on 10.2E · Learn File security, validation and asynchronous processing.

Selected subject may misroute batches. source_jobs.py accepts PDFs and sources_worker.py calls ingest. **Proposed approach** — Preview classifications before confirmed queue writes.

VLP Fetch, dashboard upload and local import must use consistent ingestion rules.

Required behavior

- Single PDF upload.
- Multiple PDF upload.
- Drag-and-drop upload.
- Filename inspection.
- PDF content inspection.
- Metadata extraction.
- Automatic classification.
- Examination configuration validation.
- Destination preview.
- Manual classification correction.
- Batch confirmation.
- Duplicate detection across ingestion methods.
- Invalid PDF rejection.
- Ambiguous resource staging.
- Upload progress.
- Retry.
- Recovery.
- Automatic indexing.
- Source catalog registration.

The destination must depend on the actual resource scope and examination configuration, not merely the currently selected subject.

Use the following Class 4 Scholarship reference dataset when available:

| PDF | Expected classification |
|---|---|
| 4TH_1_MARATHI_MEDIUM_FL.pdf | Paper 1 Marathi syllabus |
| 4TH_2_MARATHI_MEDIUM_MATHS.pdf | Paper 1 Mathematics syllabus |
| 4TH_3_OTHERTHAN_ENGLISH_MEDIUM_TL.pdf | Paper 2 English syllabus |
| 4TH_4_MARATHI_MEDIUM_IQ.pdf | Paper 2 Intelligence syllabus |
| Marathi Book.pdf | Marathi textbook |
| Math Book.pdf | Mathematics textbook |
| English Book.pdf | English textbook |
| 0101_4th_MarathiI-P-1_26_A.pdf | Combined Paper 1, 2026, Set A |
| CCC_0102_4th_Marathi-II-26_-_A.pdf | Combined Paper 2, 2026, Set A |

The expected mappings must be verified against the actual PDF contents and examination configuration.

If the PDFs are unavailable locally, record the dataset as unavailable for validation.

Do not fabricate their contents.

**Acceptance exercise** — Mix invalid, ambiguous and duplicate PDFs and retry only failed items. **Design question** — Partial batch cancellation?

## 10.2G — Official answer keys, practice answers and marking schemes

**R-10.2G** · Planned · Depends on 10.2F · Learn Resource relationships and business rules.

Similar papers may receive wrong answers. sources.py lists JSON keys by subject. **Proposed approach** — Match authority and versioned scope before human review.

Required behavior

- Previous-paper and answer-key association.
- Practice-paper and practice-answer association.
- Provisional answer versions.
- Final answer versions.
- Revised answer versions.
- Worked solutions.
- Marking schemes.
- Model drawings.
- Exam matching.
- Year matching.
- Paper matching.
- Medium matching.
- Set matching.
- Version matching.
- Authority verification.
- Manual answer verification.
- Conflicting answers.
- Missing-answer indicators.

An uploaded answer document must not automatically become an officially verified answer key.

Never fabricate official answers.

**Acceptance exercise** — Withhold wrong-medium and provisional matches and preserve prior verified version history. **Design question** — Revised versus disputed key policy?

## 10.2H — Unified indexing, text extraction and visual asset extraction

**R-10.2H** · Planned · Depends on 10.2G · Learn Processing pipelines, extraction and caching.

Changed bytes can invalidate extracted pages. sources.py recursively scans known folders. **Proposed approach** — Bind extraction to digest and page identity.

Required behavior

- Automatic indexing after ingestion.
- Existing flat directory compatibility.
- Nested directory support.
- Combined-paper indexing.
- Shared textbook indexing.
- OCR where required.
- Marathi text extraction.
- English text extraction.
- Page references.
- Question extraction.
- Figure extraction.
- Image extraction.
- Stable source references.
- Re-indexing.
- Extraction failure recovery.

**Acceptance exercise** — Interrupt bilingual extraction and reindex changed bytes without stale figure links. **Design question** — OCR confidence threshold?

## 10.2I — Sources dashboard redesign

**R-10.2I** · Planned · Depends on 10.2H · Learn REST APIs, filtering and pagination.

Operators cannot distinguish staged from missing. list_sources scans direct subject PDFs. **Proposed approach** — Project catalog and job states into filtered views.

Transform Sources into an Examination Resource Library.

Document resource views for:

- All resources.
- Syllabus.
- Textbooks.
- Previous papers.
- Official answer keys.
- Practice sets.
- Practice answers.
- Marking schemes.
- Visual assets.
- Missing sources.
- Needs Review.
- Fetch history.

Support filters for applicable metadata:

- Examination.
- Class or level.
- Stage.
- Paper.
- Subject.
- Medium.
- Examination year.
- Academic year.
- Set.
- Resource type.
- Source authority.
- Ingestion method.
- Verification status.
- Classification status.
- Indexing status.

Required behavior

- Search.
- Sorting.
- Pagination.
- Resource readiness.
- Fetch progress.
- Upload progress.
- PDF preview.
- Source location.
- Retry.
- Reclassification.
- Unified visibility of fetched and uploaded resources.

Do not fabricate expected resource counts or missing-resource percentages.

**Acceptance exercise** — Find the same combined paper under both subjects with one identity and inspect failed retry. **Design question** — Readiness denominator?

## 10.2J — Backward-compatible migration and regression testing

**R-10.2J** · Planned · Depends on 10.2I · Learn Migration and backward compatibility.

Relocation can break lessons. Series reference existing subject trees. **Proposed approach** — Compare dry-run manifest to a disposable legacy copy.

Required behavior

- Existing source inventory.
- Migration dry run.
- Existing path compatibility.
- Stable source references.
- Preservation of source PDFs.
- Preservation of lesson JSON.
- Preservation of series configurations.
- Preservation of existing indexes where applicable.
- Conflict detection.
- Migration rollback.
- Recovery.
- Idempotent migration.
- Regression testing.

Do not move or delete actual source files during Sprint 10.0.

**Acceptance exercise** — Interrupt migration, restore hashes and references and repeat twice without drift. **Design question** — Rollback after partial write?

## 10.2K — End-to-end validation across all examinations

**R-10.2K** · Planned · Depends on 10.2J · Learn Integration testing and reliability.

One dataset cannot establish portability. test_fetch.py and test_dashboard_sources.py cover separate paths. **Proposed approach** — Compare channel outcomes across structural fixtures.

Validate reusable architecture using representative examination structures.

Scope

- Single-paper examinations.
- Multiple-paper examinations.
- Subject-specific examinations.
- Multi-stage examinations.
- Combined papers.
- Shared textbooks.
- Fetch.
- Manual upload.
- Duplicate prevention.
- Answer association.
- Indexing.
- Dashboard visibility.
- Existing lesson generation compatibility.

Distinguish:

- Automated fixture validation.
- Configuration validation.
- Live provider validation.
- Real PDF validation.
- Manual educational review.

Sprint 10.2 must not be declared complete solely because the Class 4 Scholarship reference dataset works.

**Acceptance exercise** — Follow each topology through ingestion, listing and legacy lesson lookup with equal identities. **Design question** — Which live providers are accessible?

## 10.3 — Syllabus-driven educational content engine

**R-10.3** · Planned · Depends on 10.2K · Learn Domain mapping and data processing.

Lesson counts conceal uncovered topics. exam_outline.py uses textbook and profile inputs. **Proposed approach** — Join syllabus objectives to cited evidence and state.

Required behavior

- Syllabus extraction.
- Topic extraction.
- Subtopic extraction.
- Subject weightage.
- Topic mapping.
- Textbook mapping.
- Previous-question mapping.
- Educational objectives.
- Topic prerequisites.
- Concept explanations.
- Worked examples.
- Practice questions.
- Automatic structured lesson preparation.
- Deterministic content generation.
- Source provenance.

The Planner should support syllabus coverage tracking.

Distinguish:

- Planned.
- Generated.
- Reviewed.
- Approved.
- Published.

Do not equate video count with syllabus coverage.

**Acceptance exercise** — Map two lessons to one topic and retain a second uncovered prerequisite. **Design question** — Weightage when unspecified?

## 10.4 — Contextual educational slide designs

**R-10.4** · Planned · Depends on 10.3 · Learn Component design and extensibility.

One presentation cannot serve every task. exam_lesson.py emits structured slides. **Proposed approach** — Choose layout by teaching intent before styling.

Document three reusable educational layout families.

### Layout A — Illustrated Classroom

Suitable for:

- Poems.
- Stories.
- Vocabulary.
- Language learning.
- Reading comprehension.

Required support

- Complete stanzas.
- Original textbook text.
- Contextual illustrations.
- Word meanings.
- Concept explanations.
- Relevant characters.
- Educational examples.

### Layout B — Interactive Concept Board

Suitable for:

- Mathematics.
- Grammar.
- Science.
- Logical concepts.
- Visual reasoning.

Required support

- Step-by-step explanations.
- Worked examples.
- Progressive reveals.
- Programmatically generated diagrams.
- Visual demonstrations.
- Guided student thinking.

### Layout C — Competitive Exam Challenge

Suitable for:

- Previous-year questions.
- Practice questions.
- Mental ability.
- Logical reasoning.
- Examination revision.

Required support

- Question presentation.
- Applicable answer options.
- Countdown.
- Answer reveal.
- Verified answer explanation.
- Worked solution.
- Examination tips.

Layout selection and visual themes must remain separate concerns.

Support multiple layout families within a single video.

Require representative storyboard prototypes and owner approval before full design implementation.

**Acceptance exercise** — Switch families mid-lesson and compare two themes without changing reveals. **Design question** — Storyboard approval?

## 10.5 — Educational visual assets

**R-10.5** · Planned · Depends on 10.4 · Learn Asset management and caching.

Expected crops reportedly invisible. image_mapping.py projects crops by identity. **Proposed approach** — Trace source, chosen slide, projection and rendered frame.

Required behavior

- Stable textbook crop identities.
- Correct crop-to-slide mapping.
- Textbook figures.
- Question paper diagrams.
- Contextual illustrations.
- Appropriately licensed characters.
- Programmatically generated diagrams.
- Mathematical visualizations.
- Scientific illustrations.
- Progressive animations.
- Asset provenance.
- Rights and permission checks.
- Missing asset detection.
- Visual fallback rules.

Address the owner-reported issue where generated videos did not visibly contain expected textbook crops.

For poems:

- Preserve complete stanzas.
- Preserve original wording.
- Preserve dialect.
- Do not omit lines.
- Provide standard-language explanations separately.
- Use contextual illustrations where appropriate.
- Include relevant vocabulary and examination preparation.

Do not use decorative images that have no educational purpose.

**Acceptance exercise** — Reorder slides and inspect actual permitted crop, full stanza and blocked unverified asset. **Design question** — Fallback for missing rights?

## 10.6 — Automatic educational video generation

**R-10.6** · Planned · Depends on 10.5 · Learn Workflow orchestration and asynchronous processing.

Long topics risk omissions. pipeline.py renders lessons with QA. **Proposed approach** — Segment by objective before orchestration.

The default target video duration is 3–6 minutes.

Required behavior

- Topic-based lesson segmentation.
- Automatic lesson JSON preparation.
- Learning objectives.
- Concept introduction.
- Detailed explanation.
- Worked examples.
- Examination practice.
- Recap.
- Narration.
- Timed reveals.
- Audio synchronization.
- Contextual visual assets.
- Layout selection.
- Rendering.
- Quality validation.

Split long topics into multiple lessons rather than omitting essential educational content.

Clarify that interactivity in exported MP4 videos means timed educational prompts, countdowns, progressive reveals and animations, not clickable user interactions.

Preserve existing manual and automated lesson workflows.

**Acceptance exercise** — Split a long topic and time narrated prompts, recap and coverage across both outputs. **Design question** — Duration exception policy?

## 10.7 — Competitive examination practice

**R-10.7** · Planned · Depends on 10.6 · Learn Business rules and data correctness.

Non-choice practice needs distinct assessment. exam_lesson.py supports MCQs. **Proposed approach** — Select by verified format and topic.

Required behavior

- Previous-year question selection.
- Topic-based practice.
- Practice set integration.
- Verified answer association.
- Worked explanations.
- Difficulty levels.
- Examination weightage.
- Question provenance.
- Practice coverage.
- Missing answers.
- Disputed answers.
- Revision questions.

Support applicable assessment formats:

- Multiple-choice questions.
- Descriptive questions.
- Mathematics solutions.
- Practical assessments.
- Drawing exercises.
- Model answers.

Do not assume all examinations use the same question format.

**Acceptance exercise** — Compare a keyed MCQ, disputed question and drawing rubric without invented options. **Design question** — Rubric authority?

## 10.8 — Educational quality assurance and stabilization

**R-10.8** · Planned · Depends on 10.7 · Learn Quality engineering and system validation.

Playable media may teach errors. Pipeline QA checks technical artifacts. **Proposed approach** — Combine QA evidence with educational review.

Required behavior

- Syllabus coverage validation.
- Educational correctness.
- Text extraction quality.
- Marathi text rendering.
- Complete poem stanzas.
- Visual asset correctness.
- Verified answers.
- Audio synchronization.
- Video duration.
- Dashboard usability.
- Mobile and desktop validation.
- Bulk production.
- Failure recovery.
- Performance.
- Existing approval gates.
- Publishing safeguards.
- Backward compatibility.
- Regression testing.

Include representative validation across all configured examination structures.

**Acceptance exercise** — Inject clipped Marathi, wrong key and interrupted bulk job and demonstrate blocked release and recovery. **Design question** — Blocking severity?
