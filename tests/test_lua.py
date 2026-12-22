"""离线测试游戏内 Lua 模块（不需要游戏）。用 lupa 跑 Lua 5.4。"""
import os, sys, json, tempfile, pathlib
from lupa import lua54
ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"

def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    return L

def test_follow():
    L = new_lua()
    res = L.execute(r'''
    local cfg = require("config")
    local F = require("follow")
    local f = F.new(cfg)
    local player = {X=0,Y=0,Z=0}
    local out
    local maxJump = 0
    local prev
    -- 1) 静止 5 秒：应在肩膀附近，然后进入巡游
    for i=1,300 do
      out = f:step(1/60, {player=player, playerVel={X=0,Y=0,Z=0}, camYaw=0})
      if prev then local d=math.sqrt((out.pos.X-prev.X)^2+(out.pos.Y-prev.Y)^2+(out.pos.Z-prev.Z)^2); if d>maxJump then maxJump=d end end
      prev=out.pos
    end
    local idle = f.idleBlend
    -- 2) 以 600cm/s 向 +X 跑 3 秒
    for i=1,180 do
      player = {X=player.X+10, Y=0, Z=0}
      out = f:step(1/60, {player=player, playerVel={X=600,Y=0,Z=0}, camYaw=0})
      local d=math.sqrt((out.pos.X-prev.X)^2+(out.pos.Y-prev.Y)^2+(out.pos.Z-prev.Z)^2); if d>maxJump then maxJump=d end
      prev=out.pos
    end
    local dist = math.sqrt((out.pos.X-player.X)^2+(out.pos.Y-player.Y)^2)
    local side = out.pos.Y
    -- 3) 瞬移 50 米：应闪现
    player = {X=player.X+5000, Y=0, Z=0}
    local o3 = f:step(1/60, {player=player, playerVel={X=0,Y=0,Z=0}, camYaw=0})
    -- 4) 帧率无关：30fps 和 144fps 跑 2 秒结果相近
    local function run(fps)
      local g = F.new(cfg); local p={X=0,Y=0,Z=0}; local o
      for i=1,fps*2 do p={X=p.X+600/fps,Y=0,Z=0}; o=g:step(1/fps,{player=p,playerVel={X=600,Y=0,Z=0},camYaw=0}) end
      return o.pos.X - p.X
    end
    return idle, dist, side, o3.teleported, maxJump, run(30), run(144), f:cycleMode(), f:cycleMode(), f:cycleMode()
    ''')
    idle, dist, side, tele, maxjump, r30, r144, m1, m2, m3 = res
    print(f"idleBlend={idle:.2f} 跑动中距离={dist:.0f}cm 侧向Y={side:.0f} 闪现={tele} 单帧最大位移={maxjump:.1f}cm 30fps={r30:.1f} 144fps={r144:.1f} 模式循环={m1},{m2},{m3}")
    assert idle > 0.8
    assert 40 < dist < 220, dist
    assert side > 30          # 右肩：Y>0
    assert tele
    assert maxjump < 40       # 平滑无跳变
    assert abs(r30 - r144) < 25
    assert (m1, m2, m3) == ("shoulder_left", "above", "shoulder_right")

def test_json_wrap():
    L = new_lua()
    s, w = L.execute(r'''
    local U = require("util")
    return U.json({a=1, b="中\"文\n", c={1,2,3}, d=true, e=1.5, f={}}), U.wrap("你好呀大侠今天又被打趴下了吗哈哈哈哈哈哈哈哈", 8, 6)
    ''')
    d = json.loads(s)
    assert d == {"a": 1, "b": "中\"文\n", "c": [1, 2, 3], "d": True, "e": 1.5, "f": {}}, d
    assert all(len(x) <= 8 for x in w.split("\n")), w
    print("json ok:", s, "| wrap:", w.replace("\n", "/"))

def test_bridge():
    L = new_lua()
    d = tempfile.mkdtemp()
    inbox = pathlib.Path(d, "inbox.txt")
    inbox.write_text("#epoch\tA\nsay\t你好\t3\nemote\thappy\n", encoding="utf-8")
    r1 = L.execute(f'''
    B = require("bridge").new([[{d}]])
    local c = B:poll()
    B:event("player_died", {{deaths=3}})
    B:writeState({{map="test", hp=10}})
    return #c, c[1][1], c[1][2], c[2][2]
    ''')
    assert r1 == (2, "say", "你好", "happy"), r1
    # 追加一行 → 只返回新的那行
    with open(inbox, "a", encoding="utf-8") as f: f.write("talk\t1\n")
    r2 = L.execute('local c=B:poll(); return #c, c[1][1]')
    assert r2 == (1, "talk"), r2
    # 不完整的行（没写完换行）不处理
    with open(inbox, "a", encoding="utf-8") as f: f.write("say\t半")
    assert L.execute('return #B:poll()') == 0
    # 换 epoch（程序清空了 inbox）→ 从头开始
    inbox.write_text("#epoch\tB\nmode\tabove\n", encoding="utf-8")
    r3 = L.execute('local c=B:poll(); return #c, c[1][2]')
    assert r3 == (1, "above"), r3
    assert pathlib.Path(d, "ack.txt").read_text() == "B\t1"
    ev = json.loads(pathlib.Path(d, "events.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert ev["type"] == "player_died" and ev["deaths"] == 3
    st = json.loads(pathlib.Path(d, "state.json").read_text(encoding="utf-8"))
    assert st["map"] == "test"
    print("bridge ok")

def test_gamestate():
    L = new_lua()
    events = L.execute(r'''
    _G.FindAllOf = function() return {} end
    local cfg = require("config")
    local ev = {}
    local GS = require("gamestate")
    local g = GS.new(cfg, function(n, d) ev[#ev+1] = n end)
    local hp = 1000
    local function obj(t) t.IsValid = function() return true end; return t end
    local pawn = obj({ K2_GetActorLocation=function() return {X=0,Y=0,Z=0} end })
    pawn.AttributeSetBase = obj({ Health={CurrentValue=0}, MaxHealth={CurrentValue=1000} })
    local statics = { GetCurrentLevelName=function() return "MapA" end }
    local function tick(h) pawn.AttributeSetBase.Health.CurrentValue=h; g.nextBossScan=0; g:update({pawn=pawn, world={}, statics=statics}) end
    tick(1000); tick(700); tick(200); tick(0); tick(1000)
    statics.GetCurrentLevelName=function() return "MapB" end; tick(1000)
    return table.concat(ev, ",")
    ''')
    print("events:", events)
    for e in ["big_hit", "combat_start", "low_hp", "player_died", "player_respawned", "map_changed"]:
        assert e in events, e

def test_gamestate_pbz_attrs():
    """影之刃零实机：最大血量叫 Health_Max（没有 MaxHealth）；血量会停在 0.x；站着不动分三次说。"""
    L = new_lua()
    out = L.execute(r'''
    _G.FindAllOf = function() return {} end
    local clock = 0
    os.clock = function() return clock end
    local cfg = require("config")
    local ev, data = {}, {}
    local GS = require("gamestate")
    local g = GS.new(cfg, function(n, d) ev[#ev+1] = n; data[n] = d end)
    local function obj(t) t.IsValid = function() return true end; return t end
    local pawn = obj({ K2_GetActorLocation=function() return {X=0,Y=0,Z=0} end })
    pawn.AttributeSetBase = obj({ Health={CurrentValue=500}, Health_Max={CurrentValue=500} })
    local statics = { GetCurrentLevelName=function() return "PBZ_Xigu_WP" end }
    local function tick(h, dt)
        clock = clock + (dt or 0.1)
        pawn.AttributeSetBase.Health.CurrentValue = h; g.nextBossScan = 0
        g:update({pawn=pawn, world={}, statics=statics})
    end
    tick(500); tick(100); tick(0.4); tick(500)
    local died = data.player_died and data.player_died.deaths or 0
    local maxSeen = g.hpMax
    -- 站着不动 4 分钟（不在打架）
    ev = {}
    local stages = {}
    for i = 1, 2500 do tick(500, 0.1); if data.idle_long and data.idle_long.stage ~= stages[#stages] then stages[#stages+1] = data.idle_long.stage end end
    return table.concat({tostring(maxSeen), tostring(died), table.concat(stages, "/")}, "|")
    ''')
    mx, died, stages = out.split("|")
    assert float(mx) == 500, out
    assert died == "1", out
    assert stages == "1/2/3", out


def test_antics():
    L = new_lua()
    out = L.execute(r'''
    local cfg = require("config")
    local A = require("antics")
    local ev, data = {}, {}
    local a = A.new(cfg, function(n, d) ev[#ev+1] = n; data[n] = d end)
    local t = 0
    local function s(x, y, z, o)
        o = o or {}
        t = t + 0.25
        a:update({ now = t, pos = {X=x, Y=y, Z=z}, accel = o.accel, hp = o.hp or 1000, hpMax = 1000,
                   dead = o.dead or false, combat = o.combat or false, stamina = o.st, staminaMax = o.st and 100 })
    end
    -- 残血 6 秒没回血 → 催喝药；然后一口回 40% → 喝药了
    for i = 1, 26 do s(0, 0, 0, {hp = 200, combat = true}) end
    s(0, 0, 0, {hp = 600})
    -- 从 20 米高处掉下来
    for i = 0, 8 do s(0, 0, 2000 - i * 250) end
    s(0, 0, 0); s(0, 0, 0)
    -- 推着摇杆原地不动 5 秒
    for i = 1, 22 do s(0, 0, 0, {accel = {X=500, Y=0, Z=0}}) end
    -- 体力见底
    s(0, 0, 0, {st = 5})
    -- 一直绕着半径 8 米的圈跑 3 分钟（不打架）
    for i = 1, 720 do local ang = i * 0.08; s(800 * math.cos(ang), 800 * math.sin(ang), 0) end
    -- 传送不算摔
    s(0, 0, 90000); s(0, 0, 0)
    return table.concat(ev, ",") .. "|" .. tostring(data.fell and data.fell.meters) .. "|" .. tostring(data.healed and data.healed.wasLow)
    ''')
    print("antics:", out)
    evs, meters, was_low = out.split("|")
    evs = evs.split(",")
    for e in ["need_heal", "healed", "fell", "stuck", "low_stamina", "wander"]:
        assert e in evs, e
    assert evs.count("fell") == 1, evs
    assert evs.count("need_heal") == 1, evs
    assert int(meters) == 20, meters
    assert was_low == "true"

    # 正常赶路不该被当成绕圈或卡墙
    quiet = L.execute(r'''
    local cfg = require("config")
    local A = require("antics")
    local ev = {}
    local a = A.new(cfg, function(n) ev[#ev+1] = n end)
    for i = 1, 1200 do a:update({ now = i * 0.25, pos = {X = i * 100, Y = 0, Z = 0}, accel = {X=500,Y=0,Z=0}, hp = 1000, hpMax = 1000 }) end
    return table.concat(ev, ",")
    ''')
    assert quiet == "", quiet


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
