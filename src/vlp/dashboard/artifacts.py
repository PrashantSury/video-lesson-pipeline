"""Read recorded QA artifacts without invoking pipeline sync or changing state."""

import json
from pathlib import Path
from typing import Any

from vlp.config import Project
from vlp.dashboard.media import registered_episode
from vlp.util import sha256_json


def _report(path: Path) -> tuple[dict[str, Any], int]:
    if path.resolve(strict=True) != path.absolute():
        raise ValueError
    with path.open("rb") as stream:
        data = stream.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError
    report = json.loads(data)
    if not isinstance(report, dict):
        raise ValueError
    return report, path.stat().st_mtime_ns


def _text(value: Any) -> str:
    if value is None or value == [] or value == {}:
        return ""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 500 else text[:500] + "…"


def qa_details(project: Project, key: str, episode: str) -> dict[str, Any] | None:
    entry = registered_episode(project, key, episode, "final.mp4")
    if not entry:
        return None
    video, ep = entry
    items = ep.open_review_items()
    result: dict[str, Any] = {
        "status": "missing", "checks": [], "warnings": [],
        "review": [_text(item.get("detail") or item.get("id")) for item in items],
        "layout": "not applicable" if ep.imported else "unavailable",
    }
    layout_time = 0
    if not ep.imported:
        try:
            layout, layout_time = _report(video.parent / "work" / "layout.json")
            result["layout"] = {name: _text(layout.get(name)) if name in layout else None
                                for name in ("missing_glyphs", "overflow")}
        except (ValueError, OSError, RuntimeError):
            pass
    try:
        report, stamp = _report(video.parent / "qa.json")
        checks = []
        for name, check in report.items():
            if name.startswith("_"):
                continue
            if not isinstance(check, dict) or not isinstance(check.get("pass"), bool):
                raise ValueError
            checks.append({"name": name, "passed": check["pass"], "value": _text(check.get("value"))})
        if not checks or report.get("_pass") is not all(c["passed"] for c in checks):
            raise ValueError
        warnings = report.get("_warnings", [])
        if not isinstance(warnings, list):
            raise ValueError
        result["warnings"] = [
            _text(f"Slide {w.get('slide', '?')}: {w['message']}") if isinstance(w, dict) and "message" in w else _text(w)
            for w in warnings
        ]
        result["checks"] = sorted(checks, key=lambda check: check["passed"])
        if stamp < max(video.stat().st_mtime_ns, layout_time):
            result["status"] = "stale"
        elif not report["_pass"]:
            result["status"] = "failed"
        elif ep.state == "rendered" or ep.data["hashes"].get("qa") != sha256_json(report):
            result["status"] = "stale"
        else:
            result["status"] = "recorded"
    except FileNotFoundError:
        pass
    except (ValueError, OSError, RuntimeError):
        result["status"] = "invalid"
    return result
