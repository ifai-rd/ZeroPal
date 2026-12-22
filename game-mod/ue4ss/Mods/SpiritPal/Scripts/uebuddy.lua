-- 虚幻打包的模型（方案）：小动物模型在虚幻编辑器里做成带骨骼、动作和自己材质的模型，
-- 打成 pak 放进游戏的 Paks\~mods（打包脚本见 tools/ue/）。这里负责在游戏里把它挂到精灵身上，按状态放动作。
-- 游戏自己的光、影子、雾都会照在它身上，和场景是同一个图层；动作是真骨骼动画，不再拆块硬摆。
--
-- config.lua：
--   BuddyAsset = "/Game/ZeroPal/MyBuddy/SK_MyBuddy.SK_MyBuddy"   -- 骨骼模型
--   BuddyAnims = { idle = "...", walk = "...", fly = "...", flyfast = "...", talk = "...", wave = "...", ... }
--   BuddyScale / BuddyYaw（模型正面和游戏 +X 差几度）/ BuddyFootOffset（模型原点在脚底时，从精灵中心往下挪多少厘米）
-- 放动作只在状态变了的时候调一次引擎（PlayAnimation），平时每帧不多调用。
local U = require("util")

local M = {}

-- 每种状态没有对应动作时，按顺序退到下一个
M.FALLBACK = {
    walk = { "walk", "idle" },
    idle = { "idle" },
    perch = { "perch", "idle" },
    hover = { "hover", "fly", "idle" },
    fly = { "fly", "hover", "idle" },
    flyfast = { "flyfast", "fly", "hover", "idle" },
    talk = { "talk", "idle" },
}

-- 现在该放哪种动作（纯 Lua）。st：跟随状态；talking：在说话
function M.stateOf(st, talking)
    st = st or {}
    local speed = st.speed or 0
    if (st.walk or 0) > 0.5 then
        if speed > 30 then return "walk" end
        return talking and "talk" or "idle"
    end
    if (st.perch or 0) > 0.5 then return talking and "talk" or "perch" end
    if speed > 450 then return "flyfast" end
    if speed > 60 then return "fly" end
    return talking and "talk" or "hover"
end

-- 按退路找有的动作名
function M.pick(anims, state)
    for _, k in ipairs(M.FALLBACK[state] or { state, "idle" }) do
        if anims[k] then return k end
    end
    return nil
end

-- 打包脚本做出来的标准动作名
M.TAKES = { "idle", "walk", "fly", "flyfast", "hover", "talk", "stretch", "look", "spin", "hop", "wag", "wave", "scratch", "doze" }

-- BuddyAsset 可以只写打包时的名字（比如 MyBuddy）：自动展开成
-- /Game/ZeroPal/MyBuddy/SK_MyBuddy.SK_MyBuddy，BuddyAnims 没填时按标准动作名找 A_idle、A_walk……
function M.expand(cfg)
    local path, anims = cfg.BuddyAsset, cfg.BuddyAnims or {}
    if type(path) ~= "string" or path == "" or path == "none" then return nil, anims end
    if not path:find("/", 1, true) then
        local n = path
        path = ("/Game/ZeroPal/%s/SK_%s.SK_%s"):format(n, n, n)
        if next(anims) == nil then
            anims = {}
            for _, k in ipairs(M.TAKES) do anims[k] = ("/Game/ZeroPal/%s/A_%s.A_%s"):format(n, k, k) end
        end
    end
    return path, anims
end

M.PROBE_ASSETS = {
    "/Engine/EngineMeshes/Sphere.Sphere", "/Engine/BasicShapes/Cube.Cube", "/Engine/BasicShapes/Cone.Cone",
    "/Engine/BasicShapes/Cylinder.Cylinder", "/Engine/BasicShapes/Plane.Plane", "/Engine/EngineMeshes/Cylinder.Cylinder",
    "/Engine/EngineResources/DefaultTexture.DefaultTexture", "/Engine/EngineMaterials/DefaultDiffuse.DefaultDiffuse",
}

-- 加载失败时查一下卡在哪（只在失败时跑一次）：包有没有挂上、LoadAsset 本身能不能用、换种写法能不能加载
local function try(fn, arg)
    if type(fn) ~= "function" then return "无此函数" end
    local ok, r = pcall(fn, arg)
    if not ok then return "报错 " .. (tostring(r):match("^[^\n]*") or "?") end
    if U.valid(r) then
        local n = U.call(r, "GetFullName")
        return "有（" .. tostring(n or "?") .. "）"
    end
    return "没有"
end

function M.diagnose(path)
    local pkg = path:match("^([^%.]+)") or path
    local out = {
        "已在内存 " .. try(StaticFindObject, path),
        "按包名加载 " .. try(LoadAsset, pkg),
        "完整路径再加载 " .. try(LoadAsset, path),
    }
    -- 同一个包里别的资源（骨架、一段动作）：它们能加载而模型不能，说明包挂上了，是模型引用的东西（材质、贴图）在游戏里找不到
    local dir, n = path:match("^(.*)/SK_([%w_]+)%.")
    if dir then
        out[#out + 1] = "骨架 " .. try(LoadAsset, ("%s/SK_%s_Skeleton.SK_%s_Skeleton"):format(dir, n, n))
        out[#out + 1] = "动作 " .. try(LoadAsset, dir .. "/A_idle.A_idle")
    end
    -- 换一种加载方法：软引用 + KismetSystemLibrary.LoadAsset_Blocking（不走 UE4SS 的 LoadAsset）
    local ksl = U.find("/Script/Engine.Default__KismetSystemLibrary")
    out[#out + 1] = "软引用加载 " .. try(function(pth)
        local sp = ksl:MakeSoftObjectPath(pth)
        local ref = ksl:Conv_SoftObjPathToSoftObjRef(sp)
        return ksl:LoadAsset_Blocking(ref)
    end, path)
    -- LoadAsset 到底能不能从硬盘读：找几个游戏里一般有、但这会儿还没加载的引擎资源试（Sphere 很可能早就在内存里，证明不了什么）
    for _, p in ipairs(M.PROBE_ASSETS) do
        local before = U.valid(select(2, pcall(StaticFindObject, p))) and "原本在内存" or "原本不在内存"
        out[#out + 1] = (p:match("([^/%.]+)$") or p) .. " " .. before .. "→" .. try(LoadAsset, p)
    end
    local s = "；诊断：" .. table.concat(out, "，")
    U.log("虚幻模型加载诊断 " .. path .. s)
    return s
end

-- 在精灵身上挂骨骼模型。成功返回 { comp, anims = {名字 = 动作资源}, foot }；失败返回 nil, 原因
-- 每个模型自己的贴图设置（config 的 BuddyLooks，按 BuddyAsset 的名字）：换模型时不用手改分档贴图、不受光亮度。
-- 只管和模型绑定的几项（BuddyUnlitSatSet、BuddyUnlitSatLevels、BuddyUnlitTexture、BuddyUnlitBrightness），亮度、对比度、饱和度滑条还是全局的
-- BuddyMatVectors（受光版各材质槽的颜色）：settings.txt 里自己写了非空的值时用自己写的，方便实时试
-- HumanMaterial、BuddyMaterial 也按模型定，压过 settings.txt 的全局值
M.LOOK_KEYS = { BuddyUnlitSatSet = true, BuddyUnlitSatLevels = true, BuddyUnlitTexture = true, BuddyUnlitBrightness = true, BuddyMatVectors = true,
    HumanMaterial = true, BuddyMaterial = true }
M.LOOK_USER_FIRST = { BuddyMatVectors = true }
function M.lookCfg(cfg)
    local nm = tostring(cfg.BuddyAsset or ""):match("([%w_]+)$") or ""
    nm = nm:gsub("^SK_", "")
    local look = type(cfg.BuddyLooks) == "table" and cfg.BuddyLooks[nm] or nil
    if not look then return cfg end
    return setmetatable({}, { __index = function(_, k)
        local v = cfg[k]
        if M.LOOK_USER_FIRST[k] and type(v) == "string" and v ~= "" then return v end
        if M.LOOK_KEYS[k] and look[k] ~= nil then return look[k] end
        return v
    end })
end

-- 玩家问受光版为什么发灰发绿。游戏常给主角单独打光（光照通道 1、2 上的补光、轮廓光），
-- 或者用自定义深度和模板值让后期单独给角色调色；我们新加的模型组件只在默认通道 0、没有模板值，这些都吃不到，
-- 只剩场景（竹林）的环境光。生成模型时记一行主角身体模型和模型的这几项（只一次，不每帧调）；
-- BuddyCopyCharRender = true 时照抄主角的光照通道、自定义深度和模板值
M.RENDER_KEYS = { "bRenderCustomDepth", "CustomDepthStencilValue", "bCastDynamicShadow", "bAffectDynamicIndirectLighting", "bReceivesDecals" }
function M.renderInfo(c)
    if not U.valid(c) then return "无" end
    local lc = U.field(c, "LightingChannels")
    local function b(k)
        local v = U.field(lc, k)   -- U.field(nil, k) 返回 nil
        return v == true and "1" or (v == false and "0" or "?")
    end
    local parts = { "光照通道" .. b("bChannel0") .. b("bChannel1") .. b("bChannel2") }
    for _, k in ipairs(M.RENDER_KEYS) do parts[#parts + 1] = k .. "=" .. tostring(U.field(c, k)) end
    return table.concat(parts, " ")
end

function M.matchCharRender(comp, player, cfg)
    local pm = U.valid(player) and U.field(player, "Mesh") or nil
    U.log("渲染设置：主角 " .. M.renderInfo(pm) .. "；模型 " .. M.renderInfo(comp))
    if cfg.BuddyCopyCharRender ~= true or not U.valid(pm) then return false end
    local lc = U.field(pm, "LightingChannels")
    if lc ~= nil then
        U.ok(comp, "SetLightingChannels", U.field(lc, "bChannel0") == true, U.field(lc, "bChannel1") == true, U.field(lc, "bChannel2") == true)
    end
    local cd = U.field(pm, "bRenderCustomDepth")
    if cd ~= nil then U.ok(comp, "SetRenderCustomDepth", cd == true) end
    local sv = tonumber(U.field(pm, "CustomDepthStencilValue"))
    if sv then U.ok(comp, "SetCustomDepthStencilValue", sv) end
    U.log("渲染设置：照抄主角后，模型 " .. M.renderInfo(comp))
    return true
end

-- 名字里带 _<槽名> 的材质在第几个槽（分材质槽的包：MI_<名字>_Skin …），找不到返回 nil
-- 虚幻对象名：UE4SS 里 GetName 不是可调的函数（实机返回 nil），用 GetFName():ToString()，不行再用 GetFullName
function M.objName(o)
    if not U.valid(o) then return "" end
    local ok, s = pcall(function() return o:GetFName():ToString() end)
    if ok and type(s) == "string" and s ~= "" then return s end
    s = U.str(U.call(o, "GetFullName")) or U.str(U.call(o, "GetName")) or ""
    return (s:match("([^%.%s/]+)$")) or s
end

function M.slotIndex(comp, slot)
    local n = tonumber((U.call(comp, "GetNumMaterials"))) or 1
    local want = "_" .. slot:lower()
    local function hit(nm)
        nm = "_" .. (nm or ""):lower()
        return nm == want or nm:sub(-#want) == want or nm:find(want .. "_", 1, true) ~= nil
    end
    -- 实机：材质名一直读不出来（GetName 返回 nil），@槽名 全部找不到。
    -- 按材质名（MI_Velissea_Skin……）、父材质名、模型的材质槽名依次找
    for i = 0, n - 1 do
        local m = U.call(comp, "GetMaterial", i)
        if U.valid(m) then
            if hit(M.objName(m)) then return i end
            local par = U.field(m, "Parent")
            if U.valid(par) and hit(M.objName(par)) then return i end
        end
    end
    -- 槽名：UE4SS 返回 Lua 表，元素要先 :get() 再 :ToString()
    local okS, names = pcall(function() return comp:GetMaterialSlotNames() end)
    if okS and type(names) == "table" then
        for i = 1, #names do
            local ok, s = pcall(function()
                local e = names[i]
                if type(e) == "string" then return e end
                local v = e.get and e:get() or e
                return type(v) == "string" and v or v:ToString()
            end)
            if ok and hit(s) then return i - 1 end
        end
    end
    return nil
end

-- BuddyMatScalars / BuddyMatVectors：每项 "名字[@槽名]=值"，名字里的下划线当空格。
-- 写全局一份、图层 0 一份（游戏角色材质的参数在图层 0 上）
-- 设置页的亮度、对比度、饱和度滑条对受光材质（薇莉瑟）也起作用：乘到各槽 Albedo Controls 的 G、B、R 上（饱和度默认 0.7 = 不变）
function M.tuneAlbedo(vecs, cfg)
    if not vecs then return nil end
    local br, con = tonumber(cfg.BuddyBrightness) or 1, tonumber(cfg.BuddyContrast) or 1
    local sat = (tonumber(cfg.BuddySaturation) or 0.7) / 0.7
    if br == 1 and con == 1 and math.abs(sat - 1) < 0.001 then return vecs end
    return (vecs:gsub("(Albedo_Controls[^=;]*=)%s*([-%d%.]+)%s*,%s*([-%d%.]+)%s*,%s*([-%d%.]+)", function(k, r, g, b)
        return ("%s%.3f,%.3f,%.3f"):format(k, tonumber(r) * sat, tonumber(g) * br, tonumber(b) * con)
    end))
end

function M.applyMatParams(comp, scal, vecs)
    local bySlot = {}
    local function add(kind, item)
        local k, v = item:match("^%s*([^=]+)=%s*(.-)%s*$")
        if not k then return end
        local nm, slot = k:match("^(.-)@([%w_]+)%s*$")
        nm = (nm or k):gsub("_", " "):gsub("%s+$", "")
        local idx = 0
        if slot then
            idx = M.slotIndex(comp, slot)
            if not idx then U.log("材质参数：没有槽 " .. slot .. "，跳过 " .. item); return end
        end
        bySlot[idx] = bySlot[idx] or {}
        table.insert(bySlot[idx], { kind = kind, name = nm, val = v })
    end
    for item in (vecs or ""):gmatch("[^;]+") do add("vec", item) end
    for item in (scal or ""):gmatch("[^;]+") do add("scal", item) end
    for idx, items in pairs(bySlot) do
        local m0 = U.call(comp, "GetMaterial", idx)
        local mid = U.valid(m0) and U.call(comp, "CreateDynamicMaterialInstance", idx, m0, FName("None"))
        if not U.valid(mid) then
            U.log("材质参数：槽 " .. idx .. " 做不出动态材质实例")
        else
            for _, it in ipairs(items) do
                local layer = { Name = FName(it.name), Association = 0, Index = 0 }
                if it.kind == "vec" then
                    local a, b, c, d = it.val:match("^([-%d%.]+)%s*,%s*([-%d%.]+)%s*,%s*([-%d%.]+)%s*,?%s*([-%d%.]*)$")
                    if a then
                        local col = { R = tonumber(a), G = tonumber(b), B = tonumber(c), A = tonumber(d) or 0 }
                        local ok = U.ok(mid, "SetVectorParameterValue", FName(it.name), col)
                        U.ok(mid, "SetVectorParameterValueByInfo", layer, col)
                        U.log(("材质颜色参数：槽 %d %s 设成 %s（%s）"):format(idx, it.name, it.val, ok and "成功" or "失败"))
                    end
                elseif tonumber(it.val) then
                    local x = tonumber(it.val)
                    local ok = U.ok(mid, "SetScalarParameterValue", FName(it.name), x)
                    U.ok(mid, "SetScalarParameterValueByInfo", layer, x)
                    local back = U.call(mid, "K2_GetScalarParameterValue", FName(it.name))
                    U.log(("材质参数：槽 %d %s 设成 %s（%s），读回 %s"):format(idx, it.name, it.val, ok and "成功" or "失败", tostring(back)))
                end
            end
        end
    end
end

function M.build(body, cfg)
    cfg = M.lookCfg(cfg)
    local path, animPaths = M.expand(cfg)
    if not path then return nil, "没设 BuddyAsset" end
    local mesh = U.load(path)
    if not mesh then return nil, "加载不了 " .. path .. "（pak 放进 Paks\\~mods 了吗？名字要以 _P 结尾）" .. M.diagnose(path) end
    -- 动作方式（BuddyAnimMode）：
    --   bones（默认）：用可摆骨头的模型组件，Lua 每帧直接转骨头（和导入模型的部件动法一样）。
    --     实机：给骨骼模型放我们打包的动作资源，0.5 秒必崩（换压缩方式也一样），游戏定制引擎不认我们烹的动作数据。
    --   anim：放包里的动作资源（会崩，留作以后对照）
    local mode = cfg.BuddyAnimMode == "anim" and "anim" or "bones"
    local cls = mode == "bones" and "/Script/Engine.PoseableMeshComponent" or "/Script/Engine.SkeletalMeshComponent"
    local comp, err = body:_addComponent(cls)
    if not comp then return nil, "骨骼模型组件加不上：" .. tostring(err) end
    -- UE5.1 以后叫 SetSkeletalMeshAsset / SetSkinnedAssetAndUpdate，老的叫 SetSkeletalMesh
    if not U.ok(comp, "SetSkinnedAssetAndUpdate", mesh, true) and not U.ok(comp, "SetSkeletalMeshAsset", mesh)
        and not U.ok(comp, "SetSkeletalMesh", mesh, true) then
        U.ok(comp, "K2_DestroyComponent", comp)
        return nil, "设置骨骼模型失败"
    end
    U.ok(comp, "SetCollisionEnabled", 0)
    local staleNote = M.clearStale(comp, mesh)
    U.ok(comp, "SetCastShadow", cfg.BuddyCastShadow ~= false)
    pcall(M.matchCharRender, comp, body.player, cfg)
    local matNote = "包里自带材质"
    if (cfg.BuddyMatProbe or 0) > 0 then pcall(M.probeMaterial, comp) end
    -- 运行时改材质标量参数（只在生成模型时做一次，给槽 0 做一个动态材质实例）：
    --   BuddyMatScalars = "Roughness_Min=0.7;Roughness_Max=1"（下划线当空格）。实测：她被竹林染绿，试着提高粗糙度下限压环境反光
    --   BuddyMatFade = 数：旧的排查开关，等于 "Fade=数"（实测查过，对显示没影响）
    local scal = cfg.BuddyMatScalars
    if type(scal) ~= "string" or scal == "" then scal = nil end
    if tonumber(cfg.BuddyMatFade) then scal = (scal and scal .. ";" or "") .. "Fade=" .. tostring(cfg.BuddyMatFade) end
    -- 衣服贴图很白很亮、又灰灰脏脏的。颜色（Albedo Controls：R 饱和度、G 亮度、B 对比度）原来打包时写死，
    -- 现在也能在 settings.txt 里实时试：BuddyMatVectors = "Albedo_Controls=1.2,0.8,1.3,0"
    -- 分材质槽后：参数名后面加 @槽名 只改那个槽（比如 "Albedo_Controls@Skin=1.15,0.9,1,0"），不加是槽 0
    local vecs = cfg.BuddyMatVectors
    if type(vecs) ~= "string" or vecs == "" then vecs = nil end
    vecs = M.tuneAlbedo(vecs, cfg)
    if scal or vecs then pcall(M.applyMatParams, comp, scal, vecs) end
    -- BuddyMaterial：
    --   auto（默认）：模型槽上是包里带的材质实例（MI_<名字>，打包时用“替身母材质”接到游戏角色材质上、贴图烹好写死）就用它；
    --     不是的话（旧包）按 char 处理。实机：这样模型有颜色、受光照，和游戏角色一个质感。
    --   keep：不动模型槽上的材质；char：运行时借场景里角色身上的材质、换上我们的贴图（贴图参数要写到材质图层 0）；
    --   skin：不受光照的 Widget3DPassThrough（骨骼模型上不显示，留作对照）；也可以写包里某个材质的名字
    local want = cfg.BuddyMaterial
    if (want == nil or want == "" or want == "auto") and (cfg.HumanMaterial or "") ~= "" then
        -- 人形角色（有姿势表 pose_<名字>.lua）默认用 HumanMaterial（不受光版颜色对了；受光版留着切换用）
        local nm = path and (path:match("/SK_([%w_]+)%.") or path:match("/SK_([%w_]+)$"))
        local okp, lib = false, "模型路径里找不到 SK_<名字>"
        if nm then okp, lib = pcall(require, "pose_" .. nm:lower()) end
        local isHuman = okp and type(lib) == "table" and lib.poses ~= nil
        if isHuman then want = cfg.HumanMaterial end
        -- 实测：默认 HumanMaterial=unlit 没生效（还是写实材质），打一行日志查是哪一步没成立
        U.log(string.format("材质选择：BuddyMaterial=%s，HumanMaterial=%s，姿势表 pose_%s：%s → 用 %s",
            tostring(cfg.BuddyMaterial), tostring(cfg.HumanMaterial), tostring(nm and nm:lower()),
            isHuman and "有" or ("没有（" .. tostring(okp and "没有 poses" or lib) .. "）"), tostring(want)))
    else
        U.log(string.format("材质选择：BuddyMaterial=%s，HumanMaterial=%s", tostring(want), tostring(cfg.HumanMaterial)))
    end
    if want == nil or want == "" or want == "auto" then
        local m0 = U.call(comp, "GetMaterial", 0)
        local full = U.valid(m0) and (U.str(U.call(m0, "GetFullName")) or "") or ""
        want = (full:find("/ZeroPal/", 1, true) and full:find("MI_", 1, true)) and "keep" or "char"
    end
    if want == "unlit" then
        -- （对比 DigitalLife 卡通材质）：借来的写实角色材质被光照和色调映射压得发灰发绿。
        -- 改借游戏里不受光的特效母材质（默认 M_FX_ClipMaster_001，遮罩、MainTex 贴图），贴上包里的普通贴图 T_<名字>
        local parent = U.load(cfg.BuddyUnlitParent or
            "/PBZVFXPack/VFX/A_Materials/Template/Original/M_FX_ClipMaster_001.M_FX_ClipMaster_001")
        local dir = path:match("^(.*)/[^/]*$") or ""
        local pname = path:match("/SK_([%w_]+)%.") or path:match("/SK_([%w_]+)$") or ""
        -- 不受光版又黄又亮，要莫兰迪那种颜色。贴图可以从另一个包拿（BuddyUnlitTexture 写包名，比如 AureliaR52M），
        -- 那个包用 rig_humanoid.py --tex-vivid 0 --tex-morandi 打；写实版还用模型自己包里的贴图
        local ut = M.unlitTextureName(cfg)
        if type(ut) == "string" and ut ~= "" and ut ~= "auto" then
            if not ut:find("/", 1, true) then ut = ("/Game/ZeroPal/%s/T_%s.T_%s"):format(ut, ut, ut) end
        else
            ut = nil
        end
        local tex = (ut and U.load(ut)) or U.load(dir .. "/T_" .. pname .. ".T_" .. pname)
        if ut and tex then pname = ut:match("/T_([%w_]+)%.") or pname end
        if not parent then
            matNote = "不受光材质加载不了（BuddyUnlitParent）"
        elseif not tex then
            matNote = "不受光材质：包里找不到普通贴图 T_" .. pname
        else
            local n = tonumber((U.call(comp, "GetNumMaterials"))) or 1
            local okn = 0
            for i = 0, math.max(0, n - 1) do
                local mid = U.call(comp, "CreateDynamicMaterialInstance", i, parent, FName("None"))
                if U.valid(mid) then
                    okn = okn + 1
                    U.ok(mid, "SetTextureParameterValue", FName(cfg.BuddyUnlitTexParam or "MainTex"), tex)
                    -- 额外参数：BuddyUnlitScalars = "名=值;…"，BuddyUnlitVectors = "名=R,G,B,A;…"（特效材质的参数名本身带下划线，原样用）
                    for item in (cfg.BuddyUnlitScalars or ""):gmatch("[^;]+") do
                        local k, v = item:match("^%s*([^=]+)=%s*([-%d%.]+)%s*$")
                        if k then U.ok(mid, "SetScalarParameterValue", FName((k:gsub("%s+$", ""))), tonumber(v)) end
                    end
                    -- 亮度（不受光版有点太亮，和游戏光照不搭）。实测：Main_Color_0 的 RGB 调不暗，
                    -- A 通道是遮罩（必须 1）；唯一有效的是 Tex_Color_Pow（贴图颜色的幂，越大中间调越暗）。亮度 0.8 ≈ Pow 1.3
                    -- 设置页的“模型亮度”（BuddyBrightness，默认 1）乘上去
                    local ub = tonumber(cfg.BuddyBrightness) or 1
                    local br = (tonumber(cfg.BuddyUnlitBrightness) or 0.7) * ub
                    -- 设置页“对比度”（BuddyContrast，默认 1）也乘在这里：Pow 越大，对比和饱和越高、中间调越暗
                    U.ok(mid, "SetScalarParameterValue", FName("Tex_Color_Pow"), (1 + (1 - br) * 1.5 + math.max(0, 1 - ub)) * (tonumber(cfg.BuddyContrast) or 1))   -- 往暗拉时多加一点，不然亮色衣服看不出变化
                    for item in (cfg.BuddyUnlitVectors or ""):gmatch("[^;]+") do
                        local k, a, b, c_, d = item:match("^%s*([^=]+)=%s*([-%d%.]+)%s*,%s*([-%d%.]+)%s*,%s*([-%d%.]+)%s*,?%s*([-%d%.]*)%s*$")
                        if k then
                            U.ok(mid, "SetVectorParameterValue", FName((k:gsub("%s+$", ""))),
                                { R = tonumber(a), G = tonumber(b), B = tonumber(c_), A = tonumber(d) or 1 })
                        end
                    end
                end
            end
            matNote = ("不受光材质 %d 槽，贴图 T_%s"):format(okn, pname)
        end
        U.log("材质：" .. matNote)
    elseif want == "char" or want == "skin" then
        local nm = U.call(comp, "GetNumMaterials")
        local n = tonumber(nm) or 1
        local okn, bad, why = 0, 0, nil
        local HD = require("hdmesh")
        if want == "char" then HD.charList = nil end
        -- 告诉 charMaterial 包里贴图在哪（T_<名字>、T_<名字>_VT 和模型放在同一个文件夹）
        cfg._buddyDir = path:match("^(.*)/[^/]*$")
        cfg._buddyName = (path:match("/SK_([%w_]+)%.") or path:match("/SK_([%w_]+)$"))   -- 每次生成重新找一遍（玩家换装后材质会变）
        for i = 0, math.max(0, n - 1) do
            local mid, w
            if want == "char" then
                mid, w = HD.charMaterial(comp, i, body.player, body.skin, body.world, cfg)
            else
                mid, w = HD.skinMaterial(comp, i, body.skin, body.world, cfg)
            end
            if mid then okn = okn + 1; why = w else bad = bad + 1; why = w end
        end
        matNote = ("材质 %d 槽贴上 %s"):format(okn, tostring(why)) .. (bad > 0 and ("，%d 槽没贴上"):format(bad) or "")
    elseif want ~= "keep" then
        -- 写材质名字（比如 M_MyBuddy_UV）：从模型同一个文件夹加载，也可以写完整路径
        local mp = want
        if not mp:find("/", 1, true) then
            local dir = path:match("^(.*)/[^/]*$") or ""
            mp = dir .. "/" .. want .. "." .. want
        elseif not mp:find(".", 1, true) then
            mp = mp .. "." .. (mp:match("([^/]+)$") or "")
        end
        local m = U.load(mp)
        if m then
            local n = tonumber((U.call(comp, "GetNumMaterials"))) or 1
            for i = 0, math.max(0, n - 1) do U.ok(comp, "SetMaterial", i, m) end
            matNote = "材质换成 " .. want
        else
            matNote = "材质加载不了 " .. mp
        end
    end
    if want == "keep" or not (want == "char" or want == "skin" or want == "unlit") then
        -- 写出现在每个槽实际用的材质，确认用的是包里哪一个
        local used = {}
        local n = tonumber((U.call(comp, "GetNumMaterials"))) or 0
        for i = 0, math.min(n, 4) - 1 do
            local m = U.call(comp, "GetMaterial", i)
            local full = U.valid(m) and (U.str(U.call(m, "GetFullName")) or U.str(U.call(m, "GetName"))) or nil
            used[#used + 1] = full and (full:match("([^/%.:]+)$") or full) or (U.valid(m) and "?" or "空")
        end
        matNote = matNote .. "（槽：" .. table.concat(used, " ") .. "）"
    end
    if mode == "anim" then U.ok(comp, "SetAnimationMode", 1) end   -- 1 = 直接放动作资源（不用动画蓝图）
    local s = cfg.BuddyScale or 1
    local foot = cfg.BuddyFootOffset or 20
    -- 变大以后脚要往下放（实机：1.2 米时 BuddyFootOffset 60 合适）：比默认 37 厘米每高 1 厘米多放 0.5 厘米。
    -- 只对人形角色（姿势表）生效，别的模型照旧
    if cfg.BuddyAnimMode == "bones" then foot = foot + math.max(0, 43 * (cfg.Scale or 1) * s - (cfg.SizeBaseH or 37)) * (cfg.SizeFootK or 0.5) end
    local hy = math.rad(cfg.BuddyYaw or 0) / 2
    U.ok(comp, "K2_SetRelativeTransform", {
        Translation = { X = 0, Y = 0, Z = -foot },
        Rotation = { X = 0, Y = 0, Z = math.sin(hy), W = math.cos(hy) },
        Scale3D = { X = s, Y = s, Z = s },
    }, false, {}, true)
    local anims, names, missing = {}, {}, {}
    if mode == "bones" then animPaths = {} end   -- 不放动作资源，也就不用加载
    for k, p in pairs(animPaths) do
        local a = type(p) == "string" and p ~= "" and U.load(p) or nil
        if a then
            anims[k] = a
            names[#names + 1] = k
        else
            missing[#missing + 1] = k
        end
    end
    table.sort(names)
    table.sort(missing)
    -- 模型多大：看不见时先看是不是单位错了（Blender 导出米和厘米弄反，会小 100 倍或大 100 倍）
    local sizeNote = ""
    local okb, b = pcall(function()
        local bd = mesh:GetBounds()
        local e = bd.BoxExtent
        return ("%.1f×%.1f×%.1f"):format(e.X * 2, e.Y * 2, e.Z * 2)
    end)
    sizeNote = "；模型大小(厘米) " .. (okb and tostring(b) or "读不到")
    local note = matNote .. sizeNote .. "；动作 " .. (#names > 0 and table.concat(names, " ") or "无")
    if #missing > 0 then note = note .. "，加载不了的动作 " .. table.concat(missing, " ") end
    -- BuddyAnimate = false：只摆出模型、不放任何动作（排查崩溃用）
    local still = cfg.BuddyAnimate == false
    if still then note = note .. "；不放动作（BuddyAnimate=0）" end
    local buddy = { comp = comp, anims = anims, foot = foot, cur = nil, oneShotUntil = nil, still = still, mode = mode,
        scale = s, yawQ = { X = 0, Y = 0, Z = math.sin(hy), W = math.cos(hy) } }
    if mode == "bones" then
        -- 记下每根能动的骨头的初始朝向（组件空间），每帧在它上面叠加转角
        buddy.bones, buddy.roles = {}, {}
        local found = {}
        for _, role in ipairs(M.BONE_ROLES) do
            local idx = tonumber((U.call(comp, "GetBoneIndex", FName(role))))
            if idx and idx >= 0 then
                local rot = U.call(comp, "GetBoneRotationByName", FName(role), 1)   -- 1 = 组件空间
                if rot then
                    buddy.bones[role] = M.rotToQuat(rot)
                    buddy.roles[#buddy.roles + 1] = role
                    found[#found + 1] = role
                end
            end
        end
        note = note .. "；转骨头动（" .. (#found > 0 and table.concat(found, " ") or "没找到能动的骨头") .. "）"
        local P, pn = M.loadPoses(comp, path)
        if P then
            buddy.poses = P
            note = note .. "；关键姿势 " .. pn
        end
        buddy.eyes = M.findEyes(comp)
        if buddy.eyes then note = note .. "；会眨眼" end
        buddy.rotor = M.findRotor(comp)
        if buddy.rotor then note = note .. "；头顶螺旋桨" end
        buddy.doze = M.findDozeFx(comp)
        if buddy.doze then note = note .. "；打瞌睡有鼻涕泡和 Zzz" end
    end
    if staleNote then note = note .. "；" .. staleNote end
    return buddy, note
end

-- 实机：重建后改材质、换贴图、改颜色，画面都不变，像是屏幕上画的不是我们正在改的那个组件。
-- 生成时把场景里别的、用着同一个模型的骨骼组件找出来（旧的没销毁干净的精灵），藏起来再销毁，并写进日志。
function M.clearStale(comp, mesh)
    if type(FindAllOf) ~= "function" then return nil end
    local me, meshA = U.addr(comp), U.addr(mesh)
    local n, total, owners = 0, 0, {}
    for _, cls in ipairs({ "PoseableMeshComponent", "SkeletalMeshComponent" }) do
        local ok, all = pcall(FindAllOf, cls)
        if ok and type(all) == "table" then
            for _, c in ipairs(all) do
                if U.valid(c) and U.addr(c) ~= me then
                    local m = U.call(c, "GetSkinnedAsset") or U.field(c, "SkeletalMesh") or U.field(c, "SkinnedAsset")
                    if U.valid(m) and meshA and U.addr(m) == meshA then
                        total = total + 1
                        local owner = U.call(c, "GetOwner")
                        local on = U.valid(owner) and (U.str(U.call(owner, "GetName")) or "?") or "无"
                        owners[#owners + 1] = cls .. "@" .. on
                        U.ok(c, "SetVisibility", false, true)
                        U.ok(c, "SetHiddenInGame", true, true)
                        if U.ok(c, "K2_DestroyComponent", c) then n = n + 1 end
                    end
                end
            end
        end
    end
    if total == 0 then return "场景里没有别的同模型组件" end
    return ("场景里另有 %d 个同模型组件（%s），已藏起、销毁 %d 个"):format(total, table.concat(owners, " "), n)
end

M.BONE_ROLES = { "head", "arm_l", "arm_r", "wing_l", "wing_r", "leg_l", "leg_r", "tail", "skirt", "ear_l", "ear_r", "hair" }

-- 虚幻的 FRotator（度）↔ 四元数，公式和引擎 FRotator::Quaternion / FQuat::Rotator 一致
function M.rotToQuat(r)
    local d = math.pi / 360
    local sp, cp = math.sin((r.Pitch or 0) * d), math.cos((r.Pitch or 0) * d)
    local sy, cy = math.sin((r.Yaw or 0) * d), math.cos((r.Yaw or 0) * d)
    local sr, cr = math.sin((r.Roll or 0) * d), math.cos((r.Roll or 0) * d)
    return {
        X = cr * sp * sy - sr * cp * cy,
        Y = -cr * sp * cy - sr * cp * sy,
        Z = cr * cp * sy - sr * sp * cy,
        W = cr * cp * cy + sr * sp * sy,
    }
end

function M.quatToRot(q)
    local X, Y, Z, W = q.X, q.Y, q.Z, q.W
    local test = Z * X - W * Y
    local yawY, yawX = 2 * (W * Z + X * Y), 1 - 2 * (Y * Y + Z * Z)
    local deg = 180 / math.pi
    local yaw = math.atan(yawY, yawX) * deg
    local function norm(a) a = a % 360; if a > 180 then a = a - 360 end; return a end
    if test < -0.4999995 then
        return { Pitch = -90, Yaw = yaw, Roll = norm(-yaw - 2 * math.atan(X, W) * deg) }
    elseif test > 0.4999995 then
        return { Pitch = 90, Yaw = yaw, Roll = norm(yaw - 2 * math.atan(X, W) * deg) }
    end
    return { Pitch = math.asin(2 * test) * deg, Yaw = yaw,
        Roll = math.atan(-2 * (W * X + Y * Z), 1 - 2 * (X * X + Y * Y)) * deg }
end

-- 软上下限（卡顿检查）：math.min / math.max 在顶到限时，转动速度会一下变成 0（或从 0 一下变快），
-- 看着是“顿一下”。这两个在离限 k 以内用一段弧线圆过去，速度连续。k 越大圆得越早
function M.smin(a, b, k)
    local h = math.max(k - math.abs(a - b), 0) / k
    return math.min(a, b) - h * h * k / 4
end
function M.smax(a, b, k)
    local h = math.max(k - math.abs(a - b), 0) / k
    return math.max(a, b) + h * h * k / 4
end
-- 不小于 0 的软版本：x ≤ 0 时正好是 0，x ≥ k 时正好是 x，中间一段三次曲线接上（静止时不会多出一点点）
function M.sramp(x, k)
    if x <= 0 then return 0 elseif x >= k then return x end
    return x * x * (2 * k - x) / (k * k)
end
function M.sclamp(x, lo, hi, k)
    return M.smax(M.smin(x, hi, k), lo, k)
end

function M.qmul(a, b)
    return {
        W = a.W * b.W - a.X * b.X - a.Y * b.Y - a.Z * b.Z,
        X = a.W * b.X + a.X * b.W + a.Y * b.Z - a.Z * b.Y,
        Y = a.W * b.Y - a.X * b.Z + a.Y * b.W + a.Z * b.X,
        Z = a.W * b.Z + a.X * b.Y - a.Y * b.X + a.Z * b.W,
    }
end

-- 转骨头的模式：每帧整体一次（呼吸、浮动、摇摆、小动作的整体部分）+ 骨头轮流转（每帧最多一半）。
-- m：{ body = Body.hdMotion 的结果, part = function(role) -> 转角, frame = 帧号 }
function M.pose(buddy, m)
    if not buddy or buddy.still or not U.valid(buddy.comp) then return end
    local h = m.body
    if h then
        local s = buddy.scale or 1
        U.ok(buddy.comp, "K2_SetRelativeTransform", {
            Translation = { X = 0, Y = 0, Z = -(buddy.foot or 0) + (h.Translation.Z or 0) },
            Rotation = M.qmul(buddy.yawQ, h.Rotation),
            Scale3D = { X = s * h.Scale3D.X, Y = s * h.Scale3D.Y, Z = s * h.Scale3D.Z },
        }, false, {}, true)
    end
    local P = buddy.poses
    -- 人形角色的“注意力”：头时不时快速转向一个新的地方、停一会儿（见 M.attention）。先算，眨眼要用
    local att
    if P and buddy.bones and buddy.bones.head and (m.attention or 1) > 0 then
        buddy.attn = buddy.attn or {}
        att = M.attention(buddy.attn, m)
        m.attnShiftAt = buddy.attn.bigAt
    end
    M.blinkStep(buddy, m)
    M.rotorStep(buddy, m)
    M.dozeStep(buddy, m)
    local done = M.poseStep(buddy, P, m)
    if m.poseDebug and P then M.poseDebug(buddy, P, m) end
    if m.flowDebug and P and P.flowOf and (P.flowOf["twintail3.L"] or P.flowOf["twintail3.R"]) then M.flowDebug(buddy, P, m, done) end
    local flowing = M.flowStep(buddy, P, m, done) > 0 or (P and P.flow and #P.flow > 0 and (m.flowPerFrame or 14) > 0)
    if P then M.breathStep(buddy, P, m, done) end
    local roles = buddy.roles or {}
    local n = #roles
    for i, role in ipairs(roles) do
        -- 有飘荡骨头时双马尾、裙摆的总根不再设（它们不动了，省下的调用给飘荡）
        local skip = flowing and (role == "hair" or role == "skirt")
        -- 头每帧都设（转头看人、扫视动得快，隔帧设会一卡一卡；刘海、嘴、马尾惯性也都跟着头）；其余隔帧轮流
        local every = n <= 2 or (P and role == "head")
        if not skip and not done[role] and (every or ((m.frame or 0) % 2) == (i % 2)) then
            local d = M.poseSway(P, role, m.part(role))
            if att and role == "head" then
                d = { Pitch = (d.Pitch or 0) + att.Pitch, Yaw = (d.Yaw or 0) + att.Yaw, Roll = (d.Roll or 0) + att.Roll }
            end
            if role == "head" and m.nod then
                -- 点一下头（情绪）：sin² 曲线，起止速度都是 0
                local s = math.sin(math.pi * math.max(0, math.min(1, m.nod)))
                d = { Pitch = (d.Pitch or 0) - (m.nodDeg or 5) * s * s, Yaw = d.Yaw or 0, Roll = d.Roll or 0 }
            end
            local base = buddy.bones[role]
            if P and P.cur[role] then base = M.qmul(P.cur[role], base) end
            local q = M.qmul(M.rotToQuat(d), base)
            U.ok(buddy.comp, "SetBoneRotationByName", FName(role), M.quatToRot(q), 1)
            if role == "head" then buddy.headQ = q; buddy.headD = M.rotToQuat(d) end
        end
    end
    if P then
        M.headScaleStep(buddy, P, m)
        M.gazeStep(buddy, P, m)
    end
end

-- 头整体缩放（头大了约 5%）。缩 head 骨头：脸、眼睛、刘海、发根、双马尾都挂在头上，一起缩，发根不会错位；
-- 脖子和头之间本来就是渐变权重，接缝平滑过渡。比例 = 姿势表的 headScale（这个模型的）× HumanHeadScale（设置里再调）。
-- 只在比例变了的那一帧设（平时 0 次引擎调用）。眨眼按眼睛骨头原来的缩放压扁，原来的缩放跟着一起乘
function M.headScaleStep(buddy, P, m)
    if not buddy.bones or not buddy.bones.head then return end
    local k = (P.lib and tonumber(P.lib.headScale) or 1) * (m.headScale or 1)
    k = math.max(0.5, math.min(1.5, k))
    local now = buddy.headScaleNow or 1
    if math.abs(k - now) < 1e-4 then return end
    if not buddy.headScaleRest then
        local sc = U.call(buddy.comp, "GetBoneScaleByName", FName("head"), 1)
        local x, y, z = sc and tonumber(sc.X), sc and tonumber(sc.Y), sc and tonumber(sc.Z)
        if not (x and y and z and x > 0 and y > 0 and z > 0) then
            buddy.headScaleNow = k   -- 读不到就不缩（不反复试）
            U.log("头整体缩放：读不到头骨原来的缩放，不缩")
            return
        end
        buddy.headScaleRest = { X = x, Y = y, Z = z }
    end
    local r = buddy.headScaleRest
    U.ok(buddy.comp, "SetBoneScaleByName", FName("head"), { X = r.X * k, Y = r.Y * k, Z = r.Z * k }, 1)
    local E = buddy.eyes
    if E and E.rest then
        for i, er in ipairs(E.rest) do
            E.rest[i] = { X = er.X * k / now, Y = er.Y * k / now, Z = er.Z * k / now }
        end
        E.level = -1   -- 下一帧按新的缩放重设一次眼睛
    end
    buddy.headScaleNow = k
    U.log(string.format("头整体缩放 %.3f", k))
end


-- 刘海、鬓发（头发非常僵硬，刘海、鬓发一动不动）：绑骨时给每片加了一根挂在头上的短骨头（bang1…）。
-- 不多占引擎调用：从头发飘荡的名额里按根数比例分一部分给它（快飞迎风时名额全给双马尾）。
-- 刘海飘得很卡。原来隔帧才让一根，9 根轮一遍要 18 帧（每根每秒只动约 5 次）；按比例分后和双马尾一样勤。只能按组件空间设，所以先算头现在比静止时转了多少（记下的最后一次设头的角度，
-- 不多调引擎），再叠这片自己的小摆动：平时发梢只往前、往外轻轻飘（不往脸上贴），快飞时被风吹得多一点。
-- 虚幻组件空间里 +X 朝前、Y 是左右（导出时转了 90°，见 rig_humanoid.export_pose_lib）
function M.bangDelta(buddy, P)
    local hr = P.rest.head or (buddy.bones and buddy.bones.head)
    if not hr then return nil end
    local hq = buddy.headQ or hr
    return M.qmul(hq, { X = -hr.X, Y = -hr.Y, Z = -hr.Z, W = hr.W })
end

-- 一片刘海现在想要的朝向（组件空间）。delta：头比静止时转了多少（bangDelta）
function M.bangTarget(P, m, b, delta)
    local H = P.hair or {}
    local lift = M.sramp(H.lift or 0, 0.1)
    local amp, sign = m.bangAmp or 1, m.bangSign or 1
    local t = m.t or 0
    -- 往前飘（绕左右轴）：0～3°慢慢起伏，各片错开；风大时再往前 8°
    local fwd = math.rad(1.5 + 1.5 * math.sin(t * 2 * math.pi * 0.35 + b.i * 1.3) + 8 * lift) * amp
    local side = math.rad(1.0) * amp * math.sin(t * 2 * math.pi * 0.27 + b.i * 2.1)
    local qa = { X = 0, Y = -sign * math.sin(fwd / 2), Z = 0, W = math.cos(fwd / 2) }
    local qb = { X = math.sin(side / 2), Y = 0, Z = 0, W = math.cos(side / 2) }
    return M.qmul(delta, M.qmul(M.qmul(qa, qb), b.rest))
end

-- 轮流设 k 片刘海（单独调用时用；平时由 flowStep 按“偏了多少”统一挑）
function M.bangStep(buddy, P, m, k)
    local B = P and P.bangs
    if not B or #B == 0 or m.bangs == false then return 0 end
    local delta = M.bangDelta(buddy, P)
    if not delta then return 0 end
    local n = 0
    for _ = 1, math.min(k or 1, #B) do
        P.bangAt = (P.bangAt or 0) % #B + 1
        local b = B[P.bangAt]
        U.ok(buddy.comp, "SetBoneRotationByName", b.fn, M.quatToRot(M.bangTarget(P, m, b, delta)), 1)
        n = n + 1
    end
    return n
end

-- 说话张嘴（嘴有点小，说话时会张嘴吗）。模型 v3.7 起嘴里藏着一片口腔，两根骨头 mouth_lo / mouth_up
-- 挂在头上，转到姿势表给的“全开”角度时口腔往前盖住唇线、上下展开。没有真的语音音量，按说话标记做一开一合：
-- 每秒约 4 个音节，开口在三到十成之间变，音节之间偶尔合上。不说话就合上
function M.mouthLevel(m)
    if not m.talking or m.mouth == false then return 0 end
    local t = m.t or 0
    local s = 0.5 + 0.5 * math.sin(t * 2 * math.pi * 4.1 + 1.6 * math.sin(t * 2 * math.pi * 0.83))
    if s < 0.2 then return 0 end
    local env = 0.75 + 0.25 * math.sin(t * 2 * math.pi * 0.31 + 0.7)
    -- 开口至少三成半：再小口腔还没完全盖住唇线，会看到一条线横在嘴里（开合之间由 mouthNeed 平滑过渡，不会一下跳过去）
    return math.max(0.35, math.min(1, (0.3 + 0.7 * s) * env)) * math.max(0, m.mouthAmp or 1)
end

-- 这一帧要设几根张嘴骨头。嘴一卡一卡的。原来最多每秒 30 次、开口直接跳到目标（开合一次跳三成），
-- 合上和张开之间也是一下跳过去。现在开口先平滑地追目标（弹簧，约 0.05 秒追上一半），每帧都可以设（每秒最多 100 次），变化 2% 以上就设
function M.mouthNeed(P, m)
    local Mo = P and P.mouth
    if not Mo or #Mo == 0 then return 0 end
    if P.mouthQ and #P.mouthQ > 0 then return #P.mouthQ end
    local now = m.t or 0
    local last = P.mouthT or now
    P.mouthT = now
    local goal = M.mouthLevel(m)
    local dt = math.max(0, math.min(0.1, now - last))
    -- 卡顿检查：一阶平滑在音节开头速度是一下跳上去的（嘴角“咔”一下），改成临界阻尼弹簧，速度也是连续的
    local cur = math.max(0, M.spring(P, "mouthCur", goal, dt, m.mouthHz or 5, 1))
    if goal == 0 and cur < 0.004 then cur, P.mouthCur, P.mouthCurv = 0, 0, 0 end
    local shown = P.mouthLv or 0
    if math.abs(cur - shown) < 0.02 and not (cur == 0 and shown ~= 0) then return 0 end
    if cur ~= 0 and now - (P.mouthAt or -1) < 1 / 100 then return 0 end
    P.mouthAt, P.mouthLv, P.mouthQ = now, cur, {}
    for i = 1, #Mo do P.mouthQ[i] = Mo[i] end
    return #Mo
end

function M.mouthStep(buddy, P, m, k)
    local Q = P.mouthQ
    if not Q or #Q == 0 or k <= 0 then return 0 end
    local hr = P.rest.head or (buddy.bones and buddy.bones.head)
    if not hr then P.mouthQ = nil return 0 end
    local delta = M.qmul(buddy.headQ or hr, { X = -hr.X, Y = -hr.Y, Z = -hr.Z, W = hr.W })
    local n = 0
    while n < k and #Q > 0 do
        local b = table.remove(Q, 1)
        local q = M.qmul(delta, M.qmul(M.slerp(M.ID, b.open, P.mouthLv or 0), b.rest))
        U.ok(buddy.comp, "SetBoneRotationByName", b.fn, M.quatToRot(q), 1)
        n = n + 1
    end
    return n
end

-- 材质排查（BuddyMatProbe=1，默认关）：玩家说她的衣服像半透明、背景从身后透过来。
-- 生成模型时把槽 0 材质的父链、混合模式、着色模型、所有标量/向量/贴图参数写进日志，只读，只在生成时做一次
function M.probeMaterial(comp)
    local function nm(o) return U.valid(o) and (U.str(U.call(o, "GetFullName")) or "?") or "无" end
    local function fstr(f)
        local ok, v = pcall(function() return f:ToString() end)
        return ok and v or tostring(f)
    end
    local function prop(o, k)
        local ok, v = pcall(function() return o[k] end)
        if not ok or v == nil then return "?" end
        if type(v) == "userdata" then
            local ok2, n = pcall(function() return v:ToString() end)
            if ok2 then return n end
        end
        return tostring(v)
    end
    -- 原来只查 0 号槽（皮肤）。要知道头发槽能不能镂空（透明切出发丝），每个槽都查一遍
    local ns = tonumber((U.call(comp, "GetNumMaterials"))) or 1
    for slot = 0, math.max(0, ns - 1) do
    local m = U.call(comp, "GetMaterial", slot)
    local depth = 0
    while U.valid(m) and depth < 8 do
        local lines = { "材质排查 槽" .. slot .. " 第" .. depth .. "层 " .. nm(m) }
        for _, k in ipairs({ "BlendMode", "ShadingModel", "TwoSided", "bUsedWithSkeletalMesh", "DitheredLODTransition",
                             "bScreenSpaceReflections", "OpacityMaskClipValue" }) do
            lines[#lines + 1] = k .. "=" .. prop(m, k)
        end
        for _, arr in ipairs({ "ScalarParameterValues", "VectorParameterValues", "TextureParameterValues" }) do
            pcall(function()
                local a = m[arr]
                if not a then return end
                a:ForEach(function(_, e)
                    local v = e:get()
                    local n = fstr(v.ParameterInfo.Name)
                    local val
                    if arr == "ScalarParameterValues" then val = string.format("%.3f", v.ParameterValue)
                    elseif arr == "VectorParameterValues" then
                        local c = v.ParameterValue
                        val = string.format("(%.2f,%.2f,%.2f,%.2f)", c.R, c.G, c.B, c.A)
                    else val = nm(v.ParameterValue) end
                    lines[#lines + 1] = arr:sub(1, 1) .. ":" .. n .. "=" .. val
                end)
            end)
        end
        U.log(table.concat(lines, "；"))
        local ok, par = pcall(function() return m.Parent end)
        if not ok or not U.valid(par) then break end
        m, depth = par, depth + 1
    end
    end
end

-- ---------------- 关键姿势（奥瑞莉）
-- 游戏放打包动作必崩（小动物模型、奥瑞莉都试过），所以人形角色在 Blender 里先把动作挑几帧做成“关键姿势表”
-- （tools/ue_buddy/rig_humanoid.py 生成 Scripts/pose_<名字>.lua：每根骨头相对静止姿势的转角），
-- 这里按状态挑一个姿势，在 PoseBlend 秒里从当前姿势平滑转过去：
--   停着悬停 hover、快飞 flyfast、说话 talk、落地站着/走 stand、小动作 wave stretch scratch doze；正常跟飞就是静止姿势（飞行姿势）。
-- 引擎调用：只在切换的那一秒里、每帧轮流设表里三分之一的骨头（约 17 根，按父在前的顺序）；切换完就不再调用，
-- 平时还是原来的“几根骨头轮流轻摆”。
M.ID = { X = 0, Y = 0, Z = 0, W = 1 }

-- 注意力（她在写实的游戏里像洋娃娃，有点恐怖谷）。真人的头从不按正弦慢慢摇：
-- 是“看着一个地方停一会儿 → 很快地转向下一个地方 → 再停”。这里每隔 1.5～4 秒（说话时更勤）换一个注视点：
-- 头偏几度（左右 ±HumanAttnYaw、上下、歪头一点），0.2～0.4 秒转过去（五次平滑曲线，起止速度和加速度都是 0，不会顿），然后停住。
-- 约 2 成的时候是“往旁边看一眼”（偏 10～16°），停一会儿再转回来；大幅转移视线时顺势眨一下眼。
-- 不多调引擎：叠在每帧本来就要设的头上。HumanAttention 是总倍数（0 = 关）
local function smoother(x)
    if x <= 0 then return 0 elseif x >= 1 then return 1 end
    return x * x * x * (x * (x * 6 - 15) + 10)
end

function M.attentionNow(A, now)
    local u = smoother((now - A.t0) / A.dur)
    local f, t = A.from, A.to
    return f[1] + (t[1] - f[1]) * u, f[2] + (t[2] - f[2]) * u, f[3] + (t[3] - f[3]) * u
end

function M.attention(A, m)
    local k = m.attention or 1
    local now = m.t or 0
    local rnd = m.rand or math.random
    if not A.t0 or now < A.t0 - 1 then
        A.from, A.to, A.t0, A.dur, A.next = { 0, 0, 0 }, { 0, 0, 0 }, now, 0.01, now + 1 + rnd() * 2
    end
    if now >= A.next then
        local cp, cy, cr = M.attentionNow(A, now)
        A.from = { cp, cy, cr }
        local Y, Pp, R = m.attnYaw or 6, m.attnPitch or 3, m.attnRoll or 2.5
        local hold
        if A.away then
            -- 看完旁边，转回来
            A.to = { (rnd() * 2 - 1) * Pp * 0.5, (rnd() * 2 - 1) * Y * 0.4, (rnd() * 2 - 1) * R * 0.5 }
            A.away = false
            hold = 1.2 + rnd() * 1.8
        elseif rnd() < (m.attnAwayChance or 0.2) then
            local side = rnd() < 0.5 and -1 or 1
            A.to = { -1 + rnd() * 4, side * (10 + rnd() * 6), side * (1 + rnd() * 2) }
            A.away = true
            hold = 0.6 + rnd() * 0.7
        else
            A.to = { (rnd() * 2 - 1) * Pp, (rnd() * 2 - 1) * Y, (rnd() * 2 - 1) * R }
            hold = m.talking and (0.8 + rnd() * 1.4) or (1.5 + rnd() * 2.5)
        end
        local dist = math.sqrt((A.to[1] - cp) ^ 2 + (A.to[2] - cy) ^ 2 + (A.to[3] - cr) ^ 2)
        A.t0, A.dur = now, 0.2 + 0.1 * rnd() + 0.008 * dist
        A.next = now + A.dur + hold
        if dist > 6 then A.bigAt = now end
    end
    local p, y, r = M.attentionNow(A, now)
    return { Pitch = p * k, Yaw = y * k, Roll = r * k }
end

-- 视线（v4.0 B2 起虹膜是单独一层，可以转着看东西）。纯 Lua 算角度，只在变了的时候设两根虹膜骨头：
--   1. 跟着“注意力”：头要转向一个新地方时，眼睛先到（约 0.06～0.15 秒，眼跳，五次曲线，过卡顿检查），头后到（0.2～0.4 秒）；
--      头转过去的过程中眼睛慢慢回正（眼睛相对头的偏转 = 要看的方向 - 头现在的方向）
--   2. 头停着的时候，眼睛隔 0.6～1.6 秒自己小小地挪一下（左右 2°、上下 1° 以内），真人看东西眼睛不会一直定住
--   左右、上下最多转多少按姿势表 iris（绑骨时量过不穿出眼白），软夹住不硬停。眨眼、打瞌睡闭眼时不动虹膜
-- 每次眼跳两只眼各设几帧（约 16 次引擎调用），平时 0 次；平均每帧不到 1 次
local function saccade(S, now, to, dist)
    local u = S.t0 and smoother((now - S.t0) / S.dur) or 1
    local cy, cp = S.from and (S.from[1] + (S.to[1] - S.from[1]) * u) or 0, S.from and (S.from[2] + (S.to[2] - S.from[2]) * u) or 0
    S.from, S.to, S.t0 = { cy, cp }, to, now
    S.dur = 0.06 + 0.0045 * (dist or math.sqrt((to[1] - cy) ^ 2 + (to[2] - cp) ^ 2))
end
local function saccadeNow(S, now)
    if not S.t0 then return 0, 0 end
    local u = smoother((now - S.t0) / S.dur)
    return S.from[1] + (S.to[1] - S.from[1]) * u, S.from[2] + (S.to[2] - S.from[2]) * u
end

function M.gazeOffset(buddy, P, m)
    local now = m.t or 0
    local G = P.gaze or {}
    P.gaze = G
    local rnd = m.rand or math.random
    local k = m.attention or 1
    local A = buddy.attn
    local hy, hp = 0, 0
    -- 1. 注意力换地方：眼睛跳到新地方（头的目标）
    if A and A.t0 and k > 0 then
        if G.attnT0 ~= A.t0 then
            G.attnT0 = A.t0
            G.big = G.big or {}
            saccade(G.big, now, { A.to[2] * k, A.to[1] * k })
            G.microNext = now + 0.6 + rnd()
        end
        local p, y = M.attentionNow(A, now)
        hy, hp = y * k, p * k
    end
    local by, bp = 0, 0
    if G.big then by, bp = saccadeNow(G.big, now) else by, bp = hy, hp end
    -- 2. 头停着时眼睛自己小小地挪
    G.micro = G.micro or {}
    if not G.microNext then G.microNext = now + 0.6 + rnd() end
    if now >= G.microNext then
        local cy, cp = saccadeNow(G.micro, now)
        local to = { (rnd() * 2 - 1) * (m.gazeMicroYaw or 2), (rnd() * 2 - 1) * (m.gazeMicroPitch or 1) }
        if rnd() < 0.35 then to = { 0, 0 } end   -- 常常回到正中
        saccade(G.micro, now, to)
        G.microNext = now + 0.6 + rnd()
    end
    local my, mp = saccadeNow(G.micro, now)
    return by - hy + my, bp - hp + mp
end

function M.gazeStep(buddy, P, m)
    local I = P.iris
    if not I or #I == 0 or (m.gaze or 1) <= 0 then return 0 end
    local E = buddy.eyes
    if m.eyesClosed or (E and E.level ~= 1) then return 0 end
    local ey, ep = M.gazeOffset(buddy, P, m)
    local lim = type(P.lib and P.lib.iris) == "table" and P.lib.iris or {}
    local ym = math.min(tonumber(lim.left) or 15, tonumber(lim.right) or 15)   -- 虚幻里 Yaw 正负对应她的哪边没量过，按两边小的那个夹
    local up, dn = tonumber(lim.up) or 8, tonumber(lim.down) or 6           -- Pitch 正 = 往上（点头是负）
    ey = M.sclamp(ey * (m.gaze or 1), -ym, ym, 3)
    ep = M.sclamp(ep * (m.gaze or 1), -dn, up, 2)
    local G = P.gaze
    if G.setY and math.abs(ey - G.setY) < 0.15 and math.abs(ep - G.setP) < 0.15 then return 0 end
    local delta = M.bangDelta(buddy, P)
    if not delta then return 0 end
    local r = M.rotToQuat({ Pitch = ep, Yaw = ey, Roll = 0 })
    for _, b in ipairs(I) do
        U.ok(buddy.comp, "SetBoneRotationByName", b.fn, M.quatToRot(M.qmul(delta, M.qmul(r, b.rest))), 1)
    end
    G.setY, G.setP = ey, ep
    return #I
end

-- 呼吸：原来人形角色也是整个模型 ±3% 一胀一缩（给小动物模型做的），像充气娃娃。
-- 改成胸口一起一伏：胸骨轻轻后仰 ±HumanBreathDeg（默认 1°），约 4 秒一次、快慢略有变化，说话时快一点。
-- 每帧 1 次引擎调用（胸骨）。换姿势那几帧胸骨由姿势表设，这里让开
function M.breathStep(buddy, P, m, done)
    local amp = m.breathDeg or 1
    if amp <= 0 or not P.rest or not P.rest.chest or done.chest then return 0 end
    local dt = math.min(0.1, m.dt or 1 / 60)
    local t = m.t or 0
    local hz = (m.talking and 0.32 or 0.25) * (1 + 0.12 * math.sin(t * 0.37))
    P.breathPh = ((P.breathPh or 0) + dt * 2 * math.pi * hz) % (2 * math.pi)
    -- 吸气稍快、呼气稍慢（正弦再加一点二次谐波）
    local b = math.sin(P.breathPh) + 0.25 * math.sin(2 * P.breathPh - 0.6)
    local q = M.qmul(M.rotToQuat({ Pitch = amp * b, Yaw = 0, Roll = 0 }), M.qmul(P.cur.chest or M.ID, P.rest.chest))
    U.ok(buddy.comp, "SetBoneRotationByName", P.fname.chest or FName("chest"), M.quatToRot(q), 1)
    return 1
end

-- 眨眼（不会眨眼，有点愣）：模型里每只眼睛有一根骨头 eye.L / eye.R（rig_humanoid.py 加的，管眼珠、上睫毛、
-- 眼角线），骨头朝上。眨眼 = 沿骨头那根轴把眼睛压扁，睫毛合到眼睛下沿成一条线（Blender 里看过）。
-- 一次眨眼：半闭 → 闭 → 半闭 → 睁，只在变化的那一帧设（每步两只眼 2 次引擎调用，几秒一次）
-- 不受光版用哪张贴图（包名）。设置页“饱和度”（BuddySaturation）：材质没有饱和度参数，打包时按几档饱和度各烘一张贴图
-- （BuddyUnlitSatSet = 包名前缀，BuddyUnlitSatLevels = "70,80,90,100"，包名 = 前缀 .. 档位），滑块取最近的一档；没配就用 BuddyUnlitTexture
function M.unlitTextureName(cfg)
    local set, sat = cfg.BuddyUnlitSatSet, tonumber(cfg.BuddySaturation)
    if type(set) == "string" and set ~= "" and sat then
        local best, bd
        for lv in tostring(cfg.BuddyUnlitSatLevels or ""):gmatch("%d+") do
            local d = math.abs(tonumber(lv) / 100 - sat)
            if not bd or d < bd then best, bd = lv, d end
        end
        if best then return set .. best end
    end
    return cfg.BuddyUnlitTexture
end

function M.findEyes(comp)
    local eyes = {}
    for _, side in ipairs({ "L", "R" }) do
        for _, nm in ipairs({ "eye." .. side, "eye_" .. side }) do
            local idx = tonumber((U.call(comp, "GetBoneIndex", FName(nm))))
            if idx and idx >= 0 then eyes[#eyes + 1] = FName(nm); break end
        end
    end
    if #eyes == 0 then return nil end
    -- 实测：骨头在组件空间的缩放不是 1（导入时整体放大了，约 26.9），直接设 1 眼睛就缩没了。先读出原来的缩放，压扁时乘上去
    local rest = {}
    for i, nm in ipairs(eyes) do
        local sc = U.call(comp, "GetBoneScaleByName", nm, 1)
        local x, y, z = sc and tonumber(sc.X), sc and tonumber(sc.Y), sc and tonumber(sc.Z)
        rest[i] = (x and y and z and x > 0 and y > 0 and z > 0) and { X = x, Y = y, Z = z } or nil
    end
    if not rest[1] then U.log("眨眼：读不到眼睛骨头原来的缩放，不眨"); return nil end
    U.log(string.format("眨眼：眼睛骨头原来的缩放 %.2f %.2f %.2f", rest[1].X, rest[1].Y, rest[1].Z))
    return { names = eyes, rest = rest, level = 1, next = nil }
end

-- 这一刻眼睛睁开多少（1 = 睁，0 = 闭），纯 Lua
function M.blinkLevel(E, now, m)
    if m.eyesClosed then return 0 end
    local every = math.max(0.5, m.blinkEvery or 4)
    -- 说话时眨得勤一点。人说话时比安静时眨得多（约多一半），而且常在开口、转头看人的时候眨一下
    -- 实测：说话标记会抖（约 1.4 秒一跳），每跳一次都“开口眨一下”，结果一直眨。
    -- 说话要稳 0.5 秒才算开口；开口、转头这种顺势眨一下，5 秒内最多一次
    local talking = m.talking and true or false
    if talking ~= E.talkRaw then E.talkRaw, E.talkSince = talking, now end
    local talkOn = talking and (now - (E.talkSince or now)) >= 0.5
    if talkOn then every = every * (m.blinkTalkMul or 0.6) end
    local function nudge(delay)
        if E.next and E.next - now > 0.3 and now - (E.nudged or -99) >= (m.blinkNudgeGap or 5) then
            E.next, E.nudged = now + delay, now
        end
    end
    if talkOn ~= (E.wasTalking or false) then
        E.wasTalking = talkOn
        if talkOn then nudge(0.1) end   -- 开口时眨一下
    end
    -- 视线大幅移开、移回时顺势眨一下（人转移视线时常这样）
    if m.attnShiftAt and m.attnShiftAt ~= E.attnSeen then
        E.attnSeen = m.attnShiftAt
        nudge(0.03)
    end
    local turning = math.abs(m.glanceHead or 0) > 8
    if turning ~= (E.wasTurning or false) then
        E.wasTurning = turning
        if turning then nudge(0.05) end   -- 转头看人时眨一下
    end
    E.next = E.next or (now + every * (0.5 + math.random()))
    local d = now - E.next
    if d < 0 then return 1 end
    local bt = math.max(0.03, m.blinkTime or 0.12)
    local q = bt / 4
    if d < q then return 0.5 end
    if d < 3 * q then return 0 end
    if d < 4 * q then return 0.5 end
    -- 下一次：平均 blinkEvery 秒，偶尔（约 15%）连眨两下
    -- 实测：安静时每分钟 23 次、出现三连眨。连眨的第二下不再接连眨；顺势眨的冷却从 3 秒加到 5 秒
    if not E.dbl and math.random() < 0.15 then
        E.next, E.dbl = now + 0.2, true
    else
        E.next, E.dbl = now + every * (0.5 + math.random()), false
    end
    return 1
end

-- 头顶小螺旋桨（yolumo 头顶加一个会转的，带着它飞）。rig_humanoid.py --rotor 加的 rotor 骨头，挂在 head 下面。
-- 读出静止时它和头在组件空间的朝向，之后每帧：现在头的朝向 × 头静止朝向的逆 × 它静止的朝向 × 绕自己骨头方向转 θ。
-- 每帧 2 次引擎调用（读头、设它），只有带螺旋桨的模型才有
function M.findRotor(comp)
    local idx = tonumber((U.call(comp, "GetBoneIndex", FName("rotor"))))
    if not idx or idx < 0 then return nil end
    local r = U.call(comp, "GetBoneRotationByName", FName("rotor"), 1)
    local h = U.call(comp, "GetBoneRotationByName", FName("head"), 1)
    if not r or not h then return nil end
    return { name = FName("rotor"), head = FName("head"), rest = M.rotToQuat(r), headRest = M.rotToQuat(h), ang = 0, hz = 0 }
end

-- 转速（纯 Lua）：悬停 RotorHz、快飞到 RotorFastHz（按她自己的速度），打瞌睡慢下来；转速有惯性（tau 秒追上），
-- 起飞时慢慢转快、停下时慢慢转慢，不会一下转一下停。返回这一帧转到的角度（弧度）
function M.rotorSpin(R, m)
    local dt = math.min(0.1, m.dt or 1 / 60)
    local sp = (m.st and m.st.speed) or 0
    local k = math.max(0, math.min(1, (sp - 80) / 440))
    local want = (m.rotorHz or 2.5) + ((m.rotorFastHz or 6) - (m.rotorHz or 2.5)) * k
    if m.eyesClosed then want = m.rotorDozeHz or 0.8 end
    if (m.rotor or 1) <= 0 then want = 0 end
    R.hz = R.hz + (want - R.hz) * math.min(1, dt / (m.rotorTau or 0.6))
    R.ang = (R.ang + R.hz * 2 * math.pi * dt) % (2 * math.pi)
    return R.ang
end

function M.rotorStep(buddy, m)
    local R = buddy.rotor
    if not R then return end
    local ang = M.rotorSpin(R, m)
    if R.hz < 0.01 and R.still then return end
    R.still = R.hz < 0.01
    local hr = U.call(buddy.comp, "GetBoneRotationByName", R.head, 1)
    local hq = hr and M.rotToQuat(hr) or R.headRest
    local hd = M.qmul(hq, { X = -R.headRest.X, Y = -R.headRest.Y, Z = -R.headRest.Z, W = R.headRest.W })
    local s, c = math.sin(ang / 2), math.cos(ang / 2)
    local ax = m.rotorAxis or "Y"   -- 骨头方向那根轴（和眨眼的 BlinkAxis 一样，导进虚幻后是 Y）
    local spin = { X = ax == "X" and s or 0, Y = ax == "Y" and s or 0, Z = ax == "Z" and s or 0, W = c }
    U.ok(buddy.comp, "SetBoneRotationByName", R.name, M.quatToRot(M.qmul(hd, M.qmul(R.rest, spin))), 1)
end

-- 打瞌睡的鼻涕泡和头顶 Zzz。rig_humanoid.py --doze-fx 加的 bubble、zzz、z1~z3 骨头。
-- 平时缩到看不见；打瞌睡时泡泡一呼一吸地鼓、惊醒时“啵”地破掉，三个 Z 一个接一个冒出来，整组转向镜头。
-- 只在打瞌睡时多调引擎（泡泡 1 次、转向 1 次、Z 冒出来那一下各几次），平时 0 次
function M.findDozeFx(comp)
    local idx = tonumber((U.call(comp, "GetBoneIndex", FName("bubble"))))
    if not idx or idx < 0 then return nil end
    local D = { names = {}, rest = {}, cur = {} }
    for _, nm in ipairs({ "bubble", "z1", "z2", "z3" }) do
        local sc = U.call(comp, "GetBoneScaleByName", FName(nm), 1)
        local x = sc and tonumber(sc.X)
        if not x or x <= 0 then U.log("打瞌睡道具：读不到 " .. nm .. " 的缩放，不用"); return nil end
        D.names[#D.names + 1] = FName(nm)
        D.rest[#D.rest + 1] = { X = x, Y = tonumber(sc.Y) or x, Z = tonumber(sc.Z) or x }
        D.cur[#D.cur + 1] = 1
    end
    local r = U.call(comp, "GetBoneRotationByName", FName("zzz"), 1)
    D.zzz, D.zzzRest = FName("zzz"), r and M.rotToQuat(r) or nil
    M.dozeApply(comp, D, { 0, 0, 0, 0 })   -- 先藏起来
    return D
end

local function ease(x)   -- 0~1 冒出来：稍微冲过头再回来，像弹出来的
    x = math.max(0, math.min(1, x))
    return 1 - (1 - x) * (1 - x) * (1 - 2.2 * x)
end

-- 打瞌睡进行到 u（0~1）、t 秒时：泡泡和三个 Z 各多大（0 = 看不见，1 = 做模型时的大小）。纯 Lua
function M.dozeLevels(u, t, m)
    local pop = m.bubblePopAt or 0.85            -- 和 idleacts 的打瞌睡一样：0.85 时惊醒
    local hz = m.bubbleHz or 0.45                -- 一呼一吸
    local b = 0
    if u < pop then
        local grow = math.min(1, u / 0.35)       -- 先慢慢鼓起来
        b = grow * (0.62 + 0.38 * (0.5 - 0.5 * math.cos(t * 2 * math.pi * hz)))
        local late = math.max(0, (u - pop + 0.1) / 0.1)   -- 惊醒前最后一下鼓得最大
        b = b * (1 + 0.25 * late)
    end
    local z = {}
    local starts = { 0.12, 0.27, 0.42 }
    for i = 1, 3 do
        local k = 0
        if u < pop then
            k = ease((u - starts[i]) / 0.06)
            if u >= starts[i] then k = k * (1 + 0.06 * math.sin(t * 2 * math.pi * 0.7 + i)) end   -- 轻轻呼吸
        end
        z[i] = math.max(0, k)
    end
    return math.max(0, b), z
end

function M.dozeApply(comp, D, lv)
    for i, nm in ipairs(D.names) do
        local k = math.max(0.001, lv[i])           -- 缩成 0 在虚幻里可能算出坏的法线，用 0.001
        if math.abs(k - D.cur[i]) > 0.005 then
            D.cur[i] = k
            local r = D.rest[i]
            U.ok(comp, "SetBoneScaleByName", nm, { X = r.X * k, Y = r.Y * k, Z = r.Z * k }, 1)
        end
    end
end

function M.dozeStep(buddy, m)
    local D = buddy.doze
    if not D then return end
    local on = m.eyesClosed and (m.dozeFx or 1) > 0
    if not on then
        if D.shown then D.shown = false; M.dozeApply(buddy.comp, D, { 0, 0, 0, 0 }) end
        return
    end
    D.shown = true
    local t = m.t or 0
    local dur = m.dozeDur or 7
    local u = m.actU or ((t % dur) / dur)          -- 排查时 PoseForce=doze 没有进度，按时间循环
    local b, z = M.dozeLevels(u, t, m)
    M.dozeApply(buddy.comp, D, { b, z[1], z[2], z[3] })
    -- 整组 Z 转向镜头：镜头在她背后时转 180°，Z 就还是正着读、在画面右上方
    if D.zzzRest and m.st and m.st.camYaw and m.st.yaw and (z[1] > 0.01) then
        local d = ((m.st.camYaw + 180 - m.st.yaw + 180) % 360 - 180) * (m.zzzYawSign or 1)
        if not D.yaw or math.abs(d - D.yaw) > 2 then
            D.yaw = d
            local h = math.rad(d) / 2
            local q = { X = 0, Y = 0, Z = math.sin(h), W = math.cos(h) }
            U.ok(buddy.comp, "SetBoneRotationByName", D.zzz, M.quatToRot(M.qmul(q, D.zzzRest)), 1)
        end
    end
end

function M.blinkStep(buddy, m)
    local E = buddy.eyes
    if not E or (m.blink or 1) <= 0 then return end
    local lv = M.blinkLevel(E, m.t or 0, m)
    if lv ~= E.level then
        E.level = lv
        -- 闭眼压扁到多少：姿势表里写了就用这个模型自己的（yolumo 眼珠有绿边，0.1 还露着，要 0.02），否则用 config
        local closed = buddy.poses and buddy.poses.lib and tonumber(buddy.poses.lib.blinkClosed) or m.blinkClosed or 0.1
        local sq = lv >= 1 and 1 or (lv > 0 and 0.5 or closed)
        local axis = m.blinkAxis or "Y"
        for i, nm in ipairs(E.names) do
            local r = E.rest[i] or E.rest[1]
            local sc = { X = r.X, Y = r.Y, Z = r.Z }
            if axis == "all" then
                sc = { X = r.X * sq, Y = r.Y * sq, Z = r.Z * sq }
            elseif sc[axis] then
                sc[axis] = sc[axis] * sq
            end
            U.ok(buddy.comp, "SetBoneScaleByName", nm, sc, 1)
        end
    end
end

function M.loadPoses(comp, path)
    local nm = path and (path:match("/SK_([%w_]+)%.") or path:match("/SK_([%w_]+)$"))
    if not nm then return nil end
    local ok, lib = pcall(require, "pose_" .. nm:lower())
    if not ok or type(lib) ~= "table" or type(lib.bones) ~= "table" or type(lib.poses) ~= "table" then return nil end
    -- 实机：双马尾（twintail1.L …）摆了姿势也不动。骨头名里的点，虚幻导入时可能换成了下划线，两种都试；找不到的写进日志
    local rest, bones, fname, missing = {}, {}, {}, {}
    for _, b in ipairs(lib.bones) do
        local rot
        for _, nm in ipairs({ b, (b:gsub("%.", "_")) }) do
            local idx = tonumber((U.call(comp, "GetBoneIndex", FName(nm))))
            rot = idx and idx >= 0 and U.call(comp, "GetBoneRotationByName", FName(nm), 1) or nil
            if rot then
                fname[b] = FName(nm)
                break
            end
        end
        if rot then
            rest[b] = M.rotToQuat(rot)
            bones[#bones + 1] = b
        else
            missing[#missing + 1] = b
        end
    end
    if #bones == 0 then return nil end
    local names = {}
    for k in pairs(lib.poses) do names[#names + 1] = k end
    table.sort(names)
    -- 飘荡（头发和裙摆像一块塑料片）：双马尾前三节 + 裙摆 8 片，每帧轮流设两三根，各自错开相位小幅摆
    local flow = {}
    for _, b in ipairs({ "twintail1.L", "twintail1.R", "twintail2.L", "twintail2.R", "twintail3.L", "twintail3.R" }) do
        if rest[b] then
            local k = tonumber(b:match("twintail(%d)"))
            flow[#flow + 1] = { b = b, kind = "tail", k = k, side = b:sub(-1) == "L" and 1 or -1 }
        end
    end
    -- 头发非常僵硬。双马尾下半截（第 4、5 节）原来不设，整截跟着第 3 节像一根棍子。
    -- 也让它们飘；姿势表里没有这两节，转角和迎风扬起跟第 3 节一样（保持和第 3 节的相对位置），再叠自己的摆动
    -- v4.0：每条马尾做成几大束 + 细发丝的模型，绑骨时每边分成两组、各挂一根短骨头 hairlock1/2（从第 3 节末端到发梢）。
    -- 有它们时下半截归它们管（第 4、5 节不再有权重，不设）；两组相位、快慢错开一点，几束之间前后错开有层次，不再整条一坨一起动
    local locks, nlock = {}, 0
    for _, side in ipairs({ "L", "R" }) do
        local up = "twintail3." .. side
        for j = 1, 4 do
            local b = "hairlock" .. j .. "." .. side
            if rest[up] then
                for _, nm in ipairs({ b, (b:gsub("%.", "_")) }) do
                    local idx = tonumber((U.call(comp, "GetBoneIndex", FName(nm))))
                    local rot = idx and idx >= 0 and U.call(comp, "GetBoneRotationByName", FName(nm), 1) or nil
                    if rot then
                        rest[b], fname[b] = M.rotToQuat(rot), FName(nm)
                        flow[#flow + 1] = { b = b, kind = "tail", k = 5, lock = j, side = side == "L" and 1 or -1, poseOf = up }
                        locks[side] = true
                        nlock = nlock + 1
                        break
                    end
                end
            end
        end
    end
    for k = 4, 5 do
        for _, side in ipairs({ "L", "R" }) do
            local b, up = "twintail" .. k .. "." .. side, "twintail3." .. side
            if rest[up] and not locks[side] then
                for _, nm in ipairs({ b, (b:gsub("%.", "_")) }) do
                    local idx = tonumber((U.call(comp, "GetBoneIndex", FName(nm))))
                    local rot = idx and idx >= 0 and U.call(comp, "GetBoneRotationByName", FName(nm), 1) or nil
                    if rot then
                        rest[b], fname[b] = M.rotToQuat(rot), FName(nm)
                        flow[#flow + 1] = { b = b, kind = "tail", k = k, side = side == "L" and 1 or -1, poseOf = up }
                        break
                    end
                end
            end
        end
    end
    for i = 0, 7 do
        local b = "skirt" .. i
        local idx = tonumber((U.call(comp, "GetBoneIndex", FName(b))))
        local rot = idx and idx >= 0 and U.call(comp, "GetBoneRotationByName", FName(b), 1) or nil
        if rot then
            rest[b] = M.rotToQuat(rot)
            fname[b] = FName(b)
            flow[#flow + 1] = { b = b, kind = "skirt", a = 2 * math.pi * i / 8, i = i }
        end
    end
    local bangs = {}
    for i = 1, 16 do
        local b = "bang" .. i
        local idx = tonumber((U.call(comp, "GetBoneIndex", FName(b))))
        local rot = idx and idx >= 0 and U.call(comp, "GetBoneRotationByName", FName(b), 1) or nil
        if rot then bangs[#bangs + 1] = { b = b, i = i, fn = FName(b), rest = M.rotToQuat(rot) } end
    end
    -- 虹膜（v4.0 B2 起：眼白、虹膜分两层，虹膜挂 iris.L/R，转轴在虚拟眼球球心）。姿势表 iris 给每个方向最多转几度
    local iris = {}
    for _, side in ipairs({ "L", "R" }) do
        for _, nm in ipairs({ "iris." .. side, "iris_" .. side }) do
            local idx = tonumber((U.call(comp, "GetBoneIndex", FName(nm))))
            local rot = idx and idx >= 0 and U.call(comp, "GetBoneRotationByName", FName(nm), 1) or nil
            if rot then
                iris[#iris + 1] = { b = "iris." .. side, fn = FName(nm), rest = M.rotToQuat(rot) }
                break
            end
        end
    end
    -- 说话张嘴（姿势表里有 mouth：全开时的转角）
    local mouth = {}
    for b, q in pairs(type(lib.mouth) == "table" and lib.mouth or {}) do
        local idx = tonumber((U.call(comp, "GetBoneIndex", FName(b))))
        local rot = idx and idx >= 0 and U.call(comp, "GetBoneRotationByName", FName(b), 1) or nil
        if rot then mouth[#mouth + 1] = { b = b, fn = FName(b), rest = M.rotToQuat(rot), open = { X = q[1], Y = q[2], Z = q[3], W = q[4] } } end
    end
    table.sort(mouth, function(a, b) return a.b < b.b end)
    local note = table.concat(names, " ") .. "（" .. #bones .. " 根骨头，飘荡 " .. #flow .. " 根"
        .. (nlock > 0 and ("（含马尾分束 " .. nlock .. " 根）") or "")
        .. (#bangs > 0 and ("，刘海鬓发 " .. #bangs .. " 根") or "")
        .. (#mouth > 0 and ("，张嘴骨头 " .. #mouth .. " 根") or "")
        .. (#iris > 0 and ("，虹膜 " .. #iris .. " 根") or "")
        .. (#missing > 0 and ("，找不到 " .. table.concat(missing, " ")) or "") .. "）"
    local flowOf, tailFlow, skirtFlow = {}, {}, {}
    for _, f in ipairs(flow) do
        flowOf[f.b] = f
        if f.kind == "tail" then tailFlow[#tailFlow + 1] = f else skirtFlow[#skirtFlow + 1] = f end
    end
    -- 迎风扬起的方向（起飞往前冲时两条长发也要飘起来）：用姿势表里快飞和站立两个姿势的差，
    -- 正负号、轴向都从做好的姿势里来，不用猜虚幻的坐标轴
    local wind = {}
    local pf, ps = lib.poses.flyfast, lib.poses.stand
    if pf and ps then
        for _, f in ipairs(tailFlow) do
            local a, b = pf[f.b], ps[f.b]
            if a and b then
                local qa = { X = a[1], Y = a[2], Z = a[3], W = a[4] }
                local qb = { X = -b[1], Y = -b[2], Z = -b[3], W = b[4] }   -- 站立姿势取逆
                local w = M.qmul(qa, qb)
                -- 实机：快飞时两条马尾被甩到头两侧、几乎水平，像两根粗角。原来这个差里还含着快飞时整个身体的前倾
                -- （快飞姿势本身已经倾过了，再叠一遍就翻倍），还有往外、往侧面的分量。先扣掉头的转角，
                -- 再只留绕左右轴（虚幻组件空间 Y）往后扬的部分：风只把马尾往身后吹，不往两边甩
                local ha, hb = pf.head, ps.head
                if ha and hb then
                    local dh = M.qmul({ X = ha[1], Y = ha[2], Z = ha[3], W = ha[4] }, { X = -hb[1], Y = -hb[2], Z = -hb[3], W = hb[4] })
                    w = M.qmul(w, { X = -dh.X, Y = -dh.Y, Z = -dh.Z, W = dh.W })
                end
                local nrm = math.sqrt(w.Y * w.Y + w.W * w.W)
                if nrm > 1e-6 then wind[f.b] = { X = 0, Y = w.Y / nrm, Z = 0, W = w.W / nrm } end
            end
        end
    end
    return { lib = lib, bones = bones, rest = rest, fname = fname, flow = flow, flowOf = flowOf, tailFlow = tailFlow,
        skirtFlow = skirtFlow, wind = wind, bangs = bangs, mouth = mouth, iris = iris, flowAt = 0, tailAt = 0, skirtAt = 0, cur = {}, from = {}, to = false, t = 1 }, note
end

-- 现在该摆哪个姿势（纯 Lua）。nil = 静止姿势
-- opts：{ talkPose = 说话时摆说话姿势（默认不摆）, actPoses = 小动作摆姿势表里的抬手姿势（默认不摆） }
function M.posePick(P, st, talking, act, force, opts)
    local poses = P.lib.poses
    opts = opts or {}
    -- 排查用：settings.txt 里写 PoseForce<Tab>wave 就一直摆这个姿势（rest = 静止姿势），空着就按状态选
    if force and force ~= "" then
        if force == "rest" then return nil end
        if poses[force] then return force end
    end
    -- 手抬起来就不放下，说话时不需要抬手，保持漂浮就好。挥手、伸懒腰这些抬手姿势默认也不摆
    if opts.actPoses and act and poses[act] then return act end
    local s = M.stateOf(st, opts.talkPose and talking)
    if opts.talkPose and talking and (s == "fly" or s == "perch" or s == "hover") then s = "talk" end
    if s == "walk" or s == "idle" or s == "perch" then s = "hover" end
    -- 主角已经站稳了，她还一只脚翘着摆飞行姿势。她自己停下来时会慢慢飘、被推开一点，速度一会儿过 60，
    -- 就一直在飞行姿势（静止姿势本身就是飞行姿势，腿往后屈）。改成：速度过 flyEnter 才进飞行，降到 flyExit 以下就回漂浮
    if P.lib.poses.stand then
        local sp = (st and st.speed) or 0
        -- 角色走几步停下，她还翘着脚保持飞行姿势。只看她自己的速度不够：
        -- 停下后她还在飘、被防遮挡推开、补位，速度可能一直在出飞行线上面。所以再看角色：
        -- 角色站定超过 landStill 秒、她也离自己的位置不远（lag 小于 landLag，不是在追），就一定落停，不管她自己的速度；
        -- 这种时候也不准再起飞（除非离得远了要追）
        local settled = st ~= nil and (st.still or 0) > (opts.landStill or 0.6) and (st.lag or 0) < (opts.landLag or 120) or false
        if P.flying then
            if sp < (opts.flyExit or 120) or settled then P.flying = false end
        elseif sp > (opts.flyEnter or 150) and not settled then
            P.flying = true
        end
        if settled and (s == "fly" or s == "flyfast") then s = "hover" end
        if (s == "fly" or s == "flyfast") and not P.flying then s = "hover" end
    end
    -- 停下后她一直用像在飞的姿势（两手张开）停在旁边。停着就用一个待机漂浮姿势：
    -- 身子直、腿自然垂下、手放松垂在身侧（姿势表里的 stand），手、头发、裙摆的轻摆另外叠
    if s == "hover" and poses.stand then s = "stand" end
    -- 说话时两只手一直支棱着，像个呆子。停着说话时在几个小手势之间轮流慢慢换（opts.gesture 由 poseStep 按时间给）；
    -- 飞着说话不比划
    if opts.gesture and talking and s == "stand" and poses[opts.gesture] then return opts.gesture end
    if poses[s] then return s end
    return nil
end

-- 两个四元数几乎一样（差不到约 0.5 度）
function M.qnear(a, b)
    if not a or not b then return false end
    -- 姿势表里的数只留 4 位小数、没归一化，要除掉长度再比
    local la = a.X * a.X + a.Y * a.Y + a.Z * a.Z + a.W * a.W
    local lb = b.X * b.X + b.Y * b.Y + b.Z * b.Z + b.W * b.W
    local d = a.X * b.X + a.Y * b.Y + a.Z * b.Z + a.W * b.W
    return d * d > 0.99998 * la * lb
end

function M.slerp(a, b, k)
    local d = a.X * b.X + a.Y * b.Y + a.Z * b.Z + a.W * b.W
    local bx, by, bz, bw = b.X, b.Y, b.Z, b.W
    if d < 0 then d, bx, by, bz, bw = -d, -bx, -by, -bz, -bw end
    local ka, kb
    if d > 0.9995 then
        ka, kb = 1 - k, k
    else
        local th = math.acos(d)
        local sn = math.sin(th)
        ka, kb = math.sin((1 - k) * th) / sn, math.sin(k * th) / sn
    end
    local q = { X = a.X * ka + bx * kb, Y = a.Y * ka + by * kb, Z = a.Z * ka + bz * kb, W = a.W * ka + bw * kb }
    local l = math.sqrt(q.X * q.X + q.Y * q.Y + q.Z * q.Z + q.W * q.W)
    if l > 0 then q.X, q.Y, q.Z, q.W = q.X / l, q.Y / l, q.Z / l, q.W / l end
    return q
end

-- 摆着姿势时手的轻摆收小：轻摆是按“手垂着”调的（往外张、一前一后），手举起来时同样的转角会让两只手往里收、一高一低
-- （实机：伸懒腰左手只到头顶高度、两手不对称）
M.POSE_ARM_SWAY = 0.2
M.POSE_ARMS_UP = { wave = true, stretch = true, scratch = true, talk = true }   -- 手抬起来的姿势才收小（悬停时手照常轻轻飘）
function M.poseSway(P, role, d)
    if P and P.to and M.POSE_ARMS_UP[P.to] and d and role:match("^arm_") then
        local k = M.POSE_ARM_SWAY
        return { Pitch = (d.Pitch or 0) * k, Yaw = (d.Yaw or 0) * k, Roll = (d.Roll or 0) * k }
    end
    return d
end

-- 一根飘荡骨头现在的转角（组件空间四元数）。t：秒，amp：倍数
function M.flowQuat(f, t, amp, bobHz, H)
    local pi2 = 2 * math.pi
    amp = amp or 1
    -- 停下后头发还会“顿两下”。原来迎风飘和平时轻摆是两套相位，扬起量 lift 过 0.02 就整个换一套；
    -- 停下时 lift 是弹簧，会冲过 0 再回来，来回过线两次，角度就跳两下。现在平时轻摆一直在（按 1 - 风 的比例），
    -- 迎风拍打按风的比例叠上去，两边连续过渡，不再有门槛
    local L = H and M.sramp(H.lift or 0, 0.1) or 0
    local quiet = M.sramp(1 - L, 0.2)
    if f.kind == "tail" then
        -- 平时轻摆：越往发梢摆得越大、越慢半拍，左右两束错开（实测：频率和幅度降过一次）
        -- 两条双马尾像巨大的触手。原来每节比上一节慢 0.9 弧度（5 节差了 260°），整条扭成 S 形像蛇；
        -- 真头发重，整条一起荡、只有发梢慢一点。每节的相位差改成 HairWaveLag（默认 0.15，发梢比发根慢约 35°）
        local lag = H and H.waveLag or 0.15
        -- 分束（hairlock）：第 2 组比第 1 组慢半拍、摆得快一点点（两组的相位差慢慢变，不会看出规律）
        local lk = (f.lock or 1) - 1
        local pc = t * pi2 * 0.2 * (1 + 0.13 * lk) - f.k * lag + (f.side > 0 and 0 or 2.2) - 0.9 * lk
        -- 实机排查：悬停时她的右马尾每隔几秒往外上方翘一次。虚幻组件空间里 X 朝前，绕 X 转是往左右甩，绕 Y 转才是前后摆；
        -- 原来注释写反了，大的那份幅度给了左右（发梢 ±10°，两条同向甩，总有一条往外翘）。现在左右只留小幅度，前后摆为主
        -- 两边马尾拉平以后，玩家又觉得站着时头发一动不动。左右幅度加回一些（发梢约 ±7°，仍比前后小）
        local ax = math.rad(2 + 1 * f.k) * math.sin(pc) * quiet                   -- 左右（绕朝前的轴）
        local ay = math.rad(3 + 1.5 * f.k) * math.sin(pc * 0.73 + 1.3) * quiet  -- 前后（绕左右的轴）
        if L > 0 then
            -- 迎风飘（往前飞时长发要扬起来、快速摆）。像旗子：频率随风速升高（相位累加，变速不跳）；
            -- 一道波从发根传到发梢，越往发梢摆得越大；左右两束错开。上下拍为主，左右只拍一半
            local ph = (H.ph or 0) - f.k * lag * 1.2 + (f.side > 0 and 0 or 1.9) - 0.5 * lk
            ay = ay + math.rad(H.flapDeg or 6) * (0.4 + 0.35 * f.k) * L * math.sin(ph)
            ax = ax + math.rad((H.flapDeg or 6) * 0.5) * (0.4 + 0.3 * f.k) * L * math.sin(ph * 0.83 + 1.3)
        end
        ax, ay = ax * amp, ay * amp
        local sx, sy = math.sin(ax / 2), math.sin(ay / 2)
        return M.qmul({ X = sx, Y = 0, Z = 0, W = math.cos(ax / 2) }, { X = 0, Y = sy, Z = 0, W = math.cos(ay / 2) })
    end
    -- 裙摆平时：一圈波浪绕着转，每片往外、往里轻轻扇（绕这片的切线转；Blender 的切线轴 (cos a, sin a, 0) 换到虚幻是 (sin a, cos a, 0)）
    local th
    if bobHz then
        -- 分层漂浮：裙摆跟着身体起伏扇，比身体领先一点（约 35°），各片再错开一点像波浪（参考数字生命的披风）
        th = -math.rad(3.5) * amp * math.sin(t * pi2 * bobHz + 0.7 + 0.6 - f.i * 0.5)
    else
        th = -math.rad(3.5) * amp * math.sin(t * pi2 * 0.45 - f.i * pi2 / 8 * 2)
    end
    -- 实机复盘：裙子像个固定的钟，基本不动。再叠一层整条裙子的慢摆：左右、前后像钟摆一样轻轻荡
    -- （左边的片往外时右边的往里），两个方向频率错开，不会看出规律。不多调引擎，只是角度变了
    local sw = math.rad((H and H.skirtSway) or 3) * amp
    th = th + sw * (math.sin(f.a) * math.sin(t * pi2 * 0.29 + 0.4) + 0.7 * math.cos(f.a) * math.sin(t * pi2 * 0.21 + 1.9))
    if L > 0 and H and (H.skirt or 0) > 0 then
        -- 迎风裙摆（飞的时候裙摆也要快速摆）。风从前面来：前片被压向腿，后片被兜起来往外掀，两侧居中；
        -- 再叠一层拍打，波从前片往后片传，后缘摆得最大。掀起角度有上限（SkirtWindMaxDeg），不会翻上去穿模
        local back = (1 - math.cos(f.a)) / 2          -- 0 = 正前，1 = 正后
        local side = math.sin(f.a) >= 0 and 0 or 0.6  -- 左右两边错开一点，不对称才像风
        local mx = math.rad(H.skirtMax or 22)
        local flare = math.rad(H.skirtDeg or 16) * L * (back * 1.0 - (1 - back) * 0.35)
        local ph = (H.ph or 0) * 0.62 - back * 2.2 + side
        local flap = math.rad(H.skirtFlapDeg or 5) * L * (0.35 + 0.65 * back) * math.sin(ph)
        th = M.sclamp((flare + flap) * amp, -mx, mx, 0.25 * mx) + th * quiet
    end
    local sn = math.sin(th / 2)
    return { X = math.sin(f.a) * sn, Y = math.cos(f.a) * sn, Z = 0, W = math.cos(th / 2) }
end

-- 排查双马尾（HumanFlowDebug=1）：在设骨头之前读两边第 3 节现在的朝向，和“想要的朝向”一起写进日志。
-- 能看出：朝向有没有一帧一帧跳、是不是被别处改掉、和姿势/风有没有关系
function M.flowDebug(buddy, P, m, done)
    -- 悬停时她的右马尾一阵一阵往外翘，只记左边看不出来。改成每 0.1 秒一行，两边的发梢都记，
    -- 再带上当前姿势、速度、风（lift）、拍打相位，方便对时间
    local t = m.t or 0
    P.dbgAt = P.dbgAt or 0
    if t - P.dbgAt < 0.1 then return end
    P.dbgAt = t
    local H = P.hair or {}
    local function f(v) return v and string.format("%.1f", tonumber(v) or 0) or "?" end
    local parts = {}
    for _, b in ipairs({ "twintail3.L", "twintail3.R" }) do
        local fo = P.flowOf[b]
        if fo then
            local rot = U.call(buddy.comp, "GetBoneRotationByName", P.fname[b] or FName(b), 1)
            local want = M.qmul(M.flowQuat(fo, t, m.flowAmp, nil, H), M.qmul(P.cur[b] or M.ID, P.rest[b]))
            local w = M.quatToRot(want)
            parts[#parts + 1] = string.format("%s 朝向(%s,%s,%s) 想要(%.1f,%.1f,%.1f)%s%s", b:sub(-1),
                f(rot and rot.Pitch), f(rot and rot.Yaw), f(rot and rot.Roll), w.Pitch, w.Yaw, w.Roll,
                P.cur[b] and "" or " 无姿势", done[b] and " 姿势表设过" or "")
        end
    end
    U.log(string.format("飘荡排查 帧%d t=%.2f 姿势%s 速度%s 风%.2f 相位%.2f | %s", m.frame or 0, t, tostring(P.to or "无"),
        f(m.st and m.st.speed), H.lift or 0, (H.ph or 0) % (2 * math.pi), table.concat(parts, " | ")))
end

-- 迎风扬起（纯 Lua，每帧一次）：H.lift 0～1 跟着她自己的速度走，用欠阻尼弹簧（头发有惯性）：
-- 起飞时头发慢半拍才扬起，停下时落下来还会往下多甩一点再回来（后摇）。H.ph 是摆动相位，频率随风速升高
-- 弹簧：x 追 target，hz 快慢，z 阻尼（小于 1 会冲过头再晃回来）。state 里存 x、v
function M.spring(st, k, target, dt, hz, z)
    local x, v = st[k] or 0, st[k .. "v"] or 0
    local w = 2 * math.pi * hz
    v = v + ((target - x) * w * w - 2 * z * w * v) * dt
    x = x + v * dt
    st[k], st[k .. "v"] = x, v
    return x
end

-- 四元数 ↔ 转动向量（弧度，小角度时就是绕 X/Y/Z 各转多少）
function M.quatToVec(q)
    local w = math.max(-1, math.min(1, q.W))
    local s = math.sqrt(math.max(0, 1 - w * w))
    local a = 2 * math.acos(w)
    if a > math.pi then a = a - 2 * math.pi end
    if s < 1e-6 then return 0, 0, 0 end
    return q.X / s * a, q.Y / s * a, q.Z / s * a
end
function M.vecToQuat(x, y, z)
    local a = math.sqrt(x * x + y * y + z * z)
    if a < 1e-9 then return M.ID end
    local s = math.sin(a / 2) / a
    return { X = x * s, Y = y * s, Z = z * s, W = math.cos(a / 2) }
end

-- 头发跟着身体动作甩（站着不动时头发一动不动，有点奇怪；建议跟着人物的动作摆来摆去）。
-- 三样都只用 Lua 里已有的数，不多调引擎：
--   1. 头的小动作（东张西望、说话点头、待机轻晃）：马尾原来按组件空间设、不跟头转；现在跟着头转，但慢半拍、
--      用弹簧追（阻尼小于 1），头停了马尾还会冲过去一点再晃回来
--   2. 她自己转身：身体转得快时马尾往后拖，转完晃回来
--   3. 起步、停下：往前加速时马尾往后甩，急停时往前甩（借迎风那根往后扬的轴，正负号都从姿势里来）
-- HairInertia 是总倍数（0 = 关）
function M.hairInertia(P, m, buddy, H, dt)
    local k = m.hairInertia or 1
    if k <= 0 then
        H.inQ, H.inF = nil, 0
        return
    end
    local hz, z = m.hairInertiaHz or 1.3, m.hairInertiaDamp or 0.3
    -- 1. 头的小动作
    local hx, hy, hz_ = 0, 0, 0
    if buddy and buddy.headD then hx, hy, hz_ = M.quatToVec(buddy.headD) end
    local lx = M.spring(H, "hx", hx, dt, hz, z)
    local ly = M.spring(H, "hy", hy, dt, hz, z)
    local lz = M.spring(H, "hz", hz_, dt, hz, z)
    -- 2. 转身：身体朝向变化率（度/秒）→ 马尾绕竖轴往反方向拖，最多 20°
    local st = m.st or {}
    local yaw = tonumber(st.yaw)
    local yawRate = 0
    if yaw and H.lastYaw and not st.teleported then
        local d = (yaw - H.lastYaw + 540) % 360 - 180
        yawRate = d / math.max(1e-3, dt)
    end
    H.lastYaw = yaw
    H.yr = (H.yr or 0) + (yawRate - (H.yr or 0)) * math.min(1, dt / 0.08)
    local yawLag = M.sclamp(M.spring(H, "yl", M.sclamp(-H.yr * 0.12, -20, 20, 5) * k, dt, hz, z), -25, 25, 5)
    H.inQ = M.qmul(M.rotToQuat({ Pitch = 0, Yaw = yawLag, Roll = 0 }), M.vecToQuat(lx * k, ly * k, lz * k))
    -- 3. 起步、停下：沿朝向的加速度（厘米/秒²）。先平滑速度再求导，防一帧一帧的抖
    local pos = st.pos
    local af = 0
    if pos and pos.X and yaw and H.lastPos and not st.teleported then
        local vx, vy = (pos.X - H.lastPos.X) / dt, (pos.Y - H.lastPos.Y) / dt
        local a = math.min(1, dt / 0.1)
        H.vx, H.vy = (H.vx or vx) + (vx - (H.vx or vx)) * a, (H.vy or vy) + (vy - (H.vy or vy)) * a
        local fx, fy = math.cos(math.rad(yaw)), math.sin(math.rad(yaw))
        local vf = H.vx * fx + H.vy * fy
        af = H.vfLast and (vf - H.vfLast) / dt or 0
        H.vfLast = vf
    end
    H.lastPos = pos and { X = pos.X, Y = pos.Y } or nil
    H.af = (H.af or 0) + (af - (H.af or 0)) * math.min(1, dt / 0.1)
    -- 每 100 厘米/秒² 往后扬迎风轴的 0.12（快飞时的迎风最多才 0.35）；最多 ±0.5
    H.inF = M.sclamp(M.spring(H, "fw", M.sclamp(H.af * 0.0012 * k, -0.5, 0.5, 0.15), dt, hz, z), -0.6, 0.6, 0.15)
end

function M.hairWind(P, m, buddy)
    local H = P.hair or { lift = 0, v = 0, ph = 0 }
    P.hair = H
    local dt = math.min(0.1, m.dt or 1 / 60)
    M.hairInertia(P, m, buddy, H, dt)
    local sp = (m.st and m.st.speed) or 0
    local want = 0
    if (m.hairWind or 1) > 0 then
        want = math.max(0, math.min(1, (sp - (m.hairWindFrom or 80)) / math.max(1, (m.hairWindFull or 520) - (m.hairWindFrom or 80))))
        want = want ^ 0.8
    end
    -- 风不是一下子就有的：她加速要时间，气流也要建立，先过一层 0.15 秒的平滑，再给弹簧
    H.wind = (H.wind or 0) + (want - (H.wind or 0)) * math.min(1, dt / (m.hairWindTau or 0.15))
    want = H.wind
    local w = 2 * math.pi * (m.hairHz or 1.1)
    local z = m.hairDamp or 0.3
    -- 弹簧本身不夹（夹住会一下停住），用的时候再软夹到 -0.35～1.3
    H.lr = H.lr or H.lift or 0
    H.v = H.v + ((want - H.lr) * w * w - 2 * z * w * H.v) * dt
    H.lr = H.lr + H.v * dt
    H.lift = M.sclamp(H.lr, -0.35, 1.3, 0.15)
    -- 摆动频率：静风时 0.2 赫兹（原来的轻飘），满风速约 2.6 赫兹
    local hz = 0.2 + (m.hairFlapHz or 2.4) * M.sramp(H.lift, 0.1)
    H.ph = (H.ph + dt * 2 * math.pi * hz) % (2 * math.pi * 1000)
    H.flapDeg = m.hairFlapDeg or 6
    H.skirt = m.skirtWind or 1
    H.skirtDeg, H.skirtFlapDeg, H.skirtMax = m.skirtWindDeg or 16, m.skirtFlapDeg or 5, m.skirtWindMax or 22
    H.skirtSway = m.skirtSway or 3
    H.waveLag = m.hairWaveLag or 0.15
    return H
end

-- 飘荡骨头怎么设（马尾尾部动起来很卡；刘海、嘴之前也一样卡，都是同一个原因）。
-- 原来所有飘荡骨头（马尾、裙摆、刘海）轮流分每帧几个名额，一根要隔好几帧才设一次，动得越快、隔得越久，每次跳得越大，
-- 看着就是“一卡一卡”。而且没轮到的帧，它跟着父骨头走、偏离想要的朝向，轮到时又跳回去。现在：
--   快的（马尾）每帧都设，但只设奇数节（第 1、3、5 节，两边 6 根），偶数节不设，就跟着上一节走（形状仍有弯度）；
--     按发根到发梢的顺序设，不会出现“跟着父骨头走了一下又跳回来”
--   慢的（裙摆、刘海）按“偏了多少”设：每帧把它们想要的朝向都算一遍（纯 Lua，不调引擎），
--     和上次设的比，偏过 HumanFlowStepDeg（默认 0.3°）的才设，偏得多的先设，每帧最多 HumanFlowPerFrame 根。
--     不动的时候几乎不设，动起来每次也只挪零点几度
-- 检查：tests/test_motion_smooth.py 模拟悬停说话、转头、快飞、急停，量每根会动的骨头每帧的转动是不是平顺（不许突然一跳）
function M.flowLists(P)
    if P.everyFlow then return P.everyFlow, P.slowFlow, P.relFlow end
    local every, slow, rel = {}, {}, {}
    for _, f in ipairs(P.flow) do
        if f.kind == "tail" and f.lock then
            rel[#rel + 1] = f
        elseif f.kind == "tail" then
            if (f.k or 1) % 2 == 1 then every[#every + 1] = f end
        else
            slow[#slow + 1] = f
        end
    end
    table.sort(every, function(a, b) if a.side ~= b.side then return a.side > b.side end if a.k ~= b.k then return a.k < b.k end return (a.lock or 0) < (b.lock or 0) end)
    P.everyFlow, P.slowFlow, P.relFlow = every, slow, rel
    return every, slow, rel
end

-- 一根飘荡骨头（马尾、裙摆）现在想要的朝向（组件空间）
function M.flowTarget(P, m, H, f)
    local base = P.rest[f.b]
    local cq = P.cur[f.b] or (f.poseOf and P.cur[f.poseOf])
    if cq then base = M.qmul(cq, base) end
    -- 跟着头慢半拍、转身时往后拖（hairInertia 算好的）
    if f.kind == "tail" and H.inQ then base = M.qmul(H.inQ, base) end
    local wq = P.wind and (P.wind[f.b] or (f.poseOf and P.wind[f.poseOf]))
    local inF = f.kind == "tail" and (H.inF or 0) or 0
    if wq and (H.lift ~= 0 or inF ~= 0) then
        -- 往后扬：这个差是“快飞比站着多扬了多少”（下段约 45°），快飞时本来就摆着快飞姿势，已经扬过了。
        -- 原来再乘到两倍多叠上去，马尾翻到水平。现在最多再叠 HairWindMax（默认 0.35，约 15°）；弹簧回弹到负值时最多往前一点点。
        -- 起步往后甩、急停往前甩（inF）叠在迎风上
        local mx = m.hairWindMax or 0.35
        base = M.qmul(M.slerp(M.ID, wq, M.sclamp(H.lift * (m.hairWindMul or 1.8), -0.2 * mx, mx, 0.3 * mx) + inF), base)
    end
    return M.qmul(M.flowQuat(f, m.t or 0, m.flowAmp, m.bobHz, H), base)
end

function M.flowPut(buddy, P, m, name, fn, q)
    U.ok(buddy.comp, "SetBoneRotationByName", fn, M.quatToRot(q), 1)
    P.flowLast[name] = q
    if m.onFlowSet then m.onFlowSet(name, q) end
end

function M.flowSet(buddy, P, m, H, f)
    P.flowLast = P.flowLast or {}
    M.flowPut(buddy, P, m, f.b, P.fname[f.b] or FName(f.b), M.flowTarget(P, m, H, f))
end

function M.flowStep(buddy, P, m, done)
    if not P or not P.flow or #P.flow == 0 then return 0 end
    if (m.flowPerFrame or 14) <= 0 then   -- 关了飘荡：只留说话张嘴（一帧一根）
        local mk = m.mouth ~= false and M.mouthNeed(P, m) or 0
        return mk > 0 and M.mouthStep(buddy, P, m, 1) or 0
    end
    local H = M.hairWind(P, m, buddy)
    M.flowLists(P)
    local every, slow, rel = P.everyFlow, P.slowFlow, P.relFlow
    P.flowLast = P.flowLast or {}
    local last = P.flowLast
    local cnt = 0
    local cosT = math.cos(math.rad(m.flowStepDeg or 0.3) / 2)
    -- 1. 马尾每帧都设（第 1、3、5 节，发根到发梢）
    for _, f in ipairs(every) do
        if done[f.b] then last[f.b] = nil else
            M.flowSet(buddy, P, m, H, f)
            cnt = cnt + 1
        end
    end
    -- 1b. 分束短骨头（hairlock）：挂在第 3 节上，没设的帧跟着第 3 节走（相对第 3 节的朝向不变），所以按“相对第 3 节偏了多少”设：
    --     现在实际朝向 = 第 3 节这帧的朝向 × 上次设它时第 3 节朝向的逆 × 上次设的朝向，和想要的差过门槛才设（不占裙摆刘海的名额）。
    --     悬停时两三帧设一次，迎风快拍时几乎每帧都设
    P.flowPar = P.flowPar or {}
    for _, f in ipairs(rel) do
        if done[f.b] then last[f.b] = nil else
            local q = M.flowTarget(P, m, H, f)
            local pq, p, pthen = last[f.poseOf], last[f.b], P.flowPar[f.b]
            local need = true
            if pq and p and pthen then
                local cur = M.qmul(M.qmul(pq, { X = -pthen.X, Y = -pthen.Y, Z = -pthen.Z, W = pthen.W }), p)
                need = math.abs(q.X * cur.X + q.Y * cur.Y + q.Z * cur.Z + q.W * cur.W) < cosT
            end
            if need then
                M.flowPut(buddy, P, m, f.b, P.fname[f.b] or FName(f.b), q)
                P.flowPar[f.b] = pq
                cnt = cnt + 1
            end
        end
    end
    -- 2. 裙摆、刘海：偏了多少就补多少，偏得多的先补
    local want = P.flowWant or {}
    P.flowWant = want
    local nw = 0
    local function consider(name, fn, q)
        local p = last[name]
        local d = p and math.abs(q.X * p.X + q.Y * p.Y + q.Z * p.Z + q.W * p.W) or -1
        if d < cosT then
            nw = nw + 1
            local w = want[nw] or {}
            want[nw] = w
            w.d, w.name, w.fn, w.q = d, name, fn, q
        end
    end
    for _, f in ipairs(slow) do
        if done[f.b] then last[f.b] = nil else consider(f.b, P.fname[f.b] or FName(f.b), M.flowTarget(P, m, H, f)) end
    end
    if P.bangs and #P.bangs > 0 and m.bangs ~= false then
        local delta = M.bangDelta(buddy, P)
        if delta then
            for _, b in ipairs(P.bangs) do consider(b.b, b.fn, M.bangTarget(P, m, b, delta)) end
        end
    end
    -- 说话张嘴也算在每帧上限里（两根），剩下的给裙摆、刘海
    local mk = m.mouth ~= false and M.mouthNeed(P, m) or 0
    local cap = math.max(1, (m.flowPerFrame or 14) - mk)
    if nw > cap then
        for i = nw + 1, #want do want[i] = nil end
        table.sort(want, function(a, b) return a.d < b.d end)
    end
    for i = 1, math.min(nw, cap) do
        local w = want[i]
        M.flowPut(buddy, P, m, w.name, w.fn, w.q)
        cnt = cnt + 1
    end
    if mk > 0 then cnt = cnt + M.mouthStep(buddy, P, m, mk) end
    return cnt
end

-- 腿上的骨头（大腿、小腿、脚）：切换姿势时要一起动，不然膝盖会反折
function M.isLegBone(b)
    return (b:find("^thigh") or b:find("^shin") or b:find("^foot") or b:find("^leg_")) and true or false
end

-- 每帧调用：选姿势、切换中就把表里的骨头设一遍。返回这一帧已经设过的骨头 { 名字 = true }
-- 说话时抬起来做几个动作就行，不要一直举着；又说每次都一样、手心一直朝上很机械。
-- 所以每句话随机挑几个不同的手势（不同的手、掌心朝上 / 相对 / 朝下 / 摊开），每个摆的时间、歇的时间也随机，
-- 做一个、放下歇一会儿、再做下一个，一句话最多 gestureMax 个
M.GESTURES = { "talka", "talkb", "talkc", "talkd", "talke" }

-- 开口时排好这句话的手势：先伸一只手（a 或 c），再从剩下的里随机挑，不连着重复
function M.gesturePlan(P, m)
    local rnd = m.rand or math.random
    local have = {}
    for _, g in ipairs(M.GESTURES) do if P.lib.poses[g] then have[#have + 1] = g end end
    local plan, t = {}, 0
    local on, off = m.gestureEvery or 1.4, m.gestureRest or 1.4
    local first = {}
    for _, g in ipairs(have) do if g == "talka" or g == "talkc" then first[#first + 1] = g end end
    local prev
    for i = 1, math.min(m.gestureMax or 3, 9) do
        local pool = (i == 1 and #first > 0) and first or have
        local g
        for _ = 1, 6 do
            g = pool[math.floor(rnd() * #pool) + 1]
            if g ~= prev then break end
        end
        if not g then break end
        local dOn = on * (0.75 + 0.5 * rnd())
        local dOff = off * (0.6 + 0.8 * rnd())
        plan[#plan + 1] = { g = g, t0 = t, t1 = t + dOn }
        t, prev = t + dOn + dOff, g
    end
    return plan
end

-- 说话手势：现在该摆哪个（nil = 放下歇着）；不说话就清掉，下次开口重新排
function M.gestureStep(P, m)
    if not m.talkGesture or not m.talking then
        P.gPlan, P.gT = nil, 0
        return nil
    end
    if not P.gPlan then P.gPlan, P.gT = M.gesturePlan(P, m), 0 end
    P.gT = (P.gT or 0) + (m.dt or 1 / 60)
    for _, e in ipairs(P.gPlan) do
        if P.gT >= e.t0 and P.gT < e.t1 then return e.g end
    end
    return nil
end

-- 排查（PoseDebug=1，默认关）：实机站姿两只手掌心朝向不一样，Blender 里是对称的。
-- 每次姿势切换完、以及之后 1 秒，读回手臂各骨头在游戏里的实际朝向（组件空间），和该设的比，差多少度写进日志
M.DEBUG_BONES = { "arm_l", "arm_r", "forearm.L", "forearm.R", "hand.L", "hand.R" }
function M.poseDebug(buddy, P, m)
    if P.t < 1 then P.dbgN = nil return end
    P.dbgN = (P.dbgN or 0) + 1
    if P.dbgN ~= 1 and P.dbgN ~= 60 then return end
    local target = (P.to and P.lib.poses[P.to]) or {}
    local parts = {}
    for _, b in ipairs(M.DEBUG_BONES) do
        if P.rest[b] then
            local tq = target[b]
            tq = tq and { X = tq[1], Y = tq[2], Z = tq[3], W = tq[4] } or M.ID
            local want = M.qmul(tq, P.rest[b])
            local rot = U.call(buddy.comp, "GetBoneRotationByName", P.fname[b] or FName(b), 1)
            if rot then
                local got = M.rotToQuat(rot)
                local d = math.abs(want.X * got.X + want.Y * got.Y + want.Z * got.Z + want.W * got.W)
                parts[#parts + 1] = string.format("%s 差 %.1f° 实际(%.3f,%.3f,%.3f,%.3f) 应为(%.3f,%.3f,%.3f,%.3f)", b,
                    2 * math.deg(math.acos(math.min(1, d))), got.X, got.Y, got.Z, got.W, want.X, want.Y, want.Z, want.W)
            end
        end
    end
    U.log(string.format("姿势排查 %s 第%d帧：%s", tostring(P.to or "飞行"), P.dbgN, table.concat(parts, "；")))
end

local function isTalk(x) return type(x) == "string" and x:sub(1, 4) == "talk" end

function M.poseStep(buddy, P, m)
    local done = {}
    if not P then return done end
    local want = M.posePick(P, m.st, m.talking, m.act, m.force,
        { talkPose = m.talkPose, actPoses = m.actPoses, flyEnter = m.flyEnter, flyExit = m.flyExit,
          landStill = m.landStill, landLag = m.landLag, gesture = M.gestureStep(P, m) }) or false
    if want ~= P.to then
        -- 实机：飘着时自己的速度一会儿过 60 一会儿不过，悬停和飞行姿势来回切，双马尾一甩一甩、腿一会儿弯一会儿直。
        -- 按状态选出来的姿势要稳定 PoseHold 秒才换；小动作、说话、排查开关马上换
        if want ~= P.pend then P.pend, P.pendT = want, 0 end
        P.pendT = P.pendT + (m.dt or 1 / 60)
        -- 手“抬起来嗖一下又收回去”。说话时速度一会儿过快飞线一会儿不过，说话姿势马上进、过一会儿又被换掉，手就一抬一收。
        -- 所以说话姿势也要稳一小会儿才进（0.25 秒），离开说话姿势要稳 1.5 秒
        local now = (m.force and m.force ~= "") or (m.act and want == m.act)
        local hold = m.hold or 0.6
        -- 落地（从飞行回漂浮）多稳一会儿：刚停又走，不用腿收了又踢
        -- 说话手势之间换也只稳一小会儿；说完了要稳 1.5 秒才放下手
        if isTalk(want) then hold = math.min(hold, 0.25) elseif isTalk(P.to) then hold = math.max(hold, m.talkHold or 1.5) end
        -- 实测：停下后要等速度降到门槛以下、再稳 0.6 秒才开始收腿，身子早就转正了，看着腿慢半拍。落停只稳一小会儿
        if (P.to == false or P.to == "flyfast") and want and want ~= "flyfast" then hold = math.min(hold, m.landHold or 0.2) end
        if now or P.pendT >= hold then
            for _, b in ipairs(P.bones) do P.from[b] = P.cur[b] or M.ID end
            -- 起飞时“脚嗖一下就抬上去，然后就往前飞了”。进出飞行姿势（静止姿势 / flyfast）放慢：用 flyBlend 秒
            local fly = function(x) return x == false or x == "flyfast" end
            P.blendNow = (fly(want) ~= fly(P.to)) and math.max(m.blend or 0.45, m.flyBlend or 1.4) or (m.blend or 0.45)
            P.legFirst = fly(P.to) and not fly(want)   -- 落停：腿先垂下、身子后回正；起飞：身子先倾、腿后跟上
            U.log(string.format("姿势：%s → %s（速度 %d，%.1f 秒过去）", tostring(P.to or "飞行"), tostring(want or "飞行"),
                math.floor((m.st and m.st.speed) or 0), P.blendNow))
            P.to, P.t, P.pend = want, 0, nil
        end
    else
        P.pend = nil
    end
    if P.t >= 1 then return done end
    P.t = math.min(1, P.t + (m.dt or 1 / 60) / math.max(0.05, P.blendNow or m.blend or 0.45))
    -- 姿势表约 17 根骨头（含双马尾三节）。原来切换中每帧轮流设三分之一（每根隔两帧动一下）。
    -- 刚开始说话时“噔”一下——说话的手势一抬手就是切换，手臂、手指隔帧一跳。按卡顿规则改成切换中每帧全设
    -- （只在切换的零点几秒里，每帧多十来次引擎调用）
    local grp = nil
    local k = P.t * P.t * (3 - 2 * P.t)
    -- 前摇后摇（脚嗖一下抬上去就飞走了）：起飞时身子先倾、腿晚一点跟上；落停时腿先垂下、身子后回正。
    -- legLag 是晚的那部分晚多少（比例），不像一下子整个人折过去
    local lag = math.max(0, math.min(0.8, m.legLag or 0.35))
    local tl = math.max(0, math.min(1, (P.t - lag) / (1 - lag)))
    local kLate = tl * tl * (3 - 2 * tl)
    local kLeg, kBody = kLate, k
    if P.legFirst then
        -- 实测：落停时腿照常速垂、要 1.2 秒，身子的前倾（跟随的前倾弹簧）0.6 秒就回正了，看着是身子先回正。
        -- 落停时腿提前垂完（用前 1 - legLag 的时间），身子晚一点
        -- 实测：腿用前 65% 还是和身子转正差不多同时，再快点：前 40% 垂完
        local te = math.min(1, P.t / math.max(0.2, m.landLegFrac or 0.4))
        kLeg, kBody = te * te * (3 - 2 * te), kLate
    end
    local target = want and P.lib.poses[want] or {}
    for i, b in ipairs(P.bones) do
      if not grp or (i % 3) == grp then
        local tq = target[b]
        tq = tq and { X = tq[1], Y = tq[2], Z = tq[3], W = tq[4] } or M.ID
        -- 落停时膝盖像反折。大腿在游戏里叫 leg_l / leg_r，原来只认 thigh，大腿被当成身子晚动，
        -- 小腿先伸直、大腿还往后抬着，膝盖就反着弯了。大腿、小腿、脚必须同一个进度
        local q = M.slerp(P.from[b], tq, M.isLegBone(b) and kLeg or kBody)
        local same = M.qnear(P.from[b], tq)
        P.cur[b] = q
        local fl0 = P.flowOf and P.flowOf[b]
        if fl0 and (m.flowPerFrame or 14) > 0 then
            -- 飘荡骨头（双马尾、裙摆）这里只更新目标角度，由飘荡轮流去设（省引擎调用；
            -- 玩家说双马尾疯狂抖：原来这里设不带飘荡的角度、下一帧飘荡又设带飘荡的，来回跳）
            goto continue
        end
        -- 说话时疯狂摇头、有残影。说话时手势一个接一个，姿势一直在切换，这里隔两帧设一次头（不带“注意力”的偏转），
        -- 其余帧头由下面每帧设（带注意力），两个角度差到十几度，一帧一跳就成了残影。头（人形）和胸（呼吸）
        -- 这里只更新目标角度，统一由每帧那一处去设
        if (b == "head" and P.lib and buddy.bones and buddy.bones.head and m.part) or (b == "chest" and (m.breathDeg or 1) > 0) then
            goto continue
        end
        -- 这次切换里不动的骨头不设（省引擎调用）只在 skipSame 打开时做。实机：说完话切回站姿，一只胳膊停在比划的角度、
        -- 掌心朝前（父骨头动了，没重设的子骨头会跟着歪），所以默认全设，切换只有零点几秒，多几次调用可以接受
        if same and m.skipSame == true and not (buddy.bones and buddy.bones[b]) then goto continue end
        local base = M.qmul(q, P.rest[b])
        if buddy.bones and buddy.bones[b] and m.part then base = M.qmul(M.rotToQuat(M.poseSway(P, b, m.part(b))), base) end
        U.ok(buddy.comp, "SetBoneRotationByName", P.fname[b] or FName(b), M.quatToRot(base), 1)
        if b == "head" then buddy.headQ = base end
        done[b] = true
        ::continue::
      end
    end
    return done
end

-- 每帧调用：状态变了才放新的动作。act：待机小动作的代号（伸懒腰、挥手……有对应动作就放一次）
function M.update(buddy, st, talking, now, act)
    if not buddy or not U.valid(buddy.comp) or buddy.still or buddy.mode == "bones" then return end
    if buddy.oneShotUntil and now < buddy.oneShotUntil then return end
    buddy.oneShotUntil = nil
    if act and buddy.anims[act] and buddy.lastAct ~= act then
        buddy.lastAct = act
        local a = buddy.anims[act]
        if U.ok(buddy.comp, "PlayAnimation", a, false) then
            local len = tonumber(U.call(a, "GetPlayLength")) or 2
            buddy.oneShotUntil = now + math.max(0.3, len)
            buddy.cur = act
            return
        end
    end
    if not act then buddy.lastAct = nil end
    local key = M.pick(buddy.anims, M.stateOf(st, talking))
    if key and key ~= buddy.cur then
        if U.ok(buddy.comp, "PlayAnimation", buddy.anims[key], true) then buddy.cur = key end
    end
end

return M
