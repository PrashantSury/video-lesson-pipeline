# Offline template lessons

Use this provider when you already have the exact wording for an English or Marathi lesson. It reads local JSON and existing official answer keys. It performs no web search, PDF extraction or model calls. Rendering has its own voice configuration.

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
