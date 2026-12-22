"""人形角色走路奔跑时不要变小；飞起来要有前摇后摇（起步往前冲、停下往后仰一下再回正），不像气球。"""
import pathlib
from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def run(human):
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    return L.execute(r'''
    local human = ...
    local cfg = {} for k, v in pairs(require("config")) do cfg[k] = v end
    local f = require("follow").new(cfg)
    local p = {X = 0, Y = 0, Z = 0}
    local function I(vx) return {player = p, playerVel = {X = vx, Y = 0, Z = 0}, camYaw = 0,
        noFlap = human or nil, anchorStill = human or nil, bobScale = human and 0 or 1} end
    for i = 1, 120 do f:step(1/60, I(0)) end
    local minSize, maxPitchRun, minPitchRun = 1, -99, 99
    local o
    for i = 1, 240 do p = {X = p.X + 600 / 60, Y = 0, Z = 0}; o = f:step(1/60, I(600))
      minSize = math.min(minSize, o.scaleMul)
      maxPitchRun = math.max(maxPitchRun, o.pitch); minPitchRun = math.min(minPitchRun, o.pitch) end
    local runPitch = o.pitch
    local maxBack, sign = -99, 0
    local crossings, prev = 0, nil
    for i = 1, 240 do o = f:step(1/60, I(0))
      maxBack = math.max(maxBack, o.pitch)
      if prev and (prev - 0) * (o.pitch - 0) < 0 then crossings = crossings + 1 end
      prev = o.pitch end
    return minSize, runPitch, minPitchRun, maxBack, o.pitch
    ''', human)


size, runP, minP, back, endP = run(True)
print(f"人形：最小大小 {size:.2f}，奔跑前倾 {runP:.1f}°（最低 {minP:.1f}°），停下最多后仰 {back:.1f}°，最后 {endP:.1f}°")
assert size > 0.999, "走路奔跑时不变小"
assert minP < runP - 2, "起步时要比匀速时多前冲一点（前摇）"
assert back > 2, "停下时要往后仰一下（后摇）"
assert abs(endP) < 1.5, "最后回正"
size0, *_ = run(False)
assert size0 < 0.95, "小精灵跑起来照旧变小"
print("PASS human lean/size")
