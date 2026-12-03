"""内容资源加载：分级词库、地道表达、句库、文章。

这些都放在 content/ 目录下的 JSON 里（由 tools/ 下的脚本生成或手写），
运行时只读一次并缓存在内存里。
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONTENT_DIR = BASE_DIR / "content"

DEFAULT_IDIOMS: dict = {
    "replacements": [],
    "functions": [],
    "reductions": [],
    "shadowing": [],
}


def _load(name: str, default):
    path = CONTENT_DIR / name
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


@lru_cache(maxsize=1)
def wordbank() -> list[dict]:
    return _load("wordbank.json", [])


@lru_cache(maxsize=1)
def idioms() -> dict:
    data = _load("idioms.json", dict(DEFAULT_IDIOMS))
    for key, value in DEFAULT_IDIOMS.items():
        data.setdefault(key, value)
    return data


@lru_cache(maxsize=1)
def sentences() -> list[dict]:
    return _load("sentences.json", [])


@lru_cache(maxsize=1)
def passages() -> list[dict]:
    return _load("passages.json", [])


@lru_cache(maxsize=1)
def minimal_pairs() -> list[dict]:
    return _load("minimal_pairs.json", [])


@lru_cache(maxsize=1)
def readings() -> list[dict]:
    """高质量阅读库：原创短文 + 公有领域经典片段。"""
    return _load("readings.json", [])


def readings_by_type(kind: str | None = None, level: str | None = None) -> list[dict]:
    items = readings()
    if kind and kind != "全部":
        items = [item for item in items if item.get("type") == kind]
    if level and level != "全部":
        items = [item for item in items if item.get("level") == level]
    return items


def reading_by_id(reading_id: str) -> dict | None:
    return next((item for item in readings() if item.get("id") == reading_id), None)


def wordbank_stats() -> dict:
    items = wordbank()
    tiers: dict[str, int] = {}
    with_example = 0
    for item in items:
        tiers[item["tier"]] = tiers.get(item["tier"], 0) + 1
        if item.get("example_en"):
            with_example += 1
    return {"total": len(items), "tiers": tiers, "with_example": with_example}


def sentences_by_focus() -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for item in sentences():
        grouped.setdefault(item.get("focus", "其他"), []).append(item)
    return grouped


def passages_by_level(level: str | None = None) -> list[dict]:
    items = passages()
    if level:
        return [item for item in items if item.get("level") == level]
    return items


def passage_by_id(passage_id: str) -> dict | None:
    return next((item for item in passages() if item.get("id") == passage_id), None)


def reload_all() -> None:
    """内容文件更新后调用，清掉缓存。"""
    for func in (wordbank, idioms, sentences, passages, minimal_pairs):
        func.cache_clear()