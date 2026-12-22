"""livecfg.lua：读 settings.txt 并应用到 cfg / 精灵上。"""
import tempfile
from pathlib import Path
from lupa import LuaRuntime

SCRIPTS = Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def main():
    tmp = Path(tempfile.mkdtemp())
    (tmp / "settings.txt").write_text(
        "# c\nScale\t9\nMode\tabove\nShowBubble\t0\nWingAmplitude\t1.4\nBodyColor\t1,0,0\nHairColor\t0.2,0.2,0.2\n"
        "LightColor\t1,0.5,0\nNameTag\t小萤\nCombatBehavior\thide\nEvil\tos.execute('x')\n", encoding="utf-8")
    L = LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    L.execute('''
      calls = {}
      U = require("util")
      U.valid = function(x) return x ~= nil end
      U.ok = function(obj, fn, ...) calls[#calls+1] = fn; return true end
      U.log = function() end
      LC = require("livecfg")
      cfg = { Scale = 1, ShowBubble = true, FlapAngle = 34 }
      S = { follow = { setMode = function(self, m) self.mode = m end },
            body = { light = {}, colors = {}, alive = function() return true end,
                     setColors = function(self, c) for k, v in pairs(c) do self.colors[k] = v end; calls[#calls+1] = "setColors" end } }
    ''')
    L.execute(f'LC.poll(S, cfg, [[{tmp.as_posix()}]], 10)')
    cfg, S = L.eval('cfg'), L.eval('S')
    assert cfg.Scale == 2.5, cfg.Scale              # 越界被夹住
    assert S.scaleSet is False
    assert S.follow.mode == "above"
    assert cfg.ShowBubble is False
    assert abs(cfg.WingAmplitude - 1.4) < 1e-9
    assert cfg.NameTag == "小萤"
    assert cfg.HideInCombat is True
    assert cfg.Evil is None                          # 白名单外的键被忽略
    assert S.body.colors.body.R == 1 and S.body.colors.hair.R == 0.2
    assert "SetLightColor" in list(L.eval('calls').values())
    # 2 秒内不重复读；内容没变不重复应用
    L.execute('calls = {}')
    L.execute(f'LC.poll(S, cfg, [[{tmp.as_posix()}]], 11)')
    L.execute(f'LC.poll(S, cfg, [[{tmp.as_posix()}]], 13)')
    assert len(L.eval('calls')) == 0
    print("PASS livecfg")


if __name__ == "__main__":
    main()
