import io
from unittest.mock import Mock

import pytest

from vlp.research.providers import ResponseTooLarge, http_get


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
