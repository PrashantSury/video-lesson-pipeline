"""eBalbharati (Maharashtra textbooks) catalog adapter: the ASP.NET WebForms "postback" site.

``https://books.ebalbharati.in/ebook.aspx`` does not list books as ``<a href="*.pdf">``. Every card is::

    <div class=divbooknm title='४ थी गणित मराठी'>...</div> ...
    <div class='button' onclick='SaveToDisk("https://ebooks.ebalbharati.in/pdfs/401060004.pdf","401060004.pdf");'>

and the class / medium filter and the paging are the page's own UpdatePanel postback (verified 2026-12-11):

1. ``GET ebook.aspx`` -> hidden fields ``__VIEWSTATE``, ``__VIEWSTATEGENERATOR``, ``__EVENTVALIDATION`` and ``txtyear``.
2. ``POST ebook.aspx`` with ``__EVENTTARGET=upBtn``, ``__EVENTARGUMENT=" <classId> <mediumId>#<page>"`` (class ids 201..212
   = 1st..12th, medium ids 301 Marathi / 302 Hindi / 303 English), the three hidden fields, ``txtSelected=""``,
   ``txtyear``, ``ScriptManager1="upBtn|upBtn"``, ``__ASYNCPOST=true`` and the header ``X-MicrosoftAjax: Delta=true``.
   The server only does a partial (async) render for a browser-like ``User-Agent``; others get a 500 error.
3. The answer contains the cards of that page (12 books) and ``<span id="lblNoOfPages">N</span>``; repeat for pages 2..N.

All requests go through the guarded HTTP stack (``make_live_fetcher``: allowed_domains, redirect check, robots.txt, the
``--delay`` rate limit), via the fetcher's ``post`` method. Nothing here touches the network on its own.

Subject mapping: the LAST word of a title is the book's medium ("गणित मराठी"), not its subject, so it is removed first.
Co-curricular books (कार्यशिक्षण, शारीरिक शिक्षण व निरामयता, कला शिक्षण, ...) are skipped unless the caller asks for
them with the subject ``co-curricular`` / ``other``. History, geography and civics books are filed together under the
subject ``social-science`` (the name exams use); the unlisted second/third languages (Sanskrit, Pali, Gujarati...) get
their own folder name.
"""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import urlencode

from vlp.sources.boards import (
    BoardError,
    BookEntry,
    CatalogAdapter,
    Fetcher,
    canonical_subject,
    register_adapter,
    slug,
)
from vlp.util import windows_safe_name

CATALOG_URL = "https://books.ebalbharati.in/ebook.aspx"
CLASS_ID = {f"class-{n}": f"2{n:02d}" for n in range(1, 13)}
MEDIUM_ID = {"marathi": "301", "hindi": "302", "english": "303"}
# ASP.NET only does a partial (UpdatePanel) render for a browser it recognises; "Mozilla/5.0 (compatible; ...)" is enough.
POST_USER_AGENT = "Mozilla/5.0 (compatible; vlp-textbook-fetch/0.1; personal study use; polite, one request at a time)"
MAX_PAGES = 30  # safety cap: the biggest class/medium list seen is 2-3 pages of 12

# Words that end a title and name the book's language/medium, not its subject.
_TAIL_WORDS = ("मराठी", "हिंदी", "इंग्रजी", "उर्दु", "उर्दू", "गुजराती", "कन्नड", "तेलुगु", "तामिळ", "बंगाली", "सिंधी",
               "marathi", "hindi", "english", "urdu")
_TAIL = re.compile(r"\s*(?:" + "|".join(_TAIL_WORDS) + r")\s*$", re.IGNORECASE)

CO_CURRICULAR = "co-curricular"
# (regex on the title with its medium word removed, subject folder). First match wins, so order matters.
_SUBJECT_RULES: tuple[tuple[str, str], ...] = (
    (r"कार्यशिक्षण|शारीरिक|निरामयता|कला\s*शिक्षण|व्यावसायिक|संरक्षण|स्व-?\s*विकास|कलारसास्वाद|work\s*education|"
     r"खेळू,?\s*करू|physical education|art education", CO_CURRICULAR),
    (r"गणित|mathematics|maths?\b", "maths"),
    (r"सायन्स|विज्ञान|science", "science"),
    (r"इतिहास|history|भूगोल|geography|नागरिकशास्त्र|राज्यशास्त्र|civics|समाजशास्त्र|social", "social-science"),
    (r"आपल्या सभोवतालचे जग|परिसर\s*अभ्यास|environment", "evs"),
    (r"माय\s*इंग्लिश|my\s*english|english", "english"),
    (r"संस्कृत|sanskrit|आमोद|आनन्द", "sanskrit"),
    (r"पाली|पालि|अर्धमागधी", "pali-ardhamagadhi"),
    (r"मराठी", "marathi"),
    (r"हिंदी|हिन्दी", "hindi"),
    (r"इंग्रजी", "english"),
)
_LANG_READERS = r"बालभारती|कुमारभारती|युवकभारती|लोकभारती|सुलभभारती|सुगमभारती|साहित्य\s*भारती|भारती"
_LANG_OF_TAIL = {"मराठी": "marathi", "हिंदी": "hindi", "इंग्रजी": "english", "उर्दु": "urdu", "उर्दू": "urdu",
                 "गुजराती": "gujarati", "कन्नड": "kannada", "तेलुगु": "telugu", "तामिळ": "tamil", "बंगाली": "bengali",
                 "सिंधी": "sindhi", "marathi": "marathi", "hindi": "hindi", "english": "english", "urdu": "urdu"}
_SOCIAL = ("history", "geography", "civics", "social-science", "social-studies")


def subject_of(title: str) -> str:
    """'४ थी गणित मराठी' -> 'maths' (trailing medium word dropped). A language reader such as 'बालभारती मराठी' is the
    first-language book and is filed under the language named by the trailing word ('marathi', 'hindi', 'english' ...)."""
    clean = " ".join(html.unescape(title).split())
    tail = _TAIL.search(clean)
    core = clean[: tail.start()] if tail else clean
    low = core.lower()
    for pattern, subject in _SUBJECT_RULES:
        if re.search(pattern, low if pattern.isascii() else core, re.IGNORECASE):
            return subject
    if tail:
        lang = _LANG_OF_TAIL.get(tail.group(0).strip().lower(), "general")
        # a book of a minor language (e.g. गरवी ... गुजराती), not an unknown Marathi/Hindi/English subject
        if re.search(_LANG_READERS, core) or lang not in ("marathi", "hindi", "english", "general"):
            return lang
    return "general"


def book_cards(text: str) -> list[tuple[str, str]]:
    """[(title, pdf_url)] for every card in a catalog answer (HTML page or async postback response)."""
    titles = [html.unescape(t).strip() for t in re.findall(r"divbooknm title='([^']*)'", text)]
    pdfs = re.findall(r'SaveToDisk\(\s*"([^"]+?\.pdf)"', text, re.IGNORECASE)
    if len(titles) != len(pdfs):  # never guess a pairing
        raise BoardError(f"eBalbharati catalog changed: {len(titles)} titles but {len(pdfs)} PDF links on one page")
    return list(zip(titles, pdfs, strict=True))


def hidden_field(page: str, name: str) -> str:
    key = re.escape(name)
    m = re.search(rf'<input[^>]*\bid="{key}"[^>]*\bvalue="([^"]*)"', page) or \
        re.search(rf'<input[^>]*\bname="{key}"[^>]*\bvalue="([^"]*)"', page)
    return html.unescape(m.group(1)) if m else ""


def page_count(answer: str) -> int:
    m = re.search(r'id="lblNoOfPages"[^>]*>\s*(\d+)', answer)
    return max(1, int(m.group(1))) if m else 1


def is_postback_page(page: str) -> bool:
    return "__VIEWSTATE" in page and 'id="upBtn"' in page


class EBalbharatiAdapter(CatalogAdapter):
    """Reads the live eBalbharati catalog through its postback; falls back to the generic ``<a href=*.pdf>`` parser when
    ``catalog_url`` points at some other (static or JSON) page, so board.yaml mirrors/test catalogs keep working."""

    name = "ebalbharati"
    default_catalog_url = CATALOG_URL
    default_allowed_domains = ("ebalbharati.in",)  # catalog on books.ebalbharati.in, PDFs on ebooks.ebalbharati.in

    def list_books(self, cfg: dict[str, Any], board: str, klass: str, medium: str, subject: str | None = None,
                   fetcher: Fetcher | None = None) -> list[BookEntry]:
        from vlp.sources.boards import board_allowed_domains, make_live_fetcher

        url = self.catalog_url(cfg, klass, medium)
        fetch = fetcher or make_live_fetcher(board_allowed_domains(cfg, url))
        page = fetch(url).decode("utf-8", "replace")
        if not is_postback_page(page):
            return super().list_books(cfg, board, klass, medium, subject, lambda _u: page.encode("utf-8"))
        post = getattr(fetch, "post", None)
        if post is None:
            raise BoardError("the eBalbharati catalog needs a fetcher that can POST (use the built-in one)")
        if klass not in CLASS_ID or medium not in MEDIUM_ID:
            raise BoardError(f"eBalbharati has no filter for {klass}/{medium} (mediums: {', '.join(MEDIUM_ID)})")
        fields = {name: hidden_field(page, name) for name in ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION")}
        year = hidden_field(page, "txtyear")
        want = _wanted_subject(subject)
        out: list[BookEntry] = []
        seen: set[str] = set()
        number, pages = 1, 1
        while number <= min(pages, MAX_PAGES):
            form = {"__EVENTTARGET": "upBtn", "__EVENTARGUMENT": f" {CLASS_ID[klass]} {MEDIUM_ID[medium]}#{number}",
                    **fields, "txtSelected": "", "txtyear": year, "ScriptManager1": "upBtn|upBtn", "__ASYNCPOST": "true"}
            answer = _post_with_retry(post, url, urlencode(form).encode("ascii")).decode("utf-8", "replace")
            error = re.match(r"\d+\|error\|(\d+)\|([^|]*)\|", answer)  # ASP.NET async error: "179|error|500|<message>|"
            if error:
                raise BoardError(f"eBalbharati catalog refused the request (HTTP {error.group(1)}): {error.group(2)[:120]}")
            pages = page_count(answer)
            for title, pdf in book_cards(answer):
                subj = subject_of(title)
                if pdf in seen or (subj == CO_CURRICULAR and want != CO_CURRICULAR):
                    continue
                seen.add(pdf)
                if want and subj != want:
                    continue
                out.append(BookEntry(board=board, klass=klass, medium=medium, subject=windows_safe_name(subj),
                                     title=" ".join(title.split()), url=pdf))
            number += 1
        # same file name twice in one subject folder would overwrite: disambiguate by the numeric book id (already the name)
        return sorted(out, key=lambda e: (e.subject, e.filename))


def _post_with_retry(post: Any, url: str, body: bytes, attempts: int = 3) -> bytes:
    """The state site is slow and sometimes times out; retry transient network errors (each retry still waits --delay)."""
    for attempt in range(1, attempts + 1):
        try:
            return post(url, body, {"X-MicrosoftAjax": "Delta=true", "X-Requested-With": "XMLHttpRequest", "Referer": url,
                                    "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
                                    "User-Agent": POST_USER_AGENT})
        except BoardError as exc:
            if attempt == attempts or "network_error" not in str(exc):
                raise
    raise AssertionError("unreachable")  # pragma: no cover


def _wanted_subject(subject: str | None) -> str | None:
    if not subject:
        return None
    s = canonical_subject(subject)
    if s in _SOCIAL or slug(subject) in _SOCIAL:
        return "social-science"
    if slug(subject) in ("other", "co-curricular", "cocurricular"):
        return CO_CURRICULAR
    return s


# Registered under the board's historic names too, so existing `adapter: ebalbharati` / `balbharati` configs get it.
register_adapter(EBalbharatiAdapter(), "balbharati", "ebalbharati_postback")

__all__ = ["CATALOG_URL", "CLASS_ID", "MEDIUM_ID", "EBalbharatiAdapter", "book_cards", "subject_of"]
