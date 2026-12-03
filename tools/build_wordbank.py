"""构建分级词库 content/wordbank.json。

数据来源（都是开放数据，首次构建时下载到 .cache/）：
* ECDICT（MIT）—— 单词、音标、中文释义、柯林斯星级、牛津核心标记、考试标签、词频排名
* Tatoeba / ManyThings 中英句对（CC-BY 2.0）—— 真实自然例句 + 中文翻译

产出：约 4400 个词，按词频分成 A1/A2/B1/B2 四档，每个词带
word / phonetic(IPA) / pos / meaning / example_en / example_cn / tier / tags / freq

用法：
    .venv\\Scripts\\python.exe tools\\build_wordbank.py
"""

from __future__ import annotations

import csv
import json
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CACHE = BASE / ".cache"
CONTENT = BASE / "content"
ECDICT = CACHE / "ecdict.csv"
SENTENCES_ZIP = CACHE / "cmn-eng.zip"

SOURCES = [
    ("https://raw.githubusercontent.com/skywind3000/ECDICT/master/ecdict.csv", ECDICT),
    ("https://www.manythings.org/anki/cmn-eng.zip", SENTENCES_ZIP),
]


def ensure_sources() -> None:
    """原始数据不存在就先下载（都放在 .cache/，可以随时删）。"""
    import requests

    CACHE.mkdir(exist_ok=True)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120"}
    for url, path in SOURCES:
        if path.exists() and path.stat().st_size > 100_000:
            continue
        print(f"下载 {path.name} ...", flush=True)
        with requests.get(url, stream=True, timeout=120, headers=headers) as response:
            response.raise_for_status()
            with open(path, "wb") as handle:
                for chunk in response.iter_content(1 << 16):
                    handle.write(chunk)
        print(f"  {path.stat().st_size / 1024 / 1024:.1f} MB", flush=True)

try:  # Tatoeba 的中文是繁体，统一转成简体
    from zhconv import convert as to_simplified
except ImportError:  # pragma: no cover
    def to_simplified(text: str, _locale: str = "zh-cn") -> str:
        return text

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

TARGET_TOTAL = 4400
TIERS = [("A1", 900), ("A2", 1100), ("B1", 1300), ("B2", 1100)]
TIER_ORDER = {"A1": 0, "A2": 1, "B1": 2, "B2": 3}

# 这些词入门者一定认识，占位置没意义
SKIP_WORDS = set(
    """
    a an the and or but if of to in on at by for with from as is am are was were be been being
    do does did have has had i you he she it we they me him her us them my your his its our their
    this that these those there here what which who whom whose when where why how not no yes
    will would shall should can could may might must
    """.split()
)

# ECDICT 的注音是老式写法，规范成 IPA（保持英式音标体系，和国内教材一致）
DIPHTHONG_FIXES = [
    ("əː", "ɜː"),   # 先处理带长度符的单元音
    ("ɒː", "ɔː"),
    ("əu", "oʊ"),
    ("ou", "oʊ"),
    ("ei", "eɪ"),
    ("ai", "aɪ"),
    ("au", "aʊ"),
    ("ɔi", "ɔɪ"),
]

POS_DISPLAY = {
    "n": "n.",
    "v": "v.",
    "vt": "vt.",
    "vi": "vi.",
    "a": "adj.",
    "adj": "adj.",
    "ad": "adv.",
    "adv": "adv.",
    "prep": "prep.",
    "conj": "conj.",
    "pron": "pron.",
    "num": "num.",
    "int": "int.",
    "art": "art.",
    "aux": "aux.",
    "abbr": "abbr.",
    "suf": "suf.",
    "pre": "pre.",
}

DOMAIN_LINE = re.compile(r"^\[[^\]]{1,8}\]")  # [医] [经] [网络] 这类领域行，不要
VALID_WORD = re.compile(r"^[a-z][a-z'-]{1,20}$")


def normalize_ipa(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    text = text.replace("ә", "ə").replace(":", "ː")
    text = text.replace("'", "ˈ").replace(",", "ˌ").replace(".", "ˌ")
    for old, new in DIPHTHONG_FIXES:
        text = text.replace(old, new)
    # 短元音：i/u 后面跟辅音时分别是 /ɪ/ /ʊ/（iː / uː 保持不变）
    text = re.sub(r"i(?!ː)(?=[a-zŋʃʒθðɒɑɛɜʌæəʊɪ])", "ɪ", text)
    text = re.sub(r"u(?!ː)(?=[a-zŋʃʒθðɒɑɛɜʌæəʊɪ])", "ʊ", text)
    # 一个音节里不该有两个重音符号
    text = re.sub(r"([ˈˌ])\1+", r"\1", text)
    return f"/{text.strip('/')}/"


def clean_translation(raw: str) -> tuple[str, str]:
    """返回 (词性, 中文释义)。释义取前两个义项，去掉领域标注。"""
    if not raw:
        return "", ""
    lines = [piece.strip() for piece in raw.split("\\n") if piece.strip()]
    lines = [piece for piece in lines if not DOMAIN_LINE.match(piece)]
    if not lines:
        lines = [raw.split("\\n")[0]]

    pos = ""
    senses: list[str] = []
    for line in lines[:3]:
        match = re.match(r"^([a-z]{1,5})\.\s*(.+)$", line)
        if match and match.group(1) in POS_DISPLAY:
            if not pos:
                pos = POS_DISPLAY[match.group(1)]
            meanings = match.group(2)
        else:
            meanings = re.sub(r"^[a-z]{1,5}\.\s*", "", line)
        for sense in re.split(r"[；;,、]", meanings):
            sense = sense.strip(" 。.")
            if sense and sense not in senses:
                senses.append(sense)
        if len(senses) >= 4:
            break

    meaning = "；".join(senses[:3])
    meaning = meaning.replace("...", "…")
    return pos, meaning[:60]


def load_words() -> list[dict]:
    rows: list[dict] = []
    with open(ECDICT, encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            word = (row.get("word") or "").strip()
            low = word.lower()
            if low != word or not VALID_WORD.match(low):
                continue
            if low in SKIP_WORDS or len(low) < 2:
                continue
            translation = row.get("translation") or ""
            if not translation or translation.startswith("["):
                continue
            phonetic = normalize_ipa(row.get("phonetic") or "")
            if not phonetic or phonetic == "/":
                continue
            pos, meaning = clean_translation(translation)
            if not meaning or len(meaning) < 1:
                continue

            frq = int(row.get("frq") or 0)
            bnc = int(row.get("bnc") or 0)
            freq = min([value for value in (frq, bnc) if value > 0] or [999999])
            tags = (row.get("tag") or "").split()
            oxford = (row.get("oxford") or "").strip() == "1"
            try:
                collins = int(row.get("collins") or 0)
            except ValueError:
                collins = 0

            if freq > 12000 and not oxford and collins < 2 and "zk" not in tags and "gk" not in tags:
                continue

            rows.append(
                {
                    "word": low,
                    "phonetic": phonetic,
                    "pos": pos,
                    "meaning": meaning,
                    "freq": freq,
                    "tags": tags,
                    "oxford": oxford,
                    "collins": collins,
                }
            )
    return rows


def load_sentences() -> dict[str, list[tuple[str, str]]]:
    """word -> [(英文句, 中文), ...]"""
    index: dict[str, list[tuple[str, str]]] = defaultdict(list)
    if not SENTENCES_ZIP.exists():
        print("!! 没有例句语料，跳过例句")
        return index

    with zipfile.ZipFile(SENTENCES_ZIP) as archive:
        name = next(item for item in archive.namelist() if item.endswith(".txt") and "cmn" in item)
        raw = archive.read(name).decode("utf-8", errors="replace")

    for line in raw.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        english, chinese = parts[0].strip(), parts[1].strip()
        if not english or not chinese:
            continue
        chinese = to_simplified(chinese, "zh-cn")
        words = re.findall(r"[a-z']+", english.lower())
        if not 4 <= len(words) <= 18:
            continue
        if not english[0].isupper() or english[-1] not in ".?!":
            continue
        if any(char.isdigit() for char in english):
            continue
        for token in set(words):
            index[token].append((english, chinese))
    return index


ADVANCED_TAGS = {"cet6", "ky", "gre", "toefl", "ielts"}
BASIC_TAGS = {"zk", "gk"}


def assign_tier(item: dict, cuts: tuple[int, int, int]) -> str:
    """词频决定基础档位，考试标签做微调。

    只按考试标签分档会出问题：go / take 这类超高频词在 ECDICT 里没有中考标签，
    会被分到 B1；而 circumstance 有高考标签却被当成入门词。词频才是第一信号。
    """
    freq = item["freq"]
    tags = set(item["tags"])
    low, mid, high = cuts

    if freq <= low:
        base = "A1"
    elif freq <= mid:
        base = "A2"
    elif freq <= high:
        base = "B1"
    else:
        base = "B2"

    # 只带高级考试标签、又没有任何基础标签 → 对入门者偏难，降一档
    advanced_only = bool(tags & ADVANCED_TAGS) and not (tags & (BASIC_TAGS | {"cet4"}))
    if advanced_only:
        base = {"A1": "A2", "A2": "B1"}.get(base, base)

    # 中考词即使频率不高，也通常是日常生活词 → 提到 A2
    if "zk" in tags and base in {"B1", "B2"}:
        base = "A2"

    return base


def pick_example(candidates: list[tuple[str, str]]) -> tuple[str, str]:
    def score(item: tuple[str, str]) -> tuple[int, int]:
        sentence = item[0]
        length = len(sentence.split())
        penalty = 0
        if length < 4:
            penalty += 3
        if length > 10:
            penalty += 1
        if "Tom" in sentence or "Mary" in sentence:
            penalty += 1
        return (penalty, length)

    best = min(candidates, key=score)
    return best


def main() -> int:
    CONTENT.mkdir(exist_ok=True)
    ensure_sources()
    print("读取 ECDICT ...")
    words = load_words()
    print(f"  候选 {len(words)} 词")

    print("读取中英句对 ...")
    examples = load_sentences()
    print(f"  建立索引 {len(examples)} 个词形")

    # 去重（同一个词只留词频最好的一条）
    unique: dict[str, dict] = {}
    for item in words:
        current = unique.get(item["word"])
        if current is None or item["freq"] < current["freq"]:
            unique[item["word"]] = item
    words = sorted(unique.values(), key=lambda item: (item["freq"], item["word"]))
    print(f"  去重后 {len(words)} 词")

    # 分档：优先收牛津核心词和考试词，再按词频补足
    selected: list[dict] = []
    taken: set[str] = set()
    priority: list[tuple[int, list[dict]]] = [
        (0, [w for w in words if w["oxford"]]),
        (1, [w for w in words if "zk" in w["tags"] or "gk" in w["tags"]]),
        (2, [w for w in words if "cet4" in w["tags"] or "cet6" in w["tags"]]),
        (3, words),
    ]
    for _, bucket in priority:
        for item in bucket:
            if len(selected) >= TARGET_TOTAL:
                break
            if item["word"] in taken:
                continue
            taken.add(item["word"])
            selected.append(item)

    selected.sort(key=lambda item: (item["freq"], item["word"]))

    # 按分位数切三刀，保证四档数量大致均衡
    total = len(selected)
    cuts = (
        selected[int(total * 0.20)]["freq"],
        selected[int(total * 0.45)]["freq"],
        selected[int(total * 0.75)]["freq"],
    )
    print(f"  分档阈值（20%/45%/75% 词频）: {cuts}")

    tiers: list[dict] = []
    for item in selected:
        item["tier"] = assign_tier(item, cuts)
        tiers.append(item)

    tiers.sort(key=lambda item: (TIER_ORDER.get(item["tier"], 9), item["freq"], item["word"]))

    covered = 0
    for item in tiers:
        candidates = examples.get(item["word"]) or []
        if candidates:
            english, chinese = pick_example(candidates)
            item["example_en"] = english
            item["example_cn"] = chinese
            covered += 1
        else:
            item["example_en"] = ""
            item["example_cn"] = ""

    output = []
    for item in tiers:
        output.append(
            {
                "word": item["word"],
                "phonetic": item["phonetic"],
                "pos": item["pos"],
                "meaning": item["meaning"],
                "tier": item["tier"],
                "tags": item["tags"],
                "freq": item["freq"],
                "oxford": item["oxford"],
                "collins": item["collins"],
                "example_en": item["example_en"],
                "example_cn": item["example_cn"],
            }
        )

    path = CONTENT / "wordbank.json"
    path.write_text(json.dumps(output, ensure_ascii=False, indent=0), encoding="utf-8")

    counts: dict[str, int] = defaultdict(int)
    for item in output:
        counts[item["tier"]] += 1
    print(f"\n写出 {path} （{path.stat().st_size / 1024:.0f} KB）")
    print(f"  总数 {len(output)}  分档 {dict(counts)}  有例句 {covered} ({covered / len(output):.0%})")
    for tier in ("A1", "A2", "B1", "B2"):
        sample = [item for item in output if item["tier"] == tier][:8]
        print(f"  {tier}: " + "  ".join(f"{item['word']}{item['phonetic']}" for item in sample))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())