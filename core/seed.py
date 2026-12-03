"""内置内容入口。

* 分级词库：content/wordbank.json → 首次运行导入数据库（4400 词）
* 跟读句库：content/sentences.json
* 最小对立对：content/minimal_pairs.json
* 精读文章：content/passages.json

内容都在 content/ 目录里，扩充内容不需要改代码。
"""

from __future__ import annotations

from . import db
from .config import BASE_DIR
from .content import minimal_pairs, passages, sentences, wordbank

# 万一 content/ 被删了，也还能跑起来
FALLBACK_SENTENCES: list[dict] = [
    {"text": "Good morning. How are you today?", "cn": "早上好，你今天怎么样？", "focus": "日常问候", "level": "A1"},
    {"text": "Can I get a large coffee, please?", "cn": "请给我一杯大杯咖啡好吗？", "focus": "点单", "level": "A1"},
    {"text": "I think this is the right thing.", "cn": "我觉得这是对的。", "focus": "th 音", "level": "A2"},
    {"text": "Could you speak more slowly, please?", "cn": "你能说慢一点吗？", "focus": "求助表达", "level": "A1"},
]

FALLBACK_PAIRS: list[dict] = [
    {"a": "ship", "b": "sheep", "focus": "短音 ɪ / 长音 iː", "tip": "ship 短促，sheep 要把 iː 拉长。", "example_en": "The ship is full of sheep.", "example_cn": "船上装满了羊。"},
    {"a": "bad", "b": "bed", "focus": "æ / e", "tip": "bad 嘴巴张得更大。", "example_en": "The bed is not bad.", "example_cn": "这张床还不错。"},
]

FALLBACK_PASSAGES: list[dict] = [
    {
        "id": "morning",
        "title": "My morning",
        "title_cn": "我的早晨",
        "level": "A1",
        "tag": "日常",
        "paragraphs": [
            "I get up at seven every morning. First, I open the window and drink a glass of water.",
            "Then I make a cup of coffee and eat some bread.",
        ],
    }
]

PRON_SENTENCES: list[dict] = sentences() or FALLBACK_SENTENCES
MINIMAL_PAIRS: list[dict] = minimal_pairs() or FALLBACK_PAIRS
READING_PASSAGES: list[dict] = passages() or FALLBACK_PASSAGES


def ensure_seeded() -> int:
    """把分级词库同步进数据库。

    * 第一次运行：全量导入
    * 之后只要 content/wordbank.json 变了（补例句、改释义）：自动重新导入
    """
    entries = wordbank()
    if not entries:
        return 0

    version = _bank_version()
    if db.wordbank_count() > 0 and db.wordbank_version() == version:
        return 0

    imported = db.import_wordbank(entries, replace=True)
    db.set_wordbank_version(version)
    # 释义改了，生词表里那些从词库复制过来的释义也要跟着更新
    db.refresh_personal_words()
    return imported


def _bank_version() -> str:
    """用文件大小 + 修改时间做版本号，改了内容就会触发重新导入。"""
    path = BASE_DIR / "content" / "wordbank.json"
    try:
        stat = path.stat()
    except OSError:
        return "missing"
    return f"{stat.st_size}-{int(stat.st_mtime)}"


def sentences_by_focus() -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for item in PRON_SENTENCES:
        grouped.setdefault(item.get("focus", "其他"), []).append(item)
    return grouped


def passage_by_id(passage_id: str) -> dict | None:
    return next((item for item in READING_PASSAGES if item.get("id") == passage_id), None)


def sentences_by_level(level: str) -> list[dict]:
    return [item for item in PRON_SENTENCES if item.get("level") == level] or PRON_SENTENCES