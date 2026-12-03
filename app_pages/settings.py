"""设置：模型、语音、难度、每日目标、数据管理。"""

from __future__ import annotations

import json
import time

import streamlit as st

from core import asr, config, db, llm, tts, ui

settings = config.load_settings()

st.title("设置", icon=":material/settings:")
st.caption("所有配置都存在 data/settings.json 里，换电脑时整个文件夹拷走就行。")

# --------------------------------------------------------------------------- #
# 1. 本地模型
# --------------------------------------------------------------------------- #
st.subheader("本地模型", icon=":material/memory:", divider="gray")

health = llm.health()
if health["model_ready"]:
    st.success(f"已连接 · {health['backend']} · {health['model']}", icon=":material/check_circle:")
elif health["ok"]:
    st.warning(health["message"], icon=":material/warning:")
else:
    st.error(health["message"], icon=":material/error:")

with st.container(horizontal=True, vertical_alignment="bottom"):
    if st.button("刷新模型列表", icon=":material/refresh:", key="settings_refresh"):
        st.cache_data.clear()
        st.rerun()
    if st.button("测试一下", icon=":material/bolt:", key="settings_test"):
        started = time.time()
        try:
            reply = llm.simple_answer("You are a helpful English teacher.", "Say hello in one short sentence.", temperature=0.2)
        except llm.LLMError as exc:
            st.error(str(exc), icon=":material/cloud_off:")
        else:
            st.success(f"响应正常，用时 {time.time() - started:.1f} 秒：{reply[:80]}", icon=":material/check:")

with st.form("model_form", border=True):
    backend = st.segmented_control(
        "接口类型",
        options=["ollama", "openai"],
        default=settings.get("backend", "ollama"),
        format_func=lambda value: "Ollama（推荐）" if value == "ollama" else "OpenAI 兼容",
        key="settings_backend",
    )
    ollama_base = st.text_input(
        "Ollama 地址", value=settings.get("ollama_base", ""), key="settings_ollama_base"
    )
    openai_base = st.text_input(
        "OpenAI 兼容地址", value=settings.get("openai_base", ""), key="settings_openai_base",
        help="LM Studio 默认是 http://127.0.0.1:1234/v1，vLLM 默认是 http://127.0.0.1:8000/v1",
    )

    model_options = health["models"] or [settings.get("model", "")]
    current_model = settings.get("model", "")
    if current_model not in model_options:
        model_options = [current_model, *model_options]
    model = st.selectbox(
        "使用模型",
        model_options,
        index=model_options.index(current_model),
        key="settings_model",
        help="推荐 qwen2.5:7b-instruct：中文说明好、英文也够地道。",
    )
    temperature = st.slider(
        "创造力", min_value=0.0, max_value=1.2, value=float(settings.get("temperature", 0.6)),
        step=0.05, key="settings_temp",
        help="低一点更稳定保守，高一点更活泼。教学场景建议 0.5-0.7。",
    )
    num_ctx = st.slider(
        "上下文长度", min_value=2048, max_value=16384, value=int(settings.get("num_ctx", 6144)),
        step=1024, key="settings_ctx",
        help="越大能记住越多对话，但更吃显存。8GB 显卡建议 6144。",
    )
    saved = st.form_submit_button("保存模型设置", icon=":material/save:", type="primary")

if saved:
    config.update_settings(
        backend=backend or "ollama",
        ollama_base=ollama_base.strip(),
        openai_base=openai_base.strip(),
        model=model,
        temperature=float(temperature),
        num_ctx=int(num_ctx),
    )
    st.cache_data.clear()
    ui.flash("模型设置已保存")
    st.rerun()

# --------------------------------------------------------------------------- #
# 2. 语音
# --------------------------------------------------------------------------- #
st.subheader("语音", icon=":material/record_voice_over:", divider="gray")

with st.form("voice_form", border=True):
    voice_labels = list(config.VOICES.keys())
    current_voice = settings.get("voice", "en-US-AriaNeural")
    voice_label = config.voice_label(current_voice)
    voice_index = voice_labels.index(voice_label) if voice_label in voice_labels else 0
    picked_voice = st.selectbox("音色", voice_labels, index=voice_index, key="settings_voice_pick")

    rate_labels = list(config.RATES.keys())
    current_rate = settings.get("rate", "-12%")
    rate_label = next((label for label, value in config.RATES.items() if value == current_rate), rate_labels[1])
    picked_rate = st.selectbox(
        "默认语速", rate_labels, index=rate_labels.index(rate_label), key="settings_rate_pick"
    )
    autoplay = st.toggle(
        "对话时自动朗读", value=bool(settings.get("autoplay", True)), key="settings_autoplay"
    )
    voice_saved = st.form_submit_button("保存语音设置", icon=":material/save:", type="primary")

if voice_saved:
    config.update_settings(
        voice=config.VOICES[picked_voice],
        rate=config.RATES[picked_rate],
        autoplay=bool(autoplay),
    )
    st.cache_data.clear()
    ui.flash("语音设置已保存")
    st.rerun()

with st.container(horizontal=True, vertical_alignment="bottom"):
    if st.button("试听当前音色", icon=":material/hearing:", key="settings_preview"):
        audio, audio_format = tts.synthesize(
            "Hi! I am your English partner. Let's practice a little every day.",
            voice=config.VOICES[picked_voice],
            rate=config.RATES[picked_rate],
        )
        if audio:
            st.audio(audio, format=audio_format, width="stretch")
        else:
            st.warning("语音合成失败，可能是网络问题。Windows 离线语音会作为备用方案。")

st.caption("语音合成用的是 edge-tts（微软的自然音色，需要联网）；断网时会自动回落到 Windows 自带语音。")

# --------------------------------------------------------------------------- #
# 3. 学习设置
# --------------------------------------------------------------------------- #
st.subheader("学习设置", icon=":material/school:", divider="gray")

with st.form("learning_form", border=True):
    level_labels = {key: f"{info['label']} · {info['desc']}" for key, info in config.LEVELS.items()}
    current_level = settings.get("level", "A1")
    picked_level = st.radio(
        "我的水平",
        options=list(config.LEVELS.keys()),
        index=list(config.LEVELS.keys()).index(current_level),
        format_func=lambda key: level_labels[key],
        key="settings_level",
    )
    learner = st.text_input("称呼", value=settings.get("learner_name", "同学"), key="settings_name")
    show_cn = st.toggle(
        "对话里显示中文提示", value=bool(settings.get("show_cn", True)), key="settings_show_cn"
    )
    goal_new = st.slider("每天学新词", 0, 30, int(settings.get("goal_new_words", 8)), key="settings_goal_new")
    goal_review = st.slider("每天复习单词", 5, 80, int(settings.get("goal_reviews", 20)), step=5, key="settings_goal_review")
    goal_pron = st.slider("每天跟读句子", 0, 20, int(settings.get("goal_pron", 5)), key="settings_goal_pron")
    learning_saved = st.form_submit_button("保存学习设置", icon=":material/save:", type="primary")

if learning_saved:
    config.update_settings(
        level=picked_level,
        learner_name=learner.strip() or "同学",
        show_cn=bool(show_cn),
        goal_new_words=int(goal_new),
        goal_reviews=int(goal_review),
        goal_pron=int(goal_pron),
    )
    st.cache_data.clear()
    ui.flash("学习设置已保存")
    st.rerun()

# --------------------------------------------------------------------------- #
# 4. 语音识别
# --------------------------------------------------------------------------- #
st.subheader("语音识别", icon=":material/mic:", divider="gray")

available, unavailable_reason = asr.is_available()
if available:
    st.caption("faster-whisper 已就绪。第一次使用某个模型会下载到 data/models/whisper。")
else:
    st.warning(unavailable_reason, icon=":material/warning:")

with st.form("asr_form", border=True):
    choices = list(asr.MODEL_CHOICES.keys())
    current_asr = settings.get("asr_model", "small")
    picked_asr = st.selectbox(
        "识别模型",
        choices,
        index=choices.index(current_asr) if current_asr in choices else choices.index("small"),
        format_func=lambda key: asr.MODEL_CHOICES[key][0],
        key="settings_asr_model",
    )
    asr_saved = st.form_submit_button("保存识别模型", icon=":material/save:")

if asr_saved:
    config.update_settings(asr_model=picked_asr)
    ui.flash("已保存，下一次录音生效")
    st.rerun()

if available and st.button("预加载识别模型（同时完成下载）", icon=":material/download:", key="settings_asr_warm"):
    with st.status(f"正在加载 {picked_asr} 模型…", expanded=False) as status:
        message = asr.warm_up(picked_asr)
        if message == "ok":
            status.update(label="模型已就绪", state="complete")
        else:
            status.update(label="加载失败", state="error")
            st.error(message)

# --------------------------------------------------------------------------- #
# 5. 数据
# --------------------------------------------------------------------------- #
st.subheader("数据", icon=":material/database:", divider="gray")

stats = db.word_stats()
totals = db.totals()
col_a, col_b, col_c = st.columns(3)
col_a.metric("词库", f"{stats['total']} 词", border=True)
col_b.metric("累计复习", f"{totals['reviews']} 次", border=True)
col_c.metric("对话次数", f"{totals['conversations']} 次", border=True)

export_left, export_right = st.columns(2)
with export_left:
    payload = json.dumps(db.export_all(), ensure_ascii=False, indent=2)
    st.download_button(
        "导出全部学习数据（JSON）",
        data=payload.encode("utf-8"),
        file_name="english_learning_backup.json",
        mime="application/json",
        icon=":material/download:",
        width="stretch",
    )
with export_right:
    st.caption("导出内容包含词库、复习记录、对话和发音评分，可以当作备份。")

with st.expander("危险操作", icon=":material/warning:"):
    st.caption("这些操作不可撤销，建议先导出备份。")
    confirm = st.checkbox("我确认要清空学习进度（保留词库）", key="settings_confirm_reset")
    if st.button("清空学习进度", icon=":material/delete_forever:", disabled=not confirm):
        db.reset_learning()
        st.cache_data.clear()
        ui.flash("学习进度已清空")
        st.rerun()