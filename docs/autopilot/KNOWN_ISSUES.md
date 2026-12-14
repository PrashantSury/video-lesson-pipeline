# Open issues

| Owner task | Uncertainty | Resolution |
|---|---|---|
| P2-02 | CLI capabilities and ChatGPT login were checked locally. Live generation and allowance are unverified. | Check providers status per machine. Never assume a fixed reset interval or unlimited use. |
| P2-03 | Ollama hardware, speed and Marathi quality are unknown. | Use mocked tests first. Record model and human language evaluation separately. |
| P3-04 | Worker and VLP writes cannot commit atomically together. | Reconciliation passed injected lost acknowledgements and a partial render. Physical power loss remains untested. |
| P6-04 | Local processing stops during sleep or shutdown. | Test restart and document power requirements. |
