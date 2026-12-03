"""今日学习：今天练什么、这周进步多少，一屏看完。"""

from __future__ import annotations

from datetime import datetime

import streamlit as st

from core import config, db, planner, ui

settings = config.load_settings()
stats = db.word_stats()
today = db.get_daily()
streak_days = db.streak()
totals = db.totals()
level = config.level_info(settings.get("level", "A1"))
bank = db.wordbank_stats()

hour = datetime.now().hour
if hour < 6:
    greeting = "这个点还在练，佩服"
elif hour < 11:
    greeting = "早上好"
elif hour < 14:
    greeting = "中午好"
elif hour < 19:
    greeting = "下午好"
else:
    greeting = "晚上好"

learner = settings.get("learner_name") or "同学"
st.title(f"{greeting}，{learner}", icon=":material/waving_hand:")
st.caption(
    f"当前水平：{level['label']} · {level['desc']}　｜　"
    f"分级词库 {bank['total']} 词 · 我的生词 {stats['total']} 个"
)

col1, col2, col3, col4 = st.columns(4)
col1.metric("连续学习", f"{streak_days} 天", border=True, height="stretch")
col2.metric("今日学习", f"{today['minutes']:.0f} 分钟", border=True, height="stretch")
col3.metric("待复习单词", f"{stats['due']} 个", border=True, height="stretch")
col4.metric("已掌握", f"{stats['mastered']} 个", border=True, height="stretch")

st.space("medium")

# --------------------------------------------------------------------------- #
# 今日计划
# --------------------------------------------------------------------------- #
plan = planner.daily_plan(settings)
ratio, finished, total_items = planner.plan_progress(plan)
action = planner.next_action(plan)

plan_col, side_col = st.columns([1.5, 1])

with plan_col:
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.subheader("今日计划", icon=":material/checklist:", divider=False)
            st.markdown(f":blue-badge[{finished}/{total_items} 项完成]")

        st.progress(ratio)

        if action:
            st.markdown(f"**:material/arrow_forward: 现在最该做：{action['title']}**")
            st.caption(action["reason"])
            st.page_link(action["page"], label=action["label"], icon=":material/play_arrow:")

        st.space("small")
        for item in plan:
            if item["target"] <= 0:
                continue
            done = min(item["done"], item["target"])
            pct = done / item["target"]
            suffix = " :green[✓ 完成]" if pct >= 1 else ""
            st.markdown(
                f":material/{item['icon']}: **{item['title']}**　"
                f"{done} / {item['target']} {item['unit']}{suffix}"
            )
            st.progress(pct)

with side_col:
    estimate = planner.vocab_estimate()
    with st.container(border=True):
        st.markdown("**:material/insights: 我的进度**")
        st.metric("掌握词数", f"{estimate['known']} 个")
        st.caption(f"学习中 {estimate['learning']} 个 · 参考水平：{estimate['level']}")
        st.caption(
            f"累计学习 {totals['minutes'] / 60:.1f} 小时 · 复习 {totals['reviews']} 次 · "
            f"对话 {totals['conversations']} 次"
        )

    focus = planner.error_focus(3)
    with st.container(border=True):
        st.markdown("**:material/report: 最需要补的地方**")
        if focus:
            for item in focus:
                st.markdown(f"- {item['name']}　:orange-badge[{item['count']} 条]")
            st.page_link("app_pages/errors.py", label="去错题本复练", icon=":material/arrow_forward:")
        else:
            st.caption("还没有错题记录。去情景对话里聊几轮，系统会自动记录被纠正的句子。")

st.space("medium")

# --------------------------------------------------------------------------- #
# 本周报告
# --------------------------------------------------------------------------- #
st.subheader("本周报告", icon=":material/bar_chart:", divider="gray")

weekly = planner.weekly_summary()
this_week, last_week = weekly["this_week"], weekly["last_week"]

week_cols = st.columns(4)
week_cols[0].metric(
    "学习时长",
    f"{this_week['minutes'] / 60:.1f} 小时",
    delta=f"{(this_week['minutes'] - last_week['minutes']) / 60:+.1f} 小时" if last_week["minutes"] else None,
    border=True,
    height="stretch",
)
week_cols[1].metric(
    "复习次数",
    f"{int(this_week['reviews'])} 次",
    delta=f"{int(this_week['reviews'] - last_week['reviews']):+d}" if last_week["reviews"] else None,
    border=True,
    height="stretch",
)
week_cols[2].metric(
    "跟读句子",
    f"{int(this_week['pron'])} 句",
    delta=f"{int(this_week['pron'] - last_week['pron']):+d}" if last_week["pron"] else None,
    border=True,
    height="stretch",
)
week_cols[3].metric(
    "说英语",
    f"{int(this_week['messages'])} 轮",
    delta=f"{int(this_week['messages'] - last_week['messages']):+d}" if last_week["messages"] else None,
    border=True,
    height="stretch",
)

if weekly["pron_avg"]:
    st.caption(f"本周跟读平均分 {weekly['pron_avg']:.0f} 分。")

series = db.daily_series(14)
if any(row["复习单词"] or row["跟读句子"] or row["对话轮次"] for row in series):
    import pandas as pd

    frame = pd.DataFrame(series).set_index("日期")
    st.bar_chart(frame, height=240, alt="最近 14 天的复习、跟读和对话次数")
else:
    st.caption("还没有学习记录。做完第一轮复习，这里就会出现你的曲线。")

# --------------------------------------------------------------------------- #
# 快捷入口
# --------------------------------------------------------------------------- #
st.space("small")
with st.container(horizontal=True):
    st.page_link("app_pages/idioms.py", label="地道口语", icon=":material/tips_and_updates:")
    st.page_link("app_pages/wordbank.py", label="分级词库", icon=":material/library_books:")
    st.page_link("app_pages/interview.py", label="面试口试", icon=":material/badge:")
    st.page_link("app_pages/reading.py", label="精读听写", icon=":material/menu_book:")
    st.page_link("app_pages/errors.py", label="错题本", icon=":material/report:")
    st.page_link("app_pages/history.py", label="历史记录", icon=":material/history:")