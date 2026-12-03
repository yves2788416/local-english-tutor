"""精读与听写：一句一句拆解文章，再反过来练听力。"""

from __future__ import annotations

import random
import re

import streamlit as st

from core import coach, config, db, llm, scoring, seed, tts, ui

settings = config.load_settings()
level = settings.get("level", "A1")

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'])")


def split_sentences(paragraph: str) -> list[str]:
    parts = [piece.strip() for piece in SENTENCE_SPLIT.split(paragraph.strip()) if piece.strip()]
    return parts or [paragraph.strip()]


def _passages() -> list[dict]:
    items = list(seed.READING_PASSAGES)
    custom = st.session_state.get("custom_passage")
    if custom:
        items.insert(0, custom)
    return items


st.title("精读听写", icon=":material/menu_book:")
st.caption("先读懂一句话，再把它听写出来。精读和听力用同一批材料，效果最好。")

passages = _passages()
with st.container(horizontal=True, vertical_alignment="bottom"):
    level_pick = st.segmented_control(
        "难度", ["全部", "A1", "A2", "B1"], default="全部", key="read_level"
    )
    pool = [
        item
        for item in passages
        if (level_pick or "全部") == "全部" or item.get("level") == level_pick
    ] or passages
    titles = [f"{item['title']} · {item.get('title_cn', '')}" for item in pool]
    picked = st.selectbox(
        "选择文章", titles, key="read_passage_pick", label_visibility="collapsed"
    )
passage = pool[titles.index(picked)]
st.caption(f"共 {len(pool)} 篇可选")
paragraphs = passage["paragraphs"]
all_sentences = [sentence for paragraph in paragraphs for sentence in split_sentences(paragraph)]

tab_read, tab_dictation, tab_import = st.tabs(["逐句精读", "听写练习", "导入文章"])

# --------------------------------------------------------------------------- #
# 精读
# --------------------------------------------------------------------------- #
with tab_read:
    st.caption(f"{passage.get('tag', '')} · {passage.get('level', 'A2')} · 共 {len(all_sentences)} 句")
    cache = st.session_state.setdefault("explain_cache", {})

    for p_index, paragraph in enumerate(paragraphs):
        sentences = split_sentences(paragraph)
        with st.container(border=True):
            st.markdown(f"**第 {p_index + 1} 段**")
            if st.button("播放这一段", icon=":material/volume_up:", key=f"read_play_p{p_index}"):
                st.session_state[f"read_audio_p{p_index}"] = paragraph
            if st.session_state.get(f"read_audio_p{p_index}"):
                ui.speak(paragraph)

            for s_index, sentence in enumerate(sentences):
                key = f"{passage['id']}_{p_index}_{s_index}"
                row_left, row_right = st.columns([6, 1])
                with row_left:
                    st.markdown(f"{sentence}")
                with row_right:
                    if st.button("", icon=":material/volume_up:", key=f"read_play_{key}", help="播放这一句"):
                        st.session_state[f"read_audio_{key}"] = sentence
                if st.session_state.get(f"read_audio_{key}"):
                    ui.speak(sentence)

                detail = st.expander(
                    "讲解这句话",
                    icon=":material/menu_book:",
                    key=f"read_exp_{key}",
                    on_change="rerun",
                )
                if detail.open:
                    if key not in cache:
                        try:
                            with st.spinner("正在拆解这句话…"):
                                cache[key] = coach.explain_sentence(sentence, level)
                        except llm.LLMError as exc:
                            ui.llm_error_block(exc)
                            cache[key] = None
                    explanation = cache.get(key)
                    if explanation:
                        st.markdown("**:material/translate: 中文翻译**")
                        st.write(explanation["translation_cn"])
                        if explanation["paraphrase"]:
                            st.markdown("**:material/swap_horiz: 换个简单说法**")
                            st.markdown(f"> {explanation['paraphrase']}")
                        if explanation["grammar"]:
                            st.markdown("**:material/rule: 语法点**")
                            for item in explanation["grammar"]:
                                st.markdown(f"- **{item['point']}**：{item['explain_cn']}")
                        if explanation["key_words"]:
                            st.markdown("**:material/key: 值得记的词**")
                            for word in explanation["key_words"]:
                                with st.container(horizontal=True, vertical_alignment="center"):
                                    st.markdown(
                                        f"**{word['word']}** {word['phonetic']} — {word['meaning_cn']}"
                                    )
                                    if st.button(
                                        "加入生词本",
                                        key=f"read_add_{key}_{word['word']}",
                                        icon=":material/add:",
                                        type="tertiary",
                                    ):
                                        if db.find_word(word["word"]) is None:
                                            db.add_word(
                                                word["word"],
                                                meaning=word["meaning_cn"],
                                                phonetic=word["phonetic"],
                                                source="reading",
                                            )
                                            db.bump_daily(new_words=1)
                                            ui.flash(f"已加入「{word['word']}」")
                                        else:
                                            ui.flash("词库里已经有了")
                        if explanation["question_en"]:
                            st.markdown("**:material/quiz: 检验一下**")
                            st.caption(explanation["question_en"])

# --------------------------------------------------------------------------- #
# 听写
# --------------------------------------------------------------------------- #
with tab_dictation:
    st.caption("听一句，写下来。系统会逐词告诉你哪里听错了。")

    with st.container(horizontal=True, vertical_alignment="bottom"):
        if st.button("随机一句", icon=":material/casino:", key="dict_random"):
            st.session_state["dict_target"] = random.choice(all_sentences)
            st.session_state["dict_result"] = None
            st.rerun()
        if st.button("换成本段第一句", icon=":material/format_list_numbered:", key="dict_first"):
            st.session_state["dict_target"] = all_sentences[0]
            st.session_state["dict_result"] = None
            st.rerun()

    target = st.session_state.get("dict_target")
    if target not in all_sentences:
        target = all_sentences[0]
        st.session_state["dict_target"] = target

    with st.container(border=True):
        st.markdown("**:material/headphones: 听写这一句**")
        col_play, col_slow = st.columns(2)
        with col_play:
            if st.button("播放（正常）", icon=":material/play_arrow:", key="dict_play", width="stretch"):
                st.session_state["dict_play_mode"] = "normal"
        with col_slow:
            if st.button("播放（慢速）", icon=":material/slow_motion_video:", key="dict_slow", width="stretch"):
                st.session_state["dict_play_mode"] = "slow"
        mode = st.session_state.get("dict_play_mode", "normal")
        if st.session_state.get("dict_play_mode"):
            audio, audio_format = tts.synthesize(
                target, rate="-28%" if mode == "slow" else settings.get("rate", "-12%")
            )
            if audio:
                st.audio(audio, format=audio_format, width="stretch", autoplay=False)
        st.caption(f"共 {len(scoring.tokenize(target))} 个词，可以先听两遍。")

    typed = st.text_area(
        "写下你听到的句子",
        height=90,
        key=f"dict_input_{abs(hash(target)) % 10000}",
        placeholder="不认识的词可以用 ? 占位",
    )

    if st.button("对答案", icon=":material/fact_check:", type="primary", key="dict_check"):
        result = scoring.dictation_diff(target, typed)
        st.session_state["dict_result"] = result

    result = st.session_state.get("dict_result")
    if result:
        with st.container(border=True):
            st.markdown(f"**正确率 {result['accuracy']:.0f}%**（{result['correct']} / {result['total']} 个词）")
            st.markdown(ui.diff_words(result["marks"]))
            ui.word_legend()
            st.markdown(f"**原句：** {target}")
            ui.speak_buttons(target, key_prefix="dict_reveal")

            if st.button("让 AI 说说为什么听错", icon=":material/auto_awesome:", key="dict_ai"):
                try:
                    with st.spinner("正在分析……"):
                        feedback = coach.dictation_feedback(target, typed, level)
                except llm.LLMError as exc:
                    ui.llm_error_block(exc)
                else:
                    st.session_state["dict_feedback"] = feedback
            if st.session_state.get("dict_feedback"):
                st.info(st.session_state["dict_feedback"], icon=":material/lightbulb:")

# --------------------------------------------------------------------------- #
# 导入文章
# --------------------------------------------------------------------------- #
with tab_import:
    st.caption("把你在网上看到的短文、新闻、台词粘进来，就能逐句精读和听写。")
    with st.form("import_passage", border=True):
        title = st.text_input("标题", value="我的文章", key="import_title")
        body = st.text_area(
            "正文（空行分段）",
            height=220,
            key="import_body",
            placeholder="Paste your English text here.\n\nUse a blank line between paragraphs.",
        )
        submitted = st.form_submit_button("导入", icon=":material/upload:", type="primary")

    if submitted:
        text = (body or "").strip()
        if len(text) < 20:
            st.warning("内容太短了，至少粘一段完整的文字。")
        else:
            blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
            if len(blocks) <= 1:
                blocks = [line.strip() for line in text.splitlines() if line.strip()]
            st.session_state["custom_passage"] = {
                "id": "custom",
                "title": (title or "我的文章").strip(),
                "title_cn": "自定义",
                "level": level,
                "tag": "导入",
                "paragraphs": blocks,
            }
            st.session_state["explain_cache"] = {}
            ui.flash("导入成功，回到「逐句精读」开始读吧")
            st.rerun()