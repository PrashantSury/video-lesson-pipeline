# 13 — Video quality benchmark

[Index](README.md)

## Versions

| Version | Meaning |
|---|---|
| A | Current VLP output |
| B | Enhanced content + automatic visuals |
| C | Enhanced content + visuals + animations |

## Sample set

1. Reference topic 1: place value and basic operations on numbers.
2. Reference topic 2: even, odd, prime, composite, triangular and square numbers 1–100.
3. One Marathi language lesson (e.g. poem) and one vocabulary lesson from MSCE class 4.
4. One reasoning, one science/EVS and one English lesson where sources exist.

Baseline A for the two maths topics **does not exist yet** and must be rendered in Phase A from approved sources.

## Metrics

| Metric | Type | How measured | Proposed threshold (to confirm in Phase A) |
|---|---|---|---|
| Curriculum coverage | Automated + teacher | Objectives covered / planned | 100% of planned objectives addressed or warned |
| Concept accuracy | Teacher | Errors found | 0 factual/maths errors |
| Explanation depth | Teacher (rubric 1–5) | Rubric | B and C ≥ A + 1 |
| Relevant visual coverage | Automated + teacher | Scenes with a relevant visual / scenes needing one | Set after baseline |
| Worked example quality | Teacher | Steps correct and complete | No missing steps |
| Examination relevance | Teacher | Exam-style practice present | Present where sources allow |
| Narration quality | Teacher | Clarity, pacing | No regressions vs A |
| Readability | Automated | Overflow, glyphs, text size | Existing QA passes |
| Student engagement | Teacher | Rubric | B/C ≥ A |
| Rendering time | Automated | Wall clock per minute of video | Record; no threshold yet |
| Manual editing effort | Manual | Minutes/edits to reach acceptable | Record |
| CPU / memory | Automated | Peak during render | Record |
| Output file size | Automated | MB per minute | Record |
| Incremental re-render | Automated | Time to re-render one changed scene | Less than full render |

**No baseline measurements or quality scores are claimed in this document.** Only durations and structural observations in [03](03-reference-video-analysis.md) are recorded.

Automated technical checks and teacher-reviewed educational quality are reported separately.
