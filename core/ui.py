"""界面通用组件：播放器、录音、逐词高亮、错误提示、计时。

这些函数都只在页面脚本里调用，不承载业务逻辑。
"""

from __future__ import annotations

import re
import time

import streamlit as st

from . import asr, db, tts
from .config import load_settings


# --------------------------------------------------------------------------- #
# 语音
# --------------------------------------------------------------------------- #
def speak(
    text: str,
    *,
    slow: bool = False,
    autoplay: bool = False,
    caption: str | None = None,
    key: str | None = None,
) -> None:
    """播放一句英文。失败时给一句温和的提示，而不是让页面报错。"""
    if not (text or "").strip():
        return
    settings = load_settings()
    rate = "-28%" if slow else settings.get("rate", "-12%")
    audio, audio_format = tts.synthesize(text, rate=rate)
    if not audio:
        st.caption(":orange[语音合成暂时不可用]（可能是网络问题），可以先看文字。")
        return
    st.audio(audio, format=audio_format, autoplay=autoplay, width="stretch")
    if caption:
        st.caption(caption)


def speak_buttons(text: str, *, key_prefix: str, show_caption: bool = False) -> None:
    """正常语速 + 慢速两个播放按钮，用于句子卡片。"""
    col_normal, col_slow = st.columns(2)
    with col_normal:
        if st.button("播放", icon=":material/volume_up:", key=f"{key_prefix}_normal", width="stretch"):
            st.session_state[f"{key_prefix}_audio"] = ("normal", text)
    with col_slow:
        if st.button("慢速", icon=":material/slow_motion_video:", key=f"{key_prefix}_slow", width="stretch"):
            st.session_state[f"{key_prefix}_audio"] = ("slow", text)

    payload = st.session_state.get(f"{key_prefix}_audio")
    if payload:
        mode, sentence = payload
        if sentence == text:
            settings = load_settings()
            rate = "-28%" if mode == "slow" else settings.get("rate", "-12%")
            audio, audio_format = tts.synthesize(sentence, rate=rate)
            if audio:
                st.audio(audio, format=audio_format, width="stretch")
            else:
                st.caption(":orange[语音合成暂时不可用]")


def record_audio(
    label: str = "录音",
    key: str | None = None,
    *,
    hide_label: bool = True,
) -> bytes | None:
    upload = st.audio_input(
        label,
        key=key,
        sample_rate=16000,
        label_visibility="collapsed" if hide_label else "visible",
    )
    if upload is None:
        return None
    try:
        return upload.getvalue()
    except Exception:  # noqa: BLE001
        return upload.read()


AUDIO_FILE_TYPES = ["wav", "mp3", "m4a", "ogg", "webm", "flac", "mp4"]
MAX_AUDIO_BYTES = 25 * 1024 * 1024


def mic_blocked_reason() -> str | None:
    """浏览器只在 https 或 localhost 下允许录音；局域网 http 访问时麦克风是死的。"""
    try:
        url = str(st.context.url or "")
    except Exception:  # noqa: BLE001
        return None
    if not url:
        return None
    low = url.lower()
    if low.startswith("https://") or "localhost" in low or "127.0.0.1" in low or "[::1]" in low:
        return None
    return (
        "你正在通过局域网地址访问（不是 localhost / https），浏览器会禁用麦克风，"
        "所以录音按钮点了没反应。请改用下面的「上传音频文件」，"
        "或者在本机用 http://127.0.0.1:8501 打开。"
    )


def audio_capture(key: str, default: str = "麦克风录音") -> tuple[bytes | None, str, str]:
    """录音或上传音频文件二选一，返回 (音频字节, 来源名称, 临时文件后缀)。"""
    mode = st.segmented_control(
        "音频来源",
        ["麦克风录音", "上传音频文件"],
        default=default,
        key=f"{key}_mode",
        label_visibility="collapsed",
    ) or default

    if mode == "麦克风录音":
        blocked = mic_blocked_reason()
        if blocked:
            st.warning(blocked, icon=":material/mic_off:")
        audio = record_audio("点击麦克风开始录音", key=f"{key}_rec")
        if audio:
            return audio, "录音", ".wav"
        if not blocked:
            st.caption("麦克风用不了？点上面的「上传音频文件」，把手机或电脑里录好的音频传上来。")
        return None, "", ".wav"

    uploaded = st.file_uploader(
        "上传一段英文录音",
        type=AUDIO_FILE_TYPES,
        key=f"{key}_file",
        help="支持 wav / mp3 / m4a / ogg / webm，建议 30 秒以内的短句",
    )
    if uploaded is None:
        st.caption("用手机或电脑录好一段英文，把文件拖进来就行。太长会识别得很慢，建议 30 秒以内。")
        return None, "", ".wav"

    data = uploaded.getvalue()
    name = str(uploaded.name)
    suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ".wav"
    if not data:
        st.error("这个文件是空的，换一个试试。", icon=":material/error:")
        return None, "", suffix
    if len(data) > MAX_AUDIO_BYTES:
        st.error("文件太大了（超过 25MB），请上传短一点的录音。", icon=":material/error:")
        return None, "", suffix
    st.caption(f"已载入：{name}（{len(data) / 1024:.0f} KB）")
    return data, name, suffix


def transcribe(audio: bytes | None, *, size: str | None = None, suffix: str = ".wav") -> tuple[dict | None, str | None]:
    """识别录音，返回 (结果, 错误信息)。错误信息是可以直接展示给用户的中文。

    不渲染任何界面——调用方自己决定怎么显示，这样失败状态才能留在页面上，
    而不是随着一次 rerun 消失。
    """
    if not audio:
        return None, "没有收到录音，请再录一次。"
    ok, message = asr.is_available()
    if not ok:
        return None, message

    settings = load_settings()
    size = size or settings.get("asr_model", "small")
    try:
        result = asr.transcribe(audio, size=size, suffix=suffix)
    except asr.ASRError as exc:
        return None, str(exc)

    text = (result.get("text") or "").strip()
    if not text or result.get("empty"):
        return None, (
            "没有识别到英文。常见原因：声音太小、离麦克风太远、"
            "或者录的时间太短。靠近一点，正常音量把整句说完再停。"
        )
    words = re.findall(r"[a-z']+", text.lower())
    if result.get("duration", 0) and len(words) < 1:
        return None, "这段录音里没有听出单词，请重录。"
    return result, None


def transcribe_or_warn(
    audio: bytes | None,
    *,
    size: str | None = None,
    spinner_text: str = "正在识别你刚才说的话…",
) -> dict | None:
    """识别录音并把错误直接显示出来（适合不需要保留失败状态的场景）。"""
    if not audio:
        return None
    with st.spinner(spinner_text):
        result, error = transcribe(audio, size=size)
    if error:
        st.error(error, icon=":material/mic_off:")
    return result


# --------------------------------------------------------------------------- #
# 展示
# --------------------------------------------------------------------------- #
STATUS_COLORS = {
    "ok": "green",
    "unclear": "gray",
    "mispronounced": "orange",
    "wrong": "red",
    "missed": "violet",
    "extra": "violet",
}


def colored_words(words: list[dict]) -> str:
    """把逐词比对结果渲染成带颜色的句子。"""
    parts = []
    for item in words:
        status = item.get("status", "ok")
        text = item.get("word") or item.get("heard") or ""
        if not text:
            continue
        color = STATUS_COLORS.get(status, "gray")
        parts.append(f":{color}[{text}]")
    return " ".join(parts) if parts else "（没有识别到内容）"


def word_legend() -> None:
    st.markdown(
        ":green[■ 读对]　:orange[■ 发音不太准]　:red[■ 词不对]　"
        ":violet[■ 漏读]　:gray[■ 没听清]",
        text_alignment="left",
    )


def pronunciation_notes(words: list[dict]) -> list[str]:
    """把「读得不准 / 没听清」的词翻译成人话。"""
    notes: list[str] = []
    for item in words:
        status = item.get("status")
        word = item.get("word", "")
        heard = item.get("heard", "")
        if status == "mispronounced" and word and heard:
            notes.append(f"**{word}** 被听成了 **{heard}** —— 音很接近，是口型或重音的问题，不是记错了词。")
        elif status == "unclear" and word:
            notes.append(f"**{word}** 听不太清 —— 可能是声音太小或环境噪音，再读一遍试试。")
    return notes


def diff_words(marks: list[dict]) -> str:
    parts = []
    for item in marks:
        word = item.get("word", "")
        status = item.get("status")
        if status == "ok":
            parts.append(f":green[{word}]")
        elif status == "wrong":
            parts.append(f":orange[{word}]")
        elif status == "missed":
            parts.append(f":red[{word}]")
        else:
            parts.append(f":violet[{word}]")
    return " ".join(parts)


def score_badge(score: int) -> str:
    if score >= 90:
        return ":green-badge[优秀]"
    if score >= 78:
        return ":blue-badge[不错]"
    if score >= 60:
        return ":orange-badge[及格]"
    return ":red-badge[要加油]"


def llm_error_block(exc: Exception) -> None:
    st.error(str(exc), icon=":material/cloud_off:")
    st.caption("提示：模型相关的问题都可以在左侧「设置」里调整。")


def goal_row(label: str, current: float, target: float, unit: str = "") -> None:
    target = max(1, target)
    ratio = min(1.0, current / target)
    done = current >= target
    badge = " :green-badge[已完成]" if done else ""
    st.markdown(f"**{label}**　{current:g}{unit} / {target:g}{unit}{badge}")
    st.progress(ratio)


def tick_study_time() -> None:
    """粗略统计学习时长：两次交互间隔不超过 5 分钟就算学习时间。"""
    now = time.time()
    last = st.session_state.get("_last_tick")
    st.session_state["_last_tick"] = now
    if not last:
        return
    delta_minutes = (now - last) / 60
    if 0.05 < delta_minutes < 5:
        db.bump_daily(minutes=round(delta_minutes, 2))


def init_state() -> None:
    st.session_state.setdefault("_last_tick", time.time())
    st.session_state.setdefault("flash", None)


def flash(message: str, icon: str = ":material/check_circle:") -> None:
    st.toast(message, icon=icon)