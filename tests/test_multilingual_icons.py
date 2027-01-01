from pathlib import Path

from vlp.config import Project
from vlp.lessons.lesson import Lesson
from vlp.render.compositor import Compositor
from vlp.render.icons import ICON_KEYS, draw_icon, reading_focus, reading_icons, resolve_step_icon, resolve_word_icon
from vlp.visuals.visual_asset_router import apply_visual_asset_selection, auto_source_flow_diagram


def test_icon_library_names_and_context() -> None:
    assert len(set(ICON_KEYS)) == len(ICON_KEYS) >= 1500
    assert resolve_word_icon("सफरचंद") == resolve_word_icon("apple") == resolve_word_icon("सेब") == "fluent_red_apple"
    assert reading_icons("हत्ती आणि गाय") == ["fluent_elephant", "fluent_cow"]
    assert reading_icons("The answer is four.") == []
    assert reading_icons("जखमी निळा पक्षी") == ["bird_injured"]
    assert reading_icons("The injured blue bird") == ["bird_injured"]
    assert reading_icons("घायल पक्षी") == ["bird_injured"]
    assert reading_icons("पक्षी जखमी नाही.") == ["bird"]
    assert reading_icons("पेड़ पर पक्षी बैठा है।") == ["bird_resting", "tree"]
    assert reading_icons("पक्षी झाडावर बसला.") == ["bird_resting", "tree"]
    assert reading_icons("नंतर पक्षी उडाला.") == ["bird_flying"]
    assert len({draw_icon(k, 96).tobytes() for k in ("bird", "bird_injured", "bird_flying", "bird_resting")}) == 4


def test_full_passage_assigns_distinct_contextual_icons_without_flooding() -> None:
    spec = auto_source_flow_diagram({
        "stage": "source_material",
        "body": [
            "गव्हा-तांदळाचे थोडे दाणे खाण्यासाठी टोपलीत ठेवले.",
            "खाऊन-पिऊन तो पक्षी दुसऱ्या दिवशी थोडा तरतरीत झाला.",
            "हे पाहून आईने कौतुकाने त्या पक्ष्याला भिजवलेली डाळ खायला दिली.",
            "त्याला ती फारच आवडली.",
        ],
    }, language="mr")
    assert spec is not None
    assert spec["title"] == "मुख्य क्रम"
    assert spec["node_icons"] == [["fluent_sheaf_of_rice"], ["bird"], ["fluent_beans"], []]


def test_filtered_lines_keep_original_cue_numbers() -> None:
    spec = auto_source_flow_diagram({
        "stage": "source_material",
        "body": ["Hi", "At the very end of the garden we saw an injured bird.", "The bird flew."],
    }, language="en")
    assert spec and spec["node_cues"] == ["b2", "b3"]
    assert spec["node_icons"] == [["bird_injured"], ["bird_flying"]]


def test_incidental_words_do_not_fill_readings_with_icons() -> None:
    lines = ["The boy saw the tree near the house.", "A girl walked to school."]
    assert reading_focus(lines) == {}
    assert auto_source_flow_diagram({"stage": "source_material", "body": lines}, language="en") is None
    assert reading_focus(["The girl found an injured bird.", "The injured bird needed water."]) == {0: "bird_injured"}
    assert resolve_step_icon("Two plus three") is None
    assert resolve_word_icon("The bus was late") is None
    assert resolve_word_icon("red apple") == "fluent_red_apple"


def test_unregistered_series_renders_cued_art(tmp_path: Path) -> None:
    slides = [{"id": "story", "kind": "text", "stage": "source_material", "heading": "The bird",
               "body": ["The boy saw an injured bird.", "The bird flew away."],
               "visual_intent": {"layout_family": "split_callout"}}]
    result = apply_visual_asset_selection(slides, template={}, subject="future_subject", language="en")
    assert result["icon_keys"] == ["bird_injured", "bird_flying"]
    lesson = Lesson(tmp_path / "demo.json", {"language": "en", "labels": {"kinds": {}}, "slides": slides})
    comp = Compositor(lesson, Project.find().style(), "chai_light")
    scene = comp.build_slide(0, {"start": 0, "end": 8, "cues": {"b1": 0, "b2": 4}, "timers": []})
    panel = next(e for e in scene.elements if e.name == "v2-diagram")
    assert panel.variant and panel.variant(1, scene.cues) == 1 and panel.variant(5, scene.cues) == 2
    box = (int(panel.x), int(panel.y), 1810, 990)
    before, after = [comp.frame(scene, t).crop(box) for t in (2, 6)]
    assert before.tobytes() != after.tobytes()
    lower_row = (80, 390, 480, 495)
    assert panel.image(1).crop(lower_row).tobytes() != panel.image(2).crop(lower_row).tobytes()
    assert not comp.report.overflow and not comp.report.missing_glyphs


def test_vocabulary_grid_draws_translated_nouns(tmp_path: Path) -> None:
    slides = [{"id": "words", "kind": "steps", "stage": "examples", "heading": "Nature",
               "rows": [{"pair": ["Peacock", "मोर"]}, {"pair": ["Elephant", "हत्ती"]}],
               "visual_intent": {"layout_family": "vocab_card_grid"}}]
    plan = apply_visual_asset_selection(slides, template={}, subject="English", language="mr")
    assert plan["icon_keys"] == ["fluent_peacock", "fluent_elephant"]
    comp = Compositor(Lesson(tmp_path / "vocab.json", {"slides": slides, "labels": {"kinds": {}}}),
                      Project.find().style(), "chai_hybrid")
    scene = comp.build_slide(0, {"start": 0, "end": 4, "cues": {"r1": 0, "r2": 1}, "timers": []})
    row = next(e for e in scene.elements if e.name == "r1").image(0)
    assert len(row.crop((row.width - 136, 51, row.width - 28, 159)).getcolors(65536) or []) > 60
    assert not comp.report.overflow
