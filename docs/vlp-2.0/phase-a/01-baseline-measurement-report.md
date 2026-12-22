# 01 — Baseline Measurement Report (Phase A / Sprint 13)

[Phase A Index](README.md) · [Reference Analysis](../03-reference-video-analysis.md) · [Benchmark](../13-video-quality-benchmark.md)

## 1. Repository Audit Summary

- **Audited revision:** `7c2b47e` on `origin/main` (22 Dec 2026).
- **Existing VLP pipeline verified intact:** chunk-based rendering (`src/vlp/chunks.py`), Pillow + HarfBuzz Devanagari slide renderer (`src/vlp/render/`), exam profiles & outlines (`exam_profiles.py`, `exam_outline.py`), structured lesson generation (`exam_lesson.py`, `textbook_lesson.py`), educational QA gate (`educational_qa.py`), image mapping (`image_mapping.py`), and Planner Concept B dashboard (`src/vlp/dashboard/`).
- **No production code or runtime dependencies were altered in Phase A.**

## 2. Owner-Confirmed Reference Video Measurements (`ffprobe`)

Measured directly on the agent box with `ffprobe` on 22 Dec 2026. Both files were confirmed byte-for-byte by the owner against his reference uploads.

| Metric | Reference 1 (`ref1.mp4`) | Reference 2 (`ref2.mp4`) |
|---|---|---|
| Local box path | `/workspace/voice-refs/ref1.mp4` | `/workspace/voice-refs/ref2.mp4` |
| Topic | संख्याज्ञान (Number Sense 1–100) | शाब्दिक गणिते जिंकताना / स्थानिक किंमत (Place Value & Operations) |
| Duration | **283.84 s (4:44)** | **410.81 s (6:51)** |
| Resolution & FPS | 1280 × 720 @ 24 fps (H.264) | 1280 × 720 @ 24 fps (H.264) |
| Audio | AAC, 44.1 kHz, 1 ch (mono) | AAC, 44.1 kHz, 1 ch (mono) |
| File size | 19.57 MB (`19,566,400` bytes) | 33.23 MB (`33,230,647` bytes) |
| Bitrate | 551 kbps | 647 kbps |
| Teaching arc | 7-stage arc: hook, 5-point roadmap, 16% exam weightage, dot-pattern geometry, 3-step worked PYQ + pause, safety, recap | Gamified 5-level arc: zero cheat-code, 3-step heuristic flowchart, digital rough-work table, mental-math chunking, exam trap + student mistake, unworked challenge |
| Observed QA defect | None critical | **01:35 audio/visual mismatch:** voiceover says `४४९१` while on-screen rough work displays `५४९१` |

## 3. Existing VLP Version A Baseline Renders (Measured on Box)

These three real VLP Version A outputs exist on the agent box under `/workspace/vlp-e2e-1216/proj/output/class4-scholarship-marathi/`. All measurements come directly from `ffprobe`, `qa.json`, `metadata.json`, and the `chunks/` directory. No scores are invented.

| Metric | `lesson-0201` | `lesson-0501` | `lesson-0801` |
|---|---|---|---|
| Title | 2. सरावन मईन्यात (कविता) | समानार्थी शब्द | समानार्थी शब्द सराव |
| Subject / Topic | Class 4 Marathi (Poem) | Class 4 Marathi (Synonyms) | Class 4 Marathi (Synonyms Practice) |
| Duration | **192.82 s (3:13)** | **84.99 s (1:25)** | **128.42 s (2:08)** |
| Resolution & FPS | 1920 × 1080 @ 30 fps (H.264) | 1920 × 1080 @ 30 fps (H.264) | 1920 × 1080 @ 30 fps (H.264) |
| Audio | AAC, 48 kHz, 2 ch (`silent` preview) | AAC, 48 kHz, 2 ch (`silent` preview) | AAC, 48 kHz, 2 ch (`silent` preview) |
| File size | 13.11 MB (`13,111,332` B) | 6.25 MB (`6,250,715` B) | 9.20 MB (`9,198,109` B) |
| Chunks / Chapters | 13 chunks / 10 chapters | 16 chunks / 7 chapters | 20 chunks / 9 chapters |
| Technical QA (`qa.json`) | `_pass: true` | `_pass: false` (`duration_180_420s`) | `_pass: false` (`duration_180_420s`) |
| Loudness / True Peak | -14.0 LUFS / -8.4 dB | -14.0 LUFS / -8.4 dB | -14.0 LUFS / -8.5 dB |
| Glyphs & Overflow | 0 missing / 0 overflow | 0 missing / 0 overflow | 0 missing / 0 overflow |
| Custom diagrams / figures | 0 (text-card slides only) | 0 (text-card slides only) | 0 (text-card slides only) |
| Worked exam problems | 0 (poem stanzas + short quiz) | 0 (word list cards) | 0 (short drill cards) |
| TTS provider | `silent` (`preview_only: true`) | `silent` (`preview_only: true`) | `silent` (`preview_only: true`) |

### Key Baseline Findings (Version A vs Reference Benchmarks)

1. **Duration gap:** 2 of 3 box Version A renders fail VLP's own `duration_180_420s` gate (1:25 and 2:08 vs 4:44 and 6:51 benchmarks).
2. **Visual gap:** Version A renders 1080p clean Devanagari text cards with zero glyph or overflow defects, but **0 conceptual diagrams**, **0 rough-work tables**, **0 progressive highlight reveals**, and **0 verified textbook crops** on screen.
3. **Pedagogical gap:** Version A lacks empathetic exam hooks, exam weightage callouts, 3-step problem-solving heuristics, contrastive "spot the mistake" scenes, and timed thinking pauses.
4. **Audio provenance:** Box renders used `silent` preview mode rather than voiced Marathi TTS; real voice renders on the owner's PC must be timed and measured separately.

## 4. Honest Box Asset Inventory & Missing Same-Topic Maths PDFs

Per the standing rule (**no web crawling or downloading of textbook PDFs without explicit owner approval**), only local box files were inspected:

- **Present on agent box:**
  - `/workspace/textbook-samples/balbharati/class-4/marathi/marathi/401060001.pdf` (Balbharati Class 4 Marathi *language* textbook only).
  - `/workspace/exam-sources/msce/` (5 MSCE Class 4 & 7 Marathi paper PDFs).
  - `/workspace/exam-sources/jnvst/` (`Final_Prospectus_2027.pdf`, `PYQ_English_2026.pdf`).
- **Missing on agent box:**
  - **Balbharati Class 4 & Class 5 Marathi Mathematics textbook PDFs** are **not** on the agent box; the full 86-PDF Balbharati library resides on the owner's Windows PC.
  - Because no Maths textbook PDF is on the box, **same-topic Version A renders for Number Sense (1–100) and Place Value & Basic Operations were NOT fabricated**.

## 5. Reproducible Windows PC Commands for Same-Topic Version A Baselines

When ready on the Windows PC (where the Balbharati Maths PDFs live), run the existing VLP CLI into an isolated folder so nothing is approved or uploaded:

```powershell
# 1. Pull latest main and activate the existing VLP virtual environment
git pull origin main
.\.venv\Scripts\Activate.ps1

# 2. Generate + render Version A baseline for Topic 1: Number Sense (संख्याज्ञान)
#    Replace <MATHS_PDF_PATH> with your local Class 4/5 Marathi Maths Balbharati PDF path.
vlp textbook-lesson "<MATHS_PDF_PATH>" --pages 1-12 --out baseline-phase-a\topic1-number-sense\lesson.json
vlp render baseline-phase-a\topic1-number-sense\lesson.json --out baseline-phase-a\topic1-number-sense\out

# 3. Generate + render Version A baseline for Topic 2: Place Value & Operations (स्थानिक किंमत)
vlp textbook-lesson "<MATHS_PDF_PATH>" --pages 13-26 --out baseline-phase-a\topic2-place-value\lesson.json
vlp render baseline-phase-a\topic2-place-value\lesson.json --out baseline-phase-a\topic2-place-value\out

# 4. Record objective metrics (do NOT approve or publish)
ffprobe -v error -show_entries format=duration,size,bit_rate -of default=noprint_wrappers=1 baseline-phase-a\topic1-number-sense\out\final.mp4
ffprobe -v error -show_entries format=duration,size,bit_rate -of default=noprint_wrappers=1 baseline-phase-a\topic2-place-value\out\final.mp4
```

Once run, copy the resulting `qa.json` and `ffprobe` outputs into this report to complete the same-topic A/B comparison before Phase D/F benchmarking.
