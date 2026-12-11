"""Shared Class 4-10 board textbooks (Balbharati, NCERT, ...) reused by every exam.

Layout (one copy of each book, however many exams use it)::

    sources/boards/board.yaml                       optional: extra boards / adapter settings (board.example.yaml)
    sources/boards/<board>/<class>/<medium>/<subject>/<book>.pdf
    sources/boards/<board>/<class>/<medium>/<subject>/{provenance.jsonl,index.json}
    sources/boards/.runs/<run_id>/{state.json,staging/}      per-run download staging (resumable)

An exam links to the shared books with ``book_sources:`` in ``sources/<exam>/exam.yaml``
(see :func:`resolve_exam_book_sources`), so MSCE, JNVST, AISSEE, Homi Bhabha, NMMS, MTSE or SSC/CBSE
can all search the same textbook without duplicating PDFs.

This module never touches the network by itself: catalog pages and PDFs are read through an injectable
``fetcher(url) -> bytes``. The default (:func:`make_live_fetcher`, never used by tests) reuses the guarded HTTP stack
of ``vlp sources fetch``: host allowlist (board.yaml ``allowed_domains``, default = the catalog host and its
subdomains), redirect host check, robots.txt, ``--delay`` rate limit and a size cap. Whatever the fetcher, a book URL
outside ``allowed_domains`` is refused before it is fetched.
Console output is plain ASCII-tagged text that survives a Windows cp1252 console.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import unicodedata
import uuid
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

import yaml

from vlp.config import ConfigError
from vlp.fetch import host_allowed
from vlp.util import (
    atomic_write_bytes,
    atomic_write_json,
    now_iso,
    read_json,
    replace_with_retry,
    sha256_bytes,
    sha256_file,
    windows_safe_name,
)

Fetcher = Callable[[str], bytes]
Printer = Callable[[str], None]

BOARDS_DIR = "boards"
RUNS_DIR = ".runs"
CLASSES = tuple(f"class-{n}" for n in range(4, 11))
MEDIUMS = ("marathi", "english", "hindi")
STATUSES = ("pending", "downloaded", "installed", "duplicate", "conflict", "failed")
DONE = {"installed", "duplicate", "conflict"}
USER_AGENT = "vlp-textbook-fetch/0.1 (personal study use; polite, one request at a time)"

# Built-in boards. board.yaml may override any key or add more boards.
BUILTIN_BOARDS: dict[str, dict[str, Any]] = {
    "balbharati": {"name": "Maharashtra State Bureau of Textbook Production and Curriculum Research (Balbharati)",
                   "adapter": "ebalbharati"},
    "ncert": {"name": "National Council of Educational Research and Training (NCERT)", "adapter": "ncert"},
}


# ---------------------------------------------------------------- console output
def safe_text(text: str, encoding: str | None = None) -> str:
    """Text that the given console encoding (default: stdout's, e.g. cp1252) can show; the rest becomes '?'."""
    enc = encoding or getattr(sys.stdout, "encoding", None) or "ascii"
    try:
        return text.encode(enc, errors="replace").decode(enc, errors="replace")
    except LookupError:
        return text.encode("ascii", errors="replace").decode("ascii")


def say(text: str, out: Any = None) -> None:
    """print() that never raises UnicodeEncodeError, whatever the console encoding."""
    out = out or sys.stdout
    print(safe_text(text, getattr(out, "encoding", None) or "ascii"), file=out)


# ---------------------------------------------------------------- normalising names
def _clean_chars(text: str, extra: str, repl: str) -> str:
    """Replace every run of characters that are not letters, digits, combining marks (Devanagari matras) or `extra`."""
    out: list[str] = []
    for ch in unicodedata.normalize("NFC", text):
        keep = ch.isalnum() or ch in extra or unicodedata.category(ch).startswith("M")
        if keep:
            out.append(ch)
        elif not out or out[-1] != repl:
            out.append(repl)
    return "".join(out)


def slug(text: str) -> str:
    return _clean_chars(text.strip().lower(), "", "-").strip("-") or "x"


_DEVA_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def normalize_class(value: Any) -> str:
    """'4', 'class 4', 'Class-4', 'class4', 'Std 4' -> 'class-4'. Raises ValueError outside class-4..class-10."""
    text = str(value).translate(_DEVA_DIGITS).strip().lower()
    m = re.fullmatch(r"(?:class|std|standard|grade|cl)?[\s_-]*(\d{1,2})", text)
    if not m or f"class-{int(m.group(1))}" not in CLASSES:
        raise ValueError(f"class must be one of {', '.join(CLASSES)} (got {value!r})")
    return f"class-{int(m.group(1))}"


SUBJECT_ALIASES: dict[str, str] = {
    "marathi": "marathi", "मराठी": "marathi", "balbharati-marathi": "marathi",
    "english": "english", "इंग्रजी": "english", "इंग्रेजी": "english",
    "hindi": "hindi", "हिंदी": "hindi", "हिन्दी": "hindi",
    "maths": "maths", "math": "maths", "mathematics": "maths", "गणित": "maths",
    "science": "science", "general-science": "science", "विज्ञान": "science",
    "evs": "evs", "environmental-studies": "evs", "environment": "evs", "परिसर-अभ्यास": "evs",
    "history": "history", "इतिहास": "history",
    "geography": "geography", "भूगोल": "geography",
    "civics": "civics", "social-science": "social-science", "social-studies": "social-science",
    "sanskrit": "sanskrit", "urdu": "urdu",
}


def canonical_subject(text: str) -> str:
    s = slug(text)
    return SUBJECT_ALIASES.get(s, s)


def _find_subject(context: str) -> str | None:
    low = unicodedata.normalize("NFC", context).lower()
    best: tuple[int, str] | None = None
    for alias, canon in SUBJECT_ALIASES.items():
        a = alias.replace("-", " ")
        m = re.search(rf"(?<!\w){re.escape(a)}(?!\w)", low)
        if m and (best is None or len(a) > best[0]):
            best = (len(a), canon)
    return best[1] if best else None


_MEDIUM_WORDS = {"marathi": ("marathi", "मराठी"), "english": ("english", "इंग्रजी", "इंग्रेजी"),
                 "hindi": ("hindi", "हिंदी", "हिन्दी")}
_MEDIUM_WORD = "|".join(re.escape(w) for ws in _MEDIUM_WORDS.values() for w in ws)
_MEDIUM_PHRASE = re.compile(rf"(?:({_MEDIUM_WORD})\s*(?:medium|माध्यम)|(?:medium|माध्यम)\s*[:\-]?\s*({_MEDIUM_WORD}))",
                            re.IGNORECASE)


def canonical_medium(text: str) -> str | None:
    low = unicodedata.normalize("NFC", str(text)).strip().lower()
    for canon, words in _MEDIUM_WORDS.items():
        if low == canon or low in words:
            return canon
    return None


def _find_medium(context: str) -> str | None:
    m = _MEDIUM_PHRASE.search(context)
    return canonical_medium(m.group(1) or m.group(2)) if m else None


def _find_class(context: str) -> str | None:
    text = context.translate(_DEVA_DIGITS)
    m = re.search(r"(?<!\w)(?:class|std\.?|standard|grade)[\s_-]*(\d{1,2})(?!\d)", text, re.IGNORECASE) \
        or re.search(r"इयत्ता\s*(\d{1,2})(?!\d)", text)
    if not m:
        return None
    try:
        return normalize_class(m.group(1))
    except ValueError:
        return None


def _filename_for(url: str, title: str) -> str:
    name = unquote(Path(urlparse(url).path).name)
    if not name.lower().endswith(".pdf"):
        name = f"{slug(title)[:80]}.pdf"
    name = _clean_chars(name, ".-", "_").strip("._") or "book.pdf"
    return windows_safe_name(name if name.lower().endswith(".pdf") else name + ".pdf")


# ---------------------------------------------------------------- config
class BoardError(ConfigError):
    """Bad board/class/medium/config or a run that cannot be resumed (the CLI shows it as `error: ...`)."""


def boards_root(sources_root: Path) -> Path:
    return Path(sources_root) / BOARDS_DIR


def load_board_config(sources_root: Path) -> dict[str, dict[str, Any]]:
    """Built-in boards merged with sources/boards/board.yaml (``boards:`` mapping) and
    sources/boards/<board>/board.yaml (one board's keys). Returns {board_slug: settings}."""
    boards = {k: dict(v) for k, v in BUILTIN_BOARDS.items()}
    root = boards_root(sources_root)

    def merge(name: str, data: Any, where: Path) -> None:
        if not isinstance(data, dict):
            raise BoardError(f"{where}: board '{name}' must be a mapping")
        key = slug(name)
        if key != name or key.startswith("."):
            raise BoardError(f"{where}: board name '{name}' must be lower-case letters, digits and '-' (try '{key}')")
        cfg = {**boards.get(key, {}), **data}
        adapter = cfg.get("adapter")
        if not isinstance(adapter, str) or not adapter:
            raise BoardError(f"{where}: board '{name}' needs an 'adapter' ({', '.join(sorted(ADAPTERS))})")
        for field_ in ("mediums", "classes", "subjects", "allowed_domains"):
            if field_ in cfg and not isinstance(cfg[field_], list):
                raise BoardError(f"{where}: '{field_}' of board '{name}' must be a list")
        boards[key] = cfg

    top = root / "board.yaml"
    if top.is_file():
        data = _load_yaml(top)
        entries = (data.get("boards") or {}) if isinstance(data, dict) else None  # empty / comments-only file: {}
        if not isinstance(entries, dict):
            raise BoardError(f"{top}: expected a top-level 'boards:' mapping (see board.example.yaml)")
        for name, cfg in entries.items():
            merge(str(name), cfg, top)
    if root.is_dir():
        for child in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
            one = child / "board.yaml"
            if one.is_file():
                merge(child.name, _load_yaml(one), one)
    return boards


def _load_yaml(path: Path) -> Any:
    """Parsed YAML; an empty or comments-only file is {} (not an error)."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise BoardError(f"{path}: invalid YAML ({' '.join(str(exc).split())})") from exc
    return {} if data is None else data


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def board_allowed_domains(cfg: dict[str, Any], catalog_url: str) -> tuple[str, ...]:
    """Hosts this board may be fetched from: board.yaml ``allowed_domains`` or, by default, the catalog host
    (a leading ``www.`` dropped) and its subdomains. The catalog URL itself must be http(s) and inside them."""
    raw = cfg.get("allowed_domains")
    if raw:
        if not all(isinstance(d, str) and d.strip() for d in raw):
            raise BoardError("board.yaml: allowed_domains must be a list of host names like ebalbharati.in")
        domains = tuple(d.strip().lower().lstrip(".") for d in raw)
        bad = [d for d in domains if re.search(r"[/:*\s]", d)]
        if bad:
            raise BoardError(f"board.yaml: allowed_domains must be bare host names like example.org (got {bad})")
    else:
        host = _host(catalog_url)
        domains = (host[4:] if host.startswith("www.") and host.count(".") >= 2 else host,) if host else ()
        adapter = ADAPTERS.get(slug(str(cfg.get("adapter") or "")))
        wider = getattr(adapter, "default_allowed_domains", None)  # e.g. catalog on books.x.in, PDFs on ebooks.x.in
        if wider and host_allowed(catalog_url, tuple(wider)):
            domains = tuple(wider)
    if not host_allowed(catalog_url, domains):
        raise BoardError(f"catalog_url {catalog_url} is not an http(s) URL inside allowed_domains ({', '.join(domains)})")
    return domains


def validate_request(boards: dict[str, dict[str, Any]], board: str, klass: str, medium: str) -> tuple[str, str, str]:
    key = slug(board)
    if key not in boards:
        raise BoardError(f"unknown board '{board}'. Known: {', '.join(sorted(boards))} (add more in sources/boards/board.yaml)")
    try:
        klass = normalize_class(klass)
    except ValueError as exc:
        raise BoardError(str(exc)) from exc
    allowed = tuple(dict.fromkeys([*MEDIUMS, *(slug(str(m)) for m in boards[key].get("mediums", []))]))
    med = slug(medium)
    if med not in allowed:
        raise BoardError(f"medium must be one of {', '.join(allowed)} (got {medium!r})")
    return key, klass, med


# ---------------------------------------------------------------- catalog adapters
@dataclass
class BookEntry:
    """One book (one PDF) found in a board's catalog."""

    board: str
    klass: str
    medium: str
    subject: str
    title: str
    url: str
    filename: str = ""

    def __post_init__(self) -> None:
        if not self.filename:
            self.filename = _filename_for(self.url, self.title)


BookCandidate = BookEntry  # alias: a catalog candidate is a BookEntry before it has been downloaded


@dataclass
class _RawBook:
    title: str
    url: str
    klass: str | None = None
    medium: str | None = None
    subject: str | None = None
    heading: str = ""
    row_text: str = ""


class _CatalogHTML(HTMLParser):
    """Collects every PDF link with the nearest heading / table-row text as context (and data-* hints)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.books: list[_RawBook] = []
        self._headings: list[str] = []
        self._in_heading = False
        self._heading_buf: list[str] = []
        self._row: list[str] = []
        self._row_books: list[int] = []
        self._in_row = False
        self._anchor: dict[str, str] | None = None
        self._anchor_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: (v or "") for k, v in attrs}
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "caption"):
            self._in_heading, self._heading_buf = True, []
        elif tag == "tr":
            self._in_row, self._row, self._row_books = True, [], []
        elif tag == "a" and urlparse(a.get("href", "")).path.lower().endswith(".pdf"):
            self._anchor, self._anchor_text = a, []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "caption") and self._in_heading:
            self._in_heading = False
            text = " ".join("".join(self._heading_buf).split())
            if text:
                self._headings = [text]
        elif tag == "tr":
            self._in_row = False
            row_text = " ".join(self._row)
            for i in self._row_books:
                self.books[i].row_text = row_text
        elif tag == "a" and self._anchor is not None:
            a, text = self._anchor, " ".join("".join(self._anchor_text).split())
            self._anchor = None
            title = a.get("data-title") or a.get("title") or text or Path(urlparse(a["href"]).path).stem
            raw = _RawBook(title=title, url=a["href"],
                           klass=_find_class(a["data-class"]) if a.get("data-class") else None,
                           medium=canonical_medium(a["data-medium"]) if a.get("data-medium") else None,
                           subject=canonical_subject(a["data-subject"]) if a.get("data-subject") else None,
                           heading=self._headings[0] if self._headings else "")
            self.books.append(raw)
            if self._in_row:
                self._row_books.append(len(self.books) - 1)

    def handle_data(self, data: str) -> None:
        if self._in_heading:
            self._heading_buf.append(data)
        if self._anchor is not None:
            self._anchor_text.append(data)
        elif self._in_row and data.strip():
            self._row.append(data.strip())


def _fill_from_context(raw: _RawBook) -> None:
    ctx = " ".join([raw.heading, raw.row_text, raw.title])
    raw.klass = raw.klass or _find_class(ctx) or _find_class(raw.url)
    raw.medium = raw.medium or _find_medium(ctx)
    if not raw.subject:  # the book's own text beats the section heading ("Class 4 - English" above a Maths row)
        own = _MEDIUM_PHRASE.sub(" ", f"{raw.row_text} {raw.title}")
        raw.subject = _find_subject(own) or _find_subject(_MEDIUM_PHRASE.sub(" ", raw.heading))


def _find_list(payload: Any) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("books", "items", "data", "results", "textbooks"):
            if isinstance(payload.get(key), list):
                return payload[key]
    raise BoardError("catalog JSON has no list of books (expected a list or one of books/items/data/results/textbooks)")


def _pick(item: dict[str, Any], *keys: str) -> str:
    for k in keys:
        if item.get(k) not in (None, ""):
            return str(item[k])
    return ""


class CatalogAdapter:
    """Thin base class: ``catalog_url`` -> fetcher -> ``parse`` (HTML or JSON) -> filtered :class:`BookEntry` list."""

    name = "generic"
    default_catalog_url = ""

    def catalog_url(self, cfg: dict[str, Any], klass: str, medium: str) -> str:
        url = str(cfg.get("catalog_url") or self.default_catalog_url)
        if not url:
            raise BoardError(f"adapter '{self.name}' has no catalog_url (set it in sources/boards/board.yaml)")
        return url.replace("{class}", klass).replace("{class_number}", klass.split("-")[-1]).replace("{medium}", medium)

    def parse(self, payload: bytes | str, base_url: str = "") -> list[_RawBook]:
        text = payload.decode("utf-8", "replace") if isinstance(payload, bytes) else payload
        text = text.lstrip("﻿")
        if text.lstrip()[:1] in ("[", "{"):
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                raise BoardError(f"catalog JSON is invalid: {exc}") from exc
            raws = []
            for item in _find_list(data):
                if not isinstance(item, dict):
                    continue
                url = _pick(item, "url", "pdf", "pdf_url", "link", "href", "download")
                if not url:
                    continue
                title = _pick(item, "title", "name", "book") or Path(urlparse(url).path).stem
                raw = _RawBook(title=title, url=url)
                k = _pick(item, "class", "klass", "std", "standard", "grade")
                raw.klass = _find_class(f"class {k}") if k else None
                m = _pick(item, "medium", "language", "lang")
                raw.medium = canonical_medium(m) if m else None
                s = _pick(item, "subject")
                raw.subject = canonical_subject(s) if s else None
                raws.append(raw)
        else:
            parser = _CatalogHTML()
            parser.feed(text)
            parser.close()
            raws = parser.books
        for raw in raws:
            _fill_from_context(raw)
            raw.url = urljoin(base_url, raw.url) if base_url else raw.url
        return raws

    def list_books(self, cfg: dict[str, Any], board: str, klass: str, medium: str, subject: str | None = None,
                   fetcher: Fetcher | None = None) -> list[BookEntry]:
        url = self.catalog_url(cfg, klass, medium)
        scoped_class, scoped_medium = "{class" in str(cfg.get("catalog_url", "")), "{medium}" in str(cfg.get("catalog_url", ""))
        payload = (fetcher or make_live_fetcher(board_allowed_domains(cfg, url)))(url)
        out: list[BookEntry] = []
        seen: set[tuple[str, str]] = set()
        want_subject = canonical_subject(subject) if subject else None
        for raw in self.parse(payload, url):
            # A URL template that already names the class/medium scopes the page: trust it when a row has no hint.
            raw_class = raw.klass or (klass if scoped_class else None)
            raw_medium = raw.medium or (medium if scoped_medium else None)
            if raw_class != klass or raw_medium != medium:
                continue
            subj = windows_safe_name(raw.subject or "general")
            if want_subject and subj != want_subject:
                continue
            entry = BookEntry(board=board, klass=klass, medium=medium, subject=subj, title=raw.title, url=raw.url)
            if (subj, entry.filename) in seen:
                continue
            seen.add((subj, entry.filename))
            out.append(entry)
        return sorted(out, key=lambda e: (e.subject, e.filename))


class NcertAdapter(CatalogAdapter):
    name = "ncert"
    default_catalog_url = "https://ncert.nic.in/textbook.php"  # unverified default: override `catalog_url` in board.yaml


ADAPTERS: dict[str, CatalogAdapter] = {}


def register_adapter(adapter: CatalogAdapter, *aliases: str) -> CatalogAdapter:
    """Register ``adapter`` under ``adapter.name`` and any aliases (phase 1 / plugins can add their own)."""
    for key in (adapter.name, *aliases):
        ADAPTERS[slug(key)] = adapter
    return adapter


def get_adapter(name: str) -> CatalogAdapter:
    try:
        return ADAPTERS[slug(name)]
    except KeyError:
        raise BoardError(f"unknown adapter '{name}'. Known: {', '.join(sorted(ADAPTERS))}") from None


register_adapter(NcertAdapter())
# The eBalbharati adapter (postback catalog, registered as "ebalbharati" / "balbharati" / "ebalbharati_postback") lives in
# vlp.boards_ebalbharati; it is imported at the bottom of this module so every user of `vlp.boards` gets it.


class LiveFetcher:
    """``fetcher(url) -> bytes`` for GET, plus ``.post(url, body, headers) -> bytes`` for form-postback catalogs. Both go
    through the same guarded :class:`vlp.fetch.Fetcher` (allowed hosts, redirect check, robots.txt, ``--delay``)."""

    def __init__(self, guarded: Any):
        from vlp import fetch as F

        self._guarded, self._transport_error = guarded, F.TransportError

    def __call__(self, url: str) -> bytes:
        try:
            return self._guarded.get(url).body
        except self._transport_error as exc:
            raise BoardError(f"{url}: {exc.reason}") from None

    def post(self, url: str, body: bytes, headers: dict[str, str] | None = None) -> bytes:
        try:
            return self._guarded.get(url, method="POST", data=body, headers=headers).body
        except self._transport_error as exc:
            raise BoardError(f"{url}: {exc.reason}") from None


def make_live_fetcher(allowed_domains: Iterable[str], delay: float = 1.0, client: Any = None,
                      timeout: float = 90.0) -> LiveFetcher:
    """The real fetcher: ``vlp.fetch``'s guarded stack (UrllibClient + Fetcher): only ``allowed_domains`` (and their
    subdomains), redirects re-checked against them, robots.txt honoured, one request per ``delay`` seconds,
    Content-Length and a hard size cap checked. Transport failures become :class:`BoardError`. ``client`` is for tests.
    The result is callable (GET -> bytes) and has ``.post(url, body, headers)`` for catalogs that need a form POST.
    ``timeout`` is generous because some state sites (ebalbharati.in) take 30+ s to answer."""
    from vlp import fetch as F

    src = F.Source(id="boards", publisher="board", authority="textbook_board",
                   allowed_domains=tuple(allowed_domains), adapter="html_links", document_types=("books",), entries=())
    return LiveFetcher(F.Fetcher(client or F.UrllibClient(delay=delay, user_agent=USER_AGENT, timeout=timeout), src))


# ---------------------------------------------------------------- run state
@dataclass
class RunItem:
    subject: str
    title: str
    url: str
    filename: str
    status: str = "pending"
    sha256: str = ""
    size_bytes: int = 0
    error: str = ""
    staged: str = ""  # path relative to the run folder

    @property
    def key(self) -> str:
        return f"{self.subject}/{self.filename}"


@dataclass
class RunState:
    run_id: str
    board: str
    klass: str
    medium: str
    subject: str | None = None
    index: bool = False
    ocr: bool = False
    ocr_lang: str = "eng"
    created: str = ""
    items: list[RunItem] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        d = asdict(self)
        d["class"] = d.pop("klass")
        return d

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> RunState:
        data = dict(data)
        data["klass"] = data.pop("class")
        items = [RunItem(**i) for i in data.pop("items", [])]
        return cls(**data, items=items)


@dataclass
class FetchResult:
    run_id: str
    state: RunState
    dry_run: bool = False
    indexed: list[Path] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not any(i.status in ("failed", "pending", "downloaded") for i in self.state.items)


def _run_dir(root: Path, run_id: str) -> Path:
    if not re.fullmatch(r"[\w.\-]+", run_id) or run_id.startswith("."):
        raise BoardError(f"bad run id {run_id!r}")
    return boards_root(root) / RUNS_DIR / run_id


def _save_state(root: Path, state: RunState) -> None:
    atomic_write_json(_run_dir(root, state.run_id) / "state.json", state.to_json())


def _subject_dir(root: Path, board: str, klass: str, medium: str, subject: str) -> Path:
    return boards_root(root) / board / klass / medium / subject


def _tally(items: Iterable[RunItem]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for it in items:
        counts[it.status] = counts.get(it.status, 0) + 1
    return counts


def _append_provenance(sdir: Path, state: RunState, it: RunItem) -> None:
    sdir.mkdir(parents=True, exist_ok=True)
    row = {"run_id": state.run_id, "timestamp": now_iso(), "board": state.board, "class": state.klass,
           "medium": state.medium, "subject": it.subject, "title": it.title, "url": it.url, "filename": it.filename,
           "sha256": it.sha256, "size_bytes": it.size_bytes, "status": it.status}
    if it.error:
        row["error"] = it.error
    with (sdir / "provenance.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _move_into_place(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        replace_with_retry(src, dst)
    except OSError:  # e.g. staging on another drive: copy to a temp name beside dst, then atomically replace
        tmp = dst.with_name(f".{dst.name}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            shutil.copyfile(src, tmp)
            replace_with_retry(tmp, dst)
        finally:
            tmp.unlink(missing_ok=True)
        src.unlink(missing_ok=True)


def _label(state: RunState, it: RunItem) -> str:
    return f"{state.board}/{state.klass}/{state.medium}/{it.subject}/{it.filename}"


# ---------------------------------------------------------------- fetch_books
def fetch_books(sources_root: Path, board: str | None = None, klass: str | None = None, medium: str | None = None,
                subject: str | None = None, *, index: bool = False, resume: str | None = None, ocr: bool = False,
                ocr_lang: str = "eng", dry_run: bool = False, fetcher: Fetcher | None = None,
                printer: Printer | None = None, delay: float = 1.0) -> FetchResult:
    """Download one board's textbooks for a class/medium (optionally one subject) into the shared store.

    Per-run staging under sources/boards/.runs/<run_id>/ plus state.json makes ``resume=<run_id>`` safe: installed,
    duplicate and conflict items are never touched again; downloaded items are installed from staging without a
    new download; pending/failed items are retried. A destination PDF with the same SHA-256 is a ``duplicate``
    (staged copy deleted); one with a different SHA-256 is a ``conflict`` (the existing file is never overwritten,
    the new file stays in the run's staging folder). ``dry_run`` reads the catalog (one fetcher call) but writes nothing.
    Book URLs outside the board's ``allowed_domains`` are refused (never fetched), whichever ``fetcher`` is used.
    """
    say_ = printer or say
    root = Path(sources_root)
    boards = load_board_config(root)

    if resume:
        rdir = _run_dir(root, resume)
        if not (rdir / "state.json").is_file():
            raise BoardError(f"no such run '{resume}' (looked for {rdir / 'state.json'})")
        state = RunState.from_json(read_json(rdir / "state.json"))
        if state.board not in boards:
            raise BoardError(f"--resume {resume}: board '{state.board}' is no longer configured")
        cfg = boards[state.board]
        allowed = board_allowed_domains(cfg, get_adapter(str(cfg["adapter"])).catalog_url(cfg, state.klass, state.medium))
        fetch = fetcher or make_live_fetcher(allowed, delay)
        for what, given, have in (("board", board and slug(board), state.board),
                                  ("class", klass and normalize_class(klass), state.klass),
                                  ("medium", medium and slug(medium), state.medium)):
            if given and given != have:
                raise BoardError(f"--resume {resume} is a {what} '{have}' run, not '{given}'")
        if subject and state.subject and canonical_subject(subject) != canonical_subject(state.subject):
            raise BoardError(f"--resume {resume} was for subject '{state.subject}', not '{subject}'")
        state.index = state.index or index
        state.ocr, state.ocr_lang = ocr or state.ocr, (ocr_lang if ocr_lang != "eng" else state.ocr_lang)
        say_(f"resuming run {state.run_id}: {state.board} {state.klass} {state.medium}")
    else:
        if not (board and klass and medium):
            raise BoardError("--board, --class and --medium are required (or --resume RUN_ID)")
        b, k, m = validate_request(boards, board, klass, medium)
        cfg = boards[b]
        adapter = get_adapter(str(cfg["adapter"]))
        allowed = board_allowed_domains(cfg, adapter.catalog_url(cfg, k, m))
        fetch = fetcher or make_live_fetcher(allowed, delay)
        subj = canonical_subject(subject) if subject else None
        entries = []
        for e in adapter.list_books(cfg, b, k, m, subj, fetch):
            if host_allowed(e.url, allowed):
                entries.append(e)
            else:
                say_(f"[refused] {e.url} (outside allowed_domains: {', '.join(allowed)})")
        run_id = f"{now_iso()[:19].replace('-', '').replace(':', '').replace('T', '-')}-{uuid.uuid4().hex[:4]}"
        state = RunState(run_id=run_id, board=b, klass=k, medium=m, subject=subj, index=index, ocr=ocr, ocr_lang=ocr_lang,
                         created=now_iso(), items=[RunItem(e.subject, e.title, e.url, e.filename) for e in entries])
        if not entries:
            say_(f"[skip] no {b} {k} {m} books found in the catalog" + (f" for subject '{subj}'" if subj else ""))

    result = FetchResult(run_id=state.run_id, state=state, dry_run=dry_run)
    if dry_run:
        _dry_run_report(root, state, say_)
        result.counts = _tally(state.items)
        return result

    rdir = _run_dir(root, state.run_id)
    (rdir / "staging").mkdir(parents=True, exist_ok=True)
    _save_state(root, state)
    for it in state.items:
        if it.status in DONE:
            say_(f"[skip] {_label(state, it)} ({it.status} in this run)")
            continue
        _process_item(root, rdir, state, it, fetch, say_, allowed)
    result.counts = _tally(state.items)
    if state.items and all(i.status in ("installed", "duplicate") for i in state.items):
        shutil.rmtree(rdir / "staging", ignore_errors=True)
    if state.index:
        result.indexed = _index_touched(root, state, ocr=state.ocr, ocr_lang=state.ocr_lang, printer=say_)
    summary = ", ".join(f"{n} {s}" for s, n in sorted(result.counts.items())) or "nothing to do"
    say_(f"run {state.run_id}: {summary}")
    if any(i.status in ("failed", "pending", "downloaded") for i in state.items):
        say_(f"[fail] some books are not installed yet: rerun with --resume {state.run_id}")
    return result


def _dry_run_report(root: Path, state: RunState, say_: Printer) -> None:
    say_(f"[dry-run] nothing will be written (run {state.run_id}); {len(state.items)} book(s) for "
         f"{state.board} {state.klass} {state.medium}")
    for it in state.items:
        dest = _subject_dir(root, state.board, state.klass, state.medium, it.subject) / it.filename
        if it.status in DONE:
            say_(f"[dry-run] [skip] {_label(state, it)} ({it.status})")
        elif dest.is_file():
            say_(f"[dry-run] would download {it.url} -> {_label(state, it)} (exists; sha256 decides duplicate/conflict)")
        else:
            say_(f"[dry-run] would download {it.url} -> {_label(state, it)}")
    if state.index:
        for sdir in sorted({it.subject for it in state.items}):
            say_(f"[dry-run] would index {BOARDS_DIR}/{state.board}/{state.klass}/{state.medium}/{sdir}/index.json")


def _process_item(root: Path, rdir: Path, state: RunState, it: RunItem, fetch: Fetcher, say_: Printer,
                  allowed: tuple[str, ...]) -> None:
    sdir = _subject_dir(root, state.board, state.klass, state.medium, it.subject)
    staged = rdir / "staging" / it.subject / it.filename
    try:
        if it.status != "downloaded" or not staged.is_file() or sha256_file(staged) != it.sha256:
            if not host_allowed(it.url, allowed):  # e.g. a hand-edited state.json or a narrowed allowed_domains
                raise BoardError(f"outside allowed_domains ({', '.join(allowed)})")
            data = fetch(it.url)
            if not data.startswith(b"%PDF-"):
                raise BoardError("download is not a PDF (no %PDF- header)")
            atomic_write_bytes(staged, data)
            it.sha256, it.size_bytes = sha256_bytes(data), len(data)
            it.status, it.error, it.staged = "downloaded", "", str(staged.relative_to(rdir)).replace("\\", "/")
            _save_state(root, state)
        dest = sdir / it.filename
        if dest.is_file():
            if sha256_file(dest) == it.sha256:
                staged.unlink(missing_ok=True)
                it.status = "duplicate"
                say_(f"[skip] {_label(state, it)} already installed (same sha256)")
            else:
                it.status = "conflict"
                say_(f"[conflict] {_label(state, it)} differs from the installed file; kept both: new file is in "
                     f"{BOARDS_DIR}/{RUNS_DIR}/{state.run_id}/{it.staged}")
        else:
            _move_into_place(staged, dest)
            it.status, it.staged = "installed", ""
            say_(f"[ok] {_label(state, it)} ({it.size_bytes} bytes)")
        it.error = ""
    except Exception as exc:  # one bad book must not stop the run; it is retried by --resume
        it.status, it.error = "failed", str(exc)
        say_(f"[fail] {_label(state, it)}: {exc}")
    _append_provenance(sdir, state, it)
    _save_state(root, state)


# ---------------------------------------------------------------- indexing
def build_board_index(subject_dir: Path, *, ocr: bool = False, ocr_lang: str = "eng") -> dict[str, Any]:
    """Write <subject_dir>/index.json in the same shape as ``vlp.sources.build_index`` (documents with folder
    'books'), so ``vlp.research.local.search_index`` works on it unchanged. PDFs sit directly in the folder."""
    from vlp.sources import extract_pdf

    docs = []
    for path in sorted(subject_dir.glob("*.pdf")):
        pages = extract_pdf(path, ocr=ocr, ocr_lang=ocr_lang)
        docs.append({"path": path.name, "folder": "books", "sha256": sha256_file(path), "pages": pages})
    index = {"built": now_iso(), "subject_dir": subject_dir.name, "documents": docs, "answer_keys": []}
    atomic_write_json(subject_dir / "index.json", index)
    return index


def _index_touched(root: Path, state: RunState, *, ocr: bool, ocr_lang: str, printer: Printer) -> list[Path]:
    done: list[Path] = []
    for subject in sorted({it.subject for it in state.items if it.status in ("installed", "duplicate", "conflict")}):
        sdir = _subject_dir(root, state.board, state.klass, state.medium, subject)
        try:
            idx = build_board_index(sdir, ocr=ocr, ocr_lang=ocr_lang)
        except Exception as exc:
            printer(f"[fail] index {sdir.name}: {exc}")
            continue
        done.append(sdir / "index.json")
        printer(f"[ok] indexed {len(idx['documents'])} document(s) -> {BOARDS_DIR}/{state.board}/{state.klass}/"
                f"{state.medium}/{subject}/index.json")
    return done


# ---------------------------------------------------------------- exam.yaml `book_sources:`
def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    return [str(v) for v in value] if isinstance(value, list | tuple) else [str(value)]


def _norm_entry(entry: Any) -> dict[str, Any]:
    """'balbharati', 'balbharati/class-4/marathi/english' or a mapping -> {board, class, medium, subject} (lists)."""
    if isinstance(entry, str):
        parts = [p for p in entry.strip().strip("/").split("/") if p]
        entry = dict(zip(("board", "class", "medium", "subject"), parts, strict=False))
    if not isinstance(entry, dict) or not entry.get("board"):
        raise BoardError(f"book_sources entry needs a board: {entry!r}")
    subj = entry.get("subjects", entry.get("subject"))
    smap = entry.get("subject_map") or {}
    if not isinstance(smap, dict):
        raise BoardError(f"book_sources subject_map must be a mapping of exam subject -> textbook subject(s): {entry!r}")
    return {"board": slug(str(entry["board"])), "class": _as_list(entry.get("class", entry.get("classes"))),
            "medium": _as_list(entry.get("medium", entry.get("mediums"))), "subject": _as_list(subj),
            "book_class": _as_list(entry.get("book_class", entry.get("book_classes"))),
            "subject_map": {canonical_subject(str(k)): [canonical_subject(x) for x in _as_list(v)] for k, v in smap.items()}}


def _is_wild(values: list[str]) -> bool:
    return any(v.strip() in ("*", "all", "any") for v in values)


def read_exam_book_sources(sources_root: Path, exam: str) -> tuple[list[dict[str, Any]], str]:
    """(normalised ``book_sources:`` entries, exam medium) from sources/<exam>/exam.yaml; ([], '') if none."""
    path = Path(sources_root) / exam / "exam.yaml"
    if not path.is_file():
        return [], ""
    data = _load_yaml(path)
    if not isinstance(data, dict):
        return [], ""
    raw = data.get("book_sources") or []
    if isinstance(raw, str | dict):
        raw = [raw]
    if not isinstance(raw, list):
        raise BoardError(f"{path}: book_sources must be a list")
    return [_norm_entry(e) for e in raw], slug(str(data.get("medium") or "")) if data.get("medium") else ""


def resolve_exam_book_sources(sources_root: Path, exam: str, klass: str, subject: str | None = None,
                              medium: str | None = None) -> list[Path]:
    """Existing shared-textbook folders (sources/boards/<board>/<class>/<medium>/<subject>/) that ``exam`` links to.

    ``exam.yaml``::

        book_sources:
          - board: balbharati          # required
            class: class-4             # optional; default = the class asked for; list or "*" = every class
            medium: marathi            # optional; default = the exam's `medium:`; list or "*" = any
            subjects: [english, maths] # optional; default = the subject asked for (or every subject)
            book_class: [class-4, class-5]  # optional: textbook classes to search; default = the exam class asked for
                                       # (e.g. a Std 6 exam that tests the Std 4-6 textbooks)
            subject_map: {arithmetic: maths}  # optional: exam subject -> textbook subject folder(s) when the names differ
          - ncert/class-6              # shorthand board[/class[/medium[/subject]]]

    Only folders that exist are returned (sorted, no duplicates); missing ones and missing index.json are not errors.
    Entries whose class list does not include ``klass`` contribute nothing.

    ``medium`` (e.g. ``vlp sources fetch --medium``) is strict: only folders of exactly that medium are returned. It
    overrides the exam's ``medium:``, narrows ``"*"`` entries, and an entry pinned to other mediums contributes nothing.
    Without ``medium`` the entry's medium, else the exam's ``medium:``, else any medium is used.
    """
    root = Path(sources_root)
    entries, exam_medium = read_exam_book_sources(root, exam)
    if not entries:
        return []
    try:
        want_class = normalize_class(klass)
    except ValueError:
        return []
    want_subject = canonical_subject(subject) if subject else None
    want_medium = slug(medium) if medium and medium.strip() else None
    base = boards_root(root)
    found: dict[Path, None] = {}
    for e in entries:
        classes = e["class"] or [want_class]
        if not _is_wild(classes) and want_class not in {_safe_class(c) for c in classes}:
            continue
        mediums = ["*" if _is_wild([m]) else slug(m) for m in e["medium"]] or ([exam_medium] if exam_medium else ["*"])
        if want_medium:
            if e["medium"] and not _is_wild(mediums) and want_medium not in mediums:
                continue
            mediums = [want_medium]
        subjects = ["*" if _is_wild([x]) else canonical_subject(x) for x in e["subject"]]
        mapped = e["subject_map"].get(want_subject) if want_subject else None
        if mapped is None and want_subject and subjects and not _is_wild(subjects) and want_subject not in subjects:
            continue
        folder_names = mapped or ([want_subject] if want_subject else None)  # textbook subject folders to take
        book_classes = [_safe_class(c) for c in e["book_class"]] if e["book_class"] else [want_class]
        for bclass in dict.fromkeys(book_classes):
            bdir = base / e["board"] / bclass
            if not bdir.is_dir():
                continue
            for mdir in sorted(p for p in bdir.iterdir() if p.is_dir()):
                if not _is_wild(mediums) and mdir.name not in mediums:
                    continue
                for sdir in sorted(p for p in mdir.iterdir() if p.is_dir()):
                    if folder_names and sdir.name not in folder_names:
                        continue
                    if not mapped and subjects and not _is_wild(subjects) and sdir.name not in subjects:
                        continue
                    found[sdir] = None
    return sorted(found)


def _safe_class(value: str) -> str:
    try:
        return normalize_class(value)
    except ValueError:
        return value


def book_dirs_for_subject_dir(subject_dir: Path, *, strict: bool = False) -> list[Path]:
    """Shared textbook folders for a series' ``sources/<exam>/<class>/[<paper>/]<subject>`` folder.

    Looks upwards for the folder holding exam.yaml; returns [] for any other layout. A broken ``book_sources:`` /
    exam.yaml gives [] too, unless ``strict`` (then the BoardError/OSError is raised so callers can warn about it).
    """
    sdir = Path(subject_dir)
    for depth in range(1, 5):
        if depth >= len(sdir.parents):
            break
        exam_dir = sdir.parents[depth - 1]
        if (exam_dir / "exam.yaml").is_file() and depth >= 2:
            rel = sdir.relative_to(exam_dir).parts
            try:
                return resolve_exam_book_sources(exam_dir.parent, exam_dir.name, rel[0], rel[-1] if len(rel) > 1 else None)
            except (BoardError, OSError):
                if strict:
                    raise
                return []
    return []


def board_label(root: Path, book_dir: Path) -> str:
    """'boards/<board>/<class>/<medium>/<subject>' for attributing a hit to a shared textbook folder."""
    try:
        return "/".join((BOARDS_DIR, *book_dir.resolve().relative_to(boards_root(root).resolve()).parts))
    except ValueError:
        return "/".join((BOARDS_DIR, *book_dir.parts[-4:]))


# ---------------------------------------------------------------- CLI glue (kept here so cli.py stays small)
def add_fetch_books_parser(sources_sub: Any) -> None:
    f = sources_sub.add_parser(
        "fetch-books", help="download shared Class 4-10 board textbooks into sources/boards/ (reused by every exam)")
    f.add_argument("--board", help="balbharati | ncert | a board from sources/boards/board.yaml")
    f.add_argument("--class", dest="klass", help="class-4 .. class-10")
    f.add_argument("--medium", help="marathi | english | hindi")
    f.add_argument("--subject", help="only this subject (e.g. english, maths)")
    f.add_argument("--index", action="store_true", help="build index.json for each affected subject folder")
    f.add_argument("--resume", metavar="RUN_ID", help="continue an interrupted run from sources/boards/.runs/<RUN_ID>")
    f.add_argument("--ocr", action="store_true", help="OCR scanned pages with no usable text when indexing (needs Tesseract)")
    f.add_argument("--ocr-lang", default="eng", help="Tesseract language(s), e.g. mar or mar+eng")
    f.add_argument("--delay", type=float, default=1.0, help="seconds between requests to a site (default 1)")


def run_cli(args: Any, sources_root: Path, *, dry_run: bool) -> int:
    res = fetch_books(sources_root, args.board, args.klass, args.medium, args.subject, index=args.index, resume=args.resume,
                      ocr=args.ocr, ocr_lang=args.ocr_lang, dry_run=dry_run, delay=max(0.0, args.delay))
    return 0 if res.ok or dry_run else 1


__all__ = [
    "ADAPTERS",
    "BoardError",
    "BookCandidate",
    "BookEntry",
    "CatalogAdapter",
    "FetchResult",
    "LiveFetcher",
    "RunItem",
    "RunState",
    "board_allowed_domains",
    "board_label",
    "book_dirs_for_subject_dir",
    "build_board_index",
    "fetch_books",
    "get_adapter",
    "load_board_config",
    "make_live_fetcher",
    "normalize_class",
    "register_adapter",
    "resolve_exam_book_sources",
    "safe_text",
    "say",
]


from vlp import boards_ebalbharati as _boards_ebalbharati  # noqa: E402,F401  (registers the eBalbharati adapter)
