"""人形角色的朝向：
- 看一眼角色或镜头：原来整个人转 120~180°、露后背 → 上身最多转 15°，头补最多 30°。
- 平时：原来和角色同向只侧 50°，镜头里一直是后背 → 侧 120°，能看到侧脸。
- 说话：原来整个人转 90° 朝角色、侧面对镜头 → 身体转最多 20°，头补上。
小精灵（没有 glanceLimit）还是原来的样子。"""
import pathlib
from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def run(limit):
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    return L.execute(r'''
    local limit = ...
    local cfg = {}
    for k, v in pairs(require("config")) do cfg[k] = v end
    cfg.PerchDelay = 99999
    local gl = limit and { body = cfg.HumanGlanceBody, head = cfg.HumanGlanceHead,
                           toCam = cfg.HumanIdleTurnToCamera, talkBody = cfg.HumanTalkTurn } or nil
    local F = require("follow")
    local f = F.new(cfg)
    local function ad(a, b) local d = (b - a) % 360; if d > 180 then d = d - 360 end; return math.abs(d) end
    local p = {X = 0, Y = 0, Z = 0}
    -- 角色朝 +X 跑（镜头在身后 camYaw=0，镜头方向是 180°），然后站着不动
    for i = 1, 120 do
      p = {X = p.X + 10, Y = 0, Z = 0}
      f:step(1/60, {player = p, playerVel = {X = 600, Y = 0, Z = 0}, camYaw = 0, glanceLimit = gl})
    end
    local nBack, n, maxHead, headStep, prevH, nHead, maxOff = 0, 0, 0, 0, nil, 0, 0
    local o
    for i = 1, 120 * 60 do
      o = f:step(1/60, {player = p, playerVel = {X = 0, Y = 0, Z = 0}, camYaw = 0, glanceLimit = gl})
      if i > 240 then
        n = n + 1
        if ad(o.yaw, 180) > 100 then nBack = nBack + 1 end      -- 镜头看到的主要是后背
        maxOff = math.max(maxOff, ad(o.yaw, 180))
        maxHead = math.max(maxHead, math.abs(o.glanceHead))
        if math.abs(o.glanceHead) > 5 then nHead = nHead + 1 end
        if prevH then headStep = math.max(headStep, math.abs(o.glanceHead - prevH)) end
        prevH = o.glanceHead
      end
    end
    local idleYaw = o.yaw
    for i = 1, 180 do o = f:step(1/60, {player = p, playerVel = {X = 0, Y = 0, Z = 0}, camYaw = 0, glanceLimit = gl, talking = true}) end
    local toP = math.deg(math.atan(p.Y - o.pos.Y, p.X - o.pos.X))
    return nBack / n, maxOff, maxHead, headStep, nHead, ad(o.yaw, 180), math.abs(o.glanceHead), ad(o.yaw, toP)
    ''', limit)


back, off, head, step, nh, talkCam, talkHead, talkToP = run(True)
print(f"人形：后背对镜头 {back:.0%}，离正对镜头最多 {off:.0f}°，头最大 {head:.0f}°（单帧 {step:.2f}°，转头帧 {nh}）；"
      f"说话时离正对镜头 {talkCam:.0f}°，头 {talkHead:.0f}°，身体离朝角色 {talkToP:.0f}°")
assert back < 0.05, "平时不能一直背对镜头"
assert off < 100, "看一眼时也不能转成背对镜头"
assert nh > 0 and head <= 30.01, "看一眼由头补上，头不超过 30°"
assert step < 2.5, "头要慢慢转，不能跳"
assert talkCam < 90, "说话时不能整个人侧过去/背过去"
assert talkHead > 5, "说话时头转向角色"

back0, off0, head0, _, _, talkCam0, _, talkToP0 = run(False)
print(f"小精灵（无限制）：后背对镜头 {back0:.0%}，头 {head0:.0f}°，说话时身体离朝角色 {talkToP0:.0f}°")
assert back0 > 0.5 and head0 == 0 and talkToP0 < 10
print("PASS human glance")
