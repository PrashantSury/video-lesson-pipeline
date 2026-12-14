# Codex CLI, Ollama and hybrid scripts

Use **hybrid** to keep the printed material and official option order under template control. Use **codex** or **ollama** directly when the model should author an entire plan or lesson. Manual remains the default. No scheduled or unattended worker is included in Phase 2.

## Configure locally

1. If config/llm.yaml is absent, copy [llm.example.yaml](../../config/llm.example.yaml) to that ignored path. Otherwise merge the three new sections without replacing local settings. Leave provider set to manual to select a provider for each command.
2. For local Ollama, start your server and run `ollama list`. Set ollama.model to the exact tag of a model installed locally. The client uses [GET /api/tags](https://docs.ollama.com/api/tags) and [POST /api/generate](https://docs.ollama.com/api/generate). VLP never installs or pulls a model. Use a trusted local-only server with cloud features disabled for private content. Loopback alone cannot guarantee where a server performs inference.
3. For [Codex CLI](https://developers.openai.com/codex/cli/reference/), use the native executable on PATH and sign in yourself with ChatGPT. Check `codex login status`. Windows batch wrappers are unsupported. The adapter checks for read-only, ephemeral execution and disabled tool capabilities, ignores user configuration, and drops API keys from the child environment. Pin codex.model for reproducibility. An empty value delegates to the CLI and records cli-default.
4. Before sending any content externally, confirm the destination and rights to the material. Setting hybrid.allow_external_processing to true permits **both** Codex and an explicitly configured remote Ollama endpoint, including direct mode. Limit the routes and commands to authorized destinations. Remote Ollama requires an HTTPS origin without paths or credentials. No redirects or automatic paid API fallback. Account usage limits and any separately configured provider billing still apply.
5. Inspect availability without generating content.

```powershell
vlp providers status
```

READY indicates the local checks succeeded. External processing disabled means a working account is still blocked for generation. Status probes local account availability even if external authoring is disabled.

| Status | Next step |
|---|---|
| BINARY_MISSING | Put the native Codex CLI on PATH. |
| AUTH_REQUIRED | Check ChatGPT login or the configured endpoint's access policy. |
| UNSUPPORTED | Check CLI support for the required isolation options. |
| NOT_CONFIGURED | Set ollama.model to an installed tag from ollama list. |
| MODEL_MISSING | The selected tag was unavailable. Check spelling and server selection. |
| UNREACHABLE | Check the server and endpoint. |
| POLICY_DENIED | Choose a permitted local destination or review external processing permissions. |

## Use a structured lesson

Prepare the [template records](TEMPLATES.md) and keys first. Replace S and EP with a series and episode. Hybrid planning runs the template planner locally. Move whole plan entries to change order. The middle two commands below can be replaced with a single script command without planning flags.

```powershell
vlp plan --series S
vlp script --series S EP --provider hybrid --plan-only
vlp script --series S EP --provider hybrid --use-plan
vlp review --series S EP
```

To use only local Ollama for both tasks, set both lists to [ollama] and keep external processing false. To prefer Codex for explanations and Ollama for narration, use the following after authorizing external processing.

```yaml
hybrid:
  slide_planning: template
  creative_explanation: [codex, ollama]
  marathi_narration: [ollama, codex]
  allow_external_processing: true
  allow_paid_api: false
```

An empty list disables a task. Omitted lists also disable it. With both disabled use template for a purely deterministic lesson. The explanation task sends a question, verified answer text, existing explanation and identifiers. It updates why and its corresponding spoken cue. Marathi narration rewrites existing cued Marathi text, excluding printed MCQ questions, options and answer reveals. Timers, styles and cue order remain under VLP control. Uncued phrases remain unchanged. The generated metadata lists task, provider, model selection, slide ID, input digest and affected fields.

Each eligible adapter is attempted once per request, in order. Unavailable models, login problems, timeouts, transport failures and exhausted quotas can fall back. Invalid replies, cancellation and stale inputs stop the operation. If generation stops, resolve the reported issue and rerun. Providers have configurable positive timeouts up to 3600 seconds. No automatic retries after a reset are scheduled.

## Direct generation and rollback

These are alternatives. Each generation may replace the episode lesson. Use separate test episodes or retain backups. A direct request includes the episode topic, research content and excerpts, selected series settings, verified inventory and optional saved plan. Use only trusted source notes suitable for that destination. Direct generation uses local research when no note exists. The --offline flag controls web research only. It does not block configured model calls.

```powershell
vlp script --series S EP --provider codex --plan-only
vlp script --series S EP --provider codex --use-plan
vlp script --series S EP --provider ollama
vlp review --series S EP
```

Direct authoring has wider scope than hybrid. Check every fact and all printed options. Referenced answers require a matching local key. Questions without a reference are treated as original and flagged for human review. Use hybrid for a past paper where exact wording must be preserved. Review remains mandatory before rendering. Model-generated lessons require human sign-off even when the key matches.

To disable model use, reset provider to manual, disable external processing, clear both routes and use the template command below for local structured lessons. Explicit provider flags override the default.

```powershell
vlp script --series S EP --provider template --offline
```

A successful replacement keeps the last lesson in EP.previous.json. Compare it before restoring. For an unrendered lesson, preserve the new file separately, restore the desired JSON and validate using manual mode. Use the [chunk workflow](../../AGENTS.md) for rendered slide changes. Repeat review and QA after changes. Never edit state or figure verification records to restore approval.

## Verification boundary

Automated tests use synthetic records, a fake CLI and HTTP stubs. They cannot evaluate spoken Marathi, real account quota behavior, model latency, factual accuracy or hardware suitability. Test those with a permitted synthetic lesson before using production sources.
