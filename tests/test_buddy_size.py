"""人形角色大小可调，最大 1.2 米。
设置页按厘米换算 BuddyScale；游戏里变大后自动离远、放低、脚往下放，跑步时不挡在前面路中间，和角色身体也多留距离。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from spiritpal.settings_store import buddy_height_cm, buddy_scale_for_height  # noqa: E402
from test_lua import new_lua  # noqa: E402


def test_height_conversion():
    assert abs(buddy_height_cm(1.0, 0.85) - 36.55) < 0.1
    ps = buddy_scale_for_height(120, 0.85)
    assert abs(ps - 3.283) < 0.01, ps            # 实机试过 3.3 合适
    assert abs(buddy_height_cm(ps, 0.85) - 120) < 0.01
    assert abs(buddy_height_cm(buddy_scale_for_height(300, 0.85), 0.85) - 120) < 0.01, "最大 1.2 米"
    assert buddy_scale_for_height(36, 0.85) == 1.0 and buddy_scale_for_height(37, 0.85) == 1.0, "拖回默认那一格就是正好 1"


RUN = r'''
local buddyH, speed = ...
local cfg = require("config")
local F = require("follow")
local f = F.new(cfg)
local yaw = 0
local p = { X = 0, Y = 0, Z = 0 }
local fwdMax, sideSum, n, minD = -1e9, 0, 0, 1e9
for i = 1, 60 * 6 do
  p = { X = p.X + speed / 60, Y = 0, Z = 0 }
  local out = f:step(1/60, { player = p, playerVel = { X = speed, Y = 0, Z = 0 }, camYaw = yaw, camPitch = -10,
      camPos = { X = p.X - 300, Y = 0, Z = 60 }, fps = 60, buddyH = buddyH })
  if i > 180 then
    local dx, dy = f.pos.X - p.X, f.pos.Y - p.Y
    fwdMax = math.max(fwdMax, dx)
    sideSum, n = sideSum + dy, n + 1
    minD = math.min(minD, math.sqrt(dx * dx + dy * dy))
  end
end
return fwdMax, sideSum / n, minD, f.pos.Z - p.Z
'''


def run(buddyH, speed):
    L = new_lua()
    return L.execute(RUN, buddyH, speed)


def test_follow_scales_with_size():
    small = run(None, 0)
    same = run(36.5, 0)
    big = run(120, 0)
    print(f"站定：默认 横向 {small[1]:.0f} 高 {small[3]:.0f}；1.2 米 横向 {big[1]:.0f} 高 {big[3]:.0f}")
    assert abs(small[1] - same[1]) < 1 and abs(small[3] - same[3]) < 1, "默认大小什么都不变"
    assert big[1] > small[1] + 45, "变大后离远"
    assert big[3] < small[3] - 25, "变大后放低"


def test_big_buddy_does_not_lead_on_run():
    small = run(None, 700)
    big = run(120, 700)
    print(f"冲刺：默认 最靠前 {small[0]:.0f}、横向 {small[1]:.0f}；1.2 米 最靠前 {big[0]:.0f}、横向 {big[1]:.0f}、最近 {big[2]:.0f}")
    assert big[0] < small[0] - 20, "大个子跑步时不往前冲"
    assert big[1] > small[1] + 40, "跑步时也在侧面，不在路中间"
    assert big[2] > 90


def test_foot_offset_only_for_bones_buddies():
    src = (ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts/uebuddy.lua").read_text(encoding="utf-8")
    assert 'cfg.BuddyAnimMode == "bones"' in src and "SizeFootK" in src


TOWARD = r'''
local buddyH, mode = ...
local cfg = require("config")
local F = require("follow")
local f = F.new(cfg)
if mode then f:setMode(mode) end
local p = { X = 0, Y = 0, Z = 0 }
local worst, n = 1e9, 0
local hz = 0
for i = 1, 60 * 5 do
  -- 镜头在 -X 方向 300 厘米、朝 +X；角色朝镜头跑（-X），镜头跟着退
  local sp = i > 60 and -600 or 0
  p = { X = p.X + sp / 60, Y = 0, Z = 0 }
  f:step(1/60, { player = p, playerVel = { X = sp, Y = 0, Z = 0 }, camYaw = 0, camPitch = -10,
      camPos = { X = p.X - 300, Y = 0, Z = 60 }, fps = 60, buddyH = buddyH })
  if i > 120 then
    -- 她在镜头和角色之间、而且离镜头到角色这条线很近 = 挡住角色
    local along = f.pos.X - (p.X - 300)
    if along > 0 and along < 300 then worst = math.min(worst, math.abs(f.pos.Y - p.Y)) end
    hz = math.max(hz, f.pos.Z - p.Z)
  end
end
return worst, hz
'''


def test_big_buddy_not_between_camera_and_player():
    L = new_lua()
    worst, _ = L.execute(TOWARD, 120, None)
    print(f"1.2 米、角色朝镜头跑：在镜头和角色之间时离中线最近 {worst:.0f} 厘米")
    assert worst > 100


def test_above_mode_falls_back_when_big():
    small = new_lua().execute(TOWARD, None, "above")[1]
    big = new_lua().execute(TOWARD, 120, "above")[1]
    print(f"头顶模式最高：默认 {small:.0f}，1.2 米 {big:.0f}")
    assert big < small - 60, "大个子不飞到头顶上"


TURN = r'''
local buddyH = ...
local cfg = require("config")
local F = require("follow")
local f = F.new(cfg)
local p = { X = 0, Y = 0, Z = 0 }
local blocked = 0
for i = 1, 60 * 6 do
  local t = i / 60
  -- 镜头先在 +X 一侧（角色面向镜头），2 秒时角色转身往 -X 跑，镜头 0.5 秒内绕到角色身后（+X → -X 那一侧的反面）
  local yaw = 180
  if t > 2 then yaw = 180 - math.min(180, (t - 2) * 360) end
  local sp = t > 2 and 600 or 0
  local vx = sp * math.cos(math.rad(yaw))
  local vy = sp * math.sin(math.rad(yaw))
  p = { X = p.X + vx / 60, Y = p.Y + vy / 60, Z = 0 }
  local cam = { X = p.X - 300 * math.cos(math.rad(yaw)), Y = p.Y - 300 * math.sin(math.rad(yaw)), Z = 60 }
  f:step(1/60, { player = p, playerVel = { X = vx, Y = vy, Z = 0 }, camYaw = yaw, camPitch = -10, camPos = cam, fps = 60, buddyH = buddyH })
  if t > 2 then
    local sx, sy = p.X - cam.X, p.Y - cam.Y
    local sl = math.sqrt(sx * sx + sy * sy)
    local qx, qy = f.pos.X - cam.X, f.pos.Y - cam.Y
    local tp = (qx * sx + qy * sy) / (sl * sl)
    local lat = math.abs((qx * -sy + qy * sx) / sl)
    if tp > 0.05 and tp < 1 and lat < 40 then blocked = blocked + 1 end
  end
end
return blocked / 60
'''


def test_big_buddy_gets_out_of_camera_line_on_turn():
    secs = new_lua().execute(TURN, 120)
    print(f"1.2 米、角色转身往前跑：挡在镜头和角色之间 {secs:.2f} 秒")
    assert secs < 0.25


SWAP = r'''
local buddyH, clear = ...
local cfg = require("config")
local F = require("follow")
local f = F.new(cfg)
local p = { X = 0, Y = 0, Z = 0 }
local arrived, jump, prev = nil, 0, nil
for i = 1, 60 * 8 do
  local t = i / 60
  if i == 180 then f:setMode("shoulder_left") end
  f:step(1/60, { player = p, playerVel = { X = 0, Y = 0, Z = 0 }, camYaw = 0, camPitch = -10,
      camPos = { X = -300, Y = 0, Z = 60 }, fps = 60, buddyH = buddyH, clear = (i >= 180) and clear or 1 })
  if prev then jump = math.max(jump, math.sqrt((f.pos.X - prev.X)^2 + (f.pos.Y - prev.Y)^2)) end
  prev = { X = f.pos.X, Y = f.pos.Y }
  if i > 180 and not arrived and f.pos.Y < -50 then arrived = (i - 180) / 60 end
end
return arrived or 99, jump
'''


def test_big_buddy_swaps_shoulder_smoothly():
    for clear in (1, 0.2):
        t, jump = new_lua().execute(SWAP, 120, clear)
        print(f"1.2 米换肩（射线通畅度 {clear}）：{t:.2f} 秒到左边，每帧最多移动 {jump:.1f} 厘米")
        assert t < 1.8, "换肩不卡住"
        assert jump < 20, "不猛冲"


if __name__ == "__main__":
    test_big_buddy_swaps_shoulder_smoothly()
    test_big_buddy_gets_out_of_camera_line_on_turn()
    test_big_buddy_not_between_camera_and_player()
    test_above_mode_falls_back_when_big()
    test_height_conversion()
    test_follow_scales_with_size()
    test_big_buddy_does_not_lead_on_run()
    test_foot_offset_only_for_bones_buddies()
    print("ok")
