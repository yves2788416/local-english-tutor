"""用本地大模型批量生成学习内容：精读文章、跟读句。

生成结果会合并进 content/ 下对应的 JSON，已有的不重复生成，可以反复运行。

用法：
    .venv\\Scripts\\python.exe tools\\gen_content.py --kind passages --count 24
    .venv\\Scripts\\python.exe tools\\gen_content.py --kind sentences --count 120
"""

from __future__ import annotations

import argparse
import json
import re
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

from core import llm  # noqa: E402

CONTENT = BASE / "content"

PASSAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "passages": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "title_cn": {"type": "string"},
                    "level": {"type": "string", "enum": ["A1", "A2", "B1"]},
                    "tag": {"type": "string"},
                    "paragraphs": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["title", "title_cn", "level", "tag", "paragraphs"],
            },
        }
    },
    "required": ["passages"],
}

SENTENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "sentences": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "cn": {"type": "string"},
                    "focus": {"type": "string"},
                    "level": {"type": "string", "enum": ["A1", "A2", "B1"]},
                },
                "required": ["text", "cn", "focus", "level"],
            },
        }
    },
    "required": ["sentences"],
}

PASSAGE_TOPICS = [
    ("A1", "日常生活", "我的通勤路上"),
    ("A1", "日常生活", "第一次做饭"),
    ("A1", "日常生活", "周末去超市"),
    ("A1", "日常生活", "我养的小猫"),
    ("A1", "出行", "坐错车了"),
    ("A1", "学习", "我学英语的方法"),
    ("A2", "工作", "一次失败的汇报"),
    ("A2", "工作", "和新同事吃午饭"),
    ("A2", "租房", "看房子"),
    ("A2", "健康", "去看牙医"),
    ("A2", "社交", "朋友的生日聚会"),
    ("A2", "出行", "机场延误"),
    ("A2", "购物", "退一件衣服"),
    ("A2", "生活", "学做咖啡"),
    ("B1", "工作", "远程办公的一天"),
    ("B1", "学习", "怎么练口语"),
    ("B1", "社会", "共享单车"),
    ("B1", "旅行", "一个人的旅行"),
    ("B1", "健康", "早睡的好处"),
    ("B1", "科技", "手机改变了什么"),
    ("A1", "饮食", "我最喜欢的早餐"),
    ("A2", "社交", "第一次用英语打电话"),
    ("B1", "职场", "面试前一天"),
    ("A1", "天气", "下雨天"),
]

SENTENCE_FOCUS = [
    ("th 音", "A2", 6),
    ("r 音", "A1", 5),
    ("l 音", "A1", 5),
    ("v / w 对比", "A2", 5),
    ("短音 i 与长音 iː", "A1", 5),
    ("词尾 -s / -es", "A1", 5),
    ("-ed 结尾", "A2", 5),
    ("连读", "A2", 6),
    ("弱读", "A2", 5),
    ("日常寒暄", "A1", 10),
    ("点餐与购物", "A1", 10),
    ("问路与出行", "A1", 8),
    ("工作沟通", "A2", 10),
    ("表达感受", "A1", 8),
    ("请求与建议", "A2", 8),
    ("面试常用", "B1", 8),
    ("-tion / -sion", "A2", 4),
    ("词尾 l 与 -ng", "A1", 5),
]


def slugify(text: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return base[:40] or "item"


def load_json(path: Path, key: str) -> list[dict]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    if isinstance(data, list):
        return data
    return data.get(key, [])


def save_json(path: Path, items: list[dict]) -> None:
    path.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def generate_passages(target: int) -> int:
    path = CONTENT / "passages.json"
    existing = load_json(path, "passages")
    have_titles = {item["title"].lower() for item in existing}
    added = 0

    pending = [item for item in PASSAGE_TOPICS if item[2].lower() not in have_titles]
    batch_size = 3
    for start in range(0, len(pending), batch_size):
        if len(existing) >= target:
            break
        batch = pending[start : start + batch_size]
        request = "\n".join(
            f"{index + 1}. 水平 {level}，主题「{tag}」，题目：{title}"
            for index, (level, tag, title) in enumerate(batch)
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "你是一位英语分级读物的作者，为中文母语的英语学习者写短文。"
                    "要求：\n"
                    "1. 每篇 3 段，每段 2-3 句，句子简短自然，像真实生活里的英语；\n"
                    "2. A1 只用最常用 500 词、一般现在时和一般过去时；A2 用 1000 词；B1 用 2000 词；\n"
                    "3. 内容要有具体细节（时间、地点、感受），不要空洞说教；\n"
                    "4. title 用英文，title_cn 用中文；paragraphs 是英文段落数组；\n"
                    "5. 只输出 JSON。"
                ),
            },
            {"role": "user", "content": f"请写下面这几篇：\n{request}"},
        ]
        print(f"  生成文章 {start + 1}-{start + len(batch)} ...", flush=True)
        try:
            data = llm.chat_json(messages, PASSAGE_SCHEMA, temperature=0.85, retries=2)
        except llm.LLMError as exc:
            print(f"    !! {exc}", flush=True)
            continue

        for item in data.get("passages", []):
            title = clean_text(item.get("title"))
            paragraphs = [clean_text(piece) for piece in item.get("paragraphs") or []]
            level = item.get("level", "A2")
            if not title or title.lower() in have_titles:
                continue
            if len(paragraphs) < 2 or any(len(piece) < 20 for piece in paragraphs):
                continue
            words = sum(len(piece.split()) for piece in paragraphs)
            if not 45 <= words <= 170:
                continue
            have_titles.add(title.lower())
            existing.append(
                {
                    "id": slugify(title),
                    "title": title,
                    "title_cn": clean_text(item.get("title_cn")) or title,
                    "level": level if level in {"A1", "A2", "B1"} else "A2",
                    "tag": clean_text(item.get("tag")) or "生活",
                    "paragraphs": paragraphs,
                }
            )
            added += 1
        save_json(path, existing)
        print(f"    累计 {len(existing)} 篇", flush=True)
    print(f"文章：新增 {added}，总计 {len(existing)}")
    return added


def generate_sentences(target: int) -> int:
    path = CONTENT / "sentences.json"
    existing = load_json(path, "sentences")
    have = {item["text"].strip().lower() for item in existing}
    added = 0

    for focus, level, count in SENTENCE_FOCUS:
        if len(existing) >= target:
            break
        need = min(count, target - len(existing))
        if need <= 0:
            break
        messages = [
            {
                "role": "system",
                "content": (
                    "你是一位英语语音老师，为中文母语的学习者编写跟读练习句。"
                    "要求：\n"
                    "1. 每句 6-12 个词，日常真实可用，不要生僻词；\n"
                    "2. 每句都要自然地包含指定的发音重点；\n"
                    "3. cn 是自然的中文翻译；\n"
                    "4. 句子之间不要重复，不要编号；\n"
                    "5. 只输出 JSON。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"发音重点：{focus}\n水平：{level}\n请写 {need} 句，focus 字段都填「{focus}」。"
                ),
            },
        ]
        print(f"  生成句子 {focus} x{need} ...", flush=True)
        try:
            data = llm.chat_json(messages, SENTENCE_SCHEMA, temperature=0.9, retries=2)
        except llm.LLMError as exc:
            print(f"    !! {exc}", flush=True)
            continue

        for item in data.get("sentences", []):
            text = clean_text(item.get("text"))
            cn = clean_text(item.get("cn"))
            if not text or not cn or text.lower() in have:
                continue
            size = len(text.split())
            if not 4 <= size <= 16:
                continue
            have.add(text.lower())
            existing.append(
                {
                    "text": text,
                    "cn": cn,
                    "focus": clean_text(item.get("focus")) or focus,
                    "level": item.get("level") if item.get("level") in {"A1", "A2", "B1"} else level,
                }
            )
            added += 1
        save_json(path, existing)
        print(f"    累计 {len(existing)} 句", flush=True)
    print(f"句子：新增 {added}，总计 {len(existing)}")
    return added


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--kind", choices=["passages", "sentences", "both"], default="both")
    parser.add_argument("--count", type=int, default=0)
    args = parser.parse_args()

    started = time.time()
    CONTENT.mkdir(exist_ok=True)

    if args.kind in {"passages", "both"}:
        generate_passages(args.count or 24)
    if args.kind in {"sentences", "both"}:
        generate_sentences(args.count or 150)

    print(f"用时 {time.time() - started:.0f} 秒")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())