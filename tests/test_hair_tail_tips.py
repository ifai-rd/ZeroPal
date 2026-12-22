"""头发非常僵硬。双马尾第 4、5 节原来不设，下半截跟着第 3 节像一根棍子。
现在这两节也飘：用第 3 节的姿势转角和迎风方向，再叠自己（更大、更慢半拍）的摆动。"""
import pathlib
from lupa import lua54

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    return L


def test_tail_tips_flow_and_follow_tail3():
    L = new_lua()
    res = L.execute(r'''
    local M = require("uebuddy")
    local SETS = {}
    local COMP = {}
    function COMP:IsValid() return true end
    function COMP:GetBoneIndex(n) if n:match("^hairlock") then return -1 end return 1 end   -- v3.7：没有分束骨头
    function COMP:GetBoneRotationByName(n, sp) return { Pitch = 0, Yaw = 0, Roll = 0 } end
    function COMP:SetBoneRotationByName(n, r, sp) SETS[n] = (SETS[n] or 0) + 1 end
    local P = M.loadPoses(COMP, "/Game/Buddies/SK_Velissea.SK_Velissea")
    assert(P, "姿势表没加载")
    local f4 = P.flowOf["twintail4.L"]
    local f5 = P.flowOf["twintail5.R"]
    local buddy = { comp = COMP, poses = P }
    -- 站姿：第 3 节有转角，第 4、5 节跟着用这个转角
    P.cur["twintail3.L"] = { X = 0.3, Y = 0, Z = 0, W = math.sqrt(1 - 0.09) }
    for i = 1, 120 do
      M.flowStep(buddy, P, { t = i / 60, dt = 1 / 60, frame = i, flowPerFrame = 6, st = { speed = 0 } }, {})
    end
    return f4 and f4.poseOf, f5 and f5.poseOf, SETS["twintail4.L"] or 0, SETS["twintail5.R"] or 0, #P.tailFlow
    ''')
    up4, up5, n4, n5, ntail = res
    assert up4 == "twintail3.L" and up5 == "twintail3.R"
    # 马尾只设第 1、3、5 节（每帧都设），第 4 节跟着第 3 节走
    assert n5 >= 119 and n4 == 0, (n4, n5)
    assert ntail == 10
