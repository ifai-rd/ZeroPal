"""
1. 角色走路时人形角色一颠一颠：扇翅托举（walk 每秒 3.4 下 2.5 厘米、run 4 厘米）和奔跑前后窜，人形没有翅膀，不该有。
2. 角色原地不动、转镜头时，她跟着镜头绕着角色飘来飘去。人形改成：角色不动就留在原地；走起来再慢慢转回镜头那一侧。"""
import math
import pathlib
from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    return L


def walk_bounce(human):
    L = lua()
    return L.execute(r'''
    local human = ...
    local cfg = {} for k, v in pairs(require("config")) do cfg[k] = v end
    local f = require("follow").new(cfg)
    local p = {X = 0, Y = 0, Z = 0}
    local zs = {}
    for i = 1, 600 do
      p = {X = p.X + 200 / 60, Y = 0, Z = 0}     -- 每秒 200 厘米，走路
      local o = f:step(1/60, {player = p, playerVel = {X = 200, Y = 0, Z = 0}, camYaw = 0,
        noFlap = human or nil, anchorStill = human or nil, bobScale = human and 0 or 1})
      if i > 300 then zs[#zs + 1] = o.pos.Z end
    end
    -- 高频抖动：相邻帧高度二阶差分的均方根
    local s, n = 0, 0
    for i = 2, #zs - 1 do local d = zs[i + 1] - 2 * zs[i] + zs[i - 1]; s = s + d * d; n = n + 1 end
    return math.sqrt(s / n)
    ''', human)


def cam_turn(human):
    L = lua()
    return L.execute(r'''
    local human = ...
    local cfg = {} for k, v in pairs(require("config")) do cfg[k] = v end
    local f = require("follow").new(cfg)
    local p = {X = 0, Y = 0, Z = 0}
    local function inp(cy, vx) return {player = p, playerVel = {X = vx or 0, Y = 0, Z = 0}, camYaw = cy,
        noFlap = human or nil, anchorStill = human or nil} end
    local o
    for i = 1, 300 do o = f:step(1/60, inp(0)) end
    local x0, y0 = o.pos.X, o.pos.Y
    -- 角色不动，镜头 3 秒转 180°
    for i = 1, 180 do o = f:step(1/60, inp(i)) end
    for i = 1, 120 do o = f:step(1/60, inp(180)) end
    local moved = math.sqrt((o.pos.X - x0) ^ 2 + (o.pos.Y - y0) ^ 2)
    -- 然后角色走起来（朝镜头前方 -X），她回到镜头右侧（Y 负方向，因为镜头朝 -X 时右边是 -Y）
    for i = 1, 240 do p = {X = p.X - 200 / 60, Y = 0, Z = 0}; o = f:step(1/60, inp(180, -200)) end
    return moved, o.pos.Y - p.Y
    ''', human)


b_old, b_new = walk_bounce(False), walk_bounce(True)
print(f"走路时高度抖动：小精灵 {b_old:.4f}，人形 {b_new:.4f}")
assert b_new < b_old * 0.3, "人形走路不该跟着扇翅一颠一颠"

m_old, _ = cam_turn(False)
m_new, side = cam_turn(True)
print(f"原地转镜头 180°：小精灵移动 {m_old:.0f} 厘米，人形 {m_new:.0f} 厘米；走起来后人形在镜头右侧 {(-side):.0f} 厘米")
assert m_old > 60, "小精灵还是跟镜头（原样）"
assert m_new < 25, "人形原地转镜头不该绕着飘"
assert side < -20, "走起来后要回到镜头右侧"
print("PASS human walk/camera")
