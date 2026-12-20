# Open issues

| Owner task | Uncertainty | Resolution |
|---|---|---|
| P2-02 | CLI capabilities and ChatGPT login were checked locally. Live generation and allowance are unverified. | Check providers status per machine. Never assume a fixed reset interval or unlimited use. |
| P2-03 | Ollama hardware, speed and Marathi quality are unknown. | Use mocked tests first. Record model and human language evaluation separately. |
| P3-04 | Worker and VLP writes cannot commit atomically together. | Reconciliation passed injected lost acknowledgements and a partial render. Physical power loss remains untested. |
| P6-04 | Local processing stops during sleep or shutdown. | Test restart and document power requirements. |


## Sprint 10 review queue

- S10-01 · Owner reports missing resources. [Static audit](sprint-10/DOCUMENTATION_AUDIT.md) identifies distinct scopes and tracking. [10.2A reproduction](sprint-10/10.2A-exam-audit.md) confirms separate listing, classification and provider coverage gaps. The [controlled Fetch probe](sprint-10/10.2A-exam-audit.md#controlled-comparison-of-filed-staged-and-absent-records) confirms a year hit can mask a missing medium or set. [Live discovery](sprint-10/10.2A-verification.md) returned only grade 5/8 matches for Scholarship 4/7, broad NMMS and CBSE results and three AISSEE 403 responses. R-10.2E ([D25](DECISIONS.md#d25-fetch-discovery-rate-limiting-and-catalog-adoption)) implemented year, medium, and set gap checks, `still missing:` reporting, combined-paper resolution, and catalog deduplication in Fetch (`151 passed, 1 skipped`); keep S10-01 open through manual ingestion (`10.2F`), key linkage (`10.2G`), and library UI (`10.2I`) validation.
- S10-02 · Owner reports invisible crops. R-10.5 must compare the selected slide ID, permission record and actual output frame. Historical silent previews cannot close this.
- S10-03 · Original mapping browser walkthrough, human checks and remote CI evidence outstanding. P6-04 remains unchecked in historical progress. Reconcile scheduling separately before claiming startup support.

### S10-04 Windows PDF rejection can abort the connection

**Open.** Investigate in R-10.2A and target a fix in R-10.2F. Escalate earlier if this repeatedly blocks CI.

On Windows with Python 3.13, run `pytest -q tests/test_dashboard_sources.py::test_upload_auth_validation_duplicate_conflict_and_read_only_get` repeatedly in isolated fixtures. The synthetic CON.pdf request should return HTTP 400. The client intermittently receives WinError 10053 before the response arrives. The root cause is unknown. A [split upload probe](sprint-10/10.2A-exam-audit.md#s10-04-split-upload-probe) observed early responses in five trials and one Windows abort. The same failure occurred on unchanged main at d59e0a6. See [reproduction evidence](../dashboard/HANDOVER.md#sprint-101a).

Close after repeated Windows runs confirm reliable HTTP 400 responses, no file creation for rejected uploads, and passing source upload regression checks. Preserve filename validation and authorization.

## S10-05 Registry and profile differences

Open for 11.1 and 11.2. [Registry comparison](sprint-10/10.2B-registry.md) found both papers in Scholarship 4 and 7 list four subjects each while the profiles split them into pairs. JNVST 5 describes several language choices in prose while the registry selects Marathi. A selection can be valid within those choices. Review edition evidence before changing any mapping.
