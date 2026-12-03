"""合并手写跟读句库与模型生成的句子，写出 content/sentences.json。

手写部分保证发音标签准确、句子真的日常可用；生成的只保留标签校验通过的。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CONTENT = BASE / "content"
GENERATED = BASE / ".cache" / "gen_sentences_ok.json"

# (level, focus, 英文, 中文)
HANDWRITTEN: list[tuple[str, str, str, str]] = [
    # 日常寒暄
    ("A1", "日常寒暄", "Good morning! How's it going today?", "早上好，今天过得怎么样？"),
    ("A1", "日常寒暄", "Hi, nice to see you again.", "嗨，很高兴又见到你。"),
    ("A1", "日常寒暄", "How was your weekend?", "你周末过得怎么样？"),
    ("A1", "日常寒暄", "I'm doing well, thanks. And you?", "我挺好的，谢谢。你呢？"),
    ("A1", "日常寒暄", "It's a lovely day, isn't it?", "今天天气真好，是吧？"),
    ("A1", "日常寒暄", "See you tomorrow. Take care!", "明天见，保重！"),
    ("A1", "日常寒暄", "How is your family doing?", "你家人怎么样？"),
    ("A1", "日常寒暄", "Have a good day at work.", "今天上班顺利。"),
    ("A1", "日常寒暄", "Sorry I'm a little late.", "抱歉我有点迟到了。"),
    ("A2", "日常寒暄", "Long time no see. How have you been?", "好久不见，你最近怎么样？"),
    ("A2", "日常寒暄", "What have you been up to?", "你最近在忙什么？"),
    ("A2", "日常寒暄", "I just got back from a trip.", "我刚旅行回来。"),
    ("A2", "日常寒暄", "That sounds great. Tell me more.", "听起来不错，多说点。"),
    ("A2", "日常寒暄", "Let's catch up over coffee sometime.", "我们找个时间喝咖啡聊聊。"),
    ("A2", "日常寒暄", "I'm sorry, I didn't catch that.", "抱歉，我没听清。"),
    ("A2", "日常寒暄", "Could you say that again, please?", "你能再说一遍吗？"),
    # 点餐购物
    ("A1", "点餐购物", "Can I get a large coffee, please?", "请给我一杯大杯咖啡好吗？"),
    ("A1", "点餐购物", "I'd like a table for two.", "我想要一张两人桌。"),
    ("A1", "点餐购物", "What do you recommend?", "你推荐什么？"),
    ("A1", "点餐购物", "Could I have the bill, please?", "可以给我账单吗？"),
    ("A2", "点餐购物", "Do you have this in a medium?", "这个有中号吗？"),
    ("A2", "点餐购物", "Can I try this on?", "我可以试穿吗？"),
    ("A1", "点餐购物", "How much does this cost?", "这个多少钱？"),
    ("A1", "点餐购物", "Do you take cards?", "你们能刷卡吗？"),
    ("A1", "点餐购物", "I'll take this one, thanks.", "我要这个，谢谢。"),
    ("A2", "点餐购物", "Could I get a receipt?", "能给我一张收据吗？"),
    ("A2", "点餐购物", "Is there anything cheaper?", "有便宜一点的吗？"),
    ("A2", "点餐购物", "I'd like to return this, please.", "我想退一下这个。"),
    ("A1", "点餐购物", "Can I have it to go?", "可以打包带走吗？"),
    ("A1", "点餐购物", "No onions, please.", "不要洋葱，谢谢。"),
    ("A1", "点餐购物", "Just a glass of water for me.", "给我一杯水就好。"),
    ("A1", "点餐购物", "Keep the change.", "零钱不用找了。"),
    # 出行
    ("A1", "出行", "Excuse me, how do I get to the station?", "打扰一下，车站怎么走？"),
    ("A1", "出行", "Is it far from here?", "离这里远吗？"),
    ("A2", "出行", "Could you take me to the airport?", "能送我去机场吗？"),
    ("A2", "出行", "How long does it take to get there?", "到那儿要多久？"),
    ("A2", "出行", "Which line goes downtown?", "哪条线去市中心？"),
    ("A2", "出行", "I need a ticket to the city center.", "我要一张到市中心的票。"),
    ("A2", "出行", "Does this bus stop at the hospital?", "这趟车停医院吗？"),
    ("A2", "出行", "I think I've taken a wrong turn.", "我好像走错路了。"),
    ("A2", "出行", "Could you pull over here, please?", "能在这儿停一下吗？"),
    ("A2", "出行", "What time does the next train leave?", "下一班火车几点开？"),
    ("A2", "出行", "Where do I check in?", "在哪里办登机？"),
    ("A2", "出行", "I have one bag to check.", "我有一件行李要托运。"),
    ("A1", "出行", "Is this seat taken?", "这个位子有人吗？"),
    ("A2", "出行", "How do I get to gate twelve?", "12 号登机口怎么走？"),
    # 工作沟通
    ("A2", "工作沟通", "I'm working on the report right now.", "我现在正在做那份报告。"),
    ("A1", "工作沟通", "Can we meet at three tomorrow?", "我们明天三点见可以吗？"),
    ("A2", "工作沟通", "I'll send it to you by five.", "我五点前发给你。"),
    ("A2", "工作沟通", "Sorry, I'm swamped this week.", "抱歉，我这周忙疯了。"),
    ("A2", "工作沟通", "Could you take a look at this?", "你能看一下这个吗？"),
    ("B1", "工作沟通", "Let me get back to you on that.", "这个我回头答复你。"),
    ("B1", "工作沟通", "I'm blocked on the design review.", "我卡在设计评审这儿了。"),
    ("A2", "工作沟通", "Can I ask a quick question?", "我能问个小问题吗？"),
    ("A2", "工作沟通", "That sounds good to me.", "我觉得可以。"),
    ("A2", "工作沟通", "I'll follow up by email.", "我邮件跟进。"),
    ("A2", "工作沟通", "Could we push the meeting to Friday?", "会议能推到周五吗？"),
    ("A2", "工作沟通", "Let me share my screen.", "我共享一下屏幕。"),
    ("A2", "工作沟通", "Sorry, you're on mute.", "不好意思，你静音了。"),
    ("A2", "工作沟通", "I'll take care of it today.", "我今天处理掉。"),
    # 表达感受
    ("A1", "表达感受", "I'm really tired today.", "我今天真的很累。"),
    ("A1", "表达感受", "I'm so hungry I could eat anything.", "我饿得什么都能吃。"),
    ("A2", "表达感受", "That made my day.", "这让我开心了一整天。"),
    ("A2", "表达感受", "I'm a bit nervous about the test.", "我对考试有点紧张。"),
    ("A1", "表达感受", "I feel much better now.", "我现在感觉好多了。"),
    ("A1", "表达感受", "This is really good.", "这个真好吃。"),
    ("A2", "表达感受", "I'm not sure about that.", "这个我不太确定。"),
    ("A2", "表达感受", "I'm really looking forward to it.", "我真的很期待。"),
    ("A2", "表达感受", "I feel a little down today.", "我今天有点低落。"),
    ("A2", "表达感受", "That's such a relief.", "那我就放心了。"),
    ("A1", "表达感受", "I'm so happy for you.", "我真为你高兴。"),
    ("A1", "表达感受", "I'm freezing. Let's go inside.", "我快冻死了，我们进去吧。"),
    # 请求与建议
    ("A2", "请求与建议", "Could you give me a hand with this?", "这个能帮我一下吗？"),
    ("A2", "请求与建议", "Would you mind opening the window?", "你介意开一下窗吗？"),
    ("A2", "请求与建议", "Do you mind if I sit here?", "我坐这儿行吗？"),
    ("A2", "请求与建议", "Why don't we try again tomorrow?", "我们明天再试一次怎么样？"),
    ("A1", "请求与建议", "You should get some rest.", "你应该休息一下。"),
    ("B1", "请求与建议", "Have you thought about asking her?", "你有没有想过问问她？"),
    ("A2", "请求与建议", "Maybe we could meet earlier.", "也许我们可以早点见。"),
    ("A2", "请求与建议", "I'd suggest booking a table first.", "我建议先订位。"),
    ("A2", "请求与建议", "Could you slow down a bit?", "你能说慢一点吗？"),
    ("A2", "请求与建议", "Could you write that down for me?", "你能帮我写下来吗？"),
    ("A2", "请求与建议", "Let me know if you need anything.", "需要什么就告诉我。"),
    ("B1", "请求与建议", "Any chance you could help me?", "有没有可能帮我一下？"),
    # 面试
    ("B1", "面试常用", "Thanks for taking the time to meet me.", "谢谢您抽时间见我。"),
    ("A2", "面试常用", "I have two years of experience in this field.", "我在这个领域有两年经验。"),
    ("A2", "面试常用", "My strength is solving problems quickly.", "我的优势是解决题快。"),
    ("A1", "面试常用", "I work well in a team.", "我团队合作得不错。"),
    ("A2", "面试常用", "I'd like to know more about the role.", "我想多了解一下这个岗位。"),
    ("B1", "面试常用", "Could you tell me about the team?", "能介绍一下团队吗？"),
    ("B1", "面试常用", "I'm looking for a new challenge.", "我想找一个新挑战。"),
    ("A2", "面试常用", "I can start from next Monday.", "我下周一可以入职。"),
    ("B1", "面试常用", "That's a good question. Let me think.", "这个问题很好，让我想想。"),
    ("A2", "面试常用", "Thanks for your time today.", "谢谢您今天的时间。"),
    # 电话线上
    ("A2", "电话与线上", "Hello, this is Wei speaking.", "你好，我是伟。"),
    ("A2", "电话与线上", "Could I speak to Anna, please?", "请问安娜在吗？"),
    ("A2", "电话与线上", "Can I call you back in ten minutes?", "我十分钟后打给你好吗？"),
    ("A2", "电话与线上", "Sorry, you're breaking up.", "不好意思，你那边断断续续的。"),
    ("A1", "电话与线上", "Can you hear me now?", "现在能听到吗？"),
    ("A2", "电话与线上", "Could you hold on a second?", "能稍等一下吗？"),
    ("B1", "电话与线上", "I'm calling about the job posting.", "我是来问招聘的事的。"),
    ("A1", "电话与线上", "Thanks for calling. Have a good day.", "谢谢来电，祝你愉快。"),
    # 音素专项
    ("A2", "th 音", "Thank you for thinking of me.", "谢谢你想到我。"),
    ("A2", "th 音", "I think this is the third time.", "我觉得这是第三次了。"),
    ("A2", "th 音", "They both went through the tunnel.", "他们俩都穿过了隧道。"),
    ("A2", "th 音", "Is that the thing you were looking for?", "那是你要找的东西吗？"),
    ("A1", "th 音", "My brother is three years older.", "我哥哥比我大三岁。"),
    ("A2", "th 音", "The weather is better this Thursday.", "这周四天气好些。"),
    ("A2", "r 音", "Red roses grow in our garden.", "红玫瑰长在我们花园里。"),
    ("A2", "r 音", "Please read the report right now.", "请现在就念那份报告。"),
    ("B1", "r 音", "She really enjoys running in the rain.", "她真的很喜欢雨中跑步。"),
    ("A2", "r 音", "Remember to bring your umbrella.", "记得带伞。"),
    ("A2", "r 音", "The river runs around the village.", "这条河绕过村子。"),
    ("A1", "l 音", "Look at the little blue ball.", "看那个蓝色的小球。"),
    ("A1", "l 音", "I'll call you later, Lily.", "丽丽，我晚点打给你。"),
    ("A2", "l 音", "The long line moved slowly.", "长长的队伍慢慢移动。"),
    ("A1", "l 音", "Please fill the glass with water.", "请把杯子倒满水。"),
    ("A2", "l 音", "Lily loves listening to light music.", "丽丽喜欢听轻音乐。"),
    ("A2", "v / w 对比", "We want to visit a very big villa.", "我们想参观一栋很大的别墅。"),
    ("A2", "v / w 对比", "Victor will wait by the window.", "维克托会在窗边等。"),
    ("A2", "v / w 对比", "Everyone waved when the van arrived.", "面包车到时大家都挥手。"),
    ("A2", "v / w 对比", "Have a wonderful weekend with your family.", "和家人过个愉快的周末。"),
    ("A2", "v / w 对比", "The wind was very strong last night.", "昨晚风很大。"),
    ("A2", "短音 i 与长音 iː", "This ship is full of sheep.", "这艘船上装满了羊。"),
    ("A1", "短音 i 与长音 iː", "Please sit in that green seat.", "请坐那个绿座位。"),
    ("A2", "短音 i 与长音 iː", "I live here, but I leave at six.", "我住这儿，但六点就走。"),
    ("A2", "短音 i 与长音 iː", "Fill the cup before you feel thirsty.", "渴之前先把杯子倒满。"),
    ("A2", "短音 i 与长音 iː", "Did you see the big league game?", "你看那场大联盟比赛了吗？"),
    ("A2", "词尾 -s / -es", "She likes books, cats, and flowers.", "她喜欢书、猫和花。"),
    ("A2", "词尾 -s / -es", "He watches games and washes dishes.", "他看比赛、洗碗。"),
    ("A2", "词尾 -s / -es", "The buses stop near the offices.", "公交停在办公楼附近。"),
    ("A1", "词尾 -s / -es", "My friends bring snacks and drinks.", "我朋友带了零食和饮料。"),
    ("A2", "-ed 结尾", "We worked and played all day.", "我们工作、玩了一整天。"),
    ("A2", "-ed 结尾", "She wanted to rest after the trip.", "旅行后她想休息。"),
    ("A2", "-ed 结尾", "They laughed and talked for hours.", "他们笑了聊了好几个小时。"),
    ("B1", "-ed 结尾", "I finished, checked, and sent the report.", "我完成、检查并发送了报告。"),
    ("A2", "-tion / -sion", "The station is next to the information desk.", "车站在问讯台旁边。"),
    ("A2", "-tion / -sion", "This decision needs more discussion.", "这个决定需要更多讨论。"),
    ("A2", "-tion / -sion", "Her explanation was very clear.", "她的解释很清楚。"),
    ("A2", "-tion / -sion", "The television is on in the living room.", "客厅的电视开着。"),
    ("A2", "词尾 l 与 -ng", "Sing a song while you walk along the river.", "沿河走的时候唱首歌。"),
    ("A2", "词尾 l 与 -ng", "The long string is hanging from the ceiling.", "长长的绳子从天花板垂下来。"),
    ("A1", "词尾 l 与 -ng", "Spring is my favorite season.", "春天是我最喜欢的季节。"),
    ("A2", "词尾 l 与 -ng", "Nothing is wrong with a little singing.", "唱唱歌没什么不好。"),
]


def main() -> int:
    generated: list[dict] = []
    if GENERATED.exists():
        generated = json.loads(GENERATED.read_text(encoding="utf-8"))

    merged: list[dict] = []
    seen: set[str] = set()

    for level, focus, text, cn in HANDWRITTEN:
        key = text.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        merged.append({"text": text, "cn": cn, "focus": focus, "level": level})

    for item in generated:
        key = item["text"].strip().lower()
        if key in seen:
            continue
        seen.add(key)
        merged.append(
            {
                "text": item["text"],
                "cn": item["cn"],
                "focus": item.get("focus", "日常寒暄"),
                "level": item.get("level", "A2"),
            }
        )

    # 音素专项排在前面，日常句在后面，方便按重点挑
    order = {
        "th 音": 0, "r 音": 1, "l 音": 2, "v / w 对比": 3, "短音 i 与长音 iː": 4,
        "-ed 结尾": 5, "词尾 -s / -es": 6, "-tion / -sion": 7, "词尾 l 与 -ng": 8,
        "连读": 9, "弱读": 10,
    }
    merged.sort(key=lambda item: (order.get(item["focus"], 50), item["level"], item["text"]))

    path = CONTENT / "sentences.json"
    path.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")

    from collections import Counter

    print(f"写出 {len(merged)} 句 → {path}")
    print("  音素:", Counter(item["focus"] for item in merged if order.get(item["focus"], 50) < 50))
    print("  日常:", Counter(item["focus"] for item in merged if order.get(item["focus"], 50) >= 50))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())