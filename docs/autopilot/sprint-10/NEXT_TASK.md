# Active task - Sprint 10.2A evidence review

Owner requested the source engine next. 10.1B-E remain planned. Audit baseline sprint-10 at 9212269. Preserve the local Marathi series YAML edits.

Read [rules](../../../AGENTS.md), [introduction](../../../README.md), [roadmap](../../ROADMAP.md), [plan](README.md), [requirements](REQUIREMENTS.md), [ledger](PROGRESS.md), [audit](DOCUMENTATION_AUDIT.md), [backend](../ARCHITECTURE.md), [decisions](../DECISIONS.md), [dashboard](../../dashboard/ARCHITECTURE.md) and both [backend](../HANDOVER.md) and [dashboard](../../dashboard/HANDOVER.md) handovers. Recheck branch, HEAD, staged, unstaged and untracked changes. Resolve drift before relying on the snapshot.

Use the shared sprint-10 branch for all remaining Sprint 10 work. Follow the [branch workflow](../../../AGENTS.md#sprint-10-branch-workflow).

Review [the 10.2A follow-up](10.2A-exam-audit.md#follow-up-audit-on-2026-12-20). Outstanding work includes current authority evidence and review of the S10-04 evidence for a future 10.2F fix. Before 10.2B, read [D21](../DECISIONS.md#d21-source-catalog-storage-and-configuration-ownership). Owner approved storage direction. Obtain approval for the following implementation scope before coding.

## Proposed implementation

Build a read-only Python registry reader and validator over existing exam.yaml, class.yaml and paper.yaml files. Keep folder IDs and legacy paper lists valid. Support optional stage identifiers, sections, preparation and admission levels, medium, exam and academic years, syllabus versions, sets and resource applicability. Missing stages stay unspecified. Never infer official marks or eligibility. Preserve exam-profile.yaml as lesson planning input and report conflicting declarations rather than silently choosing one.

Inspect fetch._paper_subjects, ingest.KnownTree.load and exam_profiles.load_exam_profile for compatibility. Test legacy loading, repeated paper names under distinct stages, ambiguous references and malformed fields using synthetic fixtures. Check existing registry coverage without writes. Regress Fetch, ingest and profile readers. Exclude SQLite creation, file migration, changes to actual exam patterns, dashboard redesign and publishing. Keep unresolved authority evidence visible.
