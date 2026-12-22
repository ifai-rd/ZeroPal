"""Python 写指令 → Lua 读指令；Lua 写事件 → Python 读事件。"""
import sys, pathlib, tempfile, json
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from lupa import lua54
from spiritpal.game_link import GameLink
d = pathlib.Path(tempfile.mkdtemp())
L = lua54.LuaRuntime(unpack_returned_tuples=True)
L.execute(f'package.path=[[{(ROOT/"game-mod/ue4ss/Mods/SpiritPal/Scripts").as_posix()}/?.lua;]]..package.path; B=require("bridge").new([[{d}]])')
link = GameLink(d)
link.say("带\t制表符和\n换行的 中文", 3); link.emote("happy"); link.set_persona("阿萤", {"body": [1, .5, .2], "wing": [0, 1, 1], "accent": [1, 0, 0]})
cmds = L.execute('local out={} for _,c in ipairs(B:poll()) do out[#out+1]=table.concat(c,"|") end return table.concat(out,"\\n")')
print(cmds)
assert cmds.splitlines()[0] == "say|带 制表符和 换行的 中文|3.0"
assert "colors|1.000,0.500,0.200|0.000,1.000,1.000|1.000,0.000,0.000" in cmds
L.execute('B:event("boss_appeared", {boss="魔渊", firstTime=true})')
evs = link.poll_events()
print(evs)
assert evs[0]["boss"] == "魔渊" and evs[0]["firstTime"] is True
assert link.poll_events() == []
print("PASS cross")
