"""Config-driven teaching-style registry and semantic scene guidance (VLP 2.0 Batch B).

Separates *teaching style* (delivery & beat structure) from *visual theme* (colors/fonts),
*concept strategy* (pedagogical sequence), and *depth profile* (pacing/budget).

Styles genuinely change teaching structure, narration framing, visual layout family,
animation cue behavior, and solving-guidance order — never just theme colors.

Local-first and deterministic: zero AI generation, zero new dependencies, and honest
reporting of deferred/unsupported capabilities (e.g. HyperFrames, Whisper, custom characters).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

RevealMode = Literal["step_by_step", "example_first", "prompt_then_reveal", "staged_hints"]
VisualRole = Literal["diagram_lead", "minimal_prompt", "scenario_card", "comparison_lead"]


@dataclass(frozen=True)
class DeliveryPolicy:
    """Shared cross-engine contract describing how a teaching style should be delivered."""

    thinking_pause_sec: float
    speech_rate_offset: str
    reveal_mode: RevealMode
    visual_role: VisualRole
    required_qa_checks: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "thinking_pause_sec": self.thinking_pause_sec,
            "speech_rate_offset": self.speech_rate_offset,
            "reveal_mode": self.reveal_mode,
            "visual_role": self.visual_role,
            "required_qa_checks": list(self.required_qa_checks),
        }

DEFERRED_CAPABILITIES: dict[str, str] = {
    "hyperframes": (
        "Optional V2-D6 adapter (Apache-2.0): subject-aware for languages/storytelling; "
        "requires Node >= 22.19.0 + Chrome + CLI, falls back automatically to pillow_ffmpeg."
    ),
    "manim": (
        "Optional V2-D6 adapter (MIT): subject-aware for math/geometry/IQ motion clips; "
        "requires 'manim' package, falls back automatically to pillow_ffmpeg."
    ),
    "whisper_asr": "Deferred pending local ASR evaluation approval; keeping human listening review.",
    "ai_illustrations": "Disabled by VLP local-first policy; using vector diagrams, pair cards, and verified textbook crops.",
    "custom_characters": "Reusable character packs are not configured in this project; using iconographic callouts.",
}


@dataclass(frozen=True)
class TeachingStyle:
    style_id: str
    label: str
    label_mr: str
    description: str
    compatible_subjects: tuple[str, ...]
    concept_layout: str
    examples_layout: str
    mistake_layout: str
    practice_layout: str
    revision_layout: str
    solving_guidance_first: bool
    include_practice: bool
    include_revision: bool
    stage_order: tuple[str, ...]
    narration_lead_mr: dict[str, str]
    narration_lead_en: dict[str, str]
    capabilities_required: tuple[str, ...]
    delivery_policy: DeliveryPolicy
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "style_id": self.style_id,
            "label": self.label,
            "label_mr": self.label_mr,
            "description": self.description,
            "compatible_subjects": list(self.compatible_subjects),
            "layouts": {
                "concept": self.concept_layout,
                "examples": self.examples_layout,
                "common_mistake": self.mistake_layout,
                "practice": self.practice_layout,
                "revision": self.revision_layout,
            },
            "solving_guidance_first": self.solving_guidance_first,
            "include_practice": self.include_practice,
            "include_revision": self.include_revision,
            "stage_order": list(self.stage_order),
            "capabilities_required": list(self.capabilities_required),
            "delivery_policy": self.delivery_policy.to_dict(),
            "notes": self.notes,
        }


_ALL_SUBJECTS = ("marathi", "english", "mathematics", "iq", "science")

TEACHING_STYLES: dict[str, TeachingStyle] = {
    "whiteboard": TeachingStyle(
        style_id="whiteboard",
        label="Whiteboard Step-by-Step",
        label_mr="फळ्यावर टप्प्याटप्प्याने",
        description=(
            "Structured teacher explanation with progressive point reveals, worked examples, "
            "trap warning, MCQ walkthrough, practice, and recap."
        ),
        compatible_subjects=_ALL_SUBJECTS,
        concept_layout="split_callout",
        examples_layout="pair_card_grid",
        mistake_layout="exam_trap_callout",
        practice_layout="split_callout",
        revision_layout="takeaway_checklist",
        solving_guidance_first=True,
        include_practice=True,
        include_revision=True,
        stage_order=("concept", "examples", "common_mistake", "mcq", "practice", "revision"),
        narration_lead_mr={
            "concept": "आज आपण ही संकल्पना टप्प्याटप्प्याने समजून घेऊया.",
            "examples": "आता काही नेमकी उदाहरणे पाहूया.",
            "common_mistake": "इथे विद्यार्थी कोणती सामान्य चूक करतात ते पाहूया.",
            "practice": "आता तुम्ही स्वतः प्रयत्न करा.",
            "revision": "चला, मुख्य मुद्दे पटकन उजळणी करूया.",
        },
        narration_lead_en={
            "concept": "Let us break this concept down step by step.",
            "examples": "Now let us work through clear examples.",
            "common_mistake": "Watch out for this common mistake.",
            "practice": "Now try this one on your own.",
            "revision": "Let us quickly recap the key points.",
        },
        capabilities_required=("progressive_reveals", "cue_bindings", "mcq_walkthrough"),
        delivery_policy=DeliveryPolicy(
            thinking_pause_sec=3.0,
            speech_rate_offset="+0%",
            reveal_mode="step_by_step",
            visual_role="diagram_lead",
            required_qa_checks=("worked_example", "common_mistake"),
        ),
    ),
    "visual_concept": TeachingStyle(
        style_id="visual_concept",
        label="Visual Concept Learning",
        label_mr="दृश्य संकल्पना शिक्षण",
        description=(
            "Leads with visual comparisons, pair-card grids, diagrams, and callout anchors "
            "before reinforcing rules and practice."
        ),
        compatible_subjects=_ALL_SUBJECTS,
        concept_layout="split_callout",
        examples_layout="pair_card_grid",
        mistake_layout="exam_trap_callout",
        practice_layout="split_callout",
        revision_layout="takeaway_checklist",
        solving_guidance_first=True,
        include_practice=True,
        include_revision=True,
        stage_order=("examples", "concept", "common_mistake", "mcq", "practice", "revision"),
        narration_lead_mr={
            "examples": "प्रथम स्क्रीनवरील जोड्या आणि नमुने नीट पहा.",
            "concept": "या उदाहरणांतून कोणता मुख्य नियम दिसतो ते पाहूया.",
            "common_mistake": "चित्रात किंवा जोड्यांमध्ये ही गल्लत टाळा.",
            "practice": "आता या दृश्यावरून उत्तर स्वतः शोधा.",
            "revision": "मुख्य दृश्य नियम पुन्हा एकदा लक्षात ठेवा.",
        },
        narration_lead_en={
            "examples": "First look closely at the visual pairs and patterns.",
            "concept": "From these examples, here is the core rule.",
            "common_mistake": "Avoid this visual mix-up in the exam.",
            "practice": "Use the visual pattern to solve this yourself.",
            "revision": "Lock in these visual takeaways.",
        },
        capabilities_required=("pair_card_grid", "contextual_layouts", "cue_bindings"),
        delivery_policy=DeliveryPolicy(
            thinking_pause_sec=3.0,
            speech_rate_offset="-5%",
            reveal_mode="example_first",
            visual_role="comparison_lead",
            required_qa_checks=("worked_example", "visual_anchor"),
        ),
    ),
    "storytelling": TeachingStyle(
        style_id="storytelling",
        label="Storytelling & Relatable Context",
        label_mr="गोष्टीतून व दैनंदिन संदर्भातून",
        description=(
            "Frames the concept with relatable everyday context, contrasts, and memorable "
            "mistake warnings before exam practice."
        ),
        compatible_subjects=("marathi", "english", "science", "mathematics"),
        concept_layout="split_callout",
        examples_layout="pair_card_grid",
        mistake_layout="exam_trap_callout",
        practice_layout="split_callout",
        revision_layout="takeaway_checklist",
        solving_guidance_first=True,
        include_practice=True,
        include_revision=True,
        stage_order=("concept", "examples", "common_mistake", "mcq", "practice", "revision"),
        narration_lead_mr={
            "concept": "एका दैनंदिन प्रसंगातून ही संकल्पना सहज लक्षात ठेवूया.",
            "examples": "दैनंदिन आयुष्यातील ही सोपी उदाहरणे पहा.",
            "common_mistake": "अनेकदा या प्रसंगात विद्यार्थी गोंधळतात.",
            "practice": "आता हाच नियम तुमच्या पद्धतीने वापरून पहा.",
            "revision": "आजची छोटी गोष्ट आणि मुख्य धडा लक्षात ठेवा.",
        },
        narration_lead_en={
            "concept": "Let us remember this concept through an everyday scenario.",
            "examples": "See how this idea appears in real examples.",
            "common_mistake": "Here is where learners often get tripped up.",
            "practice": "Now apply this idea in a quick challenge.",
            "revision": "Keep these key takeaways in mind.",
        },
        capabilities_required=("progressive_reveals", "cue_bindings"),
        delivery_policy=DeliveryPolicy(
            thinking_pause_sec=2.5,
            speech_rate_offset="-5%",
            reveal_mode="step_by_step",
            visual_role="scenario_card",
            required_qa_checks=("worked_example",),
        ),
    ),
    "exam_coaching": TeachingStyle(
        style_id="exam_coaching",
        label="Exam Coaching & Strategy",
        label_mr="परीक्षा मार्गदर्शन व क्लृप्त्या",
        description=(
            "Emphasizes high-yield rules, frequent exam traps, solving method before answer "
            "reveal, and focused exam-ready revision."
        ),
        compatible_subjects=_ALL_SUBJECTS,
        concept_layout="split_callout",
        examples_layout="pair_card_grid",
        mistake_layout="exam_trap_callout",
        practice_layout="split_callout",
        revision_layout="takeaway_checklist",
        solving_guidance_first=True,
        include_practice=True,
        include_revision=True,
        stage_order=("concept", "common_mistake", "examples", "mcq", "practice", "revision"),
        narration_lead_mr={
            "concept": "परीक्षेत गुण मिळवण्यासाठी हा मुख्य नियम पक्का करा.",
            "common_mistake": "परीक्षेत वारंवार येणारी ही चूक आधीच समजून घ्या.",
            "examples": "आता परीक्षेच्या दृष्टीने महत्त्वाची उदाहरणे पाहूया.",
            "practice": "आता वेळेचे भान ठेवून स्वतः सोडवा.",
            "revision": "परीक्षेपूर्वी ही यादी नक्की तपासा.",
        },
        narration_lead_en={
            "concept": "Master this high-yield rule for the exam.",
            "common_mistake": "Spot this frequent exam trap before it costs marks.",
            "examples": "Walk through these exam-focused examples.",
            "practice": "Solve this within the thinking pause.",
            "revision": "Check off this exam-day checklist.",
        },
        capabilities_required=("mcq_walkthrough", "solving_guidance", "practice_pause"),
        delivery_policy=DeliveryPolicy(
            thinking_pause_sec=4.0,
            speech_rate_offset="+0%",
            reveal_mode="prompt_then_reveal",
            visual_role="comparison_lead",
            required_qa_checks=("common_mistake", "mcq_walkthrough"),
        ),
    ),
    "quiz": TeachingStyle(
        style_id="quiz",
        label="Quiz & Active Recall",
        label_mr="प्रश्नमंजुषा व सराव",
        description=(
            "Active-recall pacing with thinking pauses, solving guidance before reveal, "
            "concept debrief, and extra practice challenge."
        ),
        compatible_subjects=_ALL_SUBJECTS,
        concept_layout="split_callout",
        examples_layout="pair_card_grid",
        mistake_layout="exam_trap_callout",
        practice_layout="split_callout",
        revision_layout="takeaway_checklist",
        solving_guidance_first=True,
        include_practice=True,
        include_revision=True,
        stage_order=("concept", "mcq", "examples", "common_mistake", "practice", "revision"),
        narration_lead_mr={
            "concept": "पहिले थोडक्यात नियम आठवूया, मग थेट प्रश्न सोडवूया.",
            "examples": "आता आणखी उदाहरणातून सराव पक्का करूया.",
            "common_mistake": "या प्रश्नप्रकारात कोणता पर्याय फसवतो ते पहा.",
            "practice": "शेवटचे आव्हान — स्वतः उत्तर ठरवा.",
            "revision": "चला, आजच्या सरावाचा सारांश पाहूया.",
        },
        narration_lead_en={
            "concept": "Quick rule refresh before jumping into the quiz.",
            "examples": "Let us reinforce with more examples.",
            "common_mistake": "Watch out for the distractor trap here.",
            "practice": "Final quick challenge — pick your answer first.",
            "revision": "Quick summary of what we practiced.",
        },
        capabilities_required=("practice_pause", "mcq_walkthrough", "solving_guidance"),
        delivery_policy=DeliveryPolicy(
            thinking_pause_sec=6.0,
            speech_rate_offset="+0%",
            reveal_mode="prompt_then_reveal",
            visual_role="minimal_prompt",
            required_qa_checks=("thinking_pause", "mcq_walkthrough"),
        ),
    ),
    "contextual_hybrid": TeachingStyle(
        style_id="contextual_hybrid",
        label="Contextual Hybrid (Recommended Mix)",
        label_mr="संदर्भाधारित संमिश्र शैली",
        description=(
            "Combines relatable framing, visual pair-card examples, trap alert, guided MCQ "
            "solving before reveal, independent practice, and checklist revision."
        ),
        compatible_subjects=_ALL_SUBJECTS,
        concept_layout="split_callout",
        examples_layout="pair_card_grid",
        mistake_layout="exam_trap_callout",
        practice_layout="split_callout",
        revision_layout="takeaway_checklist",
        solving_guidance_first=True,
        include_practice=True,
        include_revision=True,
        stage_order=("concept", "examples", "common_mistake", "mcq", "practice", "revision"),
        narration_lead_mr={
            "concept": "एक सोपा प्रश्न मनात ठेवा — या संकल्पनेचा मूळ नियम नेमका काय आहे? चला शोधूया.",
            "examples": "आता प्रत्यक्ष उदाहरणातून हा नियम कसा लागू होतो ते पाहूया.",
            "common_mistake": "इथे परीक्षेत होणारी चूक आधीच टाळूया.",
            "practice": "आता तुम्ही स्वतः सोडवून पहा.",
            "revision": "चला, आज शिकलेले महत्त्वाचे मुद्दे पटकन लक्षात ठेवूया.",
        },
        narration_lead_en={
            "concept": "Let us combine the core idea, visual examples, and exam strategy.",
            "examples": "See how each example illustrates the concept clearly.",
            "common_mistake": "Catch this common exam trap early.",
            "practice": "Your turn — try solving this during the pause.",
            "revision": "Here is your quick revision checklist.",
        },
        capabilities_required=("progressive_reveals", "pair_card_grid", "mcq_walkthrough", "practice_pause", "cue_bindings"),
        delivery_policy=DeliveryPolicy(
            thinking_pause_sec=4.0,
            speech_rate_offset="+0%",
            reveal_mode="step_by_step",
            visual_role="diagram_lead",
            required_qa_checks=("worked_example", "common_mistake"),
        ),
    ),
}

DEFAULT_STYLE_ID = "contextual_hybrid"


class TeachingStyleError(ValueError):
    """Raised when an unsupported teaching style ID is requested explicitly."""


def list_teaching_styles() -> list[dict[str, Any]]:
    """Return all supported teaching styles in a stable, UI-ready order."""
    order = ("contextual_hybrid", "whiteboard", "visual_concept", "storytelling", "exam_coaching", "quiz")
    return [TEACHING_STYLES[sid].to_dict() for sid in order if sid in TEACHING_STYLES]


# Profile keys follow the learner's class, including Class 5 for JNVST entry to VI.
# These are teaching preferences, independent of official marking rules.
_FOUNDATION = {"maths": "whiteboard", "english": "storytelling", "marathi": "storytelling"}
EXAM_STYLE_DEFAULTS = {
    ("msce-scholarship", "class-4"): _FOUNDATION,
    ("jnvst", "class-5"): _FOUNDATION,
    ("msce-scholarship", "class-7"): dict.fromkeys(("maths", "english", "marathi", "iq"), "exam_coaching"),
}


def recommend_teaching_style(
    *,
    subject: str = "",
    concept_family: str = "",
    objective_title: str = "",
    source_mode: str = "",
    language: str = "mr",
    exam: str = "",
    class_level: str = "",
) -> dict[str, Any]:
    """Deterministically recommend a teaching style for a syllabus objective.

    ``exam`` and ``class_level`` select a default for a known learner profile;
    when omitted (or unmapped), existing subject/concept rules remain the fallback.
    """
    _exam_key = exam.strip().lower()
    _class_key = class_level.strip().lower()
    subj = subject.strip().lower()
    fam = concept_family.strip().lower()
    title = objective_title.strip().lower()

    grade = f"class-{_class_key}" if _class_key.isdecimal() else _class_key
    defaults = EXAM_STYLE_DEFAULTS.get((_exam_key, grade), {})
    preferred = defaults.get("maths" if subj == "mathematics" else subj)

    if preferred:
        recommended = preferred
        reason = f"{_exam_key} {grade} default for {subj}: {preferred}."
    elif subj == "iq" or fam in {"series", "classification", "analogy", "spatial_reasoning"}:
        recommended = "visual_concept"
        reason = "Pattern and reasoning objectives benefit from visual-first comparison before rule summary."
    elif " विरुद्ध" in f" {title}" or "समानार्थी" in title or "word" in fam or "vocab" in fam or "antonym" in title:
        recommended = "contextual_hybrid"
        reason = (
            "Vocabulary objectives work best with visual word-pair examples, trap warning, "
            "MCQ walkthrough, and active recall."
        )
    elif subj in {"mathematics", "maths"} or fam in {"arithmetic", "geometry", "measurement", "word_problems"}:
        recommended = "whiteboard"
        reason = "Mathematics objectives benefit from step-by-step whiteboard derivation and guided practice."
    elif "कविता" in title or "उतारा" in title or "संवाद" in title or "comprehension" in fam or "poem" in fam:
        recommended = "storytelling"
        reason = "Comprehension and literature objectives benefit from contextual storytelling framing."
    elif source_mode == "syllabus_based" or "grammar" in fam or "व्याकरण" in title:
        recommended = "exam_coaching"
        reason = "Rule-heavy exam objectives benefit from high-yield rules, frequent traps, and solving strategy first."
    else:
        recommended = DEFAULT_STYLE_ID
        reason = (
            "Balanced hybrid structure combining concept, visual examples, common mistake, "
            "MCQ walkthrough, practice, and recap."
        )

    compatible: list[str] = []
    unsupported: list[dict[str, str]] = []
    for sid, style in TEACHING_STYLES.items():
        if not subj or subj in style.compatible_subjects or (subj == "maths" and "mathematics" in style.compatible_subjects):
            compatible.append(sid)
        else:
            unsupported.append({
                "style_id": sid,
                "reason": f"Style '{sid}' is not configured for subject '{subject}'.",
            })

    return {
        "recommended_style": recommended,
        "reason": reason,
        "compatible_styles": compatible,
        "unsupported_styles": unsupported,
        "deferred_capabilities": dict(DEFERRED_CAPABILITIES),
        "language": language,
        "exam": _exam_key,
        "class_level": _class_key,
        "delivery_policy": TEACHING_STYLES[recommended].delivery_policy.to_dict(),
    }


def resolve_teaching_style(
    style_id: str | None,
    *,
    subject: str = "",
    concept_family: str = "",
    objective_title: str = "",
    source_mode: str = "",
    language: str = "mr",
    exam: str = "",
    class_level: str = "",
) -> tuple[TeachingStyle, dict[str, Any]]:
    """Resolve an explicit style override or 'auto' recommendation.

    Raises TeachingStyleError on unknown style IDs instead of silently falling back.
    """
    rec = recommend_teaching_style(
        subject=subject,
        concept_family=concept_family,
        objective_title=objective_title,
        source_mode=source_mode,
        language=language,
        exam=exam,
        class_level=class_level,
    )
    requested = (style_id or "auto").strip().lower()
    if not requested or requested == "auto":
        chosen_id = str(rec["recommended_style"])
        return TEACHING_STYLES[chosen_id], {**rec, "selected_style": chosen_id, "auto_selected": True}
    if requested not in TEACHING_STYLES:
        valid = ", ".join(sorted(TEACHING_STYLES))
        raise TeachingStyleError(f"Unknown teaching style '{style_id}'. Supported styles: auto, {valid}.")
    chosen = TEACHING_STYLES[requested]
    return chosen, {
        **rec,
        "selected_style": requested,
        "auto_selected": False,
        "delivery_policy": chosen.delivery_policy.to_dict(),
    }
