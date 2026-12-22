"""借来的角色材质（实机对照 Karin MOD）：残留的主角贴图默认换中性纯色，雨水湿润默认关。"""
import pathlib

from lupa import lua54

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    return L


def rules(L, cfg):
    rs = L.execute(f'local H = require("hdmesh"); local out = {{}}; for _, r in ipairs(H.fillRules({cfg})) do out[#out+1] = r.key .. "=" .. r.val end; return table.concat(out, ";")')
    return rs.split(";") if rs else []


def test_default_neutral_fill():
    L = lua()
    assert rules(L, "{}") == ["mix=1,1,0,1", "scmt=1,1,1,1", "detailcolor=0.5,0.5,0.5,1"]


def test_user_fill_first_and_can_turn_off():
    L = lua()
    r = rules(L, '{ BuddyCharFill = "Mix=1,0.9,0,1" }')
    assert r[0] == "mix=1,0.9,0,1", "玩家写的优先（同名先匹配到就停）"
    assert rules(L, "{ BuddyCharNeutral = false }") == []


def test_dry_by_default():
    L = lua()
    s = L.execute('return require("hdmesh").charScalarText({ BuddyCharScalar = "ColorTiling=1" })')
    assert s.startswith("Wetness Min=0;Wetness Max=0;RainDrops | StaticDrops Intensity=0;RainDrops | DrippingDrop Intensity=0;")
    assert s.endswith("ColorTiling=1")
    assert L.execute('return require("hdmesh").charScalarText({ BuddyCharDry = false })') == ""


def test_config_defaults_and_live():
    L = lua()
    cfg = L.eval('require("config")')[0]
    assert cfg.BuddyCharNeutral is True and cfg.BuddyCharDry is True
    res = L.execute(r'''
local LC = require("livecfg")
local cfg = { BuddyCharDry = true, Skin = "ayin" }
local S = { skinId = "ayin" }
LC.apply("BuddyCharDry\t0\n", cfg, S)
return cfg.BuddyCharDry, S.pendingSkin
''')
    assert res[0] is False and res[1] == "ayin"
