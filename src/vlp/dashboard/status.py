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
    voice_unrecorded: bool = False,
) -> dict[str, str | bool | None]:
    """One plain status and one next step for a lesson row.

    voice_unrecorded: the video passed QA before renders recorded which voice they used. That is not
    a failure; the video only needs to be made again with the real voice before it can be approved.
    """
    if state == "uploaded":
        status, next_action = "Uploaded", "Nothing to do. Uploaded videos are left unchanged"
    elif error:
        status, next_action = "Failed or action required", "Read the reason shown, fix it, then try again"
    elif active_job:
        status, next_action = "In progress", "Wait. The Planner updates by itself"
    elif source_readiness == "processing" and not has_lesson:
        status, next_action = "Sources processing", "Wait for the PDFs to finish processing"
    elif preview_only and state in {"rendered", "qa_passed", "approved"}:
        status = "Preview only"
        next_action = (
            "Run QA; this preview cannot be approved or uploaded"
            if state == "rendered" else
            "Select it and press Make videos with the real voice. A silent preview cannot be approved"
        )
    elif voice_unrecorded and state == "qa_passed":
        status = "Needs a real-voice video"
        next_action = (
            "This older video has no voice record, so it cannot be approved. "
            "Select it and press Make videos with the real voice"
        )
    elif state == "approved":
        if drift is False:
            status, next_action = "Approved", "Approved. Uploading is a separate step, private or unlisted only"
        else:
            status, next_action = "Failed or action required", "The lesson changed after approval. Make the video again"
    elif state == "qa_passed":
        status, next_action = "Needs approval", "Watch the video, then sign off and approve it (see How to approve)"
    elif state == "rendered":
        status, next_action = "Needs QA", "Select it and press Make videos to run the quality check"
    elif draft:
        status = "Needs content"
        next_action = "Press Finish lesson, fill in the form and save it"
    elif blocked and not has_lesson:
        status, next_action = "Needs input", "Add the missing input shown below, then build the lesson"
    elif plan_ready and not has_lesson:
        status, next_action = "Needs lesson", "Build the lesson from its saved slide plan"
    elif open_review:
        status, next_action = "Needs review", "Check the open review items, then sign them off (see How to approve)"
    elif state == "scripted":
        status, next_action = "Needs review", "Select it and press Make videos. It is reviewed automatically"
    elif has_lesson:
        status, next_action = "Ready to render", "Press Check lesson, then select it and press Make videos"
    elif source_readiness == "failed":
        status, next_action = "Failed or action required", "Retry source processing or inspect its error"
    elif source_readiness == "unknown":
        status, next_action = "Failed or action required", "Check local source-index availability"
    elif source_required and source_readiness == "missing":
        status, next_action = "Needs sources", "Add and index required source PDFs"
    else:
        status, next_action = "Needs lesson", "Choose I'll write it myself or Build it from a template file"
    return {
        "display_status": status,
        "source_readiness": source_readiness,
        "next_action": next_action,
        "preview_only": preview_only,
    }
