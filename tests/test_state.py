from pathlib import Path

import pytest

from vlp.manifest import StateError, StateStore


def _ep(tmp_path: Path):
    store = StateStore(tmp_path)
    with store.open():
        pass
    return store, store.episode("e1")


def walk_to_qa(ep):
    ep.advance("scripted", lesson="L")
    ep.advance("reviewed")
    ep.advance("rendered", video="V")
    ep.advance("qa_passed")


def test_states_advance_one_step_only(tmp_path):
    _, ep = _ep(tmp_path)
    assert ep.state == "planned"
    with pytest.raises(StateError):
        ep.advance("rendered")
    walk_to_qa(ep)
    assert ep.state == "qa_passed"


def test_approved_and_uploaded_need_their_own_methods(tmp_path):
    _, ep = _ep(tmp_path)
    walk_to_qa(ep)
    with pytest.raises(StateError):
        ep.advance("approved")
    with pytest.raises(StateError):
        ep.advance("uploaded")


def test_approval_gate(tmp_path):
    _, ep = _ep(tmp_path)
    ep.advance("scripted", lesson="L")
    with pytest.raises(StateError, match="only a qa_passed"):
        ep.approve("Prashant", "V", "L")
    ep.advance("reviewed")
    ep.advance("rendered", video="V")
    ep.advance("qa_passed")
    with pytest.raises(StateError, match="name a person"):
        ep.approve(" ", "V", "L")
    with pytest.raises(StateError, match="video changed"):
        ep.approve("Prashant", "OTHER", "L")
    with pytest.raises(StateError, match="lesson changed"):
        ep.approve("Prashant", "V", "OTHER")
    ep.approve("Prashant", "V", "L")
    assert ep.state == "approved"
    ep.require_uploadable("V")
    with pytest.raises(StateError):
        ep.require_uploadable("NEW")


def test_open_review_items_block_approval_until_signed(tmp_path):
    _, ep = _ep(tmp_path)
    walk_to_qa(ep)
    ep.set_review_items([{"id": "s5-original", "kind": "original_question", "detail": "x", "fingerprint": "f1"}])
    with pytest.raises(StateError, match="needs_review"):
        ep.approve("Prashant", "V", "L")
    with pytest.raises(StateError, match="unknown"):
        ep.sign_off("Prashant", ["nope"])
    assert ep.sign_off("Prashant", ["s5-original"]) == ["s5-original"]
    ep.approve("Prashant", "V", "L")


def test_signoff_survives_unchanged_item_but_not_changed_one(tmp_path):
    _, ep = _ep(tmp_path)
    ep.set_review_items([{"id": "a", "fingerprint": "f1"}])
    ep.sign_off("P", None)
    ep.set_review_items([{"id": "a", "fingerprint": "f1"}])
    assert not ep.open_review_items()
    ep.set_review_items([{"id": "a", "fingerprint": "f2"}])
    assert ep.open_review_items()


def test_rollback_drops_approval_and_video_hash(tmp_path):
    _, ep = _ep(tmp_path)
    walk_to_qa(ep)
    ep.approve("P", "V", "L")
    ep.rollback("scripted", "lesson changed")
    assert ep.state == "scripted"
    assert "approval" not in ep.data
    assert "video" not in ep.data["hashes"]


def test_uploaded_is_frozen(tmp_path):
    _, ep = _ep(tmp_path)
    walk_to_qa(ep)
    ep.approve("P", "V", "L")
    ep.mark_uploaded("VID")
    for action in (lambda: ep.advance("scripted"), lambda: ep.rollback("planned", "x")):
        with pytest.raises(StateError):
            action()


def test_store_persists(tmp_path):
    store = StateStore(tmp_path)
    with store.open() as st:
        st.episode("e1").advance("scripted", lesson="L")
    with store.open() as st:
        assert st.episode("e1").state == "scripted"
