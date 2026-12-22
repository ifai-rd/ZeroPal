"""实测：settings 里改 BuddyMatScalars 要让模型重新生成；写空值清掉。"""
from pathlib import Path
from lupa import LuaRuntime

SCRIPTS = Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def main():
    L = LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    L.execute('''
      U = require("util"); U.log = function() end
      LC = require("livecfg")
      cfg = { Skin = "aurelia" }
      S = { skinId = "aurelia" }
    ''')
    L.execute('LC.apply("BuddyMatScalars\\tRoughness_Min=0.85\\n", cfg, S)')
    assert L.eval('cfg.BuddyMatScalars') == "Roughness_Min=0.85"
    assert L.eval('S.pendingSkin') == "aurelia", "改了要重新生成"
    L.execute('S.pendingSkin = nil; LC.apply("BuddyMatScalars\\tRoughness_Min=0.85\\n", cfg, S)')
    assert L.eval('S.pendingSkin') is None, "没变不重新生成"
    L.execute('LC.apply("BuddyMatScalars\\t\\n", cfg, S)')
    assert L.eval('cfg.BuddyMatScalars') is None and L.eval('S.pendingSkin') == "aurelia", "写空值清掉并重新生成"
    print("test_livecfg_matscalars OK")


if __name__ == "__main__":
    main()
