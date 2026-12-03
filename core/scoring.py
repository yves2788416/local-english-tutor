"""发音 / 口语评分：把语音识别结果和目标句对齐，算准确度、完整度、流利度。

这里不依赖任何模型：先用编辑距离对齐词，再用规则给出中文发音建议。
真正“点评”的部分交给本地大模型（见 core/prompts.py）。
"""

from __future__ import annotations

import difflib
import re
from datetime import datetime

from . import phonetics

TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")

# 中文母语者最常踩的坑：命中就给一条中文建议
TIPS: list[tuple[str, str, str]] = [
    (r"th", "th 的发音", "舌尖要轻轻放在上下齿之间，送气但不振动声带（this 里的 th 要振动）。不要读成 s/z 或 t/d。"),
    (r"^v|v[a-z]*$|ve$", "v 的发音", "上齿轻咬下唇，让气流从齿唇间摩擦出来。别读成 w。"),
    (r"^w", "w 的发音", "双唇先收圆再打开，像吹口哨的起始动作。别读成 v。"),
    (r"r", "r 的发音", "舌尖向上卷起，但不要碰到上颚，嘴唇稍微用力收圆。"),
    (r"ed$", "-ed 结尾", "分清三种读音：清辅音后读 /t/（worked），浊辅音和元音后读 /d/（played），t/d 后读 /ɪd/（wanted）。"),
    (r"(?:s|es)$", "词尾 -s", "三种读音：/s/（books）、/z/（dogs）、/ɪz/（buses）。别一律读成 s。"),
    (r"(?:tion|sion)$", "-tion / -sion", "读 /ʃən/，比如 station 是 /ˈsteɪʃən/，不要读成 “t-i-on”。"),
    (r"l$", "词尾 l", "舌尖抵住上齿龈，让声音从舌头两侧出来。中文的「儿」音不能替代它。"),
    (r"ng$|ng[a-z]", "-ng", "发 /ŋ/，舌根抵住软腭，不要发出 g 的爆破音。"),
    (r"\b(?:kn|wr|mb|gh|wh|psych)", "不发音的字母", "knife 的 k、write 的 w、climb 的 b、night 的 gh 都不发音，别读出来。"),
    (r"\b(?:bad|cat|hand|happy|man|bag|apple|black|map|sad|stand|family|thank|bank)\b", "æ 的口型", "嘴巴要张大，舌头平放，介于中文「哎」和「啊」之间。"),
    (r"\b(?:ship|sit|bit|live|fish|it|this|milk|big|six|give|win)\b", "短音 i", "短促有力，不要拖成长音的 iː（ship ≠ sheep）。"),
    (r"\b(?:very|want|would|word|work|world|walk|water|way|we|week)\b", "v / w 对比", "very 用上齿咬唇，want 用双唇收圆。这两个音最容易混。"),
]

PAUSE_THRESHOLD = 1.1  # 超过这个间隔算一次停顿（秒）

UNCLEAR_PROB = 0.45  # 识别置信度低于这个值，标成「没听清」而不是「读错」
NEAR_THRESHOLD = 0.72  # 音近到这个程度，算「发音不准」而不是「读错词」

# 各状态对准确度的贡献：没听清不冤枉，音近但不对扣大头
STATUS_WEIGHT = {
    "ok": 1.0,
    "unclear": 0.6,
    "mispronounced": 0.35,
    "wrong": 0.0,
    "missed": 0.0,
    "extra": 0.0,
}


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall((text or "").lower())


def normalize(text: str) -> str:
    return " ".join(tokenize(text))


def contains_word(text: str, word: str) -> bool:
    """text 里有没有用到 word（容忍常见屈折变化：book/books/booked）。"""
    if not word:
        return False
    tokens = set(tokenize(text))
    target = word.lower()
    forms = {target, target + "s", target + "es", target + "ed", target + "d", target + "ing"}
    if target.endswith("e"):
        forms |= {target[:-1] + "ing"}
    if target.endswith("y"):
        forms |= {target[:-1] + "ies", target[:-1] + "ied"}
    if len(target) >= 3 and target[-1] not in "aeiouy" and target[-2] in "aeiou" and target[-3] not in "aeiou":
        forms |= {target + target[-1] + "ed", target + target[-1] + "ing"}
    return bool(tokens & forms)


def _probabilities(heard_tokens: list[str], word_times: list[dict] | None) -> list[float | None]:
    """把 Whisper 的逐词置信度对到 token 上（对不上的留 None）。"""
    probs: list[float | None] = [None] * len(heard_tokens)
    if not word_times:
        return probs
    cursor = 0
    for item in word_times:
        probability = item.get("probability")
        if probability is None:
            continue
        for piece in tokenize(str(item.get("word") or "")):
            found = None
            for index in range(cursor, min(cursor + 3, len(heard_tokens))):
                if heard_tokens[index] == piece:
                    found = index
                    break
            if found is not None:
                probs[found] = float(probability)
                cursor = found + 1
    return probs


def analyze(
    target: str,
    heard: str,
    duration_s: float,
    *,
    level: str = "A1",
    wpm_range: tuple[int, int] = (45, 80),
    word_times: list[dict] | None = None,
) -> dict:
    """把一次跟读和标准句子比对，返回可直接展示的评分结果。

    除了对/错，还会区分：
    * unclear        —— 识别置信度低，可能是设备或环境问题，不算你的错
    * mispronounced  —— 听起来是别的词，但音很近（think → sink），是发音问题
    * wrong          —— 完全是另一个词（意思变了）
    """
    target_tokens = tokenize(target)
    heard_tokens = tokenize(heard)
    duration_s = max(0.4, float(duration_s or 0))

    tokens: list[dict] = []
    if not target_tokens:
        return _empty_result(target, heard, duration_s)

    probs = _probabilities(heard_tokens, word_times)

    matcher = difflib.SequenceMatcher(a=target_tokens, b=heard_tokens, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                heard_index = j1 + offset
                probability = probs[heard_index] if heard_index < len(probs) else None
                status = (
                    "unclear"
                    if probability is not None and probability < UNCLEAR_PROB
                    else "ok"
                )
                tokens.append(
                    {
                        "word": target_tokens[i1 + offset],
                        "heard": target_tokens[i1 + offset],
                        "status": status,
                        "probability": probability,
                    }
                )
        elif tag == "replace":
            pairs = min(i2 - i1, j2 - j1)
            for offset in range(pairs):
                word = target_tokens[i1 + offset]
                spoken = heard_tokens[j1 + offset]
                heard_index = j1 + offset
                probability = probs[heard_index] if heard_index < len(probs) else None
                near = phonetics.similarity(word, spoken)
                if probability is not None and probability < 0.3:
                    status = "unclear"
                elif near >= NEAR_THRESHOLD:
                    status = "mispronounced"
                else:
                    status = "wrong"
                tokens.append(
                    {
                        "word": word,
                        "heard": spoken,
                        "status": status,
                        "similarity": round(near, 2),
                        "probability": probability,
                    }
                )
            for offset in range(pairs, i2 - i1):
                tokens.append({"word": target_tokens[i1 + offset], "heard": "", "status": "missed"})
            for offset in range(pairs, j2 - j1):
                tokens.append({"word": "", "heard": heard_tokens[j1 + offset], "status": "extra"})
        elif tag == "delete":
            for offset in range(i2 - i1):
                tokens.append({"word": target_tokens[i1 + offset], "heard": "", "status": "missed"})
        elif tag == "insert":
            for offset in range(j2 - j1):
                tokens.append({"word": "", "heard": heard_tokens[j1 + offset], "status": "extra"})

    total = len(target_tokens)
    counts = {
        status: sum(1 for item in tokens if item["status"] == status)
        for status in ("ok", "unclear", "mispronounced", "wrong", "missed", "extra")
    }
    ok = counts["ok"]
    unclear = counts["unclear"]
    mispronounced = counts["mispronounced"]
    wrong = counts["wrong"]
    missed = counts["missed"]
    extra = counts["extra"]

    weighted = sum(STATUS_WEIGHT[item["status"]] for item in tokens if item["word"])
    accuracy = round(100 * weighted / total, 1) if total else 0.0
    completeness = round(100 * (total - missed) / total, 1) if total else 0.0

    spoken_words = len([token for token in heard_tokens if token])
    wpm = round(spoken_words / duration_s * 60, 1) if spoken_words else 0.0
    fluency = _fluency_score(wpm, wpm_range, duration_s, spoken_words)
    pauses, longest_gap = _pause_stats(word_times, duration_s)

    score = round(0.55 * accuracy + 0.25 * completeness + 0.20 * fluency)
    score = int(max(0, min(100, score)))

    problems = [
        item for item in tokens if item["status"] in {"wrong", "mispronounced", "missed"}
    ]
    tips = _tips_for(problems, target)

    return {
        "target": target,
        "heard": heard,
        "duration": round(duration_s, 2),
        "tokens": tokens,
        "words": [item for item in tokens if item["word"]],
        "stats": {
            "total": total,
            "ok": ok,
            "unclear": unclear,
            "mispronounced": mispronounced,
            "wrong": wrong,
            "missed": missed,
            "extra": extra,
            "accuracy": accuracy,
            "completeness": completeness,
            "fluency": round(fluency, 1),
            "wpm": wpm,
            "pauses": pauses,
            "longest_gap": round(longest_gap, 2),
        },
        "score": score,
        "level": level,
        "tips": tips,
        "comment": _comment(score, accuracy, fluency, wpm, spoken_words),
        "problems": problems,
    }


def _fluency_score(wpm: float, wpm_range: tuple[int, int], duration_s: float, words: int) -> float:
    if words == 0:
        return 0.0
    low, high = wpm_range
    if low <= wpm <= high:
        base = 100.0
    elif wpm < low:
        base = 55 + 45 * (wpm / max(low, 1))
    else:
        base = max(45.0, 100 - (wpm - high) * 0.9)
    if duration_s < 1.0 and words <= 2:
        base = min(base, 70.0)
    return max(0.0, min(100.0, base))


def _pause_stats(word_times: list[dict] | None, duration_s: float) -> tuple[int, float]:
    if not word_times or len(word_times) < 2:
        return 0, 0.0
    pauses = 0
    longest = 0.0
    for previous, current in zip(word_times, word_times[1:]):
        gap = float(current.get("start", 0)) - float(previous.get("end", 0))
        if gap > longest:
            longest = gap
        if gap > PAUSE_THRESHOLD:
            pauses += 1
    return pauses, longest


def _tips_for(problems: list[dict], target: str) -> list[dict]:
    tips: list[dict] = []
    seen: set[str] = set()
    for item in problems:
        word = item["word"] or item["heard"]
        if not word:
            continue
        for pattern, issue, tip in TIPS:
            if re.search(pattern, word):
                if issue in seen:
                    continue
                seen.add(issue)
                tips.append({"word": word, "issue": issue, "tip": tip})
                break
        if len(tips) >= 3:
            break

    if not tips:
        # 全对也给一条针对句子本身的提醒，保持有反馈
        for pattern, issue, tip in TIPS:
            if re.search(pattern, " ".join(tokenize(target))):
                tips.append({"word": "", "issue": issue, "tip": tip})
                break
    if not tips:
        tips.append(
            {
                "word": "",
                "issue": "连读与节奏",
                "tip": "你已经读得很准了！下一步试试把词连起来读，句子中间不要停顿，重音放在实词上。",
            }
        )
    return tips


def _comment(score: int, accuracy: float, fluency: float, wpm: float, words: int) -> str:
    if words == 0:
        return "没有识别到英文语音。请靠近麦克风，稍微大声一点再试一次。"
    if score >= 92:
        return "非常棒，这句话已经很地道了。"
    if score >= 80:
        return "读得不错，个别词再清晰一点就更自然了。"
    if score >= 65:
        if accuracy < fluency:
            return "语速没问题，但有几处词没读准，先慢一点把每个词读清楚。"
        return "单词大部分读对了，试着更连贯一些，减少停顿。"
    if score >= 45:
        return "能听出来大意了。建议先点「慢速」听两遍，再跟着一句一句读。"
    return "这段还比较吃力。别急，先听慢速示范，把句子拆成两三个词一组跟着读。"


def _empty_result(target: str, heard: str, duration_s: float) -> dict:
    return {
        "target": target,
        "heard": heard,
        "duration": duration_s,
        "tokens": [],
        "words": [],
        "stats": {
            "total": 0,
            "ok": 0,
            "unclear": 0,
            "mispronounced": 0,
            "missed": 0,
            "wrong": 0,
            "extra": 0,
            "accuracy": 0,
            "completeness": 0,
            "fluency": 0,
            "wpm": 0,
            "pauses": 0,
            "longest_gap": 0,
        },
        "score": 0,
        "tips": [],
        "comment": "这句还没有标准答案。",
        "problems": [],
    }


# --------------------------------------------------------------------------- #
# 听写对比
# --------------------------------------------------------------------------- #
def dictation_diff(target: str, typed: str) -> dict:
    """逐词对比听写结果，给正确率和带标记的对照文本。"""
    target_tokens = tokenize(target)
    typed_tokens = tokenize(typed)
    matcher = difflib.SequenceMatcher(a=target_tokens, b=typed_tokens, autojunk=False)
    marks: list[dict] = []
    correct = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                marks.append({"word": target_tokens[i1 + offset], "status": "ok"})
                correct += 1
        elif tag == "replace":
            for offset in range(min(i2 - i1, j2 - j1)):
                marks.append(
                    {
                        "word": target_tokens[i1 + offset],
                        "typed": typed_tokens[j1 + offset],
                        "status": "wrong",
                    }
                )
            for offset in range(min(i2 - i1, j2 - j1), i2 - i1):
                marks.append({"word": target_tokens[i1 + offset], "status": "missed"})
        elif tag == "delete":
            for offset in range(i2 - i1):
                marks.append({"word": target_tokens[i1 + offset], "status": "missed"})
        elif tag == "insert":
            for offset in range(j2 - j1):
                marks.append({"word": typed_tokens[j1 + offset], "status": "extra"})
    total = len(target_tokens) or 1
    return {
        "marks": marks,
        "accuracy": round(100 * correct / total, 1),
        "correct": correct,
        "total": len(target_tokens),
    }


def now_stamp() -> str:
    return datetime.now().strftime("%H:%M:%S")