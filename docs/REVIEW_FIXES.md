# How each Phase 1 finding was fixed

Finding IDs refer to the Phase 1 review of the original `scholarship_pipeline` helper project.

## Blockers

| id | finding | fix |
|---|---|---|
| B1 | Copyrighted textbook text bundled | Nothing from textbooks or exams ships. `sources/**` is gitignored except READMEs, `.gitkeep` and `*.example.yaml`. The sample lesson and demo key are synthetic. The parser is kept, but generalised (`vlp sources index`, optional `regions.yaml`), so users build their own index from their own PDFs. |
| B2 | Linux/WSL only | `pathlib` everywhere and no `fcntl` (`filelock`). Atomic writes retry on Windows `PermissionError`. Text shaping is pip-only (HarfBuzz + FreeType) with raqm when available. `.gitattributes` is added. `vlp doctor` gives a fix for each OS. The README covers PowerShell, macOS and Ubuntu/WSL. |
| B3 | Upload ran right after render | There is an explicit state machine (`manifest.py`). Only `vlp approve --by NAME` reaches `approved`. It needs `qa_passed`, no open review items, and matching video and lesson hashes. `vlp upload` only takes `approved` episodes, and `--limit` only reduces that set. |
| B4 | MCQ answers unchecked | `answer_keys.py` with `question_ref`. A mismatch is a review error ("keys win"). With no key, the answer becomes a `needs_review` item that a human must sign off. |

## Major

| id | finding | fix |
|---|---|---|
| M1 | Hard-coded channel, exam, voice, model, wording | `config/channel.yaml`, `style.yaml` (voices, pauses, music, loudness, QA, fonts) and `llm.yaml`. Series YAML holds sources, labels, playlist and style overrides. Lessons hold their own on-screen labels. |
| M2 | `madeForKids` hard-coded True | `youtube.made_for_kids` is required and must be a bool. There is no default, and validation fails until it is set. |
| M3 | Description counted in characters | `limit_errors` counts UTF-8 bytes (5000) and is checked at QA and again before upload. Tags count commas and quotes (500). Title is limited to 100 characters with no `<` or `>`. |
| M4 | `--force-regenerate` could upload a duplicate | An uploaded episode is frozen (`advance` and `rollback` refuse it). The marker tag `vlp-<sha16>` plus recovery by tag means a lost response doesn't trigger a re-upload. An expired session with no match suppresses a second upload until `--abandon`. |
| M5 | `.gitignore` gaps | Secrets, `output/`, media, `sources/**` content, `web-research/`, user configs and user lessons are all ignored. The secret scan and `git ls-files` check were run before the first commit. |
| M6 | No timeouts/retries | `util.retry` has backoff and is used for edge-tts (15 s connect / 60 s receive), HTTP search (20 s), Google/ElevenLabs TTS (60 s), LLMs (timeout from config) and the YouTube API (`num_retries`, httplib2 120 s). |
| M7 | Fragile OAuth token in project folder | The token and client secret live in the per-user platformdirs folder, never in the repo. `RefreshError` triggers re-authentication, `vlp auth --reset` starts over, the token is chmod 600 where supported, and the scope is a single `youtube.force-ssl`. |
| M8 | Unpinned deps, unused heavy import, no Python version | `pyproject.toml` has bounded ranges, `requires-python >= 3.11`, and optional extras (`youtube`, `openai`, `gemini`, `sources`, `dev`). Heavy imports are lazy. |
| M9 | Missing A/V quality gates; time-stretched speech | `qa.py` checks resolution, duration, audio, two-pass −14 LUFS, true peak, music level under the voice, no digits in Marathi speech, YouTube limits, chapters, thumbnail, glyphs and overflow. It writes `qa.json` and a contact sheet. Speech is never time-stretched: the timeline follows the voice. |
| M10 | Silent font/shaping failures | Backends are verified (`vlp doctor` smoke test, tests compare raqm with HarfBuzz). The glyph coverage chain is the theme font (Mukta for whiteboard, Kalam selectable) → Noto Sans Devanagari → Noto Sans Symbols, then drawn symbols, then emoji substitution. A missing glyph is a review and QA failure, and text overflow is recorded and fails QA. |
| M11 | No tests, no CI | Pytest covers mocked YouTube and search providers. The [CI workflow](../.github/workflows/ci.yml) runs Ruff and pytest on Ubuntu, Windows and macOS with Python 3.11 and 3.12. |
| M12 | One 765-line module | It is now a `vlp` package: config, lesson, answer_keys, manifest, research/, script/, tts, audio, render/, publish, qa, review, upload, pipeline, cli, doctor, sources and plan. |
| M13 | Post-processing model output to pass validation | Nothing is repaired silently. Invalid lessons fail with a list of errors, and LLM- or agent-written scripts add an `llm_script` review item. Canned padding is gone: pauses and timers are explicit in `say`. |

## Minor

| id | finding | fix |
|---|---|---|
| m1 | `--privacy` lacked `private` | `--privacy private,unlisted,public`. Public needs `allow_public` in config **and** `--allow-public`. |
| m2 | Thin upload metadata | Category, default and audio languages, chapters in the description, tags, hashtags, sources note, footer, `containsSyntheticMedia`, playlist, thumbnail and captions are all included. |
| m3 | Dead recovery code, private API | Recovery goes through the uploads playlist and the marker tag (1 unit, not `search.list`). The session URI is checkpointed through a transport wrapper. The only private attribute is set defensively behind a `hasattr` check. |
| m4 | Outdated quota knowledge | Per-Pacific-day accounting (`Quota`) with costs from config. It checks before inserting and stops cleanly. The README notes the current limits. |
| m5 | Thumbnail unguarded | 1280×720, ≤ 2 MB (falls back to JPEG). Checked at QA and before upload. A failure keeps the video and only that step is retried. |
| m6 | Plan and state mixed in git | The plan is `content/series/*.yaml`. Mutable state is `output/<series>/state.json` (gitignored) behind a file lock. |
| m7 | No fsync/atomic writes on Windows | `atomic_write_*` uses mkstemp, fsync, then `os.replace`, retrying on `PermissionError`. `filelock` guards state. |
| m8 | Parser tied to one edition | No hard-coded file name, hash or rectangles. An optional per-folder `regions.yaml` with `page_offset` and printed-page rectangles is used, with optional OCR. |
| m9 | Chromium per slide | There is no browser. A keyframe compositor renders PNGs with Pillow and ffmpeg concatenates them. |
| m10 | Magic numbers and literals in code | Durations, pauses, loudness, music, QA ranges and on-screen labels are in style, series or lesson config. Spoken text is only in lessons. |
| m11 | print-only logging | `logging` to stderr plus `output/vlp.log`, with `-v/--verbose`. Errors carry actionable messages. |
| m12 | edge-tts is unofficial | It sits behind a TTS interface (`edge`, `google`, `elevenlabs`, `silent`). The risk is documented. Clips are cached by text plus voice settings. |
| m13 | Fixed 3-word colloquial filter | `speech_rules.<lang>.forbid_words` (config) and `forbid_digits`. |
| m14 | README gaps | The README covers 3 OSes, Tesseract, the shaping route, the Desktop-app OAuth client and test users, where tokens live, and dry-run uploads. |

## Nits

| id | fix |
|---|---|
| n1 | Removed: the code was rewritten, with ruff `F` rules on. |
| n2 | No regex interpolation of numbers. Answer keys are parsed with a fixed pattern. |
| n3 | Reviewer prompt rewritten (`LESSON_SPEC`). |
| n4 | No hard-coded broken-PDF strings. Cleaning is generic. |
| n5 | Proper `src/` package layout. |
| n6 | Modules are named for what they do. |
| n7 | Validation returns error lists, and states and review items have codes (`kind`, `id`). |
| n8 | Ruff is configured (`I` import sorting, `UP`, `B`, `SIM`, `RUF`). |
