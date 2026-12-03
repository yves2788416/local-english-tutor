"""把高频词的中文释义按「最常用义项」重排。

词典（ECDICT）的释义是按词性排的，give 的第一条是名词义「弹性」，
初学者看到会学错。这里用本地模型把最常用的 2-3 个义项重新写一遍。

    .venv\\Scripts\\python.exe tools\\fix_meanings.py --limit 500
"""

from __future__ import annotations

import argparse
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

from core import llm  # noqa: E402

BANK = BASE / "content" / "wordbank.json"

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "word": {"type": "string"},
                    "meaning": {"type": "string"},
                },
                "required": ["word", "meaning"],
            },
        }
    },
    "required": ["items"],
}

SYSTEM = """你在给英语学习者写单词释义。
要求：
1. 写这个单词**最常用**的中文意思，按常用度从高到低排。
2. 最多 3 个义项，用「；」分隔，例如：给；提供；举办。
3. 不要写词性标记（不要 v. / n.），不要写英文，不要写例句。
4. 常用词优先写口语里最常用的那个意思：give 写「给」不写「弹性」，
   good 写「好的」不写「善行」，well 写「好；很好地」不写「井」。
5. 只输出 JSON。"""

SYSTEM_WIDE = """你在给英语学习者写单词释义，这些是最高频的词，用法很多。
要求：
1. 写 2-4 个最常用的中文义项，按常用度从高到低排，用「；」分隔。
2. 只写一个义项是错的：get 至少要写「得到；变得；到达」，take 至少要写「拿；花费；乘坐」，
   well 要写「好；很好地」，still 要写「仍然；还是」，about 要写「大约；关于」。
3. 不要写词性标记（不要 v. / n.），不要写英文，不要写例句。
4. 只输出 JSON。"""


def prompt_for(batch: list[dict]) -> str:
    lines = [f"- {item['word']}（原释义：{item['meaning'][:24]}）" for item in batch]
    return (
        "给下面每个单词写最常用的中文释义：\n"
        + "\n".join(lines)
        + '\n\n返回格式：{"items": [{"word": "原词", "meaning": "释义1；释义2"}]}'
    )


def valid(meaning: str) -> bool:
    text = (meaning or "").strip()
    if not re.search(r"[\u4e00-\u9fff]", text):
        return False
    if re.search(r"[a-zA-Z]", text):
        return False
    if not (1 <= len(text) <= 40):
        return False
    if text.count("；") > 4:
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=500, help="只修 freq 小于等于这个值的词")
    parser.add_argument("--batch", type=int, default=20)
    parser.add_argument("--only-narrow", action="store_true", help="只重写义项过窄的（单义项且很短）")
    args = parser.parse_args()

    bank = json.loads(BANK.read_text(encoding="utf-8"))
    if args.only_narrow:
        todo = [
            item
            for item in bank
            if item.get("meaning_source") == "ai"
            and "；" not in item.get("meaning", "")
            and len(item.get("meaning", "")) <= 4
        ]
    else:
        todo = [item for item in bank if int(item.get("freq") or 9999) <= args.limit]
    print(f"要修的高频词：{len(todo)} 个（freq <= {args.limit}），批大小 {args.batch}", flush=True)

    fixed = 0
    for start in range(0, len(todo), args.batch):
        batch = todo[start : start + args.batch]
        try:
            payload = llm.chat_json(
                [
                    {"role": "system", "content": SYSTEM_WIDE if args.only_narrow else SYSTEM},
                    {"role": "user", "content": prompt_for(batch)},
                ],
                SCHEMA,
                temperature=0.3,
            )
        except llm.LLMError as exc:
            print(f"  批次 {start // args.batch + 1} 失败：{exc}", flush=True)
            continue

        by_word = {
            str(row.get("word", "")).strip().lower(): str(row.get("meaning", "")).strip()
            for row in payload.get("items", [])
        }
        accepted = 0
        for item in batch:
            meaning = by_word.get(item["word"].lower(), "")
            if not valid(meaning):
                continue
            if item.get("meaning_source") != "ai":
                item["meaning_original"] = item.get("meaning", "")
            item["meaning"] = meaning
            item["meaning_source"] = "ai"
            accepted += 1
            fixed += 1

        BANK.write_text(json.dumps(bank, ensure_ascii=False, indent=1), encoding="utf-8")
        print(
            f"  批次 {start // args.batch + 1}/{(len(todo) + args.batch - 1) // args.batch}"
            f" 改写 {accepted}/{len(batch)}，累计 {fixed}",
            flush=True,
        )

    print(f"\n完成：改写 {fixed} 条释义", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())