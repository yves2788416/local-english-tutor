"""页面冒烟测试：用 Streamlit 的 AppTest 在不开浏览器的情况下跑一遍所有页面。

用法：
    .venv\\Scripts\\python.exe tools\\smoke_pages.py
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

from core import config, db  # noqa: E402

# 用独立的测试库，避免污染真实学习数据
db.DB_PATH = config.DATA_DIR / "smoketest.db"
Path(db.DB_PATH).unlink(missing_ok=True)
db.init_db()

from core import seed  # noqa: E402

seed.ensure_seeded()

from streamlit.testing.v1 import AppTest  # noqa: E402

PAGES = [
    "app_pages/home.py",
    "app_pages/conversation.py",
    "app_pages/freetalk.py",
    "app_pages/pronunciation.py",
    "app_pages/vocabulary.py",
    "app_pages/idioms.py",
    "app_pages/interview.py",
    "app_pages/reading.py",
    "app_pages/wordbank.py",
    "app_pages/library.py",
    "app_pages/errors.py",
    "app_pages/history.py",
    "app_pages/settings.py",
    "app_pages/help.py",
]


def describe(elements) -> str:
    messages = []
    for item in elements:
        text = ""
        for attr in ("value", "message", "body"):
            try:
                value = getattr(item, attr)
            except Exception:  # noqa: BLE001
                continue
            if value:
                text = str(value)
                break
        messages.append(text or "（无法读取异常详情）")
    return "\n".join(messages)


failures: list[tuple[str, str]] = []

app = AppTest.from_file(str(BASE / "streamlit_app.py"), default_timeout=180)
app.session_state["level"] = "A1"
app.run()

if app.exception:
    failures.append(("streamlit_app.py（默认页）", describe(app.exception)))
    print(f"[FAIL] 入口页面\n{describe(app.exception)}\n")
else:
    print(f"[ ok ] streamlit_app.py -> app_pages/home.py")

for page in PAGES:
    try:
        app.switch_page(page)
        app.run()
        if app.exception:
            detail = describe(app.exception)
            failures.append((page, detail))
            print(f"[FAIL] {page}\n{detail}\n")
        else:
            widgets = (
                len(app.button) + len(app.text_input) + len(app.selectbox)
                + len(app.markdown) + len(app.metric) + len(app.tabs)
            )
            print(f"[ ok ] {page}  (元素 {widgets} 个)")
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        failures.append((page, f"{type(exc).__name__}: {exc}"))
        print(f"[ERR ] {page}: {exc}")

print("\n" + "=" * 56)
total = len(PAGES) + 1
print(f"通过 {total - len(failures)} / {total} 个页面")
for page, error in failures:
    first = error.splitlines()[0] if error else ""
    print(f"  - {page}: {first}")
sys.exit(0 if not failures else 1)