"""人形角色（有姿势表 pose_<名字>.lua）默认用 HumanMaterial；实测：默认 unlit 没生效，加日志查。"""
from test_uebuddy import FAKE, new_lua


def run(cfg_lua, pose=True):
    L = new_lua()
    L.execute(FAKE)
    return L.execute(r'''
package.loaded["pose_fish"] = %s
COMP.GetNumMaterials = function() return 1 end
COMP.GetMaterial = function() return nil end
local buddy, note = require("uebuddy").build(FAKEBODY, %s)
return table.concat(LOGS, "\n"), note
''' % ("{ poses = {}, bones = {} }" if pose else "nil", cfg_lua))


def test_humanoid_defaults_to_human_material():
    logs, note = run('{ BuddyAsset = "/Game/P/SK_Fish.SK_Fish", BuddyAnimMode = "anim", HumanMaterial = "unlit" }')
    assert "姿势表 pose_fish：有 → 用 unlit" in logs, logs
    assert "不受光材质" in (note or "") + logs, (note, logs)


def test_buddymaterial_overrides():
    logs, _ = run('{ BuddyAsset = "/Game/P/SK_Fish.SK_Fish", BuddyAnimMode = "anim", HumanMaterial = "unlit", BuddyMaterial = "keep" }')
    assert "材质选择：BuddyMaterial=keep" in logs, logs


def test_no_pose_table_logs_reason():
    logs, _ = run('{ BuddyAsset = "/Game/P/SK_Fish.SK_Fish", BuddyAnimMode = "anim", HumanMaterial = "unlit" }', pose=False)
    assert "姿势表 pose_fish：没有" in logs and "→ 用 nil" in logs, logs


def test_unlit_texture_from_other_pak_and_brightness():
    """不受光版又黄又亮。贴图可以从莫兰迪色的包拿（BuddyUnlitTexture），设置页亮度乘到 Tex_Color_Pow 上。"""
    L = new_lua()
    L.execute(FAKE)
    res = L.execute(r'''
package.loaded["pose_fish"] = { poses = {}, bones = {} }
ASSETS["/PBZVFXPack/VFX/A_Materials/Template/Original/M_FX_ClipMaster_001.M_FX_ClipMaster_001"] = { name = "clip", IsValid = function() return true end }
ASSETS["/Game/P/T_Fish.T_Fish"] = { name = "T_Fish", IsValid = function() return true end }
ASSETS["/Game/ZeroPal/FishM/T_FishM.T_FishM"] = { name = "T_FishM", IsValid = function() return true end }
local SET = {}
COMP.GetNumMaterials = function() return 1 end
COMP.CreateDynamicMaterialInstance = function()
  return { IsValid = function() return true end,
    SetTextureParameterValue = function(self, p, t) SET.tex = t.name end,
    SetScalarParameterValue = function(self, p, v) SET[p] = v end,
    SetVectorParameterValue = function() end }
end
require("uebuddy").build(FAKEBODY, { BuddyAsset = "/Game/P/SK_Fish.SK_Fish", BuddyAnimMode = "anim", HumanMaterial = "unlit",
  BuddyUnlitTexture = "FishM", BuddyUnlitBrightness = 0.8, BuddyBrightness = 0.5 })
return SET.tex, SET.Tex_Color_Pow
''')
    tex, pw = res
    assert tex == "T_FishM", tex
    assert abs(pw - (1 + (1 - 0.4) * 1.5 + 0.5)) < 1e-6, pw


def test_saturation_picks_nearest_level():
    L = new_lua()
    L.execute(FAKE)
    f = L.eval('require("uebuddy").unlitTextureName')
    cfg = lambda t: L.eval(t)  # noqa: E731
    assert f(cfg('{ BuddyUnlitSatSet = "AurS", BuddyUnlitSatLevels = "60,70,80,90,100", BuddySaturation = 0.83 }')) == "AurS80"
    assert f(cfg('{ BuddyUnlitSatSet = "AurS", BuddyUnlitSatLevels = "60,70,80", BuddySaturation = 1.1 }')) == "AurS80"
    assert f(cfg('{ BuddyUnlitTexture = "AurC", BuddySaturation = 0.9 }')) == "AurC", "没配分档就用 BuddyUnlitTexture"


if __name__ == "__main__":
    test_humanoid_defaults_to_human_material()
    test_buddymaterial_overrides()
    test_no_pose_table_logs_reason()
    test_unlit_texture_from_other_pak_and_brightness()
    test_saturation_picks_nearest_level()
    print("OK")
