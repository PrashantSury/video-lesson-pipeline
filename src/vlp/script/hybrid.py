"""Opt-in model routing with template-controlled lesson structure."""

import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from vlp.lessons.lesson import Lesson, LessonError, Pause
from vlp.script.codex import Codex
from vlp.script.contract import FailureCode, Patch, Phrase, ProviderFailure, Request, check_current, enrich
from vlp.script.ollama import Ollama
from vlp.script.providers import PLAN_SPEC, ScriptProvider, TemplateProvider
from vlp.script.template import AnswerResolution, KeyReviewRequired, Question, resolve_answer
from vlp.util import sha256_json

TASKS = ("creative_explanation", "marathi_narration")
NAMES = ("codex", "ollama")
RETRYABLE = {"TIMEOUT", "TRANSIENT", "QUOTA", "AUTH_REQUIRED", "MODEL_MISSING", "BINARY_MISSING",
             "UNSUPPORTED", "UNREACHABLE", "NOT_CONFIGURED"}


def _section(cfg: dict[str, Any], key: str, fields: set[str]) -> dict[str, Any]:
    section = cfg.get(key, {})
    if not isinstance(section, dict) or section.keys() - fields:
        raise LessonError(f"invalid {key} settings in llm.yaml")
    return section


class Router:
    def __init__(self, cfg: dict[str, Any]):
        opts = _section(cfg, "hybrid", {*TASKS, "allow_external_processing", "allow_paid_api", "slide_planning"})
        external = opts.get("allow_external_processing", False)
        if type(external) is not bool or opts.get("allow_paid_api", False) is not False:
            raise LessonError("use a boolean for external processing and keep allow_paid_api false")
        if opts.get("slide_planning", "template") != "template":
            raise LessonError("hybrid slide_planning requires template")
        self.routes: dict[str, list[str]] = {}
        for task in TASKS:
            route = opts.get(task, [])
            if not isinstance(route, list) or any(name not in NAMES for name in route):
                raise LessonError(f"{task} requires a list of codex or ollama providers")
            self.routes[task] = list(dict.fromkeys(route))
        self.clients: dict[str, Codex | Ollama] = {}
        self.allowed: set[str] = set()
        for name in NAMES:
            fields = {"model", "timeout_s"}
            if name == "ollama":
                fields.add("endpoint")
            section = _section(cfg, name, fields)
            model = section.get("model", "")
            timeout = section.get("timeout_s", 120)
            if type(timeout) not in (int, float) or not 0 < timeout <= 3600:
                raise LessonError(f"{name}.timeout_s must be positive and at most 3600")
            if not isinstance(model, str) or (model and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:-]*", model)):
                raise LessonError(f"invalid {name}.model")
            if name == "codex":
                self.clients[name] = Codex(model, timeout, external)
                if external:
                    self.allowed.add(name)
            else:
                endpoint = section.get("endpoint", "http://127.0.0.1:11434")
                if not isinstance(endpoint, str):
                    raise LessonError("invalid ollama.endpoint")
                try:
                    client = Ollama(model, timeout, external, endpoint)
                except ProviderFailure:
                    raise LessonError("invalid ollama.endpoint, use loopback HTTP or HTTPS without credentials") from None
                self.clients[name] = client
                if external or (client.local and not model.lower().endswith((":cloud", "-cloud"))):
                    self.allowed.add(name)

    def status(self) -> dict[str, str]:
        report = {}
        for name, client in self.clients.items():
            if name == "ollama" and name not in self.allowed:
                report[name] = "POLICY_DENIED"
                continue
            try:
                client.health()
                report[name] = "READY" if name in self.allowed else "READY (external processing disabled)"
            except ProviderFailure as exc:
                report[name] = exc.code
        return report

    def patch(self, request: Request) -> tuple[Patch, str]:
        last: FailureCode = "POLICY_DENIED"
        delay = None
        for name in self.routes[request.task]:
            if name not in self.allowed:
                continue
            try:
                return enrich(self.clients[name], request), name
            except ProviderFailure as exc:
                last = exc.code
                delay = exc.retry_after
                if last not in RETRYABLE:
                    break
        failure = ProviderFailure(last, retry_after=delay)
        raise LessonError(f"needs_review: {request.slide_id} {request.task}: {last}") from failure

    def apply(self, base: dict[str, Any]) -> dict[str, Any]:
        data = deepcopy(base)
        history = []
        for slide in data["slides"]:
            say = slide["say"]
            if self.routes["creative_explanation"] and slide["kind"] == "mcq":
                language = say[0]["lang"]
                request = Request("creative_explanation", slide["id"], language, sha256_json(slide),
                                  question=slide["q"], correct_text=slide["options"][slide["answer"] - 1],
                                  why=slide.get("why", ""))
                patch, name = self.patch(request)
                check_current(patch, slide)
                slide["why"] = patch.why
                if say[-1].get("cue") == "why":
                    say[-1]["text"] = patch.why
                else:
                    say.append({"cue": "why", "lang": language, "text": patch.why, "style": "ex"})
                history.append(self.source(request, name, ["why", "say.why"]))
            if self.routes["marathi_narration"]:
                # Do not rewrite printed questions, options or the official answer when voiced.
                targets = [item for item in say if item.get("lang") == "mr" and item.get("cue")
                           and (slide["kind"] != "mcq" or item["cue"] == "why")]
                if not targets:
                    continue
                phrases = tuple(Phrase(item["cue"], item["text"]) for item in targets)
                request = Request("marathi_narration", slide["id"], "mr", sha256_json(slide), phrases)
                patch, name = self.patch(request)
                check_current(patch, slide)
                for item, phrase in zip(targets, patch.phrases, strict=True):
                    item["text"] = phrase.text
                history.append(self.source(request, name, ["say." + p.cue for p in phrases]))
        data.setdefault("meta", {})["enrichment"] = history
        return data

    def source(self, request: Request, name: str, fields: list[str]) -> dict[str, Any]:
        return {"provider": name, "model": self.clients[name].model or "cli-default", "task": request.task,
                "slide_id": request.slide_id, "fields": fields, "input_hash": request.input_hash}


class HybridProvider(TemplateProvider):
    name = "hybrid"

    def __init__(self, cfg: dict[str, Any]):
        self.router = Router(cfg)


class DirectProvider(ScriptProvider):
    def __init__(self, name: str, cfg: dict[str, Any]):
        self.name = name
        self.router = Router(cfg)

    def generate(self, instructions: str, brief: dict[str, Any]) -> dict[str, Any]:
        if self.name not in self.router.allowed:
            message = f"{self.name}: POLICY_DENIED, external processing is disabled"
            raise LessonError(message) from ProviderFailure("POLICY_DENIED")
        task = "plan" if instructions == PLAN_SPEC else "lesson"
        # Exclude internal path fields and arbitrary episode configuration.
        context = {k: brief[k] for k in ("language", "theme", "audience", "duration_seconds", "header", "labels",
                                         "research_text", "local_excerpts", "slide_plan", "verified_figures") if k in brief}
        episode = brief["episode"]
        context["episode"] = {k: episode[k] for k in ("id", "topic", "keywords") if k in episode}
        client = self.router.clients[self.name]
        try:
            result = client.generate({"task": task, "instructions": instructions, "brief": context})
        except ProviderFailure as exc:
            failure = ProviderFailure(exc.code, retry_after=exc.retry_after)
            raise LessonError(f"needs_review: {self.name}: {exc.code}") from failure
        if not isinstance(result, dict):
            raise LessonError("invalid provider result")
        if task == "plan":
            if set(result) - {"markdown", "figures"}:
                raise LessonError("unexpected plan fields")
            return result
        if result.get("id") != episode["id"] or result.get("language") != brief["language"]:
            raise LessonError("model changed episode ID or language")
        if not isinstance(result.get("slides"), list) or not all(isinstance(s, dict) for s in result["slides"]):
            raise LessonError("invalid provider slides")
        if not isinstance(result.get("youtube"), dict):
            raise LessonError("invalid provider metadata")
        for slide in result["slides"]:
            if slide.keys() & {"verification", "verified", "signed_off", "approved", "rights_basis"}:
                raise LessonError("model attempted to supply human decisions")
            if not isinstance(slide.get("say"), list):
                raise LessonError("invalid narration")
        if result.keys() - {"id", "slug", "language", "title", "theme", "labels", "header", "thumb",
                            "youtube", "slides", "meta", "translit"}:
            raise LessonError("unexpected model lesson fields")
        result["meta"] = {"provider": self.name, "model": client.model or "cli-default", "task": task}
        return result


def check_keys(lesson: Lesson, root: Path) -> None:
    from vlp.lessons.lesson import accepted_answers
    from vlp.sources import answer_keys

    for i, slide in lesson.questions():
        items = lesson.items(slide)
        reveal = next((j for j, item in enumerate(items) if "ans" in item.cues), 0)
        if not any(isinstance(item, Pause) and item.timer and item.duration > 0 for item in items[:reveal]):
            raise LessonError(f"slide {i} requires a thinking timer before answer reveal")
        ref = slide.get("question_ref")
        if ref is None:
            continue
        ans_list = accepted_answers(slide)
        if (not isinstance(ref, dict) or not isinstance(ref.get("key"), str)
                or not re.fullmatch(r"(?:[\w-]+/){4}[0-9]{4}-[\w-]+", ref["key"])
                or type(ref.get("q")) is not int or ref["q"] < 1 or not ans_list):
            raise LessonError(f"invalid question reference on slide {i}")
        if len(ans_list) == 1:
            question = Question(slide.get("id", ""), ref["key"], ref["q"], slide.get("q", ""),
                                tuple(slide["options"]), lesson.language)
            result = resolve_answer(root, question)
            if result.answer != ans_list[0]:
                raise KeyReviewRequired(f"needs_review: slide {i} requires an unambiguous official key match", result)
        else:
            check = answer_keys.check_slide(root, slide)
            if check.status != "match":
                q_obj = Question(slide.get("id", ""), ref["key"], ref["q"], slide.get("q", ""),
                                 tuple(slide["options"]), lesson.language)
                res = AnswerResolution(q_obj, None, check.detail)
                raise KeyReviewRequired(f"needs_review: slide {i} requires an unambiguous official key match", res)
