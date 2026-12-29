"""`vlp sources fetch`: find missing reference material on OFFICIAL sites and file it into sources/.

Official sources only (the exam authority / education board). Every source is declared in
sources/<exam>/exam.yaml under `official_sources` (see sources/exam.example.yaml):

    id, publisher, authority (exam_authority | textbook_board), allowed_domains, adapter,
    document_types, entry_urls [{url, kinds, next_page_pattern, max_pages}]

Flow (nothing touches the network until the local gap check is done):

1. gap check   sources/<exam>/<class>/<paper>/<subject>/<kind>/ against the requested scope
               (--paper --subject --year --kind). LOCAL HIT targets are never fetched.
2. discovery   an adapter (registry `ADAPTERS`, ships with `html_links`) lists document links on the
               configured catalog pages. Links outside `allowed_domains` (and redirects out of them) are refused.
3. staging     a real run downloads into sources/inbox/fetch-<run-id>/ and records every item in run.json.
4. filing      the ingest classifier decides exam/class/paper/subject/kind; clear matches are filed, anything
               ambiguous or combined stays staged with a reason. Nothing is overwritten without --force.
5. provenance  one JSON line per item in sources/<exam>/<class>/provenance.jsonl (gitignored).

`--dry-run` runs steps 1-2 only (catalog pages and HEAD requests; no PDF is downloaded, no file written).
`--resume <run-id>` continues an interrupted run from its run.json without re-downloading finished items.

Only an `exam_authority` source may put a PDF in answer-keys/, and no answer JSON is ever generated here:
Human review is required through `vlp sources answers verify` or legacy `vlp sources key`.

Adding a site-specific adapter: write `def my_adapter(source, entry, fetcher) -> Discovery` and register it
with `@register_adapter("name")`; then use `adapter: name` in exam.yaml.
"""

from __future__ import annotations

import json
import re
import shutil
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

import yaml

from vlp.config import ConfigError
from vlp.sources.ingest import (
    Detection,
    KnownTree,
    classify,
    extract_text,
    infer_paper,
    normalize,
    say,
)
from vlp.sources.source_catalog import (
    CatalogConflict,
    ProvenanceInput,
    ScopeSpec,
    SourceCatalog,
)
from vlp.sources.source_destinations import resolve_destination
from vlp.sources.sources import FOLDERS, init_tree
from vlp.util import (
    atomic_write_bytes,
    atomic_write_json,
    is_windows_reserved,
    now_iso,
    replace_with_retry,
    sha256_bytes,
    sha256_file,
    windows_safe_name,
)

if TYPE_CHECKING:
    from vlp.lessons.exam_registry import Level

AUTHORITIES = ("exam_authority", "textbook_board", "supplementary_approved")
FETCH_KINDS = (
    "syllabus",
    "books",
    "previous-papers",
    "answer-keys",
    "practice-papers",
    "practice-answers",
    "marking-schemes",
    "practical-guides",
    "model-solutions",
    "model-drawings",
    "educational-references",
    "notes",
)
YEAR_KINDS = ("previous-papers", "answer-keys", "practice-papers", "practice-answers", "marking-schemes")
SET_KINDS = ("previous-papers", "answer-keys")
AUTHORITY_RESTRICTED_KINDS = {"answer-keys", "marking-schemes"}
MEDIUM_SENSITIVE_KINDS = {"previous-papers", "practice-papers", "books", "syllabus", "notes"}
DEFAULT_NEXT_PAGE = r"next|पुढील|page="
DEFAULT_MAX_PAGES = 5
USER_AGENT = "vlp-sources-fetch/0.1 (personal study tool; rate-limited)"
OTHER_DOC_EXT = (".zip", ".rar", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx")
LOCAL_IGNORED = {"readme.md", ".gitkeep", "desktop.ini", "thumbs.db"}
MAX_PDF_BYTES = 200 * 1024 * 1024
TRANSIENT_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})

# item statuses; resume skips DONE ones and continues the rest
DONE = ("filed", "duplicate", "link_only")


class FetchError(ConfigError):
    """Bad exam.yaml / bad request (reported as `error: ...`, exit code 2)."""


class TransportError(Exception):
    """One URL could not be fetched; `.reason` is a short machine-friendly code."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# ---------------------------------------------------------------- URLs
def normalize_url(url: str) -> str:
    """Absolute http(s) URL without fragment, lower-case scheme/host, default port dropped, ASCII-safe path."""
    p = urllib.parse.urlsplit(url.strip())
    scheme, host = p.scheme.lower(), (p.hostname or "").lower()
    try:
        port = p.port
    except ValueError:
        port = None
    netloc = host if port in (None, 80 if scheme == "http" else 443) else f"{host}:{port}"
    path = urllib.parse.quote(p.path or "/", safe="/%:@!$&'()*+,;=~-._")
    query = urllib.parse.quote(p.query, safe="/%:@!$&'()*+,;=~-._?")
    return urllib.parse.urlunsplit((scheme, netloc, path, query, ""))


def host_allowed(url: str, domains: tuple[str, ...]) -> bool:
    """http(s) only; host must equal an allowed domain or be a subdomain of one (strict suffix on a dot)."""
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or "").lower()
    if p.scheme.lower() not in ("http", "https") or not host:
        return False
    return any(host == d or host.endswith("." + d) for d in domains)


def _ext_is(url: str, exts: tuple[str, ...]) -> bool:
    return urllib.parse.urlsplit(url).path.lower().endswith(exts)


def is_pdf_url(url: str) -> bool:
    return _ext_is(url, (".pdf",))


# ---------------------------------------------------------------- config (exam.yaml)
@dataclass(frozen=True)
class Entry:
    url: str
    kinds: tuple[str, ...]
    next_page_pattern: str = DEFAULT_NEXT_PAGE
    max_pages: int = DEFAULT_MAX_PAGES


@dataclass(frozen=True)
class Source:
    id: str
    publisher: str
    authority: str
    allowed_domains: tuple[str, ...]
    adapter: str
    document_types: tuple[str, ...]
    entries: tuple[Entry, ...]

    def allows(self, url: str) -> bool:
        return host_allowed(url, self.allowed_domains)


def _strs(value: Any, what: str) -> tuple[str, ...]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise FetchError(f"exam.yaml: {what} must be a list of non-empty strings")
    return tuple(v.strip() for v in value)


def parse_sources(data: dict[str, Any]) -> list[Source]:
    """Validate exam.yaml `official_sources`. Unknown keys (e.g. later `book_sources`) are ignored."""
    raw = data.get("official_sources")
    if not isinstance(raw, list) or not raw:
        raise FetchError("exam.yaml has no `official_sources` (copy the schema from sources/exam.example.yaml)")
    out: list[Source] = []
    seen: set[str] = set()
    for i, s in enumerate(raw, 1):
        if not isinstance(s, dict):
            raise FetchError(f"exam.yaml: official_sources[{i}] must be a mapping")
        sid = str(s.get("id", "")).strip()
        where = f"official_sources[{sid or i}]"
        if not re.fullmatch(r"[a-z0-9][a-z0-9\-]*", sid):
            raise FetchError(f"exam.yaml: {where}.id must be a short slug (letters, digits, hyphens)")
        if sid in seen:
            raise FetchError(f"exam.yaml: duplicate source id {sid!r}")
        seen.add(sid)
        authority = str(s.get("authority", ""))
        if authority not in AUTHORITIES:
            raise FetchError(f"exam.yaml: {where}.authority must be one of {', '.join(AUTHORITIES)}")
        domains = tuple(d.lower().lstrip(".") for d in _strs(s.get("allowed_domains"), f"{where}.allowed_domains"))
        if any(re.search(r"[/:*\s]", d) for d in domains):
            raise FetchError(f"exam.yaml: {where}.allowed_domains must be bare host names like example.org")
        adapter = str(s.get("adapter", "html_links"))
        if adapter not in ADAPTERS:
            raise FetchError(f"exam.yaml: {where}.adapter {adapter!r} is not available (known: {', '.join(sorted(ADAPTERS))})")
        types = _strs(s.get("document_types"), f"{where}.document_types")
        bad = [t for t in types if t not in FETCH_KINDS]
        if bad:
            raise FetchError(f"exam.yaml: {where}.document_types has unknown {bad}; use {', '.join(FETCH_KINDS)}")
        entries: list[Entry] = []
        for e in s.get("entry_urls") or []:
            e = {"url": e} if isinstance(e, str) else e
            if not isinstance(e, dict) or not e.get("url"):
                raise FetchError(f"exam.yaml: {where}.entry_urls items need a `url`")
            url = normalize_url(str(e["url"]))
            if not host_allowed(url, domains):
                raise FetchError(f"exam.yaml: {where}: entry url {url} is outside allowed_domains")
            kinds = _strs(e["kinds"], f"{where} entry kinds") if e.get("kinds") else types
            if not set(kinds) <= set(types):
                raise FetchError(f"exam.yaml: {where}: entry kinds {list(kinds)} must be within document_types {list(types)}")
            pattern = str(e.get("next_page_pattern") or DEFAULT_NEXT_PAGE)
            try:
                re.compile(pattern)
            except re.error as exc:
                raise FetchError(f"exam.yaml: {where}: bad next_page_pattern: {exc}") from exc
            try:
                max_pages = max(1, int(e.get("max_pages") or DEFAULT_MAX_PAGES))
            except (TypeError, ValueError):
                raise FetchError(f"exam.yaml: {where}: max_pages must be a whole number (got {e.get('max_pages')!r})") from None
            entries.append(Entry(url, kinds, pattern, max_pages))
        if not entries:
            raise FetchError(f"exam.yaml: {where} needs at least one entry_urls item")
        out.append(Source(sid, str(s.get("publisher") or sid), authority, domains, adapter, types, tuple(entries)))
    return out


def read_yaml_strict(path: Path) -> dict[str, Any]:
    """{} for a missing or empty file; a clear FetchError naming the file for bad YAML or a non-mapping top level
    (never a silent {} that would later be reported as "no official_sources" / "not found")."""
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise FetchError(f"{path}: invalid YAML ({' '.join(str(exc).split())})") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise FetchError(f"{path}: cannot read ({exc})") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise FetchError(f"{path}: top level must be a mapping (key: value), not {type(data).__name__}")
    return data


_SLUG = re.compile(r"[^\W_][\w\-\u0900-\u097f]*")


def check_slug(value: str, what: str) -> str:
    """A path component that can never leave sources/: letters/digits (incl. Devanagari), '-' and '_' only,
    no leading dot/underscore/hyphen, no '/', '\\' or '..', and no Windows device name (CON, NUL, COM1 ...)."""
    if not isinstance(value, str) or not _SLUG.fullmatch(value) or is_windows_reserved(value) or len(value) > 80:
        raise FetchError(f"{what} {value!r} is not a safe name (use letters, digits and '-', e.g. class-4)")
    return value


def validate_scope(scope: Scope) -> None:
    check_slug(scope.exam, "--exam")
    check_slug(scope.klass, "--class")
    check_slug(scope.medium, "--medium")
    for p in scope.papers:
        check_slug(p, "--paper")
    for s in scope.subjects:
        check_slug(s, "--subject")
    for st in scope.sets:
        if not isinstance(st, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,16}", st):
            raise FetchError(f"--set {st!r} is not a valid set identifier")


def load_sources(root: Path, exam: str) -> list[Source]:
    check_slug(exam, "--exam")
    path = root / exam / "exam.yaml"
    if not path.is_file():
        raise FetchError(f"{path} not found. Run `vlp sources init --exam {exam} ...` and add `official_sources` to exam.yaml")
    return parse_sources(read_yaml_strict(path))


# ---------------------------------------------------------------- HTTP (pluggable; tests pass a fake)
@dataclass
class Response:
    url: str
    status: int
    content_type: str
    body: bytes
    retry_after: float | None = None


class HttpClient(Protocol):
    def request(self, url: str, *, method: str = "GET", allow: Callable[[str], bool] | None = None,
                data: bytes | None = None, headers: dict[str, str] | None = None) -> Response: ...


class _Guard(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow: Callable[[str], bool] | None):
        self.allow = allow

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        if self.allow is not None and not self.allow(urllib.parse.urljoin(req.full_url, newurl)):
            raise TransportError("redirect_outside_allowed_domains")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    stripped = value.strip()
    if stripped.isdigit():
        return float(stripped)
    return None


class UrllibClient:
    """Polite stdlib client: per-host rate limit, robots.txt, redirect guard, size caps, bounded transient retries."""

    def __init__(
        self,
        *,
        delay: float = 1.0,
        timeout: float = 30.0,
        user_agent: str = USER_AGENT,
        respect_robots: bool = True,
        max_retries: int = 2,
        max_retry_delay: float = 5.0,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        self.delay = delay
        self.timeout = timeout
        self.user_agent = user_agent
        self.respect_robots = respect_robots
        self.max_retries = max(0, max_retries)
        self.max_retry_delay = max(0.0, max_retry_delay)
        self._sleep = sleep
        self._monotonic = monotonic
        self._last = 0.0
        self._last_by_host: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    def _pause(self, host: str = "") -> None:
        key = host.lower()
        last = self._last_by_host.get(key, 0.0) if key else self._last
        now = self._monotonic()
        wait = last + self.delay - now
        if wait > 0:
            self._sleep(wait)
        stamp = self._monotonic()
        self._last = stamp
        if key:
            self._last_by_host[key] = stamp

    def _open(self, url: str, method: str, allow: Callable[[str], bool] | None, limit: int,
              data: bytes | None = None, headers: dict[str, str] | None = None) -> Response:
        req = urllib.request.Request(url, data=data, method=method, headers={"User-Agent": self.user_agent, **(headers or {})})
        opener = urllib.request.build_opener(_Guard(allow))
        try:
            with opener.open(req, timeout=self.timeout) as r:
                declared = r.headers.get("Content-Length")
                if method != "HEAD" and declared and declared.strip().isdigit() and int(declared) > limit:
                    raise TransportError("too_large")  # refused before buffering anything
                body = r.read(limit + 1) if method != "HEAD" else b""
                if len(body) > limit:
                    raise TransportError("too_large")
                return Response(
                    r.geturl(),
                    r.status,
                    r.headers.get("Content-Type", ""),
                    body,
                    _parse_retry_after(r.headers.get("Retry-After")),
                )
        except urllib.error.HTTPError as exc:
            hdrs = getattr(exc, "headers", None)
            retry_after = _parse_retry_after(hdrs.get("Retry-After") if hdrs else None)
            return Response(url, exc.code, "", b"", retry_after)
        except TimeoutError as exc:
            raise TransportError("timeout") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TransportError):
                raise exc.reason from exc
            if isinstance(exc.reason, TimeoutError):
                raise TransportError("timeout") from exc
            raise TransportError(f"network_error: {exc.reason}") from exc

    def _robots_ok(self, url: str, allow: Callable[[str], bool] | None = None) -> bool:
        p = urllib.parse.urlsplit(url)
        origin = f"{p.scheme}://{p.netloc}"
        host = (p.hostname or "").lower()
        # robots.txt may redirect (http -> https, www -> bare), but never off the source's allowed hosts
        robots_allow = allow or (lambda u: host_allowed(u, (host,)))
        if origin not in self._robots:
            rp: urllib.robotparser.RobotFileParser | None = urllib.robotparser.RobotFileParser()
            try:
                self._pause(host)
                r = self._open(origin + "/robots.txt", "GET", robots_allow, 512 * 1024)
                if r.status >= 400:
                    rp = None  # no robots.txt: allowed
                else:
                    rp.parse(r.body.decode("utf-8", "replace").splitlines())
            except (TransportError, OSError):
                rp = None
            self._robots[origin] = rp
        rp = self._robots[origin]
        return rp is None or rp.can_fetch(self.user_agent, url)

    def _do_open(self, url: str, method: str, allow: Callable[[str], bool] | None,
                 data: bytes | None = None, headers: dict[str, str] | None = None) -> Response:
        if data is None and not headers:
            return self._open(url, method, allow, MAX_PDF_BYTES)
        return self._open(url, method, allow, MAX_PDF_BYTES, data, headers)

    def request(self, url: str, *, method: str = "GET", allow: Callable[[str], bool] | None = None,
                data: bytes | None = None, headers: dict[str, str] | None = None) -> Response:
        if self.respect_robots and not self._robots_ok(url, allow):
            raise TransportError("disallowed_by_robots_txt")
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        for attempt in range(self.max_retries + 1):
            self._pause(host)
            try:
                resp = self._do_open(url, method, allow, data, headers)
            except TransportError as exc:
                is_transient = exc.reason == "timeout" or exc.reason.startswith("network_error:")
                if not is_transient or attempt >= self.max_retries:
                    raise
                self._sleep(min(self.max_retry_delay, 0.5 * (2**attempt)))
                continue
            if resp.status in TRANSIENT_HTTP_STATUSES and attempt < self.max_retries:
                backoff = resp.retry_after if resp.retry_after is not None else 0.5 * (2**attempt)
                self._sleep(min(self.max_retry_delay, max(0.0, backoff)))
                continue
            return resp
        raise AssertionError("unreachable")


def default_client(delay: float = 1.0) -> HttpClient:
    return UrllibClient(delay=delay)


class Fetcher:
    """Wraps a client for ONE source: refuses URLs and redirects outside its allowed_domains."""

    def __init__(self, client: HttpClient, source: Source):
        self.client, self.source = client, source

    def get(self, url: str, *, method: str = "GET", data: bytes | None = None,
            headers: dict[str, str] | None = None) -> Response:
        """GET (or HEAD). ``data``/``headers`` are only for POST form submissions (catalogs driven by form postbacks);
        they are passed to the client only when given, so a minimal client that only knows GET keeps working."""
        if not self.source.allows(url):
            raise TransportError("outside_allowed_domains")
        extra: dict[str, Any] = {}
        if data is not None:
            extra["data"] = data
        if headers:
            extra["headers"] = headers
        try:
            resp = self.client.request(url, method=method, allow=self.source.allows, **extra)
        except TransportError:
            raise
        except TimeoutError as exc:
            raise TransportError("timeout") from exc
        except OSError as exc:
            raise TransportError(f"network_error: {exc}") from exc
        if not self.source.allows(resp.url):
            raise TransportError("redirect_outside_allowed_domains")
        if resp.status == 429:
            raise TransportError("rate_limited_429")
        if resp.status >= 400:
            raise TransportError(f"http_{resp.status}")
        return resp


# ---------------------------------------------------------------- adapters
@dataclass
class Link:
    url: str
    text: str = ""
    title: str = ""
    context: str = ""


@dataclass
class Discovery:
    links: list[Link] = field(default_factory=list)
    rejected: list[dict[str, str]] = field(default_factory=list)  # {url, reason}
    warnings: list[str] = field(default_factory=list)
    pages: int = 0
    duplicates: int = 0  # repeated links the adapter already merged


Adapter = Callable[[Source, Entry, Fetcher], Discovery]
ADAPTERS: dict[str, Adapter] = {}


def register_adapter(name: str) -> Callable[[Adapter], Adapter]:
    def deco(fn: Adapter) -> Adapter:
        ADAPTERS[name] = fn
        return fn

    return deco


_BLOCKS = {"li", "tr", "p", "h1", "h2", "h3", "h4", "h5", "h6"}
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


def _squash(parts: list[str], cap: int = 400) -> str:
    return " ".join(" ".join(parts).split())[:cap]


class _Block:
    def __init__(self, tag: str):
        self.tag = tag
        self.parts: list[str] = []


class _LinkParser(HTMLParser):
    """<a href> + anchor text + title + nearest <li>/<tr>/<p>/<h*> text + the last heading seen."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[_Block] = []
        self.heading = ""
        self.anchors: list[dict[str, Any]] = []
        self._a: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCKS:
            if self.stack and self.stack[-1].tag == tag and tag in ("li", "p", "tr"):
                self.stack.pop()
            self.stack.append(_Block(tag))
        elif tag == "a":
            a = {k: v or "" for k, v in attrs}
            if a.get("href"):
                self._a = {"href": a["href"], "title": a.get("title", ""), "parts": [],
                           "block": self.stack[-1] if self.stack else None, "heading": self.heading}
                self.anchors.append(self._a)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._a = None
        elif tag in _BLOCKS:
            for i in range(len(self.stack) - 1, -1, -1):
                if self.stack[i].tag == tag:
                    blk = self.stack[i]
                    del self.stack[i:]
                    if tag in _HEADINGS:
                        self.heading = _squash(blk.parts, 120)
                    break

    def handle_data(self, data: str) -> None:
        for blk in self.stack:
            blk.parts.append(data)
        if self._a is not None:
            self._a["parts"].append(data)


def parse_links(html: str) -> list[dict[str, str]]:
    p = _LinkParser()
    p.feed(html)
    p.close()
    out = []
    for a in p.anchors:
        block = a["block"]
        ctx = _squash(block.parts) if block else ""
        if a["heading"]:
            ctx = f"{ctx} | {a['heading']}".strip(" |")
        out.append({"href": a["href"], "text": _squash(a["parts"], 200), "title": a["title"], "context": ctx})
    return out


def _decode(resp: Response) -> str:
    m = re.search(r"charset=([\w\-]+)", resp.content_type, re.I)
    try:
        return resp.body.decode(m.group(1) if m else "utf-8", errors="replace")
    except LookupError:
        return resp.body.decode("utf-8", errors="replace")


def _looks_document(url: str) -> bool:
    return is_pdf_url(url) or _ext_is(url, OTHER_DOC_EXT)


@register_adapter("html_links")
def html_links(source: Source, entry: Entry, fetcher: Fetcher) -> Discovery:
    """Plain static pages: every <a href> becomes a link; pagination links matching `next_page_pattern` are followed."""
    disc = Discovery()
    nxt = re.compile(entry.next_page_pattern, re.I)
    queue, visited, seen_links = [entry.url], set(), set()
    while queue and disc.pages < entry.max_pages:
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        try:
            resp = fetcher.get(url)
        except TransportError as exc:
            disc.warnings.append(f"{source.id}: {url}: {exc.reason} (catalog page skipped; has the site layout changed?)")
            continue
        disc.pages += 1
        for a in parse_links(_decode(resp)):
            if re.match(r"(?i)(mailto|javascript|tel):", a["href"].strip()):
                continue
            abs_url = normalize_url(urllib.parse.urljoin(resp.url, a["href"].strip()))
            is_next = not _looks_document(abs_url) and bool(
                nxt.search(a["text"]) or nxt.search(a["title"]) or nxt.search(abs_url))
            if not source.allows(abs_url):
                if _looks_document(abs_url) or is_next:
                    disc.rejected.append({"url": abs_url, "reason": "outside_allowed_domains"})
                continue
            if is_next:
                if abs_url not in visited:
                    queue.append(abs_url)
                continue
            if abs_url in seen_links:
                disc.duplicates += 1
                continue
            seen_links.add(abs_url)
            disc.links.append(Link(abs_url, a["text"], a["title"], a["context"]))
    if queue and disc.pages >= entry.max_pages:
        disc.warnings.append(f"{source.id}: stopped at max_pages={entry.max_pages}; more catalog pages exist")
    if disc.pages and not disc.links:
        disc.warnings.append(f"{source.id}: {entry.url}: no links found (site layout changed or wrong entry url?)")
    return disc


# ---------------------------------------------------------------- scope and gaps
@dataclass
class Scope:
    exam: str
    klass: str
    medium: str
    papers: list[str] = field(default_factory=list)
    subjects: list[str] = field(default_factory=list)
    years: list[int] = field(default_factory=list)
    kinds: list[str] = field(default_factory=list)
    sets: list[str] = field(default_factory=list)
    fetch_all: bool = False


@dataclass
class Target:
    paper: str
    subject: str
    kind: str
    year: int | None
    hit: bool
    evidence: str = ""
    set_id: str | None = None
    medium: str | None = None

    def label(self) -> str:
        details: list[str] = []
        if self.year is not None:
            details.append(str(self.year))
        if self.set_id is not None:
            details.append(f"set {self.set_id}")
        suffix = f" [{', '.join(details)}]" if details else ""
        return f"{self.paper}/{self.subject}/{self.kind}{suffix}"


def subject_dir(root: Path, scope: Scope, paper: str, subject: str) -> Path:
    return root / scope.exam / scope.klass / paper / subject


def _content_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.rglob("*")
                  if p.is_file() and not p.name.startswith(".") and p.name.lower() not in LOCAL_IGNORED)


def _load_level_optional(root: Path, exam: str, klass: str) -> Level | None:
    from vlp.lessons.exam_registry import RegistryError, load_level

    try:
        return load_level(root, exam, klass)
    except (RegistryError, FetchError, OSError, ValueError):
        return None


def _paper_subjects(root: Path, scope: Scope) -> list[tuple[str, str]]:
    class_dir = root / scope.exam / scope.klass
    cy = read_yaml_strict(class_dir / "class.yaml")
    if not cy:
        if scope.papers and scope.subjects:
            return [(p, s) for p in scope.papers for s in scope.subjects]
        state = "is empty" if (class_dir / "class.yaml").is_file() else "not found"
        raise FetchError(f"{class_dir / 'class.yaml'} {state}. Give --paper and --subject, or run "
                         f"`vlp sources init --exam {scope.exam} --class {scope.klass} --papers ... --subjects ...`")
    papers = [str(p) for p in cy.get("papers") or []]
    unknown = [p for p in scope.papers if p not in papers]
    if unknown:
        raise FetchError(f"paper {unknown} is not in {class_dir / 'class.yaml'} (papers: {', '.join(papers)})")
    pairs: list[tuple[str, str]] = []
    for paper in scope.papers or papers:
        py = read_yaml_strict(class_dir / paper / "paper.yaml").get("subjects")
        subs = [str(s) for s in (py if isinstance(py, dict) and py else cy.get("subjects") or [])]
        pairs += [(paper, s) for s in subs if not scope.subjects or s in scope.subjects]
    if not pairs:
        raise FetchError(f"no paper/subject in {class_dir / 'class.yaml'} matches --paper/--subject")
    return pairs


def _path_tag(path: Path, prefix: str) -> str | None:
    for part in path.parts[:-1]:
        if part.startswith(prefix) and len(part) > len(prefix):
            return part[len(prefix):]
    return None


def _matching_local_files(
    files: list[Path],
    *,
    year: int | None,
    medium: str | None,
    set_id: str | None,
    kind: str,
    subject: str | None,
) -> list[Path]:
    matched: list[Path] = []
    year_pat = re.compile(rf"(?<!\d){year}(?!\d)") if year is not None else None
    for path in files:
        if year_pat is not None:
            dir_year = _path_tag(path, "year-")
            if dir_year != str(year) and not year_pat.search(normalize(path.stem)):
                continue
        if set_id is not None:
            dir_set = _path_tag(path, "set-")
            file_set = detect_set(path.stem)
            if dir_set != set_id and file_set != set_id:
                continue
        if kind in MEDIUM_SENSITIVE_KINDS and medium:
            dir_med = _path_tag(path, "medium-")
            file_med = detect_medium_for_name(path.stem, subject)
            if (dir_med and dir_med != normalize(medium)) or (file_med and file_med != normalize(medium)):
                continue
        matched.append(path)
    return matched


def _catalog_hits(
    catalog: SourceCatalog,
    root: Path,
    scope: Scope,
    paper: str,
    subject: str,
    kind: str,
    year: int | None,
    set_id: str | None,
) -> list[str]:
    rows = catalog.query(
        exam=scope.exam,
        level=scope.klass,
        paper=paper,
        subject=subject,
        resource_type=kind,
        exam_year=year,
        set_id=set_id,
    )
    hits: list[str] = []
    want_med = normalize(scope.medium) if scope.medium else ""
    for row in rows:
        rel = row.get("relative_path")
        if not isinstance(rel, str) or not (root / rel).is_file():
            continue
        if kind in MEDIUM_SENSITIVE_KINDS and want_med:
            meds = {str(s.get("medium") or "") for s in row.get("scopes", []) if s.get("medium")}
            if meds and want_med not in meds:
                continue
        hits.append(Path(rel).name)
    return hits


def build_targets(
    root: Path,
    scope: Scope,
    sources: list[Source],
    *,
    catalog: SourceCatalog | None = None,
) -> list[Target]:
    supplied = {k for s in sources for k in s.document_types}
    kinds = [k for k in FETCH_KINDS if k in (scope.kinds or supplied)]
    level = _load_level_optional(root, scope.exam, scope.klass)
    paper_defs = {p.id: p for p in level.papers} if level else {}
    targets: list[Target] = []
    for paper, subject in _paper_subjects(root, scope):
        pdef = paper_defs.get(paper)
        declared_sets = pdef.sets if pdef else ()
        if scope.sets and declared_sets:
            unknown_sets = [st for st in scope.sets if st not in declared_sets]
            if unknown_sets:
                raise FetchError(f"set {unknown_sets} is not configured for {scope.exam}/{scope.klass}/{paper}")
        for kind in kinds:
            files = _content_files(subject_dir(root, scope, paper, subject) / kind)
            paper_files = _content_files(root / scope.exam / scope.klass / paper / kind)
            all_files = files + paper_files
            shared: list[str] = []
            if kind == "books":
                # Shared textbooks live once under sources/boards/<board>/...; an exam links them via exam.yaml book_sources:.
                from vlp.sources import boards

                # Only books of the requested medium count: a Marathi-medium fetch never treats an English book as a hit.
                dirs = boards.resolve_exam_book_sources(root, scope.exam, scope.klass, subject=subject, medium=scope.medium)
                shared = [_rel(b, root) for d in dirs for b in sorted(d.glob("*.pdf"))]
            years: list[int | None] = list(scope.years) if (scope.years and kind in YEAR_KINDS) else [None]
            sets: list[str | None] = (
                list(scope.sets or declared_sets) if (kind in SET_KINDS and (scope.sets or declared_sets)) else [None]
            )
            for year in years:
                for set_id in sets:
                    if scope.fetch_all:
                        targets.append(Target(paper, subject, kind, year, False, "fetch_all", set_id=set_id, medium=scope.medium))
                        continue
                    found = _matching_local_files(
                        all_files, year=year, medium=scope.medium, set_id=set_id, kind=kind, subject=subject
                    )
                    cat_hits = (
                        _catalog_hits(catalog, root, scope, paper, subject, kind, year, set_id)
                        if catalog is not None
                        else []
                    )
                    evidence = [p.name for p in found[:3]] + [f"catalog {n}" for n in cat_hits[:3]] + [
                        f"shared {b}" for b in shared[:3]
                    ]
                    targets.append(
                        Target(
                            paper,
                            subject,
                            kind,
                            year,
                            bool(found or cat_hits or shared),
                            ", ".join(evidence),
                            set_id=set_id,
                            medium=scope.medium,
                        )
                    )
    return targets


def _compatible(
    g: Target,
    paper: str | None,
    subject: str | None,
    kind: str | None,
    year: int | None,
    set_id: str | None = None,
) -> bool:
    return (
        paper in (None, g.paper)
        and subject in (None, g.subject)
        and kind in (None, g.kind)
        and (g.year is None or year in (None, g.year))
        and (g.set_id is None or set_id in (None, g.set_id))
    )


def _strict_gap(
    gaps: list[Target],
    paper: str,
    subject: str,
    kind: str,
    year: int | None,
    set_id: str | None = None,
) -> Target | None:
    for g in gaps:
        if (
            g.paper == paper
            and g.subject == subject
            and g.kind == kind
            and (g.year is None or g.year == year)
            and (g.set_id is None or g.set_id == set_id)
        ):
            return g
    return None


# ---------------------------------------------------------------- detail detection
_LANGS = {"marathi": "marathi", "मराठी": "marathi", "english": "english", "इंग्रजी": "english", "hindi": "hindi",
          "हिंदी": "hindi", "हिन्दी": "hindi", "urdu": "urdu", "उर्दू": "urdu"}
_LANG_RE = "|".join(sorted(map(re.escape, _LANGS), key=len, reverse=True))


def detect_year(text: str) -> int | None:
    t = normalize(text)
    if re.search(r"(?<!\d)20\d\d\s*[-/–]\s*\d{2,4}(?!\d)", unicodedata.normalize("NFC", text).translate(
            str.maketrans("०१२३४५६७८९", "0123456789"))):
        return None  # an academic-year span like 2025-26 is not a clear single year
    years = set(re.findall(r"(?<!\d)(20\d\d)(?!\d)", t))
    return int(next(iter(years))) if len(years) == 1 else None


def detect_set(name: str) -> str | None:
    t = normalize(name)
    found = set(re.findall(r"\bset\s*([a-d])\b", t)) | set(re.findall(r"संच\s*([a-d])\b", t)) \
        | set(re.findall(r"\b20\d\d\s+([a-d])\b", t)) | set(re.findall(r"\b([a-d])\s+set\b", t))
    return next(iter(found)).upper() if len(found) == 1 else None


def detect_medium_marker(text: str) -> str | None:
    """A medium stated as such ("Marathi medium", "मराठी माध्यम", "medium: english"); a bare language word is not."""
    t = normalize(text)
    found = {_LANGS[m] for m in re.findall(rf"({_LANG_RE})\s*(?:medium|माध्यम)", t)}
    found |= {_LANGS[m] for m in re.findall(rf"(?:medium|माध्यम)\s*:?\s*({_LANG_RE})", t)}
    return next(iter(found)) if len(found) == 1 else None


def detect_medium_for_name(name: str, subject: str | None) -> str | None:
    """Explicit marker, else the single language word that is not the subject itself (a bare "marathi" may be the subject)."""
    marker = detect_medium_marker(name)
    if marker:
        return marker
    words = {_LANGS[m] for m in re.findall(rf"({_LANG_RE})", normalize(name))} - {subject}
    return next(iter(words)) if len(words) == 1 else None


def detect_version(text: str) -> str | None:
    t = normalize(text)
    if re.search(r"\brevised\b|सुधारित", t):
        return "revised"
    if re.search(r"\bprovisional\b|\binterim\b|तात्पुरती", t):
        return "provisional"
    if re.search(r"\bfinal\b|अंतिम", t):
        return "final"
    return None


def detect_extra_kind(text: str, current: str | None) -> str | None:
    t = normalize(text)
    if re.search(r"\bmodel\s*drawings?\b", t):
        return "model-drawings"
    if re.search(r"\bmarking\s*schemes?\b|\brubrics?\b|गुणदान", t):
        return "marking-schemes"
    if re.search(r"\bpractice\s*answers?\b|\bmodel\s*answers?\b", t):
        return "practice-answers"
    if re.search(r"\bmodel\s*solutions?\b|\bworked\s*solutions?\b", t):
        return "model-solutions"
    if re.search(r"\bpractical\s*guides?\b", t):
        return "practical-guides"
    if current is None and re.search(r"\beducational\s*references?\b|\breference\b", t):
        return "educational-references"
    return current


CANON_PAPER = re.compile(r"^\d{4}-[A-D]-[a-z]+\.pdf$")
CANON_KEY = re.compile(r"^\d{4}-[A-D]\.pdf$")


def canonical_name(kind: str, orig: str, name_blob: str, text: str, subject: str | None) -> tuple[str, bool]:
    """(filename, renamed). Renames only when every identifying detail is clear; otherwise keeps `orig`."""
    if kind == "previous-papers":
        if CANON_PAPER.match(orig):
            return orig, False
        year = detect_year(name_blob) or detect_year(text)
        set_, medium = detect_set(name_blob), detect_medium_for_name(name_blob, subject)
        if year and set_ and medium:
            return f"{year}-{set_}-{medium}.pdf", True
    elif kind == "answer-keys":
        if CANON_KEY.match(orig):
            return orig, False
        year, set_ = detect_year(name_blob) or detect_year(text), detect_set(name_blob)
        if year and set_:
            return f"{year}-{set_}.pdf", True
    return orig, False


def safe_filename(url: str, fallback: str = "download") -> str:
    name = urllib.parse.unquote(Path(urllib.parse.urlsplit(url).path).name)
    name = re.sub(r"[^\w.\-\u0900-\u097f]+", "_", unicodedata.normalize("NFC", name)).strip("._") or fallback
    return windows_safe_name(name if name.lower().endswith(".pdf") else name + ".pdf")


# ---------------------------------------------------------------- run state
@dataclass
class Item:
    url: str
    source: str
    publisher: str
    authority: str
    text: str = ""
    title: str = ""
    context: str = ""
    kind_hint: str | None = None
    status: str = "pending"  # pending downloaded filed staged duplicate conflict link_only failed
    reason: str = ""
    file: str = ""  # staged file name inside the run folder
    orig_name: str = ""
    sha256: str = ""
    destination: str = ""  # relative to the sources root
    kind: str = ""
    proposed: str = ""
    note: str = ""
    logged: str = ""  # last status written to provenance.jsonl
    source_id: str = ""


@dataclass
class Run:
    run_id: str
    scope: Scope
    created: str
    gaps: list[Target] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    rejected: list[dict[str, str]] = field(default_factory=list)
    out_of_scope: list[dict[str, str]] = field(default_factory=list)
    duplicate_links: int = 0

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Run:
        def pick(klass: type, data: dict[str, Any]) -> Any:
            names = {f.name for f in fields(klass)}
            return klass(**{k: v for k, v in data.items() if k in names})

        return cls(run_id=d["run_id"], scope=pick(Scope, d["scope"]), created=d.get("created", ""),
                   gaps=[pick(Target, g) for g in d.get("gaps", [])], items=[pick(Item, i) for i in d.get("items", [])],
                   warnings=d.get("warnings", []), rejected=d.get("rejected", []), out_of_scope=d.get("out_of_scope", []),
                   duplicate_links=d.get("duplicate_links", 0))


def inbox_dir(root: Path) -> Path:
    return root / "inbox"


def run_path(root: Path, run_id: str) -> Path:
    return inbox_dir(root) / f"fetch-{run_id}"


def provenance_path(root: Path, scope: Scope) -> Path:
    return root / scope.exam / scope.klass / "provenance.jsonl"


def _rel(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(path)


def _read_provenance(root: Path, scope: Scope) -> list[dict[str, Any]]:
    path = provenance_path(root, scope)
    out: list[dict[str, Any]] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):  # a hand-edited or truncated line is skipped, never a crash
                out.append(rec)
    return out


def _log(root: Path, run: Run, item: Item) -> None:
    if item.status in ("pending", "downloaded") or item.status == item.logged:
        return
    path = provenance_path(root, run.scope)
    path.parent.mkdir(parents=True, exist_ok=True)
    rec = {"run_id": run.run_id, "url": item.url, "accessed_at": now_iso(), "publisher": item.publisher,
           "authority": item.authority, "source": item.source, "kind": item.kind or item.kind_hint or "",
           "sha256": item.sha256, "destination": item.destination, "decision": item.status, "reason": item.reason,
           "title": item.text or item.title}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    item.logged = item.status


# ---------------------------------------------------------------- discovery
@dataclass
class Plan:
    run: Run
    sources: dict[str, Source]
    targets: list[Target]
    tree: KnownTree


def _name_blob(link: Link) -> str:
    stem = Path(urllib.parse.unquote(urllib.parse.urlsplit(link.url).path)).stem
    return re.sub(r"[./\\]+", " ", f"{link.text} {link.title} {stem}").strip()


def _pre_detect(link: Link, scope: Scope, tree: KnownTree) -> Detection:
    det = classify(_name_blob(link) + ".pdf", link.context, tree)
    det.exam = scope.exam
    det.ambiguous.pop("exam", None)
    if det.paper is None and "paper" not in det.ambiguous:
        det.paper = infer_paper(det, tree)
    return det


def discover(root: Path, scope: Scope, sources: list[Source], gaps: list[Target], client: HttpClient, tree: KnownTree,
             run: Run) -> None:
    """Fill run.items / warnings / rejected / out_of_scope. Reads catalog pages and HEADs only; never downloads a PDF."""
    wanted = {g.kind for g in gaps}
    seen: set[str] = set()
    fetched_before = {r["url"] for r in _read_provenance(root, scope) if r.get("decision") in ("filed", "duplicate")
                      and r.get("destination") and (root / r["destination"]).is_file()}
    for src in sources:
        fetcher = Fetcher(client, src)
        for entry in src.entries:
            ekinds = set(entry.kinds) & wanted
            if not ekinds:
                continue
            disc = ADAPTERS[src.adapter](src, entry, fetcher)
            run.warnings += disc.warnings
            run.duplicate_links += disc.duplicates
            run.rejected += [{**r, "source": src.id} for r in disc.rejected]
            if disc.pages == 0 and not disc.warnings:
                run.warnings.append(f"{src.id}: {entry.url}: no catalog page could be read")
            for link in disc.links:
                url = normalize_url(link.url)
                if url in seen:
                    run.duplicate_links += 1
                    continue
                seen.add(url)
                item, why = _consider(link, url, src, ekinds, scope, gaps, tree)
                if why:
                    run.out_of_scope.append({"url": url, "reason": why, "source": src.id})
                    continue
                if item is None:
                    continue
                if url in fetched_before:
                    item.status = "duplicate"
                    item.reason = "already_fetched (URL recorded in provenance.jsonl; file still present)"
                elif item.status == "pending" and not is_pdf_url(url):
                    _probe(item, fetcher)
                run.items.append(item)


def _consider(link: Link, url: str, src: Source, ekinds: set[str], scope: Scope, gaps: list[Target], tree: KnownTree
              ) -> tuple[Item | None, str | None]:
    det = _pre_detect(link, scope, tree)
    blob = f"{_name_blob(link)} {link.context}"
    detected_kind = detect_extra_kind(blob, det.kind)
    doc = _looks_document(url)
    if not doc and detected_kind is None:
        return None, None  # navigation / unrelated link
    if detected_kind and detected_kind not in ekinds:
        return None, f"kind {detected_kind} not wanted from this catalog entry"
    if det.klass not in (None, scope.klass):
        return None, f"other class ({det.klass})"
    marker = detect_medium_marker(blob)
    if marker and marker != normalize(scope.medium):
        return None, f"other medium ({marker})"
    kind = detected_kind or (next(iter(ekinds)) if len(ekinds) == 1 else None)
    year = detect_year(_name_blob(link)) or detect_year(link.context)
    if scope.years and kind in YEAR_KINDS and year and year not in scope.years:
        return None, f"other year ({year})"
    set_id = detect_set(_name_blob(link)) or detect_set(link.context)
    if scope.sets and kind in SET_KINDS and set_id and set_id not in scope.sets:
        return None, f"other set ({set_id})"
    subj_cands = det.ambiguous.get("subject", [])
    subj_match = any(_compatible(g, det.paper, det.subject, kind, year, set_id) for g in gaps)
    if not subj_match and not det.subject and subj_cands:
        subj_match = any(_compatible(g, det.paper, s, kind, year, set_id) for s in subj_cands for g in gaps)
    if not subj_match:
        return None, "no matching gap (already local or outside the requested scope)"
    item = Item(url=url, source=src.id, publisher=src.publisher, authority=src.authority, text=link.text, title=link.title,
                context=link.context, kind_hint=kind)
    if _ext_is(url, OTHER_DOC_EXT):
        item.status, item.reason = "link_only", "unsupported_file_type"
    if det.paper and det.subject and kind:
        g = _strict_gap(gaps, det.paper, det.subject, kind, year, set_id)
        if g:
            name, _ = canonical_name(kind, safe_filename(url), _name_blob(link), link.context, det.subject)
            item.proposed = f"{scope.exam}/{scope.klass}/{det.paper}/{det.subject}/{kind}/{name}"
    return item, None


def _probe(item: Item, fetcher: Fetcher) -> None:
    """Non-.pdf link: HEAD it. application/pdf -> downloadable; anything else is a viewer/portal page (link_only)."""
    try:
        resp = fetcher.get(item.url, method="HEAD")
    except TransportError as exc:
        item.status, item.reason = "link_only", f"non_downloadable_viewer (HEAD failed: {exc.reason})"
        return
    if "pdf" not in resp.content_type.lower():
        item.status, item.reason = "link_only", "non_downloadable_viewer"


# ---------------------------------------------------------------- download + filing
def _download(run_dir: Path, idx: int, item: Item, fetcher: Fetcher) -> None:
    resp = fetcher.get(item.url)
    if b"%PDF-" not in resp.body[:1024]:
        if "html" in resp.content_type.lower() or resp.body.lstrip()[:1] == b"<":
            item.status, item.reason = "link_only", "non_downloadable_viewer"
            return
        raise TransportError("not_a_pdf")
    item.orig_name = safe_filename(item.url, f"item-{idx}")
    item.file = f"{idx:03d}-{item.orig_name}"
    atomic_write_bytes(run_dir / item.file, resp.body)
    item.sha256 = sha256_bytes(resp.body)
    item.status = "downloaded"


def _stage(item: Item, reason: str) -> None:
    item.status, item.reason = "staged", reason


def _match_registry_paper(level: Level | None, text: str, scope: Scope) -> tuple[str | None, list[str]]:
    """Match non-numeric registry paper IDs or stage tokens when heuristic paper detection finds none."""
    if level is None or len(level.papers) < 2:
        return None, []
    lowered = text.lower()
    in_scope = [p for p in level.papers if not scope.papers or p.id in scope.papers]
    id_hits = [
        p.id for p in in_scope
        if re.search(rf"(?<![a-z0-9]){re.escape(p.id.lower())}(?![a-z0-9])", lowered)
    ]
    if len(id_hits) == 1:
        return id_hits[0], []
    if len(id_hits) > 1:
        return None, sorted(id_hits)
    stage_hits = [
        p.id for p in in_scope
        if p.stage and re.search(rf"(?<![a-z0-9]){re.escape(p.stage.lower())}(?![a-z0-9])", lowered.replace(" ", "-"))
    ]
    if len(stage_hits) == 1:
        return stage_hits[0], []
    if len(stage_hits) > 1:
        return None, sorted(stage_hits)
    return None, []


def _resolve_combined_paper(
    level: Level | None,
    det: Detection,
    scope: Scope,
    cands: list[str],
) -> tuple[str | None, tuple[str, ...]]:
    """Return (paper_id, subjects) if a multi-subject candidate cleanly maps to one paper within scope."""
    from vlp.lessons.exam_registry import RegistryError

    if level is None or len(cands) < 2:
        return None, ()
    if scope.subjects and not (set(cands) <= set(scope.subjects)):
        return None, ()
    if det.paper:
        try:
            pdef = level.resolve(det.paper)
        except RegistryError:
            return None, ()
        return (pdef.id, tuple(sorted(cands))) if set(cands) <= set(pdef.subjects) else (None, ())
    matching = [p for p in level.papers if set(cands) <= set(p.subjects) and (not scope.papers or p.id in scope.papers)]
    if len(matching) == 1:
        return matching[0].id, tuple(sorted(cands))
    return None, ()


def _decide(
    root: Path,
    run: Run,
    item: Item,
    run_dir: Path,
    tree: KnownTree,
    src: Source,
    *,
    force: bool,
    ocr: bool,
    ocr_lang: str,
    seen_sha: dict[str, str],
    catalog: SourceCatalog | None = None,
) -> None:
    """Classify the downloaded PDF and file it, or leave it staged with a reason. Never overwrites without force."""
    scope = run.scope
    staged = run_dir / item.file
    if item.sha256 in seen_sha and seen_sha[item.sha256] != item.url:
        item.status, item.reason = "duplicate", f"same content as {seen_sha[item.sha256]}"
        staged.unlink(missing_ok=True)
        item.file = ""
        return
    text, note = extract_text(staged, ocr=ocr, ocr_lang=ocr_lang)
    item.note = note
    blob = re.sub(r"[./\\]+", " ", f"{item.text} {item.title} {Path(item.orig_name).stem}").strip()
    det = classify(blob + ".pdf", f"{item.context}\n{text}", tree)
    det.exam = scope.exam
    det.ambiguous.pop("exam", None)
    if det.klass not in (None, scope.klass):
        return _stage(item, f"class_mismatch: looks like {det.klass}, requested {scope.klass}")
    det.klass = scope.klass
    marker = detect_medium_marker(f"{blob} {item.context} {text[:2000]}")
    if marker and marker != normalize(scope.medium):
        return _stage(item, f"medium_mismatch: looks like {marker} medium, requested {scope.medium}")
    kind = detect_extra_kind(f"{blob} {item.context}", det.kind) or item.kind_hint
    if det.paper is None and "paper" not in det.ambiguous:
        det.paper = infer_paper(det, tree)

    level = _load_level_optional(root, scope.exam, scope.klass)
    if det.paper is None and "paper" not in det.ambiguous:
        matched_paper, paper_ambig = _match_registry_paper(level, f"{blob} {item.context}", scope)
        if matched_paper:
            det.paper = matched_paper
        elif paper_ambig:
            det.ambiguous["paper"] = paper_ambig
    combo_cands = det.ambiguous.get("subject", [])
    combo_paper, combo_subjects = _resolve_combined_paper(level, det, scope, combo_cands)
    if combo_paper and combo_subjects:
        det.paper = combo_paper
        det.ambiguous.pop("subject", None)

    problems = [f"{n} ambiguous ({', '.join(c)}; combined or shared material stays staged)"
                for n, c in det.ambiguous.items() if n in ("paper", "subject", "class")]
    if problems:
        return _stage(item, "ambiguous: " + "; ".join(problems))
    if combo_subjects:
        paper = det.paper
        subjects = combo_subjects
        scope_kind = "paper"
    else:
        missing = [n for n, v in (("paper", det.paper), ("subject", det.subject), ("kind", kind)) if not v]
        if missing:
            return _stage(item, f"missing: could not detect {', '.join(missing)}; file it by hand with `vlp sources ingest`")
        assert det.paper and det.subject
        paper = det.paper
        subjects = (det.subject,)
        scope_kind = "subject"
    if not kind:
        return _stage(item, "missing: could not detect kind; file it by hand with `vlp sources ingest`")
    item.kind = kind
    if kind not in src.document_types:
        return _stage(item, f"kind_not_allowed_for_source: {src.id} may supply {', '.join(src.document_types)}")
    if kind in AUTHORITY_RESTRICTED_KINDS and src.authority != "exam_authority":
        return _stage(item, "unverified_key_authority: only exam_authority sources may file answer keys")
    year = detect_year(blob) or detect_year(item.context) or detect_year(text[:2000]) if kind in YEAR_KINDS else None
    set_id = detect_set(f"{blob} {item.context}") or detect_set(text[:2000])
    version = (
        detect_version(f"{blob} {item.context} {text[:1000]}")
        if kind in {"answer-keys", "marking-schemes", "practice-answers"}
        else None
    )
    release = version
    if version == "final":
        version = None  # keep canonical YYYY-S.pdf layout unless provisional/revised distinguishes releases
    if not any(_strict_gap(run.gaps, paper, subj, kind, year, set_id) for subj in subjects):
        if any(g.paper == paper and g.subject in subjects and g.kind == kind and g.year for g in run.gaps) and not year:
            return _stage(item, "year_unclear: could not read a single year, so it cannot satisfy a --year gap")
        if any(g.paper == paper and g.subject in subjects and g.kind == kind and g.set_id for g in run.gaps) and not set_id:
            return _stage(item, "set_unclear: could not read a single set, so it cannot satisfy a --set gap")
        return _stage(
            item,
            f"no_matching_gap: {paper}/{'+'.join(subjects)}/{kind} is already local or outside the requested scope",
        )

    single_subject = subjects[0] if len(subjects) == 1 else None
    name, renamed = canonical_name(kind, item.orig_name, blob, f"{item.context}\n{text[:2000]}", single_subject)
    use_resolver = level is not None and (scope_kind == "paper" or version is not None or kind not in FOLDERS)
    if use_resolver:
        assert level is not None
        pdef = level.resolve(paper)
        dest_obj = resolve_destination(
            root,
            level,
            kind,
            name,
            scope=scope_kind,
            stage=pdef.stage,
            paper=paper,
            subjects=subjects,
            year=year if scope_kind == "paper" else None,
            medium=scope.medium if (scope_kind == "paper" and level.medium) else None,
            set_id=set_id if scope_kind == "paper" or version else None,
            version=version,
            digest=item.sha256,
        )
        dest_rel = dest_obj.relative_path
    else:
        dest_obj = None
        dest_rel = Path(scope.exam) / scope.klass / paper / subjects[0] / kind / name
    dest = root / dest_rel
    dest_dir = dest.parent
    item.proposed = dest_rel.as_posix()

    if catalog is not None:
        primary_scope = ScopeSpec(
            scope=scope_kind,
            resource_type=kind,
            exam=scope.exam,
            level=scope.klass,
            paper=paper,
            subject=subjects[0] if len(subjects) == 1 else None,
            medium=scope.medium,
            exam_year=year,
            set_id=set_id,
            version=release,
        )
        extra_scopes = [
            ScopeSpec(
                scope=scope_kind,
                resource_type=kind,
                exam=scope.exam,
                level=scope.klass,
                paper=paper,
                subject=subj,
                medium=scope.medium,
                exam_year=year,
                set_id=set_id,
                version=release,
            )
            for subj in subjects
        ]
        prov = ProvenanceInput(
            ingestion_method="fetch",
            source_authority=src.authority,
            channel_ref=run.run_id,
            source_url=item.url,
            decision="filed",
        )
        existing = catalog.get_by_sha256(item.sha256)
        if existing is not None and (root / existing["relative_path"]).is_file():
            res = catalog.register_existing(
                existing["relative_path"],
                original_filename=existing["original_filename"],
                primary_scope=primary_scope,
                scopes=extra_scopes,
                provenance=ProvenanceInput(
                    ingestion_method="fetch",
                    source_authority=src.authority,
                    channel_ref=run.run_id,
                    source_url=item.url,
                    decision="duplicate",
                    reason=f"identical to existing {Path(existing['relative_path']).name}",
                ),
            )
            item.status = "duplicate"
            item.destination = res.relative_path
            item.source_id = res.source_id
            item.reason = f"identical to existing {Path(res.relative_path).name}"
            staged.unlink(missing_ok=True)
            item.file = ""
            return
        if dest.exists() and sha256_file(dest) != item.sha256:
            if not force:
                item.status, item.destination = "conflict", dest_rel.as_posix()
                item.reason = "a DIFFERENT file with this name exists (use --force to replace)"
                return
            dest.unlink()
        if scope_kind == "subject" and kind in FOLDERS:
            init_tree(root, scope.exam, scope.klass, [paper], [subjects[0]])
        try:
            res = catalog.promote_and_register(
                staged,
                dest_obj if dest_obj is not None else dest_rel,
                original_filename=item.orig_name or name,
                primary_scope=primary_scope,
                scopes=extra_scopes,
                provenance=prov,
                verification_status="unverified",
                indexing_status="pending",
            )
        except CatalogConflict as exc:
            item.status, item.destination = "conflict", exc.target_relative_path
            item.reason = "a DIFFERENT file with this name exists (use --force to replace)"
            return
        item.file = ""
        item.destination = res.relative_path
        item.source_id = res.source_id
        item.status = "duplicate" if res.outcome == "duplicate" else "filed"
        item.reason = "canonical_name" if (renamed and res.outcome == "filed") else res.outcome
        return

    for other in sorted(dest_dir.glob("*.pdf")) if dest_dir.is_dir() else []:
        if sha256_file(other) == item.sha256:
            item.status, item.reason = "duplicate", f"identical to existing {other.name}"
            item.destination = _rel(other, root)
            staged.unlink(missing_ok=True)
            item.file = ""
            return
    if dest.exists() and not force:
        item.status, item.destination = "conflict", _rel(dest, root)
        item.reason = "a DIFFERENT file with this name exists (use --force to replace)"
        return
    if scope_kind == "subject" and kind in FOLDERS:
        init_tree(root, scope.exam, scope.klass, [paper], [subjects[0]])
    dest_dir.mkdir(parents=True, exist_ok=True)
    tmp = dest_dir / f".{name}.part"
    shutil.copy2(staged, tmp)
    replace_with_retry(tmp, dest)
    staged.unlink(missing_ok=True)
    item.file, item.destination, item.status = "", _rel(dest, root), "filed"
    item.reason = "canonical_name" if renamed else "filed"


def _execute(
    root: Path,
    run: Run,
    run_dir: Path,
    sources: dict[str, Source],
    client: HttpClient,
    tree: KnownTree,
    *,
    force: bool,
    ocr: bool,
    ocr_lang: str,
    catalog: SourceCatalog | None = None,
) -> None:
    seen_sha = {i.sha256: i.url for i in run.items if i.status == "filed" and i.sha256}
    state = run_dir / "run.json"
    for idx, item in enumerate(run.items, 1):
        if item.status in DONE:
            continue
        src = sources.get(item.source)
        try:
            if src is None:
                item.status, item.reason = "failed", f"unknown_source: {item.source} is no longer in exam.yaml"
            else:
                if not (item.file and (run_dir / item.file).is_file()):
                    _download(run_dir, idx, item, Fetcher(client, src))
                if item.status != "link_only":
                    _decide(
                        root,
                        run,
                        item,
                        run_dir,
                        tree,
                        src,
                        force=force,
                        ocr=ocr,
                        ocr_lang=ocr_lang,
                        seen_sha=seen_sha,
                        catalog=catalog,
                    )
                    if item.status in ("filed", "staged") and item.sha256:
                        seen_sha.setdefault(item.sha256, item.url)
        except TransportError as exc:
            item.status, item.reason = "failed", exc.reason
        except Exception as exc:  # one bad item never stops the run; --resume retries it
            item.status, item.reason = "failed", f"{type(exc).__name__}: {exc}"
        _log(root, run, item)
        atomic_write_json(state, run.to_json())


# ---------------------------------------------------------------- entry point
@dataclass
class FetchResult:
    run: Run
    targets: list[Target]
    dry_run: bool
    run_dir: Path | None = None
    indexed: list[Path] = field(default_factory=list)
    index_errors: list[str] = field(default_factory=list)

    @property
    def failed(self) -> int:
        return sum(1 for i in self.run.items if i.status == "failed")

    def missing_targets(self) -> list[Target]:
        """Targets that were gaps at run start and were not satisfied by a filed/duplicate item."""
        if not self.targets:
            return []
        settled = [i for i in self.run.items if i.status in ("filed", "duplicate") and i.destination]
        missing: list[Target] = []
        for t in self.targets:
            if t.hit:
                continue
            satisfied = False
            for it in settled:
                rel = Path(it.destination)
                parts = rel.parts
                if len(parts) < 4 or parts[2] != t.paper:
                    continue
                if t.kind and it.kind and it.kind != t.kind:
                    continue
                if t.year is not None and str(t.year) not in rel.as_posix():
                    continue
                if t.set_id is not None and detect_set(rel.stem) != t.set_id and f"set-{t.set_id}" not in parts:
                    continue
                if t.subject in parts or (len(parts) >= 4 and parts[3] == t.kind):
                    satisfied = True
                    break
            if not satisfied:
                missing.append(t)
        return missing


def _new_run_id(root: Path) -> str:
    base = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_id, n = base, 1
    while run_path(root, run_id).exists():
        n += 1
        run_id = f"{base}-{n}"
    return run_id


def fetch(
    root: Path,
    scope: Scope,
    *,
    client: HttpClient,
    dry_run: bool = False,
    force: bool = False,
    index: bool = True,
    ocr: bool = False,
    ocr_lang: str = "eng",
    resume: str | None = None,
    catalog: SourceCatalog | None = None,
) -> FetchResult:
    tree = KnownTree.load(root)
    if catalog is not None and not dry_run:
        catalog.reconcile()
    if resume:
        if not re.fullmatch(r"[\w\-]+", resume):
            raise FetchError(f"bad run id {resume!r}")
        state = run_path(root, resume) / "run.json"
        if not state.is_file():
            raise FetchError(f"no run to resume: {state} not found")
        run = Run.from_json(json.loads(state.read_text(encoding="utf-8")))
        validate_scope(run.scope)
        sources = {s.id: s for s in load_sources(root, run.scope.exam)}
        result = FetchResult(run, [], dry_run, run_path(root, resume))
        if dry_run:
            return result
        _execute(
            root,
            run,
            result.run_dir,  # type: ignore[arg-type]
            sources,
            client,
            tree,
            force=force,
            ocr=ocr,
            ocr_lang=ocr_lang,
            catalog=catalog,
        )
    else:
        validate_scope(scope)
        src_list = load_sources(root, scope.exam)
        unknown = [k for k in scope.kinds if k not in FETCH_KINDS]
        if unknown:
            raise FetchError(f"unknown --kind {unknown}; use {', '.join(FETCH_KINDS)}")
        targets = build_targets(root, scope, src_list, catalog=catalog)
        gaps = [t for t in targets if not t.hit]
        run = Run(run_id="dry-run" if dry_run else _new_run_id(root), scope=scope, created=now_iso(), gaps=gaps)
        result = FetchResult(run, targets, dry_run)
        if gaps:
            discover(root, scope, src_list, gaps, client, tree, run)
        if dry_run or not run.items:
            return result
        result.run_dir = run_path(root, run.run_id)
        result.run_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(result.run_dir / "run.json", run.to_json())
        for item in run.items:  # items already settled during discovery (link_only, duplicate)
            _log(root, run, item)
        _execute(
            root,
            run,
            result.run_dir,
            {s.id: s for s in src_list},
            client,
            tree,
            force=force,
            ocr=ocr,
            ocr_lang=ocr_lang,
            catalog=catalog,
        )
    if index:
        from vlp.sources.sources import index_filed

        index_filed(root, [(root / it.destination, it.source_id) for it in run.items
                           if it.status in ("filed", "duplicate") and it.destination],
                    result, catalog, ocr=ocr, ocr_lang=ocr_lang)
    return result


# ---------------------------------------------------------------- output
def report(result: FetchResult, root: Path, printer: Callable[[str], None] = say) -> None:
    run, sc = result.run, result.run.scope
    printer(f"{'DRY RUN: nothing is downloaded or written. ' if result.dry_run else ''}"
            f"exam {sc.exam} / {sc.klass} / medium {sc.medium}" + (f"   run {run.run_id}" if not result.dry_run else ""))
    if result.targets:
        printer("local coverage:")
        for t in result.targets:
            extra = f"   ({t.evidence})" if t.hit and t.evidence else ""
            printer(f"  {'LOCAL HIT' if t.hit else 'GAP':<9}  {t.label()}{extra}")
        if not run.gaps:
            printer("nothing to fetch: every requested target is already local")
    for w in run.warnings:
        printer(f"warning: {w}")
    for r in run.rejected:
        printer(f"rejected   {r['url']}  ({r['reason']})")
    counts: dict[str, int] = {}
    for it in run.items:
        label = it.status
        if result.dry_run and it.status == "pending":
            label = "would-download"
        counts[label] = counts.get(label, 0) + 1
        line = f"{label:<14} {it.url}"
        dest = it.destination or it.proposed
        if dest:
            line += f"\n{'':15}-> sources/{dest}"
        printer(line)
        if it.reason and it.status not in ("pending", "filed"):
            printer(f"{'':15}{it.reason}")
        if it.note:
            printer(f"{'':15}note: {it.note}")
        if result.dry_run and it.status == "pending" and not it.proposed:
            printer(f"{'':15}destination is decided after the PDF is read")
    if run.out_of_scope:
        printer(f"skipped {len(run.out_of_scope)} out-of-scope link(s)")
    if run.duplicate_links:
        printer(f"merged {run.duplicate_links} duplicate link(s)")
    for sd in result.indexed:
        printer(f"indexed    {_rel(sd, root)}/index.json")
    for err in result.index_errors:
        printer(f"index error: {err}")
    if run.items:
        printer("summary: " + ", ".join(f"{n} {a}" for a, n in sorted(counts.items())))
    elif run.gaps:
        printer("nothing matching the gaps was found on the configured catalog pages")
    if not result.dry_run:
        still_missing = result.missing_targets()
        if still_missing:
            printer("still missing:")
            for t in still_missing:
                printer(f"  MISSING    {t.label()}")
    if result.run_dir and any(i.status in ("staged", "conflict", "failed") for i in run.items):
        printer(f"staged files are in {_rel(result.run_dir, root)}; retry failed/conflicting items with "
                f"`vlp sources fetch --resume {run.run_id}` (add --force to replace conflicting files)")
