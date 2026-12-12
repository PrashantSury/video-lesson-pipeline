"""Pluggable web-search providers.

* wikipedia   keyless, stable public API (default first choice)
* duckduckgo  keyless HTML endpoint (best effort: it may rate-limit or change its markup)
* brave       key-based Brave Search API (set BRAVE_API_KEY)
* agent       no network: writes a request file for an AI agent with its own web-search tool
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from typing import Any

from vlp import __version__
from vlp.util import log, retry

USER_AGENT = f"vlp/{__version__} (video-lesson-pipeline; educational lesson research)"


@dataclass
class WebResult:
    title: str
    url: str
    snippet: str
    provider: str


class SearchProvider:
    name = "base"
    needs_key: str | None = None

    def available(self) -> bool:
        return self.needs_key is None or bool(os.environ.get(self.needs_key))

    def search(self, query: str, *, lang: str = "en", limit: int = 5) -> list[WebResult]:
        raise NotImplementedError


class ResponseTooLarge(ValueError):
    """The research response exceeded the configured byte limit."""


def http_get(url: str, headers: dict[str, str] | None = None, timeout: int = 20, *,
             max_bytes: int = 2 * 1024 * 1024) -> bytes:
    if max_bytes < 0:
        raise ValueError("max_bytes must be non-negative")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})

    def go() -> bytes:
        body = bytearray()
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            while chunk := resp.read(min(64 * 1024, max_bytes - len(body) + 1)):
                body.extend(chunk)
                if len(body) > max_bytes:
                    raise ResponseTooLarge(f"research response exceeds the {max_bytes}-byte limit")
        return bytes(body)
    return retry(go, attempts=3, base_delay=1.0, what=f"GET {url[:60]}",
                 give_up=lambda exc: isinstance(exc, ResponseTooLarge))


def _strip_tags(text: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", "", text)).split())


class WikipediaProvider(SearchProvider):
    name = "wikipedia"

    def search(self, query: str, *, lang: str = "en", limit: int = 5) -> list[WebResult]:
        """Latin-script words go to English Wikipedia, other scripts to the lesson language's wiki."""
        words = query.split()
        latin = " ".join(w for w in words if w.isascii())
        native = " ".join(w for w in words if not w.isascii())
        jobs = [(lang, native)] if native and lang != "en" else []
        jobs += [("en", latin or query)] if latin or not jobs else []
        per_job = [self._one(wl, q, limit) for wl, q in jobs]
        out: list[WebResult] = []
        for group in zip(*[g + [None] * (limit - len(g)) for g in per_job], strict=True):
            out += [r for r in group if r is not None]
        return out[:limit]

    def _one(self, wiki_lang: str, query: str, limit: int) -> list[WebResult]:
        params = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": query,
                                         "srlimit": limit, "format": "json", "utf8": 1})
        data = json.loads(http_get(f"https://{wiki_lang}.wikipedia.org/w/api.php?{params}"))
        out = []
        for hit in data.get("query", {}).get("search", []):
            title = hit["title"]
            url = f"https://{wiki_lang}.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
            out.append(WebResult(title, url, _strip_tags(hit.get("snippet", "")), self.name))
        return out


class _DDGParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.results: list[dict[str, str]] = []
        self._field: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        cls = a.get("class") or ""
        if tag == "a" and "result__a" in cls:
            self.results.append({"url": a.get("href") or "", "title": "", "snippet": ""})
            self._field = "title"
        elif "result__snippet" in cls and self.results:
            self._field = "snippet"

    def handle_endtag(self, tag: str) -> None:
        if tag in ("a", "td", "div"):
            self._field = None

    def handle_data(self, data: str) -> None:
        if self._field and self.results:
            self.results[-1][self._field] += data


class DuckDuckGoProvider(SearchProvider):
    name = "duckduckgo"

    def search(self, query: str, *, lang: str = "en", limit: int = 5) -> list[WebResult]:
        html = http_get("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})).decode("utf-8", "replace")
        parser = _DDGParser()
        parser.feed(html)
        if html.strip() and not parser.results:
            raise ValueError("no recognizable DuckDuckGo result blocks; markup may have changed or access may be blocked")
        out = []
        for r in parser.results:
            url = r["url"]
            if "uddg=" in url:
                url = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["uddg"][0])
            if url.startswith("http"):
                out.append(WebResult(" ".join(r["title"].split()), url, " ".join(r["snippet"].split()), self.name))
        return out[:limit]


class BraveProvider(SearchProvider):
    name = "brave"
    needs_key = "BRAVE_API_KEY"

    def search(self, query: str, *, lang: str = "en", limit: int = 5) -> list[WebResult]:
        params = urllib.parse.urlencode({"q": query, "count": limit})
        data = json.loads(http_get(f"https://api.search.brave.com/res/v1/web/search?{params}",
                                   {"Accept": "application/json",
                                    "X-Subscription-Token": os.environ.get("BRAVE_API_KEY", "")}))
        return [WebResult(r.get("title", ""), r.get("url", ""), _strip_tags(r.get("description", "")), self.name)
                for r in data.get("web", {}).get("results", [])][:limit]


PROVIDERS: dict[str, type[SearchProvider]] = {p.name: p for p in (WikipediaProvider, DuckDuckGoProvider, BraveProvider)}


def web_search(query: str, chain: list[str], *, lang: str, limit: int,
               registry: dict[str, Any] | None = None) -> tuple[list[WebResult], list[str]]:
    """Try providers in order; collect results from every one that works. Returns (results, notes)."""
    registry = registry or PROVIDERS
    results: list[WebResult] = []
    notes: list[str] = []
    seen: set[str] = set()
    for name in chain:
        if name not in registry:
            notes.append(f"{name}: unknown provider")
            continue
        provider = registry[name]()
        if not provider.available():
            notes.append(f"{name}: skipped (set {provider.needs_key})")
            continue
        try:
            found = provider.search(query, lang=lang, limit=limit)
        except Exception as exc:  # network errors must not stop planning; they are recorded
            log.warning("web search via %s failed: %s", name, exc)
            notes.append(f"{name}: failed ({type(exc).__name__}: {exc})")
            continue
        notes.append(f"{name}: {len(found)} result(s)")
        for r in found:
            if r.url not in seen:
                seen.add(r.url)
                results.append(r)
        if len(results) >= limit:
            break
    return results[:limit], notes
