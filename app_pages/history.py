"""历史记录：回看练过的对话、面试报告、跟读成绩和复习记录。"""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from core import config, db, ui

st.title("历史记录", icon=":material/history:")
st.caption("练过的都在这儿 —— 想不起上次说了什么、面试打了多少分，翻这里。")

totals = db.practice_totals()
metrics = st.columns(4)
metrics[0].metric("对话 / 面试", f"{totals['conversations']} 次", border=True)
metrics[1].metric("说过的句子", f"{totals['messages']} 句", border=True)
metrics[2].metric("跟读", f"{totals['pron']} 句", border=True)
metrics[3].metric("复习", f"{totals['reviews']} 次", border=True)

VIEWS = ["对话与面试", "跟读记录", "复习记录"]
view = st.segmented_control(
    "看什么",
    VIEWS,
    default="对话与面试",
    key="history_view",
    label_visibility="collapsed",
    width="stretch",
) or "对话与面试"


def _when(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%m-%d %H:%M")
    except (TypeError, ValueError):
        return str(value)[:16]


# --------------------------------------------------------------------------- #
# 对话与面试
# --------------------------------------------------------------------------- #
if view == "对话与面试":
    KINDS = {"全部": None, "情景对话": "conversation", "面试口试": "interview"}
    picked = st.pills("类型", list(KINDS), default="全部", key="history_kind") or "全部"
    rows = db.recent_conversations(60, kind=KINDS[picked])

    if not rows:
        st.info(
            "还没有记录。去「情景对话」聊两句，或者「面试口试」模拟一轮，这里就会有了。",
            icon=":material/chat_bubble:",
        )
    else:
        for row in rows:
            icon = (
                ":material/record_voice_over:"
                if row["kind"] == "conversation"
                else ":material/badge:"
            )
            talked = int(row["turns"] or 0)
            label = (
                f"{row['scene']} · {_when(row['started_at'])} · "
                f"{talked} 轮 · {row['level']}"
            )
            with st.expander(label, icon=icon):
                detail = db.conversation_detail(row["id"])
                messages = detail["messages"] if detail else []

                if not messages:
                    st.caption("这次没有说话记录（可能只是打开看了看，或者当时页面出错了）。")
                else:
                    for message in messages:
                        if message["role"] == "user":
                            with st.chat_message("user"):
                                st.markdown(message["content_en"])
                        else:
                            with st.chat_message("assistant"):
                                st.markdown(message["content_en"])
                                if message.get("content_cn"):
                                    st.caption(message["content_cn"])
                                extra = message.get("extra") or {}
                                correction = extra.get("correction") if isinstance(extra, dict) else None
                                if correction and correction.get("has_issue"):
                                    st.caption(
                                        f":orange[改成] {correction.get('better', '')}"
                                        f"　{correction.get('explanation', '')}"
                                    )

                summary = detail["summary"] if detail else None
                if summary:
                    st.divider()
                    if row["kind"] == "interview":
                        st.markdown(f"**:material/assignment: 面试报告 · {summary.get('score', '-')} 分**")
                        for point in summary.get("good_points") or []:
                            st.markdown(f"- :green[{point}]")
                        for issue in summary.get("issues") or []:
                            st.markdown(
                                f"- ~~{issue.get('original', '')}~~ → :green[{issue.get('better', '')}]"
                                f"　{issue.get('why', '')}"
                            )
                        for step in summary.get("next_steps") or []:
                            st.markdown(f"- {step}")
                    else:
                        st.markdown(f"**:material/insights: 复盘 · {summary.get('score', '-')} 分**")
                        if summary.get("good"):
                            st.markdown(f"- 做得好：{summary['good']}")
                        if summary.get("improve"):
                            st.markdown(f"- 下次注意：{summary['improve']}")
                        if summary.get("tip"):
                            st.markdown(f"- 建议：{summary['tip']}")
                else:
                    st.caption("这次没有生成复盘（对话没结束就离开了）。")

                if st.button("删除这条", icon=":material/delete:", key=f"del_conv_{row['id']}"):
                    db.delete_conversation(row["id"])
                    st.rerun()

# --------------------------------------------------------------------------- #
# 跟读记录
# --------------------------------------------------------------------------- #
elif view == "跟读记录":
    recent = db.pron_recent(100)
    if not recent:
        st.info(
            "还没有跟读记录。去「发音纠音」，录音或上传一段音频，读一句试试。",
            icon=":material/record_voice_over:",
        )
    else:
        daily = db.pron_daily(30)
        if len(daily) >= 2:
            frame = pd.DataFrame(daily).rename(
                columns={"day": "日期", "avg_score": "平均分", "count": "句数"}
            )
            st.markdown("**最近 30 天的跟读分**")
            st.line_chart(frame, x="日期", y="平均分", height=200)
            st.caption(
                "  ".join(
                    f"{row['day'][5:]}：{row['count']} 句" for row in daily[-7:]
                )
            )

        table = pd.DataFrame(
            [
                {
                    "时间": _when(row["created_at"]),
                    "目标句": row["target"],
                    "得分": row["score"],
                    "准确度": row["accuracy"],
                    "流利度": row["fluency"],
                    "语速": row["wpm"],
                    "听到的": (row["transcript"] or "")[:80],
                }
                for row in recent
            ]
        )
        st.dataframe(
            table,
            hide_index=True,
            width="stretch",
            column_config={
                "得分": st.column_config.ProgressColumn(
                    "得分", min_value=0, max_value=100, format="%d"
                ),
            },
        )

        # 哪几句最需要练
        by_target: dict[str, list[int]] = {}
        for row in recent:
            by_target.setdefault(row["target"], []).append(int(row["score"] or 0))
        weakest = sorted(
            ((target, scores) for target, scores in by_target.items() if len(scores) >= 2),
            key=lambda item: sum(item[1]) / len(item[1]),
        )[:3]
        if weakest:
            st.markdown("**:material/trending_down: 这几句最需要再练**")
            for target, scores in weakest:
                average = sum(scores) / len(scores)
                best = max(scores)
                st.markdown(f"- {target}　平均 {average:.0f} 分 · 最好 {best} 分 · 练过 {len(scores)} 次")

# --------------------------------------------------------------------------- #
# 复习记录
# --------------------------------------------------------------------------- #
else:
    history = db.review_history(100)
    if not history:
        st.info(
            "还没有复习记录。去「背单词」加几个词，很快就会有。",
            icon=":material/style:",
        )
    else:
        correct = sum(1 for row in history if row["correct"])
        st.caption(f"最近 {len(history)} 次复习，答对 {correct} 次（{correct / len(history):.0%}）。")

        table = pd.DataFrame(
            [
                {
                    "时间": _when(row["ts"]),
                    "单词": row["word"],
                    "释义": (row["meaning"] or "")[:28],
                    "结果": "对" if row["correct"] else "错",
                    "下次间隔": f"{row['new_interval']:.0f} 天" if row["new_interval"] else "-",
                }
                for row in history
            ]
        )
        st.dataframe(table, hide_index=True, width="stretch")

        mistakes: dict[str, int] = {}
        for row in history:
            if not row["correct"]:
                mistakes[row["word"]] = mistakes.get(row["word"], 0) + 1
        if mistakes:
            st.markdown("**:material/psychology: 最容易忘的词**")
            for word, times in sorted(mistakes.items(), key=lambda item: -item[1])[:8]:
                st.markdown(f"- **{word}** —— 忘过 {times} 次")