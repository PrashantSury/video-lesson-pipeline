# AGENTS.md: how an AI agent runs this pipeline

You can take an exam topic all the way to an upload-ready video with only this repo. Read the
whole file before starting.

## Hard rules (never break these)

1. **No upload without human approval.** Only a person runs `vlp signoff` and `vlp approve`
   (`--by` is their name). Never run either on their behalf, and never edit `state.json` to fake
   it. The CLI asks for the episode ID in an interactive terminal. The human-only
   `VLP_ALLOW_NONINTERACTIVE_APPROVAL=1` override exists for non-interactive use and agents must
   never set it. This is a guard rail. Never pass `--allow-public` unless the person asked for a
   public upload in so many words.
2. **Never public by default.** Leave `default_privacy` as `unlisted` (or `private`).
3. **Never invent answers.** When a question comes from a past paper, set `question_ref` and use
   the answer in `sources/.../answer-keys/`. If `vlp review` says the lesson contradicts a key,
   fix the lesson: the key wins over you, the web and any book. If there is no key, the answer
   stays `needs_review` until a human checks it.
4. **Cite the web.** Every fact you take from the web must come from a research note (with its URL
   and access date) and be listed in that slide's `research_refs` (`W1`, `W2`...). Web facts are
   always `needs_review`.
5. **Never commit secrets, outputs or sources content.** That covers `.env`, `client_secret*.json`,
   tokens, `output/`, PDFs, extracted text and `web-research/`. `.gitignore` covers them; don't
   force-add anything. Don't print keys.
6. **Spoken numbers are words** in languages with `speech_rules.<lang>.forbid_digits` (Marathi by
   default). Digits are fine on screen.

## Autopilot development

For structured offline lessons, use the [template guide](docs/autopilot/TEMPLATES.md).
For Codex, Ollama or hybrid authoring, follow the [provider guide](docs/autopilot/PROVIDERS.md).
Use synthetic test doubles for development. Keep external processing disabled until explicitly authorized for the source material.
Keep input records in the subject's ignored templates folder. Preserve printed option order.
For autopilot work, follow the [development guide](docs/autopilot/README.md).
Reconcile the task checklist and handover with the working tree before editing.
After each meaningful task, update progress and handover with test evidence,
remaining gaps and the next action. Proposed commands are future specifications.
All human-only gates above and below still apply.

## Cold start

```bash
pip install -e ".[youtube,sources,dev]"
vlp doctor                          # fix every FAIL it lists (it prints the fix for your OS)
pytest -q && ruff check src tests   # should pass before you change anything
```

## The loop for one episode

```bash
vlp plan     --series S                 # orders episodes; registers them as planned
vlp research --series S EP              # sources/ first; the web only if sources don't cover it
vlp script   --series S EP              # writes a scaffold + EP.brief.md checklist (provider manual)
#   -> you write content/lessons/S/EP.json (format below), remove meta.status, run script again
vlp review   --series S EP              # fix every ERROR; read output/S/EP/review.md
vlp render   --series S EP              # output/S/EP/final.mp4, thumbnail, captions, contact sheet
vlp qa       --series S EP              # fix every FAIL in qa.json, then re-render
vlp --dry-run upload --series S EP      # show the person exactly what would be uploaded
```

Then stop and tell the person what needs their sign-off, using the `needs_review` list from `vlp review`
or `vlp status`, and ask them to approve. The upload happens only after they approve.

### Videos that already exist (import)

If the person already has finished videos, do **not** re-render them. Import them:

```bash
vlp --dry-run import --series S path/to/upload/     # parent folder: every subfolder, sorted; or a single episode folder
vlp import --series S path/to/upload/
vlp qa --series S                                   # file checks (ffprobe, limits, thumbnail); fix FAILs in the files and re-import
vlp mark-uploaded --series S EP VIDEO_ID            # a video the person already uploaded by hand: skipped from then on
```

Folder per episode: `<ep>.mp4` (or `final.mp4`), optional `thumbnail.png|jpg`, `title.txt`, `description.txt`,
`tags.txt` (comma separated), `captions.srt`, and/or `metadata.json` (`title`, `description`, `tags`,
`needs_review` notes). Imported episodes start at `rendered` with a `needs_review` item that only the person
can sign off, then follow the same `qa -> signoff -> approve -> upload` gate. Changing any file later revokes
the approval. Windows example: `vlp import --series class4-english C:\yt\upload`. Never run `signoff` or
`approve` for them, and never guess a video id for `mark-uploaded`: ask.

### Fixing one slide (chunks)

Each slide is a chunk (`output/S/EP/chunks/NN_id.mp4`). To change one, never re-render the whole episode:

```bash
vlp chunks list   --series S EP                       # ids, status cached/dirty/custom, time ranges
vlp chunks export --series S EP --chunk ID --out DIR   # DIR/NN_ID.json: edit only its "slide" object
vlp chunks apply  --series S EP DIR/NN_ID.json         # validates, writes the lesson, re-renders that chunk, re-stitches
vlp chunks update --series S EP ID --from-file slide.json   # same for one chunk (bare slide JSON works too)
vlp chunks replace --series S EP ID clip.mp4           # person-supplied video in place of the slide
vlp chunks restore --series S EP ID
vlp render --series S EP --chunk ID --no-stitch        # preview just that chunk's MP4
```

PowerShell: the same commands, e.g. `vlp chunks apply --series S EP C:\edit\03_flow.json`. Rules: if `apply` refuses
(validation errors, or "changed after you exported it"), fix that and re-export; do not edit the lesson JSON by hand
around it. Any change to `final.mp4` resets the episode to `rendered`, revoking `qa_passed` and `approved`: run
`vlp qa` again and ask the person to sign off and approve again. Do not run `signoff` or `approve` yourself. Give a
slide `"id": "name"` before using `replace`, so its clip keeps matching if the heading is edited. `render` is
incremental by default; use `--force` only if you suspect a stale cache.

### Research: your own web tool comes first

If you have your own web-search or browse tool, **use it** instead of the built-in keyless search:

1. `vlp research --series S EP --agent` writes `<topic>.request.md` into
   `sources/<exam>/<class>/<paper>/<subject>/web-research/`.
2. Search with your tool. Write `<topic>.md` in that folder, with one block per source:

   ```
   ### W1 <page title>
   - URL: https://...
   - Accessed: 2026-12-09T10:30+05:30
   - Provider: agent
   - Snippet: <what the page actually says, quoted or closely paraphrased>
   ```
3. `vlp research --series S EP --import <that .md>` records it (every finding is `needs_review`).
4. In the lesson, set `"meta": {"research": "<path to the .md>"}` and `research_refs` on slides.

Without your own tool, `vlp research` searches Wikipedia, then DuckDuckGo (and Brave if `BRAVE_API_KEY` is
set), and writes the same files. `--offline` never touches the web; `--web` searches it even if
local sources match. Prefer official sources (board or exam-body sites) and record what they say.
Don't paraphrase a fact into something they don't say.

### Self-review before handing over

* Open `output/S/EP/contact-sheet.png` (one still per slide plus the answer reveal). Look for cut or
  overlapping text, wrong highlights and unreadable colours.
* `qa.json` must pass. `layout.json` must have no `missing_glyphs` and no `overflow`.
  `drawn_symbols` and `fallback_font_chars` are fine.
* Read `script.md` aloud in your head: one idea per phrase, short sentences, natural pauses.

## Lesson format

Lessons are UTF-8 JSON. The synthetic sample `content/lessons/example/ex01.json` shows every
feature.

| key | meaning |
|---|---|
| `id`, `title`, `language` | episode id, display title, default narration language (`mr`, `en`, ...) |
| `header` | `{primary, secondary, footer}` shown on every slide |
| `labels` | on-screen words: `answer`, `option`, `kinds{hook,...}` (defaults are English) |
| `meta` | `generated_by` (`human`, `agent`, `template`, `hybrid`, `codex`, `ollama`, `openai`, `gemini`), `research` (path to research .md) |
| `slides` | list of slides (below); each may have an `id` (lowercase letters, digits, `-`, `_`; unique) that names its chunk |
| `thumb` | `{primary, secondary, badge}` |
| `youtube` | `{title (≤100 chars), intro, tags, hashtags, sources_note}`; description ≤ 5000 **bytes** |

Slide kinds (each needs `say`; `chapter: "label"` on 3+ slides makes YouTube chapters):

| kind | fields | cues for `@` |
|---|---|---|
| `hook` | `title, subtitle, badge` (badge may contain `\n`) | `title` (shows subtitle too), `badge` |
| `steps` | `heading, rows[{pair:[a,b], note, color, circle} or {t, color}], tip` | `r1..rN, tip` |
| `flow` | `heading, steps[{t, color}]` | `r1..rN` |
| `mcq` / `practice` | `tag, q, q2, options[], answer (1-based), why, question_ref{key,q}, research_refs[]` | `q, o1..oN, ans, why` |
| `recap` | `heading, points[], next` | `p1..pN, next` |
| `text` | `heading, body[]` | `b1..bN` |

Agents may prepare [textbook directives and crops](docs/TEXTBOOK_VISUALS.md) but must never mark
anything verified. Agents must never run verify or reject against real episodes.
Only a human may confirm a crop and its reuse terms in an interactive terminal. A rejection requires
a new crop and fresh verification. Changes to the source, PNG, extraction settings or provenance
invalidate verification. Figure verification never signs off or approves an episode.

Prepare missing proposals with `vlp sources crop --series S EP --pending-only`. Check
`vlp sources figures list --series S EP` and `vlp sources figures preview --series S EP --lines`.
Keep human-owned `.verification.json` files untouched. Preserve the saved plan's slide IDs.
After generation check the figure items in review.md, including the intended slide and reuse terms.

For a visual on a `text`, `steps`, `mcq` or `practice` slide, add `"figure": "diagram.png"` and put the prepared
PNG in the adjacent `<episode>.assets/` directory. Verify the crop, provenance and reuse terms. Put the
question, options, formulas and explanatory labels in native Unicode fields. A figure edit invalidates the
rendered slide and requires the episode's review and QA workflow.

Figure fields on a lesson slide

* `figure_layout` defaults to `"left"`. Use `"full"` only for a `text` slide with a heading, a prepared PNG,
  no question layout and either no body or a single short caption. The caption uses `@b1`.
* `figure_marks` is a list of objects such as `{"cue":"l1","line":"line-01","style":"highlight"}`.
  Prefer line IDs from the matching provenance sidecar. Never guess coordinates. For a manually
  measured region replace `line` with `"box":[0.1,0.2,0.8,0.3]` relative to the final PNG.
  Each mark uses exactly one of these fields. Use a custom cue in `say`, for example
  `"@l1 Read this line."` or `{"cue":"l1","text":"Read this line."}`. Keep built-in cues separate.
* `figure_mark_mode` defaults to `"active"` (latest group only). Use `"accumulate"` to retain earlier
  groups. Marks sharing a cue appear together. Choose `highlight` (default), `underline` or `outline`.
  Per-mark `opacity` must be positive and at most 0.6 for highlights or 1 for strokes.
  Inspect before/after frames. Change rendered slides through the chunk workflow above.

On-screen markup: `{{word}}` uses the accent colour and `[[word]]` is highlighted. Colours are `blue, green, red,
orange, purple, black`. Symbols like → ★ ✓ ✗ are fine, because missing glyphs are drawn or substituted. Any
other character no bundled font covers fails review.

`say` items:

* `"@cue text"` reveals element `cue` when the phrase starts. You can stack cues: `"@o1 @o2 text"`.
* Style prefixes (default voice v2): `hook:` `q:` `ans:` `ex:` `n:`, e.g. `"@q q:पण खरं सांगू?|0.8"`. `q:` lifts the last
  two words; a trailing `|0.8` is an explicit pause after the phrase (defaults: q 0.85 s, ans 0.45 s, hook 0.4 s,
  sentence end 0.5 s, otherwise 0.22 s).
* English words are spoken in Devanagari by the Marathi voice. Write English in `say` and `vlp` transliterates it
  (`"translit": {"quokka": "क्वोक्का"}` in the lesson for words not in the built-in map; or write the
  Devanagari yourself). An unknown word fails `vlp review` with its name listed.
* `"en: text"` is read by the same voice in voice v2 (or by the English voice with `translit.mr.mode: voice`), and `"en[rate=-15%,pitch=+2Hz]: text"` adjusts it for
  that phrase. `"[rate=-10%]: text"` does the same in the default language. You can also switch
  inside a phrase after punctuation: `"सोमवार. en: Monday."`.
* `{"text": "...", "lang": "en", "rate": "-10%", "pitch": "-2Hz", "voice": "...", "pause_after": 0.8}`
* `"~1.5"` / `{"pause": 1.5}` is a silent pause. `"~5t"` / `{"timer": 5}` is a thinking timer; every
  question needs one before `@ans`.

Questions from a past paper:
`"question_ref": {"key": "<exam>/<class>/<paper>/<subject>/<YEAR>-<SET>", "q": 21}`.
Without it the question counts as original and needs a human to check the answer.

## Where things are

| path | what |
|---|---|
| `config/*.example.yaml` | copy to `channel.yaml` (required for upload), `style.yaml`, `llm.yaml` |
| `content/series/<S>.yaml` | episode list, sources pointer, labels, playlist, per-series style |
| `content/lessons/<S>/<EP>.json` | lessons (gitignored except the example) |
| `sources/<exam>/<class>/<paper>/<subject>/` | the user's material plus `index.json` and `web-research/` (gitignored) |
| `sources/inbox/` | drop folder: `vlp sources ingest` (preview with `vlp --dry-run sources ingest`) files PDFs into the tree above and indexes them |
| `sources/<exam>/exam.yaml` `official_sources` | catalogs for `vlp sources fetch` (preview with `vlp --dry-run sources fetch --exam E --class C --medium M`): official sites only, `authority: exam_authority` is required to file answer-key PDFs; downloads are staged in `sources/inbox/fetch-<run-id>/` (resume with `--resume`), logged in `<exam>/<class>/provenance.jsonl`; key JSON is only ever written by `vlp sources key` after a human checks the PDF |
| `output/<S>/state.json` | episode states, review items, upload checkpoints. Don't edit it by hand. |
| `output/<S>/<EP>/` | `final.mp4, thumbnail.png, captions.srt, metadata.json, qa.json, review.md, script.md, contact-sheet.png` |
| `src/vlp/` | code; `pipeline.py` orchestrates and `cli.py` is the command line |

If something fails, the message says what to do. The full log is `output/vlp.log`.

## Check reading assets before handoff

Read [Textbook visuals](docs/TEXTBOOK_VISUALS.md). Check review warnings and qa.json _warnings against actual frames. Confirm printed pages, generated citations and any series rights.licence_no with the person. Keep an authored youtube.sources_note intact. Attribution is not permission. Textbook reuse terms are the user's responsibility.


## Engineering continuation through Sprint 11

For development read this entire file, [README](README.md), [roadmap](docs/ROADMAP.md), active sprint [specification](docs/autopilot/sprint-10/REQUIREMENTS.md), [progress](docs/autopilot/sprint-10/PROGRESS.md) and [only active task](docs/autopilot/sprint-10/NEXT_TASK.md). Follow its architecture, decision and handover links. Reconcile branch, HEAD, working tree, code and tests with documented evidence. Preserve unrelated work. Prior chats are unnecessary.

Identify the next approved incomplete task. Explain the business need and walk through the existing flow. Use [Learn by Building](docs/engineering-learning/README.md). Let the owner attempt the design before presenting alternatives and a focused proposal. Wait for owner approval before implementing. Never silently expand scope or decide open architecture. Run relevant tests, explain failures and report actual results. Update the active ledger, decisions, issues, learning notes, handover and next task. Require evidence for completion. Preserve every human-only gate.

## Sprint 10 branch workflow

Reuse the single `sprint-10` branch for every Sprint 10 part. Do not create per-part branches. For each completed part, check the diff and test results, commit only the intended changes, push the shared branch and integrate the completed work into `main`. Push and verify both remote refs. Keep working on `sprint-10`. Reconcile any divergence without force-pushing. Preserve unrelated edits and the design approval process.
