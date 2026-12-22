"""（也管按模型名微调的关节 MODEL_JOINTS）圆身子小动物（yolumo，建模交付）：rig_humanoid.py --profile creature 的关节表自洽；
姿势表里的 blinkClosed 优先于 config（yolumo 眼珠有绿边，0.1 还露着，要压到 0.02）。"""
import ast
import pathlib

from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "tools" / "ue_buddy" / "rig_humanoid.py"
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def _const(name):
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise KeyError(name)


def test_creature_joints_match_girl_bones():
    """骨头名要和女王那套一样（游戏认 arm_l leg_l head 这些），只是位置不同。"""
    cj, gj, parent = _const("CREATURE_JOINTS"), _const("JOINTS"), _const("PARENT")
    assert set(cj) == set(gj)
    for name, (head, tail) in cj.items():
        assert name.split(".")[0] in parent, name
        assert head != tail, name
        if name.endswith(".L"):
            assert head[0] > 0, "左边的关节应在 +X：" + name


def test_creature_chain_connects():
    j = _const("CREATURE_JOINTS")
    for a, b in [("pelvis", "spine"), ("spine", "chest"), ("chest", "neck"), ("neck", "head"),
                 ("upperarm.L", "forearm.L"), ("forearm.L", "hand.L"), ("thigh.L", "shin.L"), ("shin.L", "foot.L")]:
        assert j[a][1] == j[b][0], (a, b)


def test_yolumo_pose_lib_loads():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    L.execute('LIB = require("pose_yolumo")')
    assert L.eval("LIB.blinkClosed") == 0.02
    for pose in ("hover", "flyfast", "talk", "stand", "wave", "stretch", "scratch", "doze"):
        assert L.eval(f"LIB.poses.{pose} ~= nil"), pose
    bones = list(L.eval("LIB.bones").values())
    assert "head" in bones and "arm_l" in bones and "leg_l" in bones
    assert not any(b.startswith(("twintail", "skirt")) for b in bones)


def _blink_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute(r'''
U = require("util")
U.log = function() end
P = require("uebuddy")
CALLS = {}
C = { IsValid = function() return true end,
  GetBoneIndex = function(self, n) return ({ eye_L = 1, eye_R = 2 })[n] or -1 end,
  GetBoneScaleByName = function() return { X = 1, Y = 1, Z = 1 } end,
  SetBoneScaleByName = function(self, n, sc) CALLS[#CALLS + 1] = sc.Y end }
function MIN_Y(buddy)
  math.randomseed(3)
  CALLS = {}
  local m = { blinkEvery = 2, blinkClosed = 0.1 }
  for i = 1, 600 do m.t = i / 60; P.blinkStep(buddy, m) end
  local lo = 9
  for _, y in ipairs(CALLS) do lo = math.min(lo, y) end
  return lo
end
''')
    return L


def test_buddy_blink_closed_overrides_config():
    L = _blink_lua()
    assert abs(L.eval("MIN_Y({ comp = C, eyes = P.findEyes(C) })") - 0.1) < 1e-6
    got = L.eval("MIN_Y({ comp = C, eyes = P.findEyes(C), poses = { lib = { blinkClosed = 0.02 } } })")
    assert abs(got - 0.02) < 1e-6, got


def test_model_joints_chain_connects():
    """按模型名微调的关节（MODEL_JOINTS）也要首尾相接，左边在 +X。"""
    joints = _const("JOINTS")
    for model, over in _const("MODEL_JOINTS").items():
        j = {**joints, **over}
        for a, b in [("upperarm.L", "forearm.L"), ("forearm.L", "hand.L"), ("thigh.L", "shin.L"), ("shin.L", "foot.L")]:
            assert j[a][1] == j[b][0], (model, a, b)
        for name, (head, _) in over.items():
            assert name in joints, (model, name)
            if name.endswith(".L"):
                assert head[0] > 0, (model, name)
