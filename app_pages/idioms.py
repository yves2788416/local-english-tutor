"""地道口语：教科书说法 → 母语者说法、功能句型、连读弱读、影子跟读。

这是「说得地道」最直接的训练区：每一条都告诉你母语者到底怎么说、为什么这么说。
"""

from __future__ import annotations

import hashlib

import streamlit as st

from core import coach, config, content, db, scoring, seed, tts, ui

settings = config.load_settings()
level = settings.get("level", "A1")
data = content.idioms()

replacements = data.get("replacements", [])
functions = data.get("functions", [])
reductions = data.get("reductions", [])
shadowing = data.get("shadowing", [])

st.title("地道口语", icon=":material/tips_and_updates:")
st.caption(
    "课本教的句子没错，但母语者不这么说。这里一条条换过来："
    f"共 {len(replacements)} 条表达升级、{len(functions)} 组功能句型、"
    f"{len(reductions)} 条连读弱读。"
)

tab_replace, tab_function, tab_reduce, tab_shadow = st.tabs(
    ["表达升级", "功能句型", "连读弱读", "影子跟读"]
)


def _add_phrase(text: str, meaning: str, note: str = "", source: str = "idiom") -> bool:
    if db.find_word(text):
        return False
    db.add_word(
        text,
        meaning=meaning,
        example=note,
        source=source,
        tags="口语",
    )
    return True


# --------------------------------------------------------------------------- #
# 表达升级
# --------------------------------------------------------------------------- #
with tab_replace:
    scenes = ["全部"] + sorted({item.get("scene", "其他") for item in replacements})
    with st.container(horizontal=True, vertical_alignment="bottom"):
        scene = st.selectbox("场景", scenes, key="idiom_scene")
        only_new = st.toggle("只看没学过的", value=True, key="idiom_only_new")

    pool = replacements if scene == "全部" else [x for x in replacements if x.get("scene") == scene]
    if only_new:
        pool = [x for x in pool if not db.find_word(x["natural"])]

    page_size = 12
    total_items = len(pool)
    pages = max(1, (total_items + page_size - 1) // page_size)
    signature = (scene, only_new, total_items)
    if st.session_state.get("idiom_sig") != signature:
        st.session_state["idiom_sig"] = signature
        st.session_state["idiom_page"] = 0
    page_no = min(st.session_state.get("idiom_page", 0), pages - 1)

    with st.container(horizontal=True, vertical_alignment="center"):
        st.caption(f"共 {total_items} 条 · 第 {page_no + 1} / {pages} 页")
        if st.button("上一页", icon=":material/chevron_left:", disabled=page_no <= 0, key="idiom_prev"):
            st.session_state["idiom_page"] = page_no - 1
            st.rerun()
        if st.button("下一页", icon=":material/chevron_right:", disabled=page_no >= pages - 1, key="idiom_next"):
            st.session_state["idiom_page"] = page_no + 1
            st.rerun()

    if not pool:
        st.success("这个场景的表达都收进生词本了。", icon=":material/emoji_events:")

    start = page_no * page_size
    for item in pool[start : start + page_size]:
        with st.container(border=True):
            left, right = st.columns([1.35, 1])
            with left:
                st.caption("课本里你可能这么说")
                st.markdown(f":gray[~~{item['textbook']}~~]")
                st.markdown(f"### {item['natural']}")
                st.caption(item["cn"])
                if item.get("note"):
                    st.markdown(f":material/lightbulb: {item['note']}")
            with right:
                ui.speak_buttons(item["natural"], key_prefix=f"idiom_{item['id']}")
                with st.container(horizontal=True):
                    if st.button(
                        "收进生词本",
                        icon=":material/playlist_add:",
                        key=f"idiom_add_{item['id']}",
                    ):
                        if _add_phrase(item["natural"], item["cn"], item.get("note", "")):
                            db.bump_daily(new_words=1)
                            ui.flash("已加入，之后会出现在复习里")
                        else:
                            ui.flash("已经在生词本里了")
                        st.rerun()
                    st.markdown(f":{item.get('level', 'A2') == 'A1' and 'green' or 'blue'}-badge[{item.get('level', 'A2')}]")

# --------------------------------------------------------------------------- #
# 功能句型
# --------------------------------------------------------------------------- #
with tab_function:
    st.caption("按「你想干什么」来组织：想请人重复、想委婉拒绝、想接话……每组都能直接背下来用。")
    names = [item["name"] for item in functions]
    picked = st.selectbox("选择功能", names, key="func_pick")
    group = next(item for item in functions if item["name"] == picked)
    st.caption(group.get("cn", ""))

    for index, entry in enumerate(group.get("items", [])):
        with st.container(border=True):
            st.markdown(f"**{entry['en']}**")
            st.caption(entry["cn"])
            if entry.get("usage"):
                st.markdown(f":gray[{entry['usage']}]")
            with st.container(horizontal=True, vertical_alignment="center"):
                if st.button(
                    "播放",
                    icon=":material/volume_up:",
                    key=f"func_play_{group['id']}_{index}",
                ):
                    st.session_state[f"func_audio_{group['id']}_{index}"] = entry["en"]
                if st.button(
                    "收进生词本",
                    icon=":material/playlist_add:",
                    key=f"func_add_{group['id']}_{index}",
                    type="tertiary",
                ):
                    if _add_phrase(entry["en"], entry["cn"], entry.get("usage", "")):
                        db.bump_daily(new_words=1)
                        ui.flash("已加入生词本")
                    else:
                        ui.flash("已经在生词本里了")
                    st.rerun()
            if st.session_state.get(f"func_audio_{group['id']}_{index}"):
                ui.speak(entry["en"])

# --------------------------------------------------------------------------- #
# 连读弱读
# --------------------------------------------------------------------------- #
with tab_reduce:
    st.caption(
        "听力听不懂，往往不是单词不认识，而是母语者把它读成另一个音了。"
        "下面每一条都给你一个真实例句，点开听。"
    )
    if not reductions:
        st.info("还没有连读弱读数据。", icon=":material/info:")

    for index, item in enumerate(reductions):
        with st.container(border=True):
            head_left, head_right = st.columns([1.4, 1])
            with head_left:
                st.markdown(f"**{item['written']}** → :green[{item['spoken']}]")
                st.caption(item.get("note", ""))
                st.markdown(f"> {item['example']}")
            with head_right:
                ui.speak_buttons(item["example"], key_prefix=f"reduce_{index}")

# --------------------------------------------------------------------------- #
# 影子跟读
# --------------------------------------------------------------------------- #
with tab_shadow:
    st.caption(
        "影子跟读 = 听一句、马上跟着说一遍，尽量和原句一样快。"
        "这是练语速和连读最有效的办法，不用听懂每个词。"
    )
    if not shadowing:
        st.info("还没有影子跟读句。", icon=":material/info:")

    if "shadow_index" not in st.session_state:
        st.session_state["shadow_index"] = 0

    index = st.session_state["shadow_index"] % max(1, len(shadowing))
    target = shadowing[index]

    with st.container(horizontal=True, vertical_alignment="bottom"):
        if st.button("换一句", icon=":material/casino:", key="shadow_next"):
            st.session_state["shadow_index"] = index + 1
            st.session_state.pop("shadow_result", None)
            st.session_state.pop("shadow_hash", None)
            st.rerun()
        st.caption(f"第 {index + 1} / {len(shadowing)} 句")

    with st.container(border=True):
        st.markdown(f"### {target['text']}")
        st.caption(target["cn"])
        st.markdown(f":material/tips_and_updates: {target.get('tip', '')}")
        col_normal, col_slow = st.columns(2)
        with col_normal:
            if st.button("正常语速", icon=":material/speed:", key="shadow_normal", width="stretch"):
                st.session_state["shadow_play"] = "normal"
        with col_slow:
            if st.button("慢速", icon=":material/slow_motion_video:", key="shadow_slow", width="stretch"):
                st.session_state["shadow_play"] = "slow"

        mode = st.session_state.get("shadow_play")
        target_duration = None
        if mode:
            rate = "+0%" if mode == "normal" else "-30%"
            audio, audio_format = tts.synthesize(target["text"], rate=rate)
            if audio:
                st.audio(audio, format=audio_format, width="stretch")
                target_duration = tts.audio_duration(audio, audio_format)

    record_col, result_col = st.columns([1, 1.15])

    with record_col:
        with st.container(border=True):
            st.markdown("**:material/mic: 跟着说一遍**")
            st.caption("听两遍，然后点麦克风，尽量同速说出来。")
            audio_in, audio_source, audio_suffix = ui.audio_capture("shadow")
            if audio_in:
                digest = hashlib.md5(audio_in).hexdigest()
                if digest != st.session_state.get("shadow_hash"):
                    with st.spinner("正在识别跟读…"):
                        result, error = ui.transcribe(audio_in, suffix=audio_suffix)
                    st.session_state["shadow_hash"] = digest
                    if error:
                        st.error(error, icon=":material/mic_off:")
                    if result:
                        analysis = scoring.analyze(
                            target["text"],
                            result["text"],
                            result["duration"],
                            level=level,
                            wpm_range=config.level_info(level)["wpm_range"],
                            word_times=result["words"],
                        )
                        analysis["heard"] = result["text"]
                        st.session_state["shadow_result"] = analysis
                        db.record_pron(
                            target["text"],
                            result["text"],
                            analysis["score"],
                            int(analysis["stats"]["accuracy"]),
                            int(analysis["stats"]["fluency"]),
                            analysis["stats"]["wpm"],
                            analysis["stats"],
                        )

    with result_col:
        result = st.session_state.get("shadow_result")
        if not result:
            with st.container(border=True):
                st.markdown("**:material/insights: 跟读结果**")
                st.caption("先听正常语速，再录一遍，这里会显示你和原句的差距。")
        else:
            with st.container(border=True):
                cols = st.columns(2)
                cols[0].metric("准确度", f"{result['stats']['accuracy']:.0f}%")
                cols[1].metric("语速", f"{result['stats']['wpm']:.0f} 词/分")
                st.markdown(ui.colored_words(result["words"]))
                ui.word_legend()

                word_count = len(scoring.tokenize(target["text"]))
                if target_duration:
                    target_wpm = word_count / target_duration * 60
                    st.caption(
                        f"原句约 {target_wpm:.0f} 词/分，你 {result['stats']['wpm']:.0f} 词/分。"
                        + (" 跟上节奏了！" if result["stats"]["wpm"] >= target_wpm * 0.85 else " 再快一点，别一个词一个词念。")
                    )
                st.info(result["comment"], icon=":material/psychology_alt:")