"""拆块动（方案）：模型在 Blender 里拆成几块并命名，导入后头、手、翅膀等各自绕关节摆动。"""
import pathlib
import sys
import tempfile

import numpy as np
import trimesh
from lupa import lua54
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal import skins  # noqa: E402

tmp = pathlib.Path(tempfile.mkdtemp())


def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    return L


def test_role_names():
    r = skins.part_role
    assert r("Head") == "head" and r("头") == "head"
    assert r("头发") == "hair" and r("Hair_Back") == "hair"
    assert r("Arm.L") == "arm_l" and r("arm_right") == "arm_r" and r("左手") == "arm_l" and r("RightHand") == "arm_r"
    assert r("wing", -3.0) == "wing_l" and r("wing", 3.0) == "wing_r", "没写左右就看在哪一边"
    assert r("Skirt") == "skirt" and r("裙摆") == "skirt" and r("tail") == "tail"
    assert r("Body") == "" and r("身体") == "" and r("Cube.001") == ""


def make_glb():
    """身子（方块）+ 头 + 左右手 + 右翅膀，共用一张贴图；左手在 Blender 里设了原点（肩膀）。"""
    tex = Image.new("RGB", (32, 32), (90, 60, 200))
    mat = trimesh.visual.material.PBRMaterial(baseColorTexture=tex)

    def part(extents, at):
        m = trimesh.creation.box(extents=extents)
        m.visual = trimesh.visual.TextureVisuals(uv=np.full((len(m.vertices), 2), 0.5), material=mat)
        m.apply_translation(at)
        return m

    sc = trimesh.Scene()
    sc.add_geometry(part((1, 1.2, 0.6), (0, 0, 0)), node_name="Body", geom_name="body")
    sc.add_geometry(part((0.7, 0.6, 0.6), (0, 0.95, 0)), node_name="Head", geom_name="head")
    # glTF：模型左手边是 +X。左手：原点放在肩膀（0.55, 0.4, 0），网格在原点下方
    arm = part((0.2, 0.6, 0.2), (0, -0.3, 0))
    sc.add_geometry(arm, node_name="Arm.L", geom_name="arml",
                    transform=trimesh.transformations.translation_matrix((0.6, 0.4, 0)))
    sc.add_geometry(part((0.2, 0.6, 0.2), (-0.6, 0.1, 0)), node_name="Arm.R", geom_name="armr")
    sc.add_geometry(part((0.05, 0.5, 0.6), (-0.3, 0.3, -0.45)), node_name="Wing_R", geom_name="wingr")
    glb = tmp / "parts.glb"
    sc.export(glb)
    return glb


def test_export_and_build():
    glb = make_glb()
    out = tmp / "skins"
    st = skins.export_hd(glb, out, "parts")
    assert sorted(st["parts"]) == ["arm_l", "arm_r", "head", "wing_r"], st
    assert len([f for f in st["files"] if f.endswith(".png") and "_raw" not in f and "_lit" not in f]) == 1, "共用的贴图只存一份"
    raw = (out / "parts.spm").read_bytes()
    assert raw[:4] == b"SPM2"
    L = new_lua()
    HD = L.eval('require("hdmesh")')[0]
    mesh = HD.parse(raw, False)
    secs = {mesh.sections[i + 1].role: mesh.sections[i + 1] for i in range(len(mesh.sections))}
    assert set(secs) == {"", "head", "arm_l", "arm_r", "wing_r"}
    def piv(s): return (s.pivot.X, s.pivot.Y, s.pivot.Z)
    # 左手在 -Y（游戏里左边），关节在顶端（肩膀）：手的顶点都在关节下面
    al = secs["arm_l"]
    assert piv(al)[1] < -5, piv(al)
    zs = [al.verts[i + 1].Z for i in range(len(al.verts))]
    assert max(zs) < 0.5, "左手设了原点在肩膀：顶点都在关节下方"
    ar = secs["arm_r"]
    assert piv(ar)[1] > 5, "右手在 +Y"
    hd = secs["head"]
    hz = [hd.verts[i + 1].Z for i in range(len(hd.verts))]
    assert min(hz) > -1 and max(hz) > 5, "没设原点：头的关节取靠近身子的那一圈（脖子），顶点都在上面"
    assert piv(secs[""]) == (0, 0, 0)
    print("关节：", {k: tuple(round(x, 1) for x in piv(v)) for k, v in secs.items()})

    # 游戏里：身子一个组件，4 个部件各一个，挂在身子上、放在关节处
    res = L.execute(r'''
    local spm = ...
    local HD = require("hdmesh")
    local comps, calls = {}, {}
    local function obj(name, extra)
      local o = { name = name, IsValid = function() return true end }
      for k, v in pairs(extra or {}) do o[k] = v end
      return o
    end
    local tex = obj("tex", { SRGB = true })
    local reads = 0
    local rl = obj("rl", { ImportFileAsTexture2D = function() reads = reads + 1; return tex end })
    local widget = obj("/Engine/EngineMaterials/Widget3DPassThrough.Widget3DPassThrough")
    StaticFindObject = function(p)
      if p == "/Script/Engine.Default__KismetRenderingLibrary" then return rl end
      if p:find("Widget3DPassThrough") then return widget end
    end
    LoadAsset = StaticFindObject
    local function newComp()
      local n = 0
      local c
      c = obj("pmc" .. (#comps + 1), {
        SetCollisionEnabled = function() end, SetCastShadow = function() end,
        CreateMeshSection_LinearColor = function() n = n + 1 end, GetNumSections = function() return n end,
        K2_AttachToComponent = function(self, parent) self.parent = parent.name; return true end,
        K2_SetRelativeLocationAndRotation = function(self, loc) self.loc = loc end,
        CreateDynamicMaterialInstance = function()
          local set = {}
          return obj("mid", { SetTextureParameterValue = function(_, p, t) set[p] = t end,
                              K2_GetTextureParameterValue = function(_, p) return set[p] end })
        end,
      })
      comps[#comps + 1] = c
      return c
    end
    local dir = os.tmpname(); os.remove(dir)
    local f = io.open(dir .. "p.spm", "wb"); f:write(spm); f:close()
    local body = { _addComponent = function() return newComp() end }
    local c, note, textured, parts = HD.build(body, { id = "p", hd = "p.spm", dir = dir }, "w", {})
    local roles, attached = {}, 0
    for _, pt in ipairs(parts) do
      roles[#roles + 1] = pt.role
      if pt.comp.parent == c.name and pt.comp.loc then attached = attached + 1 end
    end
    table.sort(roles)
    local reads1 = reads
    -- 只允许 2 个部件：其余并回身子
    comps = {}
    local c2, note2, _, parts2 = HD.build(body, { id = "p", hd = "p.spm", dir = dir }, "w", { HDMaxParts = 2 })
    os.remove(dir .. "p.spm")
    return note, table.concat(roles, ","), attached, reads1, #parts2, c2:GetNumSections(), c:GetNumSections()
    ''', raw)
    note, roles, attached, reads, n2, main2, main1 = res
    print("build：", note)
    assert roles == "arm_l,arm_r,head,wing_r" and attached == 4, (roles, attached)
    assert reads == 1, "同一张贴图只读一次"
    assert main1 == 1 and n2 == 2 and main2 == 3, (main1, n2, main2)
    assert "单独动的部件" in note


def test_part_motion():
    L = new_lua()
    B = L.eval('require("body")')[0]
    cfg = L.eval('require("config")')[0]
    hs = L.eval('{X = 1, Y = 1, Z = 1}')
    # 两只手一前一后
    al = [B.partMotion("arm_l", i / 30, 0, hs, cfg).Pitch for i in range(60)]
    ar = [B.partMotion("arm_r", i / 30, 0, hs, cfg).Pitch for i in range(60)]
    assert max(al) > 5 and min(al) < -5
    assert all(abs(a + b) < 1e-6 for a, b in zip(al, ar)), "左右手相位相反"
    # 手微微张开：左右镜像
    assert B.partMotion("arm_l", 0, 0, hs, cfg).Roll > 0 > B.partMotion("arm_r", 0, 0, hs, cfg).Roll
    # 翅膀跟着扇翅角度，左右镜像
    wl, wr = B.partMotion("wing_l", 0, 30, hs, cfg), B.partMotion("wing_r", 0, 30, hs, cfg)
    assert wr.Roll > 20 and abs(wl.Roll + wr.Roll) < 1e-6
    # 说话时点头
    talk = L.eval('{X = 1.1, Y = 1.1, Z = 0.85}')
    assert B.partMotion("head", 0, 0, talk, cfg).Pitch > B.partMotion("head", 0, 0, hs, cfg).Pitch + 3
    # 尾巴左右摇
    ty = [B.partMotion("tail", i / 30, 0, hs, cfg).Yaw for i in range(60)]
    assert max(ty) > 10 and min(ty) < -10
    # 认不出的不动
    z = B.partMotion("cube", 1.0, 30, hs, cfg)
    assert z.Pitch == 0 and z.Yaw == 0 and z.Roll == 0


if __name__ == "__main__":
    test_role_names()
    test_export_and_build()
    test_part_motion()
    print("PASS hd parts")
