"""关键交互的冒烟测试：在无浏览器的情况下把「有状态」的界面跑一遍。

覆盖：发音评分卡、背单词复习卡、情景对话历史、地道口语卡片。
"""

from __future__ import annotations

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

from core import config, db, scoring, seed  # noqa: E402

db.DB_PATH = config.DATA_DIR / "flowtest.db"
Path(db.DB_PATH).unlink(missing_ok=True)
db.init_db()
seed.ensure_seeded()

from streamlit.testing.v1 import AppTest  # noqa: E402

failures: list[tuple[str, str]] = []


def check(name: str, app: AppTest, verify=None) -> None:
    app.run()
    if app.exception:
        item = app.exception[0]
        try:
            message = str(item.value)
        except Exception:  # noqa: BLE001
            message = "（无法读取异常）"
        failures.append((name, message))
        print(f"[FAIL] {name}: {message.splitlines()[0]}")
        return
    if verify is not None:
        try:
            detail = verify(app)
        except AssertionError as exc:
            failures.append((name, str(exc)))
            print(f"[FAIL] {name}: {exc}")
            return
        print(f"[ ok ] {name}  {detail or ''}")
    else:
        print(f"[ ok ] {name}")


# --------------------------------------------------------------------------- #
# 1. 发音页：预置一个评分结果
# --------------------------------------------------------------------------- #
target = seed.PRON_SENTENCES[0]
analysis = scoring.analyze(
    target["text"],
    target["text"].lower().replace(",", ""),
    3.0,
    level="A1",
    wpm_range=(45, 80),
)
analysis["heard"] = target["text"]

app = AppTest.from_file(str(BASE / "app_pages/pronunciation.py"), default_timeout=120)
app.session_state["level"] = "A1"
app.session_state["pron_target"] = {"text": target["text"], "cn": target["cn"], "focus": target["focus"]}
app.session_state["pron_result"] = analysis


def verify_pron(app: AppTest) -> str:
    metrics = [str(item.value) for item in app.metric]
    assert metrics, "评分卡没有渲染出任何 metric"
    assert any(str(analysis["score"]) == value for value in metrics), f"分数没出现: {metrics}"
    return f"分数 {analysis['score']}"


check("发音页（有评分）", app, verify_pron)

# --------------------------------------------------------------------------- #
# 2. 背单词：从词库取一个词加进复习队列
# --------------------------------------------------------------------------- #
pick = db.wordbank_next("A1", 1)[0]
db.add_word_from_bank(pick["word"])
first = db.find_word(pick["word"])
db.apply_review(first["id"], 4)

app2 = AppTest.from_file(str(BASE / "app_pages/vocabulary.py"), default_timeout=120)
app2.session_state["level"] = "A1"
app2.session_state["review_queue"] = [first["id"]]
app2.session_state["review_pos"] = 0


def verify_vocab(app: AppTest) -> str:
    text = "\n".join(str(item.value) for item in app.markdown)
    assert first["word"] in text, f"卡片里没有出现单词 {first['word']}"
    return f"卡片：{first['word']}"


check("背单词（复习卡片）", app2, verify_vocab)

# --------------------------------------------------------------------------- #
# 3. 情景对话：带一段历史记录
# --------------------------------------------------------------------------- #
history = [
    {
        "role": "assistant",
        "content_en": "Hi, what can I get for you?",
        "content_cn": "你好，要点什么？",
        "extra": {"hint_cn": "Can I get a coffee, please?"},
    },
    {"role": "user", "content_en": "I very like this place.", "content_cn": "", "extra": {}},
    {
        "role": "assistant",
        "content_en": "Great! What drink would you like?",
        "content_cn": "很好！你想喝什么？",
        "extra": {
            "correction": {
                "has_issue": True,
                "original": "I very like this place.",
                "better": "I really like this place.",
                "explanation": "very 应该用 really。",
                "category": "naturalness",
            },
            "new_words": [{"word": "iced", "meaning_cn": "加冰的"}],
            "hint_cn": "A latte, please.",
        },
    },
]

app3 = AppTest.from_file(str(BASE / "app_pages/conversation.py"), default_timeout=120)
app3.session_state["level"] = "A1"
app3.session_state["conv"] = {
    "scene_id": "cafe",
    "conversation_id": None,
    "history": history,
    "summary": None,
    "autoplayed": set(),
}


def verify_conv(app: AppTest) -> str:
    text = "\n".join(str(item.value) for item in app.markdown)
    assert "really" in text, "纠错卡片没有渲染出来"
    return "纠错卡片正常"


check("情景对话（有历史）", app3, verify_conv)

# --------------------------------------------------------------------------- #
# 4. 地道口语：卡片与筛选
# --------------------------------------------------------------------------- #
app4 = AppTest.from_file(str(BASE / "app_pages/idioms.py"), default_timeout=120)
app4.session_state["level"] = "A1"


def _all_text(app: AppTest) -> str:
    parts = []
    for attr in ("markdown", "caption", "subheader", "title", "text", "info", "success", "warning"):
        for item in getattr(app, attr, []) or []:
            try:
                parts.append(str(item.value))
            except Exception:  # noqa: BLE001
                continue
    return "\n".join(parts)


def verify_idioms(app: AppTest) -> str:
    text = _all_text(app)
    assert "课本里你可能这么说" in text, "表达升级卡片没有渲染"
    assert "How's it going" in text or "表达升级" in text, "表达内容缺失"
    return f"markdown {len(app.markdown)} 个"


check("地道口语", app4, verify_idioms)

# --------------------------------------------------------------------------- #
# 5. 错题本：先写一条错误记录
# --------------------------------------------------------------------------- #
db.log_error(
    "I very like this place.",
    "I really like this place.",
    category="naturalness",
    why="very 不能直接修饰动词。",
    source="对话",
    scene="咖啡店点单",
)

app5 = AppTest.from_file(str(BASE / "app_pages/errors.py"), default_timeout=120)


def verify_errors(app: AppTest) -> str:
    text = "\n".join(str(item.value) for item in app.markdown)
    assert "I very like this place." in text, "错题没有出现在复练卡里"
    return "错题卡片正常"


check("错题本", app5, verify_errors)

print("\n" + "=" * 56)
total = 5
print(f"通过 {total - len(failures)} / {total} 项")
sys.exit(0 if not failures else 1)