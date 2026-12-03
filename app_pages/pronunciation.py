"""发音纠音：读一句，系统逐词标出对错，并告诉你怎么改口型。"""

from __future__ import annotations

import hashlib
import random

import streamlit as st

from core import coach, config, db, llm, scoring, seed, ui

settings = config.load_settings()
level = settings.get("level", "A1")
level_info = config.level_info(level)


def _set_target(text: str, cn: str = "", focus: str = "") -> None:
    """换目标句：把上一次的结果、录音、错误全部清掉。"""
    st.session_state["pron_target"] = {"text": text, "cn": cn, "focus": focus}
    st.session_state["pron_result"] = None
    st.session_state["pron_scored"] = None
    st.session_state["pron_last_audio"] = None
    st.session_state["pron_error"] = None
    st.session_state["pron_advice"] = None


def _clear_take() -> None:
    """开一次新的录音（换一个新的录音控件，避免旧音频被重复评分）。"""
    st.session_state["pron_take"] = int(st.session_state.get("pron_take", 0)) + 1
    st.session_state["pron_result"] = None
    st.session_state["pron_scored"] = None
    st.session_state["pron_last_audio"] = None
    st.session_state["pron_error"] = None
    st.session_state["pron_advice"] = None


if "pron_target" not in st.session_state:
    _set_target(
        seed.PRON_SENTENCES[0]["text"],
        seed.PRON_SENTENCES[0]["cn"],
        seed.PRON_SENTENCES[0]["focus"],
    )

st.title("发音纠音", icon=":material/record_voice_over:")
st.caption(
    "读一句话，我会逐词标出读对、读错、漏读的地方，再告诉你怎么改口型。"
    "录音只在本机处理，不会上传。"
)

tab_read, tab_pairs = st.tabs(["跟读句子", "最小对立对"])

with tab_read:
    with st.container(border=True):
        top_left, top_right = st.columns([1, 1])
        with top_left:
            mode = st.segmented_control(
                "练习方式",
                ["精选句子", "自定义句子"],
                default="精选句子",
                key="pron_mode",
            )
        with top_right:
            level_choice = st.segmented_control(
                "难度",
                ["全部", "A1", "A2", "B1"],
                default="全部",
                key="pron_level",
            )

        if mode == "自定义句子":
            custom = st.text_area(
                "输入你想练的句子",
                value=st.session_state["pron_target"]["text"],
                height=90,
                key="pron_custom_text",
            )
            if custom.strip() and custom.strip() != st.session_state["pron_target"]["text"]:
                _set_target(custom.strip(), "", "自定义")
        else:
            focus_options = ["全部"] + list(seed.sentences_by_focus().keys())
            focus = st.selectbox("音素重点", focus_options, key="pron_focus")
            pool = [
                item
                for item in seed.PRON_SENTENCES
                if focus == "全部" or item.get("focus") == focus
            ]
            if level_choice and level_choice != "全部":
                narrowed = [item for item in pool if item.get("level") == level_choice]
                pool = narrowed or pool
            pool = pool or seed.PRON_SENTENCES
            options = [f"{item['text']}" for item in pool]
            current_text = st.session_state["pron_target"]["text"]
            default_index = options.index(current_text) if current_text in options else 0
            picked = st.selectbox(
                "选择句子",
                options,
                index=default_index,
                key="pron_sentence_pick",
                format_func=lambda text: text,
            )
            chosen = next((item for item in pool if item["text"] == picked), pool[0])
            if chosen["text"] != st.session_state["pron_target"]["text"]:
                _set_target(chosen["text"], chosen["cn"], chosen["focus"])

            if st.button("随机换一句", icon=":material/casino:", key="pron_random"):
                other = random.choice([item for item in pool if item["text"] != chosen["text"]] or pool)
                _set_target(other["text"], other["cn"], other["focus"])
                st.rerun()

    target = st.session_state["pron_target"]

    # ---------------- 目标句卡片 ---------------- #
    left, right = st.columns([1.15, 1])

    with left:
        with st.container(border=True):
            st.caption(f"目标句 · {target['focus'] or '自定义'}")
            st.markdown(f"### {target['text']}")
            if target["cn"]:
                st.caption(target["cn"])
            ui.speak_buttons(target["text"], key_prefix="pron_target")
            st.caption(
                f"最佳记录：{db.pron_best(target['text']) or '—'} 分"
                if db.pron_best(target["text"])
                else "还没有练过这句"
            )

        with st.container(border=True):
            st.markdown("**:material/mic: 录音跟读**")
            st.caption("点麦克风开始，读完再点一次停止。读慢一点没关系。")

            # 录音控件的 key 跟着「目标句 + 第几次录音」走，
            # 这样换句子或重录时不会把上一次的旧音频拿来重复评分。
            target_key = hashlib.md5(target["text"].encode("utf-8")).hexdigest()[:8]
            take = int(st.session_state.get("pron_take", 0))
            audio, source, suffix = ui.audio_capture(f"pron_{target_key}_{take}")

            scored = st.session_state.get("pron_scored") or {}
            if audio:
                digest = hashlib.md5(audio).hexdigest()
                already_scored = (
                    scored.get("digest") == digest and scored.get("target") == target["text"]
                )
                if not already_scored:
                    with st.spinner("正在识别你的发音…"):
                        result, error = ui.transcribe(
                            audio, size=settings.get("asr_model"), suffix=suffix
                        )
                    if error or result is None:
                        st.session_state["pron_error"] = error or "识别失败，请重试。"
                        st.session_state["pron_result"] = None
                        st.session_state["pron_scored"] = None
                    else:
                        analysis = scoring.analyze(
                            target["text"],
                            result["text"],
                            result["duration"],
                            level=level,
                            wpm_range=level_info["wpm_range"],
                            word_times=result["words"],
                        )
                        analysis["heard"] = result["text"]
                        st.session_state["pron_result"] = analysis
                        st.session_state["pron_last_audio"] = audio
                        st.session_state["pron_error"] = None
                        st.session_state["pron_scored"] = {
                            "digest": digest,
                            "target": target["text"],
                        }
                        db.record_pron(
                            target["text"],
                            result["text"],
                            analysis["score"],
                            int(analysis["stats"]["accuracy"]),
                            int(analysis["stats"]["fluency"]),
                            analysis["stats"]["wpm"],
                            analysis["stats"],
                        )

            error = st.session_state.get("pron_error")
            if error:
                st.error(error, icon=":material/mic_off:")
                st.caption(
                    "小提示：离麦克风 20 厘米左右，正常音量，一句读完再点停止。"
                    "也可以在「设置 → 语音识别」里把模型换成 base（更快）或 medium（更准）。"
                )
                if st.button("重录一次", icon=":material/replay:", key="pron_retry"):
                    _clear_take()
                    st.rerun()

            if st.session_state.get("pron_last_audio"):
                st.caption("刚才的录音（可以听听自己读成了什么样）")
                st.audio(st.session_state["pron_last_audio"], format="audio/wav", width="stretch")

    with right:
        result = st.session_state.get("pron_result")
        if not result:
            with st.container(border=True):
                st.markdown("**:material/insights: 评分会显示在这里**")
                st.caption("① 先点「播放」听一遍　② 录音跟读　③ 看逐词反馈")
                st.caption("小提示：先在下面「最小对立对」里练两个容易混的音，再回来读整句，效果更好。")
        else:
            with st.container(border=True):
                stats = result["stats"]
                st.markdown(f"**本次得分** {ui.score_badge(result['score'])}")
                score_col, acc_col, flu_col = st.columns(3)
                score_col.metric("总分", result["score"])
                acc_col.metric("准确度", f"{stats['accuracy']:.0f}%")
                flu_col.metric("流利度", f"{stats['fluency']:.0f}%")

                # 上传音频时尤其需要看到「系统到底听成了什么」，
                # 否则传错文件会以为是自己读错了。
                heard = (result.get("heard") or "").strip()
                st.markdown(
                    f":gray[我听到的是：] {heard}" if heard else ":gray[我听到的是：（空白）]"
                )
                if stats["accuracy"] < 0.4 and heard:
                    st.caption(
                        ":orange[识别结果和目标句差得比较远。]"
                        "可能是传错了文件，或者选的不是同一句——先确认右边这句和你读的是不是同一句。"
                    )

                st.markdown("**逐词对照**")
                st.markdown(ui.colored_words(result["words"]))
                ui.word_legend()

                notes = ui.pronunciation_notes(result["words"])
                if notes:
                    for note in notes[:4]:
                        st.caption(f"— {note}")

                st.caption(
                    f"读对 {stats['ok']} / {stats['total']} 个词 · "
                    f"语速 {stats['wpm']:.0f} 词/分 · 停顿 {stats['pauses']} 次 · "
                    f"用时 {result['duration']:.1f} 秒"
                )
                if result.get("comment"):
                    st.info(result["comment"], icon=":material/psychology_alt:")

                with st.expander("这个分数是怎么算的", icon=":material/help:"):
                    st.caption(
                        "依据是语音识别出来的文字：识别到的词和原句逐词比对，"
                        "再用词库音标判断两个词听起来有多近。"
                    )
                    st.caption(
                        ":orange[它能稳定抓住]：读成了别的词（ship 读成 sheep）、漏读、语速太快或太慢、停顿太多。"
                    )
                    st.caption(
                        ":gray[它抓不到的]：识别模型会自动把含糊的发音「纠正」成正确的词，"
                        "所以极细微的口音差别可能被放过。想练细节，用下面的「最小对立对」逐个音对比。"
                    )

            with st.container(border=True):
                st.markdown("**:material/hearing: 发音建议**")
                for tip in result["tips"]:
                    headline = f"**{tip['issue']}**" + (f"（{tip['word']}）" if tip["word"] else "")
                    st.markdown(headline)
                    st.caption(tip["tip"])

                problems_key = "|".join(
                    f"{item['word']}:{item['status']}"
                    for item in result["words"]
                    if item["status"] in {"wrong", "missed"}
                )
                if st.button("让 AI 详细点评口型", icon=":material/auto_awesome:", key="pron_coach_btn"):
                    with st.status("正在分析你的发音…", expanded=False) as status:
                        try:
                            advice = coach.pron_coach(
                                result["target"],
                                result["heard"],
                                result["score"],
                                problems_key,
                                level,
                            )
                        except llm.LLMError as exc:
                            status.update(label="点评失败", state="error")
                            ui.llm_error_block(exc)
                        else:
                            status.update(label="点评完成", state="complete", expanded=False)
                            st.session_state["pron_advice"] = advice

                advice = st.session_state.get("pron_advice")
                if advice:
                    if advice["summary_cn"]:
                        st.write(advice["summary_cn"])
                    for fix in advice["fixes"]:
                        st.markdown(f"- **{fix['word']}**：{fix['tip_cn']}")
                    drill = advice["drill"]
                    if drill["sentence"]:
                        st.caption(f"练习句：{drill['sentence']}（{drill['focus_cn']}）")
                        ui.speak_buttons(drill["sentence"], key_prefix="pron_drill")

            if result["problems"]:
                with st.container(horizontal=True, vertical_alignment="center"):
                    if st.button("把读错的词存进生词本", icon=":material/playlist_add:", key="pron_add"):
                        added = 0
                        for item in result["problems"]:
                            word = item["word"]
                            if word and db.find_word(word) is None:
                                db.add_word(word, source="pronunciation")
                                added += 1
                        if added:
                            db.bump_daily(new_words=added)
                            ui.flash(f"已加入 {added} 个生词")
                        else:
                            ui.flash("这些词已经在词库里了")
                    if st.button("记进错题本", icon=":material/report:", key="pron_log_err"):
                        logged = 0
                        for item in result["problems"]:
                            if not item["word"]:
                                continue
                            db.log_error(
                                item["heard"] or item["word"],
                                item["word"],
                                category="pronunciation",
                                why=f"在「{result['target']}」里读错了",
                                source="跟读",
                                scene=result.get("target", "")[:20],
                            )
                            logged += 1
                        ui.flash(f"记录了 {logged} 条发音问题" if logged else "没有需要记录的")
                    if st.button("再读一次", icon=":material/replay:", key="pron_again"):
                        _clear_take()
                        st.rerun()

with tab_pairs:
    st.caption("这两组词听起来像，但口型完全不同。挨个读一遍，注意区分。")
    for pair_index, pair in enumerate(seed.MINIMAL_PAIRS):
        key = pair.get("id") or f"{pair['a']}_{pair['b']}_{pair_index}"
        with st.container(border=True):
            col_a, col_b = st.columns(2)
            with col_a:
                st.markdown(f"**{pair['a']}**")
                ui.speak_buttons(pair["a"], key_prefix=f"pair_{key}_a")
            with col_b:
                st.markdown(f"**{pair['b']}**")
                ui.speak_buttons(pair["b"], key_prefix=f"pair_{key}_b")
            focus = pair.get("focus")
            if focus:
                st.caption(f":blue-badge[{focus}] {pair.get('tip', '')}")
            else:
                st.caption(pair.get("tip", ""))
            if pair.get("example_en"):
                st.markdown(f"> {pair['example_en']}")
                if pair.get("example_cn"):
                    st.caption(pair["example_cn"])
                ui.speak(pair["example_en"])
            if st.button(
                f"练这一组：{pair['a']} / {pair['b']}",
                key=f"pair_pick_{key}",
                icon=":material/arrow_forward:",
            ):
                _set_target(f"{pair['a']} {pair['b']}", f"{pair['a']} 和 {pair['b']}", "最小对立对")
                st.rerun()