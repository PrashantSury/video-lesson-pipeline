"""One reconciled pipeline effect per graph invocation."""

from collections.abc import Callable
from typing import Any, NotRequired, TypedDict

from vlp.config import ConfigError
from vlp.dashboard.status import validated_render_provenance
from vlp.lessons.lesson import LessonError
from vlp.manifest import StateError
from vlp.orchestrator.recovery import classify, decide, diagnostics
from vlp.orchestrator.repairs import inputs, repair_hook
from vlp.pipeline import Pipeline
from vlp.script.contract import ProviderFailure
from vlp.script.hybrid import check_keys
from vlp.util import atomic_write_json, read_json, sha256_file, sha256_json


class State(TypedDict):
    episode: str
    stage: str
    digest: str
    status: str
    reason: str | None
    retry_after: NotRequired[float | None]


def reconcile(pipe: Pipeline, name: str) -> State:
    out = pipe.ep_dir(name)
    with pipe.store.open() as store:
        ep = store.episode(name)
        hashes = ep.data["hashes"]

        def choice(stage: str, status: str = "queued", reason: str | None = None) -> State:
            source = inputs(pipe, name) if stage == "script" and status == "queued" else None
            if stage == "validate":
                source = sha256_file(pipe.series.lesson_path(name))
            return State(episode=name, stage=stage, status=status, reason=reason, digest=sha256_json([hashes, source]))

        if ep.at_least("approved") or ep.data.get("upload"):
            return choice("stop", "skipped", "PROTECTED")
        if not ep.imported:
            from vlp.lessons import exam_lesson

            path = pipe.series.lesson_path(name)
            if not path.is_file():
                if ep.state != "planned":
                    return choice("script", "needs_input", "MISSING_LESSON")
                return choice("script")
            lesson = pipe.lesson(name)
            if (lesson.data.get("meta") or {}).get("status") == "draft":
                return choice("script", "needs_input", "DRAFT")
            if exam_lesson.needs_regeneration(pipe.series, name):
                if ep.state != "planned":
                    ep.rollback("planned", "textbook or profile changed")
                return choice("script")
            if ep.state == "planned":
                return choice("validate")
        pipe.sync(ep)
        if not ep.imported and ep.at_least("reviewed"):
            try:
                check_keys(pipe.lesson(name), pipe.series.sources_root)
            except LessonError as exc:
                ep.rollback("scripted", "answer verification required")
                return choice("review", "needs_input", classify("review", exc).code)
            if not (out / "review.md").is_file():
                ep.rollback("scripted", "missing review")
        if not ep.imported and pipe.tts_provider not in (None, "silent") and ep.at_least("rendered"):
            # A silent (or unrecorded) render can never be approved. A real-voice run renders it again.
            provenance = validated_render_provenance(ep.data.get("render_provenance"))
            if provenance is None or provenance["preview_only"]:
                ep.rollback("reviewed", "re-render with a real voice")
        if not ep.imported and ep.at_least("rendered") and hashes.get("render"):
            try:
                render_key = pipe._plan(name)["key"]
            except (ConfigError, LessonError, StateError):
                render_key = None
            if render_key and hashes.get("render") != render_key:
                ep.rollback("reviewed", "render configuration changed")
        if ep.at_least("rendered"):
            video = out / "final.mp4"
            if not video.is_file() or sha256_file(video) != hashes.get("video"):
                return choice("qa", "needs_input", "CHECK_VIDEO")
            report = out / "qa.json"
            if ep.state == "qa_passed" and (not report.exists() or sha256_json(read_json(report)) != hashes.get("qa")):
                ep.rollback("rendered", "missing or changed QA report")
        if ep.imported and not ep.at_least("rendered"):
            return choice("qa", "needs_input", "REIMPORT")
        return choice({"scripted": "review", "reviewed": "render", "rendered": "qa", "qa_passed": "preview"}[ep.state])


def preview(pipe: Pipeline, name: str) -> None:
    out = pipe.ep_dir(name)
    meta = pipe._prepared_metadata(name)
    try:
        privacy = pipe.project.channel()["youtube"]["default_privacy"]
    except ConfigError:
        privacy = "private"
    if privacy != "unlisted":
        privacy = "private"
    with pipe.store.open(read_only=True) as store:
        ep = store.episode(name)
        if ep.state != "qa_passed":
            raise StateError("QA required")
        packet = {
            "episode": name,
            "needs_review": ep.open_review_items(),
            "hashes": ep.data["hashes"],
            "warnings": read_json(out / "qa.json").get("_warnings", []),
            "dry_run": {
                "title": meta["title"],
                "privacy": privacy,
                "files": {k: str(v.relative_to(pipe.project.root)) for k, v in pipe._files(name, meta).items()},
                "command": [
                    "vlp",
                    "--dry-run",
                    "upload",
                    "--privacy",
                    privacy,
                    "--series",
                    str(pipe.series.path.relative_to(pipe.project.root)),
                    name,
                ],
            },
        }
    atomic_write_json(out / "autopilot-review.json", packet)


def perform(pipe: Pipeline, state: State) -> dict[str, str]:
    name, stage = state["episode"], state["stage"]
    if stage == "script":
        from vlp.lessons import exam_lesson

        if exam_lesson.is_exam_prep_target(pipe.series, name):
            exam_lesson.build_exam_lesson(pipe.series, name)
        else:
            plan = pipe.series.lesson_path(name).with_suffix(".slide-plan.md")
            pipe.script(name, provider="template", offline=True, use_plan=plan.exists(), create_only=True)
    elif stage == "validate":
        pipe.script(name, provider="manual", offline=True)
    elif stage == "review":
        errors = pipe.review(name)["errors"]
        if errors:
            if all(e.startswith("text overflow in theme ") and ": hook title needs " in e for e in errors) and repair_hook(
                pipe, name
            ):
                return {}
            return diagnostics(errors).checkpoint()
        check_keys(pipe.lesson(name), pipe.series.sources_root)
    elif stage == "render":
        if pipe.tts_provider in ("google", "gemini", "grok"):
            if pipe._voice_override is not None:
                return {"status": "needs_input", "reason": "TTS_REQUIRED"}
        elif pipe.tts_provider not in ("edge", "silent"):
            return {"status": "needs_input", "reason": "TTS_REQUIRED"}
        pipe.render(name)
    elif stage == "qa":
        report = pipe.qa(name)
        if not report["_pass"]:
            failed = {k for k, v in report.items() if isinstance(v, dict) and v.get("pass") is False}
            if failed == {"no_text_overflow"}:
                problems = report["no_text_overflow"]["value"]
                if problems and all(p.get("where") == "hook title" for p in problems):
                    with pipe.store.open(read_only=True) as store:
                        imported = store.episode(name).imported
                    if not imported and repair_hook(pipe, name):
                        return {}
            return decide("QA_FAILED").checkpoint()
    elif stage == "preview":
        preview(pipe, name)
        return {"status": "ready_for_review"}
    return {}


def build(pipe: Pipeline, saver: Any, begin: Callable[[State], None]) -> Any:
    from langgraph.graph import END, START, StateGraph

    def select(state: State) -> State:
        try:
            return reconcile(pipe, state["episode"])
        except Exception as exc:
            result = classify("reconcile", exc).checkpoint()
            return {**state, "status": result["status"], "reason": result["reason"]}

    def execute(state: State) -> dict[str, Any]:
        begin(state)
        try:
            return perform(pipe, state)
        except Exception as exc:
            cause = exc.__cause__ or exc
            delay = cause.retry_after if isinstance(cause, ProviderFailure) else None
            return {**classify(state["stage"], exc).checkpoint(), "retry_after": delay}

    graph = StateGraph(State)
    graph.add_node("reconcile", select)
    graph.add_edge(START, "reconcile")
    stages = ("script", "validate", "review", "render", "qa", "preview")
    for stage in stages:
        graph.add_node(stage, execute)
        graph.add_edge(stage, END)
    graph.add_conditional_edges("reconcile", lambda s: s["stage"] if s["status"] == "queued" else END, [*stages, END])
    return graph.compile(checkpointer=saver)
