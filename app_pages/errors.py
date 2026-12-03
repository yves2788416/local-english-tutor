"""错题本：把每次被纠正的句子沉淀下来，再拿出来复练。

这是「真的学会」的闭环：说错 → 记录 → 归类 → 重写一遍 → 标记已巩固。
"""

from __future__ import annotations

import difflib

import streamlit as st

from core import db, scoring, ui

CATEGORY_LABELS = {
    "grammar": "语法",
    "word_choice": "用词",
    "naturalness": "地道度",
    "pronunciation": "发音",
    "other": "其他",
}
COLOR = {"grammar": "orange", "word_choice": "blue", "naturalness": "violet",
         "pronunciation": "green", "other": "gray"}

stats = db.error_stats()

st.title("错题本", icon=":material/report:")
st.caption("这里记着你所有被纠正过的句子。复习它，比多背十个新词有用。")

col1, col2, col3 = st.columns(3)
col1.metric("待巩固", f"{stats['open']} 条", border=True)
col2.metric("已巩固", f"{stats['fixed']} 条", border=True)
col3.metric("本周新增", f"{stats['recent_week']} 条", border=True)

if stats["open"] == 0 and stats["fixed"] == 0:
    st.info(
        "还没有错题记录。去「情景对话」聊几轮，系统会自动把纠正过的句子记在这里。",
        icon=":material/lightbulb:",
    )
    st.page_link("app_pages/conversation.py", label="去开始一轮对话", icon=":material/forum:")
    st.stop()

st.space("small")

if stats["by_category"]:
    with st.container(border=True):
        st.markdown("**错误类型分布**")
        total = sum(stats["by_category"].values()) or 1
        cols = st.columns(len(stats["by_category"]))
        for column, (category, count) in zip(cols, sorted(stats["by_category"].items(), key=lambda kv: -kv[1])):
            column.metric(CATEGORY_LABELS.get(category, category), f"{count} 条", f"{count / total:.0%}")

tab_drill, tab_list = st.tabs(["复练", "全部记录"])

# --------------------------------------------------------------------------- #
# 复练
# --------------------------------------------------------------------------- #
with tab_drill:
    only_open = st.toggle("只练还没巩固的", value=True, key="err_only_open")
    categories = ["全部"] + [CATEGORY_LABELS[key] for key in CATEGORY_LABELS]
    picked = st.selectbox("按类型筛选", categories, key="err_category")
    reverse = {value: key for key, value in CATEGORY_LABELS.items()}
    category_filter = None if picked == "全部" else reverse.get(picked)

    rows = db.error_list(category_filter, only_open=only_open, limit=200)

    if not rows:
        st.success("这一类都练完了，很厉害。", icon=":material/emoji_events:")
    else:
        if "err_index" not in st.session_state:
            st.session_state["err_index"] = 0
        index = st.session_state["err_index"] % len(rows)
        row = rows[index]

        st.caption(f"第 {index + 1} / {len(rows)} 条 · 来自{row['source']} {row['scene']}")
        st.progress(index / max(1, len(rows)))

        with st.container(border=True):
            st.caption("你当时是这样说的")
            st.markdown(f"### {row['original']}")
            st.caption(f":{COLOR.get(row['category'], 'blue')}-badge[{CATEGORY_LABELS.get(row['category'], row['category'])}]")

        typed = st.text_input(
            "试着把它改成更地道的说法",
            key=f"err_input_{row['id']}",
            placeholder="重新写一遍，写完点下面的按钮",
        )

        with st.container(horizontal=True, vertical_alignment="bottom"):
            check = st.button("对答案", icon=":material/fact_check:", type="primary", key="err_check")
            reveal = st.button("直接看答案", icon=":material/visibility:", key="err_reveal")
            nxt = st.button("下一条", icon=":material/arrow_forward:", key="err_next")

        if check and typed.strip():
            ratio = difflib.SequenceMatcher(
                None, scoring.normalize(typed), scoring.normalize(row["better"])
            ).ratio()
            if ratio >= 0.95:
                st.success("完全正确，这句你记住了。", icon=":material/check_circle:")
                db.mark_error_fixed(row["id"])
            elif ratio >= 0.7:
                st.warning(f"很接近了（相似度 {ratio:.0%}），再看看差别。", icon=":material/near_me:")
            else:
                st.error(f"还差一些（相似度 {ratio:.0%}）。", icon=":material/cancel:")
            st.markdown(f"**参考答案：** :green[{row['better']}]")
            if row["why"]:
                st.caption(row["why"])
            ui.speak_buttons(row["better"], key_prefix=f"err_speak_{row['id']}")

        if reveal:
            st.markdown(f"**参考答案：** :green[{row['better']}]")
            if row["why"]:
                st.caption(row["why"])
            ui.speak_buttons(row["better"], key_prefix=f"err_reveal_{row['id']}")
            st.caption("觉得已经会了？点下面的「标记已巩固」。")

        if nxt:
            st.session_state["err_index"] = index + 1
            st.rerun()

        with st.container(horizontal=True):
            if st.button("标记已巩固", icon=":material/task_alt:", key="err_fix"):
                db.mark_error_fixed(row["id"])
                st.session_state["err_index"] = index + 1
                ui.flash("已标记为掌握")
                st.rerun()
            if st.button("以后别再考我", icon=":material/delete:", key="err_drop"):
                db.mark_error_fixed(row["id"])
                st.session_state["err_index"] = index + 1
                st.rerun()

# --------------------------------------------------------------------------- #
# 全部记录
# --------------------------------------------------------------------------- #
with tab_list:
    show_all = st.toggle("显示已巩固的", value=False, key="err_show_all")
    rows = db.error_list(None, only_open=not show_all, limit=300)

    if not rows:
        st.caption("没有记录。")
    else:
        table = [
            {
                "状态": "已巩固" if row["fixed"] else "待巩固",
                "类型": CATEGORY_LABELS.get(row["category"], row["category"]),
                "原句": row["original"],
                "更好说法": row["better"],
                "原因": row["why"],
                "来源": f"{row['source']} {row['scene']}".strip(),
                "时间": row["created_at"][5:16].replace("T", " "),
            }
            for row in rows
        ]
        st.dataframe(
            table,
            hide_index=True,
            height=460,
            column_config={
                "状态": st.column_config.TextColumn("状态", width="small"),
                "类型": st.column_config.TextColumn("类型", width="small"),
                "原句": st.column_config.TextColumn("原句", width="medium"),
                "更好说法": st.column_config.TextColumn("更好说法", width="medium"),
                "原因": st.column_config.TextColumn("原因", width="medium"),
                "来源": st.column_config.TextColumn("来源", width="small"),
                "时间": st.column_config.TextColumn("时间", width="small"),
            },
            alt="错题记录列表",
        )

        st.caption("想清空或导出，可以在「设置 → 数据」里操作。")