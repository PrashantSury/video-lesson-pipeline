import io
from pathlib import Path
from unittest.mock import Mock

import pytest

from vlp.research.providers import DuckDuckGoProvider, ResponseTooLarge, WebResult, http_get
from vlp.research.run import run_research


@pytest.mark.parametrize("size", [65_536, 65_537])
def test_http_get_accepts_responses_up_to_limit(monkeypatch, size):
    body = b"a" * size
    response = io.BytesIO(body)
    monkeypatch.setattr("urllib.request.urlopen", Mock(return_value=response))
    assert http_get("https://example.test", max_bytes=65_537) == body


def test_http_get_stops_at_first_byte_over_limit(monkeypatch):
    response = Mock(wraps=io.BytesIO(b"a" * 100))
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    urlopen = Mock(return_value=response)
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    with pytest.raises(ResponseTooLarge, match="8-byte limit"):
        http_get("https://example.test", max_bytes=8)
    response.read.assert_called_once_with(9)
    urlopen.assert_called_once()


def test_duckduckgo_parses_html_results(monkeypatch):
    fixture = Path(__file__).parent / "fixtures/duckduckgo-results.html"
    monkeypatch.setattr("vlp.research.providers.http_get", Mock(return_value=fixture.read_bytes()))
    assert DuckDuckGoProvider().search("number patterns") == [
        WebResult("Number patterns & sequences", "https://example.test/patterns",
                  "Compare square numbers using dot arrays.", "duckduckgo")
    ]


def test_duckduckgo_markup_change_is_logged_and_written_to_research_note(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr("vlp.research.providers.http_get", Mock(return_value=b"<html><article>New markup</article></html>"))
    result, note = run_research("number patterns", tmp_path, cfg={"providers": ["duckduckgo"]})
    assert result.web == []
    warning = "no recognizable DuckDuckGo result blocks"
    assert warning in caplog.text
    assert warning in note.read_text(encoding="utf-8")
