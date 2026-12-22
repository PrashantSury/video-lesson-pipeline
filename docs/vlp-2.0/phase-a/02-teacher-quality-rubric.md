# 02 — Teacher-Facing Video Quality Rubric & Scoring Sheet

[Phase A Index](README.md) · [Benchmark](../13-video-quality-benchmark.md) · [Reference Analysis](../03-reference-video-analysis.md)

This rubric lets a teacher or the owner grade any VLP video (Version A baseline, pilot, or VLP 2.0 release candidate) consistently on a **0–50 scale** plus **mandatory hard pass/fail gates**.

## 1. Mandatory Hard Pass/Fail Gates (Auto-Reject if Any Fail)

A video **cannot** pass educational QA if any hard gate fails, regardless of total score:

| Gate ID | Check | Pass Criterion | Why It Exists |
|---|---|---|---|
| **G1** | **Spoken-vs-Displayed Numeric Consistency** | Every number spoken in Marathi/English narration matches the exact digit shown on screen and in rough work | Prevents errors like `ref2.mp4` at 01:35 (voiceover said `४४९१` while screen showed `५४९१`) |
| **G2** | **Answer Key Correctness** | 100% of worked examples and MCQ answers match verified calculations / official answer keys | Zero wrong answers taught to students |
| **G3** | **Devanagari Glyph & Overflow Integrity** | Zero missing glyphs, zero broken conjuncts/matras, zero clipped text (`qa.json` passes) | Mobile-first Marathi readability |
| **G4** | **Permitted Visual Provenance** | Every image/crop is either an original generated diagram or a human-verified permitted textbook crop | Copyright & exam accuracy safety |
| **G5** | **Option Order Integrity** | MCQ options stay in printed exam order (never silently shuffled against official keys) | Preserves PYQ answer-key mapping |
| **G6** | **Child Safety & Human Gate** | No personal-data prompts; human `signoff` + `approve` remain untouched | Standing VLP safety invariant |

## 2. Ten-Dimension Teacher Rubric (0–5 Each, Max 50)

Score each dimension **0 (Missing)**, **1 (Poor)**, **2 (Weak)**, **3 (Acceptable)**, **4 (Strong)**, or **5 (Reference-grade / Benchmark)**.

| # | Dimension | What a 5/5 Looks Like | Target Min (VLP 2.0) |
|---|---|---|---|
| 1 | **Curriculum Coverage** | Covers the exact syllabus objective and exam weightage without skipping required sub-concepts | ≥ 4 |
| 2 | **Factual & Mathematical Accuracy** | Every definition, formula, step, carry/borrow, and unit is 100% accurate | **5 (Mandatory)** |
| 3 | **Explanation Depth** | Explains *why* (not just *what*), uses analogies/heuristics, avoids bare textbook read-outs | ≥ 4 |
| 4 | **Visual Relevance & Clarity** | Every concept has a purposeful visual (diagram, rough-work table, place-value tree, or verified crop) | ≥ 4 |
| 5 | **Worked Examples Quality** | At least 2 progressive worked examples with step-by-step highlight reveals | ≥ 4 |
| 6 | **Exam Relevance & Traps** | Highlights PYQ patterns, common student mistakes ("spot the mistake"), and time-saving tricks | ≥ 4 |
| 7 | **Narration & Pacing** | Natural Marathi/English phrasing, zero raw digits in TTS input, clear pauses at hard steps | ≥ 4 |
| 8 | **Mobile Readability** | Clean typography, generous margins, WCAG AA contrast, scannable on a 6-inch phone screen | ≥ 4 |
| 9 | **Student Engagement** | Empathetic hook, clear roadmap, 3-second thinking pause before answers, unworked final challenge | ≥ 3.5 |
| 10 | **Duration & Completeness** | Matches topic depth profile (Quick 3–5 min, Standard 5–8 min, Deep 8–12 min) with zero filler | ≥ 4 |

## 3. Release Thresholds (Proposed for Owner Approval — V2-D4)

- **Hard Gates G1–G6:** **100% PASS** (zero exceptions).
- **Overall Teacher Score:** **≥ 40 / 50 (80%)** for VLP 2.0 pilot graduation; **≥ 42 / 50** for public release.
- **Floor Rule:** No individual dimension below **3 / 5**, and Dimension 2 (Accuracy) must be **5 / 5**.

## 4. Printable Evaluation Sheet (Copy Per Video)

```markdown
Video ID / Topic: _______________________  Date: ____________  Reviewer: ____________
Mode: [ ] Version A Baseline   [ ] VLP 2.0 Pilot   [ ] Release Candidate
Duration: _______  Voice Provider: _____________  Hard Gates G1-G6: [ ] ALL PASS  [ ] FAIL (list: ____)

1. Curriculum Coverage      [ /5]   6. Exam Relevance & Traps  [ /5]
2. Factual/Math Accuracy    [ /5]   7. Narration & Pacing      [ /5]
3. Explanation Depth        [ /5]   8. Mobile Readability      [ /5]
4. Visual Relevance/Clarity [ /5]   9. Student Engagement      [ /5]
5. Worked Examples Quality  [ /5]  10. Duration & Completeness [ /5]

TOTAL: ___ / 50   Verdict: [ ] PASS  [ ] REVISE (Slide Editor)  [ ] REJECT
Top 2 Fixes Needed:
1. __________________________________________________________________
2. __________________________________________________________________
```
