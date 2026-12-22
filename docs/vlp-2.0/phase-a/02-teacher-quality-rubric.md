# 02 — Teacher-facing quality rubric (Sprint 13.1 + 13.2)

[Phase A](README.md) · [Benchmark](../13-video-quality-benchmark.md) · [Syllabus matrix](07-syllabus-coverage-matrix.md)

Evaluate every subject against its verified syllabus objective and assessment type, not a mathematics template. Scoring guidance and thresholds remain proposed (V2-D4).

| Gate | Mandatory evidence |
|---|---|
| G1a — script/scene semantic integrity | Compare normalized units, quantities, labels, terminology, quotations, names, dates and answer reveals with the approved source and narration script. Validate equivalent Marathi/Hindi/English spoken forms, not literal digit strings. Arithmetic checks apply where relevant. |
| G1b — actual audio integrity | Inspect final voiced chunk audio against the approved script and displayed teaching beat; use timestamped ASR (Whisper/faster-whisper if approved) with locale-aware normalization; uncertain ASR, homophones, clipped/missing audio or disagreement require teacher listening. Script checks alone never establish audio correctness. Silent previews = not tested, not PASS. |
| G2 — answer and explanation correctness | Verify answers, solution steps, facts, labels, translations, interpretation and practical instructions against authoritative evidence; for open-ended tasks use a verified marking rubric, not invented keys. |
| G3 — readable rendering | Zero missing glyphs, broken conjuncts/matras, overflow, clipped or occluded text, including Unicode captions and diagrams; inspect mobile frames. |
| G4 — rights/provenance | Original or explicitly permitted assets only; crop/source/edition/page/figure/license records and human checks. |
| G5 — assessment order | Preserve printed options and answer-key mappings for sourced MCQs, or original question IDs and marking evidence for other assessment types. Never invent exam weights or PYQs. |
| G6 — safety and human gates | Age-appropriate teaching; no personal-data/comment solicitation; human signoff, approve and upload controls unchanged. |
| G7 — curriculum integrity | Verified exam, level, paper, subject and objective mapping; all required concepts accounted for; unresolved syllabus conflict blocks production qualification. |

Mark each gate PASS, FAIL, NOT TESTED, REVIEW REQUIRED or N/A (only with reason and evidence where genuinely inapplicable, e.g. MCQ option order for a drawing task). Any applicable FAIL, NOT TESTED or REVIEW REQUIRED blocks voiced pilot graduation/release. Content-only drafts can pass applicable script gates without claiming audio/render gates passed.

## Ten dimensions (0–5 each)

0 missing, 1 poor, 2 weak, 3 acceptable, 4 strong, 5 exemplary. Record evidence and reviewer for each.

| Dimension | Exemplary evidence |
|---|---|
| Curriculum coverage | Exact objective, prerequisites, required sub-concepts and applicable assessment scope |
| Factual/subject accuracy | All statements, definitions, calculations, source lines, labels and marking guidance correct (5 required) |
| Explanation depth | A clear why/how with age-appropriate explanation; original teaching, no bare textbook reading |
| Visual relevance | Purposeful maps, labeled diagrams, annotated text, timelines, demonstrations or worked visuals as appropriate |
| Guided learning | Progressive worked examples, guided reading, experiment, case, demonstration or practical task appropriate to objective |
| Exam relevance | Actual verified assessment pattern, misconceptions or application; no invented weights or forced MCQ for practical work |
| Narration and pacing | Actual clear voice, pronunciation, semantic sync and purposeful pauses in lesson language |
| Mobile readability | Legible type, contrast, safe margins, captions, labels and step progression |
| Learner engagement | Think/predict/pause/reveal, observe or practise; not decorative effects |
| Duration and completeness | Quick 3–5, Standard 5–8, Deep 8–12 minutes; purposeful coverage, no filler |

Subject lenses: languages preserve all required source lines, context, meaning, grammar and pronunciation; maths/reasoning validate reasoning, steps and options; science/EVS verify mechanisms, observations and safety; history verify chronology and context; geography verify map conventions, labels and spatial relationships; civics/economics verify institutions, roles, concepts and scenarios; GK use dated authoritative facts; drawing demonstrate sequential technique and criteria. See [strategy registry](../08-subject-exam-architecture.md). Do not force two numeric examples onto a poem, map or drawing.

## Proposed thresholds

- All applicable hard gates PASS; approved N/A rationale recorded.
- Voiced pilot ≥40/50; public release ≥42/50; each dimension ≥3 and accuracy =5. Engagement target 4 (integer scoring). No mean across subjects can hide a failed subject.
- Content-only B: score only evidenced content dimensions separately; do not present a normalized content-only score as a full 50-point video result.

## Teacher review record

Record video/lesson and revision ID, exam/level/paper/subject/objective, source edition/pages, selected depth, duration and voice, actual audio evidence and timestamps, G1a–G7 status and evidence, all ten scores, reviewer/date, total, defects and corrective actions, verdict (PASS/REVISE/REJECT), and owner signoff status.

## Sprint 13.2 scoring anchors

Apply [Q132-01–08](09-sprint-13.2-video-audit.md) as proposed evidence requirements, not additional independent points. For curriculum integrity, compare ordered required source units (lines/stanzas, passages, concept/diagram/steps), not only title or chapter match; record exclusions with evidence. For explanation depth/guided learning, a bare excerpt or repeated glossary cannot earn an explanation-quality pass for a comprehension objective; evaluate meaning, contextual examples/guided application and intentional recap. For exam relevance, generic lists and repeated recall-only questions do not establish application/inference coverage; verify objective-specific formats, evidence and rationale. For visuals/readability, inspect stable frames, relevant visual need, crop trace/placement or justified text-only fallback. For narration/pacing/engagement, review first full readable state, actual speech, pause and explained answer hold; distinguish progressively highlighted options from answer reveal. Do not score unsupported dimensions from sparse video sampling. Thresholds and locale-aware timing tolerance still await V2-D4.

## Sprint 13.3 source-mode and reasoning scoring anchors

[Q133-01–08](10-sprint-13.3-syllabus-driven-content.md) extend existing dimensions. For syllabus-based objectives a textbook is explicitly N/A, not a failure, if scope, bank evidence, rights, strategy and original assessment proofs are verified. Syllabus alone cannot verify teaching correctness. Apply G1a/G2/G5/G7 to original question provenance, solution/option consistency, bounded rule ambiguity, category accuracy and language/geometry; preserve official keys and human validation. For IQ guided learning require rule discovery, evidence and reasoned feedback appropriate to objective. G3/G4 measure original validated diagram/actual frame and rights, D38 for any assigned crop; G1b actual voice remains independent. Teacher scores actual learner-relevant quality and source scope, not more images or longer duration; P5a/b/c real qualification blocked until syllabus and bank evidence complete. No extra independent points or claims of pass; thresholds remain pending V2-D4.
