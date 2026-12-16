# CLI reference

## Available today

```powershell
vlp script --help
vlp status --help
vlp chunks --help
```

Manual remains the default. Use the [template provider](TEMPLATES.md) for offline planning and writing from structured input. OpenAI and Gemini still require their own credentials. Regeneration can replace a prior lesson.

```powershell
vlp script --series S EP --provider template --offline
vlp script --series S EP --provider template --plan-only
vlp script --series S EP --provider template --use-plan
```

See [model setup and permissions](PROVIDERS.md) before using a new provider.

```powershell
vlp script --series S EP --provider hybrid
vlp script --series S EP --provider codex
vlp script --series S EP --provider ollama
vlp providers status
```

## Foreground batches

Install the optional worker in the project environment. Replace S with the series name and RUN with the ID printed at startup. Run status or pause in a second terminal.

```powershell
python -m pip install -e ".[orchestration]"
vlp autopilot run --series S --limit 10
vlp autopilot status --run RUN
vlp autopilot pause --run RUN
vlp autopilot resume --run RUN
```

Run takes the first N episode IDs in series order, followed by manifest-only IDs if space remains. The default limit is ten. Protected entries count toward the limit. Only one worker can run per project. Start with a small synthetic series. Missing lessons use [offline templates](TEMPLATES.md) and any saved slide plan. Existing lessons are validated in place. Drafts and missing keys wait for input. Imports follow the file QA route.

New renders use silent preview audio by default. Only select `--tts edge` at startup if sending narration for this batch to Edge TTS is authorized. Resume keeps that choice. A completed silent preview requires a separate voiced render and fresh QA before publication.

Pause lets the active stage finish. After interruption, resume the same ID. A crashed worker's lease may take 30 seconds to expire. Resume checks current files and manifest state, retries parked prerequisites and leaves finished jobs alone. Status shows UTC Unix timestamps and per-stage retries. Check each job even if the command exits successfully. Fix a draft in its lesson file or supply a missing official key through the normal human-checked workflow before resuming. Inspect failed jobs before starting a fresh batch.

At `ready_for_review`, open `output/<series>/<episode>/autopilot-review.json` for pending review items, QA warnings, file paths and a dry-run command. Check the video, captions and review report. The worker stops here. Human sign-off and approval remain separate.

## Recovery and parked episodes

The foreground worker continues other episodes while a job waits. If only timed retries remain, keep the terminal open or pause and resume the same run later. Status shows `retry_wait` and the earliest retry time in `next_utc` (Unix seconds). Pausing preserves the deadline. Timeouts and transient failures on safe local stages wait 30 then 60 seconds, or longer when a provider supplies a delay. A quota error without a known reset waits for a person. The worker does not automatically replay Edge synthesis.

An exhausted retry budget parks the affected stage as `RETRY_LIMIT`. Resuming the same input in that run cannot reset the budget. Correct the cause and change the affected input. If only an external dependency changed, use the manual pipeline to complete that stage before resuming. The worker prints a local notice once per episode, stage, input digest and failure code. Status remains available after the notice.

The worker can spell a single Marathi digit in a newly generated phrase or answer reveal. It preserves printed options and checks the complete lesson again. For a hook title that overflows, it can move trailing words to the subtitle once, then recheck layout, apply the exported chunk, render incrementally and run QA. This requires a worker-generated silent template lesson with matching source and lesson fingerprints, no figures or custom clips, and valid cached chunks if already rendered. Unsupported edits and other failed QA checks need human inspection. Read `review.md` or `qa.json` and use the [chunk workflow](../../AGENTS.md) for rendered lessons.

See [failure codes](contracts/ERROR_CODES.md) for parked jobs. `KEY_MISSING` means the official key or question entry was unavailable. For `KEY_CONFLICT`, check the lesson against the official answer and inspect the key for ambiguous or invalid entries. Resume after human review and correction.

## Private Telegram monitor

See [private setup and commands](TELEGRAM.md) before enabling `vlp autopilot telegram --run RUN`. The worker records local events even with monitoring disabled.

## Local dashboard and optional Windows schedule

```powershell
vlp autopilot dashboard --run RUN --timezone Asia/Kolkata   # IST is the default
vlp autopilot dashboard --enable-publish   # opt-in: private/unlisted upload of terminal-approved videos
vlp autopilot schedule-export --run RUN --at 09:15 --out .\vlp-silent-resume.xml
```

See [dashboard and scheduling](DASHBOARD.md) for preview limits, local controls and manual installation and removal. The export command does not register a Windows task.
