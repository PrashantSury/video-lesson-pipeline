# Lesson format and figure reference

Moved from [AGENTS.md](../AGENTS.md). Hard rules, including human-only figure verification gates, stay in [AGENTS.md](../AGENTS.md#hard-rules-never-break-these).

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

For a visual on a `text`, `steps`, `mcq` or `practice` slide, add `"figure": "diagram.png"` and put the prepared
PNG in the adjacent `<episode>.assets/` directory. Verify the crop, provenance and reuse terms. Put the
question, options, formulas and explanatory labels in native Unicode fields. A figure edit invalidates the
rendered slide and requires the episode's review and QA workflow.

Figure fields on a lesson slide

* `figure_layout` defaults to `"left"`. Use `"full"` only for a `text` slide with a heading, a prepared PNG,
  no question layout and either no body or a single short caption. The caption uses `@b1`.
  Use `"evidence"` for Design A on an MCQ. Use a provenance-backed PDF crop of one or two
  lines and `ans` line marks. The reveal shows the crop beside open choices, with a theme-colored
  highlight and an arrow for a single correct choice. Existing crop mapping can attach a verified
  crop directive that opts into `"figure_layout":"evidence"`.
* `figure_marks` is a list of objects such as `{"cue":"l1","line":"line-01","style":"highlight"}`.
  Prefer line IDs from the matching provenance sidecar. Never guess coordinates. For a manually
  measured region replace `line` with `"box":[0.1,0.2,0.8,0.3]` relative to the final PNG.
  Each mark uses exactly one of these fields. Use a custom cue in `say`, for example
  `"@l1 Read this line."` or `{"cue":"l1","text":"Read this line."}`. For MCQ and practice slides, a provenance-backed line mark may use `"cue":"ans"`.
  It appears with the answer after the thinking timer, using the selected theme’s highlight color.
* `figure_mark_mode` defaults to `"active"` (latest group only). Use `"accumulate"` to retain earlier
  groups. Marks sharing a cue appear together. Choose `highlight` (default), `underline` or `outline`.
  Per-mark `opacity` must be positive and at most 0.6 for highlights or 1 for strokes.
  Inspect before/after frames. Change rendered slides through the [chunk workflow](../AGENTS.md#fixing-one-slide-chunks).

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
