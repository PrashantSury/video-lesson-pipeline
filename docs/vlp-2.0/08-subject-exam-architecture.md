# 08 — Subject and examination architecture

[Index](README.md)

## Principle

Subject-agnostic and examination-agnostic: paper counts, subjects, syllabus and question patterns come from configuration and official sources, never from code.

## Proposed registries

**Examination Profile Registry** — extends `exam_profiles.py`. One profile per exam level: authority, medium, papers, sections, subjects, question types, sources. Values keep their official source; unknown stays `unknown`.

**Subject Strategy Registry** — extends `sources/subjects/*.yaml`. One strategy per subject family: scene roles, pedagogical templates, preferred layouts, diagram types, validation rules, language rules.

Adding an examination = add `sources/<exam>/exam.yaml` (+ level profiles). No change to renderer, batch processor or stitching engine.

## Configured examinations (from `sources/*/exam.yaml` and level folders on `741b9cc`)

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

Known open issue **S10-05**: edition/profile reconciliation for `jnvst/class-5` and `msce-scholarship/{class-4,class-7}`. Official syllabus requirements were **not** re-verified in this documentation task; earlier audits are in [Sprint 10.2A](../autopilot/sprint-10/10.2A-exam-audit.md) and the [Sprint 11 readiness matrix](../autopilot/sprint-11/EXAM_READINESS_MATRIX.md).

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
