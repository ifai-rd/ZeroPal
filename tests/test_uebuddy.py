"""虚幻打包的模型（方案）：pak 里的骨骼模型挂到精灵身上，按状态放动作，状态不变不调引擎；
加载不了就退回导入的模型。"""
import pathlib

from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    return L


FAKE = r'''
U = require("util")
U.log = function(s) LOGS[#LOGS + 1] = s end
LOGS, CALLS = {}, {}
local function obj(name, extra)
  local o = { name = name, IsValid = function() return true end }
  for k, v in pairs(extra or {}) do o[k] = v end
  return o
end
ASSETS = {
  ["/Game/P/SK_Fish.SK_Fish"] = obj("SK_Fish"),
  ["/Game/P/A_Idle.A_Idle"] = obj("A_Idle", { GetPlayLength = function() return 3 end }),
  ["/Game/P/A_Walk.A_Walk"] = obj("A_Walk", { GetPlayLength = function() return 1 end }),
  ["/Game/P/A_Wave.A_Wave"] = obj("A_Wave", { GetPlayLength = function() return 2 end }),
}
LoadAsset = function(p) return ASSETS[p] end
StaticFindObject = function(p) if p:find("SkeletalMeshComponent") then return obj("cls") end end
COMP = obj("skc", {
  SetSkeletalMeshAsset = function(self, m) CALLS[#CALLS + 1] = "mesh:" .. m.name end,
  SetCollisionEnabled = function() end,
  SetCastShadow = function(self, v) CALLS[#CALLS + 1] = "shadow:" .. tostring(v) end,
  SetAnimationMode = function() end,
  K2_SetRelativeTransform = function(self, t) CALLS[#CALLS + 1] = "z:" .. t.Translation.Z end,
  PlayAnimation = function(self, a, loop) CALLS[#CALLS + 1] = "play:" .. a.name .. ":" .. tostring(loop) end,
})
FAKEBODY = { _addComponent = function() return COMP end }
CFG = { BuddyAsset = "/Game/P/SK_Fish.SK_Fish", BuddyFootOffset = 25, BuddyAnimMode = "anim",
  BuddyAnims = { idle = "/Game/P/A_Idle.A_Idle", walk = "/Game/P/A_Walk.A_Walk", wave = "/Game/P/A_Wave.A_Wave", fly = "/Game/P/A_Missing.A_Missing" } }
'''


def test_state_and_fallback():
    L = new_lua()
    P = L.eval('require("uebuddy")')[0]
    st = lambda s: L.eval(s)  # noqa: E731
    assert P.stateOf(st("{ walk = 1, speed = 100 }"), False) == "walk"
    assert P.stateOf(st("{ walk = 1, speed = 0 }"), False) == "idle"
    assert P.stateOf(st("{ perch = 1 }"), True) == "talk"
    assert P.stateOf(st("{ speed = 600 }"), False) == "flyfast"
    assert P.stateOf(st("{ speed = 0 }"), False) == "hover"
    anims = L.eval("{ idle = true, walk = true }")
    assert P.pick(anims, "flyfast") == "idle", "没有飞的动作就退回待机"
    assert P.pick(anims, "walk") == "walk"


def test_build_and_update_only_on_change():
    L = new_lua()
    L.execute(FAKE)
    res = L.execute(r'''
local P = require("uebuddy")
local buddy, note = P.build(FAKEBODY, CFG)
local n0 = #CALLS
for i = 1, 60 do P.update(buddy, { walk = 1, speed = 0 }, false, i / 60, nil) end
local n1 = #CALLS
for i = 1, 60 do P.update(buddy, { walk = 1, speed = 120 }, false, 1 + i / 60, nil) end
-- 小动作 wave：放一次，放完回到待机
P.update(buddy, { walk = 1, speed = 0 }, false, 3, "wave")
for i = 1, 60 do P.update(buddy, { walk = 1, speed = 0 }, false, 3 + i / 60, "wave") end
local during = buddy.cur
for i = 1, 120 do P.update(buddy, { walk = 1, speed = 0 }, false, 4.1 + i / 60, nil) end
return note, table.concat(CALLS, ","), n1 - n0, during, buddy.cur
''')
    note, calls, idle_calls, during, after = res
    print("虚幻模型：", note, "|", calls)
    assert "mesh:SK_Fish" in calls and "shadow:true" in calls and "z:-25" in calls
    assert "加载不了的动作 fly" in note
    assert idle_calls == 1, "一直待机只放一次动作"
    assert calls.count("play:A_Walk:true") == 1
    assert "play:A_Wave:false" in calls and during == "wave" and after == "idle", "小动作放一次就回到待机"


def test_body_falls_back_when_pak_missing():
    L = new_lua()
    L.execute(FAKE)
    res = L.execute(r'''
local Body = require("body")
local cfg = setmetatable({ BuddyAsset = "/Game/P/Nope.Nope" }, { __index = require("config") })
local b = Body.new(cfg, nil)
b.world = "w"
b._addComponent = function() return nil, "x" end
pcall(function() b:_build() end)
return b.report.ue, b.ueBuddy == nil
''')
    why, none = res
    assert none and "加载不了" in why and "~mods" in why and "诊断" in why and "Sphere" in why and "软引用加载" in why, why
    assert any("改用导入的模型" in s for s in L.eval("LOGS").values())


def test_short_name_and_live_setting():
    """settings.txt 里写 BuddyAsset<Tab>MyBuddy 就够了：路径和 14 段动作自动展开，改了会重新生成精灵。"""
    L = new_lua()
    L.execute(FAKE)
    res = L.execute(r'''
local P = require("uebuddy")
local path, anims = P.expand({ BuddyAsset = "MyBuddy", BuddyAnims = {} })
local n = 0
for _ in pairs(anims) do n = n + 1 end
local none = P.expand({ BuddyAsset = "none" })
local LC = require("livecfg")
local cfg = { BuddyAsset = "", BuddyYaw = 0, Skin = "ayin" }
local S = { skinId = "ayin" }
LC.apply("BuddyAsset\tMyBuddy\n", cfg, S)
local first = S.pendingSkin
S.pendingSkin = nil
LC.apply("BuddyAsset\tMyBuddy\nBuddyYaw\t-90\n", cfg, S)
local yaw = S.pendingSkin
S.pendingSkin = nil
LC.apply("BuddyAsset\tMyBuddy\nBuddyYaw\t-90\n", cfg, S)
return path, anims.flyfast, n, none == nil, cfg.BuddyAsset, first, cfg.BuddyYaw, yaw, S.pendingSkin == nil
''')
    path, ff, n, none, asset, first, yaw, yawre, same = res
    assert path == "/Game/ZeroPal/MyBuddy/SK_MyBuddy.SK_MyBuddy", path
    assert ff == "/Game/ZeroPal/MyBuddy/A_flyfast.A_flyfast" and n == 14
    assert none, "none 表示不用"
    assert asset == "MyBuddy" and first == "ayin", "换了模型要重新生成"
    assert yaw == -90 and yawre == "ayin", "改朝向也要重新生成"
    assert same, "没变就不重新生成"


def test_skin_texture_on_buddy():
    """包里不带材质：模型挂上后，每个材质槽贴导入模型那张调好色的贴图（不受光照材质）。"""
    L = new_lua()
    L.execute(FAKE)
    res = L.execute(r'''
local TEX = { name = "tex", IsValid = function() return true end }
local RL = { IsValid = function() return true end,
  ImportFileAsTexture2D = function(self, w, path) IMPORTED = path; return TEX end,
  CreateRenderTarget2D = function(self, w, x, y, fmt, col) RTCOL = col; return { name = "rt", IsValid = function() return true end } end,
  ClearRenderTarget2D = function() end }
local PARENT = { name = "w3d", IsValid = function() return true end }
local oldFind = StaticFindObject
StaticFindObject = function(p)
  if p:find("KismetRenderingLibrary") then return RL end
  return oldFind(p)
end
ASSETS["/Engine/EngineMaterials/Widget3DPassThrough.Widget3DPassThrough"] = PARENT
local SET = {}
COMP.GetNumMaterials = function() return 2 end
COMP.CreateDynamicMaterialInstance = function(self, i, parent)
  local mid = { IsValid = function() return true end }
  mid.SetTextureParameterValue = function(self, p, tx) SET[#SET + 1] = i .. ":" .. tostring(p) .. ":" .. tx.name; mid.t = tx end
  mid.K2_GetTextureParameterValue = function() return mid.t end
  return mid
end
FAKEBODY.skin = { hd = "big_fat_fish.spm", dir = "/r/skins/" }
FAKEBODY.world = "w"
CFG.BuddyMaterial = "skin"
local buddy, note = require("uebuddy").build(FAKEBODY, CFG)
return note, IMPORTED, table.concat(SET, ",")
''')
    note, imported, sets = res
    assert imported == "/r/skins/big_fat_fish_0.png", imported
    assert sets == "0:SlateUI:tex,1:SlateUI:tex", sets
    assert "材质 2 槽贴上 big_fat_fish_0.png" in note, note


def test_load_falls_back_to_soft_ref():
    """实机：UE4SS 的 LoadAsset 读不到 ~mods 包里的新资源，软引用 + LoadAsset_Blocking 能读到。"""
    L = new_lua()
    res = L.execute(r'''
U = require("util")
local OBJ = { name = "sk", IsValid = function() return true end }
LoadAsset = function() return nil end
local KSL = { IsValid = function() return true end,
  MakeSoftObjectPath = function(self, p) return { path = p } end,
  Conv_SoftObjPathToSoftObjRef = function(self, sp) return { ref = sp.path } end,
  LoadAsset_Blocking = function(self, r) if r.ref == "/Game/X/SK_X.SK_X" then return OBJ end end }
StaticFindObject = function(p) if p:find("KismetSystemLibrary") then return KSL end end
return U.load("/Game/X/SK_X.SK_X") == OBJ, U.load("/Game/X/Nope.Nope") == nil
''')
    assert res[0] and res[1], res


def test_bones_mode():
    """默认转骨头：不加载动作资源，每帧整体 1 次 + 骨头轮流转；四元数换算和引擎一致（来回换不变）。"""
    L = new_lua()
    L.execute(FAKE)
    res = L.execute(r'''
local P = require("uebuddy")
-- 换算来回一致
local ok = true
for _, r in ipairs({ {Pitch=10,Yaw=20,Roll=30}, {Pitch=-45,Yaw=170,Roll=-80}, {Pitch=0,Yaw=0,Roll=0} }) do
  local b = P.quatToRot(P.rotToQuat(r))
  for _, k in ipairs({"Pitch","Yaw","Roll"}) do if math.abs(b[k] - r[k]) > 1e-6 then ok = false end end
end
local CALLS2 = {}
COMP.SetSkinnedAssetAndUpdate = function(self, m) CALLS2[#CALLS2 + 1] = "mesh:" .. m.name end
COMP.GetBoneIndex = function(self, n) if n == "head" or n == "arm_l" or n == "tail" then return 3 end return -1 end
COMP.GetBoneRotationByName = function(self, n, sp) return { Pitch = 0, Yaw = 90, Roll = 0 } end
COMP.SetBoneRotationByName = function(self, n, r, sp) CALLS2[#CALLS2 + 1] = "bone:" .. n end
COMP.K2_SetRelativeTransform = function(self, t) CALLS2[#CALLS2 + 1] = "tf" end
local cfg = { BuddyAsset = "/Game/P/SK_Fish.SK_Fish", BuddyFootOffset = 20 }
local buddy, note = P.build(FAKEBODY, cfg)
local Body = require("body")
for f = 1, 2 do
  P.pose(buddy, { body = Body.hdMotion(f / 60, 0, nil, {}, nil, 1, nil),
    part = function(role) return Body.partMotion(role, f / 60, 0, nil, {}, nil, 1, nil) end, frame = f })
end
P.update(buddy, { speed = 600 }, false, 1, nil)   -- 转骨头模式不放动作
return ok, buddy.mode, table.concat(buddy.roles, " "), note, table.concat(CALLS2, ",")
''')
    ok, mode, roles, note, calls = res
    assert ok, "四元数换算来回要一致"
    assert mode == "bones" and roles == "head arm_l tail", roles
    assert "转骨头动（head arm_l tail）" in note and "动作 无" in note, note
    assert "play:" not in calls
    # 每帧：整体 1 次 + 3 根骨头里的一半
    assert calls.count("tf") == 3 and calls.count("bone:") == 3, calls   # 生成时摆 1 次 + 两帧各 1 次；骨头两帧轮完一遍


def test_char_material():
    """默认借玩家角色身上的材质：找像底色图的参数换成我们的 _lit 贴图，法线换平的；头发、皮肤之类跳过。"""
    import tempfile, os
    d = tempfile.mkdtemp()
    open(os.path.join(d, "fish_0_lit.png"), "wb").write(b"x")
    open(os.path.join(d, "fish_0_raw.png"), "wb").write(b"x")
    L = new_lua()
    L.execute(FAKE)
    L.globals().SKDIR = d.replace("\\", "/") + "/"
    res = L.execute(r'''
local TEX = { name = "ourtex", IsValid = function() return true end }
local FLAT = { name = "flat", IsValid = function() return true end }
ASSETS["/Engine/EngineMaterials/FlatNormal.FlatNormal"] = FLAT
local RL = { IsValid = function() return true end,
  ImportFileAsTexture2D = function(self, w, path) IMPORTED = path; return TEX end,
  CreateRenderTarget2D = function(self, w, x, y, fmt, col) RTCOL = col; return { name = "rt", IsValid = function() return true end } end,
  ClearRenderTarget2D = function() end }
local function mi(name, params)
  local arr = {}
  for _, p in ipairs(params) do
    arr[#arr + 1] = { ParameterInfo = { Name = p[1] }, ParameterValue = { IsValid = function() return true end, GetName = function() return p[2] end } }
  end
  return { IsValid = function() return true end, GetFullName = function() return name end,
    TextureParameterValues = arr, ScalarParameterValues = {} }
end
local HAIR = mi("MaterialInstanceConstant /Game/Char/MI_Hero_Hair", { { "BaseColor", "T_Hair_BC" } })
local CAP = mi("MaterialInstanceConstant /Game/Char/MI_Hero_Cap_01", { { "BaseColor", "T_Cap_BC" }, { "Normal", "T_Cap_N" }, { "Mix", "T_Cap_Mix" } })
local MESH = { IsValid = function() return true end, GetNumMaterials = function() return 2 end,
  GetMaterial = function(self, i) return i == 0 and HAIR or CAP end }
local PLAYER = { IsValid = function() return true end, Mesh = MESH }
local oldFind = StaticFindObject
StaticFindObject = function(p)
  if p:find("KismetRenderingLibrary") then return RL end
  return oldFind(p)
end
local SET = {}
COMP.GetNumMaterials = function() return 1 end
COMP.CreateDynamicMaterialInstance = function(self, i, parent)
  local mid = { IsValid = function() return true end, parent = parent }
  mid.SetTextureParameterValue = function(self, p, tx) SET[#SET + 1] = tostring(p) .. "=" .. tx.name; mid[p] = tx end
  mid.K2_GetTextureParameterValue = function(self, p) return mid[p] end
  mid.SetScalarParameterValue = function() end
  return mid
end
FAKEBODY.skin = { hd = "fish.spm", dir = SKDIR }
FAKEBODY.world = "w"
FAKEBODY.player = PLAYER
local cfg = { BuddyAsset = "/Game/P/SK_Fish.SK_Fish", BuddyCharFill = "mix = 1,0.5,0,1; MaskTex=keep", BuddyCharScalar = "ColorTiling=1; bad" }
local buddy, note = require("uebuddy").build(FAKEBODY, cfg)
return note, IMPORTED, table.concat(SET, ","), RTCOL and RTCOL.G
''')
    note, imported, sets, g = res
    assert imported.endswith("fish_0_raw.png"), imported
    assert "BaseColor=ourtex" in sets and "Normal=flat" in sets and "Mix=rt" in sets, sets
    assert g == 0.5 and "Mix=1,0.5,0,1" in note and "ColorTiling=1" in note and "bad" not in note, (g, note)
    assert "MI_Hero_Cap_01" in note and "Hair" not in note, note
    # 角色身上什么都找不到时，日志要列出组件和材质，方便下一轮查
    res = L.execute(r'''
local HD = require("hdmesh")
HD.charList = nil
local EMPTY = { IsValid = function() return true end, GetNumMaterials = function() return 1 end,
  GetMaterial = function() return { IsValid = function() return true end,
    GetFullName = function() return "MaterialInstanceDynamic /Game/Char/Skin/MI_Body_X" end, TextureParameterValues = {} } end }
local mid, why = HD.charMaterial(COMP, 0, { IsValid = function() return true end, Mesh = EMPTY }, FAKEBODY.skin, "w", {})
return why, HD.charList == nil
''')
    why, cleared = res
    assert "组件 1 个" in why and "MI_Body_X[]" in why and "(跳过)" not in why, why
    assert cleared


def test_named_material():
    """BuddyMaterial 写材质名字：从模型同一个文件夹加载，所有槽都换上，日志写出槽里实际的材质。"""
    L = new_lua()
    L.execute(FAKE)
    note = L.execute(r'''
local DBG = { IsValid = function() return true end, GetName = function() return "M_Fish_UV" end }
ASSETS["/Game/P/M_Fish_UV.M_Fish_UV"] = DBG
local slots = {}
COMP.GetNumMaterials = function() return 2 end
COMP.SetMaterial = function(self, i, m) slots[i] = m end
COMP.GetMaterial = function(self, i) return slots[i] end
local buddy, note = require("uebuddy").build(FAKEBODY, { BuddyAsset = "/Game/P/SK_Fish.SK_Fish", BuddyMaterial = "M_Fish_UV" })
return note
''')
    assert "材质换成 M_Fish_UV" in note and "槽：M_Fish_UV M_Fish_UV" in note, note


if __name__ == "__main__":
    test_named_material()
    test_char_material()
    test_bones_mode()
    test_load_falls_back_to_soft_ref()
    test_skin_texture_on_buddy()
    test_short_name_and_live_setting()
    test_state_and_fallback()
    test_build_and_update_only_on_change()
    test_body_falls_back_when_pak_missing()
    print("PASS uebuddy")
