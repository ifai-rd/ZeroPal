"""飞起来时双马尾迎风：起飞头发慢半拍扬起、摆动变快；停下来落回时往下多甩一点（后摇）再静下来；
摆动相位是累加的，变速时不跳；迎风时只轮流设双马尾，每帧引擎调用数不变。"""
import math
import pathlib
from lupa import lua54

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def test_lift_lags_and_overshoots():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    res = L.execute(r'''
    local M = require("uebuddy")
    local P = {}
    local function run(speed, secs)
      local out = {}
      for i = 1, math.floor(secs * 60) do
        local H = M.hairWind(P, { dt = 1/60, st = { speed = speed } })
        out[#out + 1] = H.lift
      end
      return out
    end
    local up = run(600, 3)
    local down = run(0, 3)
    local maxJump = 0
    local prev
    for i = 1, 200 do
      local H = M.hairWind(P, { dt = 1/60, st = { speed = (i % 40 < 20) and 600 or 100 } })
      if prev then maxJump = math.max(maxJump, math.abs(((H.ph - prev) + math.pi) % (2 * math.pi) - math.pi)) end
      prev = H.ph
    end
    local minDown = 1
    for _, v in ipairs(down) do minDown = math.min(minDown, v) end
    return up[6], up[60], up[180], minDown, down[180], maxJump
    ''')
    early, one, three, mn, settled, jump = res
    print(f"起飞 0.1 秒 {early:.2f}，1 秒 {one:.2f}，3 秒 {three:.2f}；停下最低 {mn:.2f}，3 秒后 {settled:.2f}；每帧相位最多走 {jump:.2f}")
    assert early < 0.15, "头发有惯性，不能一下子扬起"
    assert one > 0.6 and abs(three - 1) < 0.1
    assert mn < -0.05, "停下时往下多甩一点"
    assert abs(settled) < 0.08
    assert jump < 2 * math.pi * 3 / 60 + 1e-6, "相位连续，不跳"


def test_skirt_wind():
    """裙摆迎风：后片往外掀得最多、前片往里贴腿，后缘拍打比前片大，总角度不超过上限。"""
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    res = L.execute(r'''
    local M = require("uebuddy")
    local function th(i, lift, ph, mx)
      local f = { kind = "skirt", a = 2 * math.pi * i / 8, i = i }
      local q = M.flowQuat(f, 0, 1, nil, { lift = lift, ph = ph or 0, skirt = 1, skirtDeg = 16, skirtFlapDeg = 5, skirtMax = mx or 22 })
      -- 往外掀为正：转轴是 (sin a, cos a, 0)
      local s = q.X * math.sin(f.a) + q.Y * math.cos(f.a)
      return math.deg(2 * math.atan(s, q.W))
    end
    local function swing(i)
      local lo, hi = 1e9, -1e9
      for k = 0, 99 do local v = th(i, 1, k * 0.0628 / 0.62 * 1) lo = math.min(lo, v) hi = math.max(hi, v) end
      return hi - lo
    end
    local worst = 0
    for i = 0, 7 do for k = 0, 50 do worst = math.max(worst, math.abs(th(i, 1.3, k * 0.3, 10))) end end
    return th(4, 1, 0), th(0, 1, 0), swing(4), swing(0), worst
    ''')
    back, front, sw_back, sw_front, worst = res
    print(f"后片往外 {back:.1f}°，前片 {front:.1f}°，后片拍打 {sw_back:.1f}°，前片 {sw_front:.1f}°，上限 10° 时最大 {worst:.1f}°")
    assert back > 8 and front < 0, "后片兜风往外，前片贴腿"
    assert sw_back > sw_front * 1.5, "后缘拍得更大"
    assert worst <= 10 + 3.6, "掀起不超过上限（静风小摆另算，最多 3.5°）"


if __name__ == "__main__":
    test_lift_lags_and_overshoots()
    test_skirt_wind()
    print("ok")


def test_no_jump_when_stopping():
    """停下后头发还会顿两下。扬起量 lift 落回、冲过 0 再回来时，发梢和裙摆的角度每帧都要连续，不能跳。"""
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    worst = L.execute(r'''
    local M = require("uebuddy")
    local P = {}
    local tip = { b = "twintail3.L", kind = "tail", k = 3, side = 1 }
    local sk = { b = "skirt4", kind = "skirt", a = math.pi, i = 4 }
    local prev, worst = {}, 0
    for i = 1, 60 * 6 do
      local sp = (i < 60 * 2) and 600 or 0     -- 飞 2 秒，然后停下 4 秒
      local H = M.hairWind(P, { dt = 1/60, st = { speed = sp } })
      for _, f in ipairs({ tip, sk }) do
        local q = M.flowQuat(f, i / 60, 1, nil, H)
        local p = prev[f.b]
        if p and i > 60 * 2 + 30 then   -- 停下半秒后：飞的时候拍打本来就快，只看落回的过程
          local d = math.abs(q.X * p.X + q.Y * p.Y + q.Z * p.Z + q.W * p.W)
          worst = math.max(worst, 2 * math.deg(math.acos(math.min(1, d))))
        end
        prev[f.b] = q
      end
    end
    return worst
    ''')
    assert worst < 1, ("停下后相邻两帧角度跳了（原来约 9.6 度）", worst)
