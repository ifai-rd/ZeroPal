"""按说话键时她跳一下很奇怪。改成不跳、转头看主角一眼。"""
import pathlib

from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def test_ptt_sends_listen_not_surprised():
    src = (ROOT / "companion/spiritpal/__main__.py").read_text(encoding="utf-8")
    body = src[src.index("def ptt_down"):src.index("def ptt_up")]
    assert 'emote("listen")' in body and "surprised" not in body


def test_listen_emote_looks_without_hop():
    main = (SCRIPTS / "main.lua").read_text(encoding="utf-8")
    line = next(ln for ln in main.splitlines() if ln.strip().startswith("listen ="))
    assert "hop = false" in line and "look =" in line
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    L.execute('F = require("follow"); f = setmetatable({}, { __index = F }); f:lookAtPlayer(2)')
    assert L.eval("f.glance") == "player" and L.eval("f.glanceLeft") == 2 and L.eval("f.hop") is None


if __name__ == "__main__":
    test_ptt_sends_listen_not_surprised()
    test_listen_emote_looks_without_hop()
    print("ok")
