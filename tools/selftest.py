"""离线自检脚本：不打开浏览器，验证核心链路是否正常。

用法：
    .venv\\Scripts\\python.exe tools\\selftest.py            # 全部测试
    .venv\\Scripts\\python.exe tools\\selftest.py --no-model # 跳过需要模型/网络的测试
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

PASSED: list[str] = []
FAILED: list[tuple[str, str]] = []


def check(name: str, fn) -> None:
    started = time.time()
    try:
        detail = fn()
    except Exception as exc:  # noqa: BLE001
        FAILED.append((name, f"{type(exc).__name__}: {exc}"))
        print(f"  FAIL  {name}  ({time.time() - started:.1f}s)\n        {type(exc).__name__}: {exc}")
        return
    PASSED.append(name)
    print(f"  ok    {name}  ({time.time() - started:.1f}s){f'  → {detail}' if detail else ''}")


def test_content_files() -> str:
    from core import content

    bank = content.wordbank()
    assert len(bank) >= 4000, f"词库太小: {len(bank)}"
    tiers = {item["tier"] for item in bank}
    assert tiers == {"A1", "A2", "B1", "B2"}, tiers
    for item in bank:
        assert item["word"] and item["meaning"], item
        assert re.match(r"^/.*/$", item["phonetic"]), f"音标格式不对: {item}"
    with_example = sum(1 for item in bank if item.get("example_en"))
    assert with_example / len(bank) > 0.5, f"例句太少: {with_example}"

    sentences = content.sentences()
    assert len(sentences) >= 150, len(sentences)
    for item in sentences:
        assert item["text"] and item["cn"] and item["level"] in {"A1", "A2", "B1"}, item

    passages = content.passages()
    assert len(passages) >= 15, len(passages)
    for item in passages:
        assert len(item["paragraphs"]) >= 2, item

    idioms = content.idioms()
    assert len(idioms["replacements"]) >= 80, len(idioms["replacements"])
    assert len(idioms["functions"]) >= 10, len(idioms["functions"])
    for item in idioms["replacements"]:
        assert item["textbook"] and item["natural"] and item["cn"], item
    return (
        f"{len(bank)} 词(例 {with_example}) / {len(sentences)} 句 / "
        f"{len(passages)} 篇 / {len(idioms['replacements'])} 条地道表达"
    )


def test_catalog() -> str:
    from core import prompts

    assert len(prompts.SCENES) >= 20, len(prompts.SCENES)
    assert len(prompts.INTERVIEW_TYPES) >= 8, len(prompts.INTERVIEW_TYPES)
    ids = [scene["id"] for scene in prompts.SCENES]
    assert len(ids) == len(set(ids)), "场景 id 有重复"
    for scene in prompts.SCENES:
        assert scene["role"] and scene["learner"] and scene["brief"], scene["id"]
        system = prompts.conversation_system(scene, "A1", True)
        assert "JSON" in system and scene["role"] in system, scene["id"]
    for kind in prompts.INTERVIEW_TYPES:
        assert kind["questions"], kind["id"]
        prompts.interview_system(kind, "A1", kind["questions"][0], 1, len(kind["questions"]))
    cue = sum(len(kind.get("cue_cards") or []) for kind in prompts.INTERVIEW_TYPES)
    return f"{len(prompts.SCENES)} 场景 / {len(prompts.INTERVIEW_TYPES)} 类面试 / {cue} 张话题卡"


def test_database() -> str:
    from core import config, db, seed

    db.DB_PATH = config.DATA_DIR / "selftest.db"
    Path(db.DB_PATH).unlink(missing_ok=True)
    db.init_db()
    imported = seed.ensure_seeded()
    assert imported >= 4000, f"词库导入数量不对: {imported}"
    assert db.wordbank_count() == imported
    again = seed.ensure_seeded()
    assert again == 0, "重复导入应该跳过"

    # 从词库取词加入个人生词表
    pick = db.wordbank_next("A1", 1)[0]
    word_id = db.add_word_from_bank(pick["word"])
    assert word_id, "add_word_from_bank 失败"
    row = db.get_word(word_id)
    assert row["meaning"] and row["phonetic"], dict(row)
    same = db.add_word_from_bank(pick["word"])
    assert same == word_id, "重复添加应返回同一个 id"

    result = db.apply_review(word_id, 4)
    assert result["interval_days"] > 0
    for quality in (1, 3, 4, 5):
        db.apply_review(word_id, quality)

    stats = db.word_stats()
    assert stats["total"] == 1, stats

    conv = db.create_conversation("测试场景", "A1")
    db.add_message(conv, "user", "hello")
    db.add_message(conv, "assistant", "hi", "你好")
    assert len(db.conversation_messages(conv)) == 2
    db.finish_conversation(conv, {"score": 80})

    db.log_error("I very like it.", "I really like it.", category="naturalness", why="very 不能修饰动词")
    assert db.error_stats()["open"] == 1
    err = db.error_list(limit=1)[0]
    db.mark_error_fixed(err["id"])
    assert db.error_stats()["open"] == 0

    assert db.get_daily()["reviews"] >= 4
    return f"导入 {imported} 词，个人词库 {stats['total']} 个"


def test_srs() -> str:
    from core import srs

    fresh = srs.schedule(2.5, 0, 0, 0, 4)
    assert fresh["reps"] == 1 and fresh["interval_days"] < 0.02, fresh
    second = srs.schedule(fresh["ease"], fresh["interval_days"], fresh["reps"], 0, 4)
    assert second["reps"] == 2 and second["interval_days"] == 1.0, second
    later = srs.schedule(second["ease"], second["interval_days"], second["reps"], 0, 4)
    assert later["interval_days"] >= 1.0, later
    failed = srs.schedule(later["ease"], later["interval_days"], later["reps"], 0, 1)
    assert failed["reps"] == 0 and failed["lapses"] == 1, failed
    assert 1.3 <= failed["ease"] <= 2.8, failed
    easy = srs.schedule(2.5, 3.0, 3, 0, 5)
    assert easy["interval_days"] > 3.0, easy
    assert srs.format_interval(8 / 1440) == "8 分钟后", srs.format_interval(8 / 1440)
    assert srs.mastery_score(0, 2.5, 0, 0) == 0
    return f"间隔 {fresh['interval_days']:.4f} → {second['interval_days']} → {later['interval_days']} 天"


def test_scoring() -> str:
    from core import scoring

    perfect = scoring.analyze(
        "I would like a cup of tea.", "I would like a cup of tea.", 3.2, wpm_range=(45, 80)
    )
    assert perfect["stats"]["accuracy"] == 100, perfect["stats"]
    assert perfect["score"] >= 85, perfect["score"]

    partial = scoring.analyze(
        "I would like a cup of tea.", "I would like cup of tee", 2.4, wpm_range=(45, 80)
    )
    assert partial["stats"]["accuracy"] < 100
    assert partial["stats"]["missed"] or partial["stats"]["wrong"]
    assert partial["tips"], "应该给出中文发音建议"

    empty = scoring.analyze("This is a test.", "", 0.0)
    assert empty["score"] == 0

    # 音近误判：think → sink 是发音问题，不该说成「读错词」
    near = scoring.analyze("I think this is good.", "I sink this is good.", 3.0)
    status = next(t["status"] for t in near["words"] if t["word"] == "think")
    assert status == "mispronounced", status

    # 完全不同的词才算读错
    far = scoring.analyze("I think this is good.", "I like this is good.", 3.0)
    status = next(t["status"] for t in far["words"] if t["word"] == "think")
    assert status == "wrong", status

    # 置信度低 → 没听清，不冤枉用户
    unclear = scoring.analyze(
        "I think this is good.",
        "I think this is good.",
        3.0,
        word_times=[
            {"word": word, "probability": 0.2 if word == "think" else 0.95}
            for word in ["I", "think", "this", "is", "good"]
        ],
    )
    assert unclear["stats"]["unclear"] == 1, unclear["stats"]
    assert unclear["stats"]["accuracy"] > 80, unclear["stats"]

    diff = scoring.dictation_diff("I want to go home", "I want go home")
    assert diff["accuracy"] < 100, diff
    assert len(diff["marks"]) >= 4
    return f"满分 {perfect['score']} / 部分 {partial['score']} / 音近 {status}"


def test_phonetics() -> str:
    from core import phonetics

    assert phonetics.is_near("think", "sink"), "think/sink 应该算音近"
    assert phonetics.is_near("ship", "sheep"), "ship/sheep 应该算音近"
    assert phonetics.is_near("write", "right"), "同音词应该算音近"
    assert not phonetics.is_near("tea", "key"), "tea/key 不该算音近"
    assert phonetics.ipa_of("books"), "books 应该能查到音标"
    return f"think/sink {phonetics.similarity('think', 'sink'):.2f} · tea/key {phonetics.similarity('tea', 'key'):.2f}"


def test_planner() -> str:
    from core import db, planner

    plan = planner.daily_plan()
    assert any(item["key"] == "review" for item in plan)
    assert any(item["key"] == "chat" for item in plan)
    ratio, finished, total = planner.plan_progress(plan)
    assert 0 <= ratio <= 1 and total >= 3, (ratio, total)
    weekly = planner.weekly_summary()
    assert "this_week" in weekly and "last_week" in weekly
    estimate = planner.vocab_estimate()
    assert estimate["level"]
    return f"{total} 项计划，完成度 {ratio:.0%}"


def test_llm() -> str:
    from core import llm

    models, error = llm.list_models()
    assert not error, error
    assert models, "没有可用模型"

    started = time.time()
    reply = llm.simple_answer("You are terse.", "Reply with exactly: pong", temperature=0.0)
    elapsed = time.time() - started
    assert reply.strip(), "模型返回为空"
    return f"{len(models)} 个模型，{elapsed:.1f}s"


def test_llm_json() -> str:
    from core import llm

    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string"}, "score": {"type": "integer"}},
        "required": ["answer", "score"],
    }
    data = llm.chat_json(
        [
            {"role": "system", "content": "Return JSON only."},
            {"role": "user", "content": "Give a one-word greeting and score it 90."},
        ],
        schema,
        temperature=0.0,
    )
    assert "answer" in data and "score" in data, data
    return f"{data}"


def test_tts() -> str:
    from core import tts

    audio, audio_format = tts.synthesize("Hello, this is a test of the speech system.")
    assert len(audio) > 2000, f"音频太小: {len(audio)}"
    cached, _ = tts.synthesize("Hello, this is a test of the speech system.")
    assert cached == audio, "第二次应该命中缓存且内容一致"
    duration = tts.audio_duration(audio, audio_format)
    return f"{len(audio)} 字节 {audio_format} 时长 {duration or '?'}s"


def test_asr(size: str = "base") -> str:
    from core import asr, tts

    sentence = "I would like a large coffee please."
    audio, _ = tts.synthesize(sentence, voice="en-US-AriaNeural", rate="-5%")
    assert audio, "TTS 没有生成音频"

    from core.config import TMP_DIR

    path = TMP_DIR / "selftest_asr.mp3"
    path.write_bytes(audio)
    started = time.time()
    result = asr.transcribe(path, size=size)
    elapsed = time.time() - started
    text = result["text"].lower()
    assert "coffee" in text, f"识别结果不对: {result['text']}"
    path.unlink(missing_ok=True)
    return f"「{result['text']}」{result['duration']:.1f}s，耗时 {elapsed:.1f}s"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-model", action="store_true", help="跳过需要模型或网络的测试")
    parser.add_argument("--asr-size", default="base", help="ASR 测试用的模型大小")
    args = parser.parse_args()

    print(f"Python: {sys.executable}")
    print(f"项目目录: {BASE}\n")

    print("[1] 内容资源")
    check("内容文件（词库/句库/文章/地道表达）", test_content_files)
    check("场景与面试类型", test_catalog)

    print("\n[2] 数据库与算法")
    check("建库 / 词库导入 / 复习 / 错题", test_database)
    check("SRS 调度", test_srs)
    check("评分与听写对比", test_scoring)
    check("音近判断", test_phonetics)
    check("学习计划与周报", test_planner)

    if args.no_model:
        print("\n[3] 已跳过模型与语音测试")
    else:
        print("\n[3] 本地模型")
        check("Ollama 连接", test_llm)
        check("结构化 JSON 输出", test_llm_json)

        print("\n[4] 语音")
        check("语音合成", test_tts)
        check(f"语音识别（{args.asr_size}）", lambda: test_asr(args.asr_size))

    print("\n" + "=" * 56)
    print(f"通过 {len(PASSED)} 项，失败 {len(FAILED)} 项")
    for name, error in FAILED:
        print(f"  [FAIL] {name}: {error}")
    return 0 if not FAILED else 1


if __name__ == "__main__":
    raise SystemExit(main())