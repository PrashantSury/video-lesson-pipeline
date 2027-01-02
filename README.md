# video-lesson-pipeline (`vlp`)

Turn exam-prep lessons into narrated whiteboard videos (Marathi, English or any language with
a voice), check them automatically, and upload them to YouTube only after a human approves.

## Local workspace accounts

After installing this branch's dependencies, run these commands from the project root
in a private terminal. Replace the email with the owner’s address.

```powershell
vlp access owner@example.org --plan founder
vlp autopilot dashboard
```

Open `http://127.0.0.1:8765/account`. Add the printed setup key to a TOTP
authenticator. Enter the invitation code, current authenticator code and a new
password of at least 15 characters. Invitations expire in 24 hours. The email is
an account identifier. VLP does not send email. Deliver team invitations and setup
keys privately. The operator can reset a lost password or authenticator with
`vlp access owner@example.org --recover`. This invalidates all sessions for that user.

Each project is one workspace. Existing projects retain their local Dashboard
until initialized. Keep the project directory private, including the hidden
`.vlp-access.sqlite` database, its sidecars and `.vlp-access.enabled` marker.
Back them up together with the Dashboard stopped. The database contains authenticator
secrets. Use OS access controls and encrypted storage. Direct CLI and filesystem
access are trusted operator privileges. Keep VLP on loopback. Do not expose it
through a proxy or use this local mode for hosting untrusted tenants.

| Plan | Active team including owner | Viewers | Monthly credits | Daily credits | Batch |
|---|---:|---:|---:|---:|---:|
| free | 1 | 0 | 3 | 1 | 1 |
| individual | 1 | 5 | 30 | 5 | 5 |
| professional | 5 | 25 | 150 | 20 | 25 |
| institute | 25 | 250 | 750 | 100 | 100 |
| founder | Unlimited | Unlimited | Unlimited | Unlimited | 100 |

For custom limits, use `--plan enterprise --limits 40 300 1000 120 50`
for 40 team members, 300 viewers, 1,000 monthly credits, 120 daily credits
and batches of 50. To change an existing plan, run
`vlp access owner@example.org --set-plan --plan professional`.
Plan changes revoke active sessions and retain usage history.

Active invitations occupy seats. Suspension revokes sessions and frees a seat.
Individual limits of zero share the workspace allowance. The account portal reserves
one credit per episode, releases failed or skipped episodes, and reconciles against
the actual MP4 duration when the workspace is opened or another batch is requested.
Each started ten minutes costs one credit. Longer videos can take usage above the
initial reservation. Further jobs are blocked when the allowance is exhausted.
Periods use UTC and the reservation date. No billing or provider spending cap is applied.

Owners manage memberships and view audit history. Admins invite scoped creators,
reviewers and viewers. Owners, admins and creators can manage lesson topics and
submit Planner jobs. Reviewers can inspect production outputs and record comments.
Viewers and publishers see approved or uploaded videos. Publishing requires the
existing explicit Dashboard enablement, human approval and upload confirmation.
Only the founder owner can open the full legacy Dashboard. Local operator commands
and legacy founder controls are outside portal quota accounting.

Use a comma-separated list of series IDs or curriculum rules for each member.
For example, `demo-exam/class-5/*/reasoning/mr` matches Marathi reasoning across
all papers of that class and exam. Rules match the configured exam, class, paper,
subject and language exactly. A single `*` grants every series.

## Production workflow

```
plan → research → script → review → render → qa → (human) signoff + approve → upload

already-made videos: import → qa → (human) signoff + approve → upload
fix one slide:      chunks export → edit → chunks apply (re-renders just that chunk) → qa → approve
```

* **Your sources first, then the web.** Put your own syllabus, books, previous papers and
  official answer keys in `sources/`. When they don't cover a topic, `vlp` searches the web
  (Wikipedia and DuckDuckGo, no key needed; Brave with a key). It saves every finding with its URL and
  access date and marks it `needs_review`.
* **Never invents answers.** Answers are checked against official keys, and a contradiction is
  an error. An answer without a key, and every web-derived fact, needs a human sign-off before
  the episode can be approved.
* **Approval-gated, duplicate-safe uploads.** States are `planned → scripted → reviewed → rendered →
  qa_passed → approved → uploaded`. `vlp upload` only touches `approved` episodes whose video is the
  exact file that was approved. `--limit` never bypasses that. The default privacy is unlisted.
  `madeForKids` has no default: you must set it. Uploads resume after a crash, and an uploaded
  episode is frozen, so regenerating it can't upload a duplicate.
* **Works on Windows, macOS and Linux.** Text shaping for Devanagari and other complex scripts uses
  HarfBuzz from pip wheels, so you don't need any DLLs. Run `vlp doctor` to check everything.

Nothing from any textbook or exam is included. The repo ships one **synthetic** sample lesson
(`content/lessons/example/ex01.json`) and a made-up demo answer key (`examples/demo-sources/`).

For structured question papers, vocabulary and reading lessons, follow the
[offline template guide](docs/autopilot/TEMPLATES.md). This script provider needs no API key.
Use [Codex CLI or Ollama](docs/autopilot/PROVIDERS.md) for optional explanations, Marathi narration or full lesson authoring.

## Setup

New to the project? Start with the [newcomer guide](docs/GETTING_STARTED.md) for a hands-on
walkthrough from source PDFs to YouTube, including how to [preview and choose a slide theme](docs/GETTING_STARTED.md#4-preview-and-choose-a-slide-theme). See [How the pipeline works](docs/PIPELINE.md) for
diagrams of how files move through the repo, how slides become video, and how approval works.

You need Python 3.11+, FFmpeg and Git.

### Windows (PowerShell)

```powershell
winget install -e --id Python.Python.3.12
winget install -e --id Gyan.FFmpeg
winget install -e --id Git.Git
# close and reopen PowerShell so the new PATH is picked up, then:
python --version; ffmpeg -version | Select-Object -First 1

git clone <your-repo-url> video-lesson-pipeline
cd video-lesson-pipeline
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
# if that is blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned   (then run Activate again)
python -m pip install -U pip
pip install -e ".[youtube,sources]"
vlp doctor
Copy-Item config\channel.example.yaml config\channel.yaml
notepad config\channel.yaml      # set made_for_kids: true/false, your handle, privacy
```

On Windows, Pillow usually has no `raqm`, so `vlp` shapes text with **HarfBuzz + FreeType** from
pip (`uharfbuzz`, `freetype-py`). This is the default and needs nothing else. `vlp doctor` shows
`using harfbuzz`. If you prefer Pillow's raqm, put `fribidi-0.dll` next to Pillow (see Pillow's
docs) and set `text.backend: raqm`. Both backends produce the same conjuncts (क्ष, द्व, श्री);
the tests check this.

### macOS

```bash
brew install python@3.12 ffmpeg git
git clone <your-repo-url> video-lesson-pipeline && cd video-lesson-pipeline
python3.12 -m venv .venv && source .venv/bin/activate
pip install -U pip && pip install -e ".[youtube,sources]"
vlp doctor
cp config/channel.example.yaml config/channel.yaml && open -e config/channel.yaml
```

### Ubuntu / WSL

```bash
sudo apt update && sudo apt install -y python3 python3-venv ffmpeg git
git clone <your-repo-url> video-lesson-pipeline && cd video-lesson-pipeline
python3 -m venv .venv && source .venv/bin/activate
pip install -U pip && pip install -e ".[youtube,sources]"
vlp doctor
cp config/channel.example.yaml config/channel.yaml && nano config/channel.yaml
```

Optional extras: `.[openai]` and `.[gemini]` add LLM script writers (keys go in `.env`; see
`.env.example`). `.[sources]` adds PDF extraction (PyMuPDF) and OCR (needs the Tesseract program;
`winget install UB-Mannheim.TesseractOCR`, `brew install tesseract tesseract-lang`, or
`apt install tesseract-ocr tesseract-ocr-mar`). `.[dev]` adds pytest, Ruff and mypy.
On Windows, tick Marathi under “Additional language data” in the Tesseract installer (or copy
`mar.traineddata` into `C:\Program Files\Tesseract-OCR\tessdata`); set `VLP_TESSERACT` if it is installed elsewhere.
Lessons built from a textbook use OCR only for pages whose text layer is damaged or missing.

## Try the sample (no keys, no uploads)

```bash
vlp plan   --series example
vlp script --series example ex01      # validates the lesson
vlp review --series example ex01      # checks answer keys; lists needs_review items
vlp render --series example ex01      # edge-tts voices, music, slides -> output/example/ex01/final.mp4
vlp qa     --series example ex01      # qa.json + contact-sheet.png
vlp status --series example
```

Add `--tts silent` to `render` if you are offline. Open `output/example/ex01/contact-sheet.png`
for a one-glance check of every slide.

## Slide themes

Run `vlp themes` to list the available themes, or `vlp themes --preview themes.png` to compare
them visually before rendering. Open `themes.png` and use the name printed on your chosen tile.

The default theme is **`chai_hybrid`** (set `theme:` in `config/style.yaml`, a series or a lesson): **ChaiCode Dark** (warm
near-black, faint amber glow and hex lattice, white Mukta headlines, hairline cards, pale-cream highlight) for title,
concept/rule (`steps`) and summary (`recap`) slides, and **ChaiCode Warm Light** (cream paper, charcoal text, soft cream
highlight pills) for step-by-step (`flow`), `mcq`, `practice` and `text` slides. A slide can force a mode with
`"mode": "dark"` or `"mode": "light"`. Thumbnails use the Dark look. `chai_dark` / `chai_light` use one mode for every
slide; the legacy `whiteboard` and `cards` themes are unchanged. `[[x]]` marks the one highlighted phrase in a block.
The dark/light backdrops are rendered once and cached. These themes draw a `03 / 08` counter and progress bar, so a
chunk's hash includes its position (inserting a slide re-renders the slides after it).

More looks, all selectable by name (shared layouts, Mukta text, vector arrows):

| theme | look | good for |
| --- | --- | --- |
| `forest_study` | forest green, ivory text and yellow emphasis | grammar and teacher-led explanations |
| `clear_sky` | white and blue with cool highlights | worked examples |
| `lilac_notes` | lavender paper, plum ink and rose highlights | reading and vocabulary |
| `exam_focus` | midnight navy and bright cyan | timed practice and revision |
| `masterji` | warm dark, orange underline under the `[[key phrase]]`, curved hand-drawn arrows, slashed-out wrong options | worked examples, MCQ elimination |
| `amber_glow` | black-amber canvas, warm halo and orbit line, glowing amber-gold cards | exam tricks, maths shortcuts |
| `editorial_cream` | cream paper, terracotta watercolour washes, navy ink, terracotta badges | grammar, reading passages |
| `classroom` | periwinkle canvas, indigo header banner, white cards, pastel pills | Class 4-5 MSCE / JNVST |
| `workbook` | light grid paper, blue ink and yellow highlights | illustrated reading comprehension and worked exam examples |
| `neon_blue` | cyber-navy canvas with light streaks, glowing cyan frames | science, mental ability |
| `chalkboard` | green board with chalk dust, double chalk frame, chalk-yellow underlines | maths, grammar |
| `glass_purple` | purple-magenta gradient waves, frosted glass cards, neon-pink accents | Class 8-10, tech topics |

Which theme a video uses (most specific wins): `vlp render ... --theme <name>` (also on `vlp review` and the
`vlp chunks` commands) > `"theme"` in the episode JSON > `theme:` in the series file > `theme:` in `style.yaml` >
`chai_hybrid`. An unknown name is an error that lists the valid ones. The theme is part of every chunk's hash, so
switching themes never reuses stale chunks. `vlp themes` lists them all; `vlp themes --preview themes.png
[--scene hook|steps|flow|mcq|practice|recap|text]` renders one labelled contact sheet of every theme.

## Edit one slide without redoing the episode (chunks)

Every slide is a **chunk**: its own playable MP4 in `output/<series>/<ep>/chunks/01_hook.mp4`, `02_steps.mp4`, ... plus
`chunks/manifest.json` (hash, start/end, duration, frames, custom or generated). `vlp render` is incremental: a chunk is
reused when its hash (slide JSON, header/labels/theme, voice/pause/video style, TTS provider, vlp version) is unchanged
and its MP4 exists. Only the changed chunks are rendered; then `final.mp4` is **stitched** by stream copy
(`ffmpeg -f concat -c:v copy`, no re-encode of the picture) and the whole episode's sound is rebuilt in one go: voice, one
continuous music bed and a two-pass -14 LUFS normalisation over the full length, so the volume is the same across chunk
boundaries. Captions, chapters, `metadata.json` timings and the contact sheet are regenerated on every stitch. Every
slide starts and ends on a whole video frame, so a chunk's length depends only on that slide: editing one slide
moves the later ones in time but does not re-render them. A chunk MP4 has the slide's own narration for previewing;
the final mix is built from the whole episode. Give a slide an `"id": "my-slide"` (lowercase, digits, `-`, `_`) to
pin its name, otherwise it is `<kind>-<title slug>`.

```bash
vlp chunks list   --series example ex01                      # index, id, type, time range, cached/dirty/custom, path
vlp chunks export --series example ex01 --chunk flow         # -> output/example/ex01/chunks/json/03_flow.json
#   edit the "slide" object in that file (a person or an AI agent), then:
vlp chunks apply  --series example ex01 output/example/ex01/chunks/json/03_flow.json
vlp chunks update --series example ex01 flow --from-file fixed-slide.json   # same, one chunk by id or index
vlp chunks replace --series example ex01 flow my-clip.mp4    # your own video instead of the generated slide
vlp chunks restore --series example ex01 flow                # bring the generated slide back
vlp render --series example ex01 --chunk flow --no-stitch    # just (re)make that chunk's MP4 to preview it
vlp render --series example ex01 --force                     # ignore the cache and redo every chunk
```

`apply` checks the edit first (the same validation and answer-key review as `vlp review`; nothing is written if it
fails, or if the slide changed in the lesson after you exported it, unless `--force`), writes the lesson JSON
atomically, then re-renders only the changed chunk and re-stitches. `--no-render` only writes the lesson; `--no-stitch`
re-renders the chunk but keeps the old `final.mp4`. `replace` transcodes any clip to the episode's size (padded
with white), fps, pixel format and encoder settings, uses the clip's own sound in the final mix (silence if it has
none) and shows no captions for it. PowerShell (Windows) is the same, with Windows paths:

```powershell
vlp chunks export --series example ex01 --chunk flow --out C:\edit
vlp chunks apply  --series example ex01 C:\edit\03_flow.json
vlp chunks replace --series example ex01 flow C:\clips\intro.mp4
```

**Safety:** any change to `final.mp4` (edit, replace, restore or re-render) puts the episode back at `rendered` and
revokes `qa_passed` and `approved`, so nothing edited can be uploaded without a fresh `vlp qa`, sign-off and
`vlp approve`. A chunk edit also changes the lesson, which re-runs the automated review; sign-offs for unchanged
review items are kept. Uploaded episodes are frozen and refuse chunk edits.

## Your own exam

```bash
# easiest: drop PDFs into sources/inbox/, preview, then file + index them
vlp --dry-run sources ingest
vlp sources ingest

# or fetch missing official material (catalog pages declared in sources/<exam>/exam.yaml; see sources/exam.example.yaml)
vlp --dry-run sources fetch --exam my-exam --class class-5 --medium marathi    # preview: no download, no write
vlp sources fetch --exam my-exam --class class-5 --medium marathi --index        # [--paper --subject --year --kind]

# or create the folders yourself and copy PDFs in by hand
vlp sources init --exam my-exam --class class-5 --papers paper-1,paper-2 --subjects marathi,maths
# copy your PDFs into sources/my-exam/class-5/paper-1/marathi/{syllabus,books,previous-papers,answer-keys}/
vlp sources index my-exam/class-5/paper-1/marathi            # add --ocr --ocr-lang mar for scans
vlp sources key   my-exam/class-5/paper-1/marathi --year 2026 --set A --answers "1:2 2:4 3:1/3"
```

Then copy `content/series/example.yaml` to `content/series/<name>.yaml`, point its `sources:` at
your folder, list your episodes, and run `vlp research`. Lessons go in `content/lessons/<name>/`.
They follow the format in [docs/LESSON_FORMAT.md](docs/LESSON_FORMAT.md), which an AI agent or you can write
directly. Everything under `sources/` except the READMEs and the config YAML (`exam.yaml`, `class.yaml`, `paper.yaml`, `regions.yaml`) is gitignored. Your lessons and `output/`
are gitignored too.

## Textbook figures

Start with [the figure guide](docs/TEXTBOOK_VISUALS.md) to create a directive file and inspect a page.
Replace S and EP with your series and episode IDs.

```powershell
vlp sources page-image --series S EP --pdf "books/demo.pdf" --page 2
vlp --dry-run sources crop --series S EP --all
vlp sources crop --series S EP --pending-only
vlp sources crop --series S EP --retry-failed
vlp sources figures list --series S EP
vlp sources figures preview --series S EP --lines
```

A person reviews the original page and reuse terms before using `sources figures verify` or
`sources figures reject` in a terminal. Planned generation can use only current verified crops.
Every placed figure still needs episode review.

## Voice

Defaults are the approved "voice v2": one conversational Marathi voice (edge-tts Aarohi, **+21% rate,
-30 Hz pitch**), with English spoken in Devanagari by that same voice. All of it lives in
`config/style.yaml` (see `config/style.example.yaml`, which spells out every default).

**Styles.** Prefix a phrase with a style to add rate/pitch offsets: `hook:` (+4%, +10 Hz, energetic),
`q:` (rhetorical question; its last two words get a +26 Hz lift), `ans:` (-6%, +14 Hz), `ex:` (-12%,
for an example or English word) and `n:` (default). **Pauses.** Each segment owes a pause after it:
`q` 0.85 s, `ans` 0.45 s, `hook` 0.4 s, 0.5 s after `. ! ? ।`, 0.22 s otherwise. A trailing `|0.8`
overrides it, `~1.2` is a silent pause and `~5t` a 5 s on-screen thinking timer. `pauses.scale` (or a
lesson's `voice_cfg.pause_scale`) scales them all.

```json
"say": ["@title hook:नमस्कार मित्रांनो!|0.4", "@q q:पण खरं सांगू?|0.8", "ans:सोप्पं होतं ना!", "ex:book", "~5t"]
```

**English in Marathi.** Slides keep the English, but the *spoken* text is written in Devanagari
("book" -> "बुक", the letter "w" -> "डब्ल्यू") using a transliteration map (`translit.mr` in the style,
built-in map `assets/translit/en-mr.json`; extend it with `words:`, your own JSON map files, or a
lesson's `"translit": {"word": "देवनागरी"}`). A word with no spoken form fails review and QA
(`no_untransliterated_english_in_speech`) instead of being mispronounced. Prefer the old behaviour
(`en:` phrases read by an English voice)? Set `translit.mr.mode: voice`. A lesson can also set
`voice_cfg` (`voice`, `rate`, `pitch`, `lift`, `pause_scale`), e.g. the male alternative
`{"voice": "mr-IN-ManoharNeural", "rate": 10, "pitch": 24}`. Another language works the same way
(`translit.hi`, ...).

Per-phrase overrides still work: `"en[rate=-15%]: Monday."` or
`{"text": "हळू वाचा", "rate": "-20%", "pitch": "-2Hz", "pause_after": 0.8}`. The default provider is
edge-tts (free). Google Cloud TTS and ElevenLabs are available with keys (`provider: google` or
`elevenlabs`). Clips are cached by voice, rate, pitch, style, lift and text, so changing any setting
re-synthesises exactly what changed.

## Import an editable lesson or add narration

In the dashboard Planner, expand an empty episode. Select a finished [lesson JSON](docs/LESSON_FORMAT.md)
with the same episode ID and all its referenced still PNGs together (3 MiB total). Choose **Import workspace**,
then **Check lesson**. The import leaves existing files untouched. Keep research notes and figure verification
local. A finished MP4 alone cannot supply editable slides.

Use **Make videos** for a silent preview. To add speech, expand the preview and choose **Generate audio**.
Confirm only if the narration may go to Edge online. VLP reuses matching local speech, rebuilds affected slides
and runs QA. Review and approval remain human steps.

## Import videos you already made

Already have finished videos (made by another tool, or by hand)? Import them and they go through the
same gate as everything else: QA, `signoff`, `approve`, then `upload`. Nothing is re-rendered, and
nothing is ever approved for you.

Layout, one folder per episode (the folder name is the episode id):

```
upload\ep11-singular-plural\
    ep11-singular-plural.mp4      (or final.mp4, or the only .mp4 in the folder)
    thumbnail.png                 (or .jpg; optional)
    title.txt  description.txt  tags.txt     (tags: comma separated)
    captions.srt                  (optional)
    metadata.json                 (optional, instead of or next to the text files:
                                   {"title", "description", "tags", "needs_review": ["check Q3"]}; a text file wins)
```

Windows PowerShell (copy `content\series\imported.example.yaml` to `content\series\class4-english.yaml` first and set
`name: class4-english` and your playlist):

```powershell
vlp --dry-run import --series class4-english C:\yt\upload          # preview: nothing is written
vlp import --series class4-english C:\yt\upload                    # every subfolder, sorted; or one folder
vlp mark-uploaded --series class4-english ep01-punctuation dQw4w9WgXcQ   # videos you uploaded by hand
vlp qa --series class4-english                                     # ffprobe + file checks, writes qa.json
vlp status --series class4-english
vlp signoff --series class4-english ep11-singular-plural --by "Prashant Suryawanshi" --all
vlp approve --series class4-english ep11-singular-plural --by "Prashant Suryawanshi"
vlp --dry-run upload --series class4-english
vlp upload --series class4-english --limit 1
```

* **Imported episodes enter at `rendered`** with one open review item ("a person must watch it and check the
  answers"); any `needs_review` notes in `metadata.json` become items too. `vlp qa` checks resolution (16:9, at
  least 720p), duration, an audio track, the loudness (reported; set `qa.import_enforce_loudness: true` to
  fail on it), title (100 characters), description (5000 **bytes**), tags (500 characters), thumbnail
  (16:9, at least 1280x720, at most 2 MB) and that captions fit inside the video.
* **A changed file needs re-approval.** The video's SHA-256 and a fingerprint of the title, description, tags,
  thumbnail and captions are stored; if any of them change (including re-running `vlp import` on edited
  files) the approval and QA result are revoked and the episode goes back to `rendered`.
* **Already uploaded by hand?** `vlp mark-uploaded --series S EP VIDEO_ID` (also `EP=VIDEO_ID` pairs, or a
  youtu.be URL), or `vlp import ... --already-uploaded EP=VIDEO_ID`. The episode becomes `uploaded`:
  frozen, skipped by `vlp upload`, and never imported again. Uploads are idempotent: a crash resumes or
  recovers by the marker tag, and `vlp upload` run twice never creates a duplicate.
* Imports are copied into `output/<series>/<episode>/` (gitignored). Your original folder is not changed.

## First upload

1. In the Google Cloud Console, create a project, enable **YouTube Data API v3**, set up the
   OAuth consent screen (External, and add yourself as a test user), then create an
   **OAuth client ID** of type **Desktop app** and download the JSON.
2. Save it as `client_secret.json` in your vlp user folder (`vlp doctor` prints the path. On
   Windows it is `C:\Users\<you>\AppData\Local\vlp\`). It is never stored in the repo.
3. `vlp auth`. A browser opens; sign in with the channel's Google account.
4. `vlp signoff --series S EP --by "Your Name" --item <id>` for each needs_review item you checked
   (or `--all`), then `vlp approve --series S EP --by "Your Name"`.
5. `vlp --dry-run upload --series S` shows exactly what would be sent. Then run `vlp upload --series S --limit 1`.

For `signoff` and `approve`, use an interactive terminal. Check the episode state, open review
items and video SHA-256 prefix shown by the CLI, then type the episode ID to confirm. A person
running a non-interactive workflow can explicitly set `VLP_ALLOW_NONINTERACTIVE_APPROVAL=1`.
Agents must never set it. This CLI guard rail supports human review. The upload still checks the
recorded approval and file hashes. Dry runs never ask for confirmation or change approval state.

`vlp` keeps its own count of API quota per Pacific-time day (YouTube's reset). One episode costs about
2,100 units (video, playlist, thumbnail, captions) out of the default 10,000. If the next upload
would go over, `vlp` stops cleanly before sending anything. Limits can be changed under `quota:` in `channel.yaml`.

Uploads are unlisted unless you choose otherwise. Public uploads need `allow_public: true` in
`channel.yaml` **and** `--allow-public`. Custom thumbnails need a verified channel. If the
thumbnail step fails, re-running `vlp upload` retries only that step.

## CI

The [GitHub Actions workflow](.github/workflows/ci.yml) runs Ruff, mypy and pytest on Windows, macOS
and Ubuntu using Python 3.11 and 3.12 on pushes and pull requests.

## Development

```bash
pip install -e ".[dev,youtube]"
pytest
ruff check src tests
```

The YouTube client is mocked in the tests, so no test touches the network or your channel.
See `docs/REVIEW_FIXES.md` for how each issue found in the original helper project was fixed.

## Licence

MIT (see `LICENSE`). The bundled fonts (Mukta, Kalam, Noto Sans Devanagari, Noto Sans Symbols) are under
the SIL Open Font License 1.1 (`src/vlp/assets/fonts/OFL-*.txt`).

### Checking textbook readings

Follow the [worked examples](docs/TEXTBOOK_VISUALS.md#four-synthetic-examples) to check line highlights, review effective text height and preview source credits. Manual PNGs remain supported. The user is responsible for textbook reuse terms. Attribution is not permission.


## Engineering navigation

Start with the [roadmap](docs/ROADMAP.md) and [active task](docs/NEXT_TASK.md). Follow [agent instructions](AGENTS.md), [VLP 2.0 execution plan](docs/vlp-2.0/19-execution-plan.md), [VLP 2.0 consolidated roadmap](docs/vlp-2.0/14-implementation-roadmap.md), [historical Sprint 10](docs/autopilot/sprint-10/README.md) and [Learn by Building](docs/engineering-learning/README.md).
