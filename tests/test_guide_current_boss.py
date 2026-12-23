"""问攻略时她认错了当前 Boss。
原因：血条没了（死了以后问）就不知道是哪个，拿区域名去搜，讲成了同一片区域的别的 Boss；
mod 读到的 Boss 名字是内部代号（英文），和攻略本里的中文名对不上。"""
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
sys.path.insert(0, str(ROOT / "tests"))
from test_map_names import make, settle  # noqa: E402


def guide(b, g, answer="【平静】先闪黑光。"):
    b._scan_wait = 0.1
    def lookup(q):
        g.queries.append(q)
        return "【本地攻略·斧老大 彭猛（斧师 彭猛）打法】黑光一定要闪。", True
    g.lookup_scored = lookup
    b.llm.answers = [answer] * 5


def test_guide_bosses_from_headings():
    b, g, _ = make("PBZ_Xigu_WP", [])
    names = {x["name"] for x in b._guide_bosses()}
    assert {"斧老大 彭猛", "新娘阿花", "组织猎杀者 追命"} <= names, names
    peng = next(x for x in b._guide_bosses() if x["name"] == "斧老大 彭猛")
    assert {"斧老大", "彭猛", "斧师"} <= set(peng["aliases"]) and "悲泣溪谷" in peng["source"]
    assert b._bosses_in("斧老大怎么打") == {"斧老大"}


def test_after_death_uses_last_boss_not_random_one():
    # 死了以后血条没了：还按刚才打的那个查，不拿“悲泣溪谷 这个Boss怎么打”去随便搜
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g)
    b.game_event({"type": "boss_appeared", "boss": "彭猛"})
    b.game_event({"type": "player_died", "boss": "彭猛", "deaths": 1})
    assert not b.link.st.get("boss")
    b.user_said("这个Boss怎么打")
    settle(b)
    assert g.queries and "彭猛" in g.queries[0], g.queries


def test_recent_boss_expires_and_clears_when_beaten():
    b, g, _ = make("PBZ_Xigu_WP", [])
    b.game_event({"type": "player_died", "boss": "彭猛", "deaths": 1})
    assert b._current_boss() == "彭猛"
    b._recent_boss_seen = ("彭猛", time.time() - 3600)
    assert b._current_boss() == ""
    b.game_event({"type": "boss_appeared", "boss": "彭猛"})
    b.game_event({"type": "boss_gone", "boss": "彭猛", "likelyDefeated": True})
    assert b._current_boss() == ""


def test_unknown_boss_asks_instead_of_guessing():
    # 不知道是哪个：问一句，报出这片区域的 Boss，不去查、不让模型讲
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g)
    b.user_said("这个Boss怎么打")
    settle(b)
    assert not g.queries, g.queries
    assert spoken and "哪个" in spoken[-1] and "彭猛" in spoken[-1], spoken
    assert not b.llm.msgs


def test_internal_code_ask_then_learn():
    # 血条在，但名字是内部代号：问一句；玩家报名字后查这个 Boss，并记住代号，下次直接认得
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g)
    b.link.st["boss"] = "Boss_FuLaoDa"
    b.user_said("这个Boss怎么打")
    settle(b)
    assert not g.queries and "哪个" in spoken[-1], (g.queries, spoken)
    b.user_said("斧老大")
    settle(b)
    assert g.queries and "彭猛" in g.queries[0], g.queries
    assert b.memory.data["boss_names"]["Boss_FuLaoDa"] == "斧老大 彭猛"
    assert b.boss_cn("Boss_FuLaoDa") == "斧老大 彭猛"
    g.queries.clear()
    b.user_said("这个Boss怎么打")
    settle(b)
    assert g.queries and "彭猛" in g.queries[0], g.queries
    # 档案、台词也换成中文名
    ev = {"type": "boss_appeared", "boss": "Boss_FuLaoDa"}
    b.game_event(ev)
    assert ev["boss"] == "斧老大 彭猛"


def test_unknown_code_not_shown_to_model():
    b, g, _ = make("PBZ_Xigu_WP", [])
    b.link.st.update({"boss": "Boss_XYZ", "bossHp": 50, "bossHpMax": 100})
    ctx = b._game_context()
    assert "Boss_XYZ" not in ctx and "没认出来" in ctx, ctx
    _, brief = b._look_brief()
    assert "Boss_XYZ" not in brief


def test_named_boss_and_plain_questions_unchanged():
    b, g, _ = make("PBZ_Xigu_WP", [])
    guide(b, g)
    b.user_said("彭猛怎么打")
    settle(b)
    assert g.queries and "彭猛" in g.queries[0]
    g.queries.clear()
    b.user_said("这关怎么过")      # 没提 Boss、也没在打：照旧按区域查
    settle(b)
    assert g.queries and g.queries[0].startswith("悲泣溪谷"), g.queries


def test_bosses_table_parses():
    import tomllib
    for f in ("bosses.toml", "boss_spots.toml"):
        tomllib.loads((ROOT / "companion" / "guides" / f).read_text(encoding="utf-8"))


def with_scan(b, lst):
    def send(*parts):
        if parts and parts[0] == "scan_nearby":
            b.link.st["nearby"] = {"id": parts[1], "list": lst}
    b.link.send = send


MINIONS = [{"name": "Bandit", "cls": "BP_Bandit_C", "max": 300, "d": 800},
           {"name": "Bandit", "cls": "BP_Bandit_C", "max": 300, "d": 1200}]


def test_nearby_scan_before_fight():
    # 站在 Boss 场地边上、还没开打：扫附近，认出来是谁
    b, g, _ = make("PBZ_Xigu_WP", [])
    guide(b, g)
    with_scan(b, MINIONS + [{"name": "新娘阿花", "cls": "BP_Hua_C", "max": 9000, "d": 3000}])
    b.user_said("这个Boss怎么打")
    settle(b)
    assert g.queries and "新娘阿花" in g.queries[0], g.queries


def test_nearby_scan_by_hp_and_learn_code():
    # 名字是代号、也不带 Boss：血量比周围高一大截就算；叫不出名字先问，报名字后记住
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g)
    with_scan(b, MINIONS + [{"name": "Npc_Huaqian", "cls": "BP_Npc_C", "max": 300, "d": 500},
                            {"name": "Hunter_Zhuiming", "cls": "BP_Hunter_C", "max": 8000, "d": 2500}])
    b.user_said("这个Boss怎么打")
    settle(b)
    assert not g.queries and "哪个" in spoken[-1], (g.queries, spoken)
    b.user_said("是追命")
    settle(b)
    assert g.queries and "追命" in g.queries[0], g.queries
    assert b.boss_cn("Hunter_Zhuiming") == "组织猎杀者 追命"


def test_nearby_only_minions_falls_through():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g)
    with_scan(b, MINIONS)
    assert b._boss_nearby() == ""


def test_spot_memory():
    # 打过一次：记下位置，下次走到跟前（血条还没出来）就认得
    b, g, _ = make("PBZ_Xigu_WP", [])
    guide(b, g)
    b.link.st["pos"] = {"X": 1000, "Y": 2000, "Z": 100}
    b.game_event({"type": "boss_appeared", "boss": "彭猛"})
    assert b.memory.data["boss_spots"]["PBZ_Xigu_WP"]["彭猛"] == [1000, 2000, 100]
    b._recent_boss_seen = None
    b.link.st["pos"] = {"X": 3000, "Y": 2500, "Z": 100}     # 约 21 米
    b.user_said("这个Boss怎么打")
    settle(b)
    assert g.queries and "彭猛" in g.queries[0], g.queries
    b.link.st["pos"] = {"X": 90000, "Y": 2500, "Z": 100}    # 太远
    assert b._boss_by_spot(b.link.st) == ""


def test_only_one_left_in_region():
    b, g, _ = make("PBZ_Xigu_WP", [])
    names = [x["name"] for x in b._guide_bosses() if "悲泣溪谷" in x["source"]]
    for n in names[:-1]:
        b.memory.data.setdefault("boss_log", {})[n] = {"attempts": 1, "deaths": 0, "best": None, "beaten_at": 1}
    assert b._only_left("悲泣溪谷") == names[-1]
    b.memory.data["boss_log"].pop(names[0])
    assert b._only_left("悲泣溪谷") == ""


def test_lua_reads_name_from_bar():
    from lupa import lua54
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    scripts = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"
    L.execute(f'package.path = [[{scripts.as_posix()}/?.lua;]] .. package.path')
    out = L.execute(r'''
    local calls = 0
    local function obj(t) t.IsValid = function() return true end; t.GetAddress = function() return 1234 end; return t end
    local ch = obj({ GetFName = function() return { ToString = function() return "BP_Boss_FuLaoDa_C_2147" end } end })
    local txt = obj({ GetText = function() calls = calls + 1; return { ToString = function() return " 斧老大 彭猛 " end } end })
    local bar = obj({ IsInViewport = function() return true end, GetVisibility = function() return 4 end,
                      Character = ch, BossName = txt })
    _G.FindAllOf = function(c) if c == "WB_BossHPBar_C" then return { bar } end return {} end
    local cfg = require("config")
    local GS = require("gamestate")
    local g = GS.new(cfg, function() end)
    local b = g:_scanBoss()
    g.boss = b
    local b2 = g:_scanBoss()
    bar.BossName = nil
    g.boss = nil
    local b3 = g:_scanBoss()
    return b.name .. "|" .. b2.name .. "|" .. calls .. "|" .. b3.name
    ''')
    name, name2, calls, fallback = out.split("|")
    assert name == "斧老大 彭猛" and name2 == name, out
    assert calls == "1", out            # 同一个 Boss 不重复读文字
    assert fallback == "Boss_FuLaoDa", out


def queen(lst, hp_max=850):
    from spiritpal.config import load_persona
    b, g, spoken = make("PBZ_Xigu_WP", [])
    b.persona = load_persona("queen")
    b.persona.data["traits"] = [*b.persona.data["traits"], "女王性格"]   # 默认不勾，这里测勾上的样子
    guide(b, g, "【平静】听好了，我只说一遍：按住格挡磨杀气。")

    def lookup(q):
        g.queries.append(q)
        return "【本地攻略·组织猎杀者 追命（六重镰 猎杀）打法】按住格挡磨杀气。", True
    g.lookup_scored = lookup
    b.link.st["hpMax"] = hp_max
    with_scan(b, lst)
    return b, g, spoken


def test_replay_1218_elite_boss_next_to_you():
    """实机原样重放：站在精英 Boss 钩子人旁边问“主人，前面这个boss怎么打？”，
    扫到的只有它一个（血 18720，玩家 850），以前因为“至少 3 个敌人才比血量”没认出来，问了三遍“打哪个”。"""
    b, g, spoken = queen([{"name": "Monster_HookMan", "cls": "BP_Monster_HookMan_C", "max": 18720, "hp": 18720, "d": 302}])
    b.user_said("主人，前面这个boss怎么打？")
    settle(b)
    assert g.queries and "追命" in g.queries[0], (g.queries, spoken)
    assert not any("哪个" in t for t in spoken), spoken


def test_replay_1218_answer_not_blocked_by_title():
    """实机：她问“打哪个 Boss”，玩家答“是追杀者是追杀者”（没叫主人、名字也被识别错），
    被一句“叫我什么？再说一遍”挡回来；再答“你王大人，我在打追杀者”又被挡。现在都直接按追命查。"""
    b, g, spoken = queen([{"name": "Monster_Unknown", "cls": "BP_Monster_Unknown_C", "max": 20000, "d": 900}])
    b.user_said("主人，前面这个boss怎么打？")
    settle(b)
    assert "哪个" in spoken[-1] and not g.queries, (spoken, g.queries)
    b.user_said("是追杀者是追杀者。")
    settle(b)
    assert not any("叫我什么" in t for t in spoken), spoken
    assert g.queries and "追命" in g.queries[0], g.queries
    assert b.memory.data["boss_names"]["Monster_Unknown"] == "组织猎杀者 追命"
    # 过一会儿再问“是这个boss吗”：记得刚说过的，不再问一遍
    g.queries.clear()
    b._prev_user_at = 0
    b.user_said("你王大人，是这个boss吗？")
    settle(b)
    assert not any("叫我什么" in t for t in spoken), spoken
    assert g.queries and "追命" in g.queries[0], g.queries


def test_first_line_of_conversation_still_grumbles_but_answers():
    b, g, spoken = queen([{"name": "Monster_HookMan", "max": 18720, "d": 302}])
    b.user_said("前面这个boss怎么打？")
    settle(b)
    assert any("叫我什么" in t for t in spoken), spoken     # 性格还在：嘟囔一句
    assert g.queries and "追命" in g.queries[0]              # 但照样回答
    n = len(spoken)
    b.user_said("那二阶段呢？")                              # 接着聊：不再挑称呼
    settle(b)
    assert not any("叫我什么" in t for t in spoken[n:]), spoken[n:]


def test_empty_recognition_ignored():
    """实机：识别结果只有“。”“。。”也进了称呼规则，被说“你叫我什么”，连着两次就罢工。"""
    b, g, spoken = queen([])
    for t in ["。", "。。", "  ", ""]:
        b.user_said(t)
    settle(b)
    assert not spoken and not b.llm.msgs, spoken
    assert b.address().state == "normal" and b.address().misses == 0


def test_where_am_i_uses_map_not_guides():
    """实机：“主人，我现在在哪里？”被当成攻略去联网搜，搜不到只回“我得翻翻本子”。"""
    b, g, spoken = queen([])
    b.llm.answers = ["【平静】你在悲泣溪谷，跟紧本小姐。"]
    b.user_said("主人，我现在在哪里？")
    settle(b)
    assert not g.queries, g.queries
    assert "悲泣溪谷" in b.llm.msgs[-1][0]["content"] and "玩家问自己在哪" in b.llm.msgs[-1][0]["content"]
    assert not any("翻" in t for t in spoken), spoken
    # 认不出的地图：直接说认不出，请他打开地图看一眼，不去搜
    b2, g2, spoken2 = queen([])
    b2.link.st["map"] = "PBZ_WP_ZhuLinGuWu"
    n = len(b2.llm.msgs)
    b2.user_said("主人，这是哪？")
    settle(b2)
    assert not g2.queries and len(b2.llm.msgs) == n and "你看看" in spoken2[-1], spoken2


def test_whats_ahead_uses_game_state_not_web():
    """问“前面是什么”她总说“幻影庄园”——当成攻略联网搜，搜到的是随便一篇写着“进幻影庄园前”的网页。"""
    b, g, spoken = queen([{"name": "Monster_HookMan", "max": 18720, "d": 2500}])
    b.llm.answers = ["【平静】前面是追命，给本小姐小心点。"]
    b.user_said("主人，前面是什么？")
    settle(b)
    assert not g.queries, g.queries
    assert "前面" in spoken[-1] and "追命" in spoken[-1] and not b.llm.msgs, spoken   # 认出来了：程序直接报名字，不经过模型
    b2, g2, _ = queen([])
    b2.user_said("主人，前面是哪里")
    settle(b2)
    assert not g2.queries and "附近没扫到 Boss" in b2.llm.msgs[-1][0]["content"]


def test_vague_question_never_goes_online():
    from spiritpal.guides import GuideFinder
    for t in ["前面是哪里", "主人，前面是什么？", "这个boss怎么打", "这里有什么"]:
        assert not GuideFinder.specific(t), t
    for t in ["追命怎么打", "红妆鬼斩在哪", "白赤练 打法"]:
        assert GuideFinder.specific(t), t
    called = []

    class Web:
        def search(self, q):
            called.append(q)
            return [{"title": "x", "text": "进幻影庄园前要做完……", "snippet": ""}]
    gf = GuideFinder({"web_search": False}, ROOT / "companion")
    gf.web = Web()
    ref, ok = gf.lookup_scored("前面是哪里")
    assert not called and not ok and "幻影庄园" not in ref
    gf.lookup_scored("龙骨长枪在哪拿")
    assert called, "具体的问题照样联网"


def test_who_is_boss_names_it():
    """实机：“前面的boss是谁”认出了追命（靠位置），回答却是“前面的 Boss 还没出来呢”。"""
    b, g, spoken = queen([{"name": "Monster_HookMan", "max": 18720, "d": 2500}])
    b.user_said("主人主人，我走的这么近了，你知道boss是谁吗？")
    settle(b)
    sp = b.llm.msgs[-1][0]["content"]
    assert "【玩家问的 Boss】" in sp and "追命" in sp.split("【玩家问的 Boss】")[1][:30], sp[:300]


def test_lua_scan_nearby():
    from lupa import lua54
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    scripts = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"
    L.execute(f'package.path = [[{scripts.as_posix()}/?.lua;]] .. package.path')
    out = L.execute(r'''
    local n = 0
    local function actor(name, x, hp, mx)
        n = n + 1
        local id = n
        local a = { IsValid = function() return true end, GetAddress = function() return id end,
            K2_GetActorLocation = function() return { X = x, Y = 0, Z = 0 } end,
            GetFName = function() return { ToString = function() return name end } end,
            GetClass = function() return { GetFName = function() return { ToString = function() return name .. "_C" end } end } end }
        if mx then a.AttributeSetBase = { IsValid = function() return true end, Health = { CurrentValue = hp }, Health_Max = { CurrentValue = mx } } end
        return a
    end
    local me = actor("Player", 0, 100, 100)
    local list = { me, actor("BP_Boss_A_C_1", 3000, 900, 900), actor("Minion", 500, 50, 50),
                   actor("Dead", 100, 0, 50), actor("Far", 90000, 50, 50), actor("Prop", 10) }
    _G.FindAllOf = function(c) if c == "Character" then return list end return {} end
    local cfg = require("config")
    local GS = require("gamestate")
    local g = GS.new(cfg, function() end)
    local r = g:scanNearby(me, 6000)
    local all = g:scanNearby(me, 0)
    local names = {}
    for _, e in ipairs(r) do names[#names + 1] = e.name .. ":" .. e.d end
    return table.concat(names, ",") .. "|" .. #all
    ''')
    near, total = out.split("|")
    assert near == "Minion:500,Boss_A:3000", out   # 按距离排；死了的、没血量的、太远的不要
    assert total == "3", out                        # 整张图：远的也算


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("test_guide_current_boss OK")
