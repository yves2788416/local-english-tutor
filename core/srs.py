"""间隔重复（SRS）调度。

在经典 SM-2 上做了一个更适合“入门学习者”的改动：
* 第一次记对 → 8 分钟后再见一次，防止“当场记住、明天忘光”；
* 第二次记对 → 1 天后；
* 之后按 ease 逐步拉长间隔；
* 答错则回到 5 分钟后的短复习，并扣一点 ease。

quality 取值（界面上四个按钮）：
    1 = 完全忘了   3 = 有点印象   4 = 记得   5 = 太简单
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

MIN_EASE = 1.3
MAX_EASE = 2.8

QUALITY_LABELS = {
    1: ("完全忘了", "red"),
    3: ("有点模糊", "orange"),
    4: ("记得", "green"),
    5: ("太简单", "blue"),
}

DEFAULT_EASE = 2.5
LAPSE_MINUTES = 5
FIRST_STEP_MINUTES = 8


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def schedule(
    ease: float,
    interval_days: float,
    reps: int,
    lapses: int,
    quality: int,
    now: datetime | None = None,
) -> dict:
    """根据这次复习的得分，算出新的调度状态。"""
    now = now or datetime.now()
    ease = float(ease or DEFAULT_EASE)
    interval_days = float(interval_days or 0)
    reps = int(reps or 0)
    lapses = int(lapses or 0)
    quality = int(_clamp(quality, 1, 5))

    if quality < 3:
        # 忘了：回到短间隔，扣 ease
        reps = 0
        interval_days = 0.0
        lapses += 1
        ease = _clamp(ease - 0.2, MIN_EASE, MAX_EASE)
        due = now + timedelta(minutes=LAPSE_MINUTES)
    else:
        ease = _clamp(
            ease + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)), MIN_EASE, MAX_EASE
        )
        reps += 1
        if reps == 1:
            interval_days = FIRST_STEP_MINUTES / 1440
        elif reps == 2:
            interval_days = 1.0
        elif reps == 3:
            interval_days = 3.0
        else:
            grown = max(1.0, interval_days * ease)
            if quality >= 5:
                grown *= 1.25  # 太简单就跳得更快
            interval_days = round(min(grown, 365), 2)
        due = now + timedelta(days=interval_days)

    mastery = mastery_score(reps, ease, lapses, interval_days)

    return {
        "ease": round(ease, 3),
        "interval_days": round(interval_days, 4),
        "reps": reps,
        "lapses": lapses,
        "due_at": due.isoformat(timespec="seconds"),
        "mastery": mastery,
    }


def mastery_score(reps: int, ease: float, lapses: int, interval_days: float) -> float:
    """0-100 的掌握度，用于界面上的进度和统计。"""
    if reps <= 0:
        return 0.0
    base = 100 * (1 - 0.62 ** reps)
    if interval_days >= 7:
        base += 12
    elif interval_days >= 1:
        base += 6
    base -= min(30, lapses * 8)
    return round(_clamp(base, 0, 100), 1)


def format_interval(interval_days: float) -> str:
    """把天数翻译成人话，例如「8 分钟后」「3 天后」。"""
    if interval_days <= 0:
        return "现在"
    minutes = interval_days * 1440
    if minutes < 60:
        return f"{max(1, round(minutes))} 分钟后"
    hours = minutes / 60
    if hours < 24:
        return f"{hours:.0f} 小时后"
    days = interval_days
    if days < 30:
        return f"{days:.0f} 天后"
    months = days / 30
    return f"{months:.1f} 个月后"


def next_review_hint(result: dict) -> str:
    return f"下次复习：{format_interval(result['interval_days'])}"


def is_due(due_at: str | None, now: datetime | None = None) -> bool:
    if not due_at:
        return True
    now = now or datetime.now()
    try:
        return datetime.fromisoformat(due_at) <= now
    except ValueError:
        return True


def days_until(due_at: str | None, now: datetime | None = None) -> int:
    if not due_at:
        return 0
    now = now or datetime.now()
    try:
        delta = datetime.fromisoformat(due_at) - now
    except ValueError:
        return 0
    return math.ceil(delta.total_seconds() / 86400)


def human_due(due_at: str | None) -> str:
    """给表格用的简短到期描述。"""
    if not due_at:
        return "待学习"
    try:
        target = datetime.fromisoformat(due_at)
    except ValueError:
        return "待学习"
    delta = target - datetime.now()
    seconds = delta.total_seconds()
    if seconds <= 0:
        return "现在"
    if seconds < 3600:
        return f"{max(1, round(seconds / 60))} 分钟后"
    if seconds < 86400:
        return f"{seconds / 3600:.0f} 小时后"
    return f"{seconds / 86400:.0f} 天后"