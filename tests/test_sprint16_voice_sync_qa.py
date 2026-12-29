"""Tests for VLP 2.0 Sprint 16 Package D3 (voiced G1b, pronunciation / caption-cue sync QA, comparative pilot)."""

from __future__ import annotations

import importlib.util
import json
import math
import shutil
import struct
import wave
from pathlib import Path
from typing import Any

import pytest

from vlp.audio import voice_sync_qa as vsq
from vlp.audio.voice_sync_qa import (
    AudioAnalysisError,
    AudioTrackMetrics,
    ComparativePilotCase,
    VoicedG1bReport,
    VoiceSyncInputError,
    analyze_wav_metrics,
    check_caption_sync,
    check_pronunciation,
    check_semantic_cue_alignment,
    evaluate_comparative_pilot,
    evaluate_voiced_g1b,
    normalize_digits,
    normalize_subject,
    probe_local_voice_backends,
)

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "sprint16" / "voice_sync_cases.json").read_text("utf-8"))
CASES: dict[str, dict[str, Any]] = FIXTURES["cases"]


# ---------------------------------------------------------------------------------------------
# Pure-stdlib synthetic WAV helpers
# ---------------------------------------------------------------------------------------------


def _encode(sample: int, width: int) -> bytes:
    if width == 1:
        return bytes([max(0, min(255, sample + 128))])
    if width == 2:
        return struct.pack("<h", sample)
    if width == 3:
        return int(sample).to_bytes(3, "little", signed=True)
    return struct.pack("<i", sample)


def write_wav(
    path: Path,
    *,
    duration_s: float = 6.0,
    rate: int = 16000,
    channels: int = 1,
    width: int = 2,
    amplitude: float = 0.3,
    silent: bool = False,
    silent_spans: tuple[tuple[float, float], ...] = (),
) -> Path:
    """Write a modulated 'voiced' tone (or silence). silent_spans are (start_s, end_s) forced to silence."""
    full = float(1 << (8 * width - 1))
    frames = bytearray()
    total = int(duration_s * rate)
    for i in range(total):
        t = i / rate
        quiet = silent or any(a <= t < b for a, b in silent_spans)
        if quiet:
            value = 0
        else:
            envelope = 0.55 + 0.45 * math.sin(2 * math.pi * 3.0 * t)
            value = int(amplitude * full * envelope * math.sin(2 * math.pi * 220.0 * t))
        for _ in range(channels):
            frames += _encode(value, width)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(width)
        handle.setframerate(rate)
        handle.writeframes(bytes(frames))
    return path


def audio_for(kind: str, directory: Path, name: str = "audio") -> str | None:
    path = directory / f"{name}.wav"
    if kind == "voiced":
        return str(write_wav(path))
    if kind == "voiced_long":
        return str(write_wav(path, duration_s=14.0))
    if kind == "voiced_padded":
        return str(write_wav(path, duration_s=10.0, silent_spans=((3.0, 7.0),)))
    if kind == "silent":
        return str(write_wav(path, silent=True))
    if kind == "zero_byte":
        path.write_bytes(b"")
        return str(path)
    if kind == "corrupt":
        path.write_bytes(b"this is definitely not a wav file" * 4)
        return str(path)
    if kind == "missing":
        return str(directory / "does-not-exist.wav")
    if kind == "none":
        return None
    raise AssertionError(f"unknown audio kind {kind}")


def run_case(case: dict[str, Any], directory: Path, name: str = "audio") -> VoicedG1bReport:
    return evaluate_voiced_g1b(
        audio_for(case["audio_kind"], directory, name),
        spoken_text=case.get("spoken_text"),
        displayed_text=case.get("displayed_text"),
        caption_cues=case.get("caption_cues"),
        semantic_cues=case.get("semantic_cues"),
        key_terms=case.get("key_terms", ()),
        practice_expected=case.get("practice_expected", False),
        subject=case.get("subject", ""),
    )


def codes(report: VoicedG1bReport) -> set[str]:
    return {str(d["code"]) for d in report.defects}


def clean_kwargs() -> dict[str, Any]:
    case = CASES["clean_marathi_numeric"]
    return {
        "spoken_text": case["spoken_text"],
        "displayed_text": case["displayed_text"],
        "caption_cues": case["caption_cues"],
        "semantic_cues": case["semantic_cues"],
    }


# ---------------------------------------------------------------------------------------------
# Audio metrics
# ---------------------------------------------------------------------------------------------


def test_voiced_wav_metrics(tmp_path: Path) -> None:
    m = analyze_wav_metrics(write_wav(tmp_path / "v.wav"))
    assert m.duration_ms == 6000
    assert m.sample_rate_hz == 16000
    assert m.channels == 1
    assert not m.is_silent
    assert m.peak_db < 0
    assert m.rms_db < m.peak_db
    assert m.silence_ratio < 0.5
    assert m.speech_rate_wpm is None
    assert AudioTrackMetrics.from_dict(m.to_dict()) == m


def test_silent_wav_is_silent(tmp_path: Path) -> None:
    m = analyze_wav_metrics(write_wav(tmp_path / "s.wav", silent=True))
    assert m.is_silent
    assert m.silence_ratio == 1.0
    assert m.rms_db <= -45.0


def test_near_silent_peak_is_silent(tmp_path: Path) -> None:
    m = analyze_wav_metrics(write_wav(tmp_path / "q.wav", amplitude=0.0005))
    assert m.is_silent


TOTAL_WIDTHS = (1, 2, 3, 4)


def test_all_sample_widths_and_stereo(tmp_path: Path) -> None:
    for width in TOTAL_WIDTHS:
        for channels in (1, 2):
            voiced = analyze_wav_metrics(write_wav(tmp_path / f"v{width}{channels}.wav", width=width, channels=channels))
            silent = analyze_wav_metrics(write_wav(tmp_path / f"s{width}{channels}.wav", width=width, channels=channels,
                                                  silent=True))
            assert not voiced.is_silent, (width, channels, voiced)
            assert silent.is_silent, (width, channels, silent)
            assert voiced.channels == channels
            assert voiced.duration_ms == 6000


def test_wpm_calculation(tmp_path: Path) -> None:
    m = analyze_wav_metrics(write_wav(tmp_path / "v.wav", duration_s=6.0), word_count=12)
    assert m.speech_rate_wpm == pytest.approx(120.0)


def test_missing_wav_raises(tmp_path: Path) -> None:
    with pytest.raises(AudioAnalysisError) as info:
        analyze_wav_metrics(tmp_path / "nope.wav")
    assert info.value.code == "missing"


def test_zero_byte_wav_raises(tmp_path: Path) -> None:
    path = tmp_path / "z.wav"
    path.write_bytes(b"")
    with pytest.raises(AudioAnalysisError) as info:
        analyze_wav_metrics(path)
    assert info.value.code == "zero_byte"


def test_corrupt_wav_raises(tmp_path: Path) -> None:
    path = tmp_path / "c.wav"
    path.write_bytes(b"garbage-not-riff" * 10)
    with pytest.raises(AudioAnalysisError) as info:
        analyze_wav_metrics(path)
    assert info.value.code == "corrupt"


def test_truncated_header_raises(tmp_path: Path) -> None:
    path = tmp_path / "t.wav"
    path.write_bytes(b"RIFF\x00\x00")
    with pytest.raises(AudioAnalysisError):
        analyze_wav_metrics(path)


def test_zero_frame_wav_raises(tmp_path: Path) -> None:
    path = tmp_path / "e.wav"
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"")
    with pytest.raises(AudioAnalysisError) as info:
        analyze_wav_metrics(path)
    assert info.value.code == "zero_frames"


def test_directory_path_is_missing(tmp_path: Path) -> None:
    with pytest.raises(AudioAnalysisError) as info:
        analyze_wav_metrics(tmp_path)
    assert info.value.code == "missing"


# ---------------------------------------------------------------------------------------------
# No false audio pass
# ---------------------------------------------------------------------------------------------


def test_clean_voiced_case_passes(tmp_path: Path) -> None:
    report = run_case(CASES["clean_marathi_numeric"], tmp_path)
    assert report.status == "PASS", report.defects
    assert report.audio_metrics is not None and not report.audio_metrics.is_silent


def test_clean_english_case_passes(tmp_path: Path) -> None:
    assert run_case(CASES["clean_english_non_numeric"], tmp_path).status == "PASS"


def test_fixture_expected_statuses(tmp_path: Path) -> None:
    for name, case in CASES.items():
        report = run_case(case, tmp_path, name)
        assert report.status == case["expected_status"], (name, report.status, report.defects)
        if "expected_defect" in case:
            assert case["expected_defect"] in codes(report), (name, codes(report))


def test_missing_audio_is_blocked(tmp_path: Path) -> None:
    report = evaluate_voiced_g1b(tmp_path / "absent.wav", **clean_kwargs())
    assert report.status == "BLOCKED"
    assert "AUDIO_MISSING" in codes(report)
    assert report.audio_metrics is None


def test_none_audio_path_is_blocked() -> None:
    assert evaluate_voiced_g1b(None, **clean_kwargs()).status == "BLOCKED"


def test_silent_audio_fails(tmp_path: Path) -> None:
    report = evaluate_voiced_g1b(write_wav(tmp_path / "s.wav", silent=True), **clean_kwargs())
    assert report.status == "FAIL"
    assert "AUDIO_SILENT" in codes(report)
    assert report.audio_metrics is not None and report.audio_metrics.is_silent


def test_zero_byte_audio_fails(tmp_path: Path) -> None:
    path = tmp_path / "z.wav"
    path.write_bytes(b"")
    report = evaluate_voiced_g1b(path, **clean_kwargs())
    assert report.status == "FAIL"
    assert "AUDIO_ZERO_BYTE" in codes(report)


def test_corrupt_audio_fails(tmp_path: Path) -> None:
    path = tmp_path / "c.wav"
    path.write_bytes(b"not a wav" * 5)
    report = evaluate_voiced_g1b(path, **clean_kwargs())
    assert report.status == "FAIL"
    assert "AUDIO_CORRUPT" in codes(report)


def test_missing_caption_cues_blocks_pass(tmp_path: Path) -> None:
    kwargs = clean_kwargs()
    kwargs["caption_cues"] = None
    assert evaluate_voiced_g1b(write_wav(tmp_path / "v.wav"), **kwargs).status == "BLOCKED"


def test_missing_spoken_text_blocks_pass(tmp_path: Path) -> None:
    kwargs = clean_kwargs()
    kwargs["spoken_text"] = None
    report = evaluate_voiced_g1b(write_wav(tmp_path / "v.wav"), **kwargs)
    assert report.status == "BLOCKED"
    assert "MISSING_SPOKEN_TEXT" in codes(report)


def test_silent_beats_missing_evidence(tmp_path: Path) -> None:
    report = evaluate_voiced_g1b(write_wav(tmp_path / "s.wav", silent=True))
    assert report.status == "FAIL"


# ---------------------------------------------------------------------------------------------
# Pronunciation / spoken vs displayed
# ---------------------------------------------------------------------------------------------


def test_devanagari_digit_normalization() -> None:
    assert normalize_digits("०१२३४५६७८९") == "0123456789"
    assert vsq.extract_numbers("४,४९१") == ["4491"]
    assert vsq.extract_numbers("4,491") == ["4491"]


def test_ref2_0135_mismatch_fails() -> None:
    case = CASES["ref2_0135_defect"]
    check = check_pronunciation(case["spoken_text"], case["displayed_text"])
    assert check.status == "FAIL"
    defect = next(d for d in check.defects if d.code == "SPOKEN_DISPLAYED_NUMBER_MISMATCH")
    assert defect.details["spoken_only"] == ["4491"]
    assert "5491" in defect.details["displayed_only"]
    assert check.mismatches[0]["spoken"] == "4491"
    assert check.mismatches[0]["displayed"] == "5491"


def test_ref2_defect_fails_full_report(tmp_path: Path) -> None:
    report = run_case(CASES["ref2_0135_defect"], tmp_path)
    assert report.status == "FAIL"
    assert report.pronunciation is not None and report.pronunciation.status == "FAIL"


def test_cross_script_numbers_pass() -> None:
    case = CASES["cross_script_match"]
    assert check_pronunciation(case["spoken_text"], case["displayed_text"]).status == "PASS"


def test_spoken_number_words_match_digits() -> None:
    assert check_pronunciation("दोन अधिक तीन म्हणजे पाच", "2 + 3 = 5").status == "PASS"


def test_label_mismatch_fails() -> None:
    check = check_pronunciation("त्रिकोण म्हणजे तीन बाजू", "चौकोन: चार बाजू", key_terms=["त्रिकोण"])
    assert check.status == "FAIL"
    assert any(d.code == "SPOKEN_DISPLAYED_LABEL_MISMATCH" for d in check.defects)


def test_displayed_key_term_missing_fails() -> None:
    check = check_pronunciation("मुंबई राजधानी", "राजधानी", displayed_key_terms=["मुंबई"])
    assert check.status == "FAIL"


def test_script_hygiene() -> None:
    assert check_pronunciation("see https://example.com now", "see").status == "FAIL"
    assert check_pronunciation("read <b>this</b>", "this").status == "FAIL"
    assert check_pronunciation("snake_case word", "word").status == "FAIL"


def test_speech_rate_sanity() -> None:
    assert check_pronunciation("hello world", "hello", speech_rate_wpm=400.0).status == "FAIL"
    assert check_pronunciation("hello world", "hello", speech_rate_wpm=120.0).status == "PASS"


def test_fast_speech_fails_report(tmp_path: Path) -> None:
    report = evaluate_voiced_g1b(write_wav(tmp_path / "v.wav", duration_s=6.0), word_count=60, **clean_kwargs())
    assert report.status == "FAIL"
    assert "SPEECH_RATE_OUT_OF_RANGE" in codes(report)


# ---------------------------------------------------------------------------------------------
# Caption sync and semantic cues
# ---------------------------------------------------------------------------------------------


def test_caption_drift_within_threshold_passes() -> None:
    cues = [{"cue_id": "a", "start_ms": 200, "end_ms": 2000, "spoken_start_ms": 0, "spoken_end_ms": 1900}]
    assert check_caption_sync(cues, audio_duration_ms=2000).status == "PASS"


def test_caption_drift_threshold_configurable() -> None:
    cues = [{"cue_id": "a", "start_ms": 400, "end_ms": 2000, "spoken_start_ms": 0, "spoken_end_ms": 2000}]
    assert check_caption_sync(cues, audio_duration_ms=2000, max_drift_ms=350).status == "FAIL"
    assert check_caption_sync(cues, audio_duration_ms=2000, max_drift_ms=450).status == "PASS"


def test_caption_without_spoken_boundaries_blocked() -> None:
    cues = [{"cue_id": "a", "start_ms": 0, "end_ms": 2000}]
    assert check_caption_sync(cues, audio_duration_ms=2000).status == "BLOCKED"


def test_caption_beyond_audio_fails() -> None:
    cues = [{"cue_id": "a", "start_ms": 0, "end_ms": 9000, "spoken_start_ms": 0, "spoken_end_ms": 9000}]
    check = check_caption_sync(cues, audio_duration_ms=2000)
    assert check.status == "FAIL"
    assert any(d.code == "CAPTION_BEYOND_AUDIO" for d in check.defects)


def test_caption_bad_type_rejected() -> None:
    with pytest.raises(VoiceSyncInputError):
        check_caption_sync([{"start_ms": "abc", "end_ms": 1}])


def test_inter_caption_gap_flagged() -> None:
    cues = [
        {"cue_id": "a", "start_ms": 0, "end_ms": 1000, "spoken_start_ms": 0, "spoken_end_ms": 1000},
        {"cue_id": "b", "start_ms": 5000, "end_ms": 6000, "spoken_start_ms": 5000, "spoken_end_ms": 6000},
    ]
    check = check_caption_sync(cues, audio_duration_ms=6000)
    assert check.status == "FAIL"
    assert any(d.code == "EXCESSIVE_DEAD_AIR" for d in check.defects)


def test_audio_leading_and_trailing_padding_flagged(tmp_path: Path) -> None:
    path = write_wav(tmp_path / "p.wav", duration_s=10.0, silent_spans=((0.0, 3.5), (7.0, 10.0)))
    cues = [{"cue_id": "a", "start_ms": 3500, "end_ms": 7000, "spoken_start_ms": 3500, "spoken_end_ms": 7000}]
    report = evaluate_voiced_g1b(path, spoken_text="नमस्कार मित्रांनो", displayed_text="नमस्कार", caption_cues=cues)
    assert report.status == "FAIL"
    assert "EXCESSIVE_DEAD_AIR" in codes(report)


def test_practice_aligned_passes() -> None:
    check = check_semantic_cue_alignment(CASES["practice_aligned"]["semantic_cues"], audio_duration_ms=14000,
                                         practice_expected=True)
    assert check.status == "PASS"
    assert check.practice_sequences[0]["pause_duration_ms"] == 5000


def test_practice_pause_inside_audio_not_dead_air(tmp_path: Path) -> None:
    path = write_wav(tmp_path / "l.wav", duration_s=14.0, silent_spans=((3.0, 8.0),))
    case = CASES["practice_aligned"]
    report = evaluate_voiced_g1b(path, spoken_text=case["spoken_text"], displayed_text=case["displayed_text"],
                                 caption_cues=case["caption_cues"], semantic_cues=case["semantic_cues"],
                                 practice_expected=True)
    assert report.status == "PASS", report.defects


def test_reveal_before_question_fails() -> None:
    cues = [
        {"cue_id": "r", "kind": "practice_reveal", "start_ms": 0, "end_ms": 1000},
        {"cue_id": "q", "kind": "practice_question", "start_ms": 2000, "end_ms": 4000},
        {"cue_id": "p", "kind": "practice_pause", "start_ms": 4000, "end_ms": 8000},
    ]
    check = check_semantic_cue_alignment(cues, audio_duration_ms=10000)
    assert check.status == "FAIL"
    assert any(d.code == "REVEAL_BEFORE_QUESTION" for d in check.defects)


def test_short_practice_pause_fails() -> None:
    cues = [
        {"cue_id": "q", "kind": "practice_question", "start_ms": 0, "end_ms": 2000},
        {"cue_id": "p", "kind": "practice_pause", "start_ms": 2000, "end_ms": 3000},
        {"cue_id": "r", "kind": "practice_reveal", "start_ms": 3000, "end_ms": 5000},
    ]
    check = check_semantic_cue_alignment(cues, audio_duration_ms=6000)
    assert any(d.code == "PRACTICE_PAUSE_TOO_SHORT" for d in check.defects)


def test_semantic_cue_beyond_audio_fails() -> None:
    cues = [{"cue_id": "s", "kind": "concept", "start_ms": 5000, "end_ms": 9000}]
    check = check_semantic_cue_alignment(cues, audio_duration_ms=6000)
    assert check.status == "FAIL"
    assert any(d.code == "SEMANTIC_CUE_BEYOND_AUDIO" for d in check.defects)


def test_practice_expected_without_cues_blocked() -> None:
    assert check_semantic_cue_alignment(None, practice_expected=True).status == "BLOCKED"
    assert check_semantic_cue_alignment(None).status == "PASS"


def test_reveal_without_question_fails() -> None:
    cues = [{"cue_id": "r", "kind": "reveal", "start_ms": 100, "end_ms": 500}]
    assert check_semantic_cue_alignment(cues, audio_duration_ms=1000).status == "FAIL"


# ---------------------------------------------------------------------------------------------
# Report contract and digest
# ---------------------------------------------------------------------------------------------


def test_report_contract_and_roundtrip(tmp_path: Path) -> None:
    report = run_case(CASES["clean_marathi_numeric"], tmp_path)
    data = report.to_dict()
    for key in vsq.CONTRACT_KEYS:
        assert key in data
    assert data["status"] in {"PASS", "FAIL", "BLOCKED"}
    assert isinstance(data["checks"], list) and isinstance(data["defects"], list)
    assert len(data["provenance_digest"]) == 64
    assert VoicedG1bReport.from_dict(json.loads(json.dumps(data, ensure_ascii=False))).to_dict() == data


def test_digest_deterministic_and_sensitive(tmp_path: Path) -> None:
    a = run_case(CASES["clean_marathi_numeric"], tmp_path, "a")
    b = run_case(CASES["clean_marathi_numeric"], tmp_path, "b")
    assert a.provenance_digest == b.provenance_digest
    c = run_case(CASES["ref2_0135_defect"], tmp_path, "c")
    assert c.provenance_digest != a.provenance_digest


def test_digest_independent_of_directory(tmp_path: Path) -> None:
    d1 = tmp_path / "one"
    d2 = tmp_path / "two"
    d1.mkdir()
    d2.mkdir()
    assert run_case(CASES["clean_marathi_numeric"], d1).provenance_digest == \
        run_case(CASES["clean_marathi_numeric"], d2).provenance_digest


def test_listening_review_always_recorded(tmp_path: Path) -> None:
    report = run_case(CASES["clean_marathi_numeric"], tmp_path)
    assert any(c["check"] == "listening_review" and c["status"] == "REVIEW_REQUIRED" for c in report.checks)


# ---------------------------------------------------------------------------------------------
# Local backend probe
# ---------------------------------------------------------------------------------------------


def test_probe_live_readonly() -> None:
    statuses = probe_local_voice_backends()
    names = {s.name for s in statuses}
    assert {"edge_tts", "piper", "espeak_ng", "faster_whisper", "whisper", "vosk", "ffmpeg", "ffprobe"} <= names
    for s in statuses:
        assert s.kind in {"tts", "asr", "media"}
        assert isinstance(s.available, bool)
        if s.available:
            kind, _, target = s.executable_or_module.partition(":")
            if kind == "module":
                assert importlib.util.find_spec(target) is not None
            else:
                assert shutil.which(target)
        d = s.to_dict()
        assert set(d) == {"name", "kind", "available", "executable_or_module", "notes"}


def test_probe_mocked_none_available(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, package=None: None)
    monkeypatch.setattr(shutil, "which", lambda cmd, mode=1, path=None: None)
    statuses = probe_local_voice_backends()
    assert statuses and all(not s.available for s in statuses)
    assert all("Not detected" in s.notes for s in statuses)


def test_probe_mocked_some_available(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, package=None: object() if name == "vosk" else None)
    monkeypatch.setattr(shutil, "which", lambda cmd, mode=1, path=None: "/usr/bin/ffmpeg" if cmd == "ffmpeg" else None)
    by_name = {s.name: s for s in probe_local_voice_backends()}
    assert by_name["vosk"].available and by_name["vosk"].executable_or_module == "module:vosk"
    assert by_name["ffmpeg"].available and by_name["ffmpeg"].kind == "media"
    assert not by_name["piper"].available
    assert not by_name["ffprobe"].available


# ---------------------------------------------------------------------------------------------
# Comparative pilot
# ---------------------------------------------------------------------------------------------


def pilot_cases(directory: Path, overrides: dict[str, str] | None = None) -> list[dict[str, Any]]:
    out = []
    for raw in FIXTURES["comparative_pilot"]:
        case = dict(raw)
        kind = (overrides or {}).get(case["case_id"], case["audio_kind"])
        case["audio_path"] = audio_for(kind, directory, case["case_id"])
        out.append(case)
    return out


def test_pilot_all_subjects_pass(tmp_path: Path) -> None:
    summary = evaluate_comparative_pilot(pilot_cases(tmp_path))
    assert summary.status == "PASS", summary.to_dict()
    assert summary.total == 7 and summary.passed == 7
    assert summary.subjects_covered == list(vsq.PILOT_SUBJECTS)
    assert summary.subjects_missing == []
    assert summary.strategies_covered == ["non_numeric", "numeric"]
    data = summary.to_dict()
    assert vsq.ComparativePilotSummary.from_dict(data).to_dict() == data


def test_pilot_missing_audio_blocked(tmp_path: Path) -> None:
    summary = evaluate_comparative_pilot(pilot_cases(tmp_path, {"pilot-iq": "missing"}))
    assert summary.status == "BLOCKED"
    assert summary.blocked == 1


def test_pilot_no_audio_at_all_blocked(tmp_path: Path) -> None:
    cases = pilot_cases(tmp_path)
    for case in cases:
        case["audio_path"] = None
    assert evaluate_comparative_pilot(cases).status == "BLOCKED"


def test_pilot_silent_audio_fails(tmp_path: Path) -> None:
    summary = evaluate_comparative_pilot(pilot_cases(tmp_path, {"pilot-science": "silent"}))
    assert summary.status == "FAIL"
    assert summary.failed == 1


def test_pilot_defective_sync_fails(tmp_path: Path) -> None:
    cases = pilot_cases(tmp_path)
    cases[0]["spoken_text"] = "इथे ४४९१"
    cases[0]["displayed_text"] = "५४९१"
    assert evaluate_comparative_pilot(cases).status == "FAIL"


def test_pilot_missing_subject_family_blocked(tmp_path: Path) -> None:
    cases = [c for c in pilot_cases(tmp_path) if c["case_id"] != "pilot-practical"]
    summary = evaluate_comparative_pilot(cases)
    assert summary.status == "BLOCKED"
    assert summary.subjects_missing == ["practical"]


def test_pilot_empty_blocked() -> None:
    assert evaluate_comparative_pilot([]).status == "BLOCKED"


def test_pilot_case_dataclass_and_subject_normalization(tmp_path: Path) -> None:
    assert normalize_subject("Maths") == "mathematics"
    assert normalize_subject("social-studies") == "social_studies"
    assert normalize_subject("mr") == "marathi"
    with pytest.raises(VoiceSyncInputError):
        normalize_subject("astrology")
    raw = pilot_cases(tmp_path)[0]
    case = ComparativePilotCase.from_dict(raw)
    assert ComparativePilotCase.from_dict(case.to_dict()) == case
    assert evaluate_comparative_pilot([case]).subjects_covered == ["mathematics"]


def test_pilot_digest_deterministic(tmp_path: Path) -> None:
    a = evaluate_comparative_pilot(pilot_cases(tmp_path))
    b = evaluate_comparative_pilot(pilot_cases(tmp_path))
    assert a.provenance_digest == b.provenance_digest
