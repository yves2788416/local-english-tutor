"""给没有例句的单词补一句真实的示例句 + 中文翻译。

用本地模型批量生成，逐条校验（必须包含该词、长度合理、纯英文、有中文翻译），
校验不过的丢掉，下次再补。结果写回 content/wordbank.json。

    .venv\\Scripts\\python.exe tools\\fill_examples.py --limit 40
    .venv\\Scripts\\python.exe tools\\fill_examples.py          # 补完全部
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

BANK = BASE / "content" / "wordbank.json"
CACHE = BASE / "content" / "wordbank.cn.json"

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "word": {"type": "string"},
                    "example_en": {"type": "string"},
                    "example_cn": {"type": "string"},
                },
                "required": ["word", "example_en", "example_cn"],
            },
        }
    },
    "required": ["items"],
}

LENGTH_HINT = {
    "A1": "5-9 个词，只用最基础的词，一般现在时或一般过去时",
    "A2": "6-11 个词，可以有从句",
    "B1": "8-14 个词",
    "B2": "10-16 个词，自然、书面一点也可以",
}

SYSTEM = """你在为英语学习者写例句。要求：
1. 每句都必须是**真实生活里会说的话或会写的句子**，不要为了塞词硬造。
2. 句子必须自然、语法正确，只用常见词。
3. 难易要和给定的水平匹配。
4. 中文翻译要自然，不要直译腔。
5. 只输出 JSON。"""


def prompt_for(batch: list[dict]) -> str:
    lines = []
    for item in batch:
        lines.append(
            f"- {item['word']}（{item['tier']}，{item['pos'] or 'n'}，{item['meaning'][:18]}）"
            f" 长度：{LENGTH_HINT.get(item['tier'], '8-12 个词')}"
        )
    return (
        "给下面每个单词写一句例句（英文）和中文翻译：\n"
        + "\n".join(lines)
        + "\n\n返回格式："
        '{"items": [{"word": "原词", "example_en": "英文句子。", "example_cn": "中文翻译。"}]}'
        "\n单词必须原样出现在句子里（可以用复数、过去式、ing 形式）。"
    )


def has_word(sentence: str, word: str) -> bool:
    """句子里是否出现了这个词（允许常见屈折变化和连字符写法）。"""
    # x-ray 这类：把连字符统一去掉再比
    text = re.sub(r"[^a-z\- ]", " ", sentence.lower())
    flat = text.replace("-", "")
    tokens = set(flat.split()) | set(text.split())
    word = word.lower().replace("-", "")

    forms = {word, word + "s", word + "es", word + "ed", word + "d", word + "ing"}
    if word.endswith("e"):
        forms |= {word[:-1] + "ing", word + "d"}
    if word.endswith("y"):
        forms |= {word[:-1] + "ies", word[:-1] + "ied"}
    if word.endswith(("s", "x", "ch", "sh")):
        forms |= {word + "es"}
    # 双写辅音：nod → nodded / nodding，stop → stopped
    if len(word) >= 3 and word[-1] not in "aeiouy" and word[-2] in "aeiou" and word[-3] not in "aeiou":
        forms |= {word + word[-1] + "ed", word + word[-1] + "ing"}
    return bool(tokens & forms)


def valid(sentence: str, cn: str, word: str) -> tuple[bool, str]:
    sentence = (sentence or "").strip()
    if not sentence:
        return False, "空句子"
    if not re.search(r"[\u4e00-\u9fff]", cn or ""):
        return False, "缺中文翻译"
    if re.search(r"[\u4e00-\u9fff]", sentence):
        return False, "英文里混了中文"
    if not re.search(r"[.!?]$", sentence):
        return False, "没有句末标点"
    words = sentence.split()
    if not (4 <= len(words) <= 20):
        return False, f"长度 {len(words)} 词"
    if not has_word(sentence, word):
        return False, "句子里没有这个词"
    if not sentence[0].isupper():
        return False, "首字母没大写"
    return True, ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0, help="只补前 N 个（调试用）")
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--sleep", type=float, default=0.0)
    args = parser.parse_args()

    bank = json.loads(BANK.read_text(encoding="utf-8"))
    if CACHE.exists():
        done = json.loads(CACHE.read_text(encoding="utf-8"))
        for item in bank:
            if not item.get("example_en") and item["word"] in done:
                item["example_en"] = done[item["word"]]["example_en"]
                item["example_cn"] = done[item["word"]]["example_cn"]
                item["example_source"] = "ai"

    todo = [item for item in bank if not item.get("example_en")]
    if args.limit:
        todo = todo[: args.limit]
    print(f"需要补例句的词：{len(todo)} 个，批大小 {args.batch}", flush=True)

    ok_total = 0
    started = time.time()
    for start in range(0, len(todo), args.batch):
        batch = todo[start : start + args.batch]
        try:
            payload = llm.chat_json(
                [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": prompt_for(batch)},
                ],
                SCHEMA,
                temperature=0.7,
            )
        except llm.LLMError as exc:
            print(f"  批次 {start // args.batch + 1} 失败：{exc}", flush=True)
            continue

        by_word = {
            str(row.get("word", "")).strip().lower(): row for row in payload.get("items", [])
        }
        accepted = 0
        for item in batch:
            row = by_word.get(item["word"].lower())
            if not row:
                continue
            good, why = valid(
                str(row.get("example_en", "")),
                str(row.get("example_cn", "")),
                item["word"],
            )
            if not good:
                continue
            item["example_en"] = str(row["example_en"]).strip()
            item["example_cn"] = str(row["example_cn"]).strip()
            item["example_source"] = "ai"
            accepted += 1
            ok_total += 1

        done_map = {
            item["word"]: {"example_en": item["example_en"], "example_cn": item["example_cn"]}
            for item in bank
            if item.get("example_en")
        }
        CACHE.write_text(json.dumps(done_map, ensure_ascii=False, indent=0), encoding="utf-8")
        BANK.write_text(json.dumps(bank, ensure_ascii=False, indent=1), encoding="utf-8")

        elapsed = time.time() - started
        print(
            f"  批次 {start // args.batch + 1}/{(len(todo) + args.batch - 1) // args.batch}"
            f" 接受 {accepted}/{len(batch)}，累计 {ok_total}，共 {elapsed:.0f}s",
            flush=True,
        )
        if args.sleep:
            time.sleep(args.sleep)

    remaining = sum(1 for item in bank if not item.get("example_en"))
    print(f"\n完成：补齐 {ok_total} 个，仍缺 {remaining} 个", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())