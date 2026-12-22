"""不要落肩（人形角色会和角色穿模），站定时飘在身侧偏后轻轻浮动。"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_lua import new_lua


def test_float_is_default_and_stays_near():
    L = new_lua()
    r = L.execute(r'''
    local cfg = require("config")
    local F = require("follow")
    local f = F.new(cfg)
    local p = {X=0,Y=0,Z=0}
    local out
    local lo, hi = 1e9, -1e9
    local maxPerch = 0
    for i = 1, 60 * 30 do
      out = f:step(1/60, {player=p, playerVel={X=0,Y=0,Z=0}, camYaw=0, camPitch=-10,
                          camPos={X=-300,Y=0,Z=60}, fps=60})
      maxPerch = math.max(maxPerch, out.perch or 0)
      if i > 60 * 15 then
        local d = math.sqrt(out.pos.X ^ 2 + out.pos.Y ^ 2)
        lo, hi = math.min(lo, d), math.max(hi, d)
      end
    end
    return cfg.IdleStyle, maxPerch, lo, hi
    ''')
    style, perch, lo, hi = r
    assert style == "float"
    assert perch < 0.01, "默认不落肩"
    assert 80 < lo and hi < 160, ("在肩膀外侧，不在头顶", lo, hi)
    assert hi - lo < 50, ("只是轻轻浮动，不绕圈", lo, hi)
    print(f"站定 30 秒：离角色 {lo:.0f}～{hi:.0f}，不落肩")


def _run_z(L, zfun, secs=6, clear=None, no_vz=False):
    return L.execute(r'''
    local zfun, secs, clear, noVz = ...
    local cfg = require("config")
    local F = require("follow")
    local f = F.new(cfg)
    local lo, hi, out = 1e9, -1e9, nil
    local n = math.floor(60 * secs)
    for i = 1, n do
      local t = i / 60
      local p = {X = 200 * t, Y = 0, Z = zfun(t)}
      local vz = noVz and 0 or (zfun(t) - zfun(t - 1/60)) * 60
      out = f:step(1/60, {player=p, playerVel={X=200,Y=0,Z=vz}, camYaw=0, camPitch=-10,
                          camPos={X=p.X-300,Y=0,Z=60}, fps=60, clear=clear})
      if i > n / 2 then lo = math.min(lo, out.pos.Z); hi = math.max(hi, out.pos.Z) end
    end
    local dy = out.pos.Y
    return hi - lo, dy, out.pos.Z - zfun(secs)
    ''', zfun, secs, clear, no_vz)


def test_height_does_not_follow_hops_and_bumps():
    """角色一跳一跳、走石子路高度抖，她在空中不跟着颠。"""
    L = new_lua()
    flat, _, _ = _run_z(L, L.eval("function(t) return 0 end"))
    bumps, _, _ = _run_z(L, L.eval("function(t) return 6 * math.sin(t * 25) + 4 * math.sin(t * 41) end"))
    hops, _, _ = _run_z(L, L.eval("function(t) local k = (t % 1.2) / 0.6; return k < 1 and 60 * math.sin(k * math.pi) or 0 end"))
    assert bumps - flat < 4, (flat, bumps)
    assert hops - flat < 25, (flat, hops)
    # 实测：游戏给的竖直速度是 0，要靠位置变化自己认出跳
    hops0, _, _ = _run_z(L, L.eval("function(t) local k = (t % 1.2) / 0.6; return k < 1 and 60 * math.sin(k * math.pi) or 0 end"), no_vz=True)
    bumps0, _, _ = _run_z(L, L.eval("function(t) return 6 * math.sin(t * 25) + 4 * math.sin(t * 41) end"), no_vz=True)
    assert hops0 - flat < 25 and bumps0 - flat < 4, (flat, hops0, bumps0)
    print(f"高度起伏：平地 {flat:.1f}，石子路 {bumps:.1f}，一直蹦 {hops:.1f}（厘米）")


def test_follows_down_a_slope_and_up_stairs():
    """冲下坡（实机：她停在高处两三米下不来）、上台阶都要跟过去。"""
    L = new_lua()
    _, _, base = _run_z(L, L.eval("function(t) return 0 end"), 8)
    _, _, down = _run_z(L, L.eval("function(t) return t < 1 and -250 * t or -250 end"), 8)
    _, _, up = _run_z(L, L.eval("function(t) return math.min(t, 3) * 60 end"), 8)
    assert abs(down - base) < 20, (base, down)
    assert abs(up - base) < 20, (base, up)


def test_keeps_up_on_real_stairs():
    """实测：台阶一级一级往上（每级很快升 18 厘米），她一直比肩膀低。
    台阶不能当成跳跃冻住高度，要边走边跟上去。"""
    L = new_lua()
    lag = L.execute(r'''
    local cfg = require("config"); local F = require("follow"); local f = F.new(cfg)
    local function stairs(t)
      local k = math.floor(t / 0.25); local r = (t % 0.25) / 0.05
      return (k + math.min(r, 1)) * 18
    end
    local worst = 0
    for i = 1, 60 * 4 do
      local t = i / 60
      local z = stairs(t)
      local vz = (z - stairs(t - 1/60)) * 60
      local p = {X = 150 * t, Y = 0, Z = z}
      local out = f:step(1/60, {player=p, playerVel={X=150,Y=0,Z=vz}, camYaw=0, camPitch=-10,
                                camPos={X=p.X-300,Y=0,Z=60}, fps=60})
      if t > 1 then worst = math.max(worst, (z + 60) - out.pos.Z) end
    end
    return worst
    ''')
    assert lag < 55, ("上台阶时落后太多", lag)
    print(f"上台阶：最多比平时低 {lag:.0f} 厘米")


def test_keeps_up_running_up_long_stairs():
    """一直往上跑（竖直速度一直很大但不是抛物线），不能当成跳冻住高度。"""
    L = new_lua()
    lag = L.execute(r'''
    local cfg = require("config"); local f = require("follow").new(cfg)
    local worst = 0
    for i = 1, 60 * 4 do
      local t = i / 60; local z = math.min(t, 3) * 300
      local p = {X = 300 * t, Y = 0, Z = z}
      f:step(1/60, {player=p, playerVel={X=300,Y=0,Z=(t < 3) and 300 or 0}, camYaw=0, camPitch=-10,
                    camPos={X=p.X-300,Y=0,Z=60}, fps=60})
      if t > 1 and t < 3 then worst = math.max(worst, z - f.zRef) end
    end
    return worst
    ''')
    assert lag < 80, ("一直往上跑时高度冻住了", lag)


def test_stairs_when_game_reports_no_vertical_speed():
    """实测：游戏给的角色速度竖直分量一直是 0。爬台阶时要按位置变化自己算，飞行高度不能落后太多。"""
    L = new_lua()
    lag = L.execute(r'''
    local cfg = require("config"); local f = require("follow").new(cfg)
    local function stairs(t)
      local k = math.floor(t / 0.1); local r = (t % 0.1) / 0.03
      return (k + math.min(r, 1)) * 25          -- 每 0.1 秒一级 25 厘米：爬得很快（日志里每 0.2 秒涨 40～130）
    end
    local worst, sum, n = 0, 0, 0
    for i = 1, 60 * 4 do
      local t = i / 60; local z = stairs(math.min(t, 3))
      local p = {X = 150 * t, Y = 0, Z = z}
      local o = f:step(1/60, {player=p, playerVel={X=150,Y=0,Z=0}, camYaw=0, camPitch=-10,
                              camPos={X=p.X-300,Y=0,Z=z+60}, fps=60})
      if t > 1 and t < 3 then
        worst = math.max(worst, z - f.zRef)
        sum = sum + (z + 60) - o.pos.Z; n = n + 1
      end
    end
    return worst, sum / n
    ''')
    lag, below = lag
    assert lag < 40, ("爬台阶时飞行高度落后太多", lag)
    # 实测：她本人追目标又落后 20～30，加起来在腰的高度。要平均在平时高度上下 30 厘米以内
    assert abs(below) < 30, ("爬台阶时她比平时高度低太多", below)
    print(f"游戏不给竖直速度时爬台阶：飞行高度最多落后 {lag:.0f}，她平均比平时低 {below:.0f} 厘米")


def test_no_sinking_after_repeated_jumps():
    """实测：原地连跳，每次落地后她往下沉半个头，一两秒才回来（落地时还在按“往下走”预判高度）。"""
    L = new_lua()
    f = L.eval(r'''function(jump)
      local cfg = require("config"); local f = require("follow").new(cfg)
      local function z(t) local k = t % 1.5; if k < 0.8 then return math.max(0, 490 * k - 0.5 * 1225 * k * k) end; return 0 end
      local lo = 1e9
      for i = 1, 60 * 10 do
        local t = i / 60
        local p = {X = 0, Y = 0, Z = jump and z(t) or 0}
        local o = f:step(1/60, {player=p, playerVel={X=0,Y=0,Z=0}, camYaw=0, camPitch=-10, camPos={X=-300,Y=0,Z=60}, fps=60})
        if t > 4 then lo = math.min(lo, o.pos.Z) end
      end
      return lo
    end''')
    flat, jumping = f(False), f(True)
    assert flat - jumping < 6, ("连跳后往下沉", flat, jumping)


def test_camera_push_never_crosses_to_left():
    """实测：爬台阶时镜头仰着、在角色右后方，目标点在画面中心线偏左一点，让镜头时被推到角色左边约 1 米。"""
    L = new_lua()
    worst = L.execute(r'''
    local cfg = require("config"); local f = require("follow").new(cfg)
    local p = {X = 0, Y = 0, Z = 0}
    local worst = 1e9
    for i = 1, 60 * 3 do
      -- 镜头在角色右后方 90、偏低，仰着往上看：中心线正好穿过跟随点附近
      local o = f:step(1/60, {player=p, playerVel={X=0,Y=0,Z=0}, camYaw=0, camPitch=15,
                              camPos={X=-300,Y=120,Z=0}, fps=60})
      if i > 60 then worst = math.min(worst, o.target.Y) end
    end
    return worst
    ''')
    assert worst > 30, ("让镜头时目标点被推到了角色左边", worst)


def test_pulls_in_when_blocked():
    L = new_lua()
    _, free, _ = _run_z(L, L.eval("function(t) return 0 end"), 4)
    _, blocked, _ = _run_z(L, L.eval("function(t) return 0 end"), 4, 0.3)
    assert abs(blocked) < abs(free) * 0.6, (free, blocked)


if __name__ == "__main__":
    test_float_is_default_and_stays_near()
    test_height_does_not_follow_hops_and_bumps()
    test_follows_down_a_slope_and_up_stairs()
    test_keeps_up_on_real_stairs()
    test_keeps_up_running_up_long_stairs()
    test_stairs_when_game_reports_no_vertical_speed()
    test_no_sinking_after_repeated_jumps()
    test_camera_push_never_crosses_to_left()
    test_pulls_in_when_blocked()
    print("ok")
