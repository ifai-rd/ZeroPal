"""落地走路（不一定一直飘着，能下地走路更好）。
高清模型：你在地上走或站着时，它落到你身边地上跟着走，脚踩地面；一跑、一跳、一打架就起飞；
脚下是空的或台阶太高就飞着。地面高度：玩家脚底（胶囊体半高只读一次）+ 每 0.2 秒一条向下的射线。"""
import math
import pathlib

from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    return L


SIM = r'''
local Follow = require("follow")
local cfg = require("config")
function SIM(f, seconds, script)
  -- script(t) 返回 player, vel, extra(表)
  local zs, walks, out = {}, {}, nil
  local dt = 1 / 60
  for i = 1, math.floor(seconds / dt) do
    local t = i * dt
    local p, v, extra = script(t)
    local input = { player = p, playerVel = v, camYaw = 0, camPitch = -10, camPos = { X = p.X - 300, Y = p.Y, Z = p.Z + 60 },
      fps = 60, canWalk = true, playerFootZ = p.Z - 90, footOffset = 21 }
    for k, val in pairs(extra or {}) do input[k] = val end
    out = f:step(dt, input)
    zs[#zs + 1] = out.pos.Z
    walks[#walks + 1] = out.walk or 0
  end
  return out, zs, walks
end
function NEWF() return Follow.new(cfg) end
STAND = function(t) return { X = 0, Y = 0, Z = 90 }, { X = 0, Y = 0, Z = 0 } end
'''


def last(t, n):
    return [t[i] for i in range(len(t) - n + 1, len(t) + 1)]


def test_lands_beside_player_and_stands_on_ground():
    L = new_lua()
    L.execute(SIM)
    out, zs, walks = L.execute('local f = NEWF(); return SIM(f, 6, STAND)')
    z = last(zs, 60)
    print(f"站着 6 秒：在地上的程度 {out.walk:.2f}，高度 {min(z):.1f}~{max(z):.1f}（地面 0，模型半高 21）")
    assert out.walk > 0.95
    assert all(abs(v - 21) < 3 for v in z), "脚踩地面，不再上下飘"
    d = math.hypot(out.pos.X, out.pos.Y)
    # 实机：放在身后会出画面（镜头从背后取景，画面底边在角色腰部）。现在按镜头朝向站到角色前方
    assert out.pos.X > 120, f"站在镜头前方看得见的地方（X={out.pos.X:.0f}）"
    assert d < 260, f"不跑太远（{d:.0f}）"
    assert out.perch < 0.05, "能下地时不落肩"


def test_walks_along_and_steps():
    L = new_lua()
    L.execute(SIM)
    out, zs, walks = L.execute(r'''
local f = NEWF()
SIM(f, 4, STAND)
local steps = {}
local o, zs, w = SIM(f, 4, function(t) return { X = 180 * t, Y = 0, Z = 90 }, { X = 180, Y = 0, Z = 0 } end)
return o, zs, w
''')
    z = last(zs, 120)
    print(f"走路（1.8 米/秒）：在地上的程度 {out.walk:.2f}，速度 {out.speed:.0f}，高度 {min(z):.1f}~{max(z):.1f}")
    assert out.walk > 0.95 and out.speed > 120
    assert all(abs(v - 21) < 4 for v in z)
    assert out.wing < 0, "走路时翅膀收着"


def test_takes_off_when_running_jumping_fighting():
    L = new_lua()
    L.execute(SIM)
    res = L.execute(r'''
local function after(script, extra, secs)
  local f = NEWF()
  SIM(f, 5, STAND)
  local o, zs = SIM(f, secs or 1.2, function(t) local p, v = script(t); return p, v, extra end)
  return o.walk, o.pos.Z
end
local runW, runZ = after(function(t) return { X = 650 * t, Y = 0, Z = 90 }, { X = 650, Y = 0, Z = 0 } end)
local jumpW, jumpZ = after(function(t) return { X = 0, Y = 0, Z = 90 + 150 * t }, { X = 0, Y = 0, Z = 300 } end)
local fightW = after(STAND, { combat = true })
local cliffW = after(STAND, { groundZ = false })
local stepW = after(STAND, { groundZ = -150 })
local okW = after(STAND, { groundZ = 20 })
local offW = after(STAND, { canWalk = false })
return runW, runZ, jumpW, jumpZ, fightW, cliffW, stepW, okW, offW
''')
    runW, runZ, jumpW, jumpZ, fightW, cliffW, stepW, okW, offW = res
    print(f"跑：{runW:.2f} 高 {runZ:.0f}；跳：{jumpW:.2f}；打架：{fightW:.2f}；悬崖：{cliffW:.2f}；台阶太高：{stepW:.2f}；小台阶：{okW:.2f}；关掉：{offW:.2f}")
    assert runW < 0.05 and runZ > 60, "跑起来就飞"
    assert jumpW < 0.05, "跳起来就飞"
    assert fightW < 0.05, "打架就飞"
    assert cliffW < 0.05 and stepW < 0.05, "脚下是空的、台阶太高：飞着"
    assert okW > 0.95, "小台阶照样走"
    assert offW < 0.01


def test_follows_camera_slowly():
    L = new_lua()
    L.execute(SIM)
    res = L.execute(r'''
local f = NEWF()
SIM(f, 6, STAND)
local o1 = SIM(f, 0.3, function(t) return { X = 0, Y = 0, Z = 90 }, { X = 0, Y = 0, Z = 0 }, { camYaw = 90 } end)
local y1 = o1.pos.Y
local o2 = SIM(f, 5, function(t) return { X = 0, Y = 0, Z = 90 }, { X = 0, Y = 0, Z = 0 }, { camYaw = 90 } end)
return y1, o2.pos.X, o2.pos.Y
''')
    y1, x2, y2 = res
    print(f"镜头转 90 度：0.3 秒后 Y={y1:.0f}，5 秒后 ({x2:.0f}, {y2:.0f})")
    assert y1 < 120, "镜头一转不立刻跑过去"
    assert y2 > 120, "过一会儿换到镜头新的前方"


def test_step_hysteresis():
    L = new_lua()
    L.execute(SIM)
    res = L.execute(r'''
local f = NEWF()
-- 已经在地上：她脚下比角色高 74（实机台阶）也不起飞
SIM(f, 5, STAND)
local o1, _, w1 = SIM(f, 3, function(t) return { X = 0, Y = 0, Z = 90 }, { X = 0, Y = 0, Z = 0 }, { groundZ = 30 + 44 * math.abs(math.sin(t * 3)) } end)
local mn = 1
for i = 60, #w1 do if w1[i] < mn then mn = w1[i] end end
-- 飞着：高差 60 不落地
local g = NEWF()
local o2 = SIM(g, 5, function(t) return { X = 0, Y = 0, Z = 90 }, { X = 0, Y = 0, Z = 0 }, { groundZ = 60 } end)
return mn, o2.walk
''')
    mn, w2 = res
    print(f"台阶：在地上时最低 {mn:.2f}；飞着遇到 60 的高差 {w2:.2f}")
    assert mn > 0.95, "台阶上不来回落地、起飞"
    assert w2 < 0.05


def test_ground_spot_is_where_she_will_stand():
    # 实机：射线打在精灵当前位置，半空和地上来回换位置时测到的地面忽高忽低，“在地上”收敛不到 1。
    # 现在射线打在她要站的那个点（groundSpot），起飞前就知道
    L = new_lua()
    L.execute(SIM)
    sx, sy, px, py = L.execute('''
local f = NEWF()
SIM(f, 0.2, function(t) return { X = 0, Y = 0, Z = 90 }, { X = 0, Y = 0, Z = 0 }, { combat = true } end)
local a = f.groundSpot
local o = SIM(f, 6, STAND)
return a.X, a.Y, o.pos.X, o.pos.Y
''')
    assert abs(sx - 180) < 1 and abs(sy - 80) < 1, (sx, sy)
    assert abs(px - sx) < 40 and abs(py - sy) < 60, "落下来就站在测过地面的那个点附近"


def test_render_note():
    L = new_lua()
    note = L.execute('''
U = require("util")
local Body = require("body")
local b = Body.new(require("config"), nil)
local actor = { IsValid = function() return true end, WasRecentlyRendered = function() return false end,
  GetActorScale3D = function() return { X = 1, Y = 1, Z = 1 } end }
b.actor = actor
b.alive = function() return true end
b.parts = { { hd = true, comp = { IsValid = function() return true end,
  K2_GetComponentLocation = function() return { X = 1, Y = 2, Z = 3 } end,
  Bounds = { Origin = { X = 1, Y = 2, Z = 3 }, BoxExtent = { X = 20, Y = 20, Z = 21 } },
  IsVisible = function() return true end, bHiddenInGame = false,
  GetComponentScale = function() return { X = 1, Y = 1, Z = 1 } end } } }
return b:renderNote()
''')
    print("画面检查：", note)
    assert "最近画出来了 false" in note and "包围盒中心 (1, 2, 3)" in note and "可见 true" in note


def test_small_step_follows_ground():
    L = new_lua()
    L.execute(SIM)
    out, zs, _ = L.execute('local f = NEWF(); return SIM(f, 6, function(t) return { X = 0, Y = 0, Z = 90 }, { X = 0, Y = 0, Z = 0 }, { groundZ = 30 } end)')
    assert abs(zs[len(zs)] - 51) < 3, "踩在精灵脚下那级台阶上"


def test_ground_module():
    L = new_lua()
    res = L.execute(r'''
U = require("util")
U.log = function() end
local calls = { half = 0, trace = 0 }
local cap = { IsValid = function() return true end, GetScaledCapsuleHalfHeight = function() calls.half = calls.half + 1; return 96 end }
local pawn = { IsValid = function() return true end, CapsuleComponent = cap, GetAddress = function() return 1 end }
local mode = "hit"
local starts = {}
local ksl = { IsValid = function() return true end, LineTraceSingle = function(self, w, s, e, ch, complex, ignore, draw, hit)
  calls.trace = calls.trace + 1
  starts[#starts + 1] = s.X .. ":" .. s.Z .. ">" .. e.Z .. ":" .. #ignore
  if mode == "err" then error("坏了") end
  if mode == "miss" then return false end
  -- 角色脚下的地面在 20（角色位置其实在脚上方 116，不是胶囊算的 96），精灵那边是 30
  hit.ImpactPoint = { X = s.X, Y = s.Y, Z = (s.X == 0) and 20 or 30 }
  return true
end }
StaticFindObject = function(p) if p == "/Script/Engine.Default__KismetSystemLibrary" then return ksl end end
local G = require("ground").new({})
local ploc = { X = 0, Y = 0, Z = 136 }
local buddy = { X = 50, Y = 0, Z = 30 }
local actor = { IsValid = function() return true end }
local foot, gz
for i = 1, 60 do foot, gz = G:update(i / 60, "w", pawn, ploc, buddy, actor) end
local r1 = { foot, gz, calls.half, calls.trace, starts[1], G:describe() }
mode = "miss"
for i = 1, 30 do foot, gz = G:update(2 + i / 60, "w", pawn, ploc, buddy, actor) end
local r2 = gz
mode = "err"
G.nextTrace = 0; G:update(3, "w", pawn, ploc, buddy, actor)
G.nextTrace = 0; foot, gz = G:update(4, "w", pawn, ploc, buddy, actor)
local before = calls.trace
G.nextTrace = 0; G:update(5, "w", pawn, ploc, buddy, actor)
return r1[1], r1[2], r1[3], r1[4], r1[5], r1[6], r2, gz, foot, calls.trace - before
''')
    foot, gz, half_calls, traces, start, desc, miss, after_err, foot2, more = res
    print(f"脚底 {foot}，地面 {gz}，读半高 {half_calls} 次，1 秒射线 {traces} 次，第一条 {start}；{desc}")
    assert foot == 20, "以角色脚下的射线为准，不按胶囊体猜"
    assert gz == 30
    assert half_calls == 1, "胶囊体半高只读一次"
    assert 4 <= traces <= 6, "射线每 0.2 秒一次（角色、精灵轮流）"
    assert start.endswith(":2"), "射线忽略角色和精灵自己"
    assert "胶囊半高 96" in desc and "角色脚下射线 20" in desc
    assert miss is False, "脚下是空的"
    assert after_err is None and foot2 == 40 and more == 0, "出错两次后不再打射线，只用胶囊算的脚底"


def test_body_walk_motion():
    L = new_lua()
    B = L.eval('require("body")')[0]
    cfg = L.eval('require("config")')[0]
    hs = L.eval('{X = 1, Y = 1, Z = 1}')
    legs = []
    for i in range(40):
        walk = L.eval(f'{{ w = 1, step = {i * math.pi / 20}, mv = 1 }}')
        l = B.partMotion("leg_l", 0, 0, hs, cfg, None, None, walk).Pitch
        r = B.partMotion("leg_r", 0, 0, hs, cfg, None, None, walk).Pitch
        legs.append((l, r))
    assert max(l for l, _ in legs) > 20 and min(l for l, _ in legs) < -20, "腿迈得开"
    assert all(abs(l + r) < 1 for l, r in legs), "两条腿一前一后"
    zs = []
    for i in range(60):
        walk = L.eval(f'{{ w = 1, step = {i * 0.2}, mv = 0 }}')
        h, _, _ = B.hdMotion(i / 15, -20, hs, cfg, None, None, walk)
        zs.append(h.Translation.Z)
    assert max(abs(z) for z in zs) < 0.01, "站在地上不上下飘（脚别离地）"


if __name__ == "__main__":
    test_lands_beside_player_and_stands_on_ground()
    test_walks_along_and_steps()
    test_takes_off_when_running_jumping_fighting()
    test_follows_camera_slowly()
    test_step_hysteresis()
    test_ground_spot_is_where_she_will_stand()
    test_render_note()
    test_small_step_follows_ground()
    test_ground_module()
    test_body_walk_motion()
    print("PASS ground walk")
