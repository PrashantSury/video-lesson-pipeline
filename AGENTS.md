# AGENTS.md: how an AI agent runs this pipeline

> Quality & integration: read and follow [`.agents/skills/vlp-end-to-end-quality-integration/SKILL.md`](.agents/skills/vlp-end-to-end-quality-integration/SKILL.md) before making edits.
> It enforces subject-agnostic educational quality, source integrity, full engine/Dashboard integration, optional LLM orchestration, and output-based verification.

## Mandatory lifecycle integration (all development)

Follow the [permanent five-dimensional integration gate and controlling execution order](docs/vlp-2.0/20-educational-quality-wiring.md#mandatory-lifecycle-integration-and-execution-order--25-dec-2026). Every applicable change must work for new production and existing video upgrades, supported series, shared workflows and lifecycle correctness. Preserve original revisions, reviewed content and human gates. Verify actual callers/consumers and upgrade paths; document justified N/A and runtime evidence before completion. The live NEXT_TASK controls remaining work; historical sprint starts do not override it.


Which job are you doing?

- **Producing an episode:** read "Hard rules" and "The loop for one episode".
- **Developing VLP:** read "Hard rules", then jump to [Development](#development-changing-vlp-itself).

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
pip install -e ".[youtube,sources,dev,orchestration]"
vlp doctor
ruff check src tests && mypy src/vlp && pytest -q   # same as CI
```

## The loop for one episode

```bash
vlp plan     --series S                 # orders episodes; registers them as planned
vlp research --series S EP              # sources/ first; the web only if sources don't cover it
vlp script   --series S EP              # writes a scaffold + EP.brief.md checklist (provider manual)
#   -> you write content/lessons/S/EP.json (see docs/LESSON_FORMAT.md), remove meta.status, run script again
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

## Lesson format and figures

See [docs/LESSON_FORMAT.md](docs/LESSON_FORMAT.md) for slide kinds, `say` cues, and figure fields. The synthetic sample `content/lessons/example/ex01.json` shows every feature.

Human-only figure gates (never break):

Agents may prepare [textbook directives and crops](docs/TEXTBOOK_VISUALS.md) but must never mark
anything verified. Agents must never run verify or reject against real episodes.
Only a human may confirm a crop and its reuse terms in an interactive terminal. A rejection requires
a new crop and fresh verification. Changes to the source, PNG, extraction settings or provenance
invalidate verification. Figure verification never signs off or approves an episode.

Prepare missing proposals with `vlp sources crop --series S EP --pending-only`. Check
`vlp sources figures list --series S EP` and `vlp sources figures preview --series S EP --lines`.
Keep human-owned `.verification.json` files untouched. Preserve the saved plan's slide IDs.
After generation check the figure items in review.md, including the intended slide and reuse terms.

## Where things are

| path | what |
|---|---|
| `config/*.example.yaml` | copy to `channel.yaml` (required for upload), `style.yaml`, `llm.yaml` |
| `content/series/<S>.yaml` | episode list, sources pointer, labels, playlist, per-series style |
| `content/lessons/<S>/<EP>.json` | lessons (gitignored except the example) |
| `sources/<exam>/<class>/<paper>/<subject>/` | the user's material plus `index.json` and `web-research/` (gitignored) |
| `sources/inbox/` | drop folder: `vlp sources ingest` (preview with `vlp --dry-run sources ingest`) files PDFs into the tree above and indexes them |
| `sources/<exam>/exam.yaml` `official_sources` | official sites only (preview with `--dry-run`); only `authority: exam_authority` may file answer-key PDFs; downloads stage in `sources/inbox/fetch-<run-id>/` (`--resume`); key JSON is written only by `vlp sources key` after a human checks the PDF |
| `output/<S>/state.json` | episode states, review items, upload checkpoints. Don't edit it by hand. |
| `output/<S>/<EP>/` | `final.mp4, thumbnail.png, captions.srt, metadata.json, qa.json, review.md, script.md, contact-sheet.png` |
| `src/vlp/` | code; `pipeline.py` orchestrates and `cli.py` is the command line |

If something fails, the message says what to do. The full log is `output/vlp.log`.

## Check reading assets before handoff

Read [Textbook visuals](docs/TEXTBOOK_VISUALS.md). Check review warnings and qa.json _warnings against actual frames. Confirm printed pages, generated citations and any series rights.licence_no with the person. Keep an authored youtube.sources_note intact. Attribution is not permission. Textbook reuse terms are the user's responsibility.


## Development (changing VLP itself)

Must read: this file, [README.md](README.md), [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/NEXT_TASK.md](docs/NEXT_TASK.md). For VLP 2.0 work (P0), also read [docs/vlp-2.0/README.md](docs/vlp-2.0/README.md) the [VLP 2.0 execution plan](docs/vlp-2.0/19-execution-plan.md) and the [VLP 2.0 handoff](docs/vlp-2.0/17-development-handoff.md) before implementing changes. Follow the execution plan's preflight, ordered authorized packages and phase exit gates; use `docs/NEXT_TASK.md` as the live resume pointer. Sprints 11/12 are historical requirements, not active sprints. The next implementation sprint is 14 only after readiness and owner approval.
Read when relevant: [docs/autopilot/sprint-10/REQUIREMENTS.md](docs/autopilot/sprint-10/REQUIREMENTS.md), [docs/autopilot/sprint-10/PROGRESS.md](docs/autopilot/sprint-10/PROGRESS.md), [docs/autopilot/ARCHITECTURE.md](docs/autopilot/ARCHITECTURE.md), [docs/autopilot/DECISIONS.md](docs/autopilot/DECISIONS.md), [docs/autopilot/HANDOVER.md](docs/autopilot/HANDOVER.md) and [docs/dashboard/HANDOVER.md](docs/dashboard/HANDOVER.md). Prior chats are unnecessary.

Verify before and after every change (exactly what CI runs):

```bash
pip install -e ".[youtube,sources,dev,orchestration]"
ruff check src tests && mypy src/vlp && pytest -q
```

Development hard rules:

1. Code wins over docs. Reconcile branch, HEAD, working tree, code and tests with the documented status. Preserve unrelated work.
2. Design first. Explain the business need, walk through the existing flow, then follow [Learn by Building](docs/engineering-learning/README.md): the owner attempts the design before you present alternatives and a focused proposal. Wait for approval before implementing. Never silently expand scope.
3. Only Approved decisions in [DECISIONS.md](docs/autopilot/DECISIONS.md) bind. Do not act on a Proposed decision or settle open architecture yourself.
4. Do not touch `.github/workflows`, exam YAMLs, source PDFs or `sources/` contents unless the approved task says so. Do not move or delete source files.
5. No new dependencies and no mandatory AI/LLM service without an approved decision. Keep processing local-first and deterministic.
6. No completion without evidence. Report the real output of the verify command, explain failures, and never claim a test passed that you did not run.
7. Close the loop. After each part update the ledger, decisions, known issues, learning notes, handover and [docs/NEXT_TASK.md](docs/NEXT_TASK.md).
8. Every human-only gate in "Hard rules" above still applies.

### Sprint 10 branch workflow

Owner-authorised standing workflow: reuse the single `sprint-10` branch for every Sprint 10 part (no per-part branches). When a part is approved and implemented, the verify command passes, and the diff contains only the intended changes: commit, push `sprint-10`, integrate into `main`, then verify both remote refs. Keep working on `sprint-10`. Never force-push; reconcile any divergence instead. This permission covers only the approved part. It does not cover workflows, unapproved scope or any human-only gate.
