"""Marathi number words, so spoken Marathi text never contains digits (the speech check rejects them)."""

from __future__ import annotations

import re

_UNDER_100 = [
    "शून्य", "एक", "दोन", "तीन", "चार", "पाच", "सहा", "सात", "आठ", "नऊ", "दहा", "अकरा", "बारा", "तेरा",
    "चौदा", "पंधरा", "सोळा", "सतरा", "अठरा", "एकोणीस", "वीस", "एकवीस", "बावीस", "तेवीस", "चोवीस", "पंचवीस",
    "सव्वीस", "सत्तावीस", "अठ्ठावीस", "एकोणतीस", "तीस", "एकतीस", "बत्तीस", "तेहेतीस", "चौतीस", "पस्तीस",
    "छत्तीस", "सदतीस", "अडतीस", "एकोणचाळीस", "चाळीस", "एक्केचाळीस", "बेचाळीस", "त्रेचाळीस", "चव्वेचाळीस",
    "पंचेचाळीस", "सेहेचाळीस", "सत्तेचाळीस", "अठ्ठेचाळीस", "एकोणपन्नास", "पन्नास", "एक्कावन्न", "बावन्न",
    "त्रेपन्न", "चोपन्न", "पंचावन्न", "छप्पन्न", "सत्तावन्न", "अठ्ठावन्न", "एकोणसाठ", "साठ", "एकसष्ट",
    "बासष्ट", "त्रेसष्ट", "चौसष्ट", "पासष्ट", "सहासष्ट", "सदुसष्ट", "अडुसष्ट", "एकोणसत्तर", "सत्तर",
    "एकाहत्तर", "बाहत्तर", "त्र्याहत्तर", "चौऱ्याहत्तर", "पंचाहत्तर", "शहात्तर", "सत्याहत्तर",
    "अठ्ठ्याहत्तर", "एकोणऐंशी", "ऐंशी", "एक्याऐंशी", "ब्याऐंशी", "त्र्याऐंशी", "चौऱ्याऐंशी", "पंच्याऐंशी",
    "शहाऐंशी", "सत्त्याऐंशी", "अठ्ठ्याऐंशी", "एकोणनव्वद", "नव्वद", "एक्याण्णव", "ब्याण्णव", "त्र्याण्णव",
    "चौऱ्याण्णव", "पंच्याण्णव", "शहाण्णव", "सत्त्याण्णव", "अठ्ठ्याण्णव", "नव्याण्णव",
]
assert len(_UNDER_100) == 100

_HUNDREDS = {1: "एकशे", 2: "दोनशे", 3: "तीनशे", 4: "चारशे", 5: "पाचशे", 6: "सहाशे", 7: "सातशे", 8: "आठशे",
             9: "नऊशे"}
_DEV = str.maketrans("०१२३४५६७८९", "0123456789")
_NUMBER = re.compile(r"[0-9०-९]+(?:,[0-9०-९]{2,3})+|[0-9०-९]+")

_ORDINAL_STEMS: dict[int, tuple[str, str, str]] = {
    # (feminine, masculine, neuter)
    1: ("पहिली", "पहिला", "पहिले"),
    2: ("दुसरी", "दुसरा", "दुसरे"),
    3: ("तिसरी", "तिसरा", "तिसरे"),
    4: ("चौथी", "चौथा", "चौथे"),
    5: ("पाचवी", "पाचवा", "पाचवे"),
    6: ("सहावी", "सहावा", "सहावे"),
    7: ("सातवी", "सातवा", "सातवे"),
    8: ("आठवी", "आठवा", "आठवे"),
    9: ("नववी", "नववा", "नववे"),
    10: ("दहावी", "दहावा", "दहावे"),
    11: ("अकरावी", "अकरावा", "अकरावे"),
    12: ("बारावी", "बारावा", "बारावे"),
}
_ORDINAL_SUFFIX_INDEX: dict[str, int] = {
    "ली": 0, "री": 0, "थी": 0, "वी": 0,
    "ला": 1, "रा": 1, "था": 1, "वा": 1,
    "ले": 2, "रे": 2, "थे": 2, "वे": 2,
    "ल्या": 0, "ऱ्या": 0, "थ्या": 0, "व्या": 0,
}
_ORDINAL_RE = re.compile(
    r"(?<![0-9०-९])([0-9०-९]{1,2})\s*(ल्या|ऱ्या|थ्या|व्या|ली|ला|ले|री|रा|रे|थी|था|थे|वी|वा|वे)(?![\u0900-\u097F])"
)


def spell_ordinals(text: str) -> str:
    """Convert Marathi ordinal forms like 'इयत्ता ४ थी' -> 'इयत्ता चौथी', '१ ला' -> 'पहिला'."""
    def rep(match: re.Match[str]) -> str:
        num = int(match.group(1).translate(_DEV))
        suffix = match.group(2)
        forms = _ORDINAL_STEMS.get(num)
        if forms is None:
            return match.group(0)
        if suffix in ("ल्या", "ऱ्या", "थ्या", "व्या"):
            # Oblique form (e.g. '४ थ्या' -> 'चौथ्या')
            base = forms[0][:-1]  # strip 'ी'
            return base + "्या"
        return forms[_ORDINAL_SUFFIX_INDEX[suffix]]

    return _ORDINAL_RE.sub(rep, text)


def number_words(n: int) -> str:
    """0 -> शून्य, 25 -> पंचवीस, 100 -> शंभर, 105 -> एकशे पाच, 2026 -> दोन हजार सव्वीस."""
    if n < 0:
        return "उणे " + number_words(-n)
    if n < 100:
        return _UNDER_100[n]
    parts: list[str] = []
    for size, word in ((10_000_000, "कोटी"), (100_000, "लाख"), (1000, "हजार")):
        if n >= size:
            parts.append(number_words(n // size) + " " + word)
            n %= size
    if n >= 100:
        hundreds, n = divmod(n, 100)
        parts.append("शंभर" if hundreds == 1 and n == 0 and not parts else _HUNDREDS[hundreds])
    if n:
        parts.append(_UNDER_100[n])
    return " ".join(parts)


def spell_digits(text: str) -> str:
    """Replace Marathi ordinals and runs of digits (ASCII or Devanagari) with Marathi words."""
    text = spell_ordinals(text)

    def word(match: re.Match[str]) -> str:
        digits = match.group(0).translate(_DEV).replace(",", "")
        if len(digits) > 9 or (len(digits) > 1 and digits.startswith("0")):
            return " ".join(_UNDER_100[int(d)] for d in digits)
        return number_words(int(digits))

    return _NUMBER.sub(word, text)
