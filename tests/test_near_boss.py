"""验收时的原话重放：站在追命附近（42 米，还没生成），旁边只有一个血厚的持盾小兵。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
sys.path.insert(0, str(ROOT / "tests"))
from test_guide_current_boss import guide, make, settle, with_scan  # noqa: E402

THUG = {"name": "Monster_MaleThug_Club_Yellow_Shield", "cls": "BP_Thug_C", "max": 9000, "d": 900}
REF = ("【本地攻略·Boss 组织猎杀者 追命（六重镰 猎杀）打法】\n悲泣溪谷剧情 Boss，必打，难度低。"
       "大多时候按住格挡磨杀气，注意他身上颜色。二阶段攻击更快。\n来源：18183")


def scene(lst, answer="【平静】别做梦了，这荒郊野外的哪有什么boss？"):
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g, answer)
    b.link.st.update({"pos": {"X": -61210, "Y": 194859, "Z": -17775}, "hpMax": 850})
    with_scan(b, lst)
    return b, g, spoken


def test_ask_whats_ahead():
    for q in ("我前面有什么boss呀？", "我前面没有boss吗？我前面应该有boss。", "附近有boss吗", "前面是什么"):
        for lst in ([], [THUG]):
            b, _, spoken = scene(lst)
            b.user_said(q)
            settle(b)
            said = " ".join(spoken)
            assert "追命" in said and "哪有什么" not in said, (q, said)


def test_how_to_fight():
    b, g, spoken = scene([THUG], "【得意】想挑战他？这种级别的蝼蚁也配。")
    g.lookup_scored = lambda q, **k: g.queries.append(q) or (REF, True)
    b.user_said("前面boss要怎么打？")
    settle(b)
    said = " ".join(spoken)
    assert g.queries and "追命" in g.queries[0], (g.queries, spoken)
    assert "哪个" not in said and "按住格挡磨杀气" in said and "必打" not in said, said


def test_no_repeat_when_told():
    b, _, _ = scene([])
    assert b._guide_missed(({"追命"}, REF), "按住格挡磨杀气，看他身上颜色。") == ""
    assert b._guide_missed(({"追命"}, "【联网·别的】随便"), "哼。") == "" and b._guide_missed((set(), REF), "哼。") == ""


def test_unknown_still_asks():
    b, g, spoken = scene([THUG])
    b.link.st["pos"] = {"X": 0, "Y": 0, "Z": 0}     # 附近没有记下的 Boss
    b.user_said("这个boss怎么打")
    settle(b)
    assert "哪个" in " ".join(spoken) and not g.queries, spoken


if __name__ == "__main__":
    test_ask_whats_ahead()
    test_how_to_fight()
    test_no_repeat_when_told()
    test_unknown_still_asks()
    print("test_near_boss OK")
