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

## Proposed commands by phase

Replace S, EP and RUN with actual identifiers. These commands are specifications only.

```powershell
# Phase 3
vlp autopilot run --series S --limit 10
vlp autopilot status --run RUN
vlp autopilot pause --run RUN
vlp autopilot resume --run RUN
# Phase 6
vlp autopilot dashboard
```

Run starts a foreground worker. Scheduled startup is separate. Status should report stage, counts, retries, last activity and reason for each parked episode. Resume must reconcile saved work. Phase 4 adds recovery to the worker. Phase 5 adds authenticated Telegram commands listed in its phase guide.
