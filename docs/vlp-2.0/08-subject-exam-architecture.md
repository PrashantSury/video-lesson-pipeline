# 08 — Subject and examination architecture

## Current integration direction — 24 Dec 2026

Extend subject dispatch to reusable verified concept families, independently select delivery style and block unsupported mappings. Current registry gaps and proposed families: [20](20-educational-quality-wiring.md).


[Index](README.md)

## Principle

**P0 syllabus-first, subject- and examination-agnostic** (Sprint 13.1). Mathematics is one strategy, never the default. Paper counts, subjects, syllabus and question patterns come from verified edition-specific configuration and official sources, never from code. See the [complete configuration and syllabus-gap matrix](phase-a/07-syllabus-coverage-matrix.md).

## Proposed registries

**Examination Profile Registry** — extends `exam_profiles.py`. One profile per exam level: authority, medium, papers, sections, subjects, question types, sources. Values keep their official source; unknown stays `unknown`.

**Subject Strategy Registry** — extends `sources/subjects/*.yaml`. One strategy per subject family: scene roles, pedagogical templates, preferred layouts, diagram types, validation rules, language rules.

Adding an examination means verified profiles/objectives, subject mappings, sources and validation fixtures; an unsupported subject may require a new strategy plugin, but never a renderer, batch or stitching redesign.

## Historical configuration snapshot (from `sources/*/exam.yaml` and level folders on `741b9cc`)

| Exam folder | Name | Medium | Levels / papers | Subjects listed in level files | Exam profile present |
|---|---|---|---|---|---|
| `msce-scholarship` | MSCE Scholarship (Std 4 PSE / Std 7 UPS; Std 5 PUP / Std 8 PSS) | Marathi | class-4 paper-1/2, class-7 paper-1/2 | marathi, maths, english, intelligence | class-4, class-7 |
| `jnvst` | JNVST (Class VI entry) | Marathi | class-5 | mental-ability, arithmetic, language, evs | class-5 |
| `nmms` | NMMS Scholarship, Maharashtra (Std 8) | Marathi | class-8 mat/sat | mental-ability, science, social-science, maths | No |
| `mtse` | MTSE | Marathi | class-8/9/10 mat/sat | mental-ability, science, social-science, maths | No |
| `aissee` | AISSEE | English | class-5 | maths, intelligence, language, gk | No |
| `ioqm` | IOQM | English | class-10 | maths | No |
| `homi-bhabha` | Homi Bhabha Balvaidnyanik | Marathi | class-6, class-9 | science | No |
| `ssc` | Maharashtra SSC (Std 10) | Marathi | class-10 | marathi, english, hindi, maths, science, social-science | No |
| `cbse` | CBSE Class 10 | English | class-10 | language-1, language-2, maths, science, social-science | No |
| `drawing-elementary` | Drawing Grade Elementary | Marathi | class-7 | drawing | No |
| `drawing-intermediate` | Drawing Grade Intermediate | Marathi | class-8 | drawing | No |

Subject strategy files present: `english`, `intelligence`, `marathi`, `maths`.

Known open issue **S10-05**: edition/profile reconciliation for `jnvst/class-5` and `msce-scholarship/{class-4,class-7}`. Official syllabus requirements were **not** re-verified in this documentation task; earlier audits are in [Sprint 10.2A](../autopilot/sprint-10/10.2A-exam-audit.md) and the [historical all-exams readiness matrix](../autopilot/sprint-11/EXAM_READINESS_MATRIX.md).

## Subject coverage matrix (proposed strategies)

| Subject family | Configured in | Strategy exists | Proposed teaching focus |
|---|---|---|---|
| Mathematics | MSCE, JNVST (arithmetic), NMMS, MTSE, AISSEE, IOQM, SSC, CBSE | Yes (`maths`) | Concept → worked steps → visual model → practice |
| Marathi | MSCE, SSC, JNVST (language) | Yes (`marathi`) | Poem/story reading, vocabulary, comprehension |
| English | MSCE, SSC, CBSE, AISSEE | Yes (`english`) | Vocabulary, grammar patterns, comprehension |
| Hindi | SSC, CBSE | No | Same as language strategy, Hindi typography |
| Mental ability / reasoning / intelligence | MSCE, JNVST, NMMS, MTSE, AISSEE | Partial (`intelligence`) | Pattern display, step elimination, visual puzzles |
| Science | NMMS, MTSE, Homi Bhabha, SSC, CBSE | No | Labelled diagrams, process steps, experiments |
| Environmental studies | JNVST, Homi Bhabha (book sources) | No | Pictures, observation, cause/effect |
| History / Geography / social science | NMMS, MTSE, SSC, CBSE | No | Timelines, maps (permitted), comparisons |
| General knowledge | AISSEE | No | Fact cards with source citation |
| Drawing | Drawing elementary/intermediate | No | Model drawing steps and rubric (human review) |

Olympiads: IOQM is configured. Other examinations named in the brief are onboarded through the same registry once configured.

## Canonical hierarchy and strategy contract (Sprint 13.1)

Board / examination → academic year / syllabus edition → level → medium → optional paper / section → subject / strand → chapter → topic → subtopic → learning objective. Model optional or nested paper/section and cross-cutting objectives without inventing paper numbers; use shared source references and edition-scoped IDs. Extend D36 syllabus mapping, `exam_registry.py`, `exam_profiles.py`, `syllabus.py` rather than creating a competing registry. Conflicting, inaccessible or unverified evidence blocks exam-aligned claims; use explicit unknowns.

Proposed strategy contract (not implemented): `resolve(profile, objective, medium)` returns a versioned strategy or unsupported; `plan(objective, sources, depth)` returns ordered scene roles, content blocks, source refs, visual intent, narration cues/semantic values, practice format, coverage and warnings; `validate(plan)` returns structured blocking/review/info findings. Strategy has declared language capabilities, prerequisites, supported objective types, approved template/example bank, layout/diagram preferences, applicable rubric dimension anchors and validation rules. A general planner orchestrates strategies and adapter interfaces; it does not inspect exam names or select arithmetic for unknown subjects. Use `arithmetic → maths`, `mental-ability/intelligence → reasoning` only where verified; `language/language-1/language-2` must resolve actual medium/subject; `social-science` resolves history, geography, civics or economics by objective. No implicit English/Marathi substitution.

| Strategy | Teaching sequence / learning objective | Visual + narration intent | Assessment / validation |
|---|---|---|---|
| Mathematics | Meaning → model → worked method → misconception → application | Diagrams, rough work, spoken-value cues | Compute steps/units; verified keys; diverse problem types |
| Marathi | Read complete stanza/passage → vocabulary → contextual meaning → inference | Verified crop, scene/story imagery, phrase highlights; preserve dialect and pronunciation | Source-supported meanings, grammar, stanza order and comprehension |
| Hindi | Read → meanings → sentence/grammar examples → application | Devanagari, context illustration; language-specific speech rules | Grammar/usage and text integrity; reviewed interpretations |
| English | Context → vocabulary/rule → contrasting examples → application | Sentence highlights, optionally pronunciation audio, picture vocabulary | Grammar, context and comprehension; no forced number demos |
| Reasoning | Observe pattern → compare → infer/eliminate → reveal | Figure grids, spatial transformations, timed prompts | Validate unique supported answer and figure geometry; ambiguity flagged |
| Science | Observe → label → explain mechanism → apply / experiment | Labelled processes, original diagrams, safe demonstrations | Scientific terminology, sequence, causal relationships, practical criteria |
| EVS | Observe daily life → relationships → application | Local-context images, cycles, observation charts | Environment facts, source-grounded behavior; exam applicability verified |
| History | Context → events in order → causes/effects → evidence | Timelines, permitted maps/images, narrative cues | Chronology, names, sources, distinguish interpretations |
| Geography | Locate → identify features → process → compare | Permitted map with legend/scale where relevant; diagrams | Location, labels, orientation, source edition |
| Civics | Institution/concept → roles → example → situation | Role/relationship diagrams, case scenarios | Jurisdiction and current syllabus facts with review |
| Economics | Concept → simple model → example → comparison | Tables, graphs or household examples; units | Terminology, units and assumptions; no unsupported current facts |
| General knowledge | Verified dated facts → context → recall | Fact cards and permitted illustrations | Date/authority, outdated facts flagged |
| Drawing | Materials → shapes → construction → refinement → practice | Progressive original sketch steps and close-ups | Proportion, sequence, practical rubric; no invented MCQs |

For all strategies: choose only applicable scene roles and depth; preserve official question order and keys; original or ambiguous assessments require review. Return a clear blocker or `needs_review` rather than a low-quality generic fallback. New subjects use this contract and tests before claiming support.

## Sprint 13.3 strategy/source-mode separation

[Q133-01–08](phase-a/10-sprint-13.3-syllabus-driven-content.md) add a mode eligibility resolver after exam/edition/medium/objective resolution. For `intelligence` / `mental-ability` (alias only when verified), no dedicated textbook is needed in syllabus-based mode with approved bank and supported generator. Resolve per objective, not exam name or broad subject, and keep AI provider independent. Mode C combined-source may mix textbook/exam/rule-bank evidence at beat level; only explicitly non-required textbook is N/A. D36 typed extension proposed: separate official syllabus reference, teaching source or approved authored bank, generated-item/solver proof, actual question/key and asset/review evidence. Preserve legacy page/checksum and actual official question checks. Candidate classification, number/letter series and other IQ generators selected by actual syllabus, not by video title. Initial P5a/b/c Wave 1 with synthetic mechanics fixtures if source unavailable; no qualification without verified evidence. All other strategies and configured subjects still mandatory.

13.4 (see [consolidation](phase-a/11-sprint-13.4-roadmap-consolidation.md)) assigns former R-11.1/2 profile/resource checks before each approved wave, R-11.3 content/coverage in 14, and complete all-exams closure in 18. No standalone Sprint 11. Preserve exact source/edition/subject strategy mapping.
