# Verification playbook

Use synthetic projects and a unique disposable pytest directory. Never point --basetemp at an existing output directory. Run in PowerShell from the repository root. Keep the temporary path short on Windows because nested synthetic research filenames can exceed the Windows path limit.

```powershell
$tempPath = Join-Path $env:TEMP ("v" + [guid]::NewGuid().ToString("N").Substring(0,8))
.venv/Scripts/python.exe -m pytest tests/test_dashboard.py tests/test_dashboard_media.py tests/test_dashboard_views.py -ra --basetemp=$tempPath
.venv/Scripts/ruff.exe check src tests
.venv/Scripts/mypy.exe src/vlp
git diff --check
```

Run the full pytest suite before release. Verify package contents from a clean wheel. Node syntax checks are optional developer tools. No JS build is required.

## Browser matrix

1. Use a synthetic rendered MP4 with sound, poster and a second episode. Compare the selected series, title and state with the Board. Verify no autoplay, seek near the end, change volume, enter and exit fullscreen and open the independent media tab.
2. Switch between duplicate episode IDs in different series. Leave during load and during playback. Confirm silence and no stale UI. Delete only disposable fixture media to exercise missing poster, missing MP4 and failed playback.
3. Check all five views, Refresh, planner, keyboard focus, theme persistence, reduced motion, narrow and wide layouts. Confirm missing data stays unavailable and approval controls remain disabled.
4. Exercise full, open, suffix, invalid and out-of-bounds ranges, HEAD, missing assets, path escapes, cancelled transfers and concurrent status reads. Compare manifest bytes before and after reads.
5. Record OS, browser, commands, counts, skips, limitations and next action in HANDOVER.md. Keep screenshots and videos outside version control.
