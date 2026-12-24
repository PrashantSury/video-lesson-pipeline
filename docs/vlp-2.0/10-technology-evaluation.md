# 10 — Open-source technology evaluation

## Current integration direction — 24 Dec 2026

EQ-05A/B/C evaluates HyperFrames, existing renderer and local Whisper ASR; FFmpeg retained, yt-dlp optional authorized reference utility only, Manim deferred unless justified. No dependency adoption without D6. See [20](20-educational-quality-wiring.md).


[Index](README.md)

Licences were checked from each project's `LICENSE` file on GitHub on 22 Dec 2026, except where marked *unverified*. Maintenance status, performance and Windows/WSL behaviour were **not** benchmarked here; Phase A documents the PoC; execution in Sprints 14–16 requires approval. Historical licence checks are not independently reverified in Sprint 13.1; verify pinned releases/models and service terms before adoption.

| Technology | Responsibility | Licence (checked) | Offline | Marathi | Integration | Recommendation |
|---|---|---|---|---|---|---|
| Existing Pillow renderer (`render/*`) | Frames, themes, figures, chunks | VLP (MIT project); Pillow HPND-style | Yes | Yes (HarfBuzz) | In use | **Keep as default and fallback** |
| FFmpeg | Encoding, stitching, frame extraction, audio analysis | LGPL/GPL depending on build (system FFmpeg 7.1 on box) | Yes | n/a | In use | Keep; use for benchmark frame extraction |
| HyperFrames ([heygen-com/hyperframes](https://github.com/heygen-com/hyperframes)) | HTML-based video composition | Apache-2.0 | Likely (local render) — unverified | Depends on browser font shaping — unverified | New runtime (Node/browser) | **PoC candidate only** in Phase D; not mandatory |
| Manim Community ([ManimCommunity/manim](https://github.com/ManimCommunity/manim)) | Mathematical animation | MIT | Yes | Devanagari via Pango — to test | Python; heavier deps | Optional PoC for maths animation |
| SVG + CSS animation | Diagrams and progressive reveals | Standards | Yes | Browser shaping | Medium | Preferred for generated diagrams |
| HTML-based rendering | Layout with web tech | — | Yes | Good browser shaping | Medium | Evaluate with Playwright |
| Playwright ([microsoft/playwright](https://github.com/microsoft/playwright)) | Drive headless browser for HTML/SVG frames; UI tests | Apache-2.0 | Yes | Browser shaping | Already used locally for dashboard checks | Candidate capture tool for PoC |
| Whisper ([openai/whisper](https://github.com/openai/whisper)) | Transcription for narration analysis | MIT | Yes (CPU slow) | Supported language; accuracy to test | Model download | Benchmark/QA analysis only |
| faster-whisper ([SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper)) | Faster CPU transcription | MIT | Yes | Same as Whisper | CTranslate2 | Preferred transcription option for analysis |
| OpenCV ([opencv/opencv](https://github.com/opencv/opencv)) | Image analysis, figure detection | Apache-2.0 | Yes | n/a | Medium | Optional for figure detection; try existing PyMuPDF first |
| PyMuPDF / Tesseract (existing `sources` extra) | PDF text, figures, OCR | PyMuPDF AGPL/commercial dual — check before distribution; Tesseract Apache-2.0 | Yes | Yes (`mar`) | In use (PyMuPDF `<2.3` pinned) | Keep |
| edge-tts (existing) | Narration | Check licence; online Microsoft service | **No** | Yes | In use | Keep; evaluate offline fallback |
| Local TTS (e.g. Piper) | Offline narration | rhasspy/piper `LICENSE.md` MIT; current OHF-Voice/piper1-gpl *unverified* | Yes | Voice availability/quality to test | Medium | Evaluate only; Marathi quality unknown |
| yt-dlp ([yt-dlp/yt-dlp](https://github.com/yt-dlp/yt-dlp)) | Download reference videos the owner is authorised to use | Unlicense | n/a | n/a | CLI | Only for authorised references; not needed now (local files exist) |

## Decision rules

- No new rendering framework becomes mandatory before a proof of concept compares it with the existing renderer on quality, Devanagari correctness, render time and editability.
- Any new dependency needs an approved decision (AGENTS.md development rule 5).
- Commercial use: permissive licences above (MIT, Apache-2.0, Unlicense) allow commercial use with notice obligations; AGPL components need care if VLP is distributed.

## Approved Cost & Local LLM Policy (22 Dec 2026)

- **Zero paid AI APIs:** Prefer free/open-source local tools; distinguish open-weight models and existing online TTS from open-source software. Verify applicable licences and commercial use before adoption.
- **Local open-weight LLMs in scope:** Local runtimes (Ollama / `llama.cpp`) with Marathi-capable open-weight models (Gemma 3, Qwen 2.5, Sarvam-1 / Airavata) are included in the [Phase A Technology PoC Plan](phase-a/04-technology-poc-plan.md) behind strict JSON-schema and deterministic fallback guardrails.


Sprint 13.1: [PoC plan](phase-a/04-technology-poc-plan.md) adds HyperFrames/browser timelines, actual-audio ASR validation with Whisper/faster-whisper (not TTS), and authorized-only yt-dlp ingestion. All remain candidates, not installed or performance-tested.

## Sprint 13.3 source-mode independence

No new technology decision. The textbookless reasoning path is achievable with Python rules/approved banks, same lesson JSON, validated semantic geometry and the existing renderer/FFmpeg. Evaluate SVG/Manim/HyperFrames only at approved Phase C/D PoC; use Whisper/faster-whisper only for approved actual-audio validation (not a content authority). yt-dlp remains a separately scoped, rights/terms-checked reference-ingestion PoC, not required for generation and no automatic third-party copying. Optional local open-weight LLM may enrich approved evidence only; no paid cloud API or hidden dependency. [Q133](phase-a/10-sprint-13.3-syllabus-driven-content.md).
