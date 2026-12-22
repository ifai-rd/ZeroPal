"""往前飞的时候说话：身体朝前，不转向角色，头最多偏 TalkMoveHead 度；停下来说话照旧转向角色。"""
import pathlib
from lupa import lua54

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def run(on):
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    return L.execute(r'''
    local on = ...
    local cfg = {}
    for k, v in pairs(require("config")) do cfg[k] = v end
    cfg.TalkWhileMovingFaceFwd = on
    local gl = { body = cfg.HumanGlanceBody, head = cfg.HumanGlanceHead, toCam = cfg.HumanIdleTurnToCamera, talkBody = cfg.HumanTalkTurn }
    local f = require("follow").new(cfg)
    local function ad(a, b) local d = (b - a) % 360; if d > 180 then d = d - 360 end; return math.abs(d) end
    local p, o = {X = 0, Y = 0, Z = 0}
    for i = 1, 300 do
      p = {X = p.X + 6, Y = 0, Z = 0}
      o = f:step(1/60, {player = p, playerVel = {X = 360, Y = 0, Z = 0}, camYaw = 0, glanceLimit = gl, talking = i > 60})
    end
    local toP = math.deg(math.atan(p.Y - o.pos.Y, p.X - o.pos.X))
    return ad(o.yaw, 0), math.abs(o.glanceHead), ad(toP, 0)
    ''', on)


fwd, head, pAng = run(1)
print(f"走着说话：身体离正前 {fwd:.0f}°，头 {head:.0f}°（角色在 {pAng:.0f}° 方向）")
assert fwd < 15, fwd
assert head <= 15.01, head
