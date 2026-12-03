"""从 content/scenes.json 和 content/interviews.json 载入场景与面试类型。

内容放在 JSON 里，扩充场景就不用改代码；文件缺失时退回到一份最小可用的内置数据。
"""

from __future__ import annotations

import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONTENT_DIR = BASE_DIR / "content"

FALLBACK_SCENES = [
    {
        "id": "cafe",
        "name": "咖啡店点单",
        "icon": "local_cafe",
        "tag": "日常",
        "role": "咖啡店店员（barista）",
        "learner": "来买咖啡的顾客",
        "brief": "You are a friendly barista. The learner is a customer ordering a drink.",
        "desc_cn": "你在咖啡店点一杯咖啡，店员会问你要什么、热的还是冰的。",
        "phrases": ["Can I get a ...?", "A medium latte, please."],
        "starters": ["Hi there! What can I get for you?"],
    }
]

FALLBACK_INTERVIEWS = [
    {
        "id": "job_intro",
        "name": "工作面试 · 自我介绍",
        "icon": "badge",
        "tag": "求职",
        "role": "招聘经理（hiring manager）",
        "learner": "来面试的候选人",
        "brief": "You are a hiring manager interviewing the learner for a junior position.",
        "desc_cn": "面试官会让你做一分钟自我介绍，再问求职动机。",
        "questions": [
            "Could you introduce yourself in about one minute?",
            "Why are you interested in this position?",
        ],
    }
]


def _load(name: str, fallback: list[dict]) -> list[dict]:
    path = CONTENT_DIR / name
    if not path.exists():
        return list(fallback)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return list(fallback)
    items = data if isinstance(data, list) else data.get("items", [])
    cleaned: list[dict] = []
    for item in items:
        if not isinstance(item, dict) or not item.get("id") or not item.get("name"):
            continue
        item.setdefault("icon", "chat")
        item.setdefault("tag", "日常")
        item.setdefault("role", "对话伙伴")
        item.setdefault("learner", "学习者")
        item.setdefault("brief", "")
        item.setdefault("desc_cn", "")
        item.setdefault("phrases", [])
        item.setdefault("starters", ["Hi! How can I help you?"])
        cleaned.append(item)
    return cleaned or list(fallback)


SCENES: list[dict] = _load("scenes.json", FALLBACK_SCENES)
SCENE_MAP: dict[str, dict] = {scene["id"]: scene for scene in SCENES}
SCENE_DESC: dict[str, str] = {scene["id"]: scene.get("desc_cn", "") for scene in SCENES}

INTERVIEW_TYPES: list[dict] = _load("interviews.json", FALLBACK_INTERVIEWS)
for _item in INTERVIEW_TYPES:
    _item.setdefault("questions", [])
    _item.setdefault("cue_cards", [])
INTERVIEW_MAP: dict[str, dict] = {item["id"]: item for item in INTERVIEW_TYPES}
INTERVIEW_DESC: dict[str, str] = {item["id"]: item.get("desc_cn", "") for item in INTERVIEW_TYPES}

SCENE_TAGS: list[str] = sorted({scene.get("tag", "日常") for scene in SCENES})
INTERVIEW_TAGS: list[str] = sorted({item.get("tag", "求职") for item in INTERVIEW_TYPES})


def scene_icon(scene: dict) -> str:
    return f":material/{scene.get('icon', 'chat')}:"


def interview_icon(kind: dict) -> str:
    return f":material/{kind.get('icon', 'badge')}:"