# 03 — Reference video analysis

[Index](README.md)

## Evidence available

| Item | Prompt name | Found on box | Identity |
|---|---|---|---|
| Reference 1 | `घटक_१_व_२__स्थानिक_किंमत_व_संख्यांवरील_मूलभूत_क्रिया.mp4` | Not found under this name | — |
| Reference 2 | `संख्याज्ञान १ ते १०० मधील सम, विषम, मूळ, संयुक्त, त्रिकोणी व चौरस संख्या.mp4` | Not found under this name | — |
| Candidate A | — | `/workspace/voice-refs/ref1.mp4` (17 Dec 2026) | On-screen title **संख्याज्ञान: शिष्यवृत्ती**; sections include सम आणि विषम संख्या, मूळ संख्या → likely Reference 2 |
| Candidate B | — | `/workspace/voice-refs/ref2.mp4` (17 Dec 2026) | On-screen sections include दर्शनी/स्थानिक किंमत, शून्याची जादू, बेरीज आणि वजाबाकी, गुणाकार आणि भागाकार → likely Reference 1 |

The mapping is **inferred from sampled frames**, not confirmed by file name or by the owner. The candidates are outside the repository and are not committed.

**Method:** `ffprobe` for duration/format; FFmpeg contact sheets (12 frames each) and 12 single frames per video inspected visually; Tesseract (`mar+eng`) OCR of sampled frames to read titles. **Not done:** listening, Whisper transcription (neither `whisper` nor `faster-whisper` is installed on the box), motion/animation timing analysis. Narration findings are therefore limited.

## Measurements

| Video | Duration | Resolution | fps |
|---|---|---|---|
| Candidate A (`ref1`) | 4 min 44 s (283.8 s) | 1280×720 | 24 |
| Candidate B (`ref2`) | 6 min 51 s (410.8 s) | 1280×720 | 24 |
| VLP `lesson-0201` (कविता: सरावन मईन्यात) | 3 min 13 s (192.8 s) | 1920×1080 | — |
| VLP `lesson-0501` (समानार्थी शब्द) | 1 min 25 s (85.0 s) | 1920×1080 | — |
| VLP `lesson-0801` (समानार्थी शब्द सराव) | 2 min 8 s (128.4 s) | 1920×1080 | — |

VLP baselines are box renders from 17 Dec 2026 (`/workspace/vlp-e2e-1216/proj/output/class4-scholarship-marathi/`), MSCE class 4 Marathi. **They are not the same topics as the references** (poems/vocabulary vs mathematics), so the comparison is structural, not like-for-like. A same-topic baseline is a Phase A task.

Earlier Sprint 9 acceptance runs on `lesson-0101/0201/0301` measured 55.7 s, 211.8 s and 204.5 s ([Sprint 9 record](../autopilot/sprint-9-video-generation.md#10-real-textbook-video-validation)).

## Reference observations (sampled frames)

| Aspect | Candidate A (संख्याज्ञान) | Candidate B (स्थानिक किंमत / मूलभूत क्रिया) |
|---|---|---|
| Educational structure | Title → learning outcomes (अभ्यासक्रम) → syllabus/weightage mind map → concept cards → worked example steps (पायरी १–३) → practice questions → closing | Learning outcomes → numbered levels (स्तर २, ३, ४) per sub-topic → concept definitions → worked examples → word problems |
| Concept coverage | Even/odd, prime numbers, numbers 1–100, exam framing | Face vs place value, zero, addition/subtraction, multiplication/division, word problems |
| Explanation depth | Step-by-step worked solution shown as numbered steps | Definitions paired with examples; strategy cards (माहिती शोधा → क्रिया निवडा) |
| Visual storytelling | Illustrated icons, number lines, pyramid of numbers, level cards | Illustrated scenes (tickets, money stacks, boxes of mangoes) tied to word problems |
| Textbook figures | A textbook page image appears in sampled frames | Two textbook page images appear in sampled frames |
| Diagrams / illustrations | Number lines, grouped objects, icons | Place-value examples, grouped objects, real-life scenes |
| Worked examples | Yes (पायरी steps with a final answer) | Yes (operations with visual grouping) |
| Examination preparation | Explicit: learning outcomes, "या घटकाचा परीक्षेत…", practice questions | Explicit levels and exam-style word problems |
| Student engagement | Question slides with highlighted key phrase; illustrated prompts | Question slides ("किती…?"), illustrated stories |
| Narration | Not analysed (no transcription/listening). A previous voice study on the box (`/workspace/voice-refs/analysis.json`) recorded acoustic stats only (e.g. pauses ≈ 28–30 per minute); it does not assess teaching quality. | Same |
| Visual synchronisation | Not measured | Not measured |
| Strengths | Clear lesson arc, exam orientation, varied visuals, worked steps | Concept → method → word problem progression, contextual illustrations |
| Weaknesses | Not assessed beyond frames; some frames show dense small text | Same |

## Current VLP output observations (sampled frames)

- `lesson-0201`: title card, then text slides with a heading (e.g. "कडवे पहिले") and 1–3 paraphrase lines; ends with MCQs that show the answer and a short "why". No illustrations or textbook figures in the sampled frames.
- `lesson-0501` and `lesson-0801`: each slide shows one word (e.g. आई, पाणी, झाड) with the **same sentence template** repeated ("… या शब्दाचा समानार्थी शब्द आहे … उदाहरणार्थ …"). 14 and 18 chunks respectively; 0 slides with images.
- `lesson-0201`: 11 slides (`hook` 1, `steps` 1, `text` 6, `practice` 2, `recap` 1); 0 image slides.

## Gap summary

| Gap | Evidence |
|---|---|
| Lesson arc (outcomes → concept → worked example → practice → revision) | References show outcomes and numbered steps; VLP samples show heading + text + MCQ |
| Explanation depth | VLP vocabulary slides repeat one template sentence per word |
| Visuals | References use illustrations, diagrams and textbook pages; VLP samples are text-only |
| Exam framing | References state outcomes and exam relevance explicitly |
| Duration | References 4:44 and 6:51; VLP samples 1:25–3:13 |

No third-party branding, design, illustration or narration is to be copied; only structural teaching patterns inform VLP 2.0.

## Missing evidence

1. Owner confirmation that `ref1`/`ref2` are the two named reference videos (or supply of the originals).
2. Narration transcripts and sync analysis.
3. Same-topic VLP baselines (a mathematics lesson on place value and on number types).
4. Reference videos for non-mathematics subjects.
