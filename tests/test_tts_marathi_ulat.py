from vlp.audio.tts import marathi_tts_readable


def test_ulat_gets_pause_before_arth_and_astat():
    assert marathi_tts_readable("दिवस म्हणजे उजेडाची वेळ आणि त्याचा उलट अर्थ रात्र.", "mr-IN-AarohiNeural") == \
        "दिवस म्हणजे उजेडाची वेळ आणि त्याचा उलट, अर्थ रात्र."
    assert marathi_tts_readable("समान अर्थाचा नाही तर अगदी उलट अर्थाचा शब्द निवडायचा असतो.", "mr-IN-ManoharNeural") == \
        "समान अर्थाचा नाही तर अगदी उलट, अर्थाचा शब्द निवडायचा असतो."
    assert marathi_tts_readable("दोन शब्दांचे अर्थ एकमेकांच्या अगदी उलट असतात, तेव्हा", "mr-IN-AarohiNeural") == \
        "दोन शब्दांचे अर्थ एकमेकांच्या अगदी उलट, असतात, तेव्हा"


def test_ulat_helper_is_idempotent_and_safe():
    once = marathi_tts_readable("त्याचा उलट अर्थ रात्र")
    assert marathi_tts_readable(once) == once
    assert marathi_tts_readable("उलट दिशेने जा") == "उलट दिशेने जा"
    assert marathi_tts_readable("उलटसुलट बोलू नका") == "उलटसुलट बोलू नका"
    assert marathi_tts_readable("उलट अर्थ", "en-IN-NeerjaNeural") == "उलट अर्थ"
    assert marathi_tts_readable("") == ""
