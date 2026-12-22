"""角色往前走几步再停下，她还翘着脚保持飞行姿势。
从跟随（follow.lua）一路算到选姿势（uebuddy.posePick）：角色停下后 1.5 秒内一定落停，
就算她停下后还在被推来推去（速度一直在飞行线上面）。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_lua import new_lua  # noqa: E402
from test_uebuddy_poses import new_lua as new_buddy_lua  # noqa: E402


def _walk_then_stop(jitter):
    """走 2 秒（每秒 300 厘米），停 4 秒；jitter：停下后每帧往目标上加的抖动（模拟防遮挡推开、补位）。
    返回每帧 (时间, follow 的 out 里的 speed/still/lag)。"""
    L = new_lua()
    return L.execute(r'''
    local jitter = ...
    local cfg = require("config")
    local F = require("follow")
    local f = F.new(cfg)
    local rows = {}
    for i = 1, 60 * 6 do
      local t = i / 60
      local moving = t <= 2
      local p = { X = 300 * math.min(t, 2), Y = 0, Z = 0 }
      local out = f:step(1/60, { player = p, playerVel = { X = moving and 300 or 0, Y = 0, Z = 0 }, camYaw = 0, camPitch = -10,
                                 camPos = { X = p.X - 300, Y = 0, Z = 60 }, fps = 60 })
      if not moving and jitter > 0 then
        -- 停下后被推来推去：直接改她的速度，让 out.speed 一直很高
        f.vel.X = f.vel.X + jitter * math.sin(i * 0.9)
        f.vel.Y = f.vel.Y + jitter * math.cos(i * 0.7)
      end
      rows[#rows + 1] = { t, out.speed, out.still or -1, out.lag or -1 }
    end
    return rows
    ''', jitter)


def _poses(rows):
    L = new_buddy_lua()
    buddy, _ = L.eval("P.build(BODY, CFG)")
    Pz = buddy.poses
    Pz.flying = False
    out = []
    for r in rows.values():
        t, sp, still, lag = r[1], r[2], r[3], r[4]
        st = L.eval("{ speed = %f, still = %f, lag = %f }" % (sp, still, lag))
        out.append((t, sp, L.globals().P.posePick(Pz, st, False, None, None, L.eval("{}"))))
    return out


def test_stop_lands_even_when_pushed_around():
    for jitter in (0, 60, 200):
        rows = _walk_then_stop(jitter)
        r = list(rows.values())
        assert all(x[3] >= 0 and x[4] >= 0 for x in r), "follow 的输出里要有 still 和 lag"
        poses = _poses(rows)
        flew = [p for t, sp, p in poses if 1 < t <= 2]
        assert any(p is None for p in flew), ("走的时候是飞行姿势", jitter)
        late = [(round(t, 2), round(sp), p) for t, sp, p in poses if t > 3.5]
        assert all(p == "stand" for _, _, p in late), ("停下 1.5 秒后一定落停", jitter, late[:5])
        print(f"停下后被推（{jitter}）：停后最大速度 {max(sp for t, sp, p in poses if t > 3.5):.0f}，姿势都是 stand")


if __name__ == "__main__":
    test_stop_lands_even_when_pushed_around()
    print("ok")
