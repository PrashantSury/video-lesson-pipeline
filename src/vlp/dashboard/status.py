"""Pure dashboard status mapping for persisted episode inputs."""

from typing import Any

_VOICE_PROVIDERS = {"edge", "google", "elevenlabs", "silent"}


def validated_render_provenance(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    providers = value.get("tts_providers")
    if (
        not isinstance(providers, list) or not providers
        or any(not isinstance(item, str) or item not in _VOICE_PROVIDERS for item in providers)
        or providers != sorted(set(providers))
        or value.get("tts_provider") != (providers[0] if len(providers) == 1 else "mixed")
        or not isinstance(value.get("preview_only"), bool)
        or value["preview_only"] != ("silent" in providers)
    ):
        return None
    return value


def derive_status(
    state: str | None,
    *,
    has_lesson: bool,
    source_readiness: str,
    source_required: bool = False,
    active_job: str | None = None,
    open_review: bool = False,
    draft: bool = False,
    plan_ready: bool = False,
    drift: bool | None = None,
    preview_only: bool = False,
    error: bool = False,
    blocked: bool = False,
) -> dict[str, str | bool | None]:
    if state == "uploaded":
        status, next_action = "Uploaded", "No further action; uploaded episodes are frozen"
    elif error:
        status, next_action = "Failed or action required", "Inspect the error and retry safely"
    elif active_job:
        status, next_action = "In progress", "Monitor the active job"
    elif source_readiness == "processing" and not has_lesson:
        status, next_action = "Sources processing", "Wait for source indexing"
    elif preview_only and state in {"rendered", "qa_passed", "approved"}:
        status = "Preview only"
        next_action = (
            "Run QA; this preview cannot be approved or uploaded"
            if state == "rendered" else "Re-render with a publishable voice before approval"
        )
    elif state == "approved":
        if drift is False:
            status, next_action = "Approved", "No dashboard action; human upload gate remains"
        else:
            status, next_action = "Failed or action required", "Re-run review and QA after checking lesson drift"
    elif state == "qa_passed":
        status, next_action = "Needs approval", "Human signoff and approval are required"
    elif state == "rendered":
        status, next_action = "Needs QA", "Run QA"
    elif draft:
        status = "Needs content"
        next_action = "Fill in the draft's TODO parts and remove its draft flag, then resume its batch"
    elif blocked and not has_lesson:
        status, next_action = "Needs input", "Add the missing template input shown below, then build the lesson"
    elif plan_ready and not has_lesson:
        status, next_action = "Needs lesson", "Generate a lesson from the saved slide plan"
    elif open_review or state == "scripted":
        status, next_action = "Needs review", "Review the lesson and its open review items"
    elif has_lesson:
        status, next_action = "Ready to render", "Render the lesson"
    elif source_readiness == "failed":
        status, next_action = "Failed or action required", "Retry source processing or inspect its error"
    elif source_readiness == "unknown":
        status, next_action = "Failed or action required", "Check local source-index availability"
    elif source_required and source_readiness == "missing":
        status, next_action = "Needs sources", "Add and index required source PDFs"
    else:
        status, next_action = "Needs lesson", "Create or add a lesson"
    return {
        "display_status": status,
        "source_readiness": source_readiness,
        "next_action": next_action,
        "preview_only": preview_only,
    }
