# 13 — Video quality benchmark (Sprint 13.1 + 13.2)

## Current integration direction — 24 Dec 2026

EQ-06 adds matched same-concept style comparisons and mixed delivery, actual voiced Marathi pilot and teacher review; keep existing A/B/C evidence and hard gates. See [20](20-educational-quality-wiring.md).


[Index](README.md) · [Rubric](phase-a/02-teacher-quality-rubric.md) · [Pilot set](phase-a/05-pilot-lesson-list.md) · [Syllabus matrix](phase-a/07-syllabus-coverage-matrix.md)

| Version | Meaning |
|---|---|
| A | Pinned existing VLP, real voice for matched objective |
| B-content | Enhanced teaching plan, same renderer; content-only review if not voiced |
| B | Enhanced content + automatic verified visuals, real voice |
| C | B + purposeful progressive animation, real voice |

For each subject strategy and configured exam/level/paper/subject, pair the same source edition, objective scope, lesson language, assessment and comparable voice settings. Record exact revisions, artifacts and timing. Use teacher assessment blinded to version where practical. Reference MP4s are inspiration only; silent unrelated Marathi previews are historical technical observations, not matched voiced A. Missing source or baseline = BLOCKED/NOT TESTED, no improvement claim.

| Measure | Proposed acceptance / record |
|---|---|
| Curriculum | 100% required objective concepts covered; blocked gaps visible, not counted as passed |
| Accuracy | G1a/G1b and all applicable gates; accuracy 5/5 |
| Learning depth | B and C aim ≥ A + 1 in explanation depth (cap 5); record ceilings |
| Visual relevance | Count teacher-accepted visual scenes / plan-required visual scenes; proposed ≥90%, 100% verified assigned permitted figures visible; no decorative filler |
| Practice | Subject-specific guided reasoning/interpretation/demo; approved answers or rubrics |
| Voice/pacing | Actual transcript/time/teacher listening; no unresolved mismatches or silent release |
| Overall | ≥40/50 voiced pilot, ≥42/50 release, all dimensions ≥3; compare each subject individually |
| Duration | Quick 3–5, Standard 5–8, Deep 8–12, subject completeness; profile-aware QA |
| Operational | Wall clock, memory, MB/min, cache hit rates, selective rerender time vs full, manual editing time and count |

Report per exam, level, paper, subject, objective and variant; denominators, status, failure reasons and evidence links; no overall mean substitutes for a failed subject. Full qualification requires verified objective coverage plus acceptance evidence across configured scope, closed in Sprint 18 under the [transfer map](phase-a/11-sprint-13.4-roadmap-consolidation.md). Thresholds remain proposed pending owner approval; no Sprint 13.1 rendered benchmark or score claimed.

## Sprint 13.2 regression observations and stronger measures

Four current-output MP4s are documented in the [actual-video audit](phase-a/09-sprint-13.2-video-audit.md); these are not matched A/B/C or fully teacher-scored. For future matching, add required source-unit coverage (covered/required with approved exclusions), teaching/assessment evidence per objective (guided, assessed, rationale, duplicate flags), required/accepted/visible visual scene denominator with text-only rationale, actual first-full-read/pause/reveal/feedback durations and G1b evidence. Quantify meaningful learning and reviewer-needed repairs rather than raw slide count, rendering resolution, images total or minutes. Record same-lesson paired comparisons for all relevant strategies; compare theme variants only for readability, not content growth. Q132-01–08 proposed, no release claim.

## Sprint 13.3 — Broadened benchmark and textbookless qualification

[Five reference audit](phase-a/10-sprint-13.3-syllabus-driven-content.md) adds maths, IQ classification, number/letter series and reading comprehension, all 720p/24fps and 4:23–6:51; visually strong pedagogical techniques and at least one apparent classification accuracy problem. Do not score reference MP4s as source truth, copy their style, infer narration from stream metadata, or benchmark resolution/minutes as content quality. For each verified source mode/strategy compare matched objective/title/source edition/medium/voice/QA A → B-content → B-visual → C-voiced. If legacy cannot auto-generate with no textbook, record actual failure/baseline BLOCKED, pin legacy/source configuration and owner-approved deferred comparator; no claim of score improvement. Q133 includes source-mode/required evidence status, approved bank/version, original-vs-official question validation, actual geometry/voice sync, teacher quality and manual repair count. Rubric thresholds still proposed; retain Q132 and all subject release gates.
