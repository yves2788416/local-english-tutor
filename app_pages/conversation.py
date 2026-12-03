"""情景对话：AI 扮演角色陪你聊，每轮只纠一个最重要的错误。"""

from __future__ import annotations

import streamlit as st

from core import coach, config, db, llm, prompts, tts, ui

settings = config.load_settings()
level = settings.get("level", "A1")


def _new_session(scene_id: str) -> dict:
    """只准备开场白，不写数据库——用户真的开口了才创建这条对话记录。"""
    scene = prompts.SCENE_MAP[scene_id]
    intro = prompts.conversation_intro(scene, level, settings.get("show_cn", True))
    history = [
        {
            "role": "assistant",
            "content_en": intro["reply"],
            "content_cn": intro.get("reply_cn", ""),
            "extra": {"hint_cn": intro.get("hint_cn", "")},
        }
    ]
    return {
        "scene_id": scene_id,
        "conversation_id": None,
        "history": history,
        "summary": None,
        "autoplayed": set(),
    }


# --------------------------------------------------------------------------- #
# 控制条
# --------------------------------------------------------------------------- #
st.title("情景对话", icon=":material/forum:")
st.caption("选一个场景，像真的一样聊。说错没关系，我会挑最重要的一处帮你改。")

with st.container(border=True):
    scene_labels = [f"{scene['name']}" for scene in prompts.SCENES]
    scene_index = 0
    current = st.session_state.get("conv", {}).get("scene_id")
    if current:
        for index, scene in enumerate(prompts.SCENES):
            if scene["id"] == current:
                scene_index = index
                break

    picked = st.pills(
        "场景",
        scene_labels,
        default=scene_labels[scene_index],
        key="conv_scene_pick",
        label_visibility="collapsed",
    )
    scene_id = prompts.SCENES[scene_labels.index(picked or scene_labels[scene_index])]["id"]

    with st.container(horizontal=True, vertical_alignment="bottom"):
        level_labels = {key: info["label"] for key, info in config.LEVELS.items()}
        new_level = st.segmented_control(
            "难度",
            options=list(config.LEVELS.keys()),
            default=level,
            format_func=lambda key: level_labels[key],
            key="conv_level_pick",
        )
        show_cn = st.toggle("中文提示", value=settings.get("show_cn", True), key="conv_show_cn")
        restart = st.button("换个场景重开", icon=":material/refresh:", key="conv_restart")

    if new_level and new_level != level:
        config.update_settings(level=new_level)
        level = new_level
        st.session_state.pop("conv", None)
        st.rerun()
    if show_cn != settings.get("show_cn", True):
        config.update_settings(show_cn=show_cn)

session = st.session_state.get("conv")
if session is None or restart or session.get("scene_id") != scene_id:
    session = _new_session(scene_id)
    st.session_state["conv"] = session

scene = prompts.SCENE_MAP[session["scene_id"]]

info_left, info_right = st.columns([2, 1])
with info_left:
    st.caption(f"{scene['icon']} **{scene['name']}** · {prompts.SCENE_DESC.get(scene['id'], '')}")
with info_right:
    turns = len([item for item in session["history"] if item["role"] == "user"])
    st.caption(f"已进行 {turns} 轮 · 句型：{' / '.join(scene['phrases'][:2])}")

if turns == 0:
    st.caption(
        ":material/info: 第一次回复可能要等 20-30 秒（模型正在加载进显存），"
        "之后每句大约 1-3 秒。"
    )

# --------------------------------------------------------------------------- #
# 对话历史
# --------------------------------------------------------------------------- #
def render_assistant(message: dict, index: int, is_latest: bool) -> None:
    with st.chat_message("assistant", avatar=":material/support_agent:"):
        st.markdown(f"**{message['content_en']}**")

        play_key = f"autoplay_{index}"
        autoplay = bool(
            is_latest and settings.get("autoplay", True) and play_key not in session["autoplayed"]
        )
        audio, audio_format = tts.synthesize(
            message["content_en"], rate=settings.get("rate", "-12%")
        )
        if audio:
            player_col, _ = st.columns([1.15, 1])
            with player_col:
                st.audio(audio, format=audio_format, autoplay=autoplay, width="stretch")
            if autoplay:
                session["autoplayed"].add(play_key)

        extra = message.get("extra") or {}
        correction = extra.get("correction") or {}
        replied_to_user = index > 0 and session["history"][index - 1]["role"] == "user"

        if correction.get("has_issue"):
            category = correction.get("category", "naturalness")
            headline = (
                ":material/edit_note: 这句话的语法可以更准确"
                if category in {"grammar", "word_choice"}
                else ":material/edit_note: 这么说也对，不过可以更地道"
            )
            with st.container(border=True):
                st.markdown(f"**{headline}**")
                original = correction.get("original", "")
                better = correction.get("better", "")
                if original and better and original.strip().lower() != better.strip().lower():
                    st.markdown(f"~~{original}~~")
                if better:
                    st.markdown(f":green[{better}]")
                if correction.get("explanation"):
                    st.caption(correction["explanation"])
        elif replied_to_user and is_latest:
            st.caption(":green-badge[这么说没问题]")

        if message.get("content_cn"):
            with st.expander("中文翻译", icon=":material/translate:"):
                st.write(message["content_cn"])

        new_words = extra.get("new_words") or []
        if new_words:
            with st.container(horizontal=True, vertical_alignment="center"):
                for item in new_words:
                    st.badge(f"{item['word']} · {item['meaning_cn']}", color="blue")
                if st.button(
                    "加入生词本",
                    icon=":material/add:",
                    key=f"add_words_{index}",
                    type="tertiary",
                ):
                    added = 0
                    for item in new_words:
                        if db.find_word(item["word"]) is None:
                            db.add_word(item["word"], meaning=item["meaning_cn"], source="conversation")
                            added += 1
                    if added:
                        db.bump_daily(new_words=added)
                        ui.flash(f"已加入 {added} 个生词")
                    else:
                        ui.flash("这些词已经在词库里了")

        hint = extra.get("hint_cn")
        if hint and is_latest and show_cn:
            st.caption(f":material/lightbulb: {hint}")


for position, message in enumerate(session["history"]):
    if message["role"] == "user":
        with st.chat_message("user"):
            st.markdown(message["content_en"])
            if message.get("content_cn"):
                st.caption(message["content_cn"])
    else:
        render_assistant(message, position, is_latest=position == len(session["history"]) - 1)

# --------------------------------------------------------------------------- #
# 复盘
# --------------------------------------------------------------------------- #
if session["summary"]:
    summary = session["summary"]
    with st.container(border=True):
        st.subheader("本次复盘", icon=":material/assignment_turned_in:", divider="gray")
        cols = st.columns(3)
        cols[0].metric("综合评分", f"{summary['score']} 分", border=True)
        cols[1].metric("对话轮次", f"{len([m for m in session['history'] if m['role'] == 'user'])} 轮", border=True)
        cols[2].metric("新学表达", f"{len(summary['next_steps'])} 条建议", border=True)

        if summary["good_points"]:
            st.markdown("**:material/thumb_up: 做得好的地方**")
            for item in summary["good_points"]:
                st.markdown(f"- {item}")
        if summary["issues"]:
            st.markdown("**:material/build: 下次这样改**")
            for item in summary["issues"]:
                st.markdown(f"- ~~{item['original']}~~ → :green[{item['better']}]　{item['why']}")
        if summary["next_steps"]:
            st.markdown("**:material/route: 下次练习**")
            for item in summary["next_steps"]:
                st.markdown(f"- {item}")
        if summary["encouragement"]:
            st.success(summary["encouragement"], icon=":material/favorite:")

        if st.button("再来一轮", icon=":material/restart_alt:", type="primary"):
            st.session_state.pop("conv", None)
            st.rerun()
else:
    footer_left, footer_right = st.columns([1, 1])
    with footer_left:
        if st.button(
            "结束对话并复盘",
            icon=":material/flag:",
            disabled=len([m for m in session["history"] if m["role"] == "user"]) == 0,
        ):
            transcript = session["history"]
            with st.status("正在整理这次对话…", expanded=False) as status:
                try:
                    summary = coach.conversation_summary(scene, level, transcript)
                except llm.LLMError as exc:
                    status.update(label="复盘失败", state="error")
                    ui.llm_error_block(exc)
                else:
                    status.update(label="复盘完成", state="complete", expanded=False)
                    session["summary"] = summary
                    db.finish_conversation(session["conversation_id"], summary)
                    st.rerun()
    with footer_right:
        if st.button("清空重来", icon=":material/delete_sweep:"):
            st.session_state.pop("conv", None)
            st.rerun()

# --------------------------------------------------------------------------- #
# 输入
# --------------------------------------------------------------------------- #
audio_error = st.session_state.get("conv_audio_error")
if audio_error:
    with st.container(border=True):
        st.error(audio_error, icon=":material/mic_off:")
        st.caption(
            "靠近麦克风、正常音量把整句说完再停。也可以在「设置 → 语音识别」里换个识别模型。"
        )
        if st.button("知道了", key="conv_audio_error_ok"):
            st.session_state["conv_audio_error"] = None
            st.rerun()


def _send_turn(user_text: str, audio_bytes: bytes | None = None) -> None:
    """把一句话作为一轮对话处理：存库、显示、请求回复、渲染。"""
    st.session_state["conv_audio_error"] = None
    user_message = {
        "role": "user",
        "content_en": user_text,
        "content_cn": "",
        "extra": {"from_audio": bool(audio_bytes)},
    }

    # 第一次真的开口，才把这条对话记录进数据库
    if session["conversation_id"] is None:
        session["conversation_id"] = db.create_conversation(
            scene["name"], level, kind="conversation"
        )
        db.bump_daily(conversations=1)
        db.add_message(
            session["conversation_id"],
            "assistant",
            session["history"][0]["content_en"],
            session["history"][0].get("content_cn", ""),
        )

    session["history"].append(user_message)
    db.add_message(session["conversation_id"], "user", user_text)

    with st.chat_message("user"):
        st.markdown(user_text)
        if audio_bytes:
            st.audio(audio_bytes, width="stretch")

    turn = None
    try:
        with st.spinner("Ellie 正在回复…"):
            turn = coach.conversation_turn(
                scene,
                level,
                session["history"][:-1],
                user_text,
                show_cn=show_cn,
            )
    except llm.LLMError as exc:
        ui.llm_error_block(exc)

    if turn:
        assistant_message = {
            "role": "assistant",
            "content_en": turn["reply"],
            "content_cn": turn["reply_cn"],
            "extra": {
                "correction": turn["correction"],
                "new_words": turn["new_words"],
                "hint_cn": turn["hint_cn"],
            },
        }
        session["history"].append(assistant_message)
        db.add_message(
            session["conversation_id"],
            "assistant",
            turn["reply"],
            turn["reply_cn"],
            extra=assistant_message["extra"],
        )
        render_assistant(assistant_message, len(session["history"]) - 1, is_latest=True)


# 麦克风用不了（比如通过局域网地址访问）时的备用入口：上传一段录音
if not session["summary"]:
    with st.expander("麦克风用不了？上传一段录音说一句", icon=":material/upload_file:"):
        st.caption("用手机或电脑录好一段英文，传上来就当你说了这一句。")
        upload_audio, upload_source, upload_suffix = ui.audio_capture(
            "conv_upload", default="上传音频文件"
        )
        if st.button(
            "识别并发送",
            icon=":material/send:",
            key="conv_upload_send",
            disabled=upload_audio is None,
        ):
            if upload_audio:
                with st.spinner("正在识别…"):
                    result, error = ui.transcribe(upload_audio, suffix=upload_suffix)
                if error or result is None:
                    st.session_state["conv_audio_error"] = error or "识别失败，请换一个文件试试。"
                    st.rerun()
                else:
                    _send_turn(result["text"], upload_audio)

prompt = st.chat_input(
    "用英语说一句，或点麦克风录音",
    accept_audio=True,
    audio_sample_rate=16000,
    key="conv_chat_input",
    disabled=bool(session["summary"]),
)

if prompt:
    user_text = (prompt.text or "").strip()
    audio_bytes = None
    if getattr(prompt, "audio", None):
        audio_bytes = prompt.audio.getvalue()

    if audio_bytes and not user_text:
        with st.spinner("正在听你说的英语…"):
            result, error = ui.transcribe(audio_bytes)
        if result:
            user_text = result["text"]
            st.session_state["conv_audio_error"] = None
        else:
            # 失败原因要留在页面上，否则用户只会看到「什么都没发生」
            st.session_state["conv_audio_error"] = error
            st.rerun()

    if user_text:
        _send_turn(user_text, audio_bytes)
    elif not audio_bytes:
        st.caption("没有收到内容，再说一次或者直接打字吧。")
