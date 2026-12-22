"""飞的时候别穿进角色身体。换边、镜头一转、角色转身时，她飞的路线不从角色身上穿过去。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_lua import new_lua  # noqa: E402

RUN = r'''
local clearance, scenario = ...
local cfg = require("config")
cfg.BodyClearance = clearance
local F = require("follow")
local f = F.new(cfg)
local minD, pushes = 1e9, 0
for i = 1, 60 * 8 do
  local t = i / 60
  local yaw = 0
  local p = { X = 0, Y = 0, Z = 0 }
  local v = { X = 0, Y = 0, Z = 0 }
  if scenario == "swap" then
    if i == 60 * 3 then f:setMode("shoulder_left") end
  elseif scenario == "camera" then
    if t > 3 then yaw = 180 end                       -- 镜头一下子转到背后：锚点换到另一侧
  elseif scenario == "turn" then
    if t > 2 then yaw = math.min(180, (t - 2) * 360) end   -- 半秒转半圈
  end
  local out = f:step(1/60, { player = p, playerVel = v, camYaw = yaw, camPitch = -10,
                             camPos = { X = -300 * math.cos(math.rad(yaw)), Y = -300 * math.sin(math.rad(yaw)), Z = 60 }, fps = 60 })
  local dz = f.pos.Z - p.Z
  if t > 1 and dz > -100 and dz < 95 then
    minD = math.min(minD, math.sqrt(f.pos.X ^ 2 + f.pos.Y ^ 2))
  end
end
return minD, f.bodyPushes or 0
'''


def test_never_inside_body():
    L = new_lua()
    for sc in ("swap", "camera", "turn"):
        before, _ = L.execute(RUN, 0, sc)
        L = new_lua()
        after, pushes = L.execute(RUN, 55, sc)
        L = new_lua()
        print(f"{sc}：不推时最近 {before:.0f} 厘米，推开后最近 {after:.0f} 厘米（推了 {pushes} 帧）")
        assert after >= 54.9, (sc, after)


def test_normal_follow_untouched():
    """平时跟着飞、站定飘着时离得够远，一次都不用推（不改变原来的位置）。"""
    L = new_lua()
    _, pushes = L.execute(RUN, 55, "none")
    assert pushes == 0, pushes


if __name__ == "__main__":
    test_never_inside_body()
    test_normal_follow_untouched()
    print("ok")
