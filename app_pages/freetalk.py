"""自由聊：不扮演角色，直接跟语伴聊天；也可以带着今天新学的词开口。"""

from __future__ import annotations

import time

import streamlit as st

from core import coach, config, db, prompts, scoring, ui

settings = config.load_settings()
level = settings.get("level", "A1")
show_cn = settings.get("show_cn", True)

st.title("自由聊", icon=":material/forum:")
st.caption(
    "不设定角色，像朋友一样聊天。可以选「用今天的词聊」，"
    "让语伴把今天新学的词自然地用起来，再引导你也说出来。"
)


def _start(mode: str, topic: dict, target: list[dict]) -> dict:
    return {
        "mode": mode,
        "topic": topic["name"],
        "topic_id": topic["id"],
        "target": target,
        "history": [
            {
                "role": "assistant",
                "content_en": topic["starter"],
                "content_cn": "",
                "extra": {},
            }
        ],
        "used": [],
        "turns": 0,
        "corrections": 0,
        "started": time.time(),
        "summary": None,
    }


STOP_WORDS = {
    "the", "a", "an", "of", "to", "and", "in", "is", "it", "that", "was", "for", "on",
    "are", "as", "with", "be", "this", "have", "from", "or", "one", "had", "by", "but",
    "not", "what", "all", "were", "we", "when", "your", "can", "there", "use", "each",
    "which", "she", "do", "how", "their", "if", "will", "up", "other", "about", "out",
    "many", "then", "them", "these", "so", "some", "her", "would", "him", "into", "has",
    "two", "more", "no", "way", "could", "my", "than", "first", "been", "who", "its",
    "now", "did", "get", "come", "may", "part", "also", "any", "very", "well", "such",
}


def _order_words(rows: list[dict]) -> list[dict]:
    """虚词排后面，实词排前面 —— 开口练习用得上的是后者。"""
    return sorted(
        rows, key=lambda row: (row.get("word", "").lower() in STOP_WORDS, -len(row.get("word", "")))
    )


# --------------------------------------------------------------------------- #
# 设置区：模式 + 话题 + 目标词
# --------------------------------------------------------------------------- #
with st.container(border=True):
    top_left, top_right = st.columns([1, 1.2])
    with top_left:
        mode = st.segmented_control(
            "模式", ["随便聊", "用今天的词聊"], default="随便聊", key="free_mode"
        ) or "随便聊"
    with top_right:
        topic_names = [item["name"] for item in prompts.FREE_TALK_TOPICS]
        topic_name = st.selectbox("聊什么", topic_names, key="free_topic_pick")
    topic = next(
        (item for item in prompts.FREE_TALK_TOPICS if item["name"] == topic_name),
        prompts.FREE_TALK_TOPICS[0],
    )

    target_words: list[dict] = []
    if mode == "用今天的词聊":
        today_words = _order_words(db.words_added_on() or db.words_reviewed_on())
        if not today_words:
            st.info(
                "今天还没有新词。先去「背单词 → 学新词」加几个，再回来用它们开口。",
                icon=":material/style:",
            )
        else:
            choices: dict[str, dict] = {}
            for row in today_words[:18]:
                meaning = (row.get("meaning") or "").split("；")[0].split(";")[0].strip()[:8]
                label = f"{row['word']} · {meaning}" if meaning else row["word"]
                choices[label] = row
            default = list(choices)[:6]
            picked = st.pills(
                "挑几个词来用",
                list(choices),
                selection_mode="multi",
                default=default,
                key="free_pick",
            )
            target_words = [choices[label] for label in (picked or default)]
            st.caption(
                f"选了 {len(target_words)} 个词。语伴会把它们用进对话里，你试着接住、也说一遍。"
            )
    st.caption(f"话题提示：{topic['hint']}")

# 换模式或换话题 = 新的一轮，历史清掉
current = st.session_state.get("free")
if (
    current is None
    or current["mode"] != mode
    or current["topic"] != topic["name"]
):
    current = _start(mode, topic, target_words)
    st.session_state["free"] = current
free = st.session_state["free"]

# 还没开口时，允许改选目标词；已经聊起来了就保持原样，免得进度归零
if mode == "用今天的词聊" and target_words and free["turns"] == 0:
    free["target"] = target_words

# --------------------------------------------------------------------------- #
# 进度：今天的词用上了几个
# --------------------------------------------------------------------------- #
if free["target"]:
    used = set(free["used"])
    total = len(free["target"])
    done = len([item for item in free["target"] if item["word"] in used])
    st.progress(
        done / total if total else 0.0,
        text=f"今天的词：已用上 {done} / {total} 个",
    )
    with st.container(horizontal=True):
        for item in free["target"]:
            mark = ":green[✓]" if item["word"] in used else ":gray[○]"
            meaning = (item.get("meaning") or "").split("；")[0][:10]
            st.markdown(
                f"{mark} **{item['word']}**" + (f"　:gray[{meaning}]" if meaning else ""),
                text_alignment="left",
            )

# --------------------------------------------------------------------------- #
# 对话记录
# --------------------------------------------------------------------------- #
for message in free["history"]:
    if message["role"] == "assistant":
        with st.chat_message("assistant", avatar=":material/support_agent:"):
            st.markdown(message["content_en"])
            if message.get("content_cn") and show_cn:
                st.caption(message["content_cn"])
            extra = message.get("extra") or {}
            correction = extra.get("correction")
            if correction:
                if correction.get("has_issue"):
                    st.markdown(f":orange[更地道的说法] **{correction.get('better', '')}**")
                    if correction.get("explanation"):
                        st.caption(correction["explanation"])
                else:
                    st.caption(":green[✓ 这句没问题]")
            hint = extra.get("hint")
            if hint:
                st.caption(f":gray[你可以说：] {hint}")
            for word in extra.get("new_words") or []:
                if st.button(
                    f"收进生词本 · {word['word']}",
                    key=f"free_word_{word['word']}_{message['content_en'][:8]}",
                    icon=":material/add:",
                ):
                    if db.add_word(word=word["word"], meaning=word.get("meaning_cn", "")):
                        ui.flash(f"已加入生词本：{word['word']}")
                    else:
                        ui.flash("这个词已经在生词本里了")
    else:
        with st.chat_message("user"):
            st.markdown(message["content_en"])

# --------------------------------------------------------------------------- #
# 复盘
# --------------------------------------------------------------------------- #
if free["summary"]:
    summary = free["summary"]
    with st.container(border=True):
        st.markdown("### 这一轮的小结")
        cols = st.columns(3)
        cols[0].metric("说了多少轮", f"{summary['turns']} 轮", border=True)
        cols[1].metric("被纠正的句子", f"{summary['corrections']} 句", border=True)
        cols[2].metric(
            "用上的今天的词",
            f"{summary['used']} / {summary['total']}" if summary["total"] else "—",
            border=True,
        )
        if summary["unused"]:
            st.markdown(
                ":orange[还没用上的词] "
                + "、".join(summary["unused"])
                + "　—— 下一轮试着主动把它们说进去。"
            )
        else:
            st.success("今天的词全用上了，很扎实。", icon=":material/emoji_events:")
        if st.button("再聊一轮", icon=":material/restart_alt:", key="free_again"):
            st.session_state["free"] = _start(mode, topic, target_words)
            st.rerun()

# --------------------------------------------------------------------------- #
# 输入
# --------------------------------------------------------------------------- #
if not free["summary"]:
    with st.container(horizontal=True):
        st.caption(f"第 {free['turns'] + 1} 轮 · {topic['name']}")
        if free["turns"] and st.button("结束并看小结", icon=":material/flag:", key="free_finish"):
            used = set(free["used"])
            free["summary"] = {
                "turns": free["turns"],
                "corrections": free["corrections"],
                "used": len([item for item in free["target"] if item["word"] in used]),
                "total": len(free["target"]),
                "unused": [item["word"] for item in free["target"] if item["word"] not in used],
            }
            st.rerun()

    with st.expander("麦克风用不了？上传一段录音说一句", icon=":material/upload_file:"):
        st.caption("用手机或电脑录好一段英文，传上来就当你说了这一句。")
        upload_audio, upload_source, upload_suffix = ui.audio_capture(
            "free_upload", default="上传音频文件"
        )
        if st.button(
            "识别并发送",
            icon=":material/send:",
            key="free_upload_send",
            disabled=upload_audio is None,
        ):
            if upload_audio:
                with st.spinner("正在识别…"):
                    result, error = ui.transcribe(upload_audio, suffix=upload_suffix)
                if error or result is None:
                    st.error(error or "识别失败，请换一个文件试试。", icon=":material/mic_off:")
                else:
                    st.session_state["free_text"] = result["text"]
                    st.session_state["free_audio"] = upload_audio
                    st.rerun()

    prompt = st.chat_input("用英语说一句，或点麦克风录音", accept_audio=True, key="free_chat_input")

    typed = st.session_state.pop("free_text", None)
    attached_audio = st.session_state.pop("free_audio", None)
    user_text = ""
    audio_bytes = None

    if prompt:
        user_text = (prompt.text or "").strip()
        if getattr(prompt, "audio", None):
            audio_bytes = prompt.audio.getvalue()
        if audio_bytes and not user_text:
            with st.spinner("正在听你说的英语…"):
                result, error = ui.transcribe(audio_bytes)
            if result:
                user_text = result["text"]
            else:
                st.session_state["free_audio_error"] = error
                st.rerun()
    elif typed:
        user_text = typed
        audio_bytes = attached_audio

    if st.session_state.get("free_audio_error"):
        st.error(st.session_state["free_audio_error"], icon=":material/mic_off:")
        if st.button("知道了", key="free_err_ok"):
            st.session_state["free_audio_error"] = None
            st.rerun()

    if user_text:
        free["history"].append(
            {"role": "user", "content_en": user_text, "content_cn": "", "extra": {}}
        )
        with st.spinner("语伴正在接话…"):
            try:
                turn = coach.free_talk_turn(
                    level,
                    topic,
                    free["history"][:-1],
                    user_text,
                    free["target"],
                    show_cn=show_cn,
                )
            except Exception as exc:  # noqa: BLE001
                free["history"].pop()
                st.error(f"这回没接上：{exc}", icon=":material/cloud_off:")
            else:
                free["history"].append(
                    {
                        "role": "assistant",
                        "content_en": turn["reply"],
                        "content_cn": turn["reply_cn"],
                        "extra": {
                            "correction": turn["correction"],
                            "hint": turn["hint_cn"],
                            "new_words": turn["new_words"],
                        },
                    }
                )
                free["turns"] += 1
                if turn["correction"]["has_issue"]:
                    free["corrections"] += 1
                for word in turn["used_words"]:
                    if word not in free["used"]:
                        free["used"].append(word)
                st.rerun()