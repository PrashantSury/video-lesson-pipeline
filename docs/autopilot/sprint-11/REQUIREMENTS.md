# Sprint 11 requirements

> **SUPERSEDED AS A STANDALONE SPRINT (owner decision, 22 Dec 2026).** Retained as the detailed original requirement/evidence record. [Authoritative VLP 2.0 transfer map](../../vlp-2.0/phase-a/11-sprint-13.4-roadmap-consolidation.md) replaces old serial scheduling; all R-11.1–10 remain OPEN until their owning phases produce evidence and owner acceptance. No independent implementation plan.

[Plan and shared acceptance rules](README.md) · [Evidence](PROGRESS.md) · [Decisions](../DECISIONS.md)

Every listed behavior needs evidence. Each group inherits the plan’s design, testing and completion rules. The original dependency/status labels below are historical; use the owner-approved transfer map for current phase ownership. Security and compatibility checks remain mandatory throughout.

## 11.1 — Examination configuration finalization

**R-11.1** · Proposed · Depends on 10.8 + explicit owner transition · Learn Cross-domain validation and integration testing.

Official structure may differ. exam.yaml and paper.yaml define local groupings. **Proposed approach** — Compare each registry field with dated authority evidence.

Validate all examination configurations against verified official information.

Scope

- Examination levels.
- Preparation and admission classes.
- Examination stages.
- Papers.
- Subjects.
- Sections.
- Mediums.
- Examination patterns.
- Syllabus versions.
- Marks.
- Weightage.
- Question formats.
- Assessment formats.
- Applicable resources.

Resolve configuration defects identified during Sprint 10.

**Acceptance exercise** — Reconcile every level including preparation and admission and flag unsupported fields. **Design question** — Conflicting editions?

## 11.2 — Examination resource readiness

**R-11.2** · Proposed · Depends on 11.1 · Learn Cross-domain validation and integration testing.

Configured links may yield no usable PDF. Fetch and upload have independent evidence. **Proposed approach** — Reconcile required slots against catalog and index.

Validate actual resource availability and ingestion across all configured examinations.

Scope

- Syllabus PDFs.
- Relevant textbooks.
- Previous papers.
- Official answer keys.
- Revised answer keys.
- Practice sets.
- Practice answers.
- Worked solutions.
- Marking schemes.
- Practical guides.
- Model solutions.
- Educational visual assets.

Validate Fetch, manual upload, classification, indexing and dashboard visibility using real resources where available.

Distinguish:

- Available.
- Missing.
- Unavailable.
- Inaccessible.
- Unverified.
- Non-applicable.

Never fabricate resource availability.

**Acceptance exercise** — Trace real permitted samples to preview and distinguish inaccessible from absent. **Design question** — Which slots are optional?

## 11.3 — Syllabus and educational content coverage

**R-11.3** · Proposed · Depends on 11.2 · Learn Cross-domain validation and integration testing.

Generated topics may leave gaps. Outline generation is profile based. **Proposed approach** — Compare coverage by objective and version.

Validation scope

- Topic mapping.
- Subtopic mapping.
- Subject weightage.
- Textbook references.
- Previous-question associations.
- Educational explanations.
- Worked examples.
- Practice coverage.
- Topic prerequisites.
- Lesson completeness.
- Source provenance.

Maintain measurable coverage indicators based on verified examination requirements.

**Acceptance exercise** — Audit numerator and denominator against verified syllabus with duplicate lessons. **Design question** — Minimum coverage target?

## 11.4 — Cross-examination video validation

**R-11.4** · Proposed · Depends on 11.3 · Learn Cross-domain validation and integration testing.

Cross-exam quality unknown. Historical previews cover limited examples. **Proposed approach** — Sample applicable formats per matrix row.

Generate and review representative educational videos for every configured examination-class combination where sufficient verified resources are available.

Include applicable formats:

- Poems.
- Stories.
- Vocabulary.
- Grammar.
- Mathematics.
- Science.
- Mental ability.
- Logical reasoning.
- Previous-year questions.
- Descriptive questions.
- Drawing demonstrations.
- Practical assessment preparation.

Validation scope

- Historical default 3–6 minute duration (superseded for opted-in VLP 2.0 lessons by the [proposed profile-aware policy](../../vlp-2.0/04-functional-requirements.md) once V2-D4 is decided; guidance only, no padding or omission; preserve legacy behaviour).
- Educational completeness.
- Contextual slide layouts.
- Textbook crops where appropriate and permitted.
- Worked examples.
- Verified answers.
- Narration.
- Visual clarity.
- Educational progression.

Document blocked examination combinations and reasons.

**Acceptance exercise** — Inspect timed video and sources for each eligible row and record blocked rows. **Design question** — Representative sample choice?

## 11.5 — Educational visual and audio polish

**R-11.5** · Proposed · Depends on 11.4 · Learn Product quality and usability.

Readability and pronunciation vary. image_mapping.py and render output support inspection. **Proposed approach** — Compare matched before and after clips.

Quality targets

- Slide readability.
- Typography.
- Marathi rendering.
- English rendering.
- Textbook crop placement.
- Contextual characters.
- Educational diagrams.
- Animation timing.
- Progressive reveals.
- Audio clarity.
- Narration pronunciation.
- Audio synchronization.
- Visual consistency.
- Theme consistency.

Require representative video review before approving significant visual changes.

**Acceptance exercise** — Listen and check Marathi and English reveals against frame timestamps. **Design question** — Acceptable sync tolerance?

## 11.6 — Dashboard UI/UX polish

**R-11.6** · Proposed · Depends on 11.5 · Learn Product quality and usability.

Navigation may lose work. Dashboard shell spans several views. **Proposed approach** — Walk full journey with saved state.

Review the complete user journey across:

- Examination selection.
- Sources.
- Syllabus coverage.
- Planner.
- Production.
- Review.
- Activity.
- Upload.
- Settings.

Validation scope

- Desktop responsiveness.
- Mobile responsiveness.
- Navigation consistency.
- Search.
- Filtering.
- Sorting.
- Pagination.
- Bulk operations.
- Loading states.
- Empty states.
- Error messages.
- Progress indicators.
- Accessibility.
- Confirmation dialogs.
- Recovery workflows.

Preserve the existing English dashboard and ChaiCode-inspired design direction.

**Acceptance exercise** — Recover after failed bulk action using keyboard and mobile and verify confirmations. **Design question** — Mobile viewport targets?

## 11.7 — Performance and reliability

**R-11.7** · Proposed · Depends on 11.6 · Learn Performance and reliability engineering.

Scale may expose contention. Workflow checkpoints enable resume. **Proposed approach** — Benchmark cold, warm and interrupted runs.

Evaluate:

- Bulk lesson generation.
- Bulk PDF ingestion.
- Parallel source fetching.
- Large source libraries.
- Indexing performance.
- Rendering performance.
- Resource consumption.
- Caching.
- Duplicate prevention.
- Retry.
- Resume.
- Interrupted processing.
- Failure recovery.
- Storage consistency.
- Operational logging.

Establish measurable performance baselines before proposing optimizations.

**Acceptance exercise** — Compare time, memory, storage and duplicate counts before and after restart. **Design question** — Hardware and workload budgets?

## 11.8 — Security and publishing readiness

**R-11.8** · Proposed · Depends on 11.7 · Learn Security and publishing safeguards.

Unsafe input or stale approval threatens release. publish.py guards uploads and fetch.py restricts domains. **Proposed approach** — Review trust boundaries with fake transports.

Validation scope

- File upload security.
- Safe path resolution.
- Source provider restrictions.
- Credential handling.
- Copyright and asset permissions.
- Answer provenance.
- Approval gates.
- Publishing confirmation.
- Duplicate upload prevention.
- Publishing failure recovery.
- Local-first constraints.

Do not perform real publishing without explicit owner authorization.

**Acceptance exercise** — Deny unsafe files, redirects and changed artifacts with zero external sends. **Design question** — Uncertain upload reconciliation?

## 11.9 — Final regression and acceptance

**R-11.9** · Proposed · Depends on 11.8 · Learn Acceptance testing and release validation.

Individual passes can mask integration failures. CI runs static checks and pytest. **Proposed approach** — Join regression evidence by requirement and revision.

Conduct product-wide acceptance testing covering:

- All configured examination structures.
- Existing CLI functionality.
- Dashboard functionality.
- Fetch.
- Manual upload.
- Catalog consistency.
- Indexing.
- Lesson generation.
- Slide layouts.
- Visual assets.
- Narration.
- Rendering.
- Review.
- Approval.
- Publishing workflows.
- Backward compatibility.
- Existing automated tests.

Record actual test evidence.

Distinguish fixture-based validation from real-world manual validation.

**Acceptance exercise** — Replay a legacy CLI and dashboard workflow to mocked publishing and triage all failures. **Design question** — Deferral authority and expiry?

## 11.10 — Release and operational handover

**R-11.10** · Proposed · Depends on 11.9 · Learn Release management and operational handover.

Recovery may depend on prior conversations. GETTING_STARTED and handovers cover separate operations. **Proposed approach** — Rehearse install and restore from written guides.

Release deliverables

- Installation instructions.
- Configuration documentation.
- Examination onboarding guide.
- Source provider onboarding guide.
- User guide.
- Troubleshooting guide.
- Backup procedures.
- Recovery procedures.
- Operational checklist.
- Release notes.
- Known limitations.
- Architecture decisions.
- Engineering learning notes.
- Agent-independent handover.

Do not declare production readiness while mandatory acceptance criteria remain unmet.

**Acceptance exercise** — Have a fresh operator onboard a fixture exam, restore it and explain unresolved gates. **Design question** — Backup retention?
