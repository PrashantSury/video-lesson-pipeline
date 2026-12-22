# 04 — Open-Source & Local LLM Technology PoC Plan (Phase A / Sprint 13)

[Phase A Index](README.md) · [Technology Evaluation](../10-technology-evaluation.md) · [Content Intelligence](../06-content-intelligence.md)

**Cost Invariant (Owner-Approved 22 Dec 2026):** **₹0 ongoing API cost.** Paid cloud AI APIs (OpenAI, Anthropic, Gemini API, etc.) are strictly excluded. VLP 2.0 combines **deterministic Python rules** with **optional local open-weight LLMs** running on the owner's own machine, plus **candidate free/open-source visual tools and eligible TTS options (license and service terms to be verified)**.

> **Phase A Scope Note:** Zero dependencies were installed or added to `pyproject.toml` in Sprint 13. Each PoC below is scoped for Sprint 14–16 execution only after owner sign-off.

## 1. Local Open-Weight LLM PoC (Content Intelligence — Sprint 14 / Phase B)

### Architecture Principle: Local LLM + Strict Schema + Deterministic Fallback
- **Runtime:** [Ollama](https://ollama.com/) (primary, easy Windows + Linux setup, local HTTP `127.0.0.1:11434`) or `llama.cpp` server (fallback).
- **Contract:** Local LLM acts strictly as a *drafting and pedagogical enrichment assistant* outputting structured JSON matching VLP's Lesson/Scene schema.
- **Deterministic Guardrails (Non-Negotiable):**
  1. Every arithmetic calculation, carry/borrow table, and MCQ answer key is verified by deterministic Python math/schema validators — the LLM is never trusted for arithmetic truth.
  2. Validate scripts and displayed semantics (G1a); actual audio/transcript checks (G1b) require a separate voiced PoC. Verify source-backed facts/interpretations across subjects.
  3. If Ollama is offline, slow, or returns invalid JSON after 1 retry, VLP falls back cleanly to the deterministic rule-based template generator so offline/headless CI and low-RAM runs never break.

### Candidate Local Open-Weight Models to Benchmark (Windows PC)

| Candidate Model | Size (Q4_K_M) | Marathi Quality Expectation | Hardware Fit | PoC Test Task |
|---|---|---|---|---|
| **Gemma 3 (4B / 12B)** | ~3.3 GB / ~8.1 GB | Strong multilingual & Devanagari structure | Runs on CPU or 8–12 GB GPU | Generate 5-stage Marathi lesson plan + common mistake callout in valid JSON |
| **Qwen 2.5 (7B / 14B Instruct)** | ~4.7 GB / ~9.0 GB | Strong structured JSON adherence & reasoning | Runs on CPU or 8–12 GB GPU | Generate worked word-problem heuristics + step-by-step Marathi explanations |
| **Sarvam-1 (2B)** / **Airavata (7B)** | ~1.8 GB / ~4.7 GB | Indic/Marathi-focused vocabulary | Lightweight CPU-friendly | Marathi phrasing naturalness & spoken-number transliteration check |

**Exit Criteria for Local LLM PoC:** ≥ 90% valid JSON on first pass, natural Marathi phrasing rated ≥ 4/5 by owner, ≤ 45 s per lesson on owner's PC, and 100% pass on deterministic numeric-sync verification.

## 2. Visual & Motion Rendering PoC (Visual Intelligence & Rich Rendering — Sprints 15–16)

| Candidate Stack | Strengths | Risks / Watchouts | Role in PoC |
|---|---|---|---|
| **Existing Pillow + HarfBuzz + FFmpeg** (baseline) | Already proven 0-defect Devanagari shaping, fast, zero new deps | Static frames; animations require manual frame stepping | **Keep as mandatory baseline & fallback** |
| **SVG Templates + Resvg / CairoSVG → Pillow/FFmpeg** | Crisp vector diagrams (dot patterns, place-value trees, rough-work tables, flowcharts); easy to version and edit | Verify Devanagari HarfBuzz shaping in SVG rasterizer on Windows + Linux | **Primary PoC candidate for Phase C diagrams** |
| **Matplotlib (Agg) / Manim Community Edition** | Rich animated math reveals, number lines, smooth highlight transitions | Manim requires Cairo/Pango/LaTeX or pure-Pango setup; heavier install & slower render | **Targeted PoC for Phase D math motion clips** (only for selected scene kinds, never replacing chunk stitching) |
| **FFmpeg `xfade` / `overlay` / `drawbox` motion** | Zero new Python deps; smooth progressive step highlights & wipes on pre-rendered layers | Complex layouts still authored in Python/SVG | **Primary PoC for lightweight Phase D beat reveals** |

**Exit Criteria for Visual PoC:** Zero Devanagari conjunct regressions on a 50-word Marathi stress fixture, ≤ 2× render time vs Version A for a 5-minute video, and full compatibility with VLP's chunk cache (`chunks.py`).

## 3. Free / Local TTS PoC (Narration Quality & Offline Resilience)

| Engine | Cost & Network | Marathi Support | PoC Verification |
|---|---|---|---|
| **`edge-tts`** (current VLP default) | Existing online service; zero-price availability and terms not guaranteed | High quality (`mr-IN-AarohiNeural`, `mr-IN-ManoharNeural`) | Baseline reference for naturalness & timing |
| **Piper TTS / MMS-TTS Marathi (`facebook/mms-tts-mar`)** | Offline candidate; model and distribution terms pending | Needs owner listening test for Marathi prosody & clarity | Test offline fallback when internet is unavailable; verify licence terms before bundling |
| **Silent preview mode** (existing) | Free, instant, offline | N/A (subtitle/timing check only) | Keep intact for CI and fast layout previews |

## 4. PoC Execution Guardrails

1. Run every PoC inside an isolated scratch/branch workspace; never alter `src/vlp/` production defaults until the owner approves the PoC report (Decision V2-D6).
2. Measure real wall-clock render time, RAM peak, Marathi glyph fidelity, and chunk cache hit rate.
3. Keep `ruff check src tests && mypy src/vlp && pytest -q` 100% green at all times.

## 5. HyperFrames, audio validation and approved reference ingest (Sprint 13.1)

Evaluate HyperFrames as a **candidate** HTML/CSS/browser timeline adapter, not an approved dependency. Verify the exact upstream project, release, license, prerequisites (browser/Node), Windows/Linux offline operation and reproducibility before installation. Test timeline-to-chunk integration, Marathi/Hindi shaping, caption legibility, deterministic frames, editable structured scene JSON and fallback to Pillow/FFmpeg. Compare with SVG/FFmpeg and, for selected math motion, Manim. Use at least four cross-subject fixtures: annotated poem, science diagram, historical timeline/map and stepwise calculation or drawing; assess actual learning relevance, not just motion. FFmpeg remains the final mux/stitch baseline; inspect codec/build licensing before distribution.

Whisper/faster-whisper: optional local **ASR**, not TTS. Benchmark actual voiced audio on Marathi, Hindi and English, including pronunciation, numbers, names, units, silence and timing. Store transcript, segment timestamps, normalization, expected script/visual references, mismatch and confidence; low-confidence cases require listening. No automatic PASS from script alone. Verify model license and hardware cost. Measure accuracy by language/subject and false accept/reject cases.

yt-dlp: optional authorized reference-ingest only (owner-provided/local originals preferred). Verify platform terms, permissions, project license and network necessity; no downloading or reusing third-party assets without rights and no inclusion in production rendering. Never depend on it for syllabi or content truth.

For every candidate, document pinned release/model, license and commercial/distribution restrictions, installation footprint, offline/network requirements, CPU/RAM/GPU measurements, output fidelity, rendering time and fallbacks. Local weights (including MMS/Gemma etc.) are not automatically open source or commercially reusable. No paid API, no dependency or production default change without D6 approval. The 45-second LLM target and other timings are proposed evaluation targets, not measured results; run multilingual and multi-subject sample sets and report denominators and failures. A deterministic but incomplete strategy must block qualification rather than silently produce generic textbook summaries.

## Sprint 13.3 — Textbook-independent PoC cases

[Source-mode contract](10-sprint-13.3-syllabus-driven-content.md): the B-content PoC must work offline with a synthetic verified-syllabus fixture and approved synthetic bank, no textbook chapter, no mandatory LLM. Generate classification and number/letter rule cases with deterministic seed, compute answers, reject ambiguity and preserve review; original generated visual data from same semantic record. Phase C/D compare candidate local render adapters (existing renderer/FFmpeg baseline, proposed SVG/Manim/HyperFrames) on identical original reasoning visuals, labels/geometry and voice/caption cues. Actual-audio ASR candidate only after D6. No dependency chosen/installed, no reference downloads/reuse, no paid model, no mandatory yt-dlp; blocked missing source/rights/teacher evidence stays explicit.
