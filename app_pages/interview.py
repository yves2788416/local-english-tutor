"""面试 / 口试模拟：一问一答，最后给四维评分和改进建议。"""

from __future__ import annotations

import random
import time

import streamlit as st

from core import coach, config, db, llm, prompts, ui

settings = config.load_settings()
level = settings.get("level", "A1")


def _start(kind_id: str) -> dict:
    kind = prompts.INTERVIEW_MAP[kind_id]
    if kind.get("cue_cards"):
        # Part 2 用话题卡：每轮随机抽一张
        questions = [{"text": random.choice(kind["cue_cards"]), "followup": False}]
    else:
        questions = [{"text": question, "followup": False} for question in kind["questions"]]
    conversation_id = db.create_conversation(kind["name"], level, kind="interview")
    db.bump_daily(conversations=1)
    return {
        "kind_id": kind_id,
        "conversation_id": conversation_id,
        "questions": questions,
        "index": 0,
        "transcript": [],
        "evaluation": None,
        "answer_error": None,
        "report": None,
        "report_error": None,
        "started": time.time(),
        "answers": 0,
        "take": 0,
    }


def _reset_answer(session: dict) -> None:
    session["evaluation"] = None
    session["answer_error"] = None
    session["last_answer"] = None
    session["take"] = int(session.get("take", 0)) + 1


st.title("面试 / 口试", icon=":material/badge:")
st.caption("按考试和面试的真实流程走：提问 → 回答 → 追问 → 评分报告。")

session = st.session_state.get("interview")

# --------------------------------------------------------------------------- #
# 开始界面
# --------------------------------------------------------------------------- #
if session is None:
    with st.container(border=True):
        tags = ["全部"] + prompts.INTERVIEW_TAGS
        picked_tag = st.segmented_control("类型", tags, default="全部", key="iv_tag") or "全部"
        pool = [
            item
            for item in prompts.INTERVIEW_TYPES
            if picked_tag == "全部" or item.get("tag") == picked_tag
        ] or prompts.INTERVIEW_TYPES
        pool_labels = [item["name"] for item in pool]

        # key 里带上分类：换分类时控件重新初始化，不会残留上一个分类的选择
        picked = st.pills(
            "选择面试类型",
            pool_labels,
            default=pool_labels[0],
            key=f"iv_kind_pick_{picked_tag}",
        )
        # 用户选的名字可能不在当前分类里（换过分类的情况），兜底用第一个
        target_name = picked if picked in pool_labels else pool_labels[0]
        kind = next(item for item in pool if item["name"] == target_name)

        st.caption(f"{prompts.interview_icon(kind)} {prompts.INTERVIEW_DESC.get(kind['id'], '')}")
        st.markdown("**这一轮会问到的问题**")
        for number, question in enumerate(kind["questions"], start=1):
            st.markdown(f"{number}. {question}")
        if kind.get("cue_cards"):
            st.caption(f"另备 {len(kind['cue_cards'])} 张 Part 2 话题卡，每次随机抽一张。")

        if st.button("开始模拟", icon=":material/play_arrow:", type="primary"):
            st.session_state["interview"] = _start(kind["id"])
            st.rerun()
    st.stop()

kind = prompts.INTERVIEW_MAP[session["kind_id"]]
questions = session["questions"]
index = session["index"]
finished = index >= len(questions)

# --------------------------------------------------------------------------- #
# 顶部进度
# --------------------------------------------------------------------------- #
header_left, header_right = st.columns([2, 1])
with header_left:
    st.markdown(f"**{kind['name']}** · 第 {min(index + 1, len(questions))} / {len(questions)} 题")
    if not finished:
        st.progress(min(1.0, index / max(1, len(questions))))
with header_right:
    elapsed = int(time.time() - session["started"])
    st.caption(f"已用时 {elapsed // 60:02d}:{elapsed % 60:02d} · 已回答 {session['answers']} 题")
    if st.button("重新开始", icon=":material/restart_alt:", key="iv_reset"):
        st.session_state.pop("interview", None)
        st.rerun()

# --------------------------------------------------------------------------- #
# 进行中
# --------------------------------------------------------------------------- #
if not finished:
    current = questions[index]
    question = current["text"]

    with st.chat_message("assistant", avatar=":material/person:"):
        if current.get("followup"):
            st.caption("追问")
        st.markdown(f"**{question}**")
        ui.speak(question)

    if session["kind_id"] == "ielts_p2" and not current.get("followup"):
        st.info(
            "Part 2：先用 1 分钟准备（在纸上写几个关键词），然后连续说 1-2 分钟。"
            "说完再点「提交回答」。",
            icon=":material/timer:",
        )

    evaluation = session["evaluation"]

    if evaluation:
        # ---------------- 已点评 ----------------
        if session.get("last_answer"):
            with st.chat_message("user"):
                st.markdown(session["last_answer"])

        with st.container(border=True):
            st.markdown("**:material/grading: 本题点评**")
            cols = st.columns(4)
            cols[0].metric("流利度", evaluation["scores"]["fluency"])
            cols[1].metric("语法", evaluation["scores"]["grammar"])
            cols[2].metric("词汇", evaluation["scores"]["vocabulary"])
            cols[3].metric("内容", evaluation["scores"]["content"])
            if evaluation["comment_cn"]:
                st.write(evaluation["comment_cn"])
            if evaluation["better_version"]:
                st.markdown("**:green[参考答案]**")
                st.markdown(f"> {evaluation['better_version']}")
                ui.speak(evaluation["better_version"])
            if evaluation["key_points"]:
                st.markdown("**这道题要覆盖的要点**")
                for point in evaluation["key_points"]:
                    st.markdown(f"- {point}")

        with st.container(horizontal=True):
            label = "看结果" if index + 1 >= len(questions) else "下一题"
            if st.button(label, icon=":material/arrow_forward:", type="primary", key="iv_next"):
                session["index"] += 1
                _reset_answer(session)
                st.rerun()

    else:
        # ---------------- 待回答 ----------------
        take = int(session.get("take", 0))
        with st.container(border=True):
            st.markdown("**:material/record_voice_over: 你的回答**")
            st.caption("可以说，也可以打字。说了之后点「提交回答」，系统会自动转成文字。")

            audio, audio_source, audio_suffix = ui.audio_capture(f"iv_{index}_{take}")
            typed = st.text_area(
                "或者直接打字",
                key=f"iv_text_{index}_{take}",
                height=110,
                placeholder="在这里写你的英文回答，或者只用录音 / 上传的音频。",
            )

            if audio and not typed.strip():
                st.caption(f":green[已就绪] {audio_source}，点下面的「提交回答」开始评分。")

            submit = st.button("提交回答", icon=":material/send:", type="primary", key="iv_submit")

        if session.get("answer_error"):
            st.error(session["answer_error"], icon=":material/mic_off:")
            st.caption(
                "如果一直识别不出来：靠近麦克风、正常音量说完再停；"
                "也可以在「设置 → 语音识别」里把模型换成 base 或 medium。"
            )

        if submit:
            answer = typed.strip()
            audio_bytes = audio

            if not answer and audio_bytes:
                with st.spinner("正在听你的回答…"):
                    result, error = ui.transcribe(
                    audio_bytes, size=settings.get("asr_model"), suffix=audio_suffix
                )
                if error or result is None:
                    session["answer_error"] = error or "识别失败，请再试一次。"
                else:
                    session["answer_error"] = None
                    answer = result["text"]

            if not answer:
                if not audio_bytes:
                    session["answer_error"] = None
                    st.warning("还没有内容。可以说一句，或者写一句。", icon=":material/edit_note:")
            else:
                session["answer_error"] = None
                session["transcript"].append({"role": "assistant", "content_en": question})
                session["transcript"].append({"role": "user", "content_en": answer})
                db.add_message(session["conversation_id"], "assistant", question)
                db.add_message(session["conversation_id"], "user", answer)
                session["answers"] += 1

                with st.chat_message("user"):
                    st.markdown(answer)
                    if audio_bytes:
                        st.audio(audio_bytes, format="audio/wav", width="stretch")

                with st.spinner("考官正在记录并点评…"):
                    try:
                        evaluation = coach.interview_evaluate(
                            kind,
                            level,
                            question,
                            answer,
                            asked=min(index + 1, len(questions)),
                            total=len(questions),
                        )
                    except llm.LLMError as exc:
                        session["answer_error"] = (
                            f"回答已经记下来了，但点评失败：{exc}\n\n"
                            "可以点下面的「重试点评」再试一次，不用重新回答。"
                        )
                        session["last_answer"] = answer
                    else:
                        session["evaluation"] = evaluation
                        session["last_answer"] = answer
                        # 追问只加一次，而且追问本身不再产生追问
                        follow_up = (evaluation.get("follow_up") or "").strip()
                        if follow_up and not current.get("followup"):
                            questions.insert(
                                index + 1, {"text": follow_up, "followup": True}
                            )
                        st.rerun()

        if session.get("last_answer") and session.get("answer_error") and not session.get("evaluation"):
            if st.button("重试点评", icon=":material/refresh:", key="iv_retry_eval"):
                with st.spinner("正在重新点评…"):
                    try:
                        evaluation = coach.interview_evaluate(
                            kind, level, question, session["last_answer"],
                            asked=min(index + 1, len(questions)), total=len(questions),
                        )
                    except llm.LLMError as exc:
                        st.error(f"还是失败：{exc}", icon=":material/cloud_off:")
                    else:
                        session["evaluation"] = evaluation
                        session["answer_error"] = None
                        session["last_answer"] = None
                        st.rerun()

# --------------------------------------------------------------------------- #
# 结束
# --------------------------------------------------------------------------- #
else:
    with st.container(border=True):
        st.markdown("### 模拟结束")
        st.caption(
            f"共回答 {session['answers']} 题，用时 {(time.time() - session['started']) / 60:.1f} 分钟。"
        )

    report = session["report"]
    if report is None:
        if session.get("report_error"):
            st.error(session["report_error"], icon=":material/cloud_off:")
        if st.button("生成评估报告", icon=":material/assignment:", type="primary"):
            with st.spinner("正在整理报告…"):
                try:
                    report = coach.interview_report(kind, level, session["transcript"])
                except llm.LLMError as exc:
                    session["report_error"] = f"报告生成失败：{exc}"
                    st.rerun()
                else:
                    session["report"] = report
                    session["report_error"] = None
                    db.finish_conversation(session["conversation_id"], report)
                    st.rerun()
    else:
        with st.container(border=True):
            score_cols = st.columns(2)
            score_cols[0].metric("综合评分", f"{report['score']} 分", border=True)
            score_cols[1].metric(
                "练习时长",
                f"{(time.time() - session['started']) / 60:.0f} 分钟",
                border=True,
            )

            if report["good_points"]:
                st.markdown("**:material/thumb_up: 表现好的地方**")
                for item in report["good_points"]:
                    st.markdown(f"- {item}")
            if report["issues"]:
                st.markdown("**:material/build: 需要改进**")
                for item in report["issues"]:
                    st.markdown(f"- ~~{item['original']}~~ → :green[{item['better']}]　{item['why']}")
            if report["next_steps"]:
                st.markdown("**:material/route: 下一步怎么练**")
                for item in report["next_steps"]:
                    st.markdown(f"- {item}")
            if report["encouragement"]:
                st.success(report["encouragement"], icon=":material/favorite:")

            if st.button("再来一轮", icon=":material/restart_alt:", type="primary"):
                st.session_state.pop("interview", None)
                st.rerun()

# --------------------------------------------------------------------------- #
# 历史记录
# --------------------------------------------------------------------------- #
if session["transcript"]:
    with st.expander(f"查看全部问答记录（{len(session['transcript']) // 2} 题）", icon=":material/history:"):
        for item in session["transcript"]:
            speaker = "考官" if item["role"] == "assistant" else "我"
            st.markdown(f"**{speaker}：** {item['content_en']}")