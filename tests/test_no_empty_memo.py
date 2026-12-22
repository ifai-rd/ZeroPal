"""实机：本机小模型问什么都只调“记住”、不回答，还记下编的事；NPU 念“当前检测到你正在……”。"""
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
sys.path.insert(0, str(ROOT / "tests"))
from test_character_card import make_brain  # noqa: E402

from spiritpal.brain import REF_LEAD_RE, SYSTEM_TALK_RE, memo_fact, worth_memo  # noqa: E402
from spiritpal.config import load_persona  # noqa: E402
from spiritpal.llm import Chunk  # noqa: E402


class FakeLLM:
    provider = "ollama"
    tools_supported = True

    def __init__(self, first, second):
        self.replies, self.tools = [first, second], []

    def __getattr__(self, name):
        return lambda *a, **k: None

    def stream(self, msgs, tools=None, **k):
        self.tools.append([t["function"]["name"] for t in tools or []])
        yield self.replies[min(len(self.tools), 2) - 1]


def ask(text, first, second="【开心】本蛙最爱吃烤串，香得很。"):
    llm = FakeLLM(first, Chunk(text=second, done=True))
    b, spoken = make_brain(load_persona("naiwa"), llm)
    b._reply(text)
    t = time.time()
    while not spoken and time.time() - t < 5:
        time.sleep(0.05)
    return b, llm, " ".join(spoken)


MEMO = Chunk(tool_calls=[{"name": "remember", "arguments": {"fact": "玩家喜欢用截图来证明"}}], done=True)


def test_words():
    for s in ("记住我用双刀", "以后叫我老王", "我最喜欢用长剑", "我是新手", "别忘了提醒我"):
        assert worth_memo(s), s
    for s in ("你好呀", "我厉害不厉害", "最喜欢吃什么", "你喜欢我吗", "我喜欢什么？"):
        assert not worth_memo(s), s
    for s in ("当前检测到你正在与“魔渊”进行战斗。", "当前无法提供笑话，因网络异常，请稍后重试。", "根据现有资料，本小姐的饮食习惯暂未记录。",
              "根据资料，暂时无法提供与“讲个笑话”相关的内容。", "根据提供的资料，无法确定“你是谁”的具体信息。",
              "但根据上下文，可以推测你可能是在询问游戏中的角色。"):
        assert SYSTEM_TALK_RE.search(REF_LEAD_RE.sub("", s)), s
    assert REF_LEAD_RE.sub("", "根据资料，魔渊二阶段会跳劈。") == "魔渊二阶段会跳劈。"
    for s in ("这一下打得不错。", "再试一次，本蛙看着。", "本小姐当前心情不错。", "你当前血不多了，快喝药。"):
        assert not SYSTEM_TALK_RE.search(s), s


def test_only_memo():
    b, llm, said = ask("最喜欢吃什么", MEMO)
    assert "烤串" in said and "记住啦" not in said, said
    assert "remember" not in llm.tools[0] and b.memory.data["facts"] == [], (llm.tools, b.memory.data)
    b, llm, said = ask("记住我用双刀", MEMO)
    assert "remember" in llm.tools[0] and b.memory.data["facts"], llm.tools


def test_memo_matches_words():
    old = "玩家喜欢问奥瑞莉一些和游戏无关的问题，但总是用截图来证明"
    assert memo_fact("记住我用双刀", old) == "玩家说过：我用双刀"
    assert memo_fact("记住我用双刀", "玩家用双刀") == "玩家用双刀"
    assert memo_fact("我最喜欢用长剑", old) == "" and memo_fact("我最喜欢用长剑", "玩家喜欢长剑") == "玩家喜欢长剑"
    assert memo_fact("你记住了吗", old) == ""
    b, _, _ = ask("记住我用双刀", Chunk(text="【开心】好嘞，双刀是吧。", done=True))   # 模型嘴上答应、没调工具
    assert b.memory.data["facts"] == ["玩家说过：我用双刀"], b.memory.data["facts"]


def test_chat_no_web():
    """闲聊时模型要去查：不联网，没有对得上的就照常聊。"""
    asked = []
    call = Chunk(tool_calls=[{"name": "search_guide", "arguments": {"query": "讲个笑话"}}], done=True)
    llm = FakeLLM(call, Chunk(text="【开心】本蛙给你讲一个水塘的笑话。", done=True))
    b, spoken = make_brain(load_persona("naiwa"), llm)
    b._lookup_scored = lambda q, web=None, **k: asked.append(web) or ("影（2018 年电影）", False)
    b._reply("讲个笑话")
    t = time.time()
    while not spoken and time.time() - t < 5:
        time.sleep(0.05)
    assert asked == [False] and "水塘" in " ".join(spoken) and "攻略本" not in " ".join(spoken), (asked, spoken)


def test_bare_emote():
    _, _, said = ask("你好呀", Chunk(text="开心。本蛙今天精神得很。", done=True))
    assert "精神" in said and "开心" not in said, said


def test_system_talk_retry():
    _, llm, said = ask("讲个笑话", Chunk(text="当前无法提供笑话，因网络异常，请稍后重试。", done=True))
    assert "网络异常" not in said and "烤串" in said and len(llm.tools) == 2, said


if __name__ == "__main__":
    test_words()
    test_only_memo()
    test_memo_matches_words()
    test_chat_no_web()
    test_bare_emote()
    test_system_talk_retry()
    print("test_no_empty_memo OK")
