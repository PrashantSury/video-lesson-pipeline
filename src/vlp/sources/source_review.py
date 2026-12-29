"""Read-only evidence audit. No inference, document extraction or signing in the UI."""
from __future__ import annotations

import os
from collections import Counter
from pathlib import Path
from typing import Any

from vlp.figures import figures
from vlp.lessons.lesson import Lesson, Speech
from vlp.lessons.teaching_styles import resolve_teaching_style
from vlp.qa.educational_qa import check_lesson_structure_and_explanations, check_numeric_consistency
from vlp.sources import answer_keys
from vlp.sources.pdf_lines import normalize
from vlp.util import read_json, sha256_file, sha256_json

Row = dict[str, Any]


def mode() -> str:
    value = os.getenv("VLP_SOURCE_REVIEW", "shadow")
    if value not in ("off", "shadow", "enforce"):
        raise ValueError("VLP_SOURCE_REVIEW must be off, shadow or enforce")
    return value


def mapping(lesson: Lesson, slide: Row) -> Row:
    refs = (lesson.data.get("meta") or {}).get("review_sources")
    ref = refs.get(slide.get("id")) if isinstance(refs, dict) else None
    if isinstance(ref, dict):
        return ref
    prov = slide.get("provenance")
    ref = prov.get("supporting_passage") if isinstance(prov, dict) else None
    return ref if isinstance(ref, dict) else {}


def inputs(lesson: Lesson, root: Path) -> dict[Path, str]:
    files: dict[Path, str] = {}
    for slide in lesson.slides:
        ref = mapping(lesson, slide)
        paths: list[Path] = []
        try:
            if slide.get("question_ref"):
                key = answer_keys.key_path(root, slide["question_ref"]["key"])
                paths.append(figures.safe_path(root, key.relative_to(root).as_posix()))
            if ref:
                paths.append(document(root, ref))
        except (KeyError, OSError, TypeError, ValueError, LookupError, AttributeError):
            pass
        for path in paths:
            if path not in files:
                try:
                    files[path] = sha256_file(path) if path.is_file() else ""
                    if files[path] and path.suffix == ".json":
                        key_ref = slide["question_ref"]["key"]
                        if answer_keys.load_key(root, key_ref) is None:
                            files[path] += ":unreleased"
                except (OSError, ValueError, LookupError, AttributeError, TypeError):
                    files[path] = ""
    return files


def document(root: Path, ref: Row) -> Path:
    path = Path(ref["file_path"])
    if path.is_absolute():
        path = path.relative_to(root)
    return figures.source_path(root, path.as_posix(), "pdf" if path.suffix.lower() == ".pdf" else "text")


def fingerprint(files: dict[Path, str], root: Path) -> str:
    return sha256_json({p.relative_to(root).as_posix(): digest for p, digest in files.items()})


def file_stamp(path: Path) -> list[int]:
    """A cheap stale indicator for views. State transitions still compare content digests."""
    try:
        stat = path.stat()
        return [stat.st_size, stat.st_mtime_ns]
    except OSError:
        return []


def page_text(path: Path, page: int) -> str:
    if path.suffix.lower() != ".pdf":
        return path.read_text(encoding="utf-8").split("\f")[page - 1]
    import pymupdf

    with pymupdf.open(path) as doc:
        return str(doc[page - 1].get_text())


def claims(lesson: Lesson, slide: Row) -> dict[str, str]:
    result: dict[str, str] = {}

    def collect(field: str, value: Any) -> None:
        if isinstance(value, str) and value.strip():
            result[field] = normalize(value)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                collect(f"{field}.{i}", item)
        elif isinstance(value, dict):
            for k, item in value.items():
                if k not in ("cue", "kind", "id", "style"):
                    collect(f"{field}.{k}", item)

    for field in ("heading", "title", "body", "points", "rows", "steps", "q", "q2", "options",
                  "source_passage", "source_excerpt", "why", "why_steps", "why_right", "why_wrong", "answer_text",
                  "method", "explanation",
                  "reveal_body", "tip", "subtitle", "formula", "example", "summary", "next"):
        collect(field, slide.get(field))
    for i, segment in enumerate(lesson.items(slide)):
        if isinstance(segment, Speech):
            collect(f"say.{i}", segment.text)
    return result


def audit(lesson: Lesson, root: Path, cache: Path | None = None) -> Row:
    files = inputs(lesson, root)
    pages: dict[tuple[Path, int], str] = {}
    findings: list[Row] = []
    records: list[Row] = []
    meta = lesson.data.get("meta") or {}
    order: tuple[str, ...] = ()
    if meta.get("teaching_style"):
        try:
            subject = str(meta.get("subject") or "").strip().casefold()
            style, _ = resolve_teaching_style(str(meta["teaching_style"]), subject=subject, language=lesson.language)
            order = style.stage_order
            stages = {s.get("stage") for s in lesson.slides}
            if meta.get("lesson_mode") == "syllabus_concept":
                if not meta.get("syllabus_objective_id") or meta.get("unsupported_concept"):
                    findings.append({"message": "Confirm the supported syllabus objective"})
                for stage, required in (("concept", True), ("examples", True), ("practice", style.include_practice),
                                        ("revision", style.include_revision)):
                    if required and stage not in stages:
                        findings.append({"message": f"Missing {stage} stage for {style.label}"})
                if subject and subject not in style.compatible_subjects:
                    findings.append({"message": f"Confirm {style.label} is suitable for {subject}"})
        except ValueError:
            findings.append({"message": "Unknown teaching style"})
    if meta.get("stale_bank_items") or meta.get("render_blocked"):
        findings.append({"message": "Resolve stale or blocked teaching material before generation"})
    last = -1
    for f in check_lesson_structure_and_explanations(lesson.data):
        if f.severity != "info":
            findings.append({"message": f.message})
    for n in check_numeric_consistency(lesson.data):
        findings.append({"slide": n.slide_id, "message": n.message})
    attempts = 0
    for i, slide in enumerate(lesson.slides, 1):
        sid = str(slide.get("id") or i)
        stage = str(slide.get("stage") or "")
        if stage in order:
            rank = order.index(stage)
            if rank < last:
                findings.append({"slide": sid, "message": "Stage order differs from teaching style"})
            last = rank
        if slide.get("kind") in ("mcq", "practice"):
            if answer_keys.check_slide(root, slide).status != "match":
                findings.append({"slide": sid, "message": "No matching official answer"})
            if not (slide.get("why") or slide.get("why_steps")):
                findings.append({"slide": sid, "message": "Explain the correct answer"})
        ref = mapping(lesson, slide)
        fields = claims(lesson, slide)
        record: Row = {"slide": sid, "fields": list(fields), "matched": []}
        if slide.get("provenance") and isinstance(slide["provenance"], dict):
            repair = slide["provenance"].get("automatic_excerpt")
            if repair:
                record["correction"] = {"field": "source_excerpt", "before": "", "after": repair}
        records.append(record)
        if not fields or slide.get("figure"):
            findings.append({"slide": sid, "message": "Check non-text material manually"})
        if not ref:
            findings.append({"slide": sid, "message": "Map a verified source page"})
            continue
        try:
            path = document(root, ref)
            page = ref["pdf_page"]
            if (type(page) is not int or page < 1 or ref.get("last_pdf_page", page) != page
                    or not files.get(path) or files[path] != ref.get("checksum")):
                raise ValueError
            if (path, page) not in pages:
                pages[path, page] = page_text(path, page)
            text = pages[path, page]
            if not text.strip():
                raise ValueError
        except (OSError, KeyError, TypeError, ValueError, IndexError, RuntimeError, ImportError):
            findings.append({"slide": sid, "message": "Missing, unreadable or changed source. Remap page."})
            continue
        location = f"{path.name} p. {page}"
        record.update(source=location, checksum=files[path])
        lines = [normalize(line) for line in text.splitlines()]
        counts = Counter(lines)
        positions = {line: pos for pos, line in enumerate(lines) if counts[line] == 1}
        matched = [k for k, v in fields.items() if v in positions]
        record["matched"] = matched
        record["lines"] = {k: positions[fields[k]] + 1 for k in matched}
        missing = [k for k in fields if k not in matched]
        if missing:
            findings.append({"slide": sid, "source": location, "message": "Check against source: " + ", ".join(missing)})
        question = [k for k in fields if k == "q" or k.startswith("options.")]
        if question and all(k in matched for k in question):
            seq = [positions[fields[k]] for k in question]
            if seq != list(range(seq[0], seq[0] + len(seq))):
                findings.append({"slide": sid, "message": "Check printed question and option order", "source": location})
        if cache and os.getenv("VLP_REVIEW_OLLAMA") == "1":
            from vlp.ai.ai_enhancer import review_against_page

            if attempts >= 12:
                findings.append({"slide": sid, "message": "Local review budget reached"})
                continue
            result, used = review_against_page(fields, text, cache, min(3, 12-attempts))
            attempts += used
            record["local_review"] = result["status"]
            if result["status"] != "consistent":
                findings.append({"slide": sid, "source": location, **result})
    if not records:
        findings.append({"message": "No slides to verify"})
    return {"version": 1, "lesson": sha256_json(lesson.data), "sources": fingerprint(files, root),
            "stamps": {p.relative_to(root).as_posix(): file_stamp(p) for p in files},
            "mode": mode(), "records": records, "findings": findings, "model_calls": attempts,
            "decision": "review" if findings else "checks_passed"}


def editor_summary(out: Path, lesson_path: Path, root: Path | None = None) -> Row | None:
    path = out / "source-review.json"
    if mode() == "off" or not path.is_file():
        return None
    try:
        report = read_json(path)
        if report["lesson"] != sha256_json(read_json(lesson_path)):
            return {"decision": "stale", "findings": []}
        if report.get("mode") != mode() or report.get("version") != 1:
            return {"decision": "stale", "findings": []}
        if root is not None:
            for name, stamp in report["stamps"].items():
                if file_stamp(figures.safe_path(root, name)) != stamp:
                    return {"decision": "stale", "findings": []}
        if not isinstance(report["findings"], list) or not isinstance(report["decision"], str):
            raise ValueError
        return {key: report[key] for key in ("decision", "mode", "findings")}
    except (KeyError, OSError, ValueError, TypeError, AttributeError, RuntimeError):
        return {"decision": "stale", "findings": []}


def recover_evidence(root: Path, question: Row, passage: str) -> str | None:
    """Recover a missing generated excerpt only from a verified, unique, direct location answer."""
    from vlp.sources.passage_evidence import directive_for_quote, select_direct_quote

    if any(question.get(k) for k in ("evidence", "evidence_quote", "source_excerpt", "evidence_sentences")):
        return None
    if not question.get("supporting_passage_source") or not question.get("question_ref"):
        return None
    try:
        if answer_keys.check_slide(root, question).status != "match":
            return None
        candidate = {**question, "supporting_passage": passage}
        quote = select_direct_quote(candidate)
        directive = directive_for_quote(root, "review", {**candidate, "evidence_quote": quote})
        path = figures.source_path(root, directive["source"])
        page = page_text(path, directive["page"])
        if normalize(page).count(normalize(passage)) != 1:
            return None
        matches = [normalize(line) for line in page.splitlines() if quote in normalize(line)]
        if len(matches) == 1 and matches[0] in normalize(passage) and len(matches[0]) <= 180:
            return matches[0]
    except (OSError, KeyError, TypeError, ValueError, LookupError, RuntimeError, ImportError):
        return None
    return None
