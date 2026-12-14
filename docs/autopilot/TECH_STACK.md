# Technology choices

Keep Python 3.11+ and existing setuptools packaging. Reuse PyYAML, filelock, VLP rendering and FFmpeg. Use Python data structures for templates and local fixtures for tests.

| Introduce in | Component | Isolation |
|---|---|---|
| 2 | Codex executable and Ollama HTTP client | Probe only selected adapters. Mock both in CI. |
| 3 | LangGraph and SQLite checkpointer | Optional orchestration extra, local database under output |
| 5 | Telegram client | Optional transport, disabled by default |
| 6 | Streamlit and Windows Task Scheduler | Optional UI and platform-specific setup |

Check supported versions and installed capabilities when implementing each adapter. Record tested versions here. Keep base CLI imports functional with no optional dependencies installed.
