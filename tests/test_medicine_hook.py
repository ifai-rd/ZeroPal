"""喝药直接挂游戏的“用药”函数：满血喝药血量不变也能认出来，算浪费；连喝 3 口拿“药罐子”。
（实机：满血喝了几次药都没算，称号拿不到。）"""
import pathlib
import sys
from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    L.execute(r'''
U = require("util"); U.log = function(s) logs[#logs+1] = s end
logs, hooks, ev = {}, {}, {}
RegisterHook = function(fn, cb) hooks[fn] = cb end
cfg = require("config")
A = require("antics")
M = require("medicine")
a = A.new(cfg, function(n, d) ev[#ev+1] = { n = n, d = d } end)
T = 0
function hp(v, dt) T = T + (dt or 0.25); a:update({ now = T, hp = v, hpMax = 1000, dead = false }) end
function fname(s) return { get = function() return { ToString = function() return s end } end } end
M.install(cfg, function(id) a:potionUsed(T, id) end)
FN = "/Script/ProjectPBZ.PBZBackPackSubsystem:UseMedicine"
''')
    return L


def events(L):
    return [(e.n, dict(e.d)) for e in L.eval("ev").values()]


def test_full_hp_potion_is_wasted():
    L = lua()
    assert L.eval("hooks[FN] ~= nil")
    L.execute("for k = 1, 3 do hp(1000, 10); hooks[FN](nil, fname('Medicine_Health_01'), 1); hp(1000); hp(1000) end")
    ev = events(L)
    assert len(ev) == 3 and all(n == "healed" and d["wasted"] and d["potion"] for n, d in ev), ev
    assert any("Medicine_Health_01" in s for s in L.eval("logs").values())
    sys.path.insert(0, str(ROOT / "companion"))
    from spiritpal.feats import Feats
    f = Feats({})
    got = []
    for _, d in ev:
        got += f.observe("healed", d)
    assert [t["name"] for t in got] == ["药罐子"], got


def test_low_hp_potion_then_regen_reported_once():
    L = lua()
    # 两成血喝药：用药函数报一次（残血喝药），随后血量慢慢涨回来不再重复报
    L.execute("hp(200); hooks[FN](nil, fname('Medicine_Health_01'), 1); for i = 1, 8 do hp(200 + i * 80) end")
    ev = events(L)
    assert len(ev) == 1 and ev[0][1]["wasLow"] and not ev[0][1]["wasted"], ev


def test_double_report_and_ignore_list():
    L = lua()
    L.execute("hp(1000); hooks[FN](nil, fname('A'), 1); hooks[FN](nil, fname('A'), 1)")
    assert len(events(L)) == 1
    L.execute("cfg.MedicineIgnore = { 'attack' }; hp(1000, 5); hooks[FN](nil, fname('Medicine_Attack_Up'), 1)")
    assert len(events(L)) == 1


if __name__ == "__main__":
    test_full_hp_potion_is_wasted()
    test_low_hp_potion_then_regen_reported_once()
    test_double_report_and_ignore_list()
    print("test_medicine_hook OK")
