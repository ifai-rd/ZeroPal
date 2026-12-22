"""站着不动时头发一动不动，有点奇怪；建议跟着人物的动作摆来摆去。
马尾跟着头慢半拍（弹簧，会冲过头再晃回来）、转身时往后拖、起步往后甩急停往前甩；只用 Lua 里已有的数，不多调引擎。"""
import math
import pathlib
from lupa import lua54

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute('M = require("uebuddy")')
    return L


def deg(q):
    return 2 * math.degrees(math.acos(min(1, abs(q.W))))


def test_tails_follow_head_late_and_overshoot():
    L = new_lua()
    L.execute('''
    H, buddy, A = {}, { headD = M.rotToQuat({ Pitch = 0, Yaw = 20, Roll = 0 }) }, {}
    for i = 1, 300 do
      M.hairInertia({}, { dt = 1 / 95, st = {} }, buddy, H, 1 / 95)
      A[i] = H.inQ
    end
    ''')
    a = [deg(L.eval(f"A[{i}]")) for i in range(1, 301)]
    assert a[2] < 3, "第一帧只跟一点（慢半拍）"
    assert max(a) > 22, "会冲过头"
    assert abs(a[-1] - 20) < 1.5, "最后停在头的角度"


def test_turning_drags_tails_and_off_switch():
    L = new_lua()
    L.execute('''
    function run(k)
      local H, mx = {}, 0
      for i = 1, 60 do
        local m = { dt = 1 / 95, hairInertia = k, st = { yaw = i * 2, pos = { X = 0, Y = 0, Z = 0 } } }   -- 每秒转 190°
        M.hairInertia({}, m, {}, H, 1 / 95)
        if H.inQ then mx = math.max(mx, 2 * math.deg(math.acos(math.min(1, math.abs(H.inQ.W))))) end
      end
      return mx, H.inQ
    end
    ''')
    mx, q = L.eval("run(1)")
    assert 8 < mx <= 25.01
    assert q.Z * L.eval("M.rotToQuat({ Pitch = 0, Yaw = -10, Roll = 0 })").Z > 0, "往转身的反方向拖"
    mx0, q0 = L.eval("run(0)")
    assert mx0 == 0 and q0 is None


def test_start_and_stop_swing_back_and_forward():
    L = new_lua()
    L.execute('''
    H, F = {}, {}
    local x, v = 0, 0
    for i = 1, 190 do
      local dt = 1 / 95
      v = (i < 60) and math.min(400, v + 1500 * dt) or ((i < 120) and 400 or math.max(0, v - 3000 * dt))
      x = x + v * dt
      M.hairInertia({}, { dt = dt, st = { yaw = 0, pos = { X = x, Y = 0, Z = 0 } } }, {}, H, dt)
      F[i] = H.inF
    end
    ''')
    f = [L.eval(f"F[{i}]") for i in range(1, 191)]
    assert max(f[:80]) > 0.1, "起步：往后甩"
    assert min(f[120:]) < -0.15, "急停：往前甩"
    assert max(abs(x) for x in f) <= 0.6


def test_no_extra_engine_calls():
    src = (SCRIPTS / "uebuddy.lua").read_text(encoding="utf-8")
    body = src[src.index("function M.hairInertia"):]
    body = body[:body.index("\nend\n")]
    assert "U.call" not in body and "U.ok" not in body
