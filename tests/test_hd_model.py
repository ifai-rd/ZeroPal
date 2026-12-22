"""高清模型：导入 .glb 时存一份 .spm（三角形 + 贴图），游戏里用程序网格画出来；画不出来退回小方块。"""
import pathlib
import sys
import tempfile

import numpy as np
from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal import skins  # noqa: E402

import trimesh  # noqa: E402
from PIL import Image  # noqa: E402

tmp = pathlib.Path(tempfile.mkdtemp())


def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    return L


# ---- 做一个带贴图的测试模型：方块身体 + 模型左手边（glTF 的 +X）一个小方块当“标记”
body = trimesh.creation.box(extents=(1, 2, 1))
mark = trimesh.creation.box(extents=(0.2, 0.2, 0.2))
mark.apply_translation((0.8, 0.5, 0))
m = trimesh.util.concatenate([body, mark])
uv = np.zeros((len(m.vertices), 2))
uv[:, 0] = 0.25
uv[:, 1] = 0.9           # trimesh 的约定：v 朝上，0.9 是贴图上方
tex = Image.new("RGB", (64, 64), (200, 30, 30))
m.visual = trimesh.visual.TextureVisuals(uv=uv, material=trimesh.visual.material.PBRMaterial(baseColorTexture=tex))
glb = tmp / "测试模型.glb"
m.export(glb)

# ---- 1) Python 导出
out = tmp / "skins"
st = skins.export_hd(glb, out, "测试模型")
assert st["sections"] == 1 and st["tris"] == len(m.faces) and st["textured"] == 1, st
assert (out / "测试模型.spm").exists() and (out / "测试模型_0.png").exists()
assert Image.open(out / "测试模型_0.png").size == (64, 64)
print("导出：", st)

# ---- 2) Lua 读回来
L = new_lua()
HD = L.eval('require("hdmesh")')[0]
data = (out / "测试模型.spm").read_bytes()
raw = data   # lupa 把 bytes 原样当成 Lua 字符串
mesh = HD.parse(raw, False)
assert mesh is not None
sec = mesh.sections[1]
assert sec.tex == "测试模型_0.png", sec.tex
nv = len(sec.verts)
nt = len(sec.tris) // 3
assert nt == len(m.faces) and mesh.tris == len(m.faces)
xs = [sec.verts[i + 1].X for i in range(nv)]
ys = [sec.verts[i + 1].Y for i in range(nv)]
zs = [sec.verts[i + 1].Z for i in range(nv)]
assert abs((max(zs) - min(zs)) - 42) < 0.01, "默认高度 42cm"
assert abs(max(zs) + min(zs)) < 0.01, "原点在模型中心"
# 坐标系：glTF 模型面朝 +Z、左手边是 +X；游戏里面朝 +X、右手边是 +Y → 标记应该在 -Y 一侧
nb = len(body.vertices)   # concatenate 后前面是身体，后面是标记
body_y = sum(ys[:nb]) / nb
mark_y = sum(ys[nb:]) / (nv - nb)
assert nv == len(m.vertices) and mark_y < body_y - 5, ("标记应在左边（-Y）", mark_y, body_y)
# glTF 的 Z（正面）→ 游戏的 X：方块 Z 方向厚 1、Y 方向高 2 → 游戏里 X 范围比 Z 小
assert (max(xs) - min(xs)) < (max(zs) - min(zs))
# 贴图坐标：游戏里 v 朝下，trimesh 里 0.9（上方）→ 0.1
u0, v0 = sec.uvs[1].X, sec.uvs[1].Y
assert abs(u0 - 0.25) < 1e-4 and abs(v0 - 0.1) < 1e-4, (u0, v0)
# 两面都画：三角形数量翻倍，第二份是反过来的
mesh2 = HD.parse(raw, True)
t2 = mesh2.sections[1].tris
assert len(t2) == 2 * len(sec.tris)
n = len(sec.tris)
assert (t2[n + 1], t2[n + 2], t2[n + 3]) == (t2[1], t2[3], t2[2])
print(f"Lua 读回：{nv} 个顶点 {nt} 个三角形，高 {max(zs) - min(zs):.1f}cm，标记在 Y={mark_y:.1f}、身体中心 Y={body_y:.1f}")

# ---- 3) 坏文件不会出错，只返回原因
for bad in (b"", b"XXXX", raw[:40], raw[:-5]):
    r = HD.parse(bad, True)
    assert r[0] is None if isinstance(r, tuple) else r is None, bad[:8]
print("坏文件：都拒绝了")

# ---- 4) 三角形太多：导出时就拒绝，提示选 5000 面
big = trimesh.creation.icosphere(subdivisions=7)   # 327680 面
try:
    big.export(tmp / "big.glb")
    skins.export_hd(tmp / "big.glb", out, "big")
    raise AssertionError("应该拒绝")
except skins.ImportErrorCN as e:
    assert "5000" in str(e)
print("太大的模型：拒绝")

# ---- 5) .skin 里的 hd 行：Lua 和 Python 都认，路径穿越不认
Skin = L.eval('require("skin")')[0]
sk, warns = Skin.parse("name 测试\nhd 测试模型.spm\nvoxel 2\nv c1 0 0 0\n")
assert sk.hd == "测试模型.spm"
for badname in ("../x.spm", "a/b.spm", "C:x.spm", "x.lua"):
    sk2, w2 = Skin.parse(f"name x\nhd {badname}\nvoxel 2\nv c1 0 0 0\n")
    assert sk2.hd is None and len(w2) == 1, badname
only_hd, _ = Skin.parse("name x\nhd a.spm\n")
assert only_hd is not None and only_hd.hd == "a.spm", "只有高清版也算有效形象"
py = skins.parse("name 测试\nhd 测试模型.spm\n")
assert py.hd == "测试模型.spm" and "hd 测试模型.spm" in skins.dumps(py)
assert skins.parse("hd ../x.spm\n").hd == ""
print("形象文件 hd 行：OK")

# ---- 6) 游戏里：用假的引擎对象跑一遍 build，确认调用顺序和退回逻辑
L2 = new_lua()
res = L2.execute(r'''
local spm = ...
local calls = {}
local function obj(name, extra)
  local o = { name = name, IsValid = function() return true end }
  for k, v in pairs(extra or {}) do o[k] = v end
  return o
end
local tex = obj("tex", { SRGB = false, UpdateResource = function() calls[#calls+1] = "update" end })
local params = {}
local mid = obj("mid", {
  SetTextureParameterValue = function(self, p, t) params[p] = t end,
  K2_GetTextureParameterValue = function(self, p) return params[p] end,
})
local sections = 0
local comp = obj("pmc", {
  SetCollisionEnabled = function() end, SetCastShadow = function() end,
  CreateMeshSection_LinearColor = function(self, idx, v, t, n, uv, uv1, uv2, uv3) calls[#calls+1] = "mesh" .. idx .. ":" .. #v .. ":" .. #t .. ":uv" .. #uv1 .. "/" .. #uv3; sections = sections + 1 end,
  CreateDynamicMaterialInstance = function(self, i, parent) calls[#calls+1] = "mat:" .. parent.name; return mid end,
  GetNumSections = function() return sections end,
  K2_DestroyComponent = function() calls[#calls+1] = "destroy" end,
})
local rl = obj("rl", { ImportFileAsTexture2D = function(self, w, p) calls[#calls+1] = "tex:" .. p; return tex end })
-- 第一个材质（Paper2D 受光照）这台机器上没有，第二个有
local found = {
  ["/Script/Engine.Default__KismetRenderingLibrary"] = rl,
  ["/Engine/EngineMaterials/Widget3DPassThrough.Widget3DPassThrough"] = obj("/Engine/EngineMaterials/Widget3DPassThrough.Widget3DPassThrough"),
}
StaticFindObject = function(p) return found[p] end
LoadAsset = function(p) return found[p] end
local dir = os.tmpname()
os.remove(dir)
local f = io.open(dir .. "x.spm", "wb"); f:write(spm); f:close()
local HD = require("hdmesh")
local body = { _addComponent = function() return comp end }
local skin = { id = "x", hd = "x.spm", dir = dir }
local c, note, textured = HD.build(body, skin, "world", { HDDoubleSided = true })
local c2, why = HD.build(body, { id = "y", hd = "../x.spm", dir = dir }, "world", {})
local c3, why3 = HD.build(body, { id = "z", hd = "none.spm", dir = dir }, "world", {})
os.remove(dir .. "x.spm")
return c ~= nil, note .. " srgb_now=" .. tostring(tex.SRGB), textured, table.concat(calls, " "), c2 == nil, why, c3 == nil, why3
''', raw)
ok, note, textured, calls, rej, why, rej3, why3 = res
print("build：", note, "|", calls)
assert ok and textured, note
assert "mesh0:" in calls and "tex:" in calls and ":uv16/16" in calls and "Widget3DPassThrough" in note
assert calls.index("mesh0") < calls.index("tex:")
assert "sRGB=false→true" in note and "srgb_now=true" in note and "update" in calls, "贴图要按 sRGB 读，不然发白"
assert rej and "文件名" in why
assert rej3 and "读不到" in why3


# ---- 7) 导入用的文件名只用英文（游戏里 Lua 在 Windows 上开中文路径可能失败）
assert skins.file_id("fox_v2") == "fox_v2"
fid = skins.file_id("测试模型")
import re as _re  # noqa: E402
assert _re.fullmatch(r"\d{14}_[0-9a-f]{8}", fid), fid
assert skins.file_id("cat 猫").isascii()
print("文件名：", fid)
# ---- 8) 高清模型整体动作：不扇翅（落肩、悬停）也一直在动；幅度：呼吸 ±3%、浮动 ±4cm 左右、摇摆 ±8 度左右
L3 = new_lua()
B = L3.eval('require("body")')[0]
cfg = L3.eval('require("config")')[0]
hs = L3.eval('{X = 1, Y = 1, Z = 1}')
import math as _m  # noqa: E402
zs_, rolls, scales = [], [], []
for i in range(0, 20 * 60):
    t = i / 60
    h, roll, pitch = B.hdMotion(t, -20, hs, cfg)     # 落肩时扇翅角度固定在 -20 左右
    q = h.Rotation
    assert abs(q.X ** 2 + q.Y ** 2 + q.Z ** 2 + q.W ** 2 - 1) < 1e-6
    zs_.append(h.Translation.Z); rolls.append(roll); scales.append(h.Scale3D.X)
assert max(zs_) - min(zs_) > 5, "落肩时也要上下浮动"
assert max(rolls) > 5 and min(rolls) < -5, "落肩时也要左右摇摆"
assert max(scales) > 1.02 and min(scales) < 0.98, "要有呼吸"
# 每帧变化平滑
steps = [abs(rolls[i + 1] - rolls[i]) for i in range(len(rolls) - 1)]
assert max(steps) < 0.5
sq, _, _ = B.hdMotion(0, 0, L3.eval('{X = 1.2, Y = 1.2, Z = 0.8}'), cfg)
assert sq.Scale3D.X > 1.1 and sq.Scale3D.Z < 0.9, "说话挤压叠上去"
print(f"整体动作：浮动 {min(zs_):.1f}~{max(zs_):.1f}cm，摇摆 {min(rolls):.1f}~{max(rolls):.1f} 度，呼吸 {min(scales):.3f}~{max(scales):.3f}")

# ---- 9) 优先找受光照的游戏材质（实机：用了不受光照的 UI 材质，整体发白）
L4 = new_lua()
res = L4.execute(r'''
local function obj(name, extra)
  local o = { name = name, IsValid = function() return true end, GetAddress = function(self) return self end }
  for k, v in pairs(extra or {}) do o[k] = v end
  return o
end
local tex = obj("tex", { SRGB = true })
local function mat(path, domain, blend, shading, params)
  return obj(path, { MaterialDomain = domain, BlendMode = blend, ShadingModel = shading, params = params,
    GetFullName = function() return "Material " .. path end })
end
local mats = {
  mat("/Game/Env/M_Landscape_Master.M_Landscape_Master", 0, 0, 1, { BaseColor = true }),   -- 地形：跳过
  mat("/Game/UI/M_UI_Base.M_UI_Base", 1, 0, 0, { Texture = true }),                       -- 界面：跳过
  mat("/Game/Props/M_Prop_Glass.M_Prop_Glass", 0, 2, 1, { BaseColor = true }),             -- 半透明：跳过
  mat("/Game/Props/M_Rock.M_Rock", 0, 0, 1, { Normal = true }),                            -- 没有底色参数
  mat("/Game/Master/M_Prop_Master.M_Prop_Master", 0, 0, 1, { Albedo = true, Normal = true }),
}
FindAllOf = function(cls) if cls == "Material" then return mats end end
StaticFindObject = function() return nil end
LoadAsset = function() return nil end
local tried = {}
local comp = obj("pmc", {
  CreateDynamicMaterialInstance = function(self, i, parent)
    tried[#tried+1] = parent.name
    local set = {}
    return obj("mid", {
      SetTextureParameterValue = function(_, p, t) if parent.params[p] then set[p] = t end end,
      K2_GetTextureParameterValue = function(_, p) return set[p] end,
    })
  end,
})
U = require("util")
local HD = require("hdmesh")
local cands = HD.scanLit()
local names = {}
for _, c in ipairs(cands) do names[#names+1] = c.path end
return table.concat(names, ","), #cands
''')
names, n = res
print("候选材质：", names)
assert n == 2 and "M_Prop_Master" in names.split(",")[0] and "M_Rock" in names, names
assert "Landscape" not in names and "UI" not in names and "Glass" not in names

# ---- 10) build 真的选上受光照的游戏材质，参数是 Albedo；第二次生成直接用记下的组合
res = L4.execute(r'''
local spm = ...
local HD = require("hdmesh")
local function obj(name, extra)
  local o = { name = name, IsValid = function() return true end }
  for k, v in pairs(extra or {}) do o[k] = v end
  return o
end
local tex = obj("tex", { SRGB = true })
local rl = obj("rl", { ImportFileAsTexture2D = function() return tex end })
StaticFindObject = function(p) if p == "/Script/Engine.Default__KismetRenderingLibrary" then return rl end end
local tried = {}
local n = 0
local comp = obj("pmc", {
  SetCollisionEnabled = function() end, SetCastShadow = function() end,
  CreateMeshSection_LinearColor = function() n = n + 1 end, GetNumSections = function() return n end,
  CreateDynamicMaterialInstance = function(self, i, parent)
    tried[#tried+1] = parent.name:match("([^/.]+)$")
    local set = {}
    return obj("mid", {
      SetTextureParameterValue = function(_, p, t) if parent.params[p] then set[p] = t end end,
      K2_GetTextureParameterValue = function(_, p) return set[p] end,
    })
  end,
})
local dir = os.tmpname(); os.remove(dir)
local f = io.open(dir .. "x.spm", "wb"); f:write(spm); f:close()
local body = { _addComponent = function() return comp end }
local c, note = HD.build(body, { id = "x", hd = "x.spm", dir = dir }, "w", { HDGuessParams = true })
local first = table.concat(tried, ",")
tried = {}
local c2, note2 = HD.build(body, { id = "x", hd = "x.spm", dir = dir }, "w", { HDGuessParams = true })
os.remove(dir .. "x.spm")
return note, first, note2, table.concat(tried, ",")
''', raw)
note, first, note2, second = res
print("选材质：", note, "|", first, "| 第二次：", second)
assert "M_Prop_Master" in note and "Albedo" in note and "（受光照）" in note, note
assert "材质原来的贴图参数 Albedo=" in note and "读不出" not in note, note
assert first == "M_Prop_Master", first
assert second == "M_Prop_Master" and "M_Prop_Master" in note2
print("PASS hd model")
