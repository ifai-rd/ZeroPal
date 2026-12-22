"""视线和头整体缩放（v4.0 B2 起眼白、虹膜分两层，虹膜要能左右 15°、上下 8° 转着看东西；头整体缩小约 5%）。
检查：
  - 找得到 iris.L/R 两根骨头；
  - 换注视点时眼睛先到、头后到，头到了以后眼睛回到正中附近（眼睛相对头的偏转不会一直挂着）；
  - 任何时候都不超过姿势表给的上限（上、下不一样：往下会穿出眼白，绑骨时收小了）；
  - 眼跳很快但平顺（五次曲线，不是一下跳过去），两只眼转得一样；
  - 眨眼、闭眼时不动虹膜；平时偏了才设，平均每帧不到 1 次引擎调用；
  - 头整体缩放只设一次，眨眼用的眼睛原来的缩放跟着乘上去。"""
import math
import pathlib

from lupa import lua54

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"
FPS = 95

SIM = r'''
M = require("uebuddy")
local seed = 4242
RAND = function() seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648 end
SETS, SCALES = {}, {}
local COMP = {}
function COMP:IsValid() return true end
function COMP:GetBoneIndex(n) if n:match("^hairlock") or n == "iris_L" or n == "iris_R" then return -1 end return 1 end
function COMP:GetBoneRotationByName(n, sp) return { Pitch = 0, Yaw = 0, Roll = 0 } end
function COMP:GetBoneScaleByName(n, sp) return { X = 2, Y = 2, Z = 2 } end
function COMP:SetBoneRotationByName(n, r, sp) SETS[#SETS + 1] = { FR, n, M.rotToQuat(r) } end
function COMP:SetBoneScaleByName(n, s, sp) SCALES[#SCALES + 1] = { FR, n, s.X, s.Y, s.Z } end
P = M.loadPoses(COMP, "/Game/Buddies/SK_Velissea.SK_Velissea")
P.lib.iris = { left = 15, right = 15, up = 8, down = 6 }
buddy = { comp = COMP, poses = P, bones = { head = M.ID }, eyes = M.findEyes(COMP) }
P.rest.head = M.ID
FR = 0
function STEP(t, extra)
  FR = FR + 1
  local m = { t = t, dt = 1 / 95, rand = RAND }
  for k, v in pairs(extra or {}) do m[k] = v end
  buddy.attn = buddy.attn or {}
  local a = M.attention(buddy.attn, m)
  buddy.headQ = M.rotToQuat(a)
  if m.blinking then buddy.eyes.level = 0.5 else buddy.eyes.level = 1 end
  local n = M.gazeStep(buddy, P, m)
  local G = P.gaze or {}
  return n, G.setY or 0, G.setP or 0, a.Yaw, a.Pitch
end
'''


def sim(secs=60, extra="nil"):
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute(SIM)
    rows = []
    for i in range(1, secs * FPS + 1):
        rows.append(L.eval(f"{{STEP({i / FPS}, {extra})}}"))
    return L, [tuple(r[j] for j in (1, 2, 3, 4, 5)) for r in rows]


def test_finds_iris_bones():
    L, _ = sim(1)
    assert int(L.eval("#P.iris")) == 2
    assert L.eval("P.iris[1].b") == "iris.L" and L.eval("P.iris[2].b") == "iris.R"


def test_gaze_stays_within_limits_and_leads_head():
    L, rows = sim(90)
    ys = [r[1] for r in rows]
    ps = [r[2] for r in rows]
    assert max(abs(y) for y in ys) <= 15.01
    assert max(ps) <= 8.01 and min(ps) >= -6.01
    assert max(abs(y) for y in ys) > 5, "往旁边看一眼时眼睛要先转过去"
    # 眼睛先到：头开始转的那几帧，眼睛相对头的偏转已经很大；头停下来以后，偏转回到小范围（只剩小小的挪动）
    head = [r[3] for r in rows]
    lead = 0
    for i in range(10, len(rows) - 40):
        if abs(head[i + 40] - head[i]) > 8 and abs(head[i] - head[i - 1]) < 1e-6:   # 头接下来要大转
            ahead = max(abs(ys[j]) for j in range(i, i + 12))
            if ahead > 4:
                lead += 1
    assert lead >= 3, lead
    settled = [abs(ys[i]) for i in range(1, len(rows)) if abs(head[i] - head[i - 1]) < 1e-6]
    assert sum(settled) / len(settled) < 2.0, "头停着时眼睛应该基本在正中（只有 2° 以内的小挪动）"


def _rotdiff(a, b):
    d = abs(sum(a[k] * b[k] for k in ("X", "Y", "Z", "W")))
    return math.degrees(2 * math.acos(min(1.0, d)))


def test_saccades_smooth_and_both_eyes_same():
    L, rows = sim(60)
    sets = L.globals().SETS
    by = {}
    for i in range(1, len(sets) + 1):
        fr, n, q = sets[i][1], sets[i][2], sets[i][3]
        by.setdefault(n, {})[fr] = {k: q[k] for k in ("X", "Y", "Z", "W")}
    assert set(by) == {"iris.L", "iris.R"}
    assert by["iris.L"].keys() == by["iris.R"].keys(), "两只眼每次一起设"
    # 头不动（模拟里头的组件空间朝向 = 注意力），只看虹膜相对头的转角：每帧最多转多少、相邻两帧差多少
    yaw = [r[1] for r in rows]
    pit = [r[2] for r in rows]
    v = [math.hypot(yaw[i] - yaw[i - 1], pit[i] - pit[i - 1]) for i in range(1, len(rows))]
    assert max(v) < 4.0, max(v)   # 眼跳 0.06～0.15 秒，每帧不到 4°
    jerk = max(abs(v[i] - v[i - 1]) for i in range(1, len(v)))
    assert jerk < 1.2, jerk       # 和头发一样的卡顿上限（MAX_JERK）；一下跳过去的会到 10° 以上


def test_no_iris_while_blinking_and_few_calls():
    L, rows = sim(30, "{ blinking = true }")
    assert sum(r[0] for r in rows) == 0
    L, rows = sim(60)
    calls = sum(r[0] for r in rows) / len(rows)
    assert 0.05 < calls < 1.0, calls


def test_head_scale_once_and_eyes_follow():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute(SIM)
    L.execute('P.lib.headScale = 0.95')
    for i in range(5):
        L.execute('FR = FR + 1; M.headScaleStep(buddy, P, { headScale = 1 })')
    sc = L.globals().SCALES
    assert len(sc) == 1 and sc[1][2] == "head" and abs(sc[1][3] - 1.9) < 1e-6, [tuple(sc[i]) for i in sc]
    assert abs(L.eval("buddy.eyes.rest[1].X") - 1.9) < 1e-6
    assert L.eval("buddy.eyes.level") == -1   # 下一帧按新缩放重设眼睛
    L.execute('M.headScaleStep(buddy, P, { headScale = 1.02 })')   # 设置里再调：按新比例再设一次
    assert len(sc) == 2 and abs(sc[2][3] - 2 * 0.95 * 1.02) < 1e-6
    assert abs(L.eval("buddy.eyes.rest[1].X") - 2 * 0.95 * 1.02) < 1e-6
