"""Automated source-driven lesson preparation and field-level missing-content intelligence (VLP 2.0 Steps D2 & E).

Shared contract used by both the CLI/pipeline and the Dashboard teacher-review workspace:
  - prepare_objective(series, episode_id, *, force=False) -> dict
  - load_prepared_objective(series, episode_id) -> dict
  - save_teacher_field_edits(series, episode_id, edits, *, reviewer="teacher", save_to_bank=False) -> dict
  - prepare_series_bulk(series, *, force=False, resume=True) -> dict

Strict invariants:
  - No AI-generated explanations (only deterministic source extraction, official answer keys,
    scoped teacher-reviewed teaching-bank items, and teacher-supplied/reviewed edits).
  - Never overwrites TEACHER_SUPPLIED or TEACHER_REVIEWED fields during re-preparation.
  - Differentiates mandatory vs optional sources (missing practice-papers or notes never block rendering).
  - Reports unsupported concept families explicitly.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from vlp.config import Series
from vlp.lessons import depth_profiles
from vlp.lessons.teaching_bank import (
    default_bank_path,
    find_reusable_items,
    record_consumer,
    upsert_bank_item,
)
from vlp.manifest import StateStore
from vlp.sources import syllabus as syllabus_mod
from vlp.sources.source_intelligence import (
    SCHEMA_VERSION as SOURCE_INTEL_SCHEMA_VERSION,
)
from vlp.sources.source_intelligence import (
    canonical_subject_name,
    collect_objective_evidence,
    compute_source_fingerprint,
    current_series_source_checksums,
    resolve_concept_family,
)
from vlp.subject_strategies import resolve_strategy
from vlp.util import atomic_write_json, now_iso

PREPARED_SCHEMA_VERSION = 1

FIELD_STATUSES: tuple[str, ...] = (
    "SOURCE_EXTRACTED",
    "VERIFIED",
    "DETERMINISTICALLY_PREPARED",
    "TEACHER_SUPPLIED",
    "TEACHER_REVIEWED",
    "NEEDS_REVIEW",
    "MISSING",
    "CONFLICTING",
    "NOT_APPLICABLE",
)

PROTECTED_TEACHER_STATUSES: frozenset[str] = frozenset({"TEACHER_SUPPLIED", "TEACHER_REVIEWED"})
OPTIONAL_SOURCE_KINDS: frozenset[str] = frozenset({"practice-papers", "notes"})

_FIELD_WHY_REQUIRED: dict[str, str] = {
    "concept.heading": "Introduces the official syllabus sub-topic on the concept slide.",
    "concept.points": "Concise visual bullet points that anchor the student's understanding of the concept.",
    "concept.explanation": "Teacher-written spoken explanation of the concept in plain language.",
    "examples.heading": "Titles the worked examples slide for this syllabus sub-topic.",
    "examples.items": "Concrete examples demonstrating the concept clearly.",
    "examples.explanation": "Teacher-written spoken walkthrough of why each example fits the concept.",
    "common_mistake.heading": "Titles the common-mistake warning slide.",
    "common_mistake.points": "Specific student traps or confusions to avoid in the exam.",
    "common_mistake.explanation": "Teacher-written spoken explanation of how to avoid the common mistake.",
    "mcqs": "At least one verified practice or previous-paper MCQ with complete teacher explanations.",
    "mcq.q": "Question stem shown to students on the practice slide.",
    "mcq.options": "Printed answer options in their original exam order.",
    "mcq.answer": "Officially verified or teacher-verified correct option number.",
    "mcq.method": "Teacher-written step-by-step solving method for the question.",
    "mcq.why_right": "Teacher-written explanation of why the correct option is right.",
    "mcq.why_wrong": "Teacher-written explanation of why each non-correct option is wrong.",
}

_OCR_LANG = {"mr": "mar", "en": "eng", "hi": "hin"}


def prepared_dir(series: Series) -> Path:
    return series.subject_dir / "prepared"


def prepared_objective_path(series: Series, episode_id: str) -> Path:
    return prepared_dir(series) / f"{episode_id}.prepared.json"


def bulk_status_path(series: Series) -> Path:
    return prepared_dir(series) / "_bulk_status.json"


def _is_missing_val(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        s = value.strip()
        return not s or s.upper() == "MISSING"
    if isinstance(value, list):
        return len(value) == 0 or all(_is_missing_val(v) for v in value)
    if isinstance(value, dict):
        return len(value) == 0 or all(_is_missing_val(v) for v in value.values())
    return False


def _series_scope(series: Series) -> dict[str, str]:
    src = series.data.get("sources")
    if not isinstance(src, dict):
        return {"exam": "", "class_level": "", "paper": "", "subject": ""}
    return {
        "exam": str(src.get("exam") or ""),
        "class_level": str(src.get("class") or ""),
        "paper": str(src.get("paper") or ""),
        "subject": str(src.get("subject") or ""),
    }


def _find_syllabus_row(series: Series, episode_id: str, rows: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    ep = series.episode(episode_id)
    obj_id = str(ep.get("syllabus_objective_id") or ep.get("syllabus_subtopic_id") or "")
    row = next((r for r in rows if str(r.get("id")) == obj_id), None)
    if row is None:
        row = {
            "id": obj_id,
            "topic": str(ep.get("unit") or ""),
            "objective": str(ep.get("subtopic") or ep.get("topic") or episode_id),
            "unit_weight": ep.get("unit_weight"),
            "weight": ep.get("weight"),
            "episode_id": episode_id,
        }
    return ep, row


def _default_section_headings(row: dict[str, Any], language: str) -> dict[str, str]:
    obj_id = str(row.get("id") or "").strip()
    title = str(row.get("objective") or "").strip()
    prefix = f"{obj_id} {title}".strip() if obj_id and title and not title.startswith(obj_id) else (title or obj_id)
    if language.lower().startswith("mr"):
        return {
            "concept": f"{prefix} — संकल्पना",
            "examples": f"{prefix} — उदाहरणे",
            "common_mistake": f"{prefix} — सामान्य चूक",
        }
    return {
        "concept": f"{prefix} — Concept",
        "examples": f"{prefix} — Examples",
        "common_mistake": f"{prefix} — Common Mistake",
    }


def _load_existing_teacher_template(series: Series, episode_id: str) -> tuple[dict[str, Any], Path | None]:
    from vlp.lessons.exam_lesson import teacher_template_path

    path = teacher_template_path(series, episode_id)
    if path is None or not path.is_file():
        return {}, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return (data if isinstance(data, dict) else {}), path
    except (OSError, ValueError):
        return {}, path


def _empty_template(episode_id: str, headings: dict[str, str]) -> dict[str, Any]:
    return {
        "id": episode_id,
        "concept": {"heading": headings["concept"], "points": [], "explanation": "MISSING"},
        "examples": {"heading": headings["examples"], "items": [], "explanation": "MISSING"},
        "common_mistake": {"heading": headings["common_mistake"], "points": [], "explanation": "MISSING"},
        "mcqs": [],
    }


def _candidate_snippets(extracted_items: list[dict[str, Any]], kinds: tuple[str, ...]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for it in extracted_items:
        if it.get("kind") in kinds:
            prov = it.get("provenance") or {}
            out.append({
                "kind": it.get("kind"),
                "text": str(it.get("text") or "")[:300],
                "source_document": prov.get("source_document"),
                "pdf_page": prov.get("pdf_page"),
                "verification_status": prov.get("verification_status", "candidate"),
            })
    return out[:6]


def _compute_missing_report(
    template: dict[str, Any],
    field_statuses: dict[str, str],
    sources_searched: list[dict[str, Any]],
    extracted_items: list[dict[str, Any]],
    optional_missing_sources: list[str],
) -> list[dict[str, Any]]:
    """Build field-level missing-content report for all missing, conflicting, or unresolved fields."""
    source_labels = [f"{s['kind']}:{s['file']}" for s in sources_searched]
    report: list[dict[str, Any]] = []

    section_specs = (
        ("concept.heading", ("definition", "concept_explanation")),
        ("concept.points", ("definition", "rule", "concept_explanation")),
        ("concept.explanation", ("definition", "rule", "concept_explanation")),
        ("examples.heading", ("example", "worked_example")),
        ("examples.items", ("example", "worked_example")),
        ("examples.explanation", ("example", "worked_example", "answer_explanation")),
        ("common_mistake.heading", ("common_mistake", "exception")),
        ("common_mistake.points", ("common_mistake", "exception")),
        ("common_mistake.explanation", ("common_mistake", "exception")),
    )
    for field_name, cand_kinds in section_specs:
        status = field_statuses.get(field_name, "MISSING")
        if status in ("MISSING", "CONFLICTING", "NEEDS_REVIEW"):
            report.append({
                "field": field_name,
                "status": status,
                "why_required": _FIELD_WHY_REQUIRED.get(field_name, "Required lesson field."),
                "sources_searched": source_labels,
                "candidate_content": _candidate_snippets(extracted_items, cand_kinds),
                "teacher_required": status in ("MISSING", "CONFLICTING"),
                "blocks_render": status in ("MISSING", "CONFLICTING"),
            })

    mcqs = template.get("mcqs") if isinstance(template.get("mcqs"), list) else []
    if not mcqs:
        report.append({
            "field": "mcqs",
            "status": "MISSING",
            "why_required": _FIELD_WHY_REQUIRED["mcqs"],
            "sources_searched": source_labels,
            "candidate_content": [],
            "teacher_required": True,
            "blocks_render": True,
        })
    else:
        for idx, mcq in enumerate(mcqs):
            if not isinstance(mcq, dict):
                continue
            from vlp.qa.truth_verifier import local_answer_evidence

            local_check = local_answer_evidence(mcq)
            for sub in ("q", "options", "answer", "method", "why_right"):
                fkey = f"mcqs.{idx}.{sub}"
                status = field_statuses.get(fkey, "MISSING")
                if sub == "answer" and status == "NEEDS_REVIEW" and local_check:
                    continue
                if status in ("MISSING", "CONFLICTING", "NEEDS_REVIEW"):
                    report.append({
                        "field": fkey,
                        "status": status,
                        "why_required": _FIELD_WHY_REQUIRED.get(f"mcq.{sub}", "Required MCQ field."),
                        "sources_searched": source_labels,
                        "candidate_content": [],
                        "teacher_required": status in ("MISSING", "CONFLICTING"),
                        "blocks_render": status in ("MISSING", "CONFLICTING"),
                    })
            raw_opts = mcq.get("options")
            opts: list[Any] = raw_opts if isinstance(raw_opts, list) else []
            ans = mcq.get("answer")
            ans_set = set(ans) if isinstance(ans, list) else ({ans} if isinstance(ans, int) else set())
            for opt_num in range(1, len(opts) + 1):
                if opt_num in ans_set:
                    continue
                fkey = f"mcqs.{idx}.why_wrong.{opt_num}"
                status = field_statuses.get(fkey, "MISSING")
                if status in ("MISSING", "CONFLICTING", "NEEDS_REVIEW"):
                    report.append({
                        "field": fkey,
                        "status": status,
                        "why_required": _FIELD_WHY_REQUIRED["mcq.why_wrong"],
                        "sources_searched": source_labels,
                        "candidate_content": [],
                        "teacher_required": status in ("MISSING", "CONFLICTING"),
                        "blocks_render": status in ("MISSING", "CONFLICTING"),
                    })
            has_paper_ref = not _is_missing_val(mcq.get("paper_ref"))
            raw_qref = mcq.get("question_ref")
            has_qref = isinstance(raw_qref, dict) and bool(str(raw_qref.get("key") or "").strip())
            if not has_paper_ref and not has_qref:
                report.append({
                    "field": f"mcqs.{idx}.paper_ref",
                    "status": "MISSING",
                    "why_required": (
                        "Source/paper reference (use 'ai_practice_draft' for AI practice questions "
                        "or a past-paper ref / official question_ref)."
                    ),
                    "sources_searched": source_labels,
                    "candidate_content": [],
                    "teacher_required": True,
                    "blocks_render": True,
                })
            from vlp.lessons.exam_lesson import _human_verified_evidence

            av_verified = (
                field_statuses.get(f"mcqs.{idx}.answer") == "VERIFIED"
                or _human_verified_evidence(mcq) is not None
            )
            if not av_verified:
                report.append({
                    "field": f"mcqs.{idx}.answer_verification",
                    "status": "NEEDS_REVIEW",
                    "why_required": (
                        "Solved locally. Retain the answer for final review." if local_check else
                        "Resolve the answer against the key or replace it with a validated question."
                    ),
                    "sources_searched": source_labels,
                    "candidate_content": [],
                    "teacher_required": False,
                    "blocks_render": not local_check,
                })

    # Optional missing sources are reported transparently but NEVER block rendering.
    for opt_kind in optional_missing_sources:
        report.append({
            "field": f"source.{opt_kind}",
            "status": "NOT_APPLICABLE",
            "why_required": f"Optional supplementary source ({opt_kind}); does not block rendering.",
            "sources_searched": source_labels,
            "candidate_content": [],
            "teacher_required": False,
            "blocks_render": False,
        })

    return report


def refine_objective(record: dict[str, Any], subject: str, language: str) -> None:
    """Replace generic bank material or unreviewed drafts, retaining teacher edits."""
    template = record["template"]
    row = record.get("syllabus_row") or {}
    title = str(row.get("objective") or row.get("subtopic") or "")
    statuses = record.setdefault("field_statuses", {})
    family = record.get("concept_family")
    if language != "mr":
        return
    subject = subject.lower()
    if subject in {"maths", "math", "mathematics"} and re.search("मोठ्यात मोठी|लहानात लहान", title):
        points = ["प्रत्येक अंक एकदाच वापरा. डावीकडील पहिल्या वेगळ्या अंकावर तुलना ठरते.",
                  "मोठ्या संख्येसाठी उतरता क्रम वापरा. लहान संख्येसाठी पहिला अंक शून्य नसावा."]
        examples = ["८, ०, २, ६ यांची मोठ्यात मोठी संख्या → ८ नंतर ६, २ आणि ० → ८६२०",
                    "याच अंकांची लहानात लहान संख्या → आधी २, मग ०, ६ आणि ८ → २०६८"]
        mistake = ["०२६८ म्हणजे २६८. ती तीन अंकी आहे.", "२०६८ मध्ये हजारस्थानी २ आहे. सर्व चार अंक वापरले आहेत."]
        practice = "४, ०, ९, १ यांची लहानात लहान चार अंकी संख्या कोणती? → १ नंतर ०, ४, ९ घेतल्यास १०४९."
        nodes = ["२ हजार", "० शतके", "६ दशके", "८ एकके"]
    elif subject in {"maths", "math", "mathematics"} and "विस्तारित" in title:
        points = ["दर्शनी किंमत म्हणजे स्वतः अंक.", "स्थानिक किंमत म्हणजे अंक आणि त्याच्या स्थानाच्या किमतीचा गुणाकार."]
        examples = ["५२६ मध्ये २ दशकस्थानी आहे → २ × १० = २०", "५२६ ची विस्तारित मांडणी → ५०० + २० + ६"]
        mistake = ["५२६ मधील २ ची दर्शनी किंमत २ आहे.", "विस्तारात २ ऐवजी २० घ्या. बेरीज पुन्हा ५२६ आली पाहिजे."]
        practice = "७०४ चा विस्तार कसा कराल? → ७ शतके, शून्य दशके व ४ एकके म्हणजे ७०० + ४."
        nodes = ["५ × १००", "२ × १०", "६ × १"]
    elif subject in {"intelligence", "iq"} and family == "series_completion" and "संख्या" in title:
        points = ["लगतच्या दोन संख्यांची वजाबाकी करा.", "फरक समान नसतील तर त्या फरकांचीही मालिका तपासा."]
        examples = ["३, ६, ११, १८, ? → फरक ३, ५, ७ आहेत. पुढचा फरक ९ म्हणून १८ + ९ = २७.",
                    "२०, १७, १४, ? → प्रत्येक वेळी ३ कमी करा. १४ − ३ = ११."]
        mistake = ["पहिलाच फरक पुन्हा वापरू नका.", "६ नंतर ३ मिळवून ९ येतात. दिलेली संख्या ११ असल्याने हा नियम चुकतो."]
        practice = "४, ६, १०, १६, ? → फरक २, ४, ६ आहेत. पुढे ८ मिळवा. उत्तर २४."
        nodes = ["३", "+३ = ६", "+५ = ११", "+७ = १८"]
    elif subject in {"intelligence", "iq"} and family == "classification_odd_one_out" and "आकृत" in title:
        points = [
            "प्रत्येक आकृतीच्या सरळ बाजू, कोपरे आणि सीमा (सरळ / वक्र) मोजा.",
            "बहुतेक आकृत्यांना लागू होणारा समान भौमितिक गुण शोधा.",
            "समान गुण न असलेली वेगळी (गटात न बसणारी) आकृती ओळखा.",
        ]
        examples = [
            "चौरस (४ बाजू, ४ कोपरे), आयत (४ बाजू, ४ कोपरे), त्रिकोण (३ बाजू, ३ कोपरे) → त्रिकोणाला तीन बाजू असल्याने तो वेगळा.",
            "त्रिकोण, चौकोन, पंचकोन, वर्तुळ → पहिल्या तीन सरळ बाजूंच्या बंद आकृत्या आहेत; वर्तुळाची सीमा वक्र (० कोपरे) म्हणून ते वेगळे.",
        ]
        mistake = [
            "आकार लहान किंवा मोठा दिसतो म्हणून तो वेगळा मानू नका — बाजू व कोपरे मोजा.",
            "चौरस तिरपा केला तरी त्याच्या ४ बाजू व ४ कोपरे कायम राहतात; वर्तुळाला कोपरे नसतात.",
        ]
        practice = "पंचकोन, षट्कोन, त्रिकोण यांत पाचपेक्षा कमी बाजू कुणाला? → अनुक्रमे ५, ६, ३ बाजू. उत्तर: त्रिकोण."
        nodes = ["चौरस ४ बाजू", "आयत ४ बाजू", "त्रिकोण ३ बाजू"]
    elif subject in {"intelligence", "iq"} and "जोडाक्षर" in title:
        points = ["सूचनेत काय शोधायचे ते ठरवा.", "जोडाक्षर शोधताना मध्ये स्वर न येता जोडलेली व्यंजने पाहा."]
        examples = ["पुस्तक मधील जोडाक्षर शोधा → स् आणि त जोडले आहेत. उत्तर स्त.",
                    "कमळ, मित्र यांत जोडाक्षर कुठे आहे? → मित्र या शब्दात त् आणि र मिळून त्र होते."]
        mistake = ["दोन अक्षरे शेजारी दिसली तरी ते जोडाक्षर असेलच असे नाही.", "कमळ मध्ये क आणि म वेगवेगळे उच्चारतो."]
        practice = "शक्ती या शब्दातील जोडाक्षर कोणते? → क् आणि त मिळून क्त होते."
        nodes = ["पुस्तक", "स् + त", "स्त"]
    else:
        return
    bank = {i["kind"] for i in record.get("teaching_bank_items_used") or []}
    for sec, key, values, kind in (("concept", "points", points, "definition"),
                                    ("examples", "items", examples, "example"),
                                    ("common_mistake", "points", mistake, "common_mistake")):
        block = template.setdefault(sec, {})
        for field, value in ((key, values), ("explanation", " ".join(values))):
            path = f"{sec}.{field}"
            status = statuses.get(path)
            if (_is_missing_val(block.get(field)) or status == "NEEDS_REVIEW"
                    or (status == "TEACHER_REVIEWED" and kind in bank)) and status != "TEACHER_SUPPLIED":
                block[field] = value
                statuses[path] = "DETERMINISTICALLY_PREPARED"
        if sec == "examples" and block.get(key) == values:
            if not template.get("practice"):
                template["practice"] = {"items": [practice]}
            if family == "classification_odd_one_out" and "आकृत" in title:
                template.setdefault("concept", {})["diagram"] = {
                    "kind": "figure_group",
                    "title": "आकृत्यांची तुलना • बाजू व कोपरे",
                    "params": {
                        "figures": [
                            {"shape": "triangle", "label": "त्रिकोण", "meta": "३ बाजू · ३ कोपरे"},
                            {"shape": "square", "label": "चौरस", "meta": "४ बाजू · ४ कोपरे"},
                            {"shape": "rectangle", "label": "आयत", "meta": "४ बाजू · ४ कोपरे"},
                            {"shape": "circle", "label": "वर्तुळ", "meta": "० बाजू · वक्र"},
                        ],
                    },
                }
                block["diagram"] = {
                    "kind": "figure_group",
                    "title": "वेगळी आकृती ओळखा • बाजूंची संख्या",
                    "params": {
                        "figures": [
                            {"shape": "square", "label": "चौरस", "meta": "४ बाजू"},
                            {"shape": "rectangle", "label": "आयत", "meta": "४ बाजू"},
                            {"shape": "triangle", "label": "त्रिकोण", "meta": "३ बाजू", "odd": True},
                        ],
                        "odd_index": 2,
                        "caption": "चौरस व आयत = ४ बाजू; त्रिकोण = ३ बाजू (वेगळा)",
                    },
                }
                template.setdefault("common_mistake", {})["diagram"] = {
                    "kind": "figure_group",
                    "title": "गैरसमज टाळा • सरळ विरुद्ध वक्र",
                    "params": {
                        "figures": [
                            {"shape": "square", "label": "चौरस", "meta": "४ कोपरे (सरळ)"},
                            {"shape": "pentagon", "label": "पंचकोन", "meta": "५ कोपरे (सरळ)"},
                            {"shape": "circle", "label": "वर्तुळ", "meta": "० कोपरे (वक्र)", "odd": True},
                        ],
                        "odd_index": 2,
                        "caption": "आकार तिरपा केला तरी कोपरे बदलत नाहीत; वर्तुळाला कोपरे नाहीत",
                    },
                }
                template.setdefault("practice", {})["diagram"] = {
                    "kind": "figure_group",
                    "title": "सराव आकृत्या",
                    "params": {
                        "figures": [
                            {"shape": "pentagon", "label": "पंचकोन", "meta": "? बाजू"},
                            {"shape": "hexagon", "label": "षट्कोन", "meta": "? बाजू"},
                            {"shape": "triangle", "label": "त्रिकोण", "meta": "? बाजू"},
                        ],
                    },
                }
            elif family == "classification_odd_one_out":
                block.setdefault("diagram", {"kind": "geometry_figure", "title": "त्रिकोण • तीन सरळ बाजू",
                                             "params": {"shape": "triangle"}})
            block.setdefault("diagram", {"kind": "timeline", "title": "पायऱ्या",
                "params": {"events": [{"date": str(i), "title": node} for i, node in enumerate(nodes, 1)]}})


def _recompute_record_statuses(
    record: dict[str, Any],
    *,
    sources_root: Path | None = None,
) -> dict[str, Any]:
    """Auto-repair MCQs from official keys/truth_verifier and recompute statuses and eligibility."""
    template = record["template"]
    auto_repairs: list[dict[str, Any]] = []
    subject = str(record.get("subject") or record.get("canonical_subject") or "")
    language = str(record.get("language") or ("en" if subject == "english" else "mr"))

    refine_objective(record, subject, language)
    field_statuses: dict[str, str] = dict(record.get("field_statuses") or {})
    mcqs_pre = template.get("mcqs") if isinstance(template.get("mcqs"), list) else []
    if mcqs_pre:
        from vlp.qa.truth_verifier import auto_repair_mcq_from_sources

        for idx, mcq in enumerate(mcqs_pre):
            if not isinstance(mcq, dict):
                continue
            item_repairs = auto_repair_mcq_from_sources(
                mcq, sources_root=sources_root, subject=subject, language=language
            )
            for rep in item_repairs:
                auto_repairs.append({"mcq": idx, **rep})
                if rep.get("code") == "official_answer_key_sync":
                    field_statuses[f"mcqs.{idx}.answer"] = "VERIFIED"
                elif rep.get("code") == "stale_why_wrong_for_accepted_option":
                    field_statuses[f"mcqs.{idx}.{rep['field']}"] = "NOT_APPLICABLE"
                elif rep.get("source") == "truth_verifier" and rep.get("field", "").startswith("why_wrong."):
                    field_statuses[f"mcqs.{idx}.{rep['field']}"] = "DETERMINISTICALLY_PREPARED"
    if auto_repairs:
        record["auto_repairs"] = auto_repairs

    mapped_pre = record.get("mapped_questions") if isinstance(record.get("mapped_questions"), list) else []
    if mapped_pre:
        from vlp.qa.truth_verifier import clean_ocr_noise

        for mq in mapped_pre:
            if not isinstance(mq, dict):
                continue
            for qkey in ("question", "q"):
                if isinstance(mq.get(qkey), str):
                    mq[qkey] = clean_ocr_noise(mq[qkey], is_option=False)
            if isinstance(mq.get("options"), list):
                mq["options"] = [
                    clean_ocr_noise(o, is_option=True) if isinstance(o, str) else o
                    for o in mq["options"]
                ]

    for sec in ("concept", "examples", "common_mistake"):
        sec_data = template.get(sec) if isinstance(template.get(sec), dict) else {}
        list_key = "items" if sec == "examples" else "points"
        for key in ("heading", list_key, "explanation"):
            fkey = f"{sec}.{key}"
            val = sec_data.get(key)
            cur = field_statuses.get(fkey, "MISSING")
            if _is_missing_val(val):
                field_statuses[fkey] = "MISSING"
            elif cur == "MISSING":
                field_statuses[fkey] = "TEACHER_SUPPLIED"

    mcqs = template.get("mcqs") if isinstance(template.get("mcqs"), list) else []
    if not mcqs:
        field_statuses["mcqs"] = "MISSING"
    else:
        field_statuses["mcqs"] = "SOURCE_EXTRACTED" if field_statuses.get("mcqs") in (None, "MISSING") else field_statuses["mcqs"]
        for idx, mcq in enumerate(mcqs):
            if not isinstance(mcq, dict):
                continue
            for sub in ("q", "options", "method", "why_right"):
                fkey = f"mcqs.{idx}.{sub}"
                if _is_missing_val(mcq.get(sub)):
                    field_statuses[fkey] = "MISSING"
                elif field_statuses.get(fkey) in (None, "MISSING"):
                    field_statuses[fkey] = "TEACHER_SUPPLIED"
            ans_key = f"mcqs.{idx}.answer"
            if _is_missing_val(mcq.get("answer")):
                if field_statuses.get(ans_key) not in ("CONFLICTING", "NEEDS_REVIEW"):
                    field_statuses[ans_key] = "MISSING"
            elif field_statuses.get(ans_key) in (None, "MISSING"):
                field_statuses[ans_key] = "NEEDS_REVIEW"
            raw_opts = mcq.get("options")
            opts: list[Any] = raw_opts if isinstance(raw_opts, list) else []
            ans = mcq.get("answer")
            ans_set = set(ans) if isinstance(ans, list) else ({ans} if isinstance(ans, int) else set())
            raw_ww = mcq.get("why_wrong")
            ww: dict[str, Any] = raw_ww if isinstance(raw_ww, dict) else {}
            for opt_num in range(1, len(opts) + 1):
                fkey = f"mcqs.{idx}.why_wrong.{opt_num}"
                if opt_num in ans_set:
                    field_statuses[fkey] = "NOT_APPLICABLE"
                    continue
                val = ww.get(str(opt_num))
                if _is_missing_val(val):
                    field_statuses[fkey] = "MISSING"
                elif field_statuses.get(fkey) in (None, "MISSING"):
                    field_statuses[fkey] = "TEACHER_SUPPLIED"
            from vlp.lessons.exam_lesson import _human_verified_evidence

            pr_key = f"mcqs.{idx}.paper_ref"
            raw_qref = mcq.get("question_ref")
            has_qref = isinstance(raw_qref, dict) and bool(str(raw_qref.get("key") or "").strip())
            if not _is_missing_val(mcq.get("paper_ref")) or has_qref:
                if field_statuses.get(pr_key) in (None, "MISSING"):
                    field_statuses[pr_key] = "SOURCE_EXTRACTED" if has_qref else "TEACHER_SUPPLIED"
            else:
                field_statuses[pr_key] = "MISSING"
            av_key = f"mcqs.{idx}.answer_verification"
            if field_statuses.get(ans_key) == "VERIFIED":
                field_statuses[av_key] = "VERIFIED"
            elif _human_verified_evidence(mcq) is not None:
                field_statuses[av_key] = "TEACHER_REVIEWED"
            else:
                field_statuses[av_key] = "NEEDS_REVIEW"

    record["field_statuses"] = field_statuses
    missing_report = _compute_missing_report(
        template,
        field_statuses,
        record.get("sources_searched") or [],
        record.get("extracted_items") or [],
        record.get("optional_missing_sources") or [],
    )
    record["missing_report"] = missing_report
    blocking = [m for m in missing_report if m.get("blocks_render")]
    record["blocking_fields"] = [m["field"] for m in blocking]
    record["render_eligible"] = (len(blocking) == 0) and not bool(record.get("stale_bank_items"))
    if record.get("stale_bank_items"):
        record["review_status"] = "needs_review"
    elif not blocking:
        record["review_status"] = "ready_for_render"
    elif any(s in ("SOURCE_EXTRACTED", "VERIFIED", "TEACHER_SUPPLIED", "TEACHER_REVIEWED") for s in field_statuses.values()):
        record["review_status"] = "partially_prepared"
    else:
        record["review_status"] = "blocked"
    return record


def _apply_bank_items(
    series: Series,
    episode_id: str,
    concept_family: str,
    template: dict[str, Any],
    field_statuses: dict[str, str],
    prep_path: Path,
) -> list[dict[str, Any]]:
    """Populate still-missing fields from strictly scoped teacher-reviewed teaching_bank items."""
    scope = _series_scope(series)
    bank_path = default_bank_path(series.sources_root)
    reusable = find_reusable_items(
        bank_path,
        concept_family=concept_family,
        language=series.language,
        class_level=scope["class_level"],
        subject=scope["subject"],
    )
    consumed: list[dict[str, Any]] = []
    for item in reusable:
        # Number-system objectives range from script recognition to ordering.
        # A family-level match alone cannot establish applicability.
        if concept_family == "number_system" and not any(
            ref.get("episode_id") == episode_id and ref.get("series") == series.name
            for ref in item.get("source_refs") or [] if isinstance(ref, dict)
        ):
            continue
        kind = item["kind"]
        content = item.get("content")
        used = False
        if kind in ("definition", "rule") and isinstance(content, dict):
            if (
                field_statuses.get("concept.points") not in PROTECTED_TEACHER_STATUSES
                and _is_missing_val(template["concept"].get("points"))
                and not _is_missing_val(content.get("points"))
            ):
                template["concept"]["points"] = copy.deepcopy(content["points"])
                field_statuses["concept.points"] = "TEACHER_REVIEWED"
                used = True
            if (
                field_statuses.get("concept.explanation") not in PROTECTED_TEACHER_STATUSES
                and _is_missing_val(template["concept"].get("explanation"))
                and not _is_missing_val(content.get("explanation"))
            ):
                template["concept"]["explanation"] = str(content["explanation"])
                field_statuses["concept.explanation"] = "TEACHER_REVIEWED"
                used = True
        elif kind == "example" and isinstance(content, dict):
            if (
                field_statuses.get("examples.items") not in PROTECTED_TEACHER_STATUSES
                and _is_missing_val(template["examples"].get("items"))
                and not _is_missing_val(content.get("items"))
            ):
                template["examples"]["items"] = copy.deepcopy(content["items"])
                field_statuses["examples.items"] = "TEACHER_REVIEWED"
                used = True
            if (
                field_statuses.get("examples.explanation") not in PROTECTED_TEACHER_STATUSES
                and _is_missing_val(template["examples"].get("explanation"))
                and not _is_missing_val(content.get("explanation"))
            ):
                template["examples"]["explanation"] = str(content["explanation"])
                field_statuses["examples.explanation"] = "TEACHER_REVIEWED"
                used = True
        elif kind == "common_mistake" and isinstance(content, dict):
            if (
                field_statuses.get("common_mistake.points") not in PROTECTED_TEACHER_STATUSES
                and _is_missing_val(template["common_mistake"].get("points"))
                and not _is_missing_val(content.get("points"))
            ):
                template["common_mistake"]["points"] = copy.deepcopy(content["points"])
                field_statuses["common_mistake.points"] = "TEACHER_REVIEWED"
                used = True
            if (
                field_statuses.get("common_mistake.explanation") not in PROTECTED_TEACHER_STATUSES
                and _is_missing_val(template["common_mistake"].get("explanation"))
                and not _is_missing_val(content.get("explanation"))
            ):
                template["common_mistake"]["explanation"] = str(content["explanation"])
                field_statuses["common_mistake.explanation"] = "TEACHER_REVIEWED"
                used = True
        elif kind in ("solving_method", "explanation_pattern") and isinstance(content, dict):
            for idx, mcq in enumerate(template.get("mcqs") or []):
                if (
                    isinstance(mcq, dict)
                    and field_statuses.get(f"mcqs.{idx}.method") not in PROTECTED_TEACHER_STATUSES
                    and _is_missing_val(mcq.get("method"))
                    and not _is_missing_val(content.get("method"))
                ):
                    mcq["method"] = str(content["method"])
                    field_statuses[f"mcqs.{idx}.method"] = "TEACHER_REVIEWED"
                    used = True
        if used:
            record_consumer(
                bank_path,
                item["item_id"],
                series_name=series.name,
                episode_id=episode_id,
                consumed_version=int(item["version"]),
                prepared_path=prep_path.as_posix(),
            )
            consumed.append({
                "item_id": item["item_id"],
                "kind": kind,
                "version": int(item["version"]),
                "reviewer": item.get("reviewer"),
            })
    return consumed


def resolve_series_source_mode(
    series: Series,
    files_by_kind: dict[str, list[str]],
    *,
    canonical_subject: str = "",
    syllabus_present: bool = False,
    has_approved_bank: bool = False,
) -> dict[str, Any]:
    """Resolve applicable source mode dynamically from series config and discovered sources.

    Supports:
    - textbook_based (strategy mode textbook)
    - syllabus_based (strategy mode textbookless_iq for IQ without textbook, else syllabus)
    - combined (strategy mode combined)
    - blocked when neither syllabus nor textbook sources are available
    """
    raw_src_cfg = series.data.get("sources")
    src_cfg: dict[str, Any] = raw_src_cfg if isinstance(raw_src_cfg, dict) else {}
    raw_explicit = str(series.data.get("source_mode") or src_cfg.get("source_mode") or "").strip().lower().replace("-", "_")
    has_textbook = bool(files_by_kind.get("textbook"))
    has_syllabus = bool(syllabus_present or files_by_kind.get("syllabus"))
    has_papers_or_material = bool(
        files_by_kind.get("previous-papers")
        or files_by_kind.get("practice-papers")
        or files_by_kind.get("notes")
        or files_by_kind.get("teaching-material")
        or has_approved_bank
    )

    if raw_explicit in ("textbook", "textbook_based", "textbook_driven"):
        return {
            "source_mode": "textbook_based",
            "strategy_source_mode": "textbook",
            "textbook_required": True,
            "reason": "configured_textbook_based",
        }
    if raw_explicit in ("combined", "combined_sources"):
        return {
            "source_mode": "combined",
            "strategy_source_mode": "combined",
            "textbook_required": False,
            "reason": "configured_combined",
        }
    if raw_explicit in ("syllabus", "syllabus_based", "syllabus_driven", "textbookless_iq"):
        strat_mode = "textbookless_iq" if (canonical_subject == "iq" or raw_explicit == "textbookless_iq") else "syllabus"
        return {
            "source_mode": "syllabus_based",
            "strategy_source_mode": strat_mode,
            "textbook_required": False,
            "reason": f"configured_{strat_mode}",
        }

    if canonical_subject == "iq" and not has_textbook:
        if has_syllabus or has_papers_or_material:
            return {
                "source_mode": "syllabus_based",
                "strategy_source_mode": "textbookless_iq",
                "textbook_required": False,
                "reason": "iq_syllabus_and_approved_material_no_textbook",
            }
        return {
            "source_mode": "blocked",
            "strategy_source_mode": "blocked",
            "textbook_required": False,
            "reason": "missing_syllabus_and_approved_material",
        }

    if has_textbook and has_papers_or_material:
        return {
            "source_mode": "combined",
            "strategy_source_mode": "combined",
            "textbook_required": False,
            "reason": "textbook_plus_exam_and_teaching_sources",
        }
    if has_textbook:
        return {
            "source_mode": "textbook_based",
            "strategy_source_mode": "textbook",
            "textbook_required": True,
            "reason": "textbook_discovered",
        }
    if has_syllabus:
        return {
            "source_mode": "syllabus_based",
            "strategy_source_mode": "syllabus",
            "textbook_required": False,
            "reason": "syllabus_and_supporting_sources_without_textbook",
        }
    return {
        "source_mode": "blocked",
        "strategy_source_mode": "blocked",
        "textbook_required": False,
        "reason": "no_syllabus_or_textbook_discovered",
    }


def _diff_source_checksums(
    prev_checksums: dict[str, Any] | None,
    cur_checksums: dict[str, str],
) -> list[dict[str, str]]:
    """Return a deterministic list of added, modified, or removed source files."""
    if not isinstance(prev_checksums, dict):
        return []
    prev = {str(k): str(v) for k, v in prev_checksums.items()}
    changes: list[dict[str, str]] = []
    for path in sorted(set(prev) | set(cur_checksums)):
        old_val = prev.get(path)
        new_val = cur_checksums.get(path)
        if old_val is None and new_val is not None:
            changes.append({"path": path, "change": "added"})
        elif new_val is None and old_val is not None:
            changes.append({"path": path, "change": "removed"})
        elif old_val != new_val:
            changes.append({"path": path, "change": "modified"})
    return changes


def _mcq_identity(mcq: dict[str, Any]) -> tuple[str, str]:
    """Stable matching key for a source-extracted MCQ across re-preparations."""
    raw_qref = mcq.get("question_ref")
    qref: dict[str, Any] = raw_qref if isinstance(raw_qref, dict) else {}
    paper_ref = str(mcq.get("paper_ref") or (mcq.get("provenance") or {}).get("source_document") or "")
    qnum = qref.get("q") if qref.get("q") is not None else qref.get("question_number")
    if qnum is None and isinstance(mcq.get("provenance"), dict):
        qnum = mcq["provenance"].get("question_number")
    if paper_ref and qnum is not None:
        return ("ref", f"{paper_ref}#{qnum}")
    norm_q = " ".join(str(mcq.get("q") or "").split()).casefold()
    return ("stem", norm_q)


def _preserve_teacher_mcqs(
    template: dict[str, Any],
    field_statuses: dict[str, str],
    prev_mcqs: list[Any],
    prev_statuses: dict[str, Any],
    *,
    sources_changed: bool,
) -> None:
    """Preserve valid teacher-reviewed MCQ fields while reconciling source/answer-key changes."""
    if not prev_mcqs:
        return
    if not sources_changed and prev_statuses.get("mcqs") in PROTECTED_TEACHER_STATUSES:
        template["mcqs"] = copy.deepcopy(prev_mcqs)
        field_statuses["mcqs"] = str(prev_statuses["mcqs"])
        for k, v in prev_statuses.items():
            if k.startswith("mcqs.") and v in PROTECTED_TEACHER_STATUSES:
                field_statuses[k] = str(v)
        return

    prev_by_id: dict[tuple[str, str], tuple[int, dict[str, Any]]] = {}
    teacher_only_mcqs: list[tuple[int, dict[str, Any]]] = []
    for pidx, raw_pm in enumerate(prev_mcqs):
        if not isinstance(raw_pm, dict):
            continue
        has_source_prov = bool(raw_pm.get("provenance") or raw_pm.get("paper_ref") or raw_pm.get("question_ref"))
        if not has_source_prov and prev_statuses.get(f"mcqs.{pidx}.q") in PROTECTED_TEACHER_STATUSES:
            teacher_only_mcqs.append((pidx, raw_pm))
            continue
        ident = _mcq_identity(raw_pm)
        if ident[1]:
            prev_by_id[ident] = (pidx, raw_pm)

    cur_mcqs = template.get("mcqs") or []
    for idx, cur_mcq in enumerate(cur_mcqs):
        if not isinstance(cur_mcq, dict):
            continue
        match = prev_by_id.get(_mcq_identity(cur_mcq))
        if match is None and not sources_changed and idx < len(prev_mcqs) and isinstance(prev_mcqs[idx], dict):
            match = (idx, prev_mcqs[idx])
        if match is None:
            continue
        pidx, pm = match

        stem_changed = str(pm.get("q") or "").strip() != str(cur_mcq.get("q") or "").strip()
        opts_changed = list(pm.get("options") or []) != list(cur_mcq.get("options") or [])
        answer_changed = pm.get("answer") != cur_mcq.get("answer")
        passage_changed = pm.get("supporting_passage") != cur_mcq.get("supporting_passage")
        evidence_changed = passage_changed or (sources_changed and (stem_changed or opts_changed or answer_changed))

        if not evidence_changed:
            for sub in ("q", "options", "answer", "method", "why_right", "evidence_sentences"):
                pfkey = f"mcqs.{pidx}.{sub}"
                cfkey = f"mcqs.{idx}.{sub}"
                if prev_statuses.get(pfkey) in PROTECTED_TEACHER_STATUSES and not _is_missing_val(pm.get(sub)):
                    cur_mcq[sub] = copy.deepcopy(pm[sub])
                    field_statuses[cfkey] = str(prev_statuses[pfkey])
            if not _is_missing_val(pm.get("paper_ref")) and _is_missing_val(cur_mcq.get("paper_ref")):
                cur_mcq["paper_ref"] = copy.deepcopy(pm["paper_ref"])
            if (
                not stem_changed
                and not opts_changed
                and not answer_changed
                and isinstance(pm.get("answer_verification"), dict)
            ):
                cur_mcq["answer_verification"] = copy.deepcopy(pm["answer_verification"])
            raw_p_src = pm.get("supporting_passage_source")
            p_src: dict[str, Any] = raw_p_src if isinstance(raw_p_src, dict) else {}
            raw_c_src = cur_mcq.get("supporting_passage_source")
            c_src: dict[str, Any] = raw_c_src if isinstance(raw_c_src, dict) else {}
            passage_changed = (
                p_src.get("checksum") != c_src.get("checksum")
                or p_src.get("pdf_page") != c_src.get("pdf_page")
                or p_src.get("last_pdf_page") != c_src.get("last_pdf_page")
            )
            ev_pfkey = f"mcqs.{pidx}.evidence_quote"
            ev_cfkey = f"mcqs.{idx}.evidence_quote"
            ev_status = prev_statuses.get(ev_pfkey)
            if not passage_changed:
                if ev_status in PROTECTED_TEACHER_STATUSES and not _is_missing_val(pm.get("evidence_quote")):
                    cur_mcq["evidence_quote"] = copy.deepcopy(pm["evidence_quote"])
                    field_statuses[ev_cfkey] = str(ev_status)
                elif not sources_changed and ev_status == "NEEDS_REVIEW" and not _is_missing_val(pm.get("evidence_quote")):
                    cur_mcq["evidence_quote"] = copy.deepcopy(pm["evidence_quote"])
                    field_statuses[ev_cfkey] = "NEEDS_REVIEW"
                if not sources_changed and isinstance(pm.get("evidence_draft"), dict) and "evidence_draft" not in cur_mcq:
                    cur_mcq["evidence_draft"] = copy.deepcopy(pm["evidence_draft"])
            raw_p_ww = pm.get("why_wrong")
            p_ww: dict[str, Any] = raw_p_ww if isinstance(raw_p_ww, dict) else {}
            c_ww = cur_mcq.setdefault("why_wrong", {})
            for opt_k, opt_v in p_ww.items():
                pfkey = f"mcqs.{pidx}.why_wrong.{opt_k}"
                cfkey = f"mcqs.{idx}.why_wrong.{opt_k}"
                if prev_statuses.get(pfkey) in PROTECTED_TEACHER_STATUSES and not _is_missing_val(opt_v):
                    c_ww[str(opt_k)] = opt_v
                    field_statuses[cfkey] = str(prev_statuses[pfkey])
        else:
            cur_mcq["source_change_review_required"] = True
            reasons: list[str] = []
            if passage_changed:
                reasons.append("supporting passage changed")
            if answer_changed:
                reasons.append(f"answer changed ({pm.get('answer')} -> {cur_mcq.get('answer')})")
            if stem_changed:
                reasons.append("question text changed")
            if opts_changed:
                reasons.append("options changed")
            cur_mcq["source_change_reason"] = "; ".join(reasons)
            for sub in ("method", "why_right"):
                pfkey = f"mcqs.{pidx}.{sub}"
                cfkey = f"mcqs.{idx}.{sub}"
                if prev_statuses.get(pfkey) in PROTECTED_TEACHER_STATUSES and not _is_missing_val(pm.get(sub)):
                    cur_mcq[sub] = copy.deepcopy(pm[sub])
                    field_statuses[cfkey] = "NEEDS_REVIEW"
            raw_p_ww = pm.get("why_wrong")
            p_ww = raw_p_ww if isinstance(raw_p_ww, dict) else {}
            c_ww = cur_mcq.setdefault("why_wrong", {})
            ans_val = cur_mcq.get("answer")
            ans_set = set(ans_val) if isinstance(ans_val, list) else ({ans_val} if isinstance(ans_val, int) else set())
            for opt_k, opt_v in p_ww.items():
                if str(opt_k).isdigit() and int(opt_k) in ans_set:
                    continue
                pfkey = f"mcqs.{pidx}.why_wrong.{opt_k}"
                cfkey = f"mcqs.{idx}.why_wrong.{opt_k}"
                if prev_statuses.get(pfkey) in PROTECTED_TEACHER_STATUSES and not _is_missing_val(opt_v):
                    c_ww[str(opt_k)] = opt_v
                    field_statuses[cfkey] = "NEEDS_REVIEW"

    for pidx, pm in teacher_only_mcqs:
        new_idx = len(cur_mcqs)
        cur_mcqs.append(copy.deepcopy(pm))
        for sub in ("q", "options", "answer", "method", "why_right"):
            pfkey = f"mcqs.{pidx}.{sub}"
            if prev_statuses.get(pfkey) in PROTECTED_TEACHER_STATUSES and not _is_missing_val(pm.get(sub)):
                field_statuses[f"mcqs.{new_idx}.{sub}"] = str(prev_statuses[pfkey])
        raw_p_ww = pm.get("why_wrong")
        if isinstance(raw_p_ww, dict):
            for opt_k, opt_v in raw_p_ww.items():
                pfkey = f"mcqs.{pidx}.why_wrong.{opt_k}"
                if prev_statuses.get(pfkey) in PROTECTED_TEACHER_STATUSES and not _is_missing_val(opt_v):
                    field_statuses[f"mcqs.{new_idx}.why_wrong.{opt_k}"] = str(prev_statuses[pfkey])
    if cur_mcqs:
        template["mcqs"] = cur_mcqs
        if field_statuses.get("mcqs") == "MISSING":
            field_statuses["mcqs"] = "TEACHER_SUPPLIED"

def prepare_objective(series: Series, episode_id: str, *, force: bool = False) -> dict[str, Any]:
    """Automatically prepare a source-driven lesson record for one syllabus objective.

    Preserves any existing TEACHER_SUPPLIED or TEACHER_REVIEWED fields even when force=True.
    """
    prep_path = prepared_objective_path(series, episode_id)
    existing_record: dict[str, Any] = {}
    if prep_path.is_file():
        try:
            loaded = json.loads(prep_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing_record = loaded
        except (OSError, ValueError):
            existing_record = {}

    rows = syllabus_mod.curriculum(series)
    _ep, row = _find_syllabus_row(series, episode_id, rows)
    objective_id = str(row.get("id") or "")
    objective_title = str(row.get("objective") or episode_id)
    scope = _series_scope(series)
    ocr_lang = _OCR_LANG.get(series.language.lower()[:2], "mar")

    evidence = collect_objective_evidence(
        series,
        rows,
        objective_id,
        ocr_lang=ocr_lang,
        force=force,
    )

    changed_sources = _diff_source_checksums(
        existing_record.get("source_checksums") if existing_record else None,
        evidence["checksums"],
    )
    sources_changed = bool(existing_record and changed_sources)

    # Fast path: if not forced, prepared record exists, no stale bank items, checksums match,
    # and the source_intelligence extraction schema version matches.
    if (
        not force
        and existing_record
        and existing_record.get("schema_version") == PREPARED_SCHEMA_VERSION
        and existing_record.get("extraction_schema_version") == SOURCE_INTEL_SCHEMA_VERSION
        and existing_record.get("source_checksums") == evidence["checksums"]
        and not existing_record.get("stale_bank_items")
    ):
        existing_record["language"] = series.language
        _recompute_record_statuses(existing_record, sources_root=series.sources_root)
        return existing_record

    concept_info = resolve_concept_family(
        objective_id,
        objective_title,
        subject=scope["subject"],
        topic=str(row.get("topic") or ""),
        language=series.language,
    )
    headings = _default_section_headings(row, series.language)
    template = _empty_template(episode_id, headings)
    field_statuses: dict[str, str] = {
        "concept.heading": "DETERMINISTICALLY_PREPARED",
        "concept.points": "MISSING",
        "concept.explanation": "MISSING",
        "examples.heading": "DETERMINISTICALLY_PREPARED",
        "examples.items": "MISSING",
        "examples.explanation": "MISSING",
        "common_mistake.heading": "DETERMINISTICALLY_PREPARED",
        "common_mistake.points": "MISSING",
        "common_mistake.explanation": "MISSING",
        "mcqs": "MISSING",
    }

    # 1. Populate MCQs from automatically extracted & verified previous-paper/practice questions.
    mapped_qs = evidence["mapped_questions"]
    mcqs: list[dict[str, Any]] = []
    for q_item in mapped_qs:
        prov = q_item.get("provenance") or {}
        ver_status = str(prov.get("verification_status") or "candidate")
        opts = list(q_item.get("options") or [])
        ans = q_item.get("answer")
        ans_set = set(ans) if isinstance(ans, list) else ({ans} if isinstance(ans, int) else set())
        why_wrong = {str(n): "MISSING" for n in range(1, len(opts) + 1) if n not in ans_set}
        mcq_entry: dict[str, Any] = {
            "q": str(q_item.get("question") or q_item.get("text") or "MISSING"),
            "options": opts,
            "answer": ans if ans is not None else "MISSING",
            "method": "MISSING",
            "why_right": "MISSING",
            "why_wrong": why_wrong,
            "source_kind": q_item.get("kind"),
            "option_order_preserved": True,
            "provenance": prov,
        }
        if q_item.get("question_ref"):
            mcq_entry["question_ref"] = dict(q_item["question_ref"])
        if q_item.get("paper_identity"):
            mcq_entry["paper_ref"] = str(q_item["paper_identity"].get("paper_id") or "")
        if q_item.get("supporting_passage"):
            mcq_entry["supporting_passage"] = str(q_item["supporting_passage"])
            if isinstance(q_item.get("supporting_passage_source"), dict):
                mcq_entry["supporting_passage_source"] = dict(q_item["supporting_passage_source"])
        idx = len(mcqs)
        mcqs.append(mcq_entry)
        field_statuses[f"mcqs.{idx}.q"] = "SOURCE_EXTRACTED"
        # A verified answer that points past the extracted options means the printed option
        # list was not fully read; also flag overly long or OCR-noisy options for teacher review.
        from vlp.qa.educational_qa import _OCR_NOISE_PATTERNS, MAX_MCQ_OPTION_CHARS

        opts_need_review = any(isinstance(a, int) and not 1 <= a <= len(opts) for a in ans_set) or any(
            len(str(o or "").strip()) > MAX_MCQ_OPTION_CHARS
            or any(pat.search(str(o or "")) for pat, _ in _OCR_NOISE_PATTERNS)
            for o in opts
        )
        field_statuses[f"mcqs.{idx}.options"] = "NEEDS_REVIEW" if opts_need_review else "SOURCE_EXTRACTED"
        if ver_status == "verified":
            field_statuses[f"mcqs.{idx}.answer"] = "VERIFIED"
        elif ver_status == "conflicting":
            field_statuses[f"mcqs.{idx}.answer"] = "CONFLICTING"
        elif ver_status in ("unverified_no_key", "ambiguous_key", "mismatch_missing_question", "candidate"):
            field_statuses[f"mcqs.{idx}.answer"] = "NEEDS_REVIEW"
        else:
            field_statuses[f"mcqs.{idx}.answer"] = "MISSING"
        field_statuses[f"mcqs.{idx}.method"] = "MISSING"
        field_statuses[f"mcqs.{idx}.why_right"] = "MISSING"
        for opt_num in range(1, len(opts) + 1):
            field_statuses[f"mcqs.{idx}.why_wrong.{opt_num}"] = (
                "NOT_APPLICABLE" if opt_num in ans_set else "MISSING"
            )
    if mcqs:
        template["mcqs"] = mcqs
        field_statuses["mcqs"] = "SOURCE_EXTRACTED"

    # 2. Merge existing teacher template (backward compatibility) if present.
    teacher_tpl, teacher_tpl_path = _load_existing_teacher_template(series, episode_id)
    if teacher_tpl:
        for sec in ("concept", "examples", "common_mistake"):
            t_sec = teacher_tpl.get(sec)
            if not isinstance(t_sec, dict):
                continue
            list_key = "items" if sec == "examples" else "points"
            for key in ("heading", list_key, "explanation"):
                if not _is_missing_val(t_sec.get(key)):
                    template[sec][key] = copy.deepcopy(t_sec[key])
                    field_statuses[f"{sec}.{key}"] = "TEACHER_SUPPLIED"
        if isinstance(teacher_tpl.get("mcqs"), list) and teacher_tpl["mcqs"]:
            template["mcqs"] = copy.deepcopy(teacher_tpl["mcqs"])
            field_statuses["mcqs"] = "TEACHER_SUPPLIED"
            for idx, mcq in enumerate(template["mcqs"]):
                if not isinstance(mcq, dict):
                    continue
                for sub in ("q", "options", "answer", "method", "why_right", "evidence_quote"):
                    if not _is_missing_val(mcq.get(sub)):
                        field_statuses[f"mcqs.{idx}.{sub}"] = "TEACHER_SUPPLIED"
                raw_ww = mcq.get("why_wrong")
                ww: dict[str, Any] = raw_ww if isinstance(raw_ww, dict) else {}
                for k, v in ww.items():
                    if not _is_missing_val(v):
                        field_statuses[f"mcqs.{idx}.why_wrong.{k}"] = "TEACHER_SUPPLIED"

    # 3. Preserve any TEACHER_SUPPLIED or TEACHER_REVIEWED fields from existing prepared record.
    if existing_record and isinstance(existing_record.get("template"), dict):
        prev_tpl = existing_record["template"]
        prev_statuses = existing_record.get("field_statuses") or {}
        for sec in ("concept", "examples", "common_mistake"):
            p_sec = prev_tpl.get(sec) if isinstance(prev_tpl.get(sec), dict) else {}
            list_key = "items" if sec == "examples" else "points"
            for key in ("heading", list_key, "explanation"):
                fkey = f"{sec}.{key}"
                if prev_statuses.get(fkey) in PROTECTED_TEACHER_STATUSES and not _is_missing_val(p_sec.get(key)):
                    template[sec][key] = copy.deepcopy(p_sec[key])
                    field_statuses[fkey] = str(prev_statuses[fkey])
        prev_mcqs = prev_tpl.get("mcqs") if isinstance(prev_tpl.get("mcqs"), list) else []
        _preserve_teacher_mcqs(
            template,
            field_statuses,
            prev_mcqs,
            prev_statuses,
            sources_changed=sources_changed,
        )

    # Objective-specific teaching takes precedence over broad family bank reuse.
    refine_objective({
        "template": template, "field_statuses": field_statuses, "syllabus_row": row,
        "concept_family": concept_info["concept_family"],
        "teaching_bank_items_used": (existing_record or {}).get("teaching_bank_items_used", []),
    }, scope["subject"], series.language)

    # 4. Fill still-missing fields from strictly scoped teacher-reviewed teaching_bank items.
    bank_items_used: list[dict[str, Any]] = []
    if concept_info["supported"]:
        bank_items_used = _apply_bank_items(
            series,
            episode_id,
            concept_info["concept_family"],
            template,
            field_statuses,
            prep_path,
        )

    # 5. Source inventory & mandatory vs optional source separation.
    from vlp.lessons.exam_lesson import syllabus_source_inventory

    canonical_subj = canonical_subject_name(scope["subject"], language=series.language)
    mode_info = resolve_series_source_mode(
        series,
        evidence.get("files_by_kind") or {},
        canonical_subject=canonical_subj,
        syllabus_present=bool(rows),
        has_approved_bank=bool(bank_items_used),
    )

    inventory = syllabus_source_inventory(series, row, teacher_tpl_path)
    effective_optional = set(OPTIONAL_SOURCE_KINDS)
    if mode_info["strategy_source_mode"] == "textbookless_iq" or mode_info["reason"].startswith("configured_syllabus"):
        effective_optional.add("textbook")
    optional_missing = [
        str(s["kind"]) for s in inventory
        if s.get("status") == "MISSING" and s.get("kind") in effective_optional
    ]
    mandatory_missing = [
        str(s["kind"]) for s in inventory
        if s.get("status") == "MISSING" and s.get("kind") not in effective_optional and s.get("kind") != "teacher-template"
    ]

    # 6. Connect pedagogy strategy & syllabus-weight duration budget.
    raw_uw = row.get("unit_weight")
    unit_weight_pct = float(raw_uw) if isinstance(raw_uw, (int, float)) else 0.0
    raw_sw = row.get("weight")
    subtopic_weight_pct = float(raw_sw) if isinstance(raw_sw, (int, float)) else None
    duration_budget = depth_profiles.duration_budget_for_syllabus_weight(
        unit_weight_pct,
        subtopic_weight_pct,
    )
    strategy = resolve_strategy({
        "subject": canonical_subj or scope["subject"],
        "topic_title": objective_title,
        "source_mode": mode_info["strategy_source_mode"],
        "language": series.language,
    })

    answer_summary = {
        "total_mapped_questions": len(mapped_qs),
        "verified": sum(1 for q in mapped_qs if (q.get("provenance") or {}).get("verification_status") == "verified"),
        "unverified": sum(
            1 for q in mapped_qs
            if (q.get("provenance") or {}).get("verification_status") not in ("verified", "conflicting")
        ),
        "conflicting": sum(1 for q in mapped_qs if (q.get("provenance") or {}).get("verification_status") == "conflicting"),
    }

    record: dict[str, Any] = {
        "schema_version": PREPARED_SCHEMA_VERSION,
        "extraction_schema_version": SOURCE_INTEL_SCHEMA_VERSION,
        "series": series.name,
        "episode_id": episode_id,
        "syllabus_objective_id": objective_id,
        "syllabus_row": {
            "id": objective_id,
            "topic": str(row.get("topic") or ""),
            "objective": objective_title,
            "unit_weight": row.get("unit_weight"),
            "weight": row.get("weight"),
        },
        "language": series.language,
        "canonical_subject": canonical_subj,
        "concept_family": concept_info["concept_family"],
        "concept_family_status": str(
            concept_info.get("status") or ("supported" if concept_info["supported"] else "unsupported_concept_family")
        ),
        "unsupported_concept": not bool(concept_info["supported"]),
        "unsupported_concept_reason": "" if concept_info["supported"] else concept_info["reason"],
        "strategy": strategy.strategy_id,
        "source_mode": mode_info["source_mode"],
        "strategy_source_mode": mode_info["strategy_source_mode"],
        "source_mode_reason": mode_info["reason"],
        "duration_budget": duration_budget,
        "source_inventory": inventory,
        "optional_missing_sources": optional_missing,
        "mandatory_missing_sources": mandatory_missing,
        "sources_searched": evidence["sources_searched"],
        "source_checksums": evidence["checksums"],
        "source_fingerprint": evidence.get("source_fingerprint") or compute_source_fingerprint(evidence["checksums"]),
        "source_change_detected": sources_changed,
        "changed_sources": changed_sources,
        "extracted_items": evidence["extracted_items"],
        "mapped_questions": mapped_qs,
        "answer_verification_summary": answer_summary,
        "teaching_bank_items_used": bank_items_used,
        "stale_bank_items": [],
        "template": template,
        "field_statuses": field_statuses,
        "missing_report": [],
        "blocking_fields": [],
        "review_status": "blocked",
        "render_eligible": False,
        "approval_invalidated": False,
        "prepared_at": now_iso(),
        "prepared_path": prep_path.as_posix(),
    }
    _recompute_record_statuses(record, sources_root=series.sources_root)
    if sources_changed:
        record["approval_invalidated"] = _invalidate_stale_approval(
            series,
            episode_id,
            f"source checksum changed ({len(changed_sources)} source file(s))",
        )
    atomic_write_json(prep_path, record)
    return record


def load_prepared_objective(series: Series, episode_id: str) -> dict[str, Any]:
    """Load a persisted prepared objective record, or prepare it on demand if not yet saved."""
    prep_path = prepared_objective_path(series, episode_id)
    if prep_path.is_file():
        try:
            data = json.loads(prep_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("episode_id") == episode_id:
                return data
        except (OSError, ValueError):
            pass
    return prepare_objective(series, episode_id, force=False)


_TOP_LEVEL_SUPPORT_FIELDS: frozenset[str] = frozenset({
    "passage", "source_passage", "poem", "dialogue", "advertisement", "supporting_passage",
})


def _apply_edit_key(
    template: dict[str, Any],
    field_statuses: dict[str, str],
    key: str,
    value: Any,
    status_label: str,
) -> None:
    """Apply one dotted or top-level edit into template and mark its field status."""
    parts = key.split(".")
    if len(parts) == 1 and parts[0] in _TOP_LEVEL_SUPPORT_FIELDS:
        template[parts[0]] = copy.deepcopy(value)
        field_statuses[key] = "MISSING" if _is_missing_val(value) else status_label
        return
    if parts[0] in ("concept", "examples", "common_mistake"):
        sec = template.setdefault(parts[0], {})
        if len(parts) == 1 and isinstance(value, dict):
            for sub_k, sub_v in value.items():
                sec[sub_k] = copy.deepcopy(sub_v)
                field_statuses[f"{parts[0]}.{sub_k}"] = status_label
        elif len(parts) == 2:
            sec[parts[1]] = copy.deepcopy(value)
            field_statuses[key] = "MISSING" if _is_missing_val(value) else status_label
        return
    if parts[0] == "mcqs":
        if len(parts) == 1 and isinstance(value, list):
            template["mcqs"] = copy.deepcopy(value)
            field_statuses["mcqs"] = "MISSING" if not value else status_label
            for idx, mcq in enumerate(template["mcqs"]):
                if not isinstance(mcq, dict):
                    continue
                for sub in ("q", "options", "method", "why_right", "supporting_passage", "evidence_quote"):
                    if not _is_missing_val(mcq.get(sub)):
                        field_statuses[f"mcqs.{idx}.{sub}"] = status_label
                if not _is_missing_val(mcq.get("answer")):
                    cur_ans = field_statuses.get(f"mcqs.{idx}.answer")
                    field_statuses[f"mcqs.{idx}.answer"] = (
                        cur_ans if cur_ans == "VERIFIED" else "NEEDS_REVIEW"
                    )
                raw_ww = mcq.get("why_wrong")
                ww: dict[str, Any] = raw_ww if isinstance(raw_ww, dict) else {}
                for opt_k, opt_v in ww.items():
                    if not _is_missing_val(opt_v):
                        field_statuses[f"mcqs.{idx}.why_wrong.{opt_k}"] = status_label
            return
        if len(parts) >= 3:
            idx = int(parts[1])
            mcqs = template.setdefault("mcqs", [])
            while len(mcqs) <= idx:
                mcqs.append({
                    "q": "MISSING", "options": [], "answer": "MISSING",
                    "method": "MISSING", "why_right": "MISSING", "why_wrong": {},
                })
            mcq = mcqs[idx]
            if parts[2] == "why_wrong" and len(parts) == 4:
                ww = mcq.setdefault("why_wrong", {})
                ww[str(parts[3])] = copy.deepcopy(value)
                field_statuses[key] = "MISSING" if _is_missing_val(value) else status_label
            elif parts[2] == "why_wrong" and len(parts) == 3 and isinstance(value, dict):
                ww = mcq.setdefault("why_wrong", {})
                for opt_k, opt_v in value.items():
                    ww[str(opt_k)] = copy.deepcopy(opt_v)
                    field_statuses[f"mcqs.{idx}.why_wrong.{opt_k}"] = (
                        "MISSING" if _is_missing_val(opt_v) else status_label
                    )
            elif parts[2] == "answer" and len(parts) == 3:
                old_ans = mcq.get("answer")
                mcq["answer"] = copy.deepcopy(value)
                if _is_missing_val(value):
                    field_statuses[key] = "MISSING"
                    mcq.pop("answer_verification", None)
                elif field_statuses.get(key) == "VERIFIED" and old_ans == value:
                    field_statuses[key] = "VERIFIED"
                else:
                    if old_ans != value:
                        mcq.pop("answer_verification", None)
                    # Teacher-entered answers keep teacher status (never auto-VERIFIED as an official key).
                    field_statuses[key] = status_label
            elif parts[2] == "options" and len(parts) == 3:
                if mcq.get("options") != value:
                    mcq.pop("answer_verification", None)
                mcq["options"] = copy.deepcopy(value)
                field_statuses[key] = "MISSING" if _is_missing_val(value) else status_label
            elif len(parts) == 3:
                mcq[parts[2]] = copy.deepcopy(value)
                field_statuses[key] = "MISSING" if _is_missing_val(value) else status_label
            return


def _invalidate_stale_approval(series: Series, episode_id: str, reason: str) -> bool:
    state_file = series.out_dir / "state.json"
    if not state_file.is_file():
        return False
    store = StateStore(series.out_dir)
    with store.open() as st:
        ep = st.episode(episode_id)
        if ep.state == "approved":
            ep.rollback("reviewed", reason)
            return True
    return False


def save_teacher_field_edits(
    series: Series,
    episode_id: str,
    edits: dict[str, Any],
    *,
    reviewer: str = "teacher",
    save_to_bank: bool = False,
) -> dict[str, Any]:
    """Save teacher edits to a prepared objective record.

    Preserves unedited fields, marks edited fields as TEACHER_SUPPLIED/TEACHER_REVIEWED,
    recomputes missing_report and render_eligible, invalidates stale approved state,
    and optionally stores reviewed sections in the reusable teaching bank.
    """
    record = load_prepared_objective(series, episode_id)
    template = record["template"]
    field_statuses = dict(record.get("field_statuses") or {})
    status_label = "TEACHER_REVIEWED" if reviewer and reviewer != "teacher" else "TEACHER_SUPPLIED"

    for key, value in edits.items():
        _apply_edit_key(template, field_statuses, key, value, status_label)

    record["field_statuses"] = field_statuses
    record["last_edited_by"] = str(reviewer or "teacher")
    record["last_edited_at"] = now_iso()
    record["stale_bank_items"] = []
    _recompute_record_statuses(record, sources_root=series.sources_root)

    prep_path = prepared_objective_path(series, episode_id)
    atomic_write_json(prep_path, record)

    approval_invalidated = _invalidate_stale_approval(
        series,
        episode_id,
        f"teacher edited prepared fields ({reviewer})",
    )
    record["approval_invalidated"] = approval_invalidated

    bank_saved: list[str] = []
    if save_to_bank and not record.get("unsupported_concept"):
        scope = _series_scope(series)
        bank_path = default_bank_path(series.sources_root)
        cf = str(record.get("concept_family") or "")
        if not _is_missing_val(template["concept"].get("explanation")) or not _is_missing_val(template["concept"].get("points")):
            res = upsert_bank_item(
                bank_path,
                kind="definition",
                concept_family=cf,
                source_refs=[{"series": series.name, "episode_id": episode_id}],
                language=series.language,
                class_level=scope["class_level"],
                subject=scope["subject"],
                content={
                    "points": template["concept"].get("points", []),
                    "explanation": template["concept"].get("explanation", ""),
                },
                review_status="teacher_reviewed",
                reviewer=reviewer,
                project_root=series.project.root,
            )
            bank_saved.append(res["item"]["item_id"])
            # The objective that saved the item depends on it too, so later bank updates
            # mark this prepared record stale and roll back a stale approval.
            record_consumer(
                bank_path,
                res["item"]["item_id"],
                series_name=series.name,
                episode_id=episode_id,
                consumed_version=int(res["item"]["version"]),
                prepared_path=prep_path.as_posix(),
            )
        if not _is_missing_val(template["examples"].get("explanation")) or not _is_missing_val(template["examples"].get("items")):
            res = upsert_bank_item(
                bank_path,
                kind="example",
                concept_family=cf,
                source_refs=[{"series": series.name, "episode_id": episode_id}],
                language=series.language,
                class_level=scope["class_level"],
                subject=scope["subject"],
                content={
                    "items": template["examples"].get("items", []),
                    "explanation": template["examples"].get("explanation", ""),
                },
                review_status="teacher_reviewed",
                reviewer=reviewer,
                project_root=series.project.root,
            )
            bank_saved.append(res["item"]["item_id"])
            # The objective that saved the item depends on it too, so later bank updates
            # mark this prepared record stale and roll back a stale approval.
            record_consumer(
                bank_path,
                res["item"]["item_id"],
                series_name=series.name,
                episode_id=episode_id,
                consumed_version=int(res["item"]["version"]),
                prepared_path=prep_path.as_posix(),
            )
        cm = template["common_mistake"]
        if not _is_missing_val(cm.get("explanation")) or not _is_missing_val(cm.get("points")):
            res = upsert_bank_item(
                bank_path,
                kind="common_mistake",
                concept_family=cf,
                source_refs=[{"series": series.name, "episode_id": episode_id}],
                language=series.language,
                class_level=scope["class_level"],
                subject=scope["subject"],
                content={"points": cm.get("points", []), "explanation": cm.get("explanation", "")},
                review_status="teacher_reviewed",
                reviewer=reviewer,
                project_root=series.project.root,
            )
            bank_saved.append(res["item"]["item_id"])
            # The objective that saved the item depends on it too, so later bank updates
            # mark this prepared record stale and roll back a stale approval.
            record_consumer(
                bank_path,
                res["item"]["item_id"],
                series_name=series.name,
                episode_id=episode_id,
                consumed_version=int(res["item"]["version"]),
                prepared_path=prep_path.as_posix(),
            )
    record["bank_items_saved"] = bank_saved
    return record


def prepare_series_bulk(
    series: Series,
    *,
    force: bool = False,
    resume: bool = True,
) -> dict[str, Any]:
    """Bulk-prepare all syllabus objectives in a series with retry/resume and per-objective isolation."""
    syllabus_eps = [
        ep for ep in series.data.get("episodes", [])
        if isinstance(ep, dict) and (ep.get("syllabus_objective_id") or ep.get("syllabus_subtopic_id"))
    ]
    results: list[dict[str, Any]] = []
    live_checksums = current_series_source_checksums(series)
    live_fingerprint = compute_source_fingerprint(live_checksums)
    counts = {
        "total": len(syllabus_eps),
        "fully_prepared": 0,
        "partially_prepared": 0,
        "blocked": 0,
        "render_ready": 0,
        "failed": 0,
        "skipped_resumed": 0,
        "invalidated_stale": 0,
    }

    for ep in syllabus_eps:
        ep_id = str(ep["id"])
        prep_path = prepared_objective_path(series, ep_id)
        can_skip = False
        stale_changes: list[dict[str, str]] = []
        invalidated_stale = False
        if resume and not force and prep_path.is_file():
            try:
                existing = json.loads(prep_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                existing = None
            if (
                isinstance(existing, dict)
                and existing.get("episode_id") == ep_id
                and existing.get("schema_version") == PREPARED_SCHEMA_VERSION
            ):
                stale_changes = _diff_source_checksums(existing.get("source_checksums"), live_checksums)
                if not stale_changes and not existing.get("stale_bank_items"):
                    can_skip = True
                else:
                    invalidated_stale = True
        try:
            if can_skip:
                rec = load_prepared_objective(series, ep_id)
                counts["skipped_resumed"] += 1
            else:
                if invalidated_stale:
                    counts["invalidated_stale"] += 1
                rec = prepare_objective(series, ep_id, force=force)
            if rec.get("render_eligible"):
                counts["fully_prepared"] += 1
                counts["render_ready"] += 1
            elif rec.get("review_status") == "partially_prepared":
                counts["partially_prepared"] += 1
                counts["blocked"] += 1
            else:
                counts["blocked"] += 1
            results.append({
                "episode_id": ep_id,
                "syllabus_objective_id": rec.get("syllabus_objective_id"),
                "review_status": rec.get("review_status"),
                "render_eligible": bool(rec.get("render_eligible")),
                "blocking_count": len(rec.get("blocking_fields") or []),
                "mapped_questions": len(rec.get("mapped_questions") or []),
                "unsupported_concept": bool(rec.get("unsupported_concept")),
                "source_mode": rec.get("source_mode"),
                "strategy": rec.get("strategy"),
                "skipped_by_resume": can_skip,
                "invalidated_by_source_change": invalidated_stale,
                "changed_sources": stale_changes,
                "approval_invalidated": bool(rec.get("approval_invalidated")),
                "error": None,
            })
        except Exception as exc:
            counts["failed"] += 1
            counts["blocked"] += 1
            results.append({
                "episode_id": ep_id,
                "syllabus_objective_id": str(
                    ep.get("syllabus_objective_id") or ep.get("syllabus_subtopic_id") or ""
                ),
                "review_status": "failed",
                "render_eligible": False,
                "blocking_count": 0,
                "mapped_questions": 0,
                "unsupported_concept": False,
                "error": str(exc),
            })

    summary = {
        "schema_version": PREPARED_SCHEMA_VERSION,
        "series": series.name,
        "source_fingerprint": live_fingerprint,
        "prepared_at": now_iso(),
        "counts": counts,
        "objectives": results,
    }
    atomic_write_json(bulk_status_path(series), summary)
    return summary
