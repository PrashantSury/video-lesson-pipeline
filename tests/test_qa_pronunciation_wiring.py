"""qa.gate() runs voice_sync_qa.check_pronunciation() automatically and records it in qa.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vlp.audio import voice_sync_qa
from vlp.qa import qa


def test_gate_calls_check_pronunciation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ep = tmp_path / "ep"
    (ep / "work").mkdir(parents=True)
    (ep / "work" / "timeline.json").write_text(json.dumps({"slides": [
        {"segs": [{"text": "दिवस म्हणजे उजेडाची वेळ."}]},
        {"segs": [{"text": "Read www.example.com now"}]},
    ]}), encoding="utf-8")

    class _Lesson:
        data: dict[str, Any] = {"subject": "marathi"}
        slides = [{"heading": "दिवस"}, {"heading": "Link"}]

    calls: list[str] = []
    real = voice_sync_qa.check_pronunciation

    def spy(spoken: str | None, displayed: str | None, **kw: Any) -> Any:
        calls.append(str(spoken))
        return real(spoken, displayed, **kw)

    monkeypatch.setattr(voice_sync_qa, "check_pronunciation", spy)
    report = qa.pronunciation_report(ep, _Lesson())  # type: ignore[arg-type]
    assert len(calls) == 2
    assert report["status"] == "FAIL"
    assert any(d["code"] == "UNPRONOUNCEABLE_URL" for d in report["defects"])

    import inspect
    src = inspect.getsource(qa.gate)
    assert "pronunciation_report(" in src and 'res["pronunciation"]' in src


def test_pronunciation_report_passes_clean_narration(tmp_path: Path) -> None:
    ep = tmp_path / "ep"
    (ep / "work").mkdir(parents=True)
    (ep / "work" / "timeline.json").write_text(json.dumps({"slides": [
        {"segs": [{"text": "आनंद म्हणजे सुख, आणि त्याच्या विरुद्ध दुःख."}]},
    ]}), encoding="utf-8")

    class _Lesson:
        data: dict[str, Any] = {"subject": "marathi"}
        slides = [{"heading": "आनंद × दुःख"}]

    report = qa.pronunciation_report(ep, _Lesson())  # type: ignore[arg-type]
    assert report["pass"] is True and report["defects"] == []
