# Documentation audit · 2026-12-19

Verified local branch main at 7f1ff8f34d336c2bd4dad26df0c581451772994d. Initial git status --short showed only modified content/series/class4-scholarship-marathi.yaml (+3). Excluded from this work. Evidence comes from local files and reachable history, without provider calls or official examination research.

|Area|Finding and disposition|
|---|---|
|Verified|The requested core, Autopilot, contracts, phases, Sprint 8–10 reports, dashboard phases and prototype tree exist. README, GETTING_STARTED and PIPELINE overlap on commands. Keep installation in the guide, stage responsibilities in PIPELINE and safeguards in AGENTS. REVIEW_FIXES describes earlier findings.|
|Implemented but unverified|[Mapping report](../sprint-10-image-mapping.md) records three silent QA passes and 1,168 passes / 6 skips before expansion, then 86 / 1 focused. Suites overlap. Neither proves audible quality, crop visibility in the reported lesson or remote CI.|
|Partially implemented|Planner filters and selected inputs exist in planner.js. Cross-page identity, global ordering and persisted expansion need demonstration. publish.js and dashboard/publish.py cover guarded submission, grouped history and refresh-safe paging remain unverified. views.js labels card themes preview only. Silent/voice modes and finished media import do not establish bulk theme regeneration or structured workspace import. Prototypes provide limited desktop/mobile examples.|
|Superseded|Dashboard progress calls 9E unmerged, but 6d9f39e merged it. Dashboard handover leads with Sprint 7 while backend reports reach image mapping. Historical phase checklists and old prompts no longer direct active work. Preserve both histories. The earlier wait before 11 still applies.|
|Planned|Expanded 10 fills gaps in cross-exam ingestion, syllabus coverage and educational QA. SOURCE_LINKS is dated research. TEXTBOOK_VISUALS governs operational checks and TEXTBOOK_VISUALS_PLAN retains earlier intent. Attribution cannot establish rights.|
|Proposed|Sprint 11 breakdown and catalog storage options. Local git log message searches and Markdown history for Sprint 11 or All Exams found the wait instruction at 7f1ff8f, no additional detailed scope. Owner supplied the objective.|
|Deferred|Live provider trials and real media validation fall outside 10.0. No release waiver inferred.|
|Blocked|Full nine-file reference exercise unavailable under sources. Only 0101_4th_MarathiI-P-1_26_A.pdf matched by exact filename in the MSCE inbox. Its contents and expected classification remain unchecked.|
|Unknown|Official structures, current remote availability, release readiness and causes of reported omissions. See [inventory](../sprint-11/EXAM_READINESS_MATRIX.md).|

## Source visibility investigation

[Source instructions](../../../sources/README.md) describe the subject tree. In fetch.py, parse_sources checks configured adapters, html_links discovers candidates, build_targets checks local gaps, discover consults provenance and ambiguous multi-subject classification can remain staged. The CLI passes args.index. A successful download alone therefore cannot prove filing or indexing. Verify year, set and medium independently against real labels. A provider entry cannot establish discoverability.

dashboard/source_jobs.py list_sources joins the series mapping to direct folder PDFs and compares index hashes. dashboard/sources_worker.py process uses dashboard-sources.sqlite, checks mapping changes and symlinks, takes a lock and invokes ingest. Fetch uses run state and level provenance.jsonl. Tracking differs even where files converge. sources.py uses recursive scans inside known folders and lists key JSON separately. Its folder list includes practice-papers without a dedicated practice-answers kind. Nested index entries can therefore be absent from direct listing. Trace one resource through each boundary before diagnosing the owner's report.

Read tests/test_fetch.py for local hits, year filters, redirects, staging and conflicts, tests/test_dashboard_sources.py for invalid uploads, concurrent duplicates and retries, tests/test_sprint10_image_mapping.py for mapping cases. Test presence is evidence of intended checks only. [CI](../../../.github/workflows/ci.yml) governs supported jobs over ci-example.yml. No new operational test results here.
