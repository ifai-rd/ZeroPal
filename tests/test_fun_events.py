"""整活事件走一遍完整的 gamestate（用 lupa 跑游戏内 Lua）：血快空、喝药（含满血喝药）、体力（自动找属性名）、
摔落、摔死、原地打转；直线赶路不能误报。"""
import pathlib
from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"
L = lua54.LuaRuntime(unpack_returned_tuples=True)
L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
out = L.execute(r'''
_G.FindAllOf = function() return {} end
local T = 0
os.clock = function() return T end
local U = require("util"); U.log = function() end
local cfg = require("config")
local GS = require("gamestate")
local ev = {}
local g = GS.new(cfg, function(n, d) ev[#ev+1] = n .. (d and d.wasted and "(wasted)" or "") .. (d and d.cause == "fall" and "(fall)" or "") end)
local function obj(t) t.IsValid = function() return true end; return t end
local P = {X=0, Y=0, Z=0}
local pawn = obj({ K2_GetActorLocation=function() return {X=P.X,Y=P.Y,Z=P.Z} end })
-- 故意用游戏可能的另一种名字，测自动找属性
local attrs = obj({ Health={CurrentValue=1000}, MaxHealth={CurrentValue=1000}, Endurance={CurrentValue=100}, MaxEndurance={CurrentValue=100} })
attrs.GetClass = function() return { ForEachProperty = function(_, fn)
  for _, n in ipairs({"Health","MaxHealth","Endurance","MaxEndurance"}) do fn({ GetFName=function() return { ToString=function() return n end } end }) end
end } end
pawn.AttributeSetBase = attrs
local statics = { GetCurrentLevelName=function() return "MapA" end }
local function tick(h, dt) T = T + (dt or 0.25); if h then attrs.Health.CurrentValue = h end; g.nextBossScan = 1e9; g:update({pawn=pawn, world={}, statics=statics}) end

tick(1000); tick(820)
tick(1000, 10)                     -- 八成血以上还回血：浪费
tick(90, 1)                        -- 掉到 9%：血快空
tick(600, 30)                      -- 喝药（离上次回血超过冷却）
attrs.Endurance.CurrentValue = 2; tick(nil, 1); attrs.Endurance.CurrentValue = 100; tick(nil, 1)
-- 从 20 米摔下来（0.25 秒一采样）
P.Z = 2000; tick(nil, 10)
for i = 1, 8 do P.Z = 2000 - i * 250; tick(nil) end
tick(nil); tick(nil)
-- 从 30 米摔死：落地那一下血归零
P.Z = 3000; tick(nil, 10)
for i = 1, 5 do P.Z = 3000 - i * 500; tick(nil) end
P.Z = 0; tick(0); tick(1000, 2)
-- 原地转圈：半径 6 米绕 180 秒
T = T + 20
for i = 1, 90 do P.X = 600 * math.cos(i * 0.6); P.Y = 600 * math.sin(i * 0.6); tick(nil, 2) end
-- 直线赶路不算
local before = #ev
for i = 1, 90 do P.X = P.X + 400; tick(nil, 2) end
local straight = #ev - before
return table.concat(ev, ",") .. "|" .. straight .. "|" .. tostring(g.staminaName)
''')
events, straight, stamina = out.split("|")
print(events, straight, stamina)
evs = events.split(",")
for e in ["healed(wasted)", "critical_hp", "healed", "low_stamina", "fell", "player_died(fall)", "wander"]:
    assert e in evs, e
assert evs.count("wander") == 1, events
assert straight == "0", straight
assert stamina == "Endurance", stamina
print("test_fun_events OK")
