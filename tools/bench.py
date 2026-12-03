"""延迟基准：确认对话一轮要花多久，慢的话好提前优化。"""

from __future__ import annotations

import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

from core import coach, config, db, llm, prompts  # noqa: E402

db.DB_PATH = config.DATA_DIR / "bench.db"
db.init_db()

settings = config.load_settings()
print(f"模型 {settings['model']} · num_ctx {settings['num_ctx']} · temperature {settings['temperature']}\n")


def timed(label: str, fn, repeat: int = 2) -> None:
    for index in range(repeat):
        started = time.time()
        result = fn()
        cost = time.time() - started
        preview = ""
        if isinstance(result, str):
            preview = result.replace("\n", " ")[:60]
        elif isinstance(result, dict):
            preview = str({k: result[k] for k in list(result)[:3]})[:80]
        print(f"  {label} #{index + 1}: {cost:.2f}s  {preview}")
    print()


timed("短问答", lambda: llm.simple_answer("You are terse.", "Reply with one word: pong", temperature=0.1), 2)

scene = prompts.SCENE_MAP["cafe"]
history = [{"role": "assistant", "content_en": "Hi, what can I get for you?"}]
timed(
    "对话一轮（JSON）",
    lambda: coach.conversation_turn(scene, "A1", history, "I want a coffee please.", show_cn=True),
    3,
)

timed(
    "面试点评（JSON）",
    lambda: coach.interview_evaluate(
        prompts.INTERVIEW_MAP["job_intro"],
        "A1",
        "Could you introduce yourself?",
        "My name is Wei. I am from China. I work in a company.",
    ),
    2,
)

timed(
    "单词补全（JSON）",
    lambda: coach.enrich_word("delicious"),
    2,
)

started = time.time()
summary = coach.conversation_summary(
    scene,
    "A1",
    [
        {"role": "assistant", "content_en": "Hi, what can I get for you?"},
        {"role": "user", "content_en": "I want a coffee please."},
        {"role": "assistant", "content_en": "Sure. Hot or iced?"},
        {"role": "user", "content_en": "Hot, please."},
    ],
)
print(f"  会话复盘: {time.time() - started:.2f}s  score={summary['score']} issues={len(summary['issues'])}")