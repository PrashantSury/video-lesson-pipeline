"""Opt-in subject syllabus, linked to template slides by stable objective IDs."""

import re
from copy import deepcopy
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any

from vlp.config import Series
from vlp.figures.figures import safe_path
from vlp.lessons.lesson import SLIDE_ID, Lesson, LessonError
from vlp.manifest import EpisodeState
from vlp.sources.textbook import open_pdf, page_text
from vlp.util import read_json, sha256_file, sha256_json

Row = dict[str, Any]
STAGES = ("Uncovered", "Planned", "Generated", "Reviewed", "Approved", "Published")
LINE = re.compile(r"(\d+(?:\.\d+)*|[a-zA-Z][\w-]*)[.)]\s+(.+)")


def extract(text: str) -> list[Row]:
    """Read numbered objectives. Unknown lines fail visibly instead of shrinking the denominator."""
    result: dict[str, Row] = {}
    topic = ""
    subject_weight = None
    for line, raw in enumerate(text.splitlines(), 1):
        raw = raw.strip()
        if not raw:
            continue
        if match := re.fullmatch(r"(?:Subject weight|भारांश)\s*=\s*(\d+(?:\.\d+)?)%", raw):
            if subject_weight is not None or float(match[1]) > 100:
                raise LessonError("Check the subject weight.")
            subject_weight = float(match[1])
            continue
        if raw.startswith("# "):
            topic = raw[2:].strip()
            continue
        match = LINE.fullmatch(raw)
        if not match or match[1] in result:
            raise LessonError(f"Syllabus line {line} needs a unique numbered objective.")
        key, title = match.groups()
        weight = re.search(r"\s+\[(\d+(?:\.\d+)?)%\]$", title)
        percent = float(weight[1]) if weight else None
        if percent is not None and percent > 100:
            raise LessonError(f"Invalid weight at syllabus line {line}.")
        label = title[:weight.start()].strip() if weight else title
        if not label or re.search(r"\[[^\]]*%\]$", label):
            raise LessonError(f"Invalid objective or weight at syllabus line {line}.")
        parent = key.rpartition(".")[0]
        if parent and parent not in result:
            raise LessonError(f"Missing parent {parent} at syllabus line {line}.")
        result[key] = dict(id=key, line=line, topic=result[parent]["topic"] if parent else topic or label,
                           subtopic=label if parent or topic else "", objective=label, weight=percent)
    if not result:
        raise LessonError("No syllabus objectives extracted. Check the source text.")
    return [dict(row, subject_weight=subject_weight) for row in result.values()]


def _document(path: Path) -> list[str]:
    if path.suffix.lower() != ".pdf":
        return path.read_text(encoding="utf-8-sig").split("\f")
    with open_pdf(path) as doc:
        return [page_text(doc, i + 1, allow_ocr=False)[0] for i in range(doc.page_count)]



# Official syllabus registry for scopes whose official PDF in sources/.../syllabus/ is a scan.
# Exam-agnostic: any exam/class/paper/subject can also place a structured .txt/.md/.json/.yaml
# syllabus file in sources/<exam>/<class>/<paper>/<subject>/syllabus/ which is discovered first.
OFFICIAL_SYLLABI: dict[tuple[str, str, str, str], dict[str, Any]] = {
    ("msce-scholarship", "class-4", "paper-1", "marathi"): {
        "source": "pse-std4-marathi-medium-first-language-syllabus.pdf",
        "subject_weight": 100.0,
        "units": [
            {
                "id": "1",
                "title": "आकलन",
                "weight": 24.0,
                "subtopics": [
                    ("1.1", "उतारा व त्यावर आधारित प्रश्न"),
                    ("1.2", "कविता व त्यावर आधारित प्रश्न"),
                    ("1.3", "संवादावर आधारित प्रश्न"),
                    ("1.4", "सुसंगत वाक्यांचा परिच्छेद"),
                    ("1.5", "जाहिरातीवर आधारित प्रश्न"),
                ],
            },
            {
                "id": "2",
                "title": "शब्दसंपत्ती",
                "official_title": "शब्दसंपत्तीवरील प्रभुत्व",
                "weight": 40.0,
                "subtopics": [
                    ("2.1", "समानार्थी शब्द"),
                    ("2.2", "विरुद्धार्थी शब्द"),
                    ("2.3", "समूहदर्शक शब्द"),
                    ("2.4", "शब्दसमूहाबद्दल एक शब्द"),
                    ("2.5", "आलंकारिक शब्द"),
                    ("2.6", "जोडशब्द"),
                    ("2.7", "शब्दकोडी"),
                    ("2.8", "एकाच शब्दाचे भिन्न अर्थ शोधणे"),
                    ("2.9", "अक्षर जुळवून अर्थपूर्ण शब्द तयार करणे"),
                    ("2.10", "पिलू दर्शक शब्द, घर दर्शक शब्द, ध्वनी दर्शक शब्द"),
                    ("2.11", "म्हणी"),
                    ("2.12", "वाक्प्रचार"),
                ],
            },
            {
                "id": "3",
                "title": "कार्यात्मक व्याकरण",
                "weight": 32.0,
                "subtopics": [
                    ("3.1", "वर्णमाला"),
                    ("3.2", "शब्दकोशाप्रमाणे शब्दांचा क्रम लावणे"),
                    ("3.3", "शब्दांच्या जाती"),
                    ("3.4", "लिंग"),
                    ("3.5", "वचन"),
                    ("3.6", "काळ"),
                    ("3.7", "विरामचिन्हे"),
                    ("3.8", "वाक्यांचे भाग"),
                    ("3.9", "शुद्ध - अशुद्ध शब्द"),
                    ("3.10", "प्रत्यय घटित व उपसर्ग घटित शब्द"),
                ],
            },
            {
                "id": "4",
                "title": "भाषाविषयक सामान्यज्ञान",
                "weight": 4.0,
                "subtopics": [
                    ("4", "भाषाविषयक सामान्यज्ञान"),
                ],
            },
        ],
    },
    ("msce-scholarship", "class-4", "paper-1", "maths"): {
        "source": "pse-std4-marathi-medium-maths-syllabus.pdf",
        "subject_weight": 100.0,
        "units": [
            {
                "id": "1",
                "title": "संख्याज्ञान",
                "weight": 16.0,
                "subtopics": [
                    ("1.1", "आंतरराष्ट्रीय संख्याचिन्हे वाचन व लेखन"),
                    ("1.2", "पाच अंकांपर्यंतच्या संख्यांचे वाचन व लेखन"),
                    ("1.3", "अंकांची दर्शनी किंमत, स्थानिक किंमत, विस्तारित मांडणी"),
                    ("1.4", "मोठ्यात मोठी व लहानात लहान संख्या"),
                    ("1.5", "संख्यांचा चढता क्रम व उतरता क्रम, तुलना"),
                    ("1.6", "1 ते 100 संख्यावर आधारित प्रश्न."),
                    ("1.7", "सम, विषम संख्या"),
                    ("1.8", "1 ते 100 मधील मूळ, संयुक्त, त्रिकोणी व चौरस संख्या"),
                ],
            },
            {
                "id": "2",
                "title": "संख्यांवरील क्रिया",
                "weight": 20.0,
                "subtopics": [
                    ("2.1", "बेरीज (पाच अंकी संख्यापर्यंत) हातच्याची बेरीज, शाब्दिक उदाहरणे."),
                    ("2.2", "वजाबाकी (पाच अंकी संख्यापर्यंत) हातच्याची वजाबाकी, शाब्दिक उदाहरणे."),
                    ("2.3", "गुणाकार (तीन अंकी गुणिले दोन अंकी संख्यापर्यंत) शाब्दिक उदाहरणे."),
                    ("2.4", "भागाकार (तीन अंकी भागिले दोन अंकी संख्यापर्यंत) शाब्दिक उदाहरणे."),
                ],
            },
            {
                "id": "3",
                "title": "अपूर्णांक",
                "weight": 12.0,
                "subtopics": [
                    ("3.1", "अपूर्णांकाचे अर्थ, वाचन व लेखन."),
                    ("3.2", "व्यवहारी अपूर्णांक - समच्छेद अपूर्णांक, भिन्नच्छेद अपूर्णांक, अपूर्णांकाचा लहानमोठेपणा, चढता उतरता क्रम."),
                    ("3.3", "अंशाधिक, छेदाधिक व पूर्णांकयुक्त अपूर्णांक, तुलना व परस्पर रुपांतर."),
                ],
            },
            {
                "id": "4",
                "title": "मापन / महत्त्वमापन",
                "weight": 20.0,
                "subtopics": [
                    ("4.1", "लांबी, वस्तुमान, धारकता एककाचे परस्पर रुपांतर, बेरीज, वजाबाकी व शाब्दिक उदाहरणे"),
                    ("4.2", "कालमापन : घड्याळ (मध्यान्हपूर्व, माध्यान्होत्तर) तास, मिनिटे परस्पर रुपांतर"),
                    ("4.3", "दिनदर्शिका"),
                    ("4.4", "कागदमापन"),
                    ("4.5", "नाणी - नोटा (रुपये-पैसे) परस्पर रुपांतर, मूलभूत क्रियांवर आधारित शाब्दिक उदाहरणे."),
                ],
            },
            {
                "id": "5",
                "title": "आकृतिबंध",
                "weight": 8.0,
                "subtopics": [
                    ("5.1", "भौमितिक आकार"),
                    ("5.2", "संख्या"),
                    ("5.3", "विविध मुक्तहस्त आकृत्या"),
                ],
            },
            {
                "id": "6",
                "title": "भूमिती",
                "weight": 18.0,
                "subtopics": [
                    ("6.1", "कोन व त्यांचे प्रकार (काटकोन, लघुकोन, विशालकोन)"),
                    ("6.2", "सममिती"),
                    ("6.3", "शिरोबिंदू, बाजू : त्रिकोण, चौरस, आयत"),
                    ("6.4", "वर्तुळ : त्रिज्या, जीवा, व्यास, केंद्र, कड (परीघ), अंतर्भाग, बाह्यभाग"),
                    ("6.5", "परिमिती - त्रिकोण, आयत, चौरस"),
                    ("6.6", "क्षेत्रफळ - आयत, चौरस"),
                    ("6.7", "त्रिमिती वस्तू व घडणी"),
                    ("6.8", "दंडगोल, शंकू व गोल (कडा व कोपरे)"),
                    ("6.9", "इष्टिकाचिती व घन (कडा, शिरोबिंदू, पृष्ठे)"),
                ],
            },
            {
                "id": "7",
                "title": "चित्रालेख",
                "weight": 6.0,
                "subtopics": [
                    ("7.1", "चित्ररूप माहितीचे आकलन"),
                ],
            },
        ],
    },
}


def subtopic_episode_id(subtopic_id: str) -> str:
    """Stable episode ID for one official syllabus sub-topic (e.g. '2.2' -> 'st-2-2')."""
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", str(subtopic_id).strip()).strip("-").lower()
    return f"st-{slug}"


def _rows_from_registered_syllabus(spec: dict[str, Any], *, local_source_present: bool = False) -> list[Row]:
    rows: list[Row] = []
    line = 0
    subject_weight = float(spec.get("subject_weight", 100.0))
    source_name = str(spec.get("source") or "official-syllabus")
    verification_status = "verified_local_source" if local_source_present else "registered_only"
    for unit in spec.get("units", []):
        unit_title = str(unit["title"])
        unit_weight = float(unit["weight"])
        subtopics = list(unit.get("subtopics", []))
        # Do not fabricate official per-subtopic weights when the official syllabus only gives unit weights.
        for item in subtopics:
            if len(item) == 3:
                st_id, st_title, st_weight = item
                verified_subtopic_weight: float | None = float(st_weight) if st_weight is not None else None
            else:
                st_id, st_title = item
                verified_subtopic_weight = None
            line += 1
            rows.append({
                "id": str(st_id),
                "line": line,
                "topic": unit_title,
                "official_unit_title": str(unit.get("official_title") or unit_title),
                "subtopic": str(st_title),
                "objective": str(st_title),
                "unit_id": str(unit["id"]),
                "unit_weight": unit_weight,
                "weight": verified_subtopic_weight,
                "weight_source": "official_subtopic" if verified_subtopic_weight is not None else "unit_only",
                "subject_weight": subject_weight,
                "source": source_name,
                "requires": [],
                "lessons": {},
                "episode_id": subtopic_episode_id(str(st_id)),
                "textbook_role": "examples_only",
                "discovered_from_sources": local_source_present,
                "local_source_present": local_source_present,
                "verification_status": verification_status,
            })
    return rows


def normalize_syllabus_spec(raw: dict[str, Any], *, default_source: str = "syllabus.json") -> dict[str, Any]:
    """Validate and normalize a syllabus JSON spec with units, weights, and subtopics."""
    if not isinstance(raw, dict):
        raise LessonError("Syllabus JSON must be an object.")
    raw_units = raw.get("units")
    if not isinstance(raw_units, list) or not raw_units:
        raise LessonError("Syllabus JSON must contain a non-empty 'units' list.")
    units: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for u_idx, unit in enumerate(raw_units, 1):
        if not isinstance(unit, dict):
            continue
        u_title = str(unit.get("title") or unit.get("topic") or "").strip()
        if not u_title:
            raise LessonError(f"Unit #{u_idx} is missing a title.")
        u_id = str(unit.get("id") or u_idx).strip()
        try:
            u_weight = float(unit.get("weight") or 0.0)
        except (TypeError, ValueError) as exc:
            raise LessonError(f"Unit '{u_title}' has an invalid weight.") from exc
        raw_subs = unit.get("subtopics")
        subs: list[tuple[str, str] | tuple[str, str, float | None]] = []
        if isinstance(raw_subs, list) and raw_subs:
            for s_idx, item in enumerate(raw_subs, 1):
                if isinstance(item, dict):
                    st_id = str(item.get("id") or f"{u_id}.{s_idx}").strip()
                    st_title = str(item.get("title") or item.get("subtopic") or item.get("objective") or "").strip()
                    st_w_raw = item.get("weight")
                    st_w: float | None = float(str(st_w_raw)) if st_w_raw not in (None, "") else None
                elif isinstance(item, (list, tuple)) and len(item) >= 2:
                    st_id = str(item[0]).strip()
                    st_title = str(item[1]).strip()
                    st_w = float(item[2]) if len(item) >= 3 and item[2] not in (None, "") else None
                elif isinstance(item, str) and item.strip():
                    st_id = f"{u_id}.{s_idx}"
                    st_title = item.strip()
                    st_w = None
                else:
                    continue
                if not st_title:
                    continue
                if st_id in seen_ids:
                    st_id = f"{u_id}.{s_idx}"
                seen_ids.add(st_id)
                subs.append((st_id, st_title, st_w) if st_w is not None else (st_id, st_title))
        else:
            st_id = u_id
            seen_ids.add(st_id)
            subs.append((st_id, u_title))
        if subs:
            entry: dict[str, Any] = {"id": u_id, "title": u_title, "weight": u_weight, "subtopics": subs}
            if unit.get("official_title"):
                entry["official_title"] = str(unit["official_title"]).strip()
            units.append(entry)
    if not units:
        raise LessonError("Syllabus JSON has no usable units or subtopics.")
    return {
        "schema_version": int(raw.get("schema_version") or 1),
        "source": str(raw.get("source") or default_source).strip() or default_source,
        "subject_weight": float(raw.get("subject_weight") or 100.0),
        "units": units,
    }


def load_syllabus_json(path: Path) -> list[Row]:
    """Load official syllabus rows from a per-scope syllabus.json file."""
    data = read_json(path)
    spec = normalize_syllabus_spec(data, default_source=path.name)
    rows = _rows_from_registered_syllabus(spec, local_source_present=True)
    for r in rows:
        r["discovered_from_sources"] = True
        r["local_source_present"] = True
        r["verification_status"] = "verified_local_source"
    return rows


def save_syllabus_json(path: Path, raw_spec: dict[str, Any]) -> dict[str, Any]:
    """Validate and atomically write a normalized per-scope syllabus.json file."""
    import json

    spec = normalize_syllabus_spec(raw_spec, default_source=str(raw_spec.get("source") or path.name))
    # Serialize subtopics cleanly as objects for readability and future editing.
    serial_units: list[dict[str, Any]] = []
    for unit in spec["units"]:
        serial_subs: list[dict[str, Any]] = []
        for item in unit["subtopics"]:
            sub_obj: dict[str, Any] = {"id": item[0], "title": item[1]}
            if len(item) >= 3 and item[2] is not None:
                sub_obj["weight"] = item[2]
            serial_subs.append(sub_obj)
        u_obj: dict[str, Any] = {
            "id": unit["id"],
            "title": unit["title"],
            "weight": unit["weight"],
            "subtopics": serial_subs,
        }
        if unit.get("official_title"):
            u_obj["official_title"] = unit["official_title"]
        serial_units.append(u_obj)
    payload = {
        "schema_version": spec["schema_version"],
        "source": spec["source"],
        "subject_weight": spec["subject_weight"],
        "units": serial_units,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return payload


_PDF_SYLLABUS_CACHE: dict[tuple[str, int, int], list[Row]] = {}
_MAX_AUTO_PDF_PAGES = 12
_TOC_DOTS_RE = re.compile(r"\.{5,}")


def _rows_from_pdf_syllabus(path: Path) -> list[Row]:
    """Extract high-confidence syllabus rows from a subject-syllabus PDF text layer.

    Exam-agnostic and intentionally strict: never auto-populates episodes from multi-page
    information bulletins, prose guidelines, tables of contents, or PDFs with duplicate IDs.
    No OCR or AI is invoked.
    """
    from vlp.sources.syllabus_import import _parse_tabular_unit_text

    stat = path.stat()
    cache_key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    cached = _PDF_SYLLABUS_CACHE.get(cache_key)
    if cached is not None:
        return deepcopy(cached)

    def _reject() -> list[Row]:
        _PDF_SYLLABUS_CACHE[cache_key] = []
        return []

    try:
        import pymupdf  # type: ignore[import-untyped]

        with pymupdf.open(path) as doc:
            if doc.page_count == 0 or doc.page_count > _MAX_AUTO_PDF_PAGES:
                return _reject()
            full_text = "\n".join(str(page.get_text("text") or "") for page in doc)
    except (OSError, ValueError, RuntimeError):
        return _reject()

    compact = re.sub(r"[\s|0-9]+|page", "", full_text, flags=re.I)
    if len(compact) < 30:
        return _reject()

    rows: list[Row] = []
    # Prefer strict tabular syllabus tables whose unit weights sum to ~100%.
    tabular_units = _parse_tabular_unit_text(full_text)
    if tabular_units:
        weight_total = sum(float(u.get("weight") or 0.0) for u in tabular_units)
        if not (99.0 <= weight_total <= 101.0):
            return _reject()
        if any(float(u.get("weight") or 0.0) <= 0.0 for u in tabular_units):
            return _reject()
        spec = normalize_syllabus_spec({"source": path.name, "units": tabular_units}, default_source=path.name)
        rows = _rows_from_registered_syllabus(spec, local_source_present=True)
    else:
        # Otherwise accept only strictly formatted numbered objectives without TOC dot leaders.
        try:
            extracted = extract(full_text)
        except LessonError:
            return _reject()
        if len(extracted) < 2:
            return _reject()
        for r in extracted:
            r.setdefault("source", path.name)
            r.setdefault("requires", [])
            r.setdefault("lessons", {})
            r.setdefault("episode_id", subtopic_episode_id(str(r["id"])))
            r.setdefault("textbook_role", "examples_only")
            r.setdefault(
                "weight_source",
                "official_subtopic" if r.get("weight") is not None else "unit_only",
            )
        rows = extracted

    # Reject TOC lines, empty/blank IDs, and any duplicate episode IDs.
    if not rows:
        return _reject()
    seen_ep_ids: set[str] = set()
    for r in rows:
        ep_id = str(r.get("episode_id") or "").strip()
        if not ep_id or ep_id == "st-" or ep_id in seen_ep_ids:
            return _reject()
        if _TOC_DOTS_RE.search(str(r.get("topic") or "")) or _TOC_DOTS_RE.search(str(r.get("objective") or "")):
            return _reject()
        seen_ep_ids.add(ep_id)
        r["discovered_from_sources"] = True
        r["local_source_present"] = True
        r["verification_status"] = "pdf_text_extracted"

    _PDF_SYLLABUS_CACHE[cache_key] = deepcopy(rows)
    return rows


def official_syllabus_rows(
    exam: str,
    klass: str,
    paper: str,
    subject: str,
    sources_root: Path | None = None,
) -> list[Row]:
    """Read official syllabus sub-topics from sources/.../syllabus/ or the registered catalog.

    Exam-agnostic priority:
      1. Local structured JSON (``syllabus.json`` / ``*.json``)
      2. Local structured text (``*.txt`` / ``*.md``, excluding ``README.md``)
      3. Local selectable-text PDF (``*.pdf``, no OCR/AI)
      4. Registered catalog fallback (``OFFICIAL_SYLLABI``, for scanned PDFs)
    """
    subject_dir = (
        sources_root / exam / klass / paper / subject
        if sources_root is not None
        else None
    )
    if subject_dir is not None and (subject_dir / "syllabus").is_dir():
        syl_dir = subject_dir / "syllabus"
        json_candidates: list[Path] = []
        primary = syl_dir / "syllabus.json"
        if primary.is_file() and not primary.is_symlink():
            json_candidates.append(primary)
        for p in sorted(syl_dir.glob("*.json")):
            if p != primary and p.is_file() and not p.is_symlink():
                json_candidates.append(p)
        for candidate in json_candidates:
            try:
                loaded = load_syllabus_json(candidate)
            except (OSError, ValueError, LessonError):
                continue
            if loaded:
                return loaded
        for ext in ("*.txt", "*.md"):
            for candidate in sorted(syl_dir.glob(ext)):
                if candidate.name.lower() == "readme.md":
                    continue
                try:
                    extracted = extract(candidate.read_text(encoding="utf-8-sig"))
                except (OSError, LessonError):
                    continue
                if extracted:
                    for r in extracted:
                        r.setdefault("source", candidate.name)
                        r.setdefault("requires", [])
                        r.setdefault("lessons", {})
                        r.setdefault("episode_id", subtopic_episode_id(str(r["id"])))
                        r.setdefault("textbook_role", "examples_only")
                        r["discovered_from_sources"] = True
                        r["local_source_present"] = True
                        r["verification_status"] = "verified_local_source"
                        r.setdefault(
                            "weight_source",
                            "official_subtopic" if r.get("weight") is not None else "unit_only",
                        )
                    return extracted
        for candidate in sorted(syl_dir.glob("*.pdf")):
            if candidate.is_file() and not candidate.is_symlink():
                try:
                    pdf_rows = _rows_from_pdf_syllabus(candidate)
                except (OSError, ValueError, LessonError):
                    continue
                if pdf_rows:
                    return pdf_rows

    spec = OFFICIAL_SYLLABI.get((exam, klass, paper, subject))
    if spec is not None:
        pdfs: list[str] = []
        if subject_dir is not None and (subject_dir / "syllabus").is_dir():
            pdfs = sorted(
                p.name for p in (subject_dir / "syllabus").glob("*.pdf")
                if p.is_file() and not p.is_symlink()
            )
        rows = _rows_from_registered_syllabus(spec, local_source_present=bool(pdfs))
        if pdfs:
            for r in rows:
                r["source"] = pdfs[0]
        return rows
    return []


def syllabus_episodes_for_scope(
    exam: str,
    klass: str,
    paper: str,
    subject: str,
    sources_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Build one episode entry per official syllabus sub-topic (textbook chapters are examples only)."""
    from collections import Counter

    rows = official_syllabus_rows(exam, klass, paper, subject, sources_root=sources_root)
    sub_counts = Counter(" ".join(str(r["objective"]).split()).casefold() for r in rows)
    episodes: list[dict[str, Any]] = []
    for r in rows:
        obj = str(r["objective"])
        unit = str(r["topic"])
        norm_obj = " ".join(obj.split()).casefold()
        if sub_counts[norm_obj] > 1 and unit and unit.casefold() != norm_obj:
            topic_label = f"{r['id']} {unit} — {obj}"
        else:
            topic_label = f"{r['id']} {obj}"
        entry: dict[str, Any] = {
            "id": str(r["episode_id"]),
            "syllabus_objective_id": str(r["id"]),
            "unit": unit,
            "unit_weight": float(r.get("unit_weight") or r.get("weight") or 0.0),
            "weight": float(r["weight"]) if r.get("weight") is not None else None,
            "weight_source": str(r.get("weight_source") or "unit_only"),
            "topic": topic_label,
            "subtopic": obj,
            "textbook_role": "examples_only",
            "syllabus_source": str(r.get("source") or ""),
            "syllabus_verification_status": str(r.get("verification_status") or "registered_only"),
        }
        episodes.append(entry)
    return episodes


def _source_discovered_curriculum(series: Series) -> list[Row]:
    src = series.data.get("sources") or {}
    exam = str(src.get("exam") or "")
    klass = str(src.get("class") or "")
    paper = str(src.get("paper") or "")
    subject = str(src.get("subject") or "")
    if not (exam and klass and paper and subject):
        return []
    rows = official_syllabus_rows(exam, klass, paper, subject, sources_root=series.sources_root)
    if not rows:
        return []
    by_id = {str(r["id"]): r for r in rows}
    by_ep = {str(r["episode_id"]): r for r in rows}
    for ep in series.data.get("episodes", []):
        ep_id = str(ep.get("id") or "")
        obj_id = str(ep.get("syllabus_objective_id") or ep.get("objective_id") or "")
        target = by_id.get(obj_id) or by_ep.get(ep_id)
        if target is not None and ep_id:
            target["lessons"][ep_id] = {}
    return rows


def curriculum(series: Series) -> list[Row]:
    folder = series.subject_dir
    ref = f"templates/{series.name}.syllabus.json"
    if not (folder / ref).exists():
        return _source_discovered_curriculum(series)
    try:
        mapping = read_json(safe_path(folder, ref))
        name = mapping["source"]
        if not re.fullmatch(r"[^/\\]+\.(?:txt|md|pdf)", name):
            raise LessonError("Expected a local syllabus filename.")
        source = safe_path(folder, f"syllabus/{name}")
        pages = _document(source)
        if not all(page.strip() for page in pages):
            raise LessonError("Check the empty syllabus page before mapping objectives.")
        rows = extract("\n".join(pages))
        files: dict[Path, tuple[str, int]] = {}
        digest = sha256_file(source)
        links = mapping.get("objectives", {})
        keys = {r["id"] for r in rows}
        if not isinstance(links, dict) or links.keys() - keys:
            raise LessonError("Unknown syllabus objective in the mapping.")
        dependencies: TopologicalSorter[str] = TopologicalSorter()
        episodes = {e["id"] for e in series.data["episodes"]}
        for row in rows:
            key = row["id"]
            link = links.get(key, {})
            if not isinstance(link, dict) or link.keys() - {"requires", "lessons"}:
                raise LessonError(f"Invalid syllabus mapping for {key}.")
            requires = link.get("requires", [])
            if not isinstance(requires, list) or set(requires) - keys:
                raise LessonError(f"Unknown prerequisite for {key}.")
            dependencies.add(key, *requires)
            lessons = link.get("lessons", {})
            if not isinstance(lessons, dict) or lessons.keys() - episodes:
                raise LessonError(f"Unknown episode for {key}.")
            evidence: Row = {}
            for episode, slides in lessons.items():
                if not isinstance(slides, dict) or not slides:
                    raise LessonError(f"Map objective {key} to at least one teaching slide.")
                evidence[episode] = {}
                for sid, item in slides.items():
                    if not SLIDE_ID.fullmatch(sid) or sid in {"hook", "recap"} or item["role"] not in {
                        "explanation", "example", "practice", "reading", "vocabulary", "revision"
                    }:
                        raise LessonError(f"Invalid teaching slide for {episode}.")
                    path = safe_path(series.sources_root, item["source"])
                    if type(item["page"]) is not int or item["page"] < 1 or path.suffix.lower() not in {
                        ".txt", ".md", ".pdf"
                    }:
                        raise LessonError(f"Invalid teaching reference for {episode}/{sid}.")
                    if path not in files:
                        if path.suffix.lower() == ".pdf":
                            with open_pdf(path) as book:
                                count = book.page_count
                        else:
                            count = len(_document(path))
                        files[path] = sha256_file(path), count
                    sha, count = files[path]
                    if item["page"] > count:
                        raise LessonError(f"Source page missing for {episode}/{sid}.")
                    evidence[episode][sid] = dict(role=item["role"], source=item["source"], page=item["page"],
                                                  checksum=sha)
            row.update(source=name, checksum=digest, requires=requires, lessons=evidence)
        dependencies.prepare()
        return rows
    except CycleError as exc:
        raise LessonError("Syllabus prerequisites form a cycle.") from exc
    except LessonError:
        raise
    except (OSError, KeyError, TypeError, AttributeError, ValueError, RuntimeError) as exc:
        raise LessonError("Check the syllabus map, episode IDs and local evidence files.") from exc


def objectives(rows: list[Row], episode: str) -> list[Row]:
    return [{**{k: v for k, v in row.items() if k != "lessons"}, "slides": deepcopy(row["lessons"][episode])}
            for row in rows if episode in row["lessons"]]


def attach(series: Series, episode: str, data: Row) -> None:
    targets = objectives(curriculum(series), episode)
    if not targets:
        return
    slides = {s["id"]: s for s in data["slides"]}
    for target in targets:
        for sid, evidence in target["slides"].items():
            if sid not in slides:
                raise LessonError(f"Objective {target['id']} references missing slide {sid}.")
            slide = slides[sid]
            if evidence["role"] == "practice" and "question_ref" not in slide:
                raise LessonError(f"Practice slide {sid} needs a question reference.")
            slide.setdefault("objective_refs", []).append(target["id"])
            if "question_ref" in slide:
                evidence["question_ref"] = slide["question_ref"]
    template = safe_path(series.subject_dir, f"templates/{episode}.json")
    data.setdefault("meta", {}).update(syllabus=targets, learning_objectives=[r["objective"] for r in targets],
                                       template_sha256=sha256_file(template))


def current(series: Series, episode: str, lesson: Lesson, rows: list[Row]) -> bool:
    expected = objectives(rows, episode)
    recorded = (lesson.data.get("meta") or {}).get("syllabus")
    if not expected:
        return not recorded
    if all(bool(r.get("discovered_from_sources")) for r in expected):
        return True
    template = safe_path(series.subject_dir, f"templates/{episode}.json")
    if not template.is_file() or sha256_file(template) != lesson.data.get("meta", {}).get("template_sha256"):
        return False
    # Question references are derived from the lesson, never supplied by the syllabus map.
    slides = {s.get("id"): s for s in lesson.slides}
    for target in expected:
        for sid, evidence in target["slides"].items():
            if sid not in slides or target["id"] not in slides[sid].get("objective_refs", []):
                return False
            if "question_ref" in slides[sid]:
                evidence["question_ref"] = slides[sid]["question_ref"]
    return sha256_json(expected) == sha256_json(recorded)


def coverage(series: Series, states: dict[str, EpisodeState]) -> list[Row]:
    rows = curriculum(series)
    stages: dict[str, int] = {}
    for episode in {ep for row in rows for ep in row["lessons"]}:
        stages[episode] = 1
        state = states.get(episode)
        if state and state.imported:
            continue
        try:
            lesson = Lesson.load(series.lesson_path(episode))
            if (lesson.data.get("meta") or {}).get("status") == "draft" or not current(series, episode, lesson, rows):
                continue
            stages[episode] = 2
            if state and state.data["hashes"].get("lesson") == lesson.sha256():
                if state.at_least("approved"):
                    stages[episode] = 5 if state.state == "uploaded" else 4
                elif state.at_least("reviewed"):
                    stages[episode] = 3
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            continue
    fields = ("id", "topic", "subtopic", "objective", "weight", "unit_weight", "subject_weight", "requires",
              "line", "source")
    return [{**{k: row[k] for k in fields if k in row},
             "episodes": {ep: STAGES[stages[ep]] for ep in row["lessons"]},
             "stage": STAGES[max((stages[ep] for ep in row["lessons"]), default=0)]} for row in rows]
