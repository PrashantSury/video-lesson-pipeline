# CLI reference

## Available today

```powershell
vlp script --help
vlp status --help
vlp chunks --help
```

Existing script providers are manual, openai and gemini. Manual mode creates a draft or validates a completed file. Automatic planning requires an existing model provider. Re-running model generation can replace the current lesson.

## Proposed commands by phase

Replace S, EP and RUN with actual identifiers. These commands are specifications only.

```powershell
# Phase 1
vlp script --series S EP --provider template --offline
# Phase 2
vlp script --series S EP --provider hybrid
vlp script --series S EP --provider codex
vlp script --series S EP --provider ollama
vlp providers status
# Phase 3
vlp autopilot run --series S --limit 10
vlp autopilot status --run RUN
vlp autopilot pause --run RUN
vlp autopilot resume --run RUN
# Phase 6
vlp autopilot dashboard
```

Run starts a foreground worker. Scheduled startup is separate. Status should report stage, counts, retries, last activity and reason for each parked episode. Resume must reconcile saved work. Phase 4 adds recovery to the worker. Phase 5 adds authenticated Telegram commands listed in its phase guide.
