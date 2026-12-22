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

## 5. Reproducible voiced baseline collection (Sprint 13.1)

Previous measurements above are historical, not independently re-run in Sprint 13.1. Reference identity follows file IDs (ref1 = number types, ref2 = place value); the reported audio mismatch is a candidate defect requiring independent listening/transcript evidence, not established by ffprobe. The 16% weightage is an observed reference claim, not syllabus evidence. Silent runs cannot establish narration quality. The legacy 180–420 second QA is recorded as observed, not the new duration policy.

On the owner's PC, use an isolated project at the pinned pre-content-change revision (record exact SHA; retain existing project data and output). Run `vlp doctor`, then check `vlp --help` and the relevant command help at that revision; select verified source edition/pages/objective through the existing Planner or normal CLI plan → script → render pipeline. Do not guess page ranges or flags. Select real voice, not silent preview. Do not sign off, approve or upload. For each approved pilot, retain immutable lesson JSON, final MP4, chunk timings, qa.json, metadata.json, source references and voice configuration. Run `ffprobe -v error -show_format -show_streams -of json "<actual-final-mp4-path>"` and record wall-clock render time, RAM, crop coverage and teacher scores. Listen to actual audio and record timestamps/transcript when available.

Before changing the production content engine, collect same-objective voiced A baselines for Wave 1, or explicitly preserve the legacy commit and source set for deferred capture with owner-approved blocked status. Baseline availability is mandatory for a comparative graduation claim; if not available, no improvement claim. Expand baseline pairs across all subject strategies and exam configurations before cross-subject release. No VLP 2.0 content or voice has yet been rendered or scored in Sprint 13.1.

## 6. Owner-supplied current-output samples (Sprint 13.2)

[Full timestamped audit](09-sprint-13.2-video-audit.md): `final(1).mp4` 141.367 s / 17 displayed slides, `final(2).mp4` 195.900 s / 21, `final(3).mp4` 137.633 s / 14, `final(4).mp4` 211.800 s / 24. All MSCE Std 4 Marathi on-screen, 1080p at 30 fps, audio tracks present. Actual voice not auditioned; no source/lesson JSON, generation SHA, chunk timings, QA or profile supplied. These supplement historical A evidence as visual regression examples, not matched voiced A, and two sub-180 s durations alone do not imply a technical or educational QA failure. Preserve local artifact identities and link matching evidence before making any comparative claim.

## 7. External reference expansion (Sprint 13.3)

[Five-reference audit](10-sprint-13.3-syllabus-driven-content.md): place value 410.807 s, classification 263.361 s, number types 283.841 s, number/letter series 306.852 s, comprehension 364.042 s. All 1280×720 @ 24 fps, audio stream present; sampled visuals only; actual audio NOT TESTED. Not matched VLP baselines or verified syllabus evidence. Two maths titles/durations match earlier references, new copies not byte-compared. Record a same-objective legacy baseline attempt for eligible textbookless IQ; if legacy textbook path cannot produce it, preserve exact legacy hash/config/source and record blocked comparator/approved deferral—not a fabricated zero-score video. No comparative improvement claim without matched evidence.
