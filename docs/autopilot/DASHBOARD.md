# Local dashboard and scheduled resume

Start a batch normally. While it runs (or after it exits), open a second terminal in the same project environment.

```powershell
vlp autopilot dashboard --run RUN --timezone Asia/Kolkata
```

Open `http://127.0.0.1:8765` on that computer. Use the displayed address if you passed a different `--port`. The dashboard binds to IPv4 loopback only. Do not proxy it or expose it to your network; use the opt-in [Telegram monitor](TELEGRAM.md) for phone updates. The page shows the episode, stage, most recent job update via `/status.json`, attempt and the recorded provider. It reports an expired render/worker lease as stale; it does not probe external providers or estimate API spend. Counts are unique episodes per event type on the selected timezone's calendar day. An episode can appear in more than one category if its status changed. Elapsed time is the span of recorded events, not CPU time.

Preview links serve known PNG/JPG thumbnails, contact sheets and QA review counts for episodes in this run. Missing files return “Preview unavailable.” Pause and Resume use the existing workflow controls. A duplicate worker is prevented by the same per-project lock as the CLI. Pause takes effect at a safe boundary. Neither control can sign off, approve or publish a video.

## Optional Windows scheduling

On Windows, activate the project virtual environment first so the exported task uses its Python interpreter. Export for an existing **silent** batch:

```powershell
vlp autopilot schedule-export --run RUN --at 09:15 --out .\vlp-silent-resume.xml
```

This only writes a new XML file. It does not schedule anything or overwrite an existing file. In Task Scheduler, use **Import Task**, give it a unique name, and review the interpreter, working directory, local trigger time and user account before saving. The definition asks Windows to start after a missed trigger and ignore overlapping instances. The CLI also uses the normal worker lock. A scheduled resume does not clear an explicit pause or restart a batch configured for Edge narration. It leaves parked episodes and human review unchanged. A scheduled run does not turn a powered-off PC into a cloud worker.

To stop future runs, choose **Disable** in Task Scheduler. To remove the schedule, stop any active instance, then choose **Delete**. Neither action removes the batch, previews or workflow database. Re-export if you move the project or change its Python interpreter. Windows registration and missed-trigger behavior must be checked on a disposable task before using a production batch.
