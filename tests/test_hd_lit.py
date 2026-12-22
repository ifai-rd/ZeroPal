"""高清模型融入画面（第一步）：受光照材质 + 投影子 + 关掉自带小灯。
实机用的是不受光照的界面材质、影子关着，看着像贴在画面上、不在一个图层。
现在：导入时另存一份原色贴图（_raw.png）；游戏里在已加载的“材质实例”里找真用底色贴图的受光照材质，用原色贴图；
找不到才退回不受光照 + 烘过明暗的贴图。"""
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


def make_model():
    m = trimesh.creation.box(extents=[1, 1, 2])
    uv = np.stack([m.vertices[:, 0] + 0.5, m.vertices[:, 2] / 2 + 0.5], 1)
    img = Image.new("RGB", (32, 32), (60, 120, 200))
    m.visual = trimesh.visual.TextureVisuals(uv=uv, image=img)
    path = tmp / "box.glb"
    m.export(path)
    return path


def test_raw_texture_saved():
    st = skins.export_hd(make_model(), tmp / "out", "box")
    assert "box_0_raw.png" in st["files"] and "box_0_rawbgr.png" in st["files"], st
    bgr = np.asarray(Image.open(tmp / "out" / "box_0_rawbgr.png").convert("RGB"), dtype=float)
    assert abs(bgr.mean(axis=(0, 1)) - [200, 120, 60]).max() < 2, "红蓝对调的那份"
    raw = np.asarray(Image.open(tmp / "out" / "box_0_raw.png").convert("RGB"), dtype=float)
    baked = np.asarray(Image.open(tmp / "out" / "box_0.png").convert("RGB"), dtype=float)
    assert abs(raw.mean(axis=(0, 1)) - [60, 120, 200]).max() < 2, "原色贴图不烘明暗"
    assert baked.mean() < raw.mean() * 0.9, "不受光照用的那张照旧烘暗"
    assert skins.raw_texture_name("a_1.png") == "a_1_raw.png"
    L = new_lua()
    assert L.eval('require("hdmesh").rawName("a_1.png")') == "a_1_raw.png", "游戏里的文件名规则要一致"
    assert skins.raw_texture_name("a_1.png", swap_rb=True) == "a_1_rawbgr.png"
    assert L.eval('require("hdmesh").rawName("a_1.png", true)') == "a_1_rawbgr.png"
    # 不烘的时候不多存一份
    st2 = skins.export_hd(make_model(), tmp / "out2", "box", bake=False)
    assert not any(f.endswith("_raw.png") for f in st2["files"])


FAKE_ENGINE = r'''
local function obj(name, extra)
  local o = { name = name, IsValid = function() return true end }
  for k, v in pairs(extra or {}) do o[k] = v end
  return o
end
-- 假的 TArray：GetArrayNum + 下标从 1 开始
local function tarray(items)
  local t = { GetArrayNum = function() return #items end }
  return setmetatable(t, { __index = function(_, i) return items[i] end })
end
local function fname(s) return { ToString = function() return s end } end
local function tp(name, texName)
  return { ParameterInfo = { Name = fname(name) }, ParameterValue = obj(texName, { GetName = function() return texName end }) }
end
local function material(path, blend, shading)
  return obj(path, { MaterialDomain = 0, BlendMode = blend, ShadingModel = shading,
    GetFullName = function() return "Material " .. path end })
end
local M_PROP = material("/Game/Master/M_Prop.M_Prop", 0, 1)
local M_GLASS = material("/Game/Master/M_Glass.M_Glass", 2, 1)
-- uses：这个材质实例的哪个参数真的决定颜色（假引擎里只有它能挂上贴图）
local function mic(path, base, params, uses)
  return obj(path, { GetFullName = function() return "MaterialInstanceConstant " .. path end,
    GetBaseMaterial = function() return base end, TextureParameterValues = tarray(params), uses = uses })
end
MICS = {
  mic("/Game/UI/MI_Button.MI_Button", M_PROP, { tp("BaseColor", "T_Button_D") }, "BaseColor"),            -- 界面：跳过
  mic("/Game/Props/MI_Window.MI_Window", M_GLASS, { tp("BaseColor", "T_Window_D") }, "BaseColor"),        -- 半透明：跳过
  mic("/Game/Props/MI_Rock.MI_Rock", M_PROP, { tp("NormalMap", "T_Rock_N") }, nil),                       -- 没有底色图
  mic("/Game/Props/MI_Barrel.MI_Barrel", M_PROP,
      { tp("Tex_A", "T_Barrel_D"), tp("NormalMap", "T_Barrel_N"), tp("ORM", "T_Barrel_ORM") }, "Tex_A"),   -- 贴图多：排后面
  mic("/Game/Props/MI_Box.MI_Box", M_PROP, { tp("BaseColorMap", "T_Box_BC"), tp("Normal", "T_Box_N") }, "BaseColorMap"),
}
MICS[#MICS].ScalarParameterValues = tarray({ { ParameterInfo = { Name = fname("RVT_Blend") }, ParameterValue = 1 },
  { ParameterInfo = { Name = fname("Roughness") }, ParameterValue = 0.5 } })
FindAllOf = function(cls) if cls == "MaterialInstanceConstant" then return MICS end if cls == "Material" then return {} end end
FLAT = obj("FlatNormal")
local loaded = { ["/Engine/EngineMaterials/FlatNormal.FlatNormal"] = FLAT,
  ["/Engine/EngineMaterials/Widget3DPassThrough.Widget3DPassThrough"] = obj("Widget3DPassThrough") }
LoadAsset = function(p) return loaded[p] end
TEXFILES = {}
local rl = obj("rl", { ImportFileAsTexture2D = function(self, w, p)
  local t = obj(p:match("[^/]+$"), { SRGB = true }); TEXFILES[#TEXFILES + 1] = p:match("[^/]+$"); return t end })
StaticFindObject = function(p) if p == "/Script/Engine.Default__KismetRenderingLibrary" then return rl end end
SET, SHADOW, TRIED = {}, {}, {}
local n = 0
COMP = obj("pmc", {
  SetCollisionEnabled = function() end,
  SetCastShadow = function(self, v) SHADOW[#SHADOW + 1] = v end,
  CreateMeshSection_LinearColor = function() n = n + 1 end, GetNumSections = function() return n end,
  CreateDynamicMaterialInstance = function(self, i, parent)
    TRIED[#TRIED + 1] = parent.name:match("([^/.]+)$")
    local set = {}
    return obj("mid", {
      SetTextureParameterValue = function(_, p, t)
        if parent.uses == nil and parent.name:find("Widget") then set[p] = t end
        if parent.uses == p or (parent.uses and p ~= parent.uses) then set[p] = t end
        SET[#SET + 1] = p .. "=" .. t.name
      end,
      K2_GetTextureParameterValue = function(_, p) return set[p] end,
      SetScalarParameterValue = function() end,
    })
  end,
})
'''


def run_build(cfg_lua, spm_dir, rescan=True):
    L = new_lua()
    L.execute(FAKE_ENGINE)
    res = L.execute(r'''
local dir, cfg = ...
U = require("util")
local HD = require("hdmesh")
local body = { _addComponent = function() return COMP end }
local c, note, textured, parts, lit = HD.build(body, { id = "box", hd = "box.spm", dir = dir }, "w", cfg)
return note, lit, table.concat(TEXFILES, ","), table.concat(SET, ","), tostring(SHADOW[1]), table.concat(TRIED, ",")
''', spm_dir, L.eval(cfg_lua))
    return res


def test_scan_mic_order():
    L = new_lua()
    L.execute(FAKE_ENGINE)
    names = L.execute('''
U = require("util")
local out = {}
for _, c in ipairs(require("hdmesh").scanMIC()) do out[#out + 1] = c.path:match("([^/.]+)$") .. ":" .. c.param end
return table.concat(out, ",")
''')
    print("材质实例候选：", names)
    assert names == "MI_Box:BaseColorMap,MI_Barrel:Tex_A", names


def test_build_lit_uses_raw_and_shadow():
    skins.export_hd(make_model(), tmp / "lit", "box")
    d = str(tmp / "lit") + "/"
    note, lit, texfiles, sets, shadow, tried = run_build("{}", d)
    print("受光照：", note, "|", texfiles, "|", sets)
    assert lit is True and "MI_Box" in note and "（受光照）" in note, note
    assert "BaseColorMap=box_0_rawbgr.png" in sets, "受光照材质用原色贴图（默认红蓝对调的那份，实机），不用烘过的"
    assert "红蓝对调 是" in note, note
    assert "脚底在中心下方 21 厘米" in note, "落地走路按模型真实的最低点算站多高"
    assert "清零 RVT_Blend" in note and "Roughness" not in note.split("清零")[1], "地形混色这类数值清零，别的不动"
    assert "Normal=FlatNormal" in sets, "原材质的法线图换成平的，免得印出箱子的花纹"
    assert shadow == "true" and "投影子" in note


def test_unlit_and_skip_and_old_import():
    skins.export_hd(make_model(), tmp / "u", "box")
    d = str(tmp / "u") + "/"
    note, lit, texfiles, sets, shadow, tried = run_build('{ HDMaterial = "unlit" }', d)
    assert lit is False and "Widget3DPassThrough" in note
    assert "_raw" not in sets and "SlateUI=box_0.png" in sets, sets
    note, lit, texfiles, sets, *_ = run_build("{ HDLitSwapRB = true }", d)
    assert "BaseColorMap=box_0_rawbgr.png" in sets, sets
    note, lit, texfiles, sets, *_ = run_build("{ HDLitSwapRB = false }", d)
    assert "BaseColorMap=box_0_raw.png" in sets, sets
    note, lit, *_ = run_build("{ HDMaterialSkip = 1 }", d)
    assert "MI_Barrel" in note and "Tex_A" in note, note
    # 旧导入没有 _raw.png：受光照也照样用烘过的那张，不报错
    (tmp / "u" / "box_0_raw.png").unlink()
    (tmp / "u" / "box_0_rawbgr.png").unlink()
    note, lit, texfiles, sets, *_ = run_build("{}", d)
    assert lit is True and "BaseColorMap=box_0.png" in sets, sets
    # 不要影子
    *_, shadow, _ = run_build("{ HDCastShadow = false }", d)
    assert shadow == "false"


def test_nothing_found_falls_back_unlit():
    skins.export_hd(make_model(), tmp / "n", "box")
    L = new_lua()
    L.execute(FAKE_ENGINE)
    L.execute("MICS = {}")
    res = L.execute(r'''
local dir = ...
U = require("util")
local HD = require("hdmesh")
local c, note, textured, parts, lit = HD.build({ _addComponent = function() return COMP end }, { id = "box", hd = "box.spm", dir = dir }, "w", {})
return note, lit, table.concat(SET, ",")
''', str(tmp / "n") + "/")
    note, lit, sets = res
    assert lit is False and "Widget3DPassThrough" in note and "SlateUI=box_0.png" in sets, (note, sets)


def test_prefers_flatten_and_skips_environment():
    L = new_lua()
    L.execute(FAKE_ENGINE)
    names = L.execute('''
U = require("util")
local function tarray(items) return setmetatable({ GetArrayNum = function() return #items end }, { __index = function(_, i) return items[i] end }) end
local function tp(n, t) return { ParameterInfo = { Name = { ToString = function() return n end } }, ParameterValue = { IsValid = function() return true end, GetName = function() return t end } } end
local function mat(path) return { IsValid = function() return true end, MaterialDomain = 0, BlendMode = 0, ShadingModel = 1, GetFullName = function() return "Material " .. path end } end
local function mic(path, base, params)
  return { IsValid = function() return true end, GetFullName = function() return "MaterialInstanceConstant " .. path end,
    GetBaseMaterial = function() return base end, TextureParameterValues = tarray(params) }
end
MICS = {
  mic("/Game/Env/MI_MossyBuddha_Statue_001.MI_MossyBuddha_Statue_001", mat("/Game/Master/MA_Environment.MA_Environment"), { tp("Albedo", "T_Buddha_D") }),
  mic("/Game/Maps/HLOD/FlattenMaterial_1.FlattenMaterial_1", mat("/Engine/EngineMaterials/BaseFlattenMaterial.BaseFlattenMaterial"),
      { tp("BaseColorTexture", "T_Flat_D"), tp("NormalTexture", "T_Flat_N") }),
}
local HD = require("hdmesh")
local out = {}
for _, c in ipairs(HD.scanMIC({ HDAllowHLOD = true })) do out[#out + 1] = c.path:match("([^/.]+)$") end
local def = {}
for _, c in ipairs(HD.scanMIC({})) do def[#def + 1] = c.path:match("([^/.]+)$") end
return table.concat(out, ","), table.concat(def, ",")
''')
    names, default = names
    print("候选顺序：", names, "| 默认（不用 HLOD）：", default)
    assert "Flatten" not in default and "Approximate" not in default, "实机：HLOD 材质颜色不稳、贴地会被吃掉，默认不用"
    assert names.split(",")[0] == "FlattenMaterial_1", names
    assert names.split(",")[-1].startswith("MI_MossyBuddha"), names


def test_swap_rb_by_material():
    L = new_lua()
    sw = L.eval('require("hdmesh").swapRB')
    cfg = L.eval('{ HDLitSwapRB = "auto" }')
    # 实机：FlattenMaterial 要对调，Approximate_L1 对调了反而变橙
    assert sw("MaterialInstanceConstant /Game/Maps/HLOD/FlattenMaterial_3.FlattenMaterial_3（BaseColorTexture）", cfg) is True
    assert sw("MaterialInstanceConstant /Game/Maps/HLOD/Approximate_L1_X-9_Y19.Approximate_L1_X-9_Y19（BaseColorTexture）", cfg) is False
    assert sw("/Game/Props/MI_Box.MI_Box", cfg) is False
    assert sw("x", L.eval('{ HDLitSwapRB = true }')) is True


if __name__ == "__main__":
    test_swap_rb_by_material()
    test_prefers_flatten_and_skips_environment()
    test_raw_texture_saved()
    test_scan_mic_order()
    test_build_lit_uses_raw_and_shadow()
    test_unlit_and_skip_and_old_import()
    test_nothing_found_falls_back_unlit()
    print("PASS hd lit")
