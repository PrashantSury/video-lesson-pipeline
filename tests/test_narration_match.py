from vlp.figures.figure_quality import mismatch
from vlp.lessons.lesson import Speech, parse_say


def test_wrong_stanza():
    info = dict(extracted_text="थेंब थेंब पाऊस आला मातीला सुगंध आला", lines=[{}])
    wrong = "चांदणे पडले अंगणात तारे चमकले निळ्या नभात"
    assert mismatch(info, "reading", wrong)
    assert not mismatch(info, "diagram", wrong)
    assert not mismatch(info, "translation", wrong)
    assert not mismatch(info, "reading", "A raindrop falls upon a green leaf")
    assert not mismatch(info, "reading", "एक दोन")
    assert not mismatch(dict(info, lines=[{"confidence": 40}]), "reading", wrong)
    assert not mismatch(dict(info, extracted_text="�" + info["extracted_text"]), "reading", wrong)


def test_purpose_and_original_speech():
    info = dict(extracted_text="A raindrop falls upon a green leaf beside the river", lines=[{}])
    assert not mismatch(info, "explanation", "थेंब पडल्यावर पान वाकते आणि पुन्हा वर येते")
    items = parse_say(["@l1 ex:A RAINDROP, falls!", {"text": "upon a green leaf."}], "en")
    speech = " ".join(i.text for i in items if isinstance(i, Speech))
    assert not mismatch(info, "reading", speech)
    other = "Green hills rise near distant towns where many birds fly"
    assert mismatch(info, "reading", other)
    assert not mismatch(info, "explanation", other)
    assert not mismatch(info, "reference", other)
    assert mismatch(info, "reference", other.replace("Green", "Blue"))
