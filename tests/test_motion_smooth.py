"""卡顿检查（刘海、嘴、马尾尾部先后都“一卡一卡”，都是同一个原因——会动的骨头隔好几帧才设一次，
每次跳一大步。以后改任何会动的部位都要过这条检查）。

模拟 95 帧/秒下的几种情况（悬停说话、东张西望、起步快飞再急停），按默认设置和实机常用设置各跑一遍，
记下每一帧结束时每根会动的骨头（马尾、裙摆、刘海、嘴）的朝向（没设的帧就停在上次设的朝向），算每帧转了多少：
  - 动得快不算卡（马尾迎风拍打本来就快），速度“突然变了”才算卡：相邻两帧的转动差超过 MAX_JERK 度就不通过。
    隔几帧设一次的骨头是“停、停、停、跳”，这一项一定过不了；一下子跳过去的（开关、门槛、一阶平滑起步）也过不了
  - 每帧转动也不许大得离谱（MAX_SPEED）
加新的会动骨头时，把它放进 flowStep（或单独的每帧函数）里，这里自动会量到；量不到就在 SIM 里加上。"""
import math
import pathlib
from lupa import lua54

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"
MAX_JERK = 1.2    # 度/帧：相邻两帧转动的差。隔帧跳一下、门槛一跳都会超过（迎风快拍的马尾梢正常摆动约 1.0）
MAX_SPEED = 8.0   # 度/帧（95 帧/秒下约 760°/秒）
NBANGS = 9        # 薇莉瑟 v3.7 绑骨后刘海 9 根（rig 日志“刘海/鬓发短骨头： 9 根”）
# 两种马尾：v3.7 整条一根骨链（第 4、5 节）；v4.0 起每边分两组发束（hairlock1/2，rig 日志“双马尾分束”）
MODELS = {"整条马尾": 0, "分束马尾": 2}

SIM = r'''
local M = require("uebuddy")
local CUR = {}
HIST = {}
FR = 0
local COMP = {}
function COMP:IsValid() return true end
function COMP:GetBoneIndex(n)
  local k = tonumber(tostring(n):match("^bang(%d+)$"))
  if k and k > NBANGS then return -1 end
  local j = tonumber(tostring(n):match("^hairlock(%d+)"))
  if j and j > NLOCKS then return -1 end
  return 1
end
function COMP:GetBoneRotationByName(n, sp) return { Pitch = 0, Yaw = 0, Roll = 0 } end
function COMP:SetBoneRotationByName(n, r, sp) CUR[n] = M.rotToQuat(r) end
-- 子骨头跟着父骨头走（引擎里按组件空间设的骨头存的是相对父骨头的朝向）：分束短骨头 hairlock 挂在第 3 节上，
-- 第 3 节设了而它这帧没设时，它的朝向 = 第 3 节新朝向 × 它相对第 3 节的朝向
local SETQ, LOC = {}, {}
local rawSet = COMP.SetBoneRotationByName
COMP.SetBoneRotationByName = function(self, n, r, sp)
  rawSet(self, n, r, sp)
  n = tostring(n)
  local q = M.rotToQuat(r)
  SETQ[n] = q
  local side = n:match("^hairlock%d+%.(%a)$")
  if side then
    local pq = SETQ["twintail3." .. side]
    LOC[n] = pq and M.qmul({ X = -pq.X, Y = -pq.Y, Z = -pq.Z, W = pq.W }, q)
  end
  side = n:match("^twintail3%.(%a)$")
  if side then
    for j = 1, 4 do
      local c = "hairlock" .. j .. "." .. side
      if LOC[c] then CUR[c] = M.qmul(q, LOC[c]) end
    end
  end
end
local P = M.loadPoses(COMP, "/Game/Buddies/SK_Velissea.SK_Velissea")
local buddy = { comp = COMP, poses = P }
local x, v, yaw, t = 0, 0, 0, 0
local dt = 1 / 95
local function frame(cfg, speedTarget, accel, talking, glance)
  FR = FR + 1
  t = t + dt
  if v < speedTarget then v = math.min(speedTarget, v + accel * dt) else v = math.max(speedTarget, v - accel * 2 * dt) end
  x = x + v * dt
  buddy.headD = M.rotToQuat({ Pitch = 3 * math.sin(t * 1.3), Yaw = glance, Roll = 2 * math.sin(t * 0.9) })
  local m = { t = t, dt = dt, frame = FR, talking = talking, st = { speed = v, yaw = yaw, pos = { X = x, Y = 0, Z = 0 } } }
  for k, val in pairs(cfg) do m[k] = val end
  local n = M.flowStep(buddy, P, m, {})
  local row = { n = n }
  for b, q in pairs(CUR) do row[b] = { q.X, q.Y, q.Z, q.W } end
  HIST[FR] = row
end
function RUN(cfg)
  local g = 0
  for i = 1, 380 do frame(cfg, 0, 0, true, 0) end                       -- 悬停说话 4 秒
  for i = 1, 190 do g = math.min(30, g + 75 * dt); frame(cfg, 0, 0, false, g) end   -- 东张西望：头转 30°（每秒 75°）
  for i = 1, 190 do g = math.max(0, g - 75 * dt); frame(cfg, 0, 0, false, g) end
  for i = 1, 290 do frame(cfg, 600, 900, true, 0) end                   -- 起步快飞（边飞边说）
  for i = 1, 290 do frame(cfg, 0, 1500, false, 0) end                   -- 急停
  return FR
end
'''

CFGS = {
    "默认": "{}",
    "实机常用": "{ flowAmp = 1.6, hairFlapDeg = 8, hairWindMul = 1.2, hairDamp = 0.4, bangAmp = 3 }",
}


def _rotvec(a, b):
    """a 相对 b 转了多少（转动向量，度）"""
    ax, ay, az, aw = a
    bx, by, bz, bw = -b[0], -b[1], -b[2], b[3]
    x = aw * bx + ax * bw + ay * bz - az * by
    y = aw * by - ax * bz + ay * bw + az * bx
    z = aw * bz + ax * by - ay * bx + az * bw
    w = aw * bw - ax * bx - ay * by - az * bz
    if w < 0:
        x, y, z, w = -x, -y, -z, -w
    s = math.sqrt(max(0.0, 1 - w * w))
    if s < 1e-9:
        return (0.0, 0.0, 0.0)
    ang = math.degrees(2 * math.acos(min(1.0, w)))
    return (x / s * ang, y / s * ang, z / s * ang)


def _lua(nlocks):
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end; '
              f'NBANGS = {NBANGS}; NLOCKS = {nlocks}')
    return L


def run(cfg, nlocks=0):
    """返回 {骨头: (最大转动差, 最大每帧转动, 出现在第几帧)}，每帧设骨头次数的列表，总帧数"""
    L = _lua(nlocks)
    L.execute(SIM)
    frames = L.eval(f"RUN({cfg})")
    hist = L.globals().HIST
    rows = []
    calls = []
    for i in range(1, frames + 1):
        r = hist[i]
        calls.append(r["n"])
        rows.append({k: tuple(r[k][j] for j in (1, 2, 3, 4)) for k in r if k != "n"})
    res = {}
    for b in set().union(*rows):
        prev, jerk, speed, at = None, 0.0, 0.0, 0
        for i in range(1, frames):
            if b not in rows[i] or b not in rows[i - 1]:
                prev = None
                continue
            w = _rotvec(rows[i][b], rows[i - 1][b])
            speed = max(speed, math.sqrt(sum(c * c for c in w)))
            if prev is not None:
                j = math.sqrt(sum((w[k] - prev[k]) ** 2 for k in range(3)))
                if j > jerk:
                    jerk, at = j, i + 1
            prev = w
        res[b] = (jerk, speed, at)
    return res, calls, frames


def test_moving_bones_never_jump():
    bad = []
    for (model, nl), (name, cfg) in ((a, b) for a in MODELS.items() for b in CFGS.items()):
        name = model + name
        res, calls, frames = run(cfg, nl)
        kinds = {b.rstrip("0123456789.LR") for b in res}
        assert {"twintail", "skirt", "bang", "mouth_up", "mouth_lo"} <= kinds, kinds
        assert ("hairlock" in kinds) == (nl > 0), kinds
        for b, (jerk, speed, at) in sorted(res.items()):
            if jerk > MAX_JERK:
                bad.append(f"{name}：{b} 第 {at} 帧转动突然变了 {jerk:.2f}°（上限 {MAX_JERK}°）")
            if speed > MAX_SPEED:
                bad.append(f"{name}：{b} 一帧转了 {speed:.1f}°（上限 {MAX_SPEED}°）")
    assert not bad, "\n".join(bad)


def test_engine_calls_per_frame():
    """性能：飘荡每帧调引擎的次数。马尾 6 根（分束的 8 根）每帧都设；裙摆、刘海、嘴按需要设，最多再加 HumanFlowPerFrame（14），
    平均要少得多（悬停约 10、快飞约 13）。改了以后平均涨上去，要想清楚值不值"""
    for (model, nl), (name, cfg) in ((a, b) for a in MODELS.items() for b in CFGS.items()):
        name = model + name
        res, calls, frames = run(cfg, nl)
        tails = 4 + 2 * nl if nl else 6   # 每边：第 1、3 节 + 第 5 节或每组一根
        assert max(calls) <= tails + 14, (name, max(calls))
        assert sum(calls) / frames <= 12.5, (name, sum(calls) / frames)
        hover = calls[100:380]
        assert sum(hover) / len(hover) <= 12.5, (name, sum(hover) / len(hover))


def test_tails_set_every_frame():
    """马尾是动得最快的，必须每帧都设（不能轮流分名额）。分束的模型：第 4、5 节没权重、不设；
    每组短骨头跟着第 3 节走，偏了才设（悬停时隔两三帧一次，快飞时几乎每帧），平顺由 test_moving_bones_never_jump 管"""
    for nl, want, never in ((0, ["twintail1.L", "twintail3.R", "twintail5.L"], ["hairlock1.L"]),
                            (2, ["twintail1.L", "twintail3.R"], ["twintail4.L", "twintail5.L", "twintail5.R"])):
        L = _lua(nl)
        L.execute(SIM.replace("function COMP:SetBoneRotationByName(n, r, sp) CUR[n] = M.rotToQuat(r) end",
                              "CNT = {}\nfunction COMP:SetBoneRotationByName(n, r, sp) CNT[n] = (CNT[n] or 0) + 1 end"))
        frames = L.eval("RUN({})")
        cnt = L.globals().CNT
        assert all(cnt[b] == frames for b in want), (nl, frames, [(b, cnt[b]) for b in want])
        assert all(cnt[b] is None for b in never), (nl, [(b, cnt[b]) for b in never])
        if nl:
            locks = [cnt[f"hairlock{j}.{s}"] for j in (1, 2) for s in "LR"]
            assert all(c and frames * 0.2 < c < frames for c in locks), (frames, locks)


def test_hair_locks_move_apart():
    """分束：两组发束不能完全同步（不然和整条一坨一样），但也只错开几度（不会散开、穿插）"""
    L = _lua(2)
    L.execute(SIM)
    frames = L.eval("RUN({})")
    hist = L.globals().HIST
    diffs = []
    for i in range(1, frames + 1):
        r = hist[i]
        a, b = r["hairlock1.L"], r["hairlock2.L"]
        d = abs(sum(a[k] * b[k] for k in (1, 2, 3, 4)))
        diffs.append(math.degrees(2 * math.acos(min(1.0, d))))
    assert max(diffs[100:380]) > 2.0, max(diffs[100:380])   # 悬停时两组也有前后错开
    assert max(diffs) < 25.0, max(diffs)
