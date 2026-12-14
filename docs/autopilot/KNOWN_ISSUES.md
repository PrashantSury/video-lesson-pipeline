# Open issues

| Owner task | Uncertainty | Resolution |
|---|---|---|
| P2-02 | Installed Codex capabilities, authentication and allowance are unverified. | Probe locally. Never assume a fixed reset interval or unlimited use. |
| P2-03 | Ollama hardware, speed and Marathi quality are unknown. | Use mocked tests first. Record model and human language evaluation separately. |
| P3-04 | Worker and VLP writes cannot commit atomically together. | Inject crashes on both sides of each stage and reconcile before replay. |
| P6-04 | Local processing stops during sleep or shutdown. | Test restart and document power requirements. |
