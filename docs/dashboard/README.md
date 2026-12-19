# VLP dashboard development

[Roadmap](../ROADMAP.md) · [Active task](../autopilot/sprint-10/NEXT_TASK.md) · [Current ledger](../autopilot/sprint-10/PROGRESS.md)

Start with [project rules](../../AGENTS.md), [master plan](MASTER_PLAN.md), [progress](PROGRESS.md) and [handover](HANDOVER.md). Dashboard phase numbers are independent of [Autopilot](../autopilot/README.md).

## Run locally

From the repository root with the project virtual environment installed, run
`.venv/Scripts/vlp.exe autopilot dashboard --port 8765`. Open http://127.0.0.1:8765/ui/ in a browser. Use the printed port if different. The server reads static assets on each request. Refresh after CSS or JavaScript changes and restart after Python changes. Stop with Ctrl+C.

The Board shows recorded episodes. Views read a fresh snapshot on navigation or when you select **Refresh**. With **Notify** enabled, the browser checks for newly recorded open review items every 30 seconds, backing off to five minutes when the server is unavailable. Polling pauses while the tab is hidden. The dot marks a successful local snapshot; it is not worker progress. Browser notifications are disabled unless explicitly enabled and permission is granted. Health checks local dependencies and database leases on demand. **Planner** is another view in the same dashboard: select a series, add lessons, reorder the future queue or start a silent batch without opening a separate planner page. For the latest episode history, recorded hashes, artifacts and open reviews, choose **Details**. Each episode is identified by both series and episode ID.

**Publishing (opt-in).** Start with `.venv/Scripts/vlp.exe autopilot dashboard --enable-publish` to turn on the Planner's **Publish to YouTube** panel. Select episodes you already approved in a terminal, choose private or unlisted, preview (a dry run that lists eligible and ineligible videos with reasons, channel, audience, playlist, quota and rights), type the confirmation phrase and confirm. Run `vlp auth` in a terminal first; the dashboard never signs in, approves or signs off. Restart without the flag when you are done. See [SECURITY.md](SECURITY.md).

**Chunks QA** uses the rendered contact sheet and timeline. Select a slide to seek the video. The first chunk includes opening silence. The full sheet also includes answer reveals. Card themes affect only this view. Cached, dirty and custom status compares files against current CLI settings. Missing clips and unavailable comparisons are labelled separately. If the timeline and stitch manifest disagree, seeking and thumbnails are disabled. Imported videos may have no generated slides.

**Quota** reads local usage for the current Pacific day. It separates channel defaults from recorded upload privacy and includes QA-passed episodes, partial uploads and history. Missing configuration or unreadable counters are reported. Only upload operations recorded locally are counted. No API request is made to YouTube.

**Health** reads local package and binary availability, configuration, fonts, disk space and worker leases. A low disk warning below 1 GiB is advisory. Use `vlp doctor` for fuller diagnostics. Choose **Preview** on a rendered Board row or select **Approval** and choose a series and episode. Playback starts manually. Use the native controls for seeking and fullscreen. Open the video in a new tab for an independent player. Changing episodes or views releases the embedded video.

## Troubleshooting

- No Preview button means no eligible manifest entry with a readable, nonempty final.mp4. Check the series output and refresh. Never edit state.json.
- A missing poster is optional. For playback errors check browser codec support, the selected episode and the current server version. Restart the dashboard after backend updates.
- Expand **Recorded checks** in Approval to see measurements and failures. Human review items and warnings appear separately. Layout reports missing glyphs and overflow when available. A stale or unavailable report requires investigation before any decision. Refresh only reads saved files. Use the CLI for fresh QA and read review.md before acting.
- Notification polling requires a current browser with JavaScript modules and the Notifications API. If notifications are unavailable or denied, views and manual **Refresh** continue to work. A notification reports recorded open-review counts; it is not a worker heartbeat or a review decision.

## Release and rollback

The project supports Python 3.11+ on Windows, macOS and Linux. The dashboard uses the packaged static assets and Python's HTTP server; it has no frontend build step or added runtime dependency. Use a current browser with JavaScript modules, CSS custom properties and native MP4 playback. Notifications are optional.

To roll back, stop the local server with Ctrl+C and reinstall the previous wheel or return to the previous project revision. The dashboard introduces no database migration. Do not delete `output/`, `state.json` or `autopilot.db` as part of rollback; the CLI remains the supported way to inspect or resume workflow state. Planner edits and explicit pause/resume actions are workflow changes and are not undone by rolling back the dashboard package.

## Developer workflow

1. Inspect tracked, staged and untracked files. Preserve work in progress, including static assets.
2. Read [architecture](ARCHITECTURE.md), [routes](API_REFERENCE.md), [design](DESIGN_SYSTEM.md) and [security](SECURITY.md). Choose the first outstanding acceptance check for the current task.
3. Work with synthetic fixtures. Run [tests](TESTING.md). Record evidence and remaining gaps in both trackers and link any Autopilot impact. Never mark untested acceptance criteria complete.
4. Before distributing, verify the wheel includes every asset. Exclude output, local settings, sources, credentials and generated videos.
