"""刘海、鬓发一动不动。绑骨给每片加了挂在头上的短骨头 bang1…，游戏里每帧轮流设一根：
跟着头现在的转角走（不和脸分开），再叠很小的往前飘动；风大时飘得多一点。"""
import math
import pathlib
from lupa import lua54

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    return L


def test_bangs_follow_head_and_sway_a_little():
    L = new_lua()
    res = L.execute(r'''
    local M = require("uebuddy")
    local SETS, LAST = {}, {}
    local COMP = {}
    function COMP:IsValid() return true end
    function COMP:GetBoneIndex(n) if n:match("^hairlock") or (n:match("^bang") and tonumber(n:sub(5)) > 3) then return -1 end return 1 end
    function COMP:GetBoneRotationByName(n, sp) return { Pitch = 0, Yaw = 0, Roll = 0 } end
    function COMP:SetBoneRotationByName(n, r, sp) SETS[#SETS + 1] = n; LAST[n] = M.rotToQuat(r) end
    local P = M.loadPoses(COMP, "/Game/Buddies/SK_Velissea.SK_Velissea")
    local buddy = { comp = COMP, poses = P }
    -- 头往左转 30°
    buddy.headQ = { X = 0, Y = 0, Z = math.sin(math.rad(15)), W = math.cos(math.rad(15)) }
    local maxOff = 0
    for i = 1, 300 do
      SETS = {}
      M.bangStep(buddy, P, { t = i / 60, frame = i })
      assert(#SETS == 1, "每帧只设一根")
      local q = LAST.bang1
      if q then
        local d = math.abs(q.X * buddy.headQ.X + q.Y * buddy.headQ.Y + q.Z * buddy.headQ.Z + q.W * buddy.headQ.W)
        maxOff = math.max(maxOff, 2 * math.deg(math.acos(math.min(1, d))))
      end
    end
    return #P.bangs, maxOff
    ''')
    n, off = res
    assert n == 3
    assert 0.5 < off < 8, f"跟着头转、自己只小幅飘：最大偏离头 {off:.1f}°"


def test_no_bangs_no_calls():
    L = new_lua()
    n = L.execute(r'''
    local M = require("uebuddy")
    return M.bangStep({ comp = {} }, { bangs = {}, rest = {} }, { t = 0 })
    ''')
    assert n == 0


def test_rig_finds_bangs_by_tip():
    root = pathlib.Path(__file__).resolve().parents[1]
    rig = (root / "tools/ue_buddy/rig_humanoid.py").read_text(encoding="utf-8")
    assert "def find_bangs" in rig and "def skin_bangs" in rig and "BANG_TIPS" in rig


def test_bangs_and_skirt_set_when_they_drift():
    """刘海、裙摆按“偏了多少”设（刘海飘得卡、马尾尾部卡）：每根都会被设到；偏得不够就不设；
    马尾每帧都设（第 1、3、5 节）"""
    L = new_lua()
    L.execute(r'''
    M = require("uebuddy")
    SETS = {}
    local COMP = {}
    function COMP:IsValid() return true end
    function COMP:GetBoneIndex(n) if n:match("^hairlock") then return -1 end return 1 end   -- v3.7：没有分束骨头
    function COMP:GetBoneRotationByName(n, sp) return { Pitch = 0, Yaw = 0, Roll = 0 } end
    function COMP:SetBoneRotationByName(n, r, sp) SETS[#SETS + 1] = n end
    function RUN(stepDeg)
      local P = M.loadPoses(COMP, "/Game/Buddies/SK_Velissea.SK_Velissea")
      local buddy = { comp = COMP, poses = P }
      local per, cnt = {}, {}
      for i = 1, 190 do
        SETS = {}
        M.flowStep(buddy, P, { t = i / 95, dt = 1 / 95, frame = i, flowStepDeg = stepDeg, st = { speed = 0 } }, {})
        per[#per + 1] = #SETS
        for _, n in ipairs(SETS) do cnt[n] = (cnt[n] or 0) + 1 end
      end
      local mx, sum = 0, 0
      for _, v in ipairs(per) do mx = math.max(mx, v); sum = sum + v end
      local every = M.flowLists(P)
      return mx, sum / #per, cnt, #P.bangs, #every
    end
    ''')
    mx, avg, cnt, nb, ne = L.eval("RUN(nil)")
    cnt = dict(cnt.items())
    assert ne == 6 and mx <= 6 + 14, (ne, mx)
    assert nb > 0
    for i in range(1, nb + 1):
        assert cnt.get(f"bang{i}", 0) >= 3, (i, cnt.get(f"bang{i}"))
    for i in range(8):
        assert cnt.get(f"skirt{i}", 0) >= 3, (i, cnt.get(f"skirt{i}"))
    assert cnt["twintail3.L"] == 190
    # 门槛调大（30°）：静止悬停时刘海、裙摆只在开头设一次
    mx, avg2, cnt, nb, ne = L.eval("RUN(30)")
    cnt = dict(cnt.items())
    assert cnt.get("bang1") == 1 and cnt.get("skirt3") == 1, cnt
    assert avg2 < avg


def test_bang_and_neck_weights_applied_in_girl_rig():
    """刘海权重、脖子过渡要在人形（rig_girl）里做，不是小动物那条路"""
    root = pathlib.Path(__file__).resolve().parents[1]
    rig = (root / "tools/ue_buddy/rig_humanoid.py").read_text(encoding="utf-8")
    girl = rig[rig.index("def rig_girl"):]
    girl = girl[:girl.index("\ndef ", 10)]
    assert "skin_bangs(obj)" in girl and "skin_neck_top(" in girl
