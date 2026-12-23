"""让她自己推演规则里的逻辑错误。逐条重放会被分错类的话。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
sys.path.insert(0, str(ROOT / "tests"))
from test_map_names import settle  # noqa: E402
from test_guide_current_boss import queen  # noqa: E402
from spiritpal.address_rule import AddressRule  # noqa: E402
from spiritpal.config import load_persona  # noqa: E402

HOOK = [{"name": "Monster_HookMan", "max": 18720, "d": 302}]


def test_where_can_i_buy_is_not_where_am_i():
    # “我在哪能买到药”问的是去哪买，不是“我在哪”
    b, g, spoken = queen([])
    b.user_said("主人，我在哪能买到药")
    settle(b)
    assert g.queries, spoken
    assert "玩家问自己在哪" not in b.llm.msgs[-1][0]["content"]
    b2, g2, _ = queen([])
    b2.user_said("主人，我现在在哪里")
    settle(b2)
    assert not g2.queries and "玩家问自己在哪" in b2.llm.msgs[-1][0]["content"]


def test_boss_next_move_is_not_asking_the_way():
    # “下一步”在问 Boss 下一招：地图认不出也不能回“路不敢乱指”
    b, g, spoken = queen(HOOK)
    b.link.st["map"] = "PBZ_WP_ZhuLinGuWu"
    b.user_said("主人，这个boss下一步会出什么招")
    settle(b)
    assert not any("地图" in t for t in spoken), spoken
    assert g.queries and "追命" in g.queries[0], g.queries


def test_true_ending_next_to_boss_not_hijacked():
    # 站在追命旁边问“真结局怎么打”：不能当成问追命
    b, g, spoken = queen(HOOK)
    b.user_said("主人，真结局怎么打")
    settle(b)
    assert g.queries and "追命" not in g.queries[0], g.queries
    assert not any("哪个" in t for t in spoken), spoken


def test_status_question_uses_game_state():
    # “这个Boss还剩多少血”：游戏数据里就有，不去翻攻略
    b, g, spoken = queen(HOOK)
    b.link.st.update({"boss": "Monster_HookMan", "bossHp": 5000, "bossHpMax": 18720})
    b.llm.answers = ["【平静】还剩三成不到。"]
    b.user_said("主人，这个boss还剩多少血")
    settle(b)
    assert not g.queries, g.queries


def test_missables_go_to_guide():
    for t in ["主人，有没有错过什么东西", "主人，怎么存档", "主人，前面有宝箱吗"]:
        b, g, spoken = queen([])
        b.user_said(t)
        settle(b)
        assert g.queries, (t, spoken)


def test_lost_counts_as_asking_way():
    b, g, spoken = queen([])
    b.link.st["map"] = "PBZ_WP_ZhuLinGuWu"
    b.user_said("主人，我是不是走错路了")
    settle(b)
    assert spoken and "地图" in spoken[-1], spoken


def test_quiet_request_skips_grumble():
    # 没叫主人但让她安静：不先嘟囔“你叫我什么”，直接照办
    b, g, spoken = queen([])
    b.llm.answers = ["【平静】行，本小姐闭嘴。【设置 暂停说话=10】"]
    b.user_said("你先别说了，我打boss")
    settle(b)
    assert not any("叫我什么" in t for t in spoken), spoken


def test_common_words_are_not_defiance():
    p = load_persona("queen")
    p.data["traits"] = [*p.data["traits"], "女王性格"]
    r = AddressRule.from_persona(p)
    for t in ["怎么翻滚", "我就不会打这个", "闭嘴", "烦死了这个boss"]:
        assert not r.defiant(t), t
    for t in ["凭什么叫你主人", "你滚", "我就不叫", "少管我"]:
        assert r.defiant(t), t


def test_followup_keeps_same_boss():
    # 刚问完追命，接着问“那二阶段呢”：还是查追命，不拿区域名去搜
    b, g, spoken = queen(HOOK)
    b.user_said("主人，前面这个boss怎么打？")
    settle(b)
    assert g.queries and "追命" in g.queries[0]
    with_scan_off = b.link.st.pop("nearby", None)  # noqa: F841  走开了也一样
    g.queries.clear()
    b.user_said("那二阶段呢？")
    settle(b)
    assert g.queries and "追命" in g.queries[0], g.queries


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            f()
    print("test_rules_review OK")
