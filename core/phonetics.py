"""音近判断。

Whisper 识别出来的是「听起来像的词」。学习者读得不准时，识别结果常常是另一个词
（think → sink、local → vocal）。这时候说「你读错词了」是错的，应该说「这个音不准」。

词库里 4400 个词都带音标，所以可以直接比音标，比比字母靠谱得多。
"""

from __future__ import annotations

import difflib
import re

from .content import wordbank

_INDEX: dict[str, str] | None = None

STRESS = "ˈˌ.ˑ‿"
VOWELS = set("aeiouæɑɒɔəɜɛɪʊʌɐɘɵɤʉɨɯɞɶœøɨyʏɵɘɚɝ")


def _clean(ipa: str) -> str:
    text = (ipa or "").strip().strip("/[]")
    for mark in STRESS:
        text = text.replace(mark, "")
    return text.replace("ː", ":").replace("r", "ɹ").strip()


def _index() -> dict[str, str]:
    global _INDEX
    if _INDEX is None:
        _INDEX = {}
        for item in wordbank():
            word = (item.get("word") or "").strip().lower()
            phonetic = item.get("phonetic") or ""
            if word and phonetic:
                _INDEX[word] = _clean(phonetic)
    return _INDEX


def ipa_of(word: str) -> str:
    word = (word or "").strip().lower()
    index = _index()
    if word in index:
        return index[word]
    # 试试简单的词形还原：books → book, studied → study
    for suffix, replacement in (
        ("ies", "y"),
        ("es", ""),
        ("s", ""),
        ("ed", ""),
        ("ing", ""),
        ("er", ""),
        ("est", ""),
    ):
        if word.endswith(suffix) and len(word) > len(suffix) + 2:
            stem = word[: -len(suffix)] + replacement
            if stem in index:
                return index[stem]
            if (stem + "e") in index:
                return index[stem + "e"]
    return ""


def _ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(a=a, b=b, autojunk=False).ratio()


def _skeleton(ipa: str) -> str:
    """辅音骨架：只保留辅音，用来抓「辅音对但元音错」的情况（ship / sheep）。"""
    return "".join(ch for ch in ipa if ch not in VOWELS and ch not in ":ː")


def similarity(word_a: str, word_b: str) -> float:
    """两个词听起来有多像，0-1。有音标比音标，没有就退回拼写。"""
    a, b = (word_a or "").strip().lower(), (word_b or "").strip().lower()
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0

    ipa_a, ipa_b = ipa_of(a), ipa_of(b)
    if ipa_a and ipa_b:
        score = _ratio(ipa_a, ipa_b)
        # 音标完全相同（同音词：write / right）也算一样
        if ipa_a == ipa_b:
            return 1.0
        # 辅音骨架相同但元音不同：ship / sheep 这类，算比较像
        if _skeleton(ipa_a) and _skeleton(ipa_a) == _skeleton(ipa_b):
            score = max(score, 0.78)
        return score

    # 没有音标：拼写相似度打七折（拼写像不代表读起来一定像）
    return _ratio(a, b) * 0.7


def is_near(word_a: str, word_b: str, threshold: float = 0.72) -> bool:
    return similarity(word_a, word_b) >= threshold


def first_syllable(word: str) -> str:
    ipa = ipa_of(word)
    if not ipa:
        return ""
    match = re.match(r"[^aeiouæɑɒɔəɜɛɪʊʌ]+[aeiouæɑɒɔəɜɛɪʊʌ:]*", ipa)
    return match.group(0) if match else ""