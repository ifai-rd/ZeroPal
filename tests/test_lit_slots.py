"""受光材质版：绑骨脚本写出法线/ARM 贴图，打包脚本按槽建材质实例。CI 没有 Blender 和虚幻，只查结构。"""
import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
RIG = (ROOT / "tools/ue_buddy/rig_humanoid.py").read_text(encoding="utf-8")
IMP = (ROOT / "tools/ue_buddy/import_buddy_ue.py").read_text(encoding="utf-8")


def funcs(src):
    return {n.name for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef)}


def test_rig_writes_lit_maps():
    f = funcs(RIG)
    assert {"material_maps", "base_images", "export_lit_maps", "unlink_extra_maps", "replace_base", "_join_material_seams"} <= f
    assert "n[..., 1] = 1.0 - n[..., 1]" in RIG, "glTF 法线（OpenGL）要翻成虚幻的 DirectX"
    assert "for im in base_images():" in RIG, "只调底色图，法线和 ARM 不能被调暖白"
    assert "if export_lit_maps():" in RIG


def test_import_slot_materials():
    f = funcs(IMP)
    assert {"lit_slot_mi", "lit_import_tex", "lit_parent"} <= f
    tree = ast.parse(IMP)
    parents = next(ast.literal_eval(n.value) for n in tree.body
                   if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "LIT_PARENTS")
    assert "MI_Hero_Hun_Young_Skin" in parents["skin"] and "*" in parents
    dry = next(ast.literal_eval(n.value) for n in tree.body
               if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "LIT_DRY")
    assert {k for k, v in dry} == {"Wetness Min", "Wetness Max", "RainDrops | StaticDrops Intensity",
                                   "RainDrops | DrippingDrop Intensity"} and all(v == 0 for _, v in dry)
    assert 'setp(tx, "virtual_texture_streaming", True)' in IMP


def test_skin_micro_normal_flat():
    assert '("SkinNormal_MICRO", texcache["flatn"])' in IMP


def _lua():
    from lupa import lua54
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    scripts = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"
    L.execute(f'package.path = [[{scripts.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    return L


def test_mat_params_per_slot():
    """BuddyMatVectors 的 @槽名：只改那个槽，全局和图层 0 各写一份"""
    L = _lua()
    calls = L.execute(r'''
U = require("util"); U.log = function() end
CALLS = {}
local function obj(t) t.IsValid = function() return true end; return t end
local function mat(n) return obj({ GetName = function() return n end }) end
local mats = { [0] = mat("MI_Velissea_Hair"), [1] = mat("MI_Velissea_Skin") }
local function mid(i) return obj({
  SetVectorParameterValue = function(_, k, c) CALLS[#CALLS + 1] = i .. ":vec:" .. k .. ":" .. c.R end,
  SetVectorParameterValueByInfo = function(_, info, c) CALLS[#CALLS + 1] = i .. ":veclayer:" .. info.Name .. ":" .. info.Index end,
  SetScalarParameterValue = function(_, k, x) CALLS[#CALLS + 1] = i .. ":scal:" .. k .. ":" .. x end,
  SetScalarParameterValueByInfo = function() end,
  K2_GetScalarParameterValue = function() return 1 end }) end
local comp = obj({ GetNumMaterials = function() return 2 end, GetMaterial = function(_, i) return mats[i] end,
  CreateDynamicMaterialInstance = function(_, i) return mid(i) end })
require("uebuddy").applyMatParams(comp, "Roughness_Min=0.9", "Albedo_Controls@Skin=1.15,0.9,1,0;Albedo_Controls@Metal=1,1,1,0")
return table.concat(CALLS, ",")
''')
    assert "1:vec:Albedo Controls:1.15" in calls and "1:veclayer:Albedo Controls:0" in calls
    assert "0:scal:Roughness Min:0.9" in calls
    assert "Metal" not in calls, "没有的槽跳过"


def test_skinbody_defaults():
    src = (ROOT / "tools" / "ue_buddy" / "import_buddy_ue.py").read_text(encoding="utf-8")
    assert '"skinbody": "1.15,0.9,0.95,0"' in src


def test_slot_found_like_ingame():
    """实机：GetName 返回 nil，名字要用 GetFName():ToString()；槽名表是 Lua 表，元素 :get():ToString()"""
    from lupa import lua54
    import pathlib
    S = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{S.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    res = L.execute(r'''
    local function obj(t) t.IsValid = function() return true end; return t end
    local function fn(s) return { ToString = function() return s end } end
    local slots = { "Skin", "Hair", "Cloth", "Metal", "SkinBody" }
    local mats = {}
    for i = 0, 4 do mats[i] = obj({ GetFName = function() return fn("MI_Velissea_" .. slots[i + 1]) end }) end
    local comp = obj({ GetNumMaterials = function() return 5 end, GetMaterial = function(_, i) return mats[i] end })
    local M = require("uebuddy")
    local a = { M.slotIndex(comp, "Skin"), M.slotIndex(comp, "SkinBody"), M.slotIndex(comp, "Metal") }
    -- 材质名读不出来时按槽名
    local anon = {}
    for i = 0, 4 do anon[i] = obj({}) end
    local names = {}
    for i, s in ipairs(slots) do names[i] = { get = function() return fn(s) end } end
    local comp2 = obj({ GetNumMaterials = function() return 5 end, GetMaterial = function(_, i) return anon[i] end,
      GetMaterialSlotNames = function() return names end })
    return a[1], a[2], a[3], M.slotIndex(comp2, "SkinBody"), M.slotIndex(comp2, "Nope")
    ''')
    assert tuple(res) == (0, 4, 3, 4, None)
