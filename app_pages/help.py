"""使用说明：第一次用的人应该 3 分钟就能上手。"""

from __future__ import annotations

import streamlit as st

from core import config, content, db

settings = config.load_settings()
level = config.level_info(settings.get("level", "A1"))
bank = db.wordbank_stats()
idioms = content.idioms()

st.title("使用说明", icon=":material/help:")
st.caption("如果你只记住一件事：每天 20 分钟，先复习，再开口，最后把说错的句子再写一遍。")

top_left, top_right = st.columns([1.35, 1])

with top_left:
    with st.container(border=True):
        st.markdown("### 每天怎么练（20 分钟）")
        st.markdown(
            f"""
1. **复习单词 · 5 分钟**　「背单词 → 今日复习」，把到期的词过一遍。
2. **学新词 · 3 分钟**　「学新词」从 {bank['total']} 词的分级词库里按词频取词。
3. **跟读 3 句 · 5 分钟**　「发音纠音」逐词看反馈；「地道口语 → 影子跟读」练语速。
4. **说一段 · 5 分钟**　「情景对话」挑个场景聊 5-8 轮，系统会自动挑错。
5. **复练错题 · 2 分钟**　「错题本」把被纠正的句子重写一遍。
            """
        )
        st.caption(f"当前水平设置：{level['label']} · {level['desc']}。觉得太简单或太难，去设置里调。")

    with st.container(border=True):
        st.markdown("### 十四个模块分别练什么")
        st.markdown(
            f"""
- **情景对话**：30 个真实场景（点单、看医生、租房、海关、会议……），AI 扮演对方的角色，每轮只挑一个最重要的错误帮你改。
- **自由聊**：不设定角色，像朋友一样随便聊。切到「用今天的词聊」，可以挑几个今天新学的词，让语伴自然用起来、再引导你也说出来，用上几个会实时统计。
- **发音纠音**：{len(content.sentences())} 句跟读素材，逐词标出**读对 / 发音不太准 / 词不对 / 漏读 / 没听清**，再告诉你舌头和嘴唇怎么放。
  可用麦克风现场录，也可以上传一段音频文件。
- **背单词**：间隔重复（SRS）+ 三种测验；{bank['total']} 词分级词库（A1/A2/B1/B2），每个词带音标、释义、真实例句。
- **地道口语**：{len(idioms['replacements'])} 条「课本说法 → 母语者说法」，{len(idioms['functions'])} 组功能句型，
  {len(idioms['reductions'])} 条连读弱读，还能做影子跟读。
- **面试口试**：11 类面试与考试，含 20 张雅思 Part 2 话题卡，四维评分 + 参考答案。
- **精读听写**：{len(content.passages())} 篇分级短文，可粘任意英文；逐句讲解 + 听写对比。
- **分级词库**：按档位和考试标签（中考/高考/四六级/考研/雅思托福）筛选，批量加入复习。
- **精读文库**：精选短文与公有领域经典片段（欧·亨利、卡罗尔、柯南·道尔、伊索），篇篇有中文对照、重点词和讲解，可导出 Word / Markdown 分享。
- **错题本**：所有被纠正过的句子自动入库，按类型复练，直到标记「已巩固」。
- **历史记录**：回看每一次对话、面试报告、跟读成绩和复习记录，哪句最需要再练一目了然。
            """
        )

with top_right:
    with st.container(border=True):
        st.markdown("### 第一次用，先确认三件事")
        stats = db.word_stats()
        st.markdown(f"**① 词库**：分级词库已导入 {bank['total']} 词，我的生词 {stats['total']} 个。")
        st.markdown("**② 模型**：左侧栏显示「模型在线」就说明 Ollama 正常。")
        st.markdown("**③ 声音**：每个做题的地方都能二选一 —— 现场录音，或上传一段音频文件。")
        st.caption(
            "麦克风用不了？三个常见原因：① 浏览器没给权限（点地址栏左边的麦克风图标）；"
            "② 通过局域网地址访问（浏览器只在 localhost 或 https 下允许录音），"
            "换成本机 http://127.0.0.1:8501 打开；③ 电脑本来就没麦克风。"
            "以上情况都可以直接切到「上传音频文件」，wav / mp3 / m4a / ogg / webm 都行。"
        )

    with st.container(border=True):
        st.markdown("### 为什么这些设计能让人真的学会")
        st.markdown(
            """
- **每轮只纠一个错**：一次改三个错误，人会崩溃；改一个，记得住。
- **说错就进错题本**：笔记再好，不复练等于没学。
- **先听真实例句，再看释义**：词要在句子里才有意义。
- **地道说法单独成库**：知道 I'm fine 和知道 Pretty good, you? 是两回事。
            """
        )

st.space("medium")

st.subheader("常见问题", icon=":material/live_help:", divider="gray")

questions = [
    (
        "左侧显示「模型离线」怎么办？",
        "说明 Ollama 没启动。在开始菜单打开 Ollama，等托盘出现图标，然后点设置里的「刷新模型列表」。"
        "如果改了端口，去「设置 → 本地模型」里改地址。",
    ),
    (
        "录音之后没有反应？",
        "① 浏览器没给麦克风权限；② 语音识别模型第一次用需要下载（约 480MB），网慢就等一会儿，"
        "或者在设置里换成 base / tiny；③ 说话太小声——靠近一点，正常音量说完整句。"
        "如果麦克风怎么都点不动，直接把录音控件切到「上传音频文件」就行，效果完全一样。",
    ),
    (
        "回复太慢怎么办？",
        "① 在设置里把上下文长度调到 3072；② 换更小的模型（llama3.2）；"
        "③ 别用 medium 级别的语音识别模型。8GB 显卡跑 qwen2.5:7b 通常首句 2-4 秒。",
    ),
    (
        "词库能不能更大、或者不要某些词？",
        "分级词库是可重建的：改 tools/build_wordbank.py 里的筛选规则，重新运行一次就行。"
        "也可以直接在「背单词 → 我的生词」里删除不想要的词。",
    ),
    (
        "我的数据在哪？会上传吗？",
        "全部在项目文件夹的 data 目录里：app.db 存学习记录、词库、错题，audio_cache 存生成的语音，"
        "settings.json 存设置。模型在本机跑，录音只在本机识别，不会上传到任何服务器。",
    ),
    (
        "想加自己的单词和文章？",
        "单词：手动添加（可以让 AI 补全音标和例句），或按 CSV 导入。"
        "文章：「精读听写 → 导入文章」粘贴任意英文，就能逐句精读和听写。",
    ),
    (
        "怎么练才最有效？",
        "入门阶段最大的障碍不是词汇量，是怕说错。所以别纠结语法，先把「敢开口」这件事做够。"
        "每天 5 轮对话 + 3 句跟读，坚持三周，变化会很明显。",
    ),
]

for question, answer in questions:
    with st.expander(question, icon=":material/help_outline:"):
        st.write(answer)

st.space("medium")

with st.container(border=True):
    st.markdown("### 一点学习建议")
    st.write(
        "这套工具刻意把纠错压到每轮一条，把中文解释放在折叠区，"
        "让你先习惯用英语表达，再来打磨准确度。错题本会自动攒下你说错的句子——"
        "那些句子才是你真正该花时间的地方。"
    )
    st.write(
        "如果某天实在不想学，就只做一件事：打开情景对话，说三句话。"
        "连续 21 天不中断，比一次学两小时有用得多。"
    )
    st.caption(
        f"当前水平：{level['label']} · 目标：{settings['goal_new_words']} 个新词 / "
        f"{settings['goal_pron']} 句跟读 / 天"
    )