# Offline template lessons

Use this provider when you already have the exact wording for an English or Marathi lesson. It reads local JSON and existing official answer keys. It performs no web search, PDF extraction or model calls. Rendering has its own voice configuration.

## Optional syllabus coverage

Use `templates/<series name>.syllabus.json` alongside the normal episode arrays. Point it at one local numbered syllabus under the subject's `syllabus/` folder. The reader accepts UTF-8 text, Markdown and PDFs with a readable text layer. Keep a reviewed transcription for scans and complex tables. Each objective occupies one numbered line. Use a heading for the topic, a dotted child number for a subtopic and only the weights printed in the syllabus.

```text
Subject weight = 25%
# Geometry
1. Count sides
2. Recognize triangles [10%]
```

This synthetic example deliberately leaves the first objective uncovered.

```json
{
  "source": "course.md",
  "objectives": {
    "2": {
      "requires": ["1"],
      "lessons": {
        "first": {"sides": {"role": "explanation", "source": "demo/books/shapes.pdf", "page": 7}},
        "second": {"example": {"role": "example", "source": "demo/books/shapes.pdf", "page": 8}}
      }
    }
  }
}
```

Lesson keys are configured episode IDs. Slide keys match template record IDs. Use explanation, example, reading, vocabulary, practice or revision. Practice records use the normal official key lookup. Evidence paths are relative to the configured sources root. Use one-based PDF pages or form-feed-separated text pages. Invalid references or prerequisite cycles block generation. The map links evidence to authored teaching text. A person still checks the educational match.

Run the normal template workflow. Planner shows each objective once, the highest current stage and every linked episode's stage. Reviewed means pipeline review passed. Approval and publication still require the existing human workflow. Missing weights remain unknown. Changes to the template, syllabus or linked evidence require regeneration and fresh review.

## Prepare an episode

Choose an episode from your series YAML. Set its topic to the spoken title. The series language controls the introduction, labels and recap. Each record supplies its own narration language. Supply enough material for the series duration target.

Save a UTF-8 JSON array at `<subject directory>/templates/<episode ID>.json`. The subject directory comes from the series sources_root and sources fields, normally `sources/<exam>/<class>/<paper>/<subject>`. Keep the input local. Use a distinct lesson output path for each episode.

This example can run without an answer key.

```json
[
  {
    "kind": "vocabulary",
    "id": "brook",
    "word": "Brook",
    "meaning": "A small stream.",
    "language": "en"
  },
  {
    "kind": "reading",
    "id": "walk",
    "heading": "A walk by the brook",
    "body": ["We crossed a small bridge.", "A brook flowed beneath it."],
    "language": "en"
  }
]
```

For an exam slide, use the [synthetic question](../../tests/fixtures/template_questions.json) as a format example. It has no real answer key. A single array can mix all three record types.

| Record | Required fields in addition to id and language | Optional fields |
|---|---|---|
| mcq (default kind) | key, q, prompt, options | why, proposed_answer |
| vocabulary | word, meaning | figure |
| reading | heading, body (array of lines) | figure |

- Use en or mr. Each ID must be a unique lowercase slide slug of up to 40 characters. Reserve hook and recap. The plan preserves IDs when reordered.
- Supply at least two distinct options in printed order. Use a positive integer for q. The key `exam/class/paper/subject/2025-A` selects `<sources_root>/exam/class/paper/subject/answer-keys/2025-A.json`. Each key and question pair may occur once.
- A single valid one-based official option wins over proposed_answer. If the key is missing, malformed, ambiguous or out of range, generation stops with a review reason. No answer is guessed. Resolve the source issue and rerun. An unanswered draft is never saved as a completed lesson.
- Supply why only when you have an explanation. Check it against the official answer during review. Web-derived material requires the separate research and citation workflow in [AGENTS.md](../../AGENTS.md). The template input has no web citation fields.
- Write Marathi spoken numbers in words, including the title. For unknown English words provide a pronunciation in the style's translit.mr.words map. The same text is used on screen and in speech.
- A figure must name a PNG in the existing verified inventory for that exact slide. Follow [textbook visuals](../TEXTBOOK_VISUALS.md). Planning preserves existing directives. Only a person can verify a figure or its terms.

## Generate and check

Replace S and EP with your series and episode IDs. The template provider is local even without --offline. Manual remains the default unless you change config/llm.yaml.

```powershell
vlp plan --series S
vlp script --series S EP --provider template --plan-only
# Inspect the adjacent EP.slide-plan.md and move whole middle slide entries if needed.
vlp script --series S EP --provider template --use-plan
vlp review --series S EP
```

Keep hook first and recap last. Order follows IDs in the file. Edit content in the JSON array. To skip the plan file and generate directly in array order, use `vlp script --series S EP --provider template --offline` instead of both script commands.

Successful regeneration replaces the lesson and saves the previous copy as EP.previous.json. Back up authored edits separately before regeneration. Existing youtube.sources_note is retained. For a rendered episode use the [chunk workflow](../../AGENTS.md) for individual slide changes.

Check the template_script review item, question references, answer reveals and supplied text. Each question gets a five-second timer. Recap uses the first three records. Chapter labels remain in the lesson. Template metadata groups short slides so that chapter starts are at least ten seconds apart. Fewer than three qualifying chapters means no published timestamps.

```powershell
vlp render --series S EP --tts silent
vlp qa --series S EP
```

Silent TTS is for offline testing. Use the intended voice for a production render and repeat QA. A short example may fall below the series duration minimum. Review script.md, contact-sheet.png, work/layout.json and qa.json. Human review and approval still apply.

---

## Sprint 9 exam-prep Lesson JSON (`schema_version: 2`)

From Sprint 9 onward, textbook episodes linked to a valid exam profile and subject profile use `vlp.exam_lesson` automatically when **Make videos** is clicked on the Planner (or via `vlp script --series S EP --provider exam_prep`).

### Backward compatibility (`schema_version: 1` and `2`)

* Legacy v1 lesson JSON files (including files omitting `schema_version`) continue to load, validate, and render without changes.
* Unsupported `schema_version` values fail validation clearly with `unsupported lesson schema version`.
* Generated exam-prep lessons set `"schema_version": 2`, `"meta.generated_by": "exam_prep"`, and `"meta.lesson_origin": "auto_exam_prep"`, and omit hardcoded `"theme"` so `Pipeline.theme()` resolves `series -> style -> chai_hybrid` dynamically (visual theme changes re-render chunks without invalidating Lesson JSON).
* Slide identifiers are cleanly separated:
  * `id`: short renderer/chunk-compatible slide identifier (`<= 40` characters, sequential per rendered slide).
  * `content_id`: authoritative Sprint 8.3 stable content identity (`item.slide_id` / `extra["content_id"]`), invariant when unrelated slides are inserted or reordered. If one outline item splits into multiple slides (e.g. `quick_revision`), each child receives a deterministic local `content_id` (`<parent_content_id>:part-<NN>-<hash8>`) and preserves `"parent_content_id"` pointing to the original outline item's stable `content_id`. Duplicate `content_id` values fail conversion and validation.
  * `outline_slide_id`: positional outline item reference (`item.id`), preserved alongside `parent_content_id` (when split) for traceability.
* Existing `manual`/`human`/`agent` authored lessons and `approved`/`uploaded`/`imported` episodes are preserved and never silently overwritten. Previous auto-generated drafts are backed up to `output/<series>/<ep>/previous-lesson.json` before atomic replacement.

### Synthetic Sprint 9 schema v2 example

```json
{
  "schema_version": 2,
  "id": "demo-01",
  "slug": "demo-01",
  "title": "Sample Chapter",
  "language": "mr",
  "header": {
    "primary": "MSCE Scholarship — Class 4",
    "secondary": "Sample Chapter",
    "footer": "MSCE Scholarship — Class 4 • Marathi"
  },
  "labels": {
    "answer": "उत्तर",
    "option": "पर्याय"
  },
  "slides": [
    {
      "id": "s01-hook",
      "content_id": "demo-01:hook:1a2b3c4d5e6f",
      "outline_slide_id": "demo-01-hook-01",
      "section_id": "hook",
      "section_title": "प्रास्ताविक",
      "narration_kind": "copied_slide_text",
      "narration_is_explanation": false,
      "kind": "hook",
      "title": "Sample Chapter",
      "badge": "आजचा पाठ",
      "chapter": "प्रास्ताविक",
      "estimated_seconds": 6.4,
      "provenance": {
        "document_id": "sample-book",
        "source_path": "sources/boards/example/sample.pdf",
        "checksum": "sha256-of-pdf",
        "pdf_page": 1,
        "printed_page": 1,
        "location_precision": "exact",
        "verification_status": "source_text"
      },
      "say": [
        "@title hook:Sample Chapter|0.4",
        "@badge hook:आजचा पाठ|0.4"
      ]
    },
    {
      "id": "s02-mcq",
      "content_id": "demo-01:practice_mcqs:9f8e7d6c5b4a",
      "section_id": "practice_mcqs",
      "section_title": "सराव प्रश्न",
      "narration_kind": "copied_slide_text",
      "narration_is_explanation": false,
      "kind": "mcq",
      "q": "'शब्द' या शब्दाचा अर्थ काय?",
      "options": ["अर्थ १", "अर्थ २", "अर्थ ३", "अर्थ ४"],
      "answer": 1,
      "answer_text": ["अर्थ १"],
      "origin": "book's word list",
      "thinking_seconds": 6,
      "chapter": "सराव प्रश्न",
      "estimated_seconds": 19.2,
      "provenance": {
        "document_id": "sample-book",
        "pdf_page": 2,
        "printed_page": 2,
        "location_precision": "exact",
        "verification_status": "source_text",
        "derived_from": ["demo-01:textbook-vocabulary:abcd1234"]
      },
      "say": [
        "@q q:'शब्द' या शब्दाचा अर्थ काय?|0.55",
        "@o1 n:पर्याय एक: अर्थ एक|0.3",
        "@o2 n:पर्याय दोन: अर्थ दोन|0.3",
        "@o3 n:पर्याय तीन: अर्थ तीन|0.3",
        "@o4 n:पर्याय चार: अर्थ चार|0.3",
        {"timer": 6},
        "@ans ans:बरोबर उत्तर पर्याय एक, अर्थ एक.|0.5"
      ]
    }
  ],
  "meta": {
    "schema_version": 2,
    "generated_by": "exam_prep",
    "lesson_origin": "auto_exam_prep",
    "exam_profile_id": "msce-scholarship-class-4",
    "exam_profile_version": 1,
    "subject_profile_id": "marathi",
    "learning_objectives": ["महत्त्वाचे मुद्दे ओळखणे"],
    "quality_gate": {
      "status": "Ready with warnings",
      "status_code": "ready_with_warnings",
      "usable": true,
      "warnings": []
    },
    "stats": {
      "slide_count": 2,
      "mcq_count": 1,
      "estimated_seconds": 25.6,
      "duration_note": "26 sec — Available source content is concise. Nothing was added just to increase the length.",
      "duration_short_justified": true,
      "thinking_seconds": 6
    },
    "input_digest": "sha256-of-inputs"
  }
}
```

Verified official multiple-answer questions retain `"answer": [1, 3]` alongside `"question_ref": {"key": "<exam>/<class>/<paper>/<subject>/<YEAR>-<SET>", "q": 5}` and highlight all accepted options only after `@ans`.

## Sprint 10 image assignments for exam-prep lessons

The existing version 1 figure directive keeps its unique `id`, PNG `name`, source path,
one-based PDF `page` and optional printed textbook label `printed_page`. A PDF
`bbox` is [left, top, right, bottom] in displayed-page points (72 per inch),
measured from the top left, with y increasing downwards. The adjacent PNG
provenance records the measured box and SHA-256 of the source and PNG.
When the source actually identifies a passage, a directive can also specify
a positive integer `paragraph` or `stanza`, or a nonempty `region` string.
Changing a directive changes the crop evidence. Keep the existing `slide`
slug for compatibility with saved plans and verification history.

For exam-prep lessons, `meta.image_assignments` is an optional object keyed
by crop ID. Each record stores `mode` (auto, manual, removed), `target` (stable
child content_id or empty), `method`, `reason`, `warning`, PNG `name` and fingerprints
for slide content, source and evidence. A changed target stays recorded for
review. Only eligible verified records generate slide `figure` and `mapped_crop`
fields. These fields are derived on regeneration. Existing authored figures
remain independent. No schema version change is required.

In Planner, open Lesson images. Review the source, suggestion and preview.
Use Assign to a slide or Move to another slide, choose the section and text,
and save. Remove assignment keeps the image off slides until you choose
another target or return to automatic matching. One image fits each supported
slide. Resolve conflicts by moving an image. Draft previews are local and
do not verify reuse rights. Direct crops lack a verifiable directive and
remain preview-only. Follow [Textbook visuals](../TEXTBOOK_VISUALS.md)
for human crop verification. Repeat review, QA and human approvals after rendering.
