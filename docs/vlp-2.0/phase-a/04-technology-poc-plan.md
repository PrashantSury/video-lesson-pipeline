# 04 — Open-Source & Local LLM Technology PoC Plan (Phase A / Sprint 13)

[Phase A Index](README.md) · [Technology Evaluation](../10-technology-evaluation.md) · [Content Intelligence](../06-content-intelligence.md)

**Cost Invariant (Owner-Approved 22 Dec 2026):** **₹0 ongoing API cost.** Paid cloud AI APIs (OpenAI, Anthropic, Gemini API, etc.) are strictly excluded. VLP 2.0 combines **deterministic Python rules** with **optional local open-weight LLMs** running on the owner's own machine, plus **100% free open-source visual and TTS tools**.

> **Phase A Scope Note:** Zero dependencies were installed or added to `pyproject.toml` in Sprint 13. Each PoC below is scoped for Sprint 14–16 execution only after owner sign-off.

## 1. Local Open-Weight LLM PoC (Content Intelligence — Sprint 14 / Phase B)

### Architecture Principle: Local LLM + Strict Schema + Deterministic Fallback
- **Runtime:** [Ollama](https://ollama.com/) (primary, easy Windows + Linux setup, local HTTP `127.0.0.1:11434`) or `llama.cpp` server (fallback).
- **Contract:** Local LLM acts strictly as a *drafting and pedagogical enrichment assistant* outputting structured JSON matching VLP's Lesson/Scene schema.
- **Deterministic Guardrails (Non-Negotiable):**
  1. Every arithmetic calculation, carry/borrow table, and MCQ answer key is verified by deterministic Python math/schema validators — the LLM is never trusted for arithmetic truth.
  2. Every spoken Marathi number is validated against on-screen digits (Gate G1).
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
| **`edge-tts`** (current VLP default) | Free, requires internet | High quality (`mr-IN-AarohiNeural`, `mr-IN-ManoharNeural`) | Baseline reference for naturalness & timing |
| **Piper TTS / MMS-TTS Marathi (`facebook/mms-tts-mar`)** | 100% free & offline | Needs owner listening test for Marathi prosody & clarity | Test offline fallback when internet is unavailable; verify licence terms before bundling |
| **Silent preview mode** (existing) | Free, instant, offline | N/A (subtitle/timing check only) | Keep intact for CI and fast layout previews |

## 4. PoC Execution Guardrails

1. Run every PoC inside an isolated scratch/branch workspace; never alter `src/vlp/` production defaults until the owner approves the PoC report (Decision V2-D6).
2. Measure real wall-clock render time, RAM peak, Marathi glyph fidelity, and chunk cache hit rate.
3. Keep `ruff check src tests && mypy src/vlp && pytest -q` 100% green at all times.
