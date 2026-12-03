"""精读文库：原创短文 + 公有领域经典片段，可以读，也可以导出分享。"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core import config, content, export, ui

settings = config.load_settings()
show_cn = settings.get("show_cn", True)

LIBRARY = content.readings()

st.title("精读文库", icon=":material/local_library:")
st.caption(
    "精选短文和经典片段：篇篇有中文对照、重点词和讲解。"
    "想发给别人看，可以直接导出成 Word 或 Markdown。"
)

if not LIBRARY:
    st.warning("文库内容缺失（content/readings.json 没读到）。", icon=":material/error:")
    st.stop()

# --------------------------------------------------------------------------- #
# 筛选
# --------------------------------------------------------------------------- #
types = ["全部"] + sorted({item.get("type", "其他") for item in LIBRARY})
levels = ["全部"] + sorted({item.get("level", "A1") for item in LIBRARY})

with st.container(border=True):
    col_type, col_level = st.columns([1.2, 1])
    with col_type:
        picked_type = st.segmented_control(
            "类型", types, default="全部", key="lib_type"
        ) or "全部"
    with col_level:
        picked_level = st.selectbox("难度", levels, key="lib_level")

pool = content.readings_by_type(picked_type, picked_level)
if not pool:
    st.info("这个筛选条件下没有文章，换个类型或难度试试。", icon=":material/filter_alt:")
    st.stop()

st.caption(f"共 {len(pool)} 篇 · {len(LIBRARY)} 篇全库")

# --------------------------------------------------------------------------- #
# 选一篇
# --------------------------------------------------------------------------- #
labels = [
    f"{item['title']}　·　{item.get('level', '')}　·　{item.get('tag', '')}" for item in pool
]
picked_label = st.radio(
    "选择一篇",
    labels,
    key="lib_pick",
    label_visibility="collapsed",
)
article = pool[labels.index(picked_label)]
reading_id = article.get("id", "")

if st.session_state.get("lib_current") != reading_id:
    st.session_state["lib_current"] = reading_id
    st.session_state["lib_show_cn"] = show_cn

word_count = sum(len(paragraph.split()) for paragraph in article.get("paragraphs") or [])
minutes = max(1, round(word_count / 90))

# --------------------------------------------------------------------------- #
# 文章
# --------------------------------------------------------------------------- #
with st.container(border=True):
    st.markdown(f"## {article.get('title', '')}")
    if article.get("title_cn"):
        st.markdown(f"*{article['title_cn']}*")
    meta = " · ".join(
        str(x)
        for x in (
            article.get("author", ""),
            article.get("source", ""),
            article.get("level", ""),
            article.get("tag", ""),
        )
        if x
    )
    st.caption(f"{meta}　·　{word_count} 词　·　约 {minutes} 分钟")
    if article.get("summary_cn"):
        st.info(article["summary_cn"], icon=":material/lightbulb:")

    toggle_cn = st.toggle("显示中文对照", value=bool(st.session_state.get("lib_show_cn")), key="lib_cn_toggle")
    st.session_state["lib_show_cn"] = toggle_cn

    st.divider()

    translations = article.get("paragraphs_cn") or []
    for index, paragraph in enumerate(article.get("paragraphs") or []):
        st.markdown(paragraph)
        with st.container(horizontal=True, vertical_alignment="center"):
            with st.container():
                ui.speak_buttons(paragraph, key_prefix=f"lib_{reading_id}_{index}")
            if toggle_cn and index < len(translations):
                st.caption(translations[index])
        st.space("small")

# --------------------------------------------------------------------------- #
# 重点词 + 讲解
# --------------------------------------------------------------------------- #
left_col, right_col = st.columns([1, 1])

with left_col:
    with st.container(border=True):
        st.markdown("**:material/spellcheck: 重点词**")
        for item in article.get("key_words") or []:
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(f"**{item.get('word', '')}** {item.get('phonetic', '')}")
                st.caption(item.get("meaning", ""))
            if st.button(
                "收进生词本",
                key=f"lib_add_{reading_id}_{item.get('word', '')}",
                icon=":material/add:",
            ):
                added = db.add_word(
                    item.get("word", ""),
                    meaning=item.get("meaning", ""),
                    phonetic=item.get("phonetic", ""),
                    source="reading",
                )
                ui.flash(f"已加入生词本：{item.get('word', '')}" if added else "这个词已经在生词本里了")

with right_col:
    with st.container(border=True):
        st.markdown("**:material/school: 讲解**")
        for note in article.get("notes") or []:
            st.markdown(f"**{note.get('title', '')}**")
            st.caption(note.get("body", ""))

# --------------------------------------------------------------------------- #
# 分享 / 导出
# --------------------------------------------------------------------------- #
with st.container(border=True):
    st.markdown("**:material/ios_share: 分享出去**")
    st.caption("导出成文档，直接发给老师、同学，或者打印出来看。")

    markdown_text = export.to_markdown(article, with_cn=True)
    docx_bytes = export.to_docx([article], with_cn=True)

    safe_name = reading_id or "article"
    col_a, col_b, col_c = st.columns(3)
    with col_a:
        st.download_button(
            "下载 Word",
            data=docx_bytes,
            file_name=f"{safe_name}.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            icon=":material/description:",
            width="stretch",
        )
    with col_b:
        st.download_button(
            "下载 Markdown",
            data=markdown_text.encode("utf-8"),
            file_name=f"{safe_name}.md",
            mime="text/markdown",
            icon=":material/code:",
            width="stretch",
        )
    with col_c:
        with st.popover("复制纯文本", icon=":material/content_copy:", width="stretch"):
            st.caption("点右上角的复制图标，粘贴到微信、邮件或笔记里都行。")
            st.code(markdown_text, language="markdown")

# --------------------------------------------------------------------------- #
# 全库导出
# --------------------------------------------------------------------------- #
with st.expander("把整个文库导出成一本书", icon=":material/library_books:"):
    st.caption(f"一共 {len(LIBRARY)} 篇，含中文对照、重点词和讲解，导出成一份 Word。")
    if st.button("生成整本文档", icon=":material/menu_book:", key="lib_make_book"):
        st.session_state["lib_book"] = export.to_docx(LIBRARY, with_cn=True)
    if st.session_state.get("lib_book"):
        st.download_button(
            "下载《说英语 · 精读文库》",
            data=st.session_state["lib_book"],
            file_name="说英语-精读文库.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            icon=":material/download:",
        )

# --------------------------------------------------------------------------- #
# 目录总览
# --------------------------------------------------------------------------- #
with st.expander("看看还有什么可读的", icon=":material/list:"):
    table = pd.DataFrame(
        [
            {
                "标题": item.get("title", ""),
                "中文": item.get("title_cn", ""),
                "类型": item.get("type", ""),
                "难度": item.get("level", ""),
                "作者": item.get("author", ""),
                "词数": sum(len(p.split()) for p in item.get("paragraphs") or []),
            }
            for item in LIBRARY
        ]
    )
    st.dataframe(table, hide_index=True, width="stretch")