"""yolumo 头顶加一个会转的小螺旋桨。转速跟飞行速度走、有惯性；跟着头转；没有 rotor 骨头的模型不多调引擎。"""
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_uebuddy_poses import new_lua  # noqa: E402


def test_spin_rate_follows_speed_with_inertia():
    L = new_lua()
    hz = L.execute(r'''
    local R = { ang = 0, hz = 0 }
    local out = {}
    local function run(speed, secs, extra)
      for i = 1, math.floor(secs * 60) do
        local m = { dt = 1/60, st = { speed = speed } }
        for k, v in pairs(extra or {}) do m[k] = v end
        P.rotorSpin(R, m)
      end
      return R.hz
    end
    out[1] = run(0, 0.1)
    out[2] = run(0, 3)
    out[3] = run(600, 0.2)
    out[4] = run(600, 3)
    out[5] = run(0, 3, { eyesClosed = true })
    out[6] = run(0, 3, { rotor = 0 })
    return out
    ''')
    early, hover, accel, fast, doze, off = (hz[i] for i in range(1, 7))
    print(f"刚开始 {early:.2f}、悬停 {hover:.2f}、加速 0.2 秒 {accel:.2f}、快飞 {fast:.2f}、打瞌睡 {doze:.2f}、关掉 {off:.2f} 圈/秒")
    assert early < 0.6, "有惯性，慢慢转起来"
    assert abs(hover - 2.5) < 0.05 and abs(fast - 6) < 0.05
    assert hover < accel < fast, "加速是渐变的"
    assert abs(doze - 0.8) < 0.05 and off < 0.05


def test_rotor_follows_head_and_costs_nothing_without_bone():
    L = new_lua()
    L.execute(r'''
    COMP.GetBoneIndex = function(self, n) return 1 end   -- yolumo：有 rotor 骨头
    HEADQ = { Pitch = 0, Yaw = 0, Roll = 0 }
    COMP.GetBoneRotationByName = function(self, n, sp)
      if n == "head" then return HEADQ end
      return { Pitch = 0, Yaw = 0, Roll = 0 }
    end
    SETROT = {}
    COMP.SetBoneRotationByName = function(self, n, r, sp) SETS[#SETS + 1] = n; if n == "rotor" then SETROT[#SETROT + 1] = r end end
    BUDDY = { comp = COMP, rotor = P.findRotor(COMP) }
    ''')
    assert L.eval("BUDDY.rotor ~= nil")
    # 头转 30° 时，螺旋桨的朝向 = 头的转动 × 自转
    L.execute(r'''
    P.rotorStep(BUDDY, { dt = 1/60, st = { speed = 0 } })
    HEADQ = { Pitch = 0, Yaw = 30, Roll = 0 }
    P.rotorStep(BUDDY, { dt = 1/60, st = { speed = 0 } })
    ''')
    r = L.eval("SETROT[#SETROT]")
    q = L.globals().P.rotToQuat(r)
    hq = L.globals().P.rotToQuat(L.eval("HEADQ"))
    ang = L.eval("BUDDY.rotor.ang")
    # 绕 Y 自转后再乘头的转动：和头的转动比，差的就是自转角
    d = abs(q.X * hq.X + q.Y * hq.Y + q.Z * hq.Z + q.W * hq.W)
    diff = 2 * math.degrees(math.acos(min(1, d)))
    assert abs(diff - math.degrees(ang)) < 0.5, (diff, math.degrees(ang))
    # 没有 rotor 骨头：findRotor 返回 nil，rotorStep 什么都不调
    L.execute("COMP.GetBoneIndex = function(self, n) if n == 'rotor' then return -1 end return 1 end")
    assert L.eval("P.findRotor(COMP) == nil")
    n0 = L.eval("#SETS")
    L.execute("P.rotorStep({ comp = COMP }, { dt = 1/60 })")
    assert L.eval("#SETS") == n0


if __name__ == "__main__":
    test_spin_rate_follows_speed_with_inertia()
    test_rotor_follows_head_and_costs_nothing_without_bone()
    print("ok")
