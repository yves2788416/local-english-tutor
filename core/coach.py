"""教学动作层：把「提示词 + 模型调用 + 解析」封装成页面可以直接用的函数。

页面只负责渲染，这里负责：
* 对话一轮、会话复盘、面试点评、发音点评；
* 单词补全、主题词表生成、句子讲解（这三类会缓存，避免重复花钱/花时间）。
"""

from __future__ import annotations

import difflib
import json

import streamlit as st

from . import db, llm, prompts, scoring
from .config import level_info


def _level(level: str | None = None) -> str:
    return level or str(st.session_state.get("level", "A1"))


# --------------------------------------------------------------------------- #
# 情景对话
# --------------------------------------------------------------------------- #
def conversation_turn(
    scene: dict,
    level: str,
    history: list[dict],
    user_text: str,
    show_cn: bool = True,
) -> dict:
    """一轮对话 = 两次专门的小请求：先让 AI 以角色回话，再单独挑错。

    7B 模型一次干太多事容易走样（比如把学员的话当成自己的回复），
    拆开之后两件事都稳得多，而且「挑错」可以按句子缓存，重复说同一句时瞬间出结果。
    """
    reply_data = _reply(scene, level, history, user_text, show_cn)

    try:
        correction = check_sentence(user_text, level)
    except llm.LLMError:
        # 挑错失败不影响接着聊
        correction = {
            "has_issue": False,
            "better": user_text,
            "explanation": "",
            "category": "none",
        }

    new_words = []
    for item in reply_data.get("new_words") or []:
        if isinstance(item, dict) and item.get("word"):
            word = str(item["word"]).strip()
            if word and not db.find_word(word):
                new_words.append(
                    {"word": word, "meaning_cn": str(item.get("meaning_cn", "")).strip()}
                )

    # 被纠正过的句子自动进错题本，形成「说错 → 记录 → 复练」的闭环
    if correction["has_issue"]:
        db.log_error(
            user_text,
            correction["better"],
            category=correction["category"],
            why=correction["explanation"],
            source="对话",
            scene=scene.get("name", ""),
        )

    return {
        "reply": reply_data["reply"],
        "reply_cn": reply_data["reply_cn"],
        "is_correct": not correction["has_issue"],
        "correction": {
            "has_issue": correction["has_issue"],
            "original": user_text.strip(),
            "better": correction["better"],
            "explanation": correction["explanation"],
            "category": correction["category"],
        },
        "new_words": new_words[:2],
        "hint_cn": reply_data["hint_en"],
    }


def _reply(scene: dict, level: str, history: list[dict], user_text: str, show_cn: bool) -> dict:
    system = prompts.conversation_system(scene, level, show_cn)
    messages = prompts.conversation_messages(system, history, user_text)
    data = llm.chat_json(messages, prompts.CONVERSATION_SCHEMA, temperature=0.45)
    reply = str(data.get("reply") or "").strip()

    if not _valid_reply(reply, user_text):
        retry = messages + [
            {"role": "assistant", "content": json.dumps(data, ensure_ascii=False)},
            {
                "role": "user",
                "content": (
                    "上一次的 reply 不合格：必须以问号结尾、只能是 1-2 句短句、"
                    "而且不能重复学员说的话。请重新输出 JSON。"
                ),
            },
        ]
        try:
            data = llm.chat_json(retry, prompts.CONVERSATION_SCHEMA, temperature=0.45)
            reply = str(data.get("reply") or "").strip()
        except llm.LLMError:
            pass

    if not _valid_reply(reply, user_text):
        starters = scene.get("starters") or ["Could you tell me a bit more?"]
        reply = starters[-1]

    return {
        "reply": reply,
        "reply_cn": str(data.get("reply_cn") or "").strip(),
        "hint_en": str(data.get("hint_en") or "").strip(),
        "new_words": data.get("new_words") or [],
    }


def _valid_reply(reply: str, user_text: str) -> bool:
    text = (reply or "").strip()
    if not text or not text.endswith("?"):
        return False
    words = text.split()
    if len(words) < 2 or len(words) > 45:
        return False
    return not _is_echo(text, user_text)


def _is_echo(reply: str, user_text: str) -> bool:
    left = scoring.normalize(reply)
    right = scoring.normalize(user_text)
    if not left or not right:
        return False
    if left == right:
        return True
    return left in right or right in left


def _plausible_rewrite(original: str, better: str) -> bool:
    """改动应该大体保留原句，否则多半是模型改错了对象。"""
    user_tokens = set(scoring.tokenize(original))
    better_tokens = set(scoring.tokenize(better))
    if not user_tokens or not better_tokens:
        return False
    overlap = len(user_tokens & better_tokens) / max(1, len(user_tokens))
    ratio = difflib.SequenceMatcher(
        None, scoring.normalize(original), scoring.normalize(better)
    ).ratio()
    return overlap >= 0.5 or ratio >= 0.45


@st.cache_data(ttl="30d", max_entries=2000, show_spinner=False)
def check_sentence(sentence: str, level: str) -> dict:
    """只做「挑一句错」的一次调用；同一句话会命中缓存。"""
    messages = [
        {"role": "system", "content": prompts.correction_system(level)},
        {"role": "user", "content": f"学员：{sentence.strip()}"},
    ]
    data = llm.chat_json(messages, prompts.CORRECTION_SCHEMA, temperature=0.25)

    original = sentence.strip()
    better = str(data.get("better") or "").strip()
    explanation = str(data.get("explanation") or "").strip()
    category = str(data.get("category") or "none").strip()

    # 不信模型给的 has_issue（它常常一律写 false），以 better 是否真的改了为准
    has_issue = (
        bool(better)
        and scoring.normalize(better) != scoring.normalize(original)
        and _plausible_rewrite(original, better)
    )

    if has_issue:
        if not explanation:
            explanation = f"更自然的说法：{better}"
        if category in {"", "none"}:
            category = "naturalness"
    else:
        better = original
        explanation = ""
        category = "none"

    return {
        "has_issue": has_issue,
        "better": better,
        "explanation": explanation,
        "category": category,
    }


def conversation_summary(scene: dict, level: str, transcript: list[dict]) -> dict:
    lines = []
    for item in transcript:
        speaker = "学员" if item.get("role") == "user" else "Ellie"
        lines.append(f"{speaker}: {item.get('content_en', '')}")
    messages = [
        {"role": "system", "content": prompts.summary_system(scene, level)},
        {"role": "user", "content": "对话记录：\n" + "\n".join(lines[-40:])},
    ]
    data = llm.chat_json(messages, prompts.SUMMARY_SCHEMA, temperature=0.4)

    issues = []
    for item in data.get("issues") or []:
        if isinstance(item, dict):
            issues.append(
                {
                    "original": str(item.get("original", "")),
                    "better": str(item.get("better", "")),
                    "why": str(item.get("why", "")),
                }
            )
    return {
        "score": int(data.get("score", 0) or 0),
        "good_points": [str(item) for item in data.get("good_points") or []],
        "issues": issues,
        "next_steps": [str(item) for item in data.get("next_steps") or []],
        "encouragement": str(data.get("encouragement", "")),
    }


# --------------------------------------------------------------------------- #
# 发音点评
# --------------------------------------------------------------------------- #
@st.cache_data(ttl="30d", max_entries=800, show_spinner=False)
def pron_coach(target: str, heard: str, score: int, problems_key: str, level: str) -> dict:
    """缓存键用拼接好的字符串，避免 dict 里浮点数导致缓存不命中。"""
    words = []
    for chunk in problems_key.split("|"):
        if not chunk:
            continue
        word, status = chunk.split(":", 1) if ":" in chunk else (chunk, "wrong")
        words.append({"word": word, "status": status})
    payload = {
        "target": target,
        "heard": heard,
        "score": score,
        "words": words,
        "tips": [],
        "level": level,
    }
    messages = prompts.pronunciation_messages(payload)
    data = llm.chat_json(messages, prompts.PRONUNCIATION_SCHEMA, temperature=0.35)
    fixes = []
    for item in data.get("fixes") or []:
        if isinstance(item, dict) and item.get("tip_cn"):
            fixes.append({"word": str(item.get("word", "")), "tip_cn": str(item.get("tip_cn"))})
    drill = data.get("drill") or {}
    return {
        "summary_cn": str(data.get("summary_cn", "")),
        "fixes": fixes,
        "drill": {
            "sentence": str(drill.get("sentence", "")),
            "focus_cn": str(drill.get("focus_cn", "")),
        },
    }


# --------------------------------------------------------------------------- #
# 面试 / 口试
# --------------------------------------------------------------------------- #
def interview_evaluate(
    kind: dict,
    level: str,
    question: str,
    answer: str,
    asked: int = 1,
    total: int = 4,
) -> dict:
    system = prompts.interview_system(kind, level, question, asked, total)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": f"题目：{question}\n学员的回答：{answer}"},
    ]
    data = llm.chat_json(messages, prompts.ANSWER_SCHEMA, temperature=0.45)
    scores = data.get("scores") or {}

    def _score(value) -> int:
        try:
            return max(0, min(100, int(value)))
        except (TypeError, ValueError):
            return 0

    return {
        "comment_cn": str(data.get("comment_cn", "")),
        "scores": {
            "fluency": _score(scores.get("fluency")),
            "grammar": _score(scores.get("grammar")),
            "vocabulary": _score(scores.get("vocabulary")),
            "content": _score(scores.get("content")),
        },
        "better_version": str(data.get("better_version", "")),
        "key_points": [str(item) for item in data.get("key_points") or []],
        "follow_up": str(data.get("follow_up", "") or "").strip(),
    }


def interview_report(kind: dict, level: str, transcript: list[dict]) -> dict:
    lines = []
    for item in transcript:
        speaker = "面试官" if item.get("role") == "assistant" else "学员"
        lines.append(f"{speaker}: {item.get('content_en', '')}")
    messages = [
        {"role": "system", "content": prompts.interview_report_system(kind, level)},
        {"role": "user", "content": "面试记录：\n" + "\n".join(lines[-40:])},
    ]
    data = llm.chat_json(messages, prompts.SUMMARY_SCHEMA, temperature=0.65)
    issues = []
    for item in data.get("issues") or []:
        if isinstance(item, dict):
            issues.append(
                {
                    "original": str(item.get("original", "")),
                    "better": str(item.get("better", "")),
                    "why": str(item.get("why", "")),
                }
            )
    return {
        "score": int(data.get("score", 0) or 0),
        "good_points": [str(item) for item in data.get("good_points") or []],
        "issues": issues,
        "next_steps": [str(item) for item in data.get("next_steps") or []],
        "encouragement": str(data.get("encouragement", "")),
    }


# --------------------------------------------------------------------------- #
# 词汇
# --------------------------------------------------------------------------- #
@st.cache_data(ttl="30d", max_entries=600, show_spinner=False)
def enrich_word(word: str) -> dict:
    messages = [
        {"role": "system", "content": prompts.word_system()},
        {"role": "user", "content": f"单词：{word}\n学员水平：{level_info(_level())['label']}"},
    ]
    try:
        data = llm.chat_json(messages, prompts.WORD_SCHEMA, temperature=0.5)
    except llm.LLMError as exc:
        return {"word": word, "error": str(exc)}

    return {
        "word": str(data.get("word") or word).strip(),
        "phonetic": str(data.get("phonetic", "")).strip(),
        "pos": str(data.get("pos", "")).strip(),
        "meaning_cn": str(data.get("meaning_cn", "")).strip(),
        "example_en": str(data.get("example_en", "")).strip(),
        "example_cn": str(data.get("example_cn", "")).strip(),
        "collocations": [str(item) for item in data.get("collocations") or []],
        "distractors": [str(item) for item in data.get("distractors") or []],
    }


@st.cache_data(ttl="30d", max_entries=200, show_spinner=False)
def generate_wordlist(theme: str, level: str, count: int) -> list[dict]:
    messages = [
        {"role": "system", "content": prompts.wordlist_system(theme, level, count)},
        {"role": "user", "content": f"请生成 {count} 个和「{theme}」相关的单词。"},
    ]
    data = llm.chat_json(messages, prompts.WORDLIST_SCHEMA, temperature=0.7)
    words = []
    seen: set[str] = set()
    for item in data.get("words") or []:
        if not isinstance(item, dict):
            continue
        word = str(item.get("word", "")).strip()
        if not word or word.lower() in seen:
            continue
        seen.add(word.lower())
        words.append(
            {
                "word": word,
                "phonetic": str(item.get("phonetic", "")),
                "pos": str(item.get("pos", "")),
                "meaning": str(item.get("meaning_cn", "")),
                "example": str(item.get("example_en", "")),
                "example_cn": str(item.get("example_cn", "")),
                "tags": theme,
            }
        )
    return words


# --------------------------------------------------------------------------- #
# 精读
# --------------------------------------------------------------------------- #
@st.cache_data(ttl="30d", max_entries=600, show_spinner=False)
def explain_sentence(sentence: str, level: str) -> dict:
    messages = [
        {"role": "system", "content": prompts.reading_system(level)},
        {"role": "user", "content": f"句子：{sentence}"},
    ]
    data = llm.chat_json(messages, prompts.READING_SCHEMA, temperature=0.35)
    grammar = []
    for item in data.get("grammar") or []:
        if isinstance(item, dict):
            grammar.append(
                {
                    "point": str(item.get("point", "")),
                    "explain_cn": str(item.get("explain_cn", "")),
                }
            )
    key_words = []
    for item in data.get("key_words") or []:
        if isinstance(item, dict) and item.get("word"):
            key_words.append(
                {
                    "word": str(item.get("word")),
                    "phonetic": str(item.get("phonetic", "")),
                    "meaning_cn": str(item.get("meaning_cn", "")),
                }
            )
    return {
        "translation_cn": str(data.get("translation_cn", "")),
        "grammar": grammar,
        "key_words": key_words,
        "paraphrase": str(data.get("paraphrase", "")),
        "question_en": str(data.get("question_en", "")),
    }


def dictation_feedback(sentence: str, typed: str, level: str) -> str:
    messages = [
        {"role": "system", "content": prompts.dictation_system(level)},
        {"role": "user", "content": f"标准句子：{sentence}\n学员听写：{typed}"},
    ]
    return llm.chat(messages, temperature=0.3)

def free_talk_turn(
    level: str,
    topic: dict,
    history: list[dict],
    user_text: str,
    target_words: list[dict] | None = None,
    show_cn: bool = True,
) -> dict:
    """自由聊天的一轮：语伴回话 + 挑错 + 统计这一句用上了哪些目标词。

    和情景对话一样拆成两次请求：先让模型专心说话，再单独挑错。
    """
    system = prompts.free_talk_system(level, topic, target_words or [], show_cn)
    messages = prompts.conversation_messages(system, history, user_text)
    data = llm.chat_json(messages, prompts.CONVERSATION_SCHEMA, temperature=0.6)
    reply = str(data.get("reply") or "").strip()

    if not _valid_reply(reply, user_text):
        retry = messages + [
            {"role": "assistant", "content": json.dumps(data, ensure_ascii=False)},
            {
                "role": "user",
                "content": (
                    "上一次的 reply 不合格：必须以问号结尾、只能是 1-2 句短句、"
                    "而且不能重复学员说的话。请重新输出 JSON。"
                ),
            },
        ]
        try:
            data = llm.chat_json(retry, prompts.CONVERSATION_SCHEMA, temperature=0.6)
            reply = str(data.get("reply") or "").strip()
        except llm.LLMError:
            pass

    if not _valid_reply(reply, user_text):
        reply = "That sounds interesting. Can you tell me more about it?"

    try:
        correction = check_sentence(user_text, level)
    except llm.LLMError:
        correction = {"has_issue": False, "better": user_text, "explanation": "", "category": "none"}

    used = [
        item["word"]
        for item in (target_words or [])
        if scoring.contains_word(user_text, item["word"])
    ]

    if correction["has_issue"]:
        db.log_error(
            user_text,
            correction["better"],
            category=correction["category"],
            why=correction["explanation"],
            source="自由聊",
            scene=topic.get("name", ""),
        )

    new_words = []
    for item in data.get("new_words") or []:
        if isinstance(item, dict) and item.get("word"):
            word = str(item["word"]).strip()
            if word and not db.find_word(word):
                new_words.append(
                    {"word": word, "meaning_cn": str(item.get("meaning_cn", "")).strip()}
                )

    return {
        "reply": reply,
        "reply_cn": str(data.get("reply_cn") or "").strip(),
        "hint_cn": str(data.get("hint_en") or "").strip(),
        "new_words": new_words[:2],
        "used_words": used,
        "correction": {
            "has_issue": correction["has_issue"],
            "original": user_text.strip(),
            "better": correction["better"],
            "explanation": correction["explanation"],
            "category": correction["category"],
        },
    }