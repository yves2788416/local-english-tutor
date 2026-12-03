"""学习计划与统计：今天该练什么、这周进步了多少、大概掌握了多少词。

规则是明确的、可解释的，不依赖模型——这样用户能看懂“为什么今天让我练这个”。
"""

from __future__ import annotations

from datetime import date, timedelta

from . import config, db

LEVEL_TO_CEFR = {
    "A1": (0, "入门 A1"),
    "A2": (300, "基础 A2"),
    "B1": (1200, "进阶 B1"),
    "B2": (2800, "中高级 B2"),
}


def daily_plan(settings: dict | None = None) -> list[dict]:
    """今天的任务清单：每项都有目标、已完成量、跳转位置和一句推荐理由。"""
    settings = settings or config.load_settings()
    today = db.get_daily()
    word_stats = db.word_stats()
    error_stats = db.error_stats()

    due = word_stats["due"]
    plan: list[dict] = []

    plan.append(
        {
            "key": "review",
            "title": "复习单词",
            "icon": "style",
            "target": min(max(due, 0), 40),
            "done": today["reviews"],
            "unit": "个",
            "page": "app_pages/vocabulary.py",
            "label": "去复习",
            "reason": (
                f"有 {due} 个词到期了，先复习再学新的记得最牢。"
                if due
                else "今天没有到期的词，可以直接去学新词。"
            ),
        }
    )

    plan.append(
        {
            "key": "new",
            "title": "学新词",
            "icon": "library_add",
            "target": int(settings.get("goal_new_words", 8)),
            "done": today["new_words"],
            "unit": "个",
            "page": "app_pages/vocabulary.py",
            "label": "去学新词",
            "reason": "从分级词库里按词频挑，都是最值得先学的词。",
        }
    )

    plan.append(
        {
            "key": "pron",
            "title": "跟读纠音",
            "icon": "record_voice_over",
            "target": int(settings.get("goal_pron", 5)),
            "done": today["pron"],
            "unit": "句",
            "page": "app_pages/pronunciation.py",
            "label": "去练发音",
            "reason": "逐词标出读错和漏读的地方，再说口型怎么改。",
        }
    )

    plan.append(
        {
            "key": "chat",
            "title": "开口说话",
            "icon": "forum",
            "target": 10,
            "done": today["messages"],
            "unit": "轮",
            "page": "app_pages/conversation.py",
            "label": "去对话",
            "reason": "学到的词必须用出去，否则过两天就忘。",
        }
    )

    if error_stats["open"]:
        plan.append(
            {
                "key": "errors",
                "title": "复练错题",
                "icon": "report",
                "target": min(error_stats["open"], 5),
                "done": 0,
                "unit": "条",
                "page": "app_pages/errors.py",
                "label": "去复练",
                "reason": f"错题本里还有 {error_stats['open']} 条待巩固，重写一遍比多背十个新词有用。",
            }
        )

    return plan


def next_action(plan: list[dict]) -> dict | None:
    """挑出最该做的那一件事：优先没完成的、优先级靠前的。"""
    for item in plan:
        if item["target"] > 0 and item["done"] < item["target"]:
            return item
    return None


def plan_progress(plan: list[dict]) -> tuple[float, int, int]:
    """(完成度 0-1, 已完成项, 总项)。"""
    items = [item for item in plan if item["target"] > 0]
    if not items:
        return 0.0, 0, 0
    finished = sum(1 for item in items if item["done"] >= item["target"])
    ratio = sum(min(1.0, item["done"] / item["target"]) for item in items) / len(items)
    return ratio, finished, len(items)


def weekly_summary() -> dict:
    """最近 7 天 vs 前 7 天。"""
    today = date.today()
    this_start = (today - timedelta(days=6)).isoformat()
    last_start = (today - timedelta(days=13)).isoformat()
    last_end = (today - timedelta(days=7)).isoformat()

    with db.db() as connection:
        this_week = connection.execute(
            """
            SELECT COALESCE(SUM(minutes), 0) AS minutes,
                   COALESCE(SUM(reviews), 0) AS reviews,
                   COALESCE(SUM(pron), 0) AS pron,
                   COALESCE(SUM(messages), 0) AS messages,
                   COALESCE(SUM(new_words), 0) AS new_words,
                   COUNT(*) AS days
              FROM daily WHERE day >= ?
            """,
            (this_start,),
        ).fetchone()
        last_week = connection.execute(
            """
            SELECT COALESCE(SUM(minutes), 0) AS minutes,
                   COALESCE(SUM(reviews), 0) AS reviews,
                   COALESCE(SUM(pron), 0) AS pron,
                   COALESCE(SUM(messages), 0) AS messages,
                   COALESCE(SUM(new_words), 0) AS new_words,
                   COUNT(*) AS days
              FROM daily WHERE day >= ? AND day < ?
            """,
            (last_start, last_end),
        ).fetchone()
        pron_avg = connection.execute(
            """
            SELECT AVG(score) AS avg_score FROM pron_records
             WHERE created_at >= ?
            """,
            (this_start,),
        ).fetchone()

    return {
        "this_week": {key: float(this_week[key] or 0) for key in this_week.keys()},
        "last_week": {key: float(last_week[key] or 0) for key in last_week.keys()},
        "pron_avg": round(float(pron_avg["avg_score"] or 0), 1),
    }


def vocab_estimate() -> dict:
    """根据个人词库里的掌握情况，给一个保守的词汇量和 CEFR 参考。"""
    words = db.word_stats()
    known = words["mastered"] + words["learning"] * 0.5
    estimate = int(known)
    level = "入门 A1"
    for key in ("A2", "B1", "B2"):
        if estimate >= LEVEL_TO_CEFR[key][0]:
            level = LEVEL_TO_CEFR[key][1]
    return {
        "known": words["mastered"],
        "learning": words["learning"],
        "estimate": estimate,
        "level": level,
    }


def error_focus(limit: int = 3) -> list[dict]:
    """最需要补的几类错误。"""
    stats = db.error_stats()
    names = {
        "grammar": "语法（主谓一致 / 时态）",
        "word_choice": "用词（搭配 / 词义）",
        "naturalness": "地道度（说法不够自然）",
        "pronunciation": "发音",
        "other": "其他",
    }
    items = sorted(stats["by_category"].items(), key=lambda kv: -kv[1])[:limit]
    return [{"category": key, "name": names.get(key, key), "count": count} for key, count in items]