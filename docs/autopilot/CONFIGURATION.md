# Configuration

The default is manual. Select `provider: template` in config/llm.yaml for [offline scripts](TEMPLATES.md). For model setup, see the [provider guide](PROVIDERS.md) and [example config](../../config/llm.example.yaml).

## Phase 2 additions to local llm.yaml

```yaml
provider: hybrid
hybrid:
  slide_planning: template
  creative_explanation: [codex, ollama]
  marathi_narration: [ollama, codex]
  allow_paid_api: false
  allow_external_processing: false
ollama:
  endpoint: http://127.0.0.1:11434
  model: "REPLACE_WITH_INSTALLED_MODEL"
  timeout_s: 120
```

Ordered lists give preference and fallback. Either task may use either provider alone. An empty list retains template wording. Filter disallowed providers before sending data. With external processing disabled the example uses only local Ollama. If no eligible provider remains for a required task, park it. Explicit external opt-in and source permission are needed for Codex or remote Ollama. Keep paid fallback independently disabled.

## Phase 5 private alerts

The [Telegram monitor](TELEGRAM.md) uses environment variables and a separate CLI command. The proposed YAML below is not read by the monitor.

## Proposed local autopilot.yaml

```yaml
enabled: false
worker:
  max_renders: 1
  max_stage_attempts: 3
  database: output/autopilot.db
notifications:
  enabled: false
  interval_minutes: 30
dashboard:
  enabled: false
  host: 127.0.0.1
```

Validate unknown keys, ranges, models and paths before starting. Add ignored local file rules and sanitized examples when implementing. Use environment variables for credentials. Never store provider tokens in snapshots.
