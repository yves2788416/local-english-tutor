"""扫描全项目用到的 Material 图标名，找出不合法的那些。

Streamlit 对 `icon=` / `avatar=` 会做严格校验，写错一个名字整页就抛异常。
图标名清单直接从 streamlit 包里读，避免靠记忆。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

import streamlit  # noqa: E402

ICON_FILE = Path(streamlit.__file__).parent / "material_icon_names.py"
VALID = set(re.findall(r'"([a-z0-9_]+)"', ICON_FILE.read_text(encoding="utf-8")))
print(f"合法图标 {len(VALID)} 个")

MATERIAL_RE = re.compile(r":material/([a-z0-9_]+):")
JSON_ICON_RE = re.compile(r'"icon"\s*:\s*"([a-z0-9_]+)"')

problems: list[tuple[str, str, str]] = []

for path in BASE.rglob("*"):
    if path.is_dir() or ".venv" in path.parts or ".tmp" in path.parts or ".cache" in path.parts:
        continue
    if path.suffix not in {".py", ".json", ".md"}:
        continue
    text = path.read_text(encoding="utf-8", errors="ignore")
    for match in MATERIAL_RE.finditer(text):
        name = match.group(1)
        if name not in VALID:
            problems.append((str(path.relative_to(BASE)), name, "短代码"))
    if path.suffix == ".json":
        for match in JSON_ICON_RE.finditer(text):
            name = match.group(1)
            if name not in VALID:
                problems.append((str(path.relative_to(BASE)), name, "json icon 字段"))

if not problems:
    print("没有发现非法图标")
else:
    print(f"\n发现 {len(problems)} 处非法图标：")
    seen = set()
    for path, name, kind in problems:
        if (path, name) in seen:
            continue
        seen.add((path, name))
        print(f"  {path:40} {name:24} ({kind})")

sys.exit(1 if problems else 0)