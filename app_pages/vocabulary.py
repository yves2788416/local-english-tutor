"""背单词：间隔重复 + 三种测验 + 从 4400 词分级词库按水平取新词。"""

from __future__ import annotations

import csv
import io
import random

import streamlit as st

from core import coach, config, db, llm, srs, ui

settings = config.load_settings()
level = settings.get("level", "A1")
stats = db.word_stats()
bank_stats = db.wordbank_stats()
today = db.get_daily()

TIER_LABEL = {"A1": "入门 A1", "A2": "基础 A2", "B1": "进阶 B1", "B2": "拓展 B2"}
TIER_COLOR = {"A1": "green", "A2": "blue", "B1": "orange", "B2": "violet"}


def _reset_session() -> None:
    for key in ("review_queue", "review_pos", "review_revealed", "review_feedback"):
        st.session_state.pop(key, None)


def _quality_buttons(word_row) -> None:
    st.caption("你记得多牢？选一个，我决定下次什么时候再考你。")
    cols = st.columns(4)
    for column, quality in zip(cols, (1, 3, 4, 5)):
        label, _ = srs.QUALITY_LABELS[quality]
        if column.button(label, key=f"review_q{quality}_{word_row['id']}", width="stretch"):
            result = db.apply_review(word_row["id"], quality)
            st.session_state["review_feedback"] = {
                "word": word_row["word"],
                "quality": quality,
                "next": srs.next_review_hint(result),
                "mastery": result["mastery"],
            }
            st.session_state["review_pos"] = st.session_state.get("review_pos", 0) + 1
            st.session_state["review_revealed"] = False
            st.rerun()


st.title("背单词", icon=":material/style:")
st.caption(
    f"分级词库 {bank_stats['total']} 词 · 我的生词 {stats['total']} 个 · "
    f"待复习 {stats['due']} · 已掌握 {stats['mastered']}"
)

VIEWS = ["今日复习", "学新词", "我的生词"]
# 生词表还是空的，就直接落在「学新词」，别让人对着空白发呆。
# 只在控件第一次创建时传 default，已经存在时不能再传（Streamlit 会报错）。
view = st.segmented_control(
    "视图",
    VIEWS,
    **({} if "vocab_view" in st.session_state else {"default": "今日复习" if db.all_words(1) else "学新词"}),
    key="vocab_view",
    label_visibility="collapsed",
    width="stretch",
)
view = view or "今日复习"

# --------------------------------------------------------------------------- #
# 今日复习
# --------------------------------------------------------------------------- #
if view == "今日复习":
    head_left, head_right = st.columns([1.3, 1])
    with head_left:
        mode = st.segmented_control(
            "测验方式",
            ["卡片回忆", "选择题", "听写拼写"],
            default="卡片回忆",
            key="review_mode_pick",
        )
    with head_right:
        with st.container(horizontal=True, vertical_alignment="bottom"):
            if st.button("重新加载队列", icon=":material/refresh:", key="review_reload"):
                _reset_session()
                st.session_state["review_queue"] = [row["id"] for row in db.due_words(30)]
                st.session_state["review_pos"] = 0
                st.rerun()

    if "review_queue" not in st.session_state:
        st.session_state["review_queue"] = [row["id"] for row in db.due_words(30)]
        st.session_state["review_pos"] = 0

    queue: list[int] = st.session_state["review_queue"]
    position = st.session_state.get("review_pos", 0)

    if position >= len(queue):
        never_reviewed = stats["learning"] == 0 and stats["mastered"] == 0
        with st.container(border=True):
            if never_reviewed:
                st.markdown("### 还没有需要复习的单词")
                st.caption(
                    f"我的生词表还是空的。去「学新词」从 {bank_stats['total']} 词的分级词库里"
                    "挑几个，第一次记对 8 分钟后就会回来考你一次。"
                )
                if st.button("去学新词", icon=":material/arrow_forward:", type="primary"):
                    st.session_state["vocab_view"] = "学新词"
                    st.rerun()
            else:
                st.markdown("### 这一轮复习完成了")
                st.caption(f"共复习 {position} 个词。")
                if stats["due"] > 0:
                    st.info(f"还有 {stats['due']} 个词到期，可以再开一轮。", icon=":material/update:")
                if st.button("再复习一轮", icon=":material/replay:", type="primary"):
                    _reset_session()
                    st.session_state["review_queue"] = [row["id"] for row in db.due_words(30)]
                    st.session_state["review_pos"] = 0
                    st.rerun()
    else:
        word_row = db.get_word(queue[position])
        if word_row is None:
            st.session_state["review_pos"] = position + 1
            st.rerun()

        st.progress(position / max(1, len(queue)), text=f"第 {position + 1} / {len(queue)} 个")

        feedback = st.session_state.get("review_feedback")
        if feedback:
            icon = ":green-badge[记住了]" if feedback["quality"] >= 3 else ":orange-badge[有点难]"
            st.caption(
                f"上一个：**{feedback['word']}** {icon} · {feedback['next']} · "
                f"掌握度 {feedback['mastery']:.0f}"
            )

        with st.container(border=True):
            st.markdown(f"## {word_row['word']}")
            meta = [item for item in (word_row["phonetic"], word_row["pos"], word_row["tags"]) if item]
            if meta:
                st.caption(" · ".join(meta))
            ui.speak_buttons(word_row["word"], key_prefix="review_word")

            revealed = st.session_state.get("review_revealed", False)

            if mode == "卡片回忆":
                st.caption(
                    f"已复习 {word_row['reps']} 次 · 掌握度 {word_row['mastery']:.0f}% · "
                    f"{srs.human_due(word_row['due_at'])}"
                )
                if not revealed:
                    if st.button("显示释义", icon=":material/visibility:", type="primary"):
                        st.session_state["review_revealed"] = True
                        st.rerun()
                else:
                    st.markdown(f"### {word_row['meaning']}")
                    if word_row["example"]:
                        st.markdown(f"> {word_row['example']}")
                        if word_row["example_cn"]:
                            st.caption(word_row["example_cn"])
                        ui.speak(word_row["example"])
                    _quality_buttons(word_row)

            elif mode == "选择题":
                cache_key = f"quiz_options_{word_row['id']}"
                if cache_key not in st.session_state:
                    others = [row for row in db.all_words(300) if row["id"] != word_row["id"]]
                    rng = random.Random(word_row["id"])
                    rng.shuffle(others)
                    distractors = [row["meaning"] for row in others if row["meaning"]][:2]
                    if len(distractors) < 2:
                        rng2 = random.Random(word_row["id"] + 7)
                        pool = db.wordbank_browse(limit=200)
                        extra = [row["meaning"] for row in pool if row["meaning"]]
                        rng2.shuffle(extra)
                        distractors += extra[: 2 - len(distractors)]
                    options = [word_row["meaning"], *distractors]
                    rng.shuffle(options)
                    st.session_state[cache_key] = options
                options = st.session_state[cache_key]

                st.caption("这个词是什么意思？")
                choice = st.radio(
                    "选项",
                    options,
                    index=None,
                    key=f"quiz_choice_{word_row['id']}",
                    label_visibility="collapsed",
                )
                if choice:
                    correct = choice == word_row["meaning"]
                    if correct:
                        st.success("答对了！", icon=":material/check_circle:")
                    else:
                        st.error(f"正确答案是：{word_row['meaning']}", icon=":material/cancel:")
                    quality = 4 if correct else 1
                    result = db.apply_review(word_row["id"], quality)
                    st.session_state["review_feedback"] = {
                        "word": word_row["word"],
                        "quality": quality,
                        "next": srs.next_review_hint(result),
                        "mastery": result["mastery"],
                    }
                    st.session_state["review_pos"] = position + 1
                    st.session_state.pop(f"quiz_choice_{word_row['id']}", None)
                    if st.button("下一个", icon=":material/arrow_forward:", type="primary"):
                        st.rerun()

            else:  # 听写拼写
                st.caption(f"听发音，拼出这个词：{word_row['meaning']}")
                ui.speak(word_row["word"])
                typed = st.text_input(
                    "拼写",
                    key=f"spell_{word_row['id']}",
                    placeholder="输入英文单词",
                    label_visibility="collapsed",
                )
                if st.button("检查", icon=":material/check:", key=f"spell_check_{word_row['id']}"):
                    if typed.strip().lower() == word_row["word"].lower():
                        st.success("拼写正确！", icon=":material/check_circle:")
                        quality = 4
                    else:
                        st.error(f"正确拼写：**{word_row['word']}**", icon=":material/cancel:")
                        quality = 1
                    result = db.apply_review(word_row["id"], quality)
                    st.session_state["review_feedback"] = {
                        "word": word_row["word"],
                        "quality": quality,
                        "next": srs.next_review_hint(result),
                        "mastery": result["mastery"],
                    }
                    st.session_state["review_pos"] = position + 1
                    if st.button(
                        "下一个",
                        icon=":material/arrow_forward:",
                        type="primary",
                        key=f"spell_next_{word_row['id']}",
                    ):
                        st.rerun()

# --------------------------------------------------------------------------- #
# 学新词（从分级词库按水平自动挑选）
# --------------------------------------------------------------------------- #
elif view == "学新词":
    goal = int(settings.get("goal_new_words", 8))
    done_today = today["new_words"]

    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown(
            f"**:orange-badge[{TIER_LABEL.get(level, level)}]** "
            f"今天已学 {done_today} / {goal} 个 · 词库里还剩 "
            f"{bank_stats['tiers'].get(level, 0)} 个 {level} 词"
        )

    rows = db.wordbank_next(level, limit=max(4, goal))
    if not rows:
        st.success("这个档位的词都被你收进词库了，厉害。", icon=":material/emoji_events:")
        st.caption("可以去「分级词库」按考试标签挑更难的词，或者在设置里把水平调高一档。")
    else:
        st.caption("按使用频率从高到低挑的，都是最值得先学的词。先猜意思，再看答案。")
        for row in rows:
            with st.container(border=True):
                left, right = st.columns([1.25, 1])
                with left:
                    with st.container(horizontal=True, vertical_alignment="center"):
                        st.markdown(f"### {row['word']}")
                        st.markdown(
                            f":{TIER_COLOR.get(row['tier'], 'blue')}-badge[{row['tier']}]"
                        )
                        if row["oxford"]:
                            st.markdown(":green-badge[牛津核心]")
                        if row["collins"] >= 4:
                            st.caption(f"柯林斯 {'★' * row['collins']}")
                    meta = " · ".join(item for item in (row["phonetic"], row["pos"]) if item)
                    if meta:
                        st.caption(meta)
                    ui.speak_buttons(row["word"], key_prefix=f"new_{row['word']}")
                    if row["example_en"]:
                        st.markdown(f"> {row['example_en']}")
                        if row["example_cn"]:
                            st.caption(row["example_cn"])
                        ui.speak(row["example_en"])

                with right:
                    reveal_key = f"new_reveal_{row['word']}"
                    if st.session_state.get(reveal_key):
                        st.markdown(f"**{row['meaning']}**")
                    else:
                        if st.button("看释义", icon=":material/visibility:", key=f"new_show_{row['word']}"):
                            st.session_state[reveal_key] = True
                            st.rerun()
                        st.caption("先在心里想一想什么意思。")

                    with st.container(horizontal=True, vertical_alignment="bottom"):
                        if st.button(
                            "加入复习",
                            icon=":material/add_task:",
                            key=f"new_add_{row['word']}",
                            type="primary",
                        ):
                            word_id = db.add_word_from_bank(row["word"])
                            if word_id:
                                db.apply_review(word_id, 3)
                                db.bump_daily(new_words=1)
                                ui.flash(f"「{row['word']}」8 分钟后会再考你一次")
                            st.rerun()
                        if st.button(
                            "这个我早会了",
                            icon=":material/done_all:",
                            key=f"new_skip_{row['word']}",
                        ):
                            word_id = db.add_word_from_bank(row["word"])
                            if word_id:
                                db.apply_review(word_id, 5)
                                db.bump_daily(new_words=1)
                            st.rerun()

                    if st.button(
                        "AI 补一个生活例句",
                        icon=":material/auto_awesome:",
                        key=f"new_ai_{row['word']}",
                        type="tertiary",
                    ):
                        data = coach.enrich_word(row["word"])
                        if data.get("error"):
                            st.error(data["error"], icon=":material/cloud_off:")
                        else:
                            st.info(
                                f"{data.get('example_en', '')}\n\n{data.get('example_cn', '')}",
                                icon=":material/format_quote:",
                            )
                            if data.get("example_en"):
                                ui.speak(data["example_en"])

# --------------------------------------------------------------------------- #
# 我的生词
# --------------------------------------------------------------------------- #
else:
    search = st.text_input(
        "搜索单词或释义",
        type="search",
        placeholder="输入英文或中文",
        key="vocab_search",
    )
    rows = db.search_words(search, limit=400) if search else db.all_words(400)

    if not rows:
        st.caption("词库是空的。去「学新词」挑几个，或者在「分级词库」里按标签批量添加。")
    else:
        table = [
            {
                "单词": row["word"],
                "释义": row["meaning"],
                "音标": row["phonetic"],
                "复习": row["reps"],
                "掌握度": float(row["mastery"]),
                "下次复习": srs.human_due(row["due_at"]),
                "来源": row["source"],
            }
            for row in rows
        ]
        st.dataframe(
            table,
            hide_index=True,
            height=380,
            column_config={
                "掌握度": st.column_config.ProgressColumn(
                    "掌握度", min_value=0, max_value=100, format="%.0f"
                ),
                "复习": st.column_config.NumberColumn("复习", width="small"),
                "音标": st.column_config.TextColumn("音标", width="small"),
                "来源": st.column_config.TextColumn("来源", width="small"),
            },
            alt="我的生词及其掌握程度",
        )

        action_left, action_right = st.columns([1, 1])
        with action_left:
            to_delete = st.multiselect(
                "要删除的单词",
                options=[row["word"] for row in rows],
                key="vocab_delete_pick",
                placeholder="选择后点右边删除",
            )
            if to_delete and st.button("删除选中", icon=":material/delete:"):
                for word in to_delete:
                    row = db.find_word(word)
                    if row:
                        db.delete_word(row["id"])
                st.session_state.pop("vocab_delete_pick", None)
                ui.flash(f"已删除 {len(to_delete)} 个词")
                st.rerun()
        with action_right:
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(["word", "meaning", "phonetic", "example", "mastery", "due"])
            for row in rows:
                writer.writerow(
                    [row["word"], row["meaning"], row["phonetic"], row["example"],
                     row["mastery"], row["due_at"] or ""]
                )
            st.download_button(
                "导出 CSV",
                data=buffer.getvalue().encode("utf-8-sig"),
                file_name="my_words.csv",
                mime="text/csv",
                icon=":material/download:",
                width="stretch",
            )

    with st.expander("手动添加单词（AI 自动补全音标和例句）", icon=":material/add_circle:"):
        with st.form("add_word_form", border=False):
            word = st.text_input("单词", key="add_word_text")
            meaning = st.text_input("中文释义（可留空，让 AI 补）", key="add_word_meaning")
            submitted = st.form_submit_button("添加", icon=":material/add:")
        if submitted and word.strip():
            if db.find_word(word.strip()):
                st.warning("词库里已经有这个词了。")
            else:
                enriched = coach.enrich_word(word.strip())
                if not enriched.get("error"):
                    db.add_word(
                        word.strip(),
                        meaning=meaning or enriched.get("meaning_cn", ""),
                        phonetic=enriched.get("phonetic", ""),
                        pos=enriched.get("pos", ""),
                        example=enriched.get("example_en", ""),
                        example_cn=enriched.get("example_cn", ""),
                        source="manual",
                    )
                    ui.flash(f"已添加「{word.strip()}」")
                    st.rerun()
                else:
                    st.error(enriched["error"], icon=":material/cloud_off:")