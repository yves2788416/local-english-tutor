"""全局配置、路径与用户设置的读写。

所有路径都挂在项目根目录下，方便整个文件夹拷贝/搬到别的电脑。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
AUDIO_DIR = DATA_DIR / "audio_cache"
TMP_DIR = DATA_DIR / "tmp"
MODEL_DIR = DATA_DIR / "models"
WHISPER_DIR = MODEL_DIR / "whisper"
DB_PATH = DATA_DIR / "app.db"
SETTINGS_PATH = DATA_DIR / "settings.json"

for _folder in (DATA_DIR, AUDIO_DIR, TMP_DIR, MODEL_DIR, WHISPER_DIR):
    _folder.mkdir(parents=True, exist_ok=True)

# 让 HuggingFace / faster-whisper 的模型都落在项目内，避免写系统目录。
os.environ.setdefault("HF_HOME", str(MODEL_DIR / "hf"))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(MODEL_DIR / "hf" / "hub"))
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("OMP_NUM_THREADS", "4")

# 英语水平：影响用词难度、句子长度和中文辅助的程度。
LEVELS = {
    "A1": {
        "label": "入门 A1",
        "desc": "能看懂简单句，但开口很吃力",
        "prompt": "CEFR A1。只用最常用的 500 个词，每句不超过 10 个词。多用一般现在时。允许中文辅助。",
        "max_sentence_words": 9,
        "wpm_range": (45, 80),
    },
    "A2": {
        "label": "基础 A2",
        "desc": "能说简单日常句子，但常卡壳",
        "prompt": "CEFR A2。用常见 1000 词，每句不超过 14 个词，可以用简单过去时和将来时。",
        "max_sentence_words": 13,
        "wpm_range": (60, 95),
    },
    "B1": {
        "label": "进阶 B1",
        "desc": "日常交流基本顺畅，想更自然",
        "prompt": "CEFR B1。用常见 2000 词，句子可以稍复杂，多用连接词和地道搭配。",
        "max_sentence_words": 18,
        "wpm_range": (85, 120),
    },
    "B2": {
        "label": "中高级 B2",
        "desc": "能流畅表达，想更地道精准",
        "prompt": "CEFR B2。要求表达地道、有细节，使用地道搭配和进阶词汇，减少通用词。",
        "max_sentence_words": 24,
        "wpm_range": (110, 145),
    },
}

VOICES = {
    "Aria · 美音女声（清晰）": "en-US-AriaNeural",
    "Jenny · 美音女声（温柔）": "en-US-JennyNeural",
    "Guy · 美音男声（低沉）": "en-US-GuyNeural",
    "Ana · 美音童声（慢速友好）": "en-US-AnaNeural",
    "Sonia · 英音女声": "en-GB-SoniaNeural",
    "Ryan · 英音男声": "en-GB-RyanNeural",
}

RATES = {
    "很慢（适合跟读）": "-25%",
    "慢速（推荐入门）": "-12%",
    "正常": "+0%",
    "稍快（挑战）": "+12%",
}

DEFAULT_SETTINGS: dict = {
    "backend": "ollama",
    "ollama_base": "http://127.0.0.1:11434",
    "openai_base": "http://127.0.0.1:1234/v1",
    "openai_key": "local",
    "model": "qwen2.5:7b-instruct",
    "temperature": 0.6,
    "num_ctx": 6144,
    "level": "A1",
    "voice": "en-US-AriaNeural",
    "rate": "-12%",
    "autoplay": True,
    "show_cn": True,
    "asr_model": "small",
    "asr_enabled": True,
    "goal_new_words": 8,
    "goal_reviews": 20,
    "goal_pron": 5,
    "goal_minutes": 15,
    "learner_name": "同学",
}


def load_settings() -> dict:
    """读取设置；文件不存在或缺字段时用默认值补齐。"""
    settings = dict(DEFAULT_SETTINGS)
    try:
        if SETTINGS_PATH.exists():
            raw = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key, value in raw.items():
                    if key in settings:
                        settings[key] = value
    except (json.JSONDecodeError, OSError):
        pass
    return settings


def save_settings(settings: dict) -> None:
    payload = {key: settings.get(key, default) for key, default in DEFAULT_SETTINGS.items()}
    SETTINGS_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def update_settings(**changes) -> dict:
    settings = load_settings()
    for key, value in changes.items():
        if key in DEFAULT_SETTINGS:
            settings[key] = value
    save_settings(settings)
    return settings


def level_info(level: str | None = None) -> dict:
    settings = load_settings()
    return LEVELS.get(level or settings.get("level", "A1"), LEVELS["A1"])


def voice_label(voice_id: str) -> str:
    for label, vid in VOICES.items():
        if vid == voice_id:
            return label
    return voice_id