"""受光版试验：模型照抄主角的光照通道、自定义深度和模板值；默认只记日志不改。"""
import pathlib

from lupa import lua54

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"

SETUP = r'''
U = require("util")
LOGS, CALLS = {}, {}
U.log = function(s) LOGS[#LOGS + 1] = s end
local function obj(t) t.IsValid = function() return true end; return t end
PLAYER = obj({ Mesh = obj({ LightingChannels = { bChannel0 = true, bChannel1 = true, bChannel2 = false },
  bRenderCustomDepth = true, CustomDepthStencilValue = 3 }) })
COMP = obj({ LightingChannels = { bChannel0 = true, bChannel1 = false, bChannel2 = false },
  bRenderCustomDepth = false, CustomDepthStencilValue = 0,
  SetLightingChannels = function(self, a, b, c) CALLS[#CALLS + 1] = ("lc:%s%s%s"):format(tostring(a), tostring(b), tostring(c))
    self.LightingChannels = { bChannel0 = a, bChannel1 = b, bChannel2 = c } end,
  SetRenderCustomDepth = function(self, v) CALLS[#CALLS + 1] = "cd:" .. tostring(v); self.bRenderCustomDepth = v end,
  SetCustomDepthStencilValue = function(self, v) CALLS[#CALLS + 1] = "sv:" .. tostring(v); self.CustomDepthStencilValue = v end })
'''


def run(flag):
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute(SETUP)
    done = L.execute(f'return require("uebuddy").matchCharRender(COMP, PLAYER, {{ BuddyCopyCharRender = {flag} }})')
    return done, list(L.eval("CALLS").values()), list(L.eval("LOGS").values())


def test_default_only_logs():
    done, calls, logs = run("false")
    assert done is False and calls == []
    assert "主角 光照通道110" in logs[0] and "模型 光照通道100" in logs[0]


def test_copy_from_player():
    done, calls, logs = run("true")
    assert done is True
    assert calls == ["lc:truetruefalse", "cd:true", "sv:3"]
    assert "光照通道110" in logs[-1] and "CustomDepthStencilValue=3" in logs[-1]


def test_live_setting_rebuilds():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    res = L.execute(r'''
local LC = require("livecfg")
local cfg = { BuddyCopyCharRender = false, Skin = "ayin" }
local S = { skinId = "ayin" }
LC.apply("BuddyCopyCharRender\t1\n", cfg, S)
return cfg.BuddyCopyCharRender, S.pendingSkin
''')
    assert res[0] is True and res[1] == "ayin"
