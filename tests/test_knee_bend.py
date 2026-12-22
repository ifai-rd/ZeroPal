"""停止飞行、大腿往回收时膝盖像反折。大腿（游戏里叫 leg_l / leg_r）和小腿要同一个进度切换，
膝盖的弯曲角度要在两个姿势之间，不能比站直还往反方向弯。"""
import math

from test_uebuddy_poses import new_lua


def knee_series(L, side):
    th, sh = ("leg_l", "shin.L") if side == "L" else ("leg_r", "shin.R")
    return L.execute(r'''
    local th, sh = ...
    local out = {}
    local function rel()
      local a, b = BUDDY.poses.cur[th] or P.ID, BUDDY.poses.cur[sh] or P.ID
      -- 膝盖弯曲 = 小腿相对大腿多转的（组件空间增量：小腿 × 大腿⁻¹）
      local r = P.qmul(b, { X = -a.X, Y = -a.Y, Z = -a.Z, W = a.W })
      return r
    end
    for i = 1, 400 do
      local st = { speed = i <= 200 and 600 or 0 }
      P.pose(BUDDY, { part = function() return { Pitch = 0, Yaw = 0, Roll = 0 } end, frame = i,
        dt = 1 / 60, t = i / 60, st = st, talking = false, hold = 0, flowPerFrame = 2, flyBlend = 1.4, legLag = 0.35 })
      if i > 200 then out[#out + 1] = rel() end
    end
    return out
    ''', th, sh)


def test_knee_never_bends_backwards_when_landing():
    for side in ("L", "R"):
        L = new_lua()
        L.execute("BUDDY = P.build(BODY, CFG)")
        assert L.eval("P.isLegBone('leg_l') and P.isLegBone('shin.R') and not P.isLegBone('pelvis')")
        qs = knee_series(L, side)
        q0, q1 = qs[1], qs[len(qs)]
        ax = (q0.X, q0.Y, q0.Z)
        n = math.sqrt(sum(v * v for v in ax)) or 1
        ax = tuple(v / n for v in ax)
        sgn = lambda q: (1 if q.W >= 0 else -1)  # noqa: E731
        ang = lambda q: 2 * math.degrees(math.atan2(sgn(q) * (q.X * ax[0] + q.Y * ax[1] + q.Z * ax[2]), abs(q.W)))  # noqa: E731
        a0, a1 = ang(q0), ang(q1)
        lo, hi = min(a0, a1), max(a0, a1)
        worst = max(max(lo - ang(q), ang(q) - hi) for q in qs.values())
        print(f"{side} 膝盖：飞行 {a0:.1f}°，站立 {a1:.1f}°，过渡中超出范围最多 {worst:.1f}°")
        assert worst < 2, "膝盖在两个姿势之间，不反折"


if __name__ == "__main__":
    test_knee_never_bends_backwards_when_landing()
    print("ok")
