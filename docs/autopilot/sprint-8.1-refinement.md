# Sprint 8.1: educational outline refinement

This document compares the Sprint 7 textbook template, Sprint 8 exam-oriented outline and Sprint 8.1 refined outline.
The historical Sprint 8 comparison remains in `sprint-8-outlines.md`.

## Three-lesson comparison

| Metric | Sprint 7 | Sprint 8 | Sprint 8.1 |
|---|---:|---:|---:|
| lesson-0101 total slides | 14 | 11 | Poem stanzas plus source-backed notes; source still required for final regeneration |
| lesson-0201 total slides | 21 | 38 | 21 vocabulary entries grouped by the profile (up to three, 7 slides when all short) |
| lesson-0301 total slides | 19 | 24 | 17 in a synthetic source-backed build: hook, 3 key-point anchors, 2 vocabulary slides, how-it-is-asked, 6 MCQs and revision |
| Vocabulary entries | 6 for lesson-0301 in template | 21/6/0 | Preserved; grouped rather than removed |
| Vocabulary slides | lesson-0301: 6 | lesson-0201: 21 | Lesson 0201: 7 for short entries; lesson-0301: 2 |
| Key-point coverage | Reading fragments | Short-sentence selection | Beginning, middle and ending structural anchors; safe clause splitting; coverage report |
| Important events represented | Some reading content | Rescue event omitted | The rescue remains represented when source extraction is reliable; otherwise the coverage report records the gap |
| Verified MCQs | 0 | 6 vocabulary MCQs | Verified book MCQs plus official-key MCQs; ambiguous/equivalent meanings rejected |
| Question categories | None | Vocabulary only | Vocabulary meaning, official verified questions; unsupported categories reported |
| Language consistency | Marathi source text | Several English headings | Stable internal identifiers; Marathi lesson titles, guidance and question labels |
| Source provenance | Template page text | PDF/printed/paragraph/stanza | Existing fields plus document/checksum/anchor/content/extraction/verification metadata and derived-item references |
| Duplicate content | Repeated reading slides | Repeated lines in places | Duplicate text reported and repeated revision entries deduplicated |
| Validation warnings | Limited | Warnings list | Ready/Ready with warnings/Needs review/Insufficient source content outcomes |

## Representative refinement

### Key event

Source-backed prose selection can now choose:

- the beginning situation,
- a middle development (including the children entering the storm and rescuing the calf),
- the outcome and public recognition.

When a sentence is too long, the implementation tries complete clause boundaries. It never truncates a word or claims a summary not present in the source.

### Vocabulary grouping

```text
शब्द आणि अर्थ

सरावन — श्रावण
मईन्यात — महिन्यात
मोटा — मोठा
```

Every entry keeps its own source provenance; a grouped slide contains a list of derived source references.

### Marathi localisation

```text
महत्त्वाचे मुद्दे
शब्द आणि अर्थ
कवितेविषयी माहिती
परीक्षेत प्रश्न कसे विचारतात?
सराव प्रश्न
उजळणी
अधोरेखित शब्दाचा अर्थ
शब्दसमूहाबद्दल एक शब्द
उताऱ्यावरील प्रश्न
कवितेवरील प्रश्न
```

## Real-source status

The repository contains a real extracted source record and source text for `lesson-0301`, so it can be validated independently.
The present workspace does not contain matching extracted lesson source records or textbook PDF source data for `lesson-0101` and `lesson-0201`.
Accordingly, those two real-lesson comparisons remain outstanding; the implementation and synthetic tests cover the same rules.

## Improvements

- The 21 entries for `lesson-0201` remain available and are grouped rather than silently removed.
- The story outline can represent the beginning, rescue and outcome by structural source anchors.
- Poem material is limited to source-backed title, poet, stanza and refrain information.
- Missing explanations are warnings instead of invented literary meaning.
- Coverage is reported separately from structural paragraph representation.
- Stable content IDs support future changes without using random or timestamp identifiers.

No video rendering behaviour or GitHub workflow was changed.
