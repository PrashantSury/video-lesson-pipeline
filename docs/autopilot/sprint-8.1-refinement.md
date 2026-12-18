# Sprint 8.1: educational outline refinement

This document compares the Sprint 7 textbook template, Sprint 8 exam-oriented outline and Sprint 8.1 refined outline.
The historical Sprint 8 comparison remains in `sprint-8-outlines.md`.

## Three-lesson comparison

| Metric | Sprint 7 | Sprint 8 | Sprint 8.1 |
|---|---:|---:|---:|
| lesson-0101 total slides | 14 | 11 | 11 from the real PDF; all four stanza opening lines are represented |
| lesson-0201 total slides | 21 | 38 | 23 from the real PDF: 5 key points, 21 vocabulary entries in 7 slides, 6 MCQs and revision |
| lesson-0301 total slides | 19 | 24 | 18 from the real PDF: 5 key points, 6 vocabulary entries in 2 slides, 6 MCQs and revision |
| Vocabulary entries | 6 for lesson-0301 in template | 21/6/0 | Preserved from the book: 21 for lesson-0201, 6 for lesson-0301, none for lesson-0101 |
| Vocabulary slides | lesson-0301: 6 | lesson-0201: 21 | Lesson 0201: 7; lesson-0301: 2 |
| Key-point coverage | Reading fragments | Short-sentence selection | lesson-0101: 4/4 stanzas; lesson-0201: 5/5 stanzas; lesson-0301: 5/9 paragraphs, including beginning, middle and ending |
| Important events represented | Some reading content | Rescue event omitted | Both configured lesson-0301 event markers, including the rescue, are represented |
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

The shared Balbharati Class 4 Marathi textbook PDF is present locally and contains all three chapters. The printed
contents page supplies the poem/prayer labels needed for correct classification; the chapter-page headings omit
those labels. The outlines were regenerated from PDF p.11 (`lesson-0101`), pp.14–17 (`lesson-0201`), and
pp.18–23 (`lesson-0301`):

- `lesson-0101`: 11 slides, four of four stanzas represented, no vocabulary list or practice MCQ; status is
  **Ready with warnings**.
- `lesson-0201`: 23 slides, five of five stanzas, 21 vocabulary entries grouped into seven slides, and six
  book-word-list MCQs; status is **Ready with warnings**.
- `lesson-0301`: 18 slides, five key points, six vocabulary entries grouped into two slides, six book-word-list
  MCQs, and both configured event markers represented; status is **Ready with warnings**.

All three have warnings because the configured April 2026 past questions do not have local verified answer keys.
The PDF remains ignored source material; validation generated no video and did not run review or QA.

## Improvements

- The 21 entries for `lesson-0201` remain available and are grouped rather than silently removed.
- The `lesson-0101` prayer outline now represents all four stanzas by source-backed opening lines.
- The story outline represents the beginning, rescue and outcome by structural source anchors.
- Poem material is limited to source-backed title, poet, stanza and refrain information.
- Missing explanations are warnings instead of invented literary meaning.
- Coverage distinguishes the actual middle stanza from merely having any stanza selected.
- Stable content IDs support future changes without using random or timestamp identifiers.

No video rendering behaviour or GitHub workflow was changed.
