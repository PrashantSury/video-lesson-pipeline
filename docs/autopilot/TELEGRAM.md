# Private batch monitoring

The monitor is off by default. One foreground monitor watches one existing run and one private chat. A separate worker can continue producing lessons during a Telegram outage. No live bot or credentials are needed for tests.

## Set up a dedicated bot

1. Use `/newbot` with the official [BotFather](https://core.telegram.org/bots/features#botfather). Store the token in your local secret manager. Never put it in a command, browser address, screenshot, shared log or commit.
2. Start a direct conversation with your bot. Send a unique test phrase. In your trusted local [Bot API client](https://core.telegram.org/bots/api#getupdates), identify the update containing that phrase. Check that `message.chat.type` is `private`. Record the numeric `message.from.id` and `message.chat.id` for your own account. This monitor requires matching positive IDs. Never use the first incoming update as proof of identity. Stop other pollers and remove any webhook on this dedicated bot before using the monitor.
3. Set the following environment variables privately, or edit only the corresponding lines in your ignored project `.env`. The [example](../../.env.example) leaves monitoring disabled.

```dotenv
VLP_TELEGRAM_ENABLED=0
VLP_TELEGRAM_TOKEN=
VLP_TELEGRAM_USER_ID=
VLP_TELEGRAM_CHAT_ID=
```

4. Set `VLP_TELEGRAM_ENABLED=1` only when ready to contact Telegram. Install the orchestration extra from the [CLI guide](CLI_REFERENCE.md) and use the full run ID printed by the worker in place of RUN.

## Send one private test

The following command checks the private chat and sends a fixed test message. It does not consume events or start polling. Run it only with permission to send a message.

```powershell
vlp autopilot telegram --run RUN --test
```

Confirm the test arrived in the intended private conversation. Then start the monitor in a second terminal to send pending alerts and accept controls.

```powershell
vlp autopilot telegram --run RUN --interval-minutes 30
```

The interval accepts 1 to 1440 minutes. Blockers, failures, review readiness and batch boundaries trigger immediate updates on the next poll. Periodic summaries count each episode once. Messages identify the run by its first eight characters and episodes by position, starting with `ep001`. Match positions to local `vlp autopilot status --run RUN` output. No source names, paths, raw errors, lesson content or files are sent.

## Commands in the private chat

| Command | Result |
|---|---|
| `/summary` | Counts by current status |
| `/status` | Counts and episode stages |
| `/running` | Active episodes |
| `/pending` | Queued, waiting, paused and blocked episodes |
| `/failed` | Failed and blocked episodes |
| `/providers` | Recorded provider counts and the saved render choice |
| `/pause abc12345` | Request a pause at a stage boundary |
| `/resume abc12345` | Restart paused work with its saved settings |

Replace `abc12345` with the displayed run prefix. Commands must be exact, direct, unedited messages at most two minutes old. Unknown commands are ignored. Each accepted update ID is processed once per bot. A resume request expires two minutes after the original message if the project lock remains busy. Remote resume preserves pending human input and review obligations. Use local resume after correcting a parked prerequisite. A saved Edge TTS run can continue sending narration when resumed. There are no approval, sign-off, verification, upload or arbitrary shell commands.

## Outages, rotation and shutdown

- If setup fails, check the token, matching IDs and private chat. If the monitor loses connectivity after startup, it waits and retries delivery. Telegram [rate-limit delays](https://core.telegram.org/bots/api#responseparameters) are respected. Restart the monitor for the same run after fixing access. A crash between sending and recording delivery can repeat a message. Command replies are best effort. Query status again if a reply is lost.
- To rotate credentials, stop the monitor, use [BotFather token management](https://core.telegram.org/bots/features#botfather) to invalidate the old token and obtain a replacement, update the private setting and repeat the private test.
- To disable, stop the monitor with Ctrl+C, set `VLP_TELEGRAM_ENABLED=0` and remove the token from the environment and local file. Pause the worker separately if needed. Stopping monitoring leaves local workflow records intact. Revoke the token if exposed.
