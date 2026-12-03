"""检查情景对话的回复质量：AI 是否真的在扮演角色。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

from core import coach, config, db, prompts  # noqa: E402

db.DB_PATH = config.DATA_DIR / "bench.db"
db.init_db()

CASES = [
    ("cafe", "I want a coffee please.", "Hi, what can I get for you?"),
    ("cafe", "I very like this place.", "Sure. Hot or iced?"),
    ("doctor", "I have a headache and my throat hurt.", "What brings you in today?"),
    ("directions", "Excuse me, where is the train station?", "Hi, are you lost?"),
]

for scene_id, user_text, opener in CASES:
    scene = prompts.SCENE_MAP[scene_id]
    turn = coach.conversation_turn(
        scene, "A1", [{"role": "assistant", "content_en": opener}], user_text, show_cn=True
    )
    print(f"=== {scene['name']} ===")
    print(f"顾客说: {user_text}")
    print(f"AI 回:  {turn['reply']}")
    print(f"中文:   {turn['reply_cn']}")
    print(f"纠错:   {json.dumps(turn['correction'], ensure_ascii=False)}")
    print(f"新词:   {json.dumps(turn['new_words'], ensure_ascii=False)}")
    print(f"提示:   {turn['hint_cn']}")
    print()