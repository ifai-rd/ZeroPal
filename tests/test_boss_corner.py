"""实玩反馈：精灵忽大忽小（一打一停在两个位置之间来回飞）；打 Boss 时让她躲进角落。"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_lua import new_lua


def test_combat_blend_slow_out():
    L = new_lua()
    b = L.execute(r'''
    local cfg = require("config")
    local F = require("follow")
    local f = F.new(cfg)
    local p = {X=0,Y=0,Z=0}
    local function step(combat, secs)
      for i = 1, math.floor(60 * secs) do
        f:step(1/60, {player=p, playerVel={X=0,Y=0,Z=0}, camYaw=0, camPitch=-10,
                      camPos={X=-300,Y=0,Z=60}, fps=60, combat=combat})
      end
      return f.combatBlend
    end
    local inFast = step(true, 0.5)        -- 进战斗：半秒就到位
    local stillIn = step(false, 0.5)      -- 刚停手半秒：还基本留在战斗位置，不来回飞
    local out = step(false, 5)            -- 停手 5 秒：回来了
    return inFast, stillIn, out, cfg.CombatScale, cfg.BossBehavior
    ''')
    in_fast, still_in, out, scale, boss = b
    assert in_fast > 0.85, in_fast
    assert still_in > 0.55, still_in
    assert out < 0.05, out
    assert scale == 1.0, "默认战斗时不缩小"
    assert boss == "hide"


def test_size_by_gait_and_perch_flutter():
    L = new_lua()
    r = L.execute(r'''
    local cfg = require("config")
    cfg.IdleStyle = "perch"   -- 默认改成飘在身边，这里测落肩
    local F = require("follow")
    local function run(speed, secs)
      local f = F.new(cfg)
      local p = {X=0,Y=0,Z=0}
      local out, lo, hi = nil, 1e9, -1e9
      for i = 1, math.floor(60 * secs) do
        p = {X=p.X+speed/60, Y=0, Z=0}
        out = f:step(1/60, {player=p, playerVel={X=speed,Y=0,Z=0}, camYaw=0, camPitch=-10,
                            camPos={X=p.X-300,Y=0,Z=60}, fps=60})
        if i > 60 * (secs - 3) then lo = math.min(lo, out.wing); hi = math.max(hi, out.wing) end
      end
      return out, hi - lo
    end
    local stand, swing = run(0, 15)     -- 站 15 秒：落在肩上
    local walk = run(150, 5)
    local runo = run(500, 5)
    return stand.scaleMul, walk.scaleMul, runo.scaleMul, stand.perch, swing
    ''')
    stand, walk, run, perch, swing = r
    assert abs(stand - 1) < 0.01 and abs(walk - 1) < 0.01, (stand, walk)
    assert 0.85 < run < 0.92, run
    assert perch > 0.9, perch
    assert swing > 10, f"落肩时翅膀要轻轻扇（摆幅 {swing:.1f} 度）"


def test_main_hides_in_boss():
    src = (pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts/main.lua").read_text(encoding="utf-8")
    assert 'cfg.BossBehavior ~= "follow" and S.gs and S.gs.boss then return "boss"' in src


if __name__ == "__main__":
    test_combat_blend_slow_out()
    test_main_hides_in_boss()
    test_size_by_gait_and_perch_flutter()
    print("test_boss_corner OK")
