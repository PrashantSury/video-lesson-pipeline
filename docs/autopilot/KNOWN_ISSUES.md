# Open issues

| Owner task | Uncertainty | Resolution |
|---|---|---|
| P2-02 | CLI capabilities and ChatGPT login were checked locally. Live generation and allowance are unverified. | Check providers status per machine. Never assume a fixed reset interval or unlimited use. |
| P2-03 | Ollama hardware, speed and Marathi quality are unknown. | Use mocked tests first. Record model and human language evaluation separately. |
| P3-04 | Worker and VLP writes cannot commit atomically together. | Reconciliation passed injected lost acknowledgements and a partial render. Physical power loss remains untested. |
| P6-04 | Local processing stops during sleep or shutdown. | Test restart and document power requirements. |


## Sprint 10 review queue

- S10-01 · Owner reports missing resources. [Static audit](sprint-10/DOCUMENTATION_AUDIT.md) identifies distinct scopes and tracking. Reproduce per resource in R-10.2A before assigning cause.
- S10-02 · Owner reports invisible crops. R-10.5 must compare the selected slide ID, permission record and actual output frame. Historical silent previews cannot close this.
- S10-03 · Original mapping browser walkthrough, human checks and remote CI evidence outstanding. P6-04 remains unchecked in historical progress. Reconcile scheduling separately before claiming startup support.
