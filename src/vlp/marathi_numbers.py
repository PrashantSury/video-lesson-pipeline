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
_NUMBER = re.compile(r"[0-9०-९]+")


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
    """Replace every run of digits (ASCII or Devanagari) with Marathi words. Long runs are read digit by digit."""
    def word(match: re.Match[str]) -> str:
        digits = match.group(0).translate(_DEV)
        if len(digits) > 9 or (len(digits) > 1 and digits.startswith("0")):
            return " ".join(_UNDER_100[int(d)] for d in digits)
        return number_words(int(digits))

    return _NUMBER.sub(word, text)
