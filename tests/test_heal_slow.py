"""喝药是慢慢回血的：0.25 秒一采样、每次只涨几个点，也要认出“喝药了”；满血附近喝 3 口要报 3 次“浪费药”
（实机：喝了 3 次药一次 healed 都没报，“药罐子”称号拿不到）。慢慢自然回血、复活回满不算。"""
import pathlib
from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def run(script: str) -> list[str]:
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    out = L.execute(r'''
local A = require("antics")
local cfg = require("config")
local ev = {}
local a = A.new(cfg, function(n, d)
  if n == "healed" then ev[#ev+1] = n .. (d.wasted and "(wasted)" or "") .. ":" .. d.from .. ">" .. d.to end
end)
local T = 0
local dead = false
local function hp(v, dt) T = T + (dt or 0.25); a:update({ now = T, hp = v, hpMax = 1000, dead = dead }) end
''' + script + '''
return table.concat(ev, ",")''')
    return [e for e in out.split(",") if e]


def test_slow_potion():
    # 40% 血喝药，2 秒内每 0.25 秒涨 4%
    ev = run("hp(400); for i = 1, 8 do hp(400 + i * 40) end")
    assert len(ev) == 1 and ev[0].startswith("healed:40>"), ev


def test_three_wasted_potions():
    # 85% 血喝一口回满，隔 10 秒挨一下再喝，连喝 3 口 = 3 次浪费
    ev = run("""
for k = 1, 3 do
  hp(850, 10); hp(900); hp(950); hp(1000); hp(1000)
end""")
    assert ev == ["healed(wasted):85>100"] * 3, ev


def test_wasted_feeds_title():
    import sys
    sys.path.insert(0, str(ROOT / "companion"))
    from spiritpal.feats import Feats
    ev = run("for k = 1, 3 do hp(850, 10); hp(920); hp(1000) end")
    f = Feats({})
    got = []
    for e in ev:
        got += f.observe("healed", {"wasted": "(wasted)" in e})
    assert [t["name"] for t in got] == ["药罐子"], (ev, got)


def test_regen_and_revive_not_potion():
    # 慢慢自然回血：每 0.25 秒涨 0.5%，涨 20 秒
    ev = run("hp(300); for i = 1, 80 do hp(300 + i * 5) end")
    assert ev == [], ev
    # 死了复活回满
    ev = run("hp(100); dead = true; hp(0); dead = false; hp(1000); hp(1000)")
    assert ev == [], ev
    # 回血途中挨打：算完，不把挨打前后的涨幅拼起来
    ev = run("hp(500); hp(540); hp(580); hp(400); hp(440); hp(480)")
    assert ev == [], ev


if __name__ == "__main__":
    test_slow_potion()
    test_three_wasted_potions()
    test_wasted_feeds_title()
    test_regen_and_revive_not_potion()
    print("test_heal_slow OK")
