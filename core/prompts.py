"""提示词与输出结构。

这里是整个软件“教得好不好”的关键位置：
* 严格限制句子长度和词汇量，保证入门者听得懂、跟得上；
* 每轮只纠一个最重要的错误，避免一次改太多打击信心；
* 全部用结构化 JSON 返回，界面才能稳定地渲染纠错卡、新词、评分。
"""

from __future__ import annotations

from .config import level_info
from .catalog import (  # noqa: E402
    INTERVIEW_DESC,
    INTERVIEW_MAP,
    INTERVIEW_TAGS,
    INTERVIEW_TYPES,
    SCENE_DESC,
    SCENE_MAP,
    SCENE_TAGS,
    SCENES,
    interview_icon,
    scene_icon,
)

# --------------------------------------------------------------------------- #
# 场景与面试类型来自 content/scenes.json 与 content/interviews.json，
# 由 core/catalog.py 载入（扩充内容不用改代码）。


# --------------------------------------------------------------------------- #
# JSON Schema
# --------------------------------------------------------------------------- #
CONVERSATION_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "reply_cn": {"type": "string"},
        "hint_en": {"type": "string"},
        "new_words": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "word": {"type": "string"},
                    "meaning_cn": {"type": "string"},
                },
                "required": ["word", "meaning_cn"],
            },
        },
    },
    "required": ["reply", "reply_cn", "hint_en", "new_words"],
}

CORRECTION_SCHEMA = {
    "type": "object",
    "properties": {
        "has_issue": {"type": "boolean"},
        "better": {"type": "string"},
        "explanation": {"type": "string"},
        "category": {
            "type": "string",
            "enum": ["grammar", "word_choice", "naturalness", "none"],
        },
    },
    "required": ["has_issue", "better", "explanation", "category"],
}

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer"},
        "good_points": {"type": "array", "items": {"type": "string"}},
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "original": {"type": "string"},
                    "better": {"type": "string"},
                    "why": {"type": "string"},
                },
                "required": ["original", "better", "why"],
            },
        },
        "next_steps": {"type": "array", "items": {"type": "string"}},
        "encouragement": {"type": "string"},
    },
    "required": ["score", "good_points", "issues", "next_steps", "encouragement"],
}

PRONUNCIATION_SCHEMA = {
    "type": "object",
    "properties": {
        "summary_cn": {"type": "string"},
        "fixes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "word": {"type": "string"},
                    "tip_cn": {"type": "string"},
                },
                "required": ["word", "tip_cn"],
            },
        },
        "drill": {
            "type": "object",
            "properties": {
                "sentence": {"type": "string"},
                "focus_cn": {"type": "string"},
            },
            "required": ["sentence", "focus_cn"],
        },
    },
    "required": ["summary_cn", "fixes", "drill"],
}

WORD_SCHEMA = {
    "type": "object",
    "properties": {
        "word": {"type": "string"},
        "phonetic": {"type": "string"},
        "pos": {"type": "string"},
        "meaning_cn": {"type": "string"},
        "example_en": {"type": "string"},
        "example_cn": {"type": "string"},
        "collocations": {"type": "array", "items": {"type": "string"}},
        "distractors": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "word",
        "phonetic",
        "pos",
        "meaning_cn",
        "example_en",
        "example_cn",
        "collocations",
        "distractors",
    ],
}

WORDLIST_SCHEMA = {
    "type": "object",
    "properties": {
        "words": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "word": {"type": "string"},
                    "phonetic": {"type": "string"},
                    "pos": {"type": "string"},
                    "meaning_cn": {"type": "string"},
                    "example_en": {"type": "string"},
                    "example_cn": {"type": "string"},
                },
                "required": ["word", "phonetic", "pos", "meaning_cn", "example_en", "example_cn"],
            },
        }
    },
    "required": ["words"],
}

READING_SCHEMA = {
    "type": "object",
    "properties": {
        "translation_cn": {"type": "string"},
        "grammar": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "point": {"type": "string"},
                    "explain_cn": {"type": "string"},
                },
                "required": ["point", "explain_cn"],
            },
        },
        "key_words": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "word": {"type": "string"},
                    "phonetic": {"type": "string"},
                    "meaning_cn": {"type": "string"},
                },
                "required": ["word", "phonetic", "meaning_cn"],
            },
        },
        "paraphrase": {"type": "string"},
        "question_en": {"type": "string"},
    },
    "required": ["translation_cn", "grammar", "key_words", "paraphrase", "question_en"],
}

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "comment_cn": {"type": "string"},
        "scores": {
            "type": "object",
            "properties": {
                "fluency": {"type": "integer"},
                "grammar": {"type": "integer"},
                "vocabulary": {"type": "integer"},
                "content": {"type": "integer"},
            },
            "required": ["fluency", "grammar", "vocabulary", "content"],
        },
        "better_version": {"type": "string"},
        "key_points": {"type": "array", "items": {"type": "string"}},
        "follow_up": {"type": "string"},
    },
    "required": ["comment_cn", "scores", "better_version", "key_points", "follow_up"],
}


# --------------------------------------------------------------------------- #
# 通用约束
# --------------------------------------------------------------------------- #
def _level_block(level: str, show_cn: bool) -> str:
    info = level_info(level)
    chinese = (
        "学员的中文说明可以写，帮助他理解。"
        if show_cn
        else "不要输出中文（除非字段明确要求中文），让学员尽量泡在英文里。"
    )
    return f"""【学员水平】{info["label"]}（{info["desc"]}）
【语言难度】{info["prompt"]}
{chinese}
【硬性要求】
1. 只用英文里最常见、最实用的表达，不要用生僻词、不要用长难句。
2. 每条回复的英文部分控制在 1-2 句，能用一个词回答就用一个词。
3. 不要输出 Markdown、不要用表情符号、不要在正文里写编号。
4. 严格按给定 JSON 结构输出，字段一个都不能少，不要加额外字段。"""


JSON_REMINDER = "只输出一个合法 JSON 对象，不要任何解释文字，不要加 ```json 代码块。"


# --------------------------------------------------------------------------- #
# 情景对话
# --------------------------------------------------------------------------- #
def conversation_intro(scene: dict, level: str, show_cn: bool) -> dict:
    """开场白：不经过模型，直接用场景里准备好的句子，省一次调用也更快。"""
    first = scene["starters"][0]
    return {
        "reply": first,
        "reply_cn": "",
        "is_correct": True,
        "correction": {
            "has_issue": False,
            "original": "",
            "better": "",
            "explanation": "",
            "category": "none",
        },
        "new_words": [],
        "hint_cn": "你可以这样说：" + " / ".join(scene["phrases"][:2]),
    }


def conversation_system(scene: dict, level: str, show_cn: bool) -> str:
    """第一遍：只管以角色身份回话，输出紧凑，模型不容易跑偏。"""
    my_role = scene.get("role") or "对话伙伴"
    their_role = scene.get("learner") or "学习者"
    info = level_info(level)
    chinese = "reply_cn 用自然的中文翻译。" if show_cn else "reply_cn 也请填英文原文。"
    return f"""你正在扮演「{my_role}」，和一位英语初学者做情景对话（{scene["name"]}）。

【场景】{scene["brief"]}
【谁是谁】你说的话永远站在「{my_role}」这一方；学员说的话站在「{their_role}」那一方。
绝对不要重复学员的话，绝对不要替学员说话。

【示例】
学员说：I want a coffee.
错误 reply：Can I get a coffee?      ← 这是顾客说的，你说了就穿帮了
正确 reply：Sure! Would you like it hot or iced?

学员问：How much is the rent?
错误 reply：What about the rent?     ← 把学员的问题抛回去了，等于没回答
正确 reply：It's eight hundred a month, bills included. Anything else?

【记住】学员提问时，你要**回答这个问题**；学员陈述时，你要顺着他往下问。

【语言难度】{info["prompt"]}

【这一轮只做三件事】
1. reply：以「{my_role}」身份回应，1-2 句，总共不超过 {info["max_sentence_words"]} 个词，
   **必须是一个问句结尾**（最后一个字符是 ?），把话头交还给学员。
2. reply_cn：{chinese}
3. hint_en：给学员一句**完整的**英文回答示例，3-6 个词，可以直接照抄，例如
   "Hot, please." / "Yes, I would like some water." 不要只给一个单词。
4. new_words：从你的 reply 里挑 0-2 个初学者可能不认识的词，给英文和中文意思；
   没有就给空数组，不要硬凑。

【注意】学员点单或提问时常说 Can I get...? / I would like...? / How much...? 这些话，
是**学员那一方**说的，你作为「{my_role}」不要原样搬用。

【你自己的英文也必须是正确的】
* 用完整简单句，不要省略主语或 be 动词（写 Which direction are you going?，
  不要写 Which direction you going?）。
* 写完后自己检查一遍：冠词（a/the）、be 动词、主谓一致。宁可短，不要错。
* 学员会照着你的句子学，你的错误会被学走。

{JSON_REMINDER}"""


def correction_system(level: str) -> str:
    """第二遍：只挑错。任务越单一，7B 模型越靠谱。"""
    return f"""你是一位英语老师，只做一件事：检查一位中国初学者说的**一句英文**。

{_level_block(level, True)}

【只按这 5 类检查，一次只改最重要的一处，其他小问题放过】
1. 主谓一致：my throat hurts（不是 hurt）、he likes（不是 like）
2. 时态：yesterday I went（不是 go）、I have lived（不是 live）
3. 可数名词与冠词：a coffee / two books / some water
4. 介词搭配：listen to music、wait for me、arrive at the station
5. 中式表达：very like → really like、open the light → turn on the light

【这些不算错误，不要改】
* 英美用词差异：on holiday / on vacation、lift / elevator、flat / apartment
* 口语里常见的省略和缩略：gonna、I'd rather、Kind of
* 完全正确的句子。宁可放过，也不要为了改而改。

【示例】
学员：He go to school every day.
输出：{{"has_issue":true,"better":"He goes to school every day.","explanation":"主语 he 是第三人称单数，动词要加 s。","category":"grammar"}}

学员：Can I have the bill, please?
输出：{{"has_issue":false,"better":"Can I have the bill, please?","explanation":"","category":"none"}}

【输出字段】
* better：把学员这句话改得更正确/更自然。**如果本来就没问题，把原句原样填进 better。**
* explanation：中文，一句话说清为什么这么改；没问题就填空字符串。
* category：grammar / word_choice / naturalness / none 四选一。

{JSON_REMINDER}"""


def conversation_messages(system: str, history: list[dict], user_text: str) -> list[dict]:
    messages = [{"role": "system", "content": system}]
    for turn in history[-8:]:
        role = "user" if turn.get("role") == "user" else "assistant"
        content = turn.get("content_en", "")
        if content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_text})
    return messages


def summary_system(scene: dict, level: str) -> str:
    return f"""你是一位英语口语老师，正在给学员做「{scene["name"]}」对话后的复盘。

{_level_block(level, True)}

【复盘要求】
1. score：这次对话的综合表现，0-100 的整数，标准要符合学员的实际水平，不要一味给高分；
2. good_points：2-3 条做得好的地方，用中文，要具体（引用他说过的句子）；
3. issues：2-3 条最需要改的问题，每条给 original（他说的）、better（更好的说法）、why（中文原因）；
4. next_steps：2-3 条下次练习的具体动作，比如“练习 Can I get... 句型”；
5. encouragement：一句中文鼓励，真诚、具体，不要空话。

{JSON_REMINDER}"""


# --------------------------------------------------------------------------- #
# 发音点评
# --------------------------------------------------------------------------- #
def pronunciation_system(level: str) -> str:
    return f"""你是一位发音教练，专门帮中文母语的英语学习者纠音。

{_level_block(level, True)}

【输入】标准句子、学员实际读出来的识别结果、逐词对错、系统检测到的发音问题。
【你要做的】
1. summary_cn：一句中文总评，先肯定做得好的地方；
2. fixes：针对真正读错的词，给最多 3 条中文发音建议，要说清楚“舌头/嘴唇怎么放”，不要只说“多练习”；
3. drill：给一个 5-8 个词的小练习句，专门练这个音，再用中文说明重点。

{JSON_REMINDER}"""


def pronunciation_messages(payload: dict) -> list[dict]:
    lines = [
        f"标准句子：{payload['target']}",
        f"识别结果：{payload.get('heard') or '（没识别到）'}",
        f"总评分数：{payload.get('score')}",
        "逐词对照：" + "、".join(
            f"{item['word']}({'对' if item['status'] == 'ok' else ('漏读' if item['status'] == 'missed' else '读错')})"
            for item in payload.get("words", [])
        ),
    ]
    if payload.get("tips"):
        lines.append(
            "系统检测到的问题：" + "；".join(f"{tip['issue']}（{tip['word']}）" for tip in payload["tips"])
        )
    return [
        {"role": "system", "content": pronunciation_system(payload.get("level", "A1"))},
        {"role": "user", "content": "\n".join(lines)},
    ]


# --------------------------------------------------------------------------- #
# 面试
# --------------------------------------------------------------------------- #
def interview_system(kind: dict, level: str, question: str, asked: int, total: int) -> str:
    return f"""你是一位英语口语面试官，正在进行「{kind["name"]}」。

【你的角色】{kind["brief"]}
【当前题目】（第 {asked}/{total} 题）{question}

【谁的话是谁的】题目是你问的，下面的内容全部是**学员的回答**。
comment_cn、scores、better_version、key_points 都是针对学员的回答，不要点评你自己问的问题。

{_level_block(level, True)}

【你要做的】
1. comment_cn：先用一句中文点评学员这句回答（具体指出好在哪里、问题在哪里）；
2. scores：给四项打分，fluency（流利度）、grammar（语法）、vocabulary（词汇）、content（内容），每项 0-100 的整数，按学员水平评分，不要虚高；
3. better_version：把学员的回答改写成一条可以直接背下来的参考答案，长度控制在 {level_info(level)["max_sentence_words"] * 3} 个词以内，用词要贴合学员水平；
4. key_points：2-3 条中文提示，告诉他这道题应该覆盖哪些要点；
5. follow_up：如果这道题值得追问，就给一个简短的英文追问；否则返回空字符串。

{JSON_REMINDER}"""


def interview_report_system(kind: dict, level: str) -> str:
    return f"""你是一位英语口语考官，已经完成「{kind["name"]}」的全部提问，现在要写一份评估报告。

{_level_block(level, True)}

【报告要求】
1. score：总分 0-100 的整数；
2. good_points：2-3 条具体优点（引用学员的原话）；
3. issues：2-3 条最影响分数的问题，给 original / better / why；
4. next_steps：3 条可以马上开始的训练动作；
5. encouragement：一句真诚的中文鼓励。

{JSON_REMINDER}"""


# --------------------------------------------------------------------------- #
# 词汇
# --------------------------------------------------------------------------- #
def word_system() -> str:
    return f"""你是一位英语词汇老师，正在给中文母语的入门学习者做单词卡。

【要求】
1. phonetic：标准美式音标，写在斜杠里，例如 /ˈkɒfi/；
2. pos：词性缩写，例如 n. / v. / adj. / adv.；
3. meaning_cn：一句最常用的中文释义，不要罗列太多义项；
4. example_en：一个 8-12 个词的简单例句，必须体现这个词的常见用法；
5. example_cn：例句的中文翻译；
6. collocations：2-3 个常见搭配，例如 "make coffee"；
7. distractors：3 个错误的中文释义，用来做选择题，必须和正确答案不同、但看起来又有点合理。

{JSON_REMINDER}"""


def wordlist_system(theme: str, level: str, count: int) -> str:
    return f"""你是一位英语词汇老师，要为中文母语的入门学习者整理一份「{theme}」主题词表，共 {count} 个词。

{_level_block(level, True)}

【要求】
1. 按使用频率从高到低排序，优先选日常真正用得上的词；
2. 不要出现重复词；
3. phonetic 用标准美式音标，写在斜杠里；
4. example_en 必须是 8-12 个词的简单句，且用到这个词；
5. example_cn 是对应中文翻译。

{JSON_REMINDER}"""


# --------------------------------------------------------------------------- #
# 精读
# --------------------------------------------------------------------------- #
def reading_system(level: str) -> str:
    return f"""你是一位英语精读老师，正在帮中文母语的学员逐句拆解一段英文。

{_level_block(level, True)}

【要求】
1. translation_cn：这句的自然中文翻译，不要直译腔；
2. grammar：2-3 个值得讲的语法点，point 用英文术语（可以带中文），explain_cn 用中文讲清楚；
3. key_words：2-4 个值得记的词，给音标和中文意思；
4. paraphrase：用更简单的话把这个句子重说一遍（英文，适合学员水平）；
5. question_en：就这句话提一个简单的英文理解题，用来检验学员是否看懂。

{JSON_REMINDER}"""


def dictation_system(level: str) -> str:
    return f"""你是一位英语听写老师。学员刚刚听写了一句英文，请你指出问题。

{_level_block(level, True)}

【要求】
1. 指出听错或漏掉的词，用中文说明为什么容易听错（连读、弱读、同音词等）；
2. 给出一句和这个错误相关的提醒，帮助他下次听清。

用自然段的中文回答，不超过 120 字，不要用 Markdown。"""

# --------------------------------------------------------------------------- #
# 自由聊天（不扮演角色，纯口语陪练）
# --------------------------------------------------------------------------- #
FREE_TALK_TOPICS: list[dict] = [
    {
        "id": "daily",
        "name": "今天过得怎么样",
        "starter": "Hey! How was your day today?",
        "hint": "说一件今天发生的小事就行，比如吃了什么、见了谁。",
    },
    {
        "id": "weekend",
        "name": "周末计划",
        "starter": "The weekend is coming. Do you have any plans?",
        "hint": "说说你想做什么，哪怕只是在家躺着。",
    },
    {
        "id": "work",
        "name": "工作与学习",
        "starter": "How is your work or school going these days?",
        "hint": "一句近况 + 一句感受。",
    },
    {
        "id": "hobby",
        "name": "兴趣爱好",
        "starter": "What do you like to do when you have free time?",
        "hint": "说出爱好，再补一句为什么喜欢。",
    },
    {
        "id": "food",
        "name": "吃吃喝喝",
        "starter": "What did you eat today? Anything good?",
        "hint": "用 I had... / I ate... 说一样吃的。",
    },
    {
        "id": "travel",
        "name": "旅行与城市",
        "starter": "Have you travelled anywhere interesting before?",
        "hint": "去过哪里、印象最深的是什么。",
    },
    {
        "id": "random",
        "name": "随便聊",
        "starter": "What is on your mind today?",
        "hint": "想到什么说什么，越放松越好。",
    },
]


def free_talk_system(
    level: str,
    topic: dict,
    target_words: list[dict] | None = None,
    show_cn: bool = True,
) -> str:
    """自由聊天的系统提示：像朋友聊天，不是角色扮演。"""
    info = level_info(level)
    chinese = "reply_cn 用自然的中文翻译。" if show_cn else "reply_cn 也请填英文原文。"

    words_block = ""
    if target_words:
        listing = "、".join(
            f"{item['word']}（{item.get('meaning', '')}）" for item in target_words[:8]
        )
        words_block = f"""
【今天的词】{listing}
请在 reply 里自然用上其中 1-2 个（口语里真的会这么用的那种用法，不要为了塞词把句子写别扭），
然后用一个问题，引导学员自己说出**另一个**目标词。
学员用上了几个，系统会自己统计，你不用点评。
"""

    return f"""你是一位英语母语者朋友，正在和一位中国学习者自由聊天（不是角色扮演，你就是你自己）。

【话题】{topic["name"]}
【目标】让学员愿意开口、越说越多。你负责接话、追问、提供话题，不负责讲课。

{words_block}
【语言难度】{info["prompt"]}

【这一轮只做四件事】
1. reply：1-2 句自然的口语回应，总词数不超过 {info["max_sentence_words"]}，**必须以问句结尾**
   （最后一个字符是 ?），把话头交还给学员。像朋友聊天，不要长篇大论，也不要总结陈词。
2. reply_cn：{chinese}
3. hint_en：给学员一句可以直接照抄的英文回答示例，4-8 个词，例如 "I had noodles with my brother."
4. new_words：从你的 reply 里挑 0-2 个初学者可能不认识的词；没有就给空数组，不要硬凑。

【不要做的事】
* 不要纠正学员的语法错误（有另一道工序专门处理，你纠正会打断聊天节奏）
* 不要用中文说话
* 不要一次问两个问题
* 不要重复学员说过的话

{JSON_REMINDER}"""