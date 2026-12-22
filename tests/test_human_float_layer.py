"""晚：人形角色的分层漂浮（参考开源“数字生命”工程量的漂浮小伙伴数字，只用数字）。
慢层：站着时左右、上下、前后各自随机飘（几厘米，三路周期不同）；快层：身体约 1.3 秒上下一次，
手和身体反着来、腿比身体慢约 0.45 秒。"""
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_lua import new_lua  # noqa: E402


def corr(a, b):
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    sa = math.sqrt(sum((x - ma) ** 2 for x in a))
    sb = math.sqrt(sum((x - mb) ** 2 for x in b))
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb)


def test_slow_layer_drifts_a_few_cm():
    L = new_lua()
    r = L.execute(r'''
    local cfg = require("config"); local f = require("follow").new(cfg)
    local p = {X=0,Y=0,Z=0}
    local yl, yh, zl, zh = 1e9, -1e9, 1e9, -1e9
    for i = 1, 60 * 40 do
      local o = f:step(1/60, {player=p, playerVel={X=0,Y=0,Z=0}, camYaw=0, camPitch=-10,
                              camPos={X=-300,Y=0,Z=60}, fps=60, bobScale=0, floatLayer={side=4.3, up=3, fwd=1.3}})
      if i > 60 * 15 then
        yl, yh = math.min(yl, o.pos.Y), math.max(yh, o.pos.Y)
        zl, zh = math.min(zl, o.pos.Z), math.max(zh, o.pos.Z)
      end
    end
    return yh - yl, zh - zl
    ''')
    side, up = r
    assert 4 < side < 14, ("左右慢慢飘几厘米", side)
    assert 2.5 < up < 9, ("上下慢慢飘几厘米", up)
    print(f"慢层：左右 {side:.1f} 厘米，上下 {up:.1f} 厘米（峰峰值）")


def test_fast_layer_arms_against_body_legs_lag():
    L = new_lua()
    L.execute(r'''
    B = require("body")
    CF = { HumanLimbs = true, HumanLayer = true, HDBob = 1.3, HDBobHz = 0.77, HDYawDrift = 4, HDSwayDeg = 2 }
    ''')
    z, arm, leg, yaw = [], [], [], []
    for i in range(600):
        t = i / 60
        h = L.eval(f"B.hdMotion({t}, 0, nil, CF)")[0]
        z.append(h.Translation.Z)
        a = L.eval(f"B.partMotion('arm_r', {t}, 0, nil, CF)")
        arm.append(a.Roll or 0)
        lg = L.eval(f"B.partMotion('leg_r', {t + 0.45}, 0, nil, CF)")
        leg.append(lg.Pitch or 0)
    assert max(z) - min(z) > 2.0, "身体上下起伏"
    c_arm = corr(z, arm)
    c_leg = corr(z, leg)
    assert abs(c_arm) > 0.9, ("手跟着身体起伏一起动（反着）", c_arm)
    assert abs(c_leg) > 0.9, ("腿比身体慢约 0.45 秒", c_leg)
    print(f"快层：手和身体相关 {c_arm:.2f}，腿（推后 0.45 秒）相关 {c_leg:.2f}")


if __name__ == "__main__":
    test_slow_layer_drifts_a_few_cm()
    test_fast_layer_arms_against_body_legs_lag()
    print("ok")
