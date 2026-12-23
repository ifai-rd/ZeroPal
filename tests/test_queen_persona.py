"""小动物模型·女王：必须叫“主人”。第一次没叫提醒，第二次没叫罢工（不教、不鼓励、只阴阳），
叫了“主人”并服软才恢复，先阴阳一句。没有这条规则的角色完全不受影响。"""
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(HERE.parent / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
sys.path.insert(0, str(HERE.parent / "tools"))
from spiritpal.address_rule import AddressRule  # noqa: E402
from spiritpal.config import load_persona as _load  # noqa: E402


def load_persona(key):
    """称呼规则默认关着（12-23），这里都按勾上“女王性格”来测。"""
    p = _load(key)
    if key == "queen":
        p.data["traits"] = [*p.data["traits"], "女王性格"]
    return p


def test_persona_loads():
    p = load_persona("queen")
    assert p.name == "奥瑞莉" and p.names["call"] == "仆人" and p.names["me"] == "本小姐"
    assert p.get("look", "skin") == "ayin" and p.get("look", "buddy") == "Aurelia"
    assert "主人" in p.get("address_rule", "required") and "女王" in p.get("address_rule", "required")
    sp = p.system_prompt
    for w in ("护短", "教得好", "复盘", "听好了，我只说一遍", "这是命令，不是建议", "允许你崇拜我", "绝不撒娇"):
        assert w in sp, w


def test_rule_state_machine():
    """称呼只是性格，不是门槛。没叫只嘟囔一句再照常回答；接着聊的不挑；只有明着顶嘴才闹脾气。"""
    r = AddressRule.from_persona(load_persona("queen"))
    assert r.on_user("主人，这个 Boss 怎么打") == "" and r.state == "normal"
    n1 = r.on_user("这个 Boss 怎么打")
    assert r.state == "warned" and "照常" in n1 and "不回答" not in n1, n1
    # 接着聊（三分钟内、回答她的提问）：不挑称呼，也不会越积越多变成罢工
    for t in ["快告诉我怎么打", "说话啊", "追杀者"]:
        assert r.on_user(t, followup=True) == "" and r.state == "normal" and not r.on_strike, t
    # 好几段对话都没叫：每段只嘟囔一句，永远不罢工
    for _ in range(5):
        r.on_user("那个怎么打")
        assert r.state == "warned" and not r.on_strike
    # 明着顶嘴才闹脾气；闹脾气也照样回答
    n2 = r.on_user("凭什么叫你主人")
    assert r.on_strike and "照样回答" in n2, n2
    assert "照样回答" in r.on_user("快说", followup=True) and r.on_strike
    assert "闹脾气" in r.event_note()
    n4 = r.on_user("主人，凭什么不教我")
    assert r.on_strike and "顶嘴" in n4, "叫了但在顶嘴：不算服软"
    n5 = r.on_user("主人我错了，教教我吧")
    assert not r.on_strike and "早这么乖不就好了" in n5
    assert r.event_note() == ""
    r.on_user("主人好")
    assert r.state == "normal" and r.misses == 0


def test_misheard_titles_count():
    """实机：语音识别把“女王大人”识别成“你王大人”，被当成没叫。"""
    r = AddressRule.from_persona(load_persona("queen"))
    for t in ["你王大人，我在打追杀者", "竹人，这怎么打", "女皇陛下", "吕王大人前面的boss怎么打"]:
        assert r.called_right(t), t
    assert r.strip_call("你王大人，前面的boss怎么打") == "前面的boss怎么打"


def test_called_right_negation():
    r = AddressRule({"required": ["主人"]})
    for t in ["我都没喊你主人", "凭什么叫你主人", "才不叫你主人", "你不是我主人", "不叫主人", "休想让我叫主人"]:
        assert not r.called_right(t), t
    for t in ["主人，这怎么打", "好吧主人，我错了", "主人你说得对，我没听"]:
        assert r.called_right(t), t
    assert any("叫我什么" in r.warn_line() for _ in range(5))


def test_queen_titles_all_count():
    """叫“主人”“女王”“女王大人”都该算；人设里也写明，AI 不再嫌“主人”叫错了。"""
    p = load_persona("queen")
    r = AddressRule.from_persona(p)
    for t in ["主人，这怎么打", "女王，这怎么打", "女王大人，这怎么打", "女王陛下教教我", "陛下，钥匙在哪", "主人女王，帮帮我"]:
        assert r.called_right(t), t
    for t in ["你算什么女王", "你不是我主人", "这个怎么打"]:
        assert not r.called_right(t), t
    assert "女王大人" in p.get("system_prompt") and "都算叫对了" in p.get("system_prompt")
    assert "不咒人死" in p.get("system_prompt")
    # 查攻略时去掉句首称呼
    assert r.strip_call("主人，这怎么打") == "这怎么打"
    assert r.strip_call("女王大人，钥匙在哪") == "钥匙在哪"
    assert r.strip_call("主人女王 帮我看看这个Boss") == "帮我看看这个Boss"
    assert r.strip_call("主人") == "主人"
    assert r.strip_call("这个女王Boss怎么打") == "这个女王Boss怎么打"
    # 闹脾气中“主人，我不会打”是服软求教，不是顶嘴
    r.on_user("凭什么叫你女王")
    assert r.on_strike
    assert "早这么乖" in r.on_user("女王大人，我不会打这个，教教我") and not r.on_strike


def test_other_personas_unaffected():
    assert AddressRule.from_persona(load_persona("ayin")) is None
    assert AddressRule.from_persona(load_persona("maozhu")) is None


def _brain(persona_key):
    from test_playtest_round2 import _sim_brain
    from spiritpal import brain as brain_mod
    b, link, sent = _sim_brain(no_worker=True)
    b.persona = load_persona(persona_key)
    return b, sent, brain_mod


def test_brain_reply_notes():
    b, sent, brain_mod = _brain("queen")
    b._talk_shot_now = lambda: None
    said = []
    b._say_plain = lambda line, remember=True: said.append(line)
    n = len(sent)
    b._reply("这把刀好用吗")
    # 没叫：先嘟囔一句写好的，然后照常问 AI 回答（不能挡着不回答）
    assert said and "叫我什么" in said[-1]
    assert len(sent) > n, "嘟囔完照常回答"
    assert "罢工" not in sent[n][0]["content"] and "不回答" not in sent[n][0]["content"]
    del b._say_plain
    n = len(sent)
    b._reply("凭什么叫你主人，快说怎么打")   # 明着顶嘴
    sys1 = sent[n][0]["content"]
    assert "闹脾气" in sys1 and "照样回答" in sys1 and b.on_strike()
    last = sent[n][-1]["content"]
    last = last if isinstance(last, str) else str(last)
    assert "闹脾气" in last and "玩家说：" in last, "要求也贴在玩家这句话前面"
    # 闹脾气中：紧急短句照念（喝药提醒是正事），事件反应带上语气指示
    assert b._quick_line({"type": "critical_hp", "percent": 5, "combat": True}) is True
    n = len(sent)
    b._react({"type": "big_hit", "lost": 300, "hp": 200, "max": 1000})
    assert any("闹脾气" in m[0]["content"] for m in sent[n:]), "事件反应也带语气"
    # 叫主人并服软：消气
    n = len(sent)
    b._reply("主人我错了")
    assert "早这么乖不就好了" in sent[n][0]["content"] and not b.on_strike()
    # 按“看一眼”键不算没叫
    b._reply("你看看我现在这个画面", look=True)
    assert b.address().state == "normal"


def test_recover_line_survives_nofound():
    """实机：服软那句问的是攻略、又查不到，开场“哼，早这么乖不就好了。”被“查不到时只说没查到”的过滤丢了。"""
    from spiritpal.llm import Chunk

    b, sent, _ = _brain("queen")
    r = b.address()
    r.on_user("偏不叫")
    assert r.on_strike
    note = r.on_user("主人，钥匙在哪儿啊？")
    assert "早这么乖不就好了" in note and r.keep_lines
    spoken = []
    b.speaker.say = lambda s, e=None: spoken.append(s)
    b._speak_stream(iter([Chunk("哼，早这么乖不就好了。把魂弹扔进怪肚子里就行。")]), b._cancel, "nofound", keep=r.keep_lines)
    assert any("早这么乖" in x for x in spoken), spoken
    assert not any("魂弹" in x for x in spoken), "编的攻略照样丢掉"
    assert any("没写" in x or "搜" in x for x in spoken), "仍然补一句没查到"
    r.on_user("主人好")
    assert r.keep_lines == []


def test_brain_other_persona_untouched():
    b, sent, _ = _brain("ayin")
    b._talk_shot_now = lambda: None
    n = len(sent)
    b._reply("今天好累")
    assert "闹脾气" not in sent[n][0]["content"] and "你叫我什么" not in sent[n][0]["content"]
    assert b.address() is None and not b.on_strike()


def test_nickname():
    b, sent, _ = _brain("queen")
    assert b._nickname_note() == ""
    b.persona.data["player_nickname"] = "小影"
    assert "小影" in b._nickname_note() and "小影" in b._system()


if __name__ == "__main__":
    test_persona_loads()
    test_rule_state_machine()
    test_called_right_negation()
    test_misheard_titles_count()
    test_queen_titles_all_count()
    test_other_personas_unaffected()
    test_brain_reply_notes()
    test_recover_line_survives_nofound()
    test_brain_other_persona_untouched()
    test_nickname()
    print("PASS queen persona")
