"""分级词库：4400 词，按 CEFR 档位和考试标签筛选，批量加入自己的复习队列。"""

from __future__ import annotations

import streamlit as st

from core import content, db, ui

settings = st.session_state.get("settings") or {}
LEVEL_LABELS = {"A1": "入门 A1", "A2": "基础 A2", "B1": "进阶 B1", "B2": "拓展 B2"}
TAG_LABELS = {
    "": "全部",
    "zk": "中考",
    "gk": "高考",
    "cet4": "四级",
    "cet6": "六级",
    "ky": "考研",
    "ielts": "雅思",
    "toefl": "托福",
}

stats = db.wordbank_stats()
page_size = 40

st.title("分级词库", icon=":material/library_books:")
st.caption(
    f"共 {stats['total']} 词，其中 {stats['with_example']} 个带真实例句。"
    "按使用频率分成四档，点选后可以直接加入复习队列。"
)

if stats["total"] == 0:
    st.warning(
        "词库是空的。请先运行 `tools/build_wordbank.py` 生成 content/wordbank.json，再重启软件。",
        icon=":material/build:",
    )
    st.stop()

# --------------------------------------------------------------------------- #
# 概览
# --------------------------------------------------------------------------- #
overview = st.columns(4)
for column, tier in zip(overview, ("A1", "A2", "B1", "B2")):
    column.metric(LEVEL_LABELS[tier], f"{stats['tiers'].get(tier, 0)} 词", border=True)

st.space("small")

# --------------------------------------------------------------------------- #
# 筛选
# --------------------------------------------------------------------------- #
with st.container(border=True):
    row1, row2 = st.columns([1.4, 1])
    with row1:
        tier_choice = st.segmented_control(
            "档位",
            options=["A1", "A2", "B1", "B2", "全部"],
            default="A1",
            key="wb_tier",
        )
    with row2:
        tag_choice = st.selectbox(
            "考试标签",
            options=list(TAG_LABELS.keys()),
            format_func=lambda key: TAG_LABELS[key],
            key="wb_tag",
        )

    row3, row4 = st.columns([1.6, 1])
    with row3:
        query = st.text_input(
            "搜索单词或中文释义",
            type="search",
            placeholder="例如 coffee 或 咖啡",
            key="wb_query",
        )
    with row4:
        only_new = st.toggle(
            "只看还没加入的",
            value=True,
            key="wb_only_new",
            help="关掉之后可以看到你已经收进生词本的词",
        )

tier = None if (tier_choice or "全部") == "全部" else tier_choice
tag = tag_choice or None

total = db.wordbank_count_filtered(tier, tag, query or "", only_new=only_new)
st.caption(f"符合条件 {total} 个词")

if total == 0:
    st.info("没有符合条件的词，换个档位或标签试试。", icon=":material/search_off:")
    st.stop()

pages = max(1, (total + page_size - 1) // page_size)
if "wb_page" not in st.session_state or st.session_state.get("wb_page_total") != (total, tier, tag, query):
    st.session_state["wb_page"] = 0
    st.session_state["wb_page_total"] = (total, tier, tag, query)

with st.container(horizontal=True, vertical_alignment="center"):
    if st.button("上一页", icon=":material/chevron_left:", disabled=st.session_state["wb_page"] <= 0):
        st.session_state["wb_page"] -= 1
        st.rerun()
    st.caption(f"第 {st.session_state['wb_page'] + 1} / {pages} 页")
    if st.button("下一页", icon=":material/chevron_right:", disabled=st.session_state["wb_page"] >= pages - 1):
        st.session_state["wb_page"] += 1
        st.rerun()

rows = db.wordbank_browse(
    tier,
    tag,
    query or "",
    only_new=only_new,
    limit=page_size,
    offset=st.session_state["wb_page"] * page_size,
)

table = [
    {
        "单词": row["word"],
        "音标": row["phonetic"],
        "释义": row["meaning"],
        "档": row["tier"],
        "标签": " · ".join(
            label
            for label in (
                key.upper() if key in {"cet4", "cet6"} else TAG_LABELS.get(key, key)
                for key in (row["tags"] or "").split()
            )
            if label
        ),
        "例句": row["example_en"] or "",
    }
    for row in rows
]

event = st.dataframe(
    table,
    hide_index=True,
    height=520,
    on_select="rerun",
    selection_mode="multi-row",
    column_config={
        "单词": st.column_config.TextColumn("单词", width="small"),
        "音标": st.column_config.TextColumn("音标", width="small"),
        "释义": st.column_config.TextColumn("释义", width="medium"),
        "档": st.column_config.TextColumn("档", width="small"),
        "标签": st.column_config.TextColumn("标签", width="small"),
        "例句": st.column_config.TextColumn("例句", width="large"),
    },
    alt="分级词库列表，可按行多选后加入复习队列",
)

selected_indexes = list(getattr(event.selection, "rows", []) or [])
selected_words = [rows[index]["word"] for index in selected_indexes if index < len(rows)]

with st.container(horizontal=True, vertical_alignment="center"):
    st.caption(f"已选中 {len(selected_words)} 个词")
    if st.button(
        "加入复习队列",
        icon=":material/playlist_add:",
        type="primary",
        disabled=not selected_words,
    ):
        added = db.add_bank_batch(selected_words)
        ui.flash(f"加入了 {added} 个词，会在「背单词 → 学新词」里出现")
        st.rerun()

# --------------------------------------------------------------------------- #
# 快速挑词
# --------------------------------------------------------------------------- #
st.space("medium")
st.subheader("按需快速添加", icon=":material/bolt:", divider="gray")

quick_left, quick_right = st.columns(2)
with quick_left:
    if st.button(
        f"按我的水平自动加 10 个（{settings.get('level', 'A1')} 档高频词）",
        icon=":material/auto_awesome_motion:",
        width="stretch",
    ):
        picks = db.wordbank_next(settings.get("level", "A1"), limit=10)
        added = db.add_bank_batch([row["word"] for row in picks])
        ui.flash(f"加入了 {added} 个词")
        st.rerun()
with quick_right:
    if st.button("把中考核心词前 20 个加进来", icon=":material/school:", width="stretch"):
        picks = db.wordbank_browse("A1", "zk", "", limit=20)
        added = db.add_bank_batch([row["word"] for row in picks])
        ui.flash(f"加入了 {added} 个词")
        st.rerun()

st.space("small")
st.caption(
    "词库来源：ECDICT（中文释义、音标、词频、考试标签）+ Tatoeba 中英句对（真实例句）。"
    "全部离线可用。"
)