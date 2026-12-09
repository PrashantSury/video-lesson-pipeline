# video-lesson-pipeline (`vlp`)

Turn exam-prep lessons into narrated whiteboard videos (Marathi, English or any language with
a voice), check them automatically, and upload them to YouTube only after a human approves.

```
plan → research → script → review → render → qa → (human) signoff + approve → upload

already-made videos: import → qa → (human) signoff + approve → upload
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

## Setup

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
`apt install tesseract-ocr tesseract-ocr-mar`). `.[dev]` adds pytest and ruff.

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

## Your own exam

```bash
vlp sources init --exam my-exam --class class-5 --papers paper-1,paper-2 --subjects marathi,maths
# copy your PDFs into sources/my-exam/class-5/paper-1/marathi/{syllabus,books,previous-papers,answer-keys}/
vlp sources index my-exam/class-5/paper-1/marathi            # add --ocr --ocr-lang mar for scans
vlp sources key   my-exam/class-5/paper-1/marathi --year 2026 --set A --answers "1:2 2:4 3:1/3"
```

Then copy `content/series/example.yaml` to `content/series/<name>.yaml`, point its `sources:` at
your folder, list your episodes, and run `vlp research`. Lessons go in `content/lessons/<name>/`.
They follow the format in [AGENTS.md](AGENTS.md#lesson-format), which an AI agent or you can write
directly. Everything under `sources/` except the READMEs is gitignored. Your lessons and `output/`
are gitignored too.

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

`vlp` keeps its own count of API quota per Pacific-time day (YouTube's reset). One episode costs about
2,100 units (video, playlist, thumbnail, captions) out of the default 10,000. If the next upload
would go over, `vlp` stops cleanly before sending anything. Limits can be changed under `quota:` in `channel.yaml`.

Uploads are unlisted unless you choose otherwise. Public uploads need `allow_public: true` in
`channel.yaml` **and** `--allow-public`. Custom thumbnails need a verified channel. If the
thumbnail step fails, re-running `vlp upload` retries only that step.

## CI

`docs/ci-example.yml` is a ready GitHub Actions workflow (tests and ruff on Windows, macOS and
Ubuntu). It isn't installed. To use it, copy it to `.github/workflows/ci.yml`.

## Development

```bash
pip install -e ".[dev,youtube]"
pytest
ruff check src tests
```

The YouTube client is mocked in the tests, so no test touches the network or your channel.
See `docs/REVIEW_FIXES.md` for how each issue found in the original helper project was fixed.

## Licence

MIT (see `LICENSE`). The bundled fonts (Kalam, Noto Sans Devanagari, Noto Sans Symbols) are under
the SIL Open Font License 1.1 (`src/vlp/assets/fonts/OFL-*.txt`).
