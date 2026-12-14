# Technology choices

Keep Python 3.11+ and existing setuptools packaging. Reuse PyYAML, filelock, VLP rendering and FFmpeg. Use Python data structures for templates and local fixtures for tests.

| Introduce in | Component | Isolation |
|---|---|---|
| 2 | Codex executable and Ollama HTTP client | Probe only selected adapters. Mock both in CI. |
| 3 | LangGraph and SQLite checkpointer | Optional orchestration extra, local database under output |
| 5 | Telegram client | Optional transport, disabled by default |
| 6 | Streamlit and Windows Task Scheduler | Optional UI and platform-specific setup |

Check supported versions and installed capabilities when implementing each adapter. Record tested versions here. Keep base CLI imports functional with no optional dependencies installed.

Phase 2 was tested on Windows with Python 3.13.3. The Codex CLI 0.177.4 capability and ChatGPT account probes passed. The local Ollama HTTP server answered /api/tags and all four installed tags passed read-only checks. Generation tests used a fake executable and loopback server. No new Python dependencies are needed.
