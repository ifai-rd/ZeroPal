"""“叫主人才回答”的称呼规则只在性格勾了“女王性格”时生效；没勾的角色全部按默认处理。"""
import copy
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(HERE.parent / "tests" / "fixtures" / "personas"))
from spiritpal.address_rule import QUEEN_TRAIT, AddressRule  # noqa: E402
from spiritpal.config import load_persona  # noqa: E402
from spiritpal.persona_kit import TRAITS, compose_prompt  # noqa: E402


def _persona(key, traits=None, rule="keep"):
    p = load_persona(key)
    p.data = copy.deepcopy(p.data)
    if traits is not None:
        p.data["traits"] = traits
    if rule is None:
        p.data.pop("address_rule", None)
    return p


def test_trait_in_settings():
    assert QUEEN_TRAIT in TRAITS
    assert "主人" in compose_prompt("小鱼", "仆人", "本小姐", [QUEEN_TRAIT])


def test_builtin_queen_off_by_default():
    """12-23 起默认不要“女王性格”。勾上才要求叫主人。"""
    assert QUEEN_TRAIT not in load_persona("queen").get("traits")
    assert AddressRule.from_persona(load_persona("queen")) is None
    p = _persona("queen", [QUEEN_TRAIT])
    r = AddressRule.from_persona(p)
    assert r and "主人" in r.required and "女王" in r.required


def test_trait_and_rule():
    r = AddressRule.from_persona(_persona("queen", ["毒舌", QUEEN_TRAIT]))
    assert r and r.required == load_persona("queen").get("address_rule", "required")


def test_trait_without_rule_uses_default():
    r = AddressRule.from_persona(_persona("maozhu", ["傲娇", QUEEN_TRAIT]))
    assert r and r.required[:2] == ["主人", "女王"] and "陛下" in r.required
    assert any("叫我什么" in w for w in r.warn_lines)
    r.on_user("这个 Boss 怎么打")
    assert r.state == "warned"


def test_rule_without_trait_off():
    """人设文件里写了 [address_rule]，但性格没勾“女王性格”：不启用。"""
    p = _persona("queen", ["高傲", "毒舌", "掌控欲强", "护短"])
    assert p.get("address_rule", "required")
    assert AddressRule.from_persona(p) is None
    assert AddressRule.from_persona(_persona("maozhu")) is None


def test_brain_toggle_live():
    """设置页勾掉/勾上马上生效。"""
    from test_playtest_round2 import _sim_brain
    b, link, sent = _sim_brain(no_worker=True)
    b.persona = _persona("queen", [QUEEN_TRAIT])
    assert b.address() is not None
    b.persona.data["traits"] = ["毒舌"]
    assert b.address() is None and not b.on_strike()
    b._talk_shot_now = lambda: None
    said = []
    b._say_plain = lambda line, remember=True: said.append(line)
    n = len(sent)
    b._reply("这把刀好用吗")
    assert not any("叫我什么" in s for s in said)
    assert len(sent) > n and "闹脾气" not in sent[n][0]["content"]
    b.persona.data["traits"] = ["毒舌", QUEEN_TRAIT]
    assert b.address() is not None


def test_trait_row_short():
    """标签太多太长，“女王性格”被挤得看不见。标签少而短，女王性格排第一个。"""
    assert list(TRAITS)[0] == QUEEN_TRAIT
    assert len(TRAITS) <= 7 and all(len(t) <= 4 for t in TRAITS)
