"""平时朝向：不再老盯着镜头。和角色看同一个方向（朝镜头侧一点），偶尔看一眼角色或镜头。"""
import pathlib
from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def run(idle_face, perch=True):
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    return L.execute(r'''
    local mode, perch = ...
    local cfg = {}
    for k, v in pairs(require("config")) do cfg[k] = v end
    cfg.IdleFace = mode
    if not perch then cfg.PerchDelay = 99999 end
    local F = require("follow")
    local f = F.new(cfg)
    local function ad(a, b) local d = (b - a) % 360; if d > 180 then d = d - 360 end; return math.abs(d) end
    local p = {X = 0, Y = 0, Z = 0}
    -- 角色先朝 +X 跑 2 秒（镜头在身后，camYaw = 0），然后站着不动 90 秒
    for i = 1, 120 do
      p = {X = p.X + 10, Y = 0, Z = 0}
      f:step(1/60, {player = p, playerVel = {X = 600, Y = 0, Z = 0}, camYaw = 0})
    end
    local nCam, nFwd, nPlayer, n, maxStep, prev = 0, 0, 0, 0, 0, nil
    for i = 1, 90 * 60 do
      local o = f:step(1/60, {player = p, playerVel = {X = 0, Y = 0, Z = 0}, camYaw = 0})
      if i > 120 then
        n = n + 1
        local yaw = o.yaw
        if ad(yaw, 180) < 30 then nCam = nCam + 1 end
        if ad(yaw, 0) < 60 then nFwd = nFwd + 1 end
        local toP = math.deg(math.atan(p.Y - o.pos.Y, p.X - o.pos.X))
        if ad(yaw, toP) < 25 then nPlayer = nPlayer + 1 end
        if prev then maxStep = math.max(maxStep, ad(prev, yaw)) end
        prev = yaw
      end
    end
    return nCam / n, nFwd / n, nPlayer / n, maxStep
    ''', idle_face, perch)


for perch in (False, True):
    cam, fwd, player, step = run("follow", perch)
    tag = "落肩" if perch else "飞着"
    print(f"{tag}：看镜头 {cam:.0%}，和角色同向 {fwd:.0%}，看角色 {player:.0%}，单帧最大转角 {step:.1f}°")
    assert cam < 0.15, "大部分时间不该对着镜头"
    assert cam > 0.005, "偶尔要看一眼镜头"
    assert fwd > 0.5, "多数时间和角色看同一个方向"
    assert player > 0.05, "偶尔转头看角色"
    assert step < 5.5, "转头要平滑"

cam2, fwd2, _, _ = run("camera", False)
print(f"旧（IdleFace=camera，飞着）：看镜头 {cam2:.0%}")
assert cam2 > 0.9 and fwd2 < 0.05
print("PASS idle facing")
