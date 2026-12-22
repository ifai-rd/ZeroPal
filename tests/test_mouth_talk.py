"""嘴有点小，说话时会张嘴吗？v3.7 模型嘴里藏了一片口腔，绑骨加了 mouth_up / mouth_lo 两根挂在头上的骨头。
游戏里说话时按音节一开一合（开口平滑追目标，最多每秒 100 次），不说话合上；张嘴从头发飘荡的名额里让，每帧引擎调用数不变。"""
import math
import pathlib
from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"

SETUP = r'''
local M = require("uebuddy")
package.loaded["pose_velissea"] = nil
local lib = require("pose_velissea")
lib.mouth = lib.mouth or { mouth_lo = { 0, 0.0449, 0, 0.999 }, mouth_up = { 0, -0.0703, 0, 0.9975 } }
SETS, LAST = {}, {}
COMP = {}
function COMP:IsValid() return true end
function COMP:GetBoneIndex(n) if n:match("^hairlock") then return -1 end return 1 end   -- v3.7：没有分束骨头
function COMP:GetBoneRotationByName(n, sp) return { Pitch = 0, Yaw = 0, Roll = 0 } end
function COMP:SetBoneRotationByName(n, r, sp) SETS[#SETS + 1] = n; LAST[n] = M.rotToQuat(r) end
P = M.loadPoses(COMP, "/Game/Buddies/SK_Velissea.SK_Velissea")
buddy = { comp = COMP, poses = P }
function run(frames, talking, fpf, t0)
  local per, mouth, mx = {}, 0, 0
  for i = 1, frames do
    SETS = {}
    M.flowStep(buddy, P, { t = (t0 or 0) + i / 95, dt = 1 / 95, frame = i, flowPerFrame = fpf or 6, st = { speed = 0 }, talking = talking }, {})
    mx = math.max(mx, #SETS)
    for _, n in ipairs(SETS) do if n:match("^mouth") then mouth = mouth + 1 end end
  end
  return mx, mouth
end
'''


def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute(SETUP)
    return L


def test_talking_opens_and_closes_mouth_within_budget():
    L = new_lua()
    assert L.eval("#P.mouth") == 2
    mx, mouth = L.eval("run(190, true, 6)")   # 2 秒，95 帧/秒
    assert mx <= 6 + 6, mx   # 马尾 6 根每帧都设 + 慢名额 6（张嘴从慢名额里让）
    assert 40 <= mouth <= 2 * 95 * 2 + 2, mouth   # 每帧最多一次、每次两根
    mx, mouth = L.eval("run(95, false, 6, 10)")
    assert 2 <= mouth <= 2 * 12, "不说话：几帧内平滑合上，之后不再设"
    assert L.eval("P.mouthLv") == 0
    mx, mouth = L.eval("run(95, false, 6, 12)")
    assert mouth == 0


def test_mouth_moves_smoothly():
    """嘴一卡一卡的。相邻两次设的开口差不能太大（原来一下跳三成多）"""
    L = new_lua()
    L.execute('''
    JUMP, PREV = 0, 0
    local M = require("uebuddy")
    for i = 1, 950 do
      local m = { t = i / 95, talking = (i % 400) < 300 }
      if M.mouthNeed(P, m) > 0 then
        JUMP = math.max(JUMP, math.abs(P.mouthLv - PREV)); PREV = P.mouthLv
        P.mouthQ = nil
      end
    end
    ''')
    assert L.eval("JUMP") < 0.2, L.eval("JUMP")


def test_mouth_needs_a_slot_even_when_flow_is_off():
    L = new_lua()
    mx, mouth = L.eval("run(95, true, 1)")
    assert mx <= 6 + 1 + 2 and mouth > 20, "名额只剩 1 根时：马尾 6 + 裙摆刘海至少 1 + 嘴 2"
    mx, mouth = L.eval("run(95, true, 0, 5)")
    assert mx <= 1 and mouth > 20, "关了飘荡也能张嘴"


def test_level_range_and_closed_when_silent():
    L = new_lua()
    lv = [L.eval(f"require('uebuddy').mouthLevel({{ talking = true, t = {i / 100} }})") for i in range(400)]
    assert min(lv) == 0 and max(lv) > 0.8
    assert sum(1 for v in lv if v > 0) > 250, "说话时大多数时间张着（音节之间偶尔合上）"
    assert L.eval("require('uebuddy').mouthLevel({ talking = false, t = 1 })") == 0
    assert L.eval("require('uebuddy').mouthLevel({ talking = true, t = 1, mouth = false })") == 0


def test_mouth_follows_head():
    L = new_lua()
    L.execute("buddy.headQ = { X = 0, Y = 0, Z = math.sin(math.rad(15)), W = math.cos(math.rad(15)) }")
    L.eval("run(20, false, 6)")   # 合着：正好等于头的转角 × 静止朝向
    L.execute("P.mouthLv = 0.5; P.mouthQ = nil")
    L.eval("run(3, false, 6)")
    q = L.eval("LAST.mouth_lo")
    h = L.eval("buddy.headQ")
    d = abs(q.X * h.X + q.Y * h.Y + q.Z * h.Z + q.W * h.W)
    assert 2 * math.degrees(math.acos(min(1, d))) < 0.5


def test_rig_adds_mouth_bones_and_exports_open_angles():
    rig = (ROOT / "tools/ue_buddy/rig_humanoid.py").read_text(encoding="utf-8")
    girl = rig[rig.index("def rig_girl"):]
    girl = girl[:girl.index("\ndef ", 10)]
    assert "find_mouth(obj)" in girl and "skin_mouth(obj)" in girl
    assert "mouth_open_quats(rig)" in rig and "MOUTH_UV" in rig and '"    mouth = {"' in rig


def test_hair_keeps_moving_while_talking_with_default_budget():
    L = new_lua()
    L.execute('''
    HAIR = 0
    for i = 1, 95 do
      SETS = {}
      require("uebuddy").flowStep(buddy, P, { t = i / 95, dt = 1 / 95, frame = i, flowPerFrame = 2, st = { speed = 0 }, talking = true }, {})
      assert(#SETS <= 6 + 1 + 2)
      for _, n in ipairs(SETS) do if not n:match("^mouth") then HAIR = HAIR + 1 end end
    end
    ''')
    assert L.eval("HAIR") >= 80
