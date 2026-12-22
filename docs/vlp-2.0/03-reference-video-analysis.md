# 03 — Reference video analysis

[Index](README.md)

## Confirmed reference videos

On 22 Dec 2026, the owner supplied both reference videos directly. Byte-for-byte SHA-256 comparison confirmed they are identical to the two files already on the agent box (outside the repo, not committed):

| Item | Prompt name | Box file | SHA-256 (short) | Duration | Resolution / fps | Confirmed |
|---|---|---|---|---|---|---|
| Reference 2 | `संख्याज्ञान १ ते १०० मधील सम, विषम, मूळ, संयुक्त, त्रिकोणी व चौरस संख्या.mp4` | `/workspace/voice-refs/ref1.mp4` | `3212b9f2` | 4 min 44 s (283.8 s) | 1280×720, 24 fps | Owner-confirmed |
| Reference 1 | `घटक_१_व_२__स्थानिक_किंमत_व_संख्यांवरील_मूलभूत_क्रिया.mp4` | `/workspace/voice-refs/ref2.mp4` | `8c472733` | 6 min 51 s (410.8 s) | 1280×720, 24 fps | Owner-confirmed |

**Evidence status:** Sprint 13 recorded ffprobe measurements and descriptive observations. Sprint 13.1 did not replay or transcribe the files. The previous index states no listening/transcription was performed; therefore narration details, timestamps and the reported mismatch below remain provisional until actual audio review. File IDs are canonical: ref1 = number types; ref2 = place value (prompt item numbers are reversed).

## Current VLP baseline measurements

| Video | Duration | Resolution |
|---|---|---|
| VLP `lesson-0201` (कविता: सरावन मईन्यात) | 3 min 13 s (192.8 s) | 1920×1080 |
| VLP `lesson-0501` (समानार्थी शब्द) | 1 min 25 s (85.0 s) | 1920×1080 |
| VLP `lesson-0801` (समानार्थी शब्द सराव) | 2 min 8 s (128.4 s) | 1920×1080 |

VLP baselines are box renders from 17 Dec 2026 (`/workspace/vlp-e2e-1216/proj/output/class4-scholarship-marathi/`), MSCE class 4 Marathi. **They are not the same topics as the references** (poems/vocabulary vs mathematics), so the comparison is structural, not like-for-like. A same-topic mathematics baseline is a Phase A task.

Earlier Sprint 9 acceptance runs on `lesson-0101/0201/0301` measured 55.7 s, 211.8 s and 204.5 s ([Sprint 9 record](../autopilot/sprint-9-video-generation.md#10-real-textbook-video-validation)).

## Historical reference observations (audio claims awaiting independent verification)

| Aspect | Reference 2 (`ref1.mp4` — संख्याज्ञान, 4:44) | Reference 1 (`ref2.mp4` — शाब्दिक गणिते जिंकताना / स्थानिक किंमत, 6:51) |
|---|---|---|
| Educational structure | 7-part arc: empathetic hook (0:00–0:22) → 5-point visual roadmap (0:23–0:43) → syllabus weightage motivation 16% (0:44–1:13) → progressive concept breakdown (1:14–2:32) → 3-step worked exam question (2:33–3:28) → child safety / POCSO e-box & 1098 (3:29–4:15) → empowering recap & next preview (4:16–4:43) | Gamified 5-level arc: hook framing math as a game (0:00–0:28) → Level 1 Face vs Place Value + exam trap (0:29–1:59) → Level 2 "Cheat Code" for zero (2:00–2:30) → Level 3 Add/Sub 3-step heuristic + 2 worked word problems (2:31–4:14) → Level 4 Mental-math chunking + "spot the student's mistake" (4:15–5:27) → Level 5 "Boss Battle" multi-step problem (5:28–6:10) → unworked Final Boss Challenge (6:11–6:51) |
| Concept coverage | Even/odd (units-place shortcut), prime, composite, triangular, and square numbers (1–100), plus mandatory child-safety notice | Face vs place value, expanded form, zero's place value, addition/subtraction keywords ("जास्त"), mental division chunking (96÷4 = 80+16), error analysis, multi-step word problems |
| Explanation depth | Progressive chunking; geometric dot arrangements visually prove triangular and square numbers; worked exam problem (largest minus smallest prime 1–100) walks through Steps 1–3 one by one | Explicit definitions paired with analogies ("पॉवर"), place-value tree diagram (4089), column-aligned "Digital Rough Work" tables (Th/H/T/U), 3-step heuristic flowchart (माहिती शोधा → क्रिया निवडा → कॅल्क्युलेशन), and error-diagnosis reasoning |
| Visual design & theme | Clean white content cards with subtle notebook grid, vibrant mint-green section headers, bright yellow highlight marker synced to speech, large legible Marathi sans-serif hierarchy, generous negative space | Digital grid notebook (`#f9f9f9`), crisp white rounded cards with soft shadows, energetic yellow level accents, pastel diagram blocks, clear bold keywords and boxed final answers |
| Diagrams & illustrations | Friendly doodle-style vector metaphors (building blocks, balance scale for even numbers, physical dot triangles/squares, safety shield) | Contextual doodles paired to word problems (elephants, airplane/train, mango boxes, game controller, dragon boss), place-value tree diagram, digital rough-work tables, 3-step heuristic flowchart |
| Narration style & pacing | Warm, encouraging Marathi ("मित्रांनो", "चुटकीसरशी सोडवाल"); moderate deliberate pacing; pedagogical pause before answers ("विचार करा बरं, काय असतील त्या संख्या?") | Enthusiastic, patient Marathi guide using game language ("चीट कोड", "मिशन कम्प्लीट", "बॉस बॅटल"); rhetorical questions ("ही संख्या कशी तयार होते?"); explicit exam-habit coaching (aligning digits vertically) |
| Visual–audio sync | Smooth pop-ins, step-by-step reveals, and yellow highlight markers move in sync with the narrator's cues, directing the student's eye like a teacher's pointer | Tree branches, table columns, and flowchart steps appear sequentially in sync with spoken logic so students are never shown a dense wall of text at once |
| Exam-trap & mistake focus | Highlights 16% syllabus weightage, units-place shortcut, and primes 2 and 97 | Dedicates explicit scenes to traps: jumbled place-value order (Sheetal's 50491 vs 5491) and misreading a divisor (Suraj's 96÷16 vs 96÷6) |
| Observed weakness / QA lesson | Non-academic child-safety block sits inside the math lesson; generated in Gemini Notebook style | At 01:35, spoken narration says `४४९१` while on-screen rough work correctly displays `५४९१` (the subtraction 50491 − 5491 = 45000 is right). Reinforces why VLP 2.0 needs automated narration–visual numeric consistency checks. |

## Current VLP output observations (sampled frames)

- `lesson-0201`: title card, then text slides with a heading (e.g. "कडवे पहिले") and 1–3 paraphrase lines; ends with MCQs that show the answer and a short "why". No illustrations or textbook figures in the sampled frames.
- `lesson-0501` and `lesson-0801`: each slide shows one word (e.g. आई, पाणी, झाड) with the **same sentence template** repeated ("… या शब्दाचा समानार्थी शब्द आहे … उदाहरणार्थ …"). 14 and 18 chunks respectively; 0 slides with images.
- `lesson-0201`: 11 slides (`hook` 1, `steps` 1, `text` 6, `practice` 2, `recap` 1); 0 image slides.

## Gap summary

| Gap | Evidence |
|---|---|
| Lesson arc & pacing | References follow a clear 5–7 stage arc (hook → roadmap → concept → trap/cheat-code → worked steps → challenge/recap); VLP samples jump from heading + text straight to MCQ |
| Explanation depth & heuristics | References teach repeatable problem-solving heuristics, mental-math chunking, and exam traps; VLP vocabulary slides repeat one sentence template per word |
| Visual storytelling & diagrams | References use progressive diagrams (dot geometry, place-value trees, rough-work tables, flowcharts, contextual icons); VLP samples are static text-only slides |
| Visual–audio synchronization | References reveal one step/branch/highlight at a time in sync with speech and rhetorical pauses; VLP reveals whole static slides at once |
| Narration–visual QA | Even reference audio had a spoken-number slip (`४४९१` vs `५४९१`); VLP 2.0 QA should check spoken vs displayed numbers |
| Duration | References 4:44 and 6:51; VLP samples 1:25–3:13 |

No third-party branding, design, illustration or narration is to be copied; only structural teaching patterns inform VLP 2.0.

## Remaining missing evidence

1. Same-topic VLP Version A baselines (mathematics lessons on place value / word problems and on number types 1–100) for a true like-for-like benchmark in Phase A.
2. Reference videos for non-mathematics subjects (Marathi language, English, Intelligence / Mental Ability, EVS).


Sprint 13.1: the cited 16% claim is not verified exam weightage, and neither reference establishes the official curriculum. Compare A/B/C only for matched, voiced, syllabus-verified objectives; preserve VLP's original visual identity. Apply the teaching principles to language, science, social studies, reasoning, GK and practical arts without importing the references' text, visual assets or specific design.

## Sprint 13.3 — Expanded external reference set

[Full audit and evidence contract](phase-a/10-sprint-13.3-syllabus-driven-content.md) adds five newly supplied uploads: place value/operations 410.807 s, classification 263.361 s, number types 283.841 s, number/letter series 306.852 s, reading comprehension 364.042 s. All 1280×720/24 fps, audio track present; 7 sparse frames per video reviewed, actual audio NOT TESTED. Two maths uploads match prior title/duration, not byte-verified again. IQ reference shows rule tables, illustrated grouping and elimination; number/letter series shows different pattern tasks; comprehension uses clue-to-inference and visual prompts. The displayed animal grouping in classification around 02:10 conflates habitat with biological taxonomy (crocodiles/turtles are reptiles); accuracy must be independently validated. The five are inspiration, not sources, answer keys, teacher scores or matched VLP A/B/C evidence; no branding, artwork, text or narration reused.
