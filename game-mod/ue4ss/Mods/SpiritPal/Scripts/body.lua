-- 精灵的“身体”：在世界里生成一个无碰撞的 Actor，用引擎基础形状拼出小精灵造型，
-- 并挂点光源（和可选的 Niagara 拖尾）。所有调用都包在 pcall 里，单个部件失败不影响其它部件。
-- 只能在游戏线程调用。
local U = require("util")

local Body = {}
Body.__index = Body

local MESH = {
    sphere = { "/Engine/BasicShapes/Sphere.Sphere", "/Engine/EngineMeshes/Sphere.Sphere" },
    cone = { "/Engine/BasicShapes/Cone.Cone" },
    cylinder = { "/Engine/BasicShapes/Cylinder.Cylinder" },
    cube = { "/Engine/BasicShapes/Cube.Cube" },
}
local MATERIALS = {
    "/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial",
    "/Engine/EngineMaterials/DefaultMaterial.DefaultMaterial",
}
local COLOR_PARAMS = { "Color", "BaseColor", "Base Color", "Tint", "EmissiveColor" }

local function quatFromYaw(yawDeg)
    local h = math.rad(yawDeg) / 2
    return { X = 0, Y = 0, Z = math.sin(h), W = math.cos(h) }
end

local function firstMesh(kind)
    for _, p in ipairs(MESH[kind] or {}) do
        local m = U.load(p)
        if m then return m, p end
    end
    return nil
end

local function firstMaterial()
    for _, p in ipairs(MATERIALS) do
        local m = U.load(p)
        if m then return m, p end
    end
    return nil
end

-- 造型定义（相对 Actor 原点，单位 cm；基础形状直径 100cm，scale 0.1 = 10cm）
-- 面朝 +X。颜色键：body / wing / accent / dark / white
local PARTS = {
    { name = "head",   mesh = "sphere",   loc = { 0, 0, 6 },     rot = { 0, 0, 0 },   scale = { 0.17, 0.17, 0.165 }, color = "body" },
    { name = "hair",   mesh = "sphere",   loc = { -1.6, 0, 9.6 }, rot = { 0, 0, 0 },  scale = { 0.18, 0.185, 0.15 }, color = "hair" },
    { name = "pin",    mesh = "sphere",   loc = { 2, 7.6, 13 },  rot = { 0, 0, 0 },   scale = { 0.05, 0.05, 0.06 },  color = "accent", lamp = true },
    { name = "dress",  mesh = "cone",     loc = { 0, 0, -9 },    rot = { 0, 0, 0 },   scale = { 0.15, 0.15, 0.17 },  color = "accent" },
    { name = "lamp",   mesh = "sphere",   loc = { 0, 0, -19 },   rot = { 0, 0, 0 },   scale = { 0.075, 0.075, 0.075 }, color = "white", lamp = true },
    { name = "eyeL",   mesh = "sphere",   loc = { 7.4, -2.9, 7.5 }, rot = { 0, 0, 0 }, scale = { 0.022, 0.03, 0.04 }, color = "dark" },
    { name = "eyeR",   mesh = "sphere",   loc = { 7.4, 2.9, 7.5 },  rot = { 0, 0, 0 }, scale = { 0.022, 0.03, 0.04 }, color = "dark" },
    { name = "blushL", mesh = "sphere",   loc = { 6.6, -4.9, 4.6 }, rot = { 0, 0, 0 }, scale = { 0.012, 0.03, 0.016 }, color = "accent" },
    { name = "blushR", mesh = "sphere",   loc = { 6.6, 4.9, 4.6 },  rot = { 0, 0, 0 }, scale = { 0.012, 0.03, 0.016 }, color = "accent" },
    { name = "antL",   mesh = "cylinder", loc = { -1, -3.5, 19 },  rot = { 0, 0, -22 }, scale = { 0.008, 0.008, 0.09 }, color = "dark" },
    { name = "antR",   mesh = "cylinder", loc = { -1, 3.5, 19 },   rot = { 0, 0, 22 },  scale = { 0.008, 0.008, 0.09 }, color = "dark" },
    { name = "tipL",   mesh = "sphere",   loc = { -1, -5.3, 23.4 }, rot = { 0, 0, 0 }, scale = { 0.03, 0.03, 0.03 }, color = "wing" },
    { name = "tipR",   mesh = "sphere",   loc = { -1, 5.3, 23.4 },  rot = { 0, 0, 0 }, scale = { 0.03, 0.03, 0.03 }, color = "wing" },
    -- 翅膀：扁平椭球，挂在背后，roll 方向扇动（UE 的 Roll 正值让 +Y 一侧向下：上翅外端朝上呈 V 形，下翅外端朝下）
    { name = "wingUL", mesh = "sphere",   loc = { -7, -10, 4 },  rot = { 0, 0, 30 }, scale = { 0.012, 0.17, 0.11 }, color = "wing", wing = -1, upper = true },
    { name = "wingUR", mesh = "sphere",   loc = { -7, 10, 4 },   rot = { 0, 0, -30 },  scale = { 0.012, 0.17, 0.11 }, color = "wing", wing = 1, upper = true },
    { name = "wingLL", mesh = "sphere",   loc = { -6, -7.5, -6 }, rot = { 0, 0, -25 }, scale = { 0.01, 0.11, 0.07 }, color = "wing", wing = -1 },
    { name = "wingLR", mesh = "sphere",   loc = { -6, 7.5, -6 },  rot = { 0, 0, 25 }, scale = { 0.01, 0.11, 0.07 }, color = "wing", wing = 1 },
}
Body.PARTS = PARTS

function Body.new(cfg, skin)
    local self = setmetatable({ cfg = cfg, actor = nil, parts = {}, light = nil, trail = nil, hidden = false, skin = skin,
        colors = {
            body = cfg.BodyColor, wing = cfg.WingColor, accent = cfg.AccentColor,
            dark = { R = 0.03, G = 0.03, B = 0.05 }, white = { R = 1, G = 0.97, B = 0.8 },
            hair = cfg.HairColor or { R = 0.10, G = 0.16, B = 0.26 },
        }, report = {}, userColors = {} }, Body)
    self.baseColors = {}
    for k, c in pairs(self.colors) do self.baseColors[k] = c end
    self:_skinColors()
    return self
end

-- 阿萤用玩家的配色；其它形象用形象文件自带的颜色（配色只对阿萤生效，免得把纸鹤染成肉色）
function Body:_skinColors()
    local cols = {}
    for k, c in pairs(self.baseColors) do cols[k] = c end
    if self.skin and self.skin.colors then
        for k, c in pairs(self.skin.colors) do cols[k] = c end
    else
        for k, c in pairs(self.userColors) do cols[k] = c end
    end
    self.colors = cols
end

-- 换形象：销毁当前身体，下一帧按新形象重新生成
function Body:setSkin(skin)
    self:destroy()
    self.skin = skin
    self.report = {}
    self:_skinColors()
end

function Body:partDefs()
    return (self.skin and self.skin.parts) or PARTS
end

function Body:alive()
    return U.valid(self.actor)
end

local function rel(loc, rot, scale)
    return {
        Translation = { X = loc[1], Y = loc[2], Z = loc[3] },
        Rotation = { X = 0, Y = 0, Z = 0, W = 1 },
        Scale3D = { X = scale and scale[1] or 1, Y = scale and scale[2] or 1, Z = scale and scale[3] or 1 },
    }
end

function Body:_addComponent(classPath)
    local cls = U.find(classPath)
    if not cls then return nil, "class missing " .. classPath end
    local comp, err = U.call(self.actor, "AddComponentByClass", cls, false, rel({ 0, 0, 0 }), false)
    if not U.valid(comp) then return nil, "AddComponentByClass failed: " .. tostring(err) end
    return comp
end

function Body:_paint(comp, color, material)
    if not material or not color then return end
    local mid = U.call(comp, "CreateDynamicMaterialInstance", 0, material, FName("None"))
    if not U.valid(mid) then
        U.ok(comp, "SetMaterial", 0, material)
        return
    end
    local lc = { R = color.R, G = color.G, B = color.B, A = 1 }
    for _, p in ipairs(COLOR_PARAMS) do
        U.ok(mid, "SetVectorParameterValue", FName(p), lc)
    end
end

function Body:spawn(world, player)
    if self:alive() then return true end
    local statics = U.find("/Script/Engine.Default__GameplayStatics")
    local cls = U.find("/Script/Engine.StaticMeshActor")
    if not (statics and cls and U.valid(world)) then return false, "GameplayStatics/StaticMeshActor 不可用" end
    local loc = U.vec(player and player:K2_GetActorLocation()) or { X = 0, Y = 0, Z = 0 }
    loc.Z = loc.Z + 120
    local t = { Translation = loc, Rotation = quatFromYaw(0), Scale3D = { X = 1, Y = 1, Z = 1 } }
    -- 1 = AlwaysSpawn（忽略碰撞），1 = ScaleMethod 默认
    local actor, err = U.call(statics, "BeginDeferredActorSpawnFromClass", world, cls, t, 1, nil, 1)
    if not U.valid(actor) then return false, "生成失败: " .. tostring(err) end
    self.actor = actor
    self.world = world
    self.player = player     -- 虚幻模型借玩家角色身上的材质用（uebuddy.lua）
    U.ok(actor, "SetMobility", 2)              -- Movable，必须在完成生成前设置
    U.call(statics, "FinishSpawningActor", actor, t, 1)
    U.ok(actor, "SetActorEnableCollision", false)
    U.ok(actor, "SetActorTickEnabled", false)
    local root = U.field(actor, "StaticMeshComponent")
    if U.valid(root) then
        U.ok(root, "SetMobility", 2)
        U.ok(root, "SetCollisionEnabled", 0)
        U.ok(root, "SetCastShadow", false)
    end
    self:_build()
    return true
end

function Body:_build()
    self.lightScale = nil
    self.hdPartCount = nil
    self.hasHD = nil
    self.hdFoot = nil
    self.report.ue = nil
    local material = firstMaterial()
    self.report.material = material and "ok" or "missing"
    -- 虚幻打包的骨骼模型（BuddyAsset）：有就优先用，带自己的材质和动作（uebuddy.lua）
    self.ueBuddy = nil
    if type(self.cfg.BuddyAsset) == "string" and self.cfg.BuddyAsset ~= "" and self.cfg.BuddyAsset ~= "none" then
        local okp, buddy, pnote = pcall(function() return require("uebuddy").build(self, self.cfg) end)
        if okp and buddy then
            self.ueBuddy = buddy
            self.parts[#self.parts + 1] = { def = { name = "uebuddy", loc = { 0, 0, 0 }, rot = { 0, 0, 0 }, scale = { 1, 1, 1 } }, comp = buddy.comp, ue = true }
            self.report.override = "ok"
            self.report.ue = "ok"
            self.hasHD = true            -- 和高清模型一样：能落地走路、做小动作
            self.hdFoot = buddy.foot
            self.acts = nil
            self.lightScale = self.cfg.BuddyLightScale or 0   -- 自己的受光照材质，不要自带小灯
            U.log("虚幻模型 " .. self.cfg.BuddyAsset .. "：" .. tostring(pnote))
        else
            self.report.ue = tostring(okp and pnote or buddy)
            U.log("虚幻模型用不了，改用导入的模型：" .. self.report.ue)
        end
    end
    local override = self.cfg.BodyMeshOverride
    if self.report.ue ~= "ok" and type(override) == "string" and override ~= "" then
        local mesh = U.load(override)
        local comp = mesh and self:_addComponent("/Script/Engine.StaticMeshComponent")
        if comp and U.call(comp, "SetStaticMesh", mesh) ~= false then
            U.ok(comp, "SetCollisionEnabled", 0)
            local s = self.cfg.BodyOverrideScale or 1
            U.ok(comp, "SetRelativeScale3D", { X = s, Y = s, Z = s })
            self.parts[#self.parts + 1] = { def = { name = "override", loc = { 0, 0, 0 }, rot = { 0, 0, 0 }, scale = { s, s, s } }, comp = comp }
            self.report.override = "ok"
        else
            self.report.override = "加载失败: " .. override
            U.log("BodyMeshOverride 加载失败，改用默认外观: " .. override)
        end
    end
    if self.report.override ~= "ok" and self.skin and self.skin.hd and self.cfg.HDModel ~= false then
        local okh, comp, note, textured, hdParts, hdLit = pcall(function() return require("hdmesh").build(self, self.skin, self.world, self.cfg) end)
        if okh and comp then
            self.parts[#self.parts + 1] = { def = { name = "hd", loc = { 0, 0, 0 }, rot = { 0, 0, 0 }, scale = { 1, 1, 1 } }, comp = comp, hd = true }
            for _, pt in ipairs(hdParts or {}) do
                self.parts[#self.parts + 1] = { def = { name = "hd_" .. pt.role, loc = { 0, 0, 0 }, rot = { 0, 0, 0 }, scale = { 1, 1, 1 } },
                    comp = pt.comp, hdPart = pt.role, pivot = pt.pivot }
            end
            self.report.hd = "ok"
            self.hasHD = true
            local mz = require("hdmesh").lastMinZ
            self.hdFoot = mz and math.max(0, -mz) or nil
            self.acts = nil
            -- 高清模型离自带的点光太近容易照白、染色，调弱；用上受光照材质时整个关掉，让场景自己的光照它
            self.lightScale = hdLit and (self.cfg.HDLightScaleLit or 0) or (self.cfg.HDLightScale or 0.15)
            self.report.skin = self.skin.id
            U.log("高清模型 " .. tostring(self.skin.id) .. "：" .. tostring(note))
        else
            self.report.hd = tostring(okh and note or comp)
            U.log("高清模型 " .. tostring(self.skin.id) .. " 画不出来，改用小方块：" .. self.report.hd)
        end
    end
    if self.report.override ~= "ok" and self.report.hd ~= "ok" then
        local okParts, failed = 0, {}
        local defs = self:partDefs()
        if self.skin and #defs == 0 and not self.skin.voxel then defs = PARTS end   -- 只有高清版却画不出来：用阿萤顶上
        for _, def in ipairs(defs) do
            local mesh = firstMesh(def.mesh)
            local comp = mesh and self:_addComponent("/Script/Engine.StaticMeshComponent")
            if comp then
                U.ok(comp, "SetMobility", 2)
                U.call(comp, "SetStaticMesh", mesh)
                U.ok(comp, "SetCollisionEnabled", 0)
                U.ok(comp, "SetCastShadow", false)
                U.ok(comp, "SetGenerateOverlapEvents", false)
                self:_paint(comp, self.colors[def.color], material)
                self.parts[#self.parts + 1] = { def = def, comp = comp }
                okParts = okParts + 1
            else
                failed[#failed + 1] = def.name
            end
        end
        self.report.parts = okParts .. "/" .. #defs
        if #failed > 0 then U.log("部分部件生成失败: " .. table.concat(failed, ",")) end
        if self.skin and self.skin.voxel then self:_buildVoxels(material) end
        self.report.skin = self.skin and self.skin.id or "ayin"
    end

    if (self.cfg.LightIntensity or 0) > 0 and (self.lightScale or 1) > 0 then
        local light = self:_addComponent("/Script/Engine.PointLightComponent")
        if light then
            U.ok(light, "SetMobility", 2)
            U.ok(light, "SetIntensity", self.cfg.LightIntensity * (self.lightScale or 1))
            local c = self.cfg.LightColor
            if self.lightScale then c = self.cfg.HDLightColor or { R = 255, G = 250, B = 240 } end   -- 高清模型用白光，不把颜色染橙
            U.ok(light, "SetLightColor", { R = c.R / 255, G = c.G / 255, B = c.B / 255, A = 1 }, true)
            U.ok(light, "SetAttenuationRadius", self.cfg.LightRadius)
            U.ok(light, "SetCastShadows", false)
            U.ok(light, "K2_SetRelativeLocationAndRotation", { X = 0, Y = 0, Z = -12 }, { Pitch = 0, Yaw = 0, Roll = 0 }, false, {}, true)
            self.light = light
            self.report.light = "ok"
        else
            self.report.light = "missing"
        end
    end

    if type(self.cfg.TrailNiagara) == "string" and self.cfg.TrailNiagara ~= "" then
        local sys = U.load(self.cfg.TrailNiagara)
        local fx = sys and self:_addComponent("/Script/Niagara.NiagaraComponent")
        if fx then
            U.ok(fx, "SetAsset", sys, true)
            U.ok(fx, "Activate", true)
            self.trail = fx
            self.report.trail = "ok"
        else
            self.report.trail = "加载失败"
        end
    end
    self:applyTransforms(0, { X = 1, Y = 1, Z = 1 })
end

-- 体素模型：每种颜色一个“实例化网格”组件，几百个小方块也只占几个组件，每帧不增加任何调用
function Body:_buildVoxels(material)
    local vx = self.skin.voxel
    local cube = firstMesh("cube")
    if not cube then self.report.voxels = "cube missing"; return end
    local size = vx.size or 2.5
    local k = size / 100
    local total, mode = 0, "ism"
    for key, cells in pairs(vx.groups) do
        local ism = self:_addComponent("/Script/Engine.InstancedStaticMeshComponent")
        local okIsm = ism and U.call(ism, "SetStaticMesh", cube) ~= false
        if okIsm then
            U.ok(ism, "SetCollisionEnabled", 0)
            U.ok(ism, "SetCastShadow", false)
            self:_paint(ism, self.colors[key], material)
            local added = 0
            for i = 1, #cells - 2, 3 do
                local t = { Translation = { X = cells[i] * size, Y = cells[i + 1] * size, Z = cells[i + 2] * size },
                    Rotation = { X = 0, Y = 0, Z = 0, W = 1 }, Scale3D = { X = k, Y = k, Z = k } }
                local r = U.call(ism, "AddInstance", t, false)
                if r == nil and added == 0 then break end
                added = added + 1
            end
            if added > 0 then
                total = total + added
                self.parts[#self.parts + 1] = { def = { name = "voxel_" .. key, color = key, loc = { 0, 0, 0 }, rot = { 0, 0, 0 }, scale = { 1, 1, 1 } }, comp = ism, voxel = true }
            else
                okIsm = false
                U.ok(ism, "K2_DestroyComponent", ism)
            end
        end
        if not okIsm then
            -- 实例化组件不可用：退回成一个方块一个组件（最多 300 个，太多会影响性能）
            mode = "single"
            for i = 1, #cells - 2, 3 do
                if total >= 300 then break end
                local comp = self:_addComponent("/Script/Engine.StaticMeshComponent")
                if not comp then break end
                U.ok(comp, "SetMobility", 2)
                U.call(comp, "SetStaticMesh", cube)
                U.ok(comp, "SetCollisionEnabled", 0)
                U.ok(comp, "SetCastShadow", false)
                self:_paint(comp, self.colors[key], material)
                U.ok(comp, "K2_SetRelativeLocationAndRotation", { X = cells[i] * size, Y = cells[i + 1] * size, Z = cells[i + 2] * size },
                    { Pitch = 0, Yaw = 0, Roll = 0 }, false, {}, true)
                U.ok(comp, "SetRelativeScale3D", { X = k, Y = k, Z = k })
                self.parts[#self.parts + 1] = { def = { name = "voxel", color = key, loc = { 0, 0, 0 }, rot = { 0, 0, 0 }, scale = { k, k, k } }, comp = comp, voxel = true }
                total = total + 1
            end
        end
    end
    self.report.voxels = total .. "（" .. mode .. "）"
end

-- 换颜色（陪伴程序切换角色时会发来）
function Body:setColors(colors)
    for k, v in pairs(colors) do self.userColors[k] = v end
    if self.skin then return end
    for k, v in pairs(colors) do self.colors[k] = v end
    local material = firstMaterial()
    for _, p in ipairs(self.parts) do
        if p.def.color then self:_paint(p.comp, self.colors[p.def.color], material) end
    end
end

-- 旋转后部件本地 +Z 轴在父空间里的方向（虚幻 FRotationMatrix 的 Z 轴）
local function zAxis(pitch, yaw, roll)
    local sp, cp = math.sin(math.rad(pitch)), math.cos(math.rad(pitch))
    local sy, cy = math.sin(math.rad(yaw)), math.cos(math.rad(yaw))
    local sr, cr = math.sin(math.rad(roll)), math.cos(math.rad(roll))
    return -(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp
end
Body.zAxis = zAxis

-- 带 hinge 标记的部件：loc 是“根部”（本地 -Z 端），绕根部转动；返回部件中心位置
local function hingeCenter(d, pitch, yaw, roll)
    local half = d.scale[3] * 50
    local zx, zy, zz = zAxis(pitch, yaw, roll)
    return { X = d.loc[1] + zx * half, Y = d.loc[2] + zy * half, Z = d.loc[3] + zz * half }
end
Body.hingeCenter = hingeCenter

-- 高清模型整体的动作（像木头一样杵着）。它是一整块，没有能单独扇的翅膀，所以整体动：
--   自己的节奏（和扇翅无关，落肩、悬停时也一直在动）：呼吸缩放 ±HDBreath、上下浮动 ±HDBob cm、左右摇摆 ±HDSwayDeg 度、
--   前后点头一点点；扇翅越用力（飞得快）摇得越多一点；说话时的挤压叠在上面。t：秒，w：扇翅角度，hs：说话挤压
-- act：待机小动作的整体偏移（idleacts.lua），wgt 0~1 是它的权重
-- walk：落地走路 { w = 0~1 在地上的程度, step = 步子相位, mv = 0~1 走得多快 }
function Body.hdMotion(t, w, hs, cfg, act, wgt, walk)
    cfg = cfg or {}
    local breath = cfg.HDBreath or 0.03
    local bob = cfg.HDBob or 4
    local swayDeg = cfg.HDSwayDeg or 8
    local pi2 = 2 * math.pi
    local flap = math.min(1, math.abs(w or 0) / 40)          -- 0（落肩）~ 1（使劲扇）
    local b = math.sin(t * pi2 * 0.32)                        -- 呼吸：约 3 秒一次
    local roll = math.sin(t * pi2 * 0.23 + 1.3) * swayDeg * (0.75 + 0.5 * flap)
    local pitch = math.sin(t * pi2 * 0.17 + 0.4) * swayDeg * 0.35
    local z = math.sin(t * pi2 * (cfg.HDBobHz or 0.45) + 0.7) * bob * (0.8 + 0.4 * flap)
    local yaw, dsx, dsz = 0, 0, 0
    if cfg.HDYawDrift then
        -- 人形角色慢慢左右转一点身（两个正弦叠加，约 2.5 秒和 7 秒）
        yaw = (math.sin(t * pi2 * 0.4 + 0.2) * 0.6 + math.sin(t * pi2 * 0.14 + 1.9) * 0.4) * cfg.HDYawDrift
    end
    if walk and walk.w > 0 then
        -- 在地上：不再上下飘（脚要踩地），走起来一颠一颠、左右晃
        local mv = (walk.mv or 0) * walk.w
        z = z * (1 - walk.w) + math.abs(math.sin(walk.step or 0)) * (cfg.GroundBounce or 2.5) * mv
        roll = roll * (1 - 0.6 * walk.w) + math.sin(walk.step or 0) * (cfg.GroundWaddle or 6) * mv
        pitch = pitch * (1 - 0.6 * walk.w)
    end
    if act then
        wgt = wgt or 1
        pitch = pitch + (act.pitch or 0) * wgt
        roll = roll + (act.roll or 0) * wgt
        yaw = yaw + (act.yaw or 0) * wgt
        z = z + (act.z or 0) * wgt
        dsx, dsz = (act.sx or 0) * wgt, (act.sz or 0) * wgt
    end
    -- 欧拉角（俯仰 pitch 绕 Y，侧滚 roll 绕 X）→ 四元数，再在外面套一层转身（yaw 绕 Z）
    local hr, hp = math.rad(roll) / 2, math.rad(pitch) / 2
    local cr, sr, cp, sp = math.cos(hr), math.sin(hr), math.cos(hp), math.sin(hp)
    local q = { X = sr * cp, Y = cr * sp, Z = -sr * sp, W = cr * cp }
    if yaw ~= 0 then
        local hy = math.rad(yaw) / 2
        local zs, zw = math.sin(hy), math.cos(hy)
        q = { X = zw * q.X - zs * q.Y, Y = zw * q.Y + zs * q.X, Z = zw * q.Z + zs * q.W, W = zw * q.W - zs * q.Z }
    end
    hs = hs or { X = 1, Y = 1, Z = 1 }
    local function talk(v) return 1 + ((v or 1) - 1) * 0.6 end
    local k = 1 + b * breath
    return {
        Translation = { X = 0, Y = 0, Z = z },
        Rotation = q,
        Scale3D = { X = (k + dsx) * talk(hs.X), Y = (k + dsx) * talk(hs.Y), Z = (1 + b * breath * 1.3 + dsz) * talk(hs.Z) },
    }, roll, pitch
end

-- 拆块动：每个部件绕自己的关节转（角度，度）。t：秒，w：扇翅角度，hs：说话挤压，flap 0~1：飞得多快
-- 虚幻的转角：Pitch 绕左右轴（抬头为正）、Yaw 绕竖轴、Roll 绕前后轴（正值让右边 +Y 一侧往下）
-- act：待机小动作的部件偏移表（按 arm_l 或 arm 这样的名字），wgt 是权重
function Body.partMotion(role, t, w, hs, cfg, act, wgt, walk)
    cfg = cfg or {}
    local amp = cfg.HDPartAmp or 1
    local pi2 = 2 * math.pi
    local flap = math.min(1, math.abs(w or 0) / 40)
    local talk = hs and ((hs.Z or 1) - 1) or 0                  -- 说话挤压时为负
    local kind, sideCh = role:match("^(%a+)_([lr])$")
    kind = kind or role
    local side = sideCh == "l" and -1 or 1                       -- 左边 -1，右边 +1
    local p, y, r = 0, 0, 0
    if kind == "wing" then
        r = side * (w or 0) * (cfg.HDWingFlap or 0.9)            -- 和方块版翅膀一样扇
    elseif kind == "arm" and cfg.HumanLimbs then
        -- 人形角色：手不要绕肩膀画圈，只是自己轻轻上下飘，像在水里
        -- 跟着整体上下浮动的节奏（BobHz）轻轻上下，比身体慢四分之一拍，两手稍微错开一点，不机械
        local hz = cfg.BobHz or 0.55
        if cfg.HumanLayer then
            -- 分层漂浮：和身体起伏反着来（身体往上时手往里收、往下落，像被空气托着），±3.5°
            local ph = t * pi2 * (cfg.HDBobHz or 0.77) + 0.7
            r = -side * (3.5 * math.sin(ph + math.pi) + 0.6 * math.sin(t * pi2 * 0.13 + side))
        else
            r = -side * (3 + 3 * math.sin(t * pi2 * hz - 1.57 + (side > 0 and 0 or 0.5)) + 0.8 * math.sin(t * pi2 * 0.13 + side))
        end
    elseif kind == "leg" and cfg.HumanLimbs then
        -- 小腿也跟着浮动轻轻前后荡，再晚一点，左右错开
        local hz = cfg.BobHz or 0.55
        if cfg.HumanLayer then
            -- 分层漂浮：腿比身体慢约 0.45 秒跟上，±5°，两条腿稍微错开
            local bhz = cfg.HDBobHz or 0.77
            p = 5 * math.sin(t * pi2 * bhz + 0.7 - pi2 * bhz * 0.45 + (side > 0 and 0 or 0.4))
        else
            p = 2.5 * math.sin(t * pi2 * hz - 2.2 + (side > 0 and 0 or 0.6))
        end
    elseif kind == "arm" then
        local ph = side > 0 and 0 or math.pi                      -- 两只手一前一后
        p = math.sin(t * pi2 * 0.5 + ph) * (8 + 10 * flap)
        r = -side * (4 + 3 * math.sin(t * pi2 * 0.31) + 10 * flap)   -- 微微张开，飞得快张得多
    elseif kind == "leg" then
        local ph = side > 0 and 0 or math.pi
        p = math.sin(t * pi2 * 0.4 + ph) * (5 + 6 * flap)
    elseif kind == "head" then
        local hk = cfg.HeadIdleScale or 1
        p = math.sin(t * pi2 * 0.25) * 3 * hk - talk * 40         -- 说话时点头
        r = math.sin(t * pi2 * 0.18 + 0.8) * 5 * hk
        y = math.sin(t * pi2 * 0.11 + 2.1) * 6 * hk               -- 偶尔左右看看
    elseif kind == "skirt" and cfg.HumanFlow then
        -- 人形角色的裙摆每片自己飘（uebuddy.flowStep），总根不动
    elseif kind == "skirt" then
        r = math.sin(t * pi2 * 0.6 + 0.5) * 3
        p = math.sin(t * pi2 * 0.45) * 2 - 4 * flap               -- 飞快时裙摆往后飘
    elseif kind == "tail" then
        y = math.sin(t * pi2 * 0.7) * 14
        p = math.sin(t * pi2 * 0.35 + 1) * 4
    elseif kind == "ear" then
        r = side * (math.sin(t * pi2 * 0.3 + (side > 0 and 0 or 1.7)) * 5)
    elseif kind == "hair" then
        local ha = cfg.HDHairSway or 3                             -- 人形角色的双马尾摆得大一点（像被风吹）
        r = math.sin(t * pi2 * 0.4 + 1.2) * ha
        p = math.sin(t * pi2 * 0.27 + 0.3) * ha * 0.5 - 3 * flap
    end
    if walk and walk.w > 0 then
        -- 走路：两条腿一前一后迈，手反着摆，尾巴跟着甩
        local mv = (walk.mv or 0) * walk.w
        local st = math.sin((walk.step or 0) + (side > 0 and 0 or math.pi))
        if kind == "leg" then
            p = p * (1 - walk.w) + st * 28 * mv
        elseif kind == "arm" then
            p = p - st * 18 * mv
        elseif kind == "tail" then
            y = y + math.sin(walk.step or 0) * 12 * mv
        elseif kind == "wing" then
            r = r * (1 - 0.7 * walk.w)
        end
    end
    local a = act and (act[role] or act[kind])
    if a then
        wgt = wgt or 1
        p, y, r = p + (a.Pitch or 0) * wgt, y + (a.Yaw or 0) * wgt, r + (a.Roll or 0) * wgt
    end
    return { Pitch = p * amp, Yaw = y * amp, Roll = r * amp }
end

-- 每帧调用：翅膀角度、头部挤压
-- st：跟随的状态（站着不动多久、落肩、战斗），决定什么时候适合做小动作
function Body:applyTransforms(wing, headScale, glow, dt, st)
    self.hdTime = (self.hdTime or 0) + (dt or 1 / 60)
    self.hdFrame = (self.hdFrame or 0) + 1
    if self.hdPartCount == nil then
        local n = 0
        for _, p in ipairs(self.parts) do if p.hdPart then n = n + 1 end end
        self.hdPartCount = n
    end
    local walk = nil
    if st and (st.walk or 0) > 0 then
        walk = { w = st.walk, step = st.step or 0, mv = math.min(1, (st.speed or 0) / 90) }
    end
    -- 待机小动作：平静时（没在使劲扇翅飞、没在说话）隔一阵做一个；纯 Lua 计算，不多调引擎
    local actBody, actParts, actW, actKey, talking
    if self.hdPartCount > 0 or self.hasHD then
        if self.acts == nil then
            local roles = {}
            for _, p in ipairs(self.parts) do if p.hdPart then roles[#roles + 1] = p.hdPart end end
            if self.ueBuddy and self.ueBuddy.roles then
                for _, r in ipairs(self.ueBuddy.roles) do roles[#roles + 1] = r end
            end
            local IA = require("idleacts")
            local acfg = self.cfg
            if self.ueBuddy and self.ueBuddy.mode == "anim" then
                -- 虚幻模型放动作资源时：只做有对应动作的小动作（伸懒腰、挥手……要在虚幻里做好）
                local only = {}
                for _, k in ipairs(IA.ORDER) do if self.ueBuddy.anims[k] then only[#only + 1] = k end end
                acfg = setmetatable({ HDActs = only }, { __index = self.cfg })
            end
            if self.ueBuddy and self.ueBuddy.poses and (self.cfg.HumanActPoses or 0) <= 0 then
                -- 人形角色（一个待机姿势做好就行）：不做挥手、伸懒腰、转圈这些，只留东张西望
                local list = { table.unpack(self.cfg.HumanIdleActs or { "look" }) }
                -- 有鼻涕泡和 Zzz 的模型（yolumo），站久了会打瞌睡（DozeAfter 秒都没事干才打，一次 DozeDur 秒）
                if self.ueBuddy.doze and (self.cfg.DozeFx or 1) > 0 then list[#list + 1] = "doze" end
                -- DozeAfter、DozeDur 每次现读 cfg，settings.txt 里改了马上生效
                acfg = IA.actCfg(acfg, list, self.cfg, self.ueBuddy.doze ~= nil)
            end
            self.acts = IA.new(acfg, IA.hasFrom(roles))
        end
        talking = headScale and math.abs((headScale.Z or 1) - 1) > 0.02
        -- 站着不动或落在肩上、不在战斗、不在说话时才做
        local calm = not talking
        if st then
            calm = calm and ((st.idle or 0) > 0.6 or (st.perch or 0) > 0.5) and (st.combat or 0) < 0.2
                and (st.speed or 0) < 40
        end
        local key
        actBody, actParts, key, actW = self.acts:update(dt or 1 / 60, calm)
        actKey = key
        if key and key ~= self.actLogged then
            self.actLogged = key
            U.log("小动作：" .. tostring(require("idleacts").CLIPS[key].name))
        elseif not key then
            self.actLogged = nil
        end
        if self.ueBuddy then
            -- 放动作资源时：状态变了才换动作，平时不调引擎
            require("uebuddy").update(self.ueBuddy, st, talking, self.hdTime, key)
        end
    end
    if self.ueBuddy and self.ueBuddy.mode == "bones" and self.cfg.HDAnimate ~= false then
        -- 转骨头：和导入模型的部件一样的算法，每帧整体 1 次 + 骨头轮流
        local t_ = self.hdTime or 0
        -- 有关键姿势表（人形角色）而且表里有这个小动作：手脚由姿势表摆，不再叠小动作原来的部件转角（那是给小动物模型调的）
        local P = self.ueBuddy.poses
        local partsAct = actParts
        if P and actKey and P.lib.poses[actKey] then partsAct = nil end
        -- 人形角色：手跟着翅膀扇的幅度一抖一抖，像机器人；说话时整个人跟着头部挤压一跳一跳。
        -- 她没有翅膀：不拿扇翅角度和头部挤压驱动，整体摇摆减半，手脚只做慢慢的轻摆，双马尾摆得明显一点
        local wingM, hsM, cfgM = wing, headScale, self.cfg
        if P then
            wingM, hsM = 0, nil
            if not self.humanCfg or self.humanCfgOf ~= self.cfg then
                self.humanCfgOf = self.cfg
                self.humanCfg = setmetatable({}, { __index = self.cfg })
            end
            cfgM = self.humanCfg
            -- 每帧重算（settings.txt 实时改了也跟得上）
            cfgM.HDSwayDeg = (self.cfg.HDSwayDeg or 8) * (self.cfg.HumanSwayScale or 0.5)
            -- 有飘荡骨头（双马尾每节、裙摆每片单独摆）时，总根就不再摆：子骨头是按绝对朝向设的，总根再转会一跳一跳
            local flowing = P.flow and #P.flow > 0 and (self.cfg.HumanFlowPerFrame or 14) > 0
            cfgM.HumanFlow = flowing
            cfgM.HDHairSway = flowing and 0 or (self.cfg.HumanHairSway or 8)
            cfgM.HumanLimbs = true
            -- 像洋娃娃。整个模型一胀一缩的“呼吸”像充气娃娃，人形角色改成胸口起伏（uebuddy.breathStep）；
            -- 头按正弦慢慢摇也像假人，收小到三成，主要靠“注意力”（看一处、停住、很快转向下一处，uebuddy.attention）
            cfgM.HDBreath = self.cfg.HumanBodyBreath or 0
            cfgM.HeadIdleScale = (self.cfg.HumanAttention or 1) > 0 and (self.cfg.HumanHeadIdleScale or 0.3) or 1
            cfgM.HDBob = (self.cfg.HDBob or 4) * (self.cfg.HumanBobScale or 0.35)
            cfgM.HDBobHz, cfgM.HDYawDrift, cfgM.HumanLayer = nil, nil, nil
            if (self.cfg.HumanFloatLayer or 1) > 0 then
                -- 分层漂浮的快层（参考数字生命）：身体约 1.3 秒一次上下 ±3% 身高；手和身体反着来，腿慢半拍；
                -- 整体摇摆收小，加一点慢慢的左右转身（±4°）
                local h = 43 * (self.cfg.BuddyScale or 1)
                cfgM.HumanLayer = true
                cfgM.HDBob = h * (self.cfg.HumanFastBob or 0.03)
                cfgM.HDBobHz = self.cfg.HumanFastBobHz or 0.77
                cfgM.HDYawDrift = self.cfg.HumanYawDrift or 4
                cfgM.HDSwayDeg = (self.cfg.HDSwayDeg or 8) * (self.cfg.HumanLayerSwayScale or 0.25)
            end
        end
        require("uebuddy").pose(self.ueBuddy, {
            body = (Body.hdMotion(t_, wingM, hsM, cfgM, actBody, actW, walk)),
            part = function(role)
                local r = Body.partMotion(role, t_, wingM, hsM, cfgM, partsAct, actW, walk)
                -- 人形角色看一眼角色或镜头：身体只转一点，头补上剩下的（follow.lua 算好的 glanceHead）
                if P and role == "head" and st and st.glanceHead and st.glanceHead ~= 0 then
                    r.Yaw = r.Yaw + st.glanceHead
                end
                return r
            end,
            -- 实机：说话时头部挤压一跳一跳，拿它判断“在说话”会每 0.1 秒变一次，说话姿势一直摆不出来；用跟随状态里的说话标记
            frame = self.hdFrame, dt = dt, st = st, talking = (function() if st and st.talking ~= nil then return st.talking end return talking end)(),  -- 原来 st.talking 为 false 时会落回会抖的 talking
            act = actKey, blend = self.cfg.PoseBlend, force = self.cfg.PoseForce,
            hold = self.cfg.PoseHold, t = t_, flyBlend = self.cfg.PoseFlyBlend, legLag = self.cfg.PoseLegLag,
            flyEnter = self.cfg.HumanFlyEnter, flyExit = self.cfg.HumanFlyExit, landStill = self.cfg.HumanLandStill, landLag = self.cfg.HumanLandLag, hairWind = self.cfg.HairWind, hairWindMul = self.cfg.HairWindMul, hairFlapHz = self.cfg.HairFlapHz,
            hairFlapDeg = self.cfg.HairFlapDeg, hairHz = self.cfg.HairSpringHz, hairDamp = self.cfg.HairSpringDamp, skirtWind = self.cfg.SkirtWind, skirtWindDeg = self.cfg.SkirtWindDeg,
            skirtFlapDeg = self.cfg.SkirtFlapDeg, skirtWindMax = self.cfg.SkirtWindMaxDeg, blink = self.cfg.HumanBlink, blinkEvery = self.cfg.BlinkEvery, blinkTime = self.cfg.BlinkTime, blinkAxis = self.cfg.BlinkAxis, blinkTalkMul = self.cfg.BlinkTalkMul, glanceHead = st and st.glanceHead, blinkClosed = self.cfg.BlinkClosed,
            dozeFx = self.cfg.DozeFx, dozeDur = self.cfg.DozeDur, bubbleHz = self.cfg.BubbleHz, zzzYawSign = self.cfg.ZzzYawSign,
            actU = (actKey and self.acts and self.acts.cur == actKey) and self.acts:progress() or nil,
            rotor = self.cfg.Rotor, rotorHz = self.cfg.RotorHz, rotorFastHz = self.cfg.RotorFastHz, rotorDozeHz = self.cfg.RotorDozeHz, rotorTau = self.cfg.RotorTau, rotorAxis = self.cfg.RotorAxis,
            bangs = (self.cfg.HumanBangs or 1) > 0, bangAmp = self.cfg.HumanBangAmp, bangSign = self.cfg.HumanBangSign,
            mouth = (self.cfg.HumanMouth or 1) > 0, mouthAmp = self.cfg.HumanMouthAmp, skirtSway = self.cfg.SkirtSwayDeg, hairWaveLag = self.cfg.HairWaveLag, hairWindMax = self.cfg.HairWindMax, hairInertia = self.cfg.HairInertia, hairInertiaHz = self.cfg.HairInertiaHz, hairInertiaDamp = self.cfg.HairInertiaDamp,
            nod = st and st.nod, nodDeg = self.cfg.HumanNodDeg, attention = self.cfg.HumanAttention, attnYaw = self.cfg.HumanAttnYaw, attnAwayChance = self.cfg.HumanAttnAway, breathDeg = self.cfg.HumanBreathDeg, gaze = self.cfg.HumanGaze, headScale = self.cfg.HumanHeadScale,
            eyesClosed = (actKey == "doze") or (self.cfg.PoseForce == "doze"), flowPerFrame = self.cfg.HumanFlowPerFrame, flowStepDeg = self.cfg.HumanFlowStepDeg, flowAmp = self.cfg.HumanFlowAmp, bobHz = cfgM.HumanLayer and cfgM.HDBobHz or nil, talkPose = (self.cfg.HumanTalkPose or 0) > 0, talkGesture = (self.cfg.HumanTalkGesture or 0) > 0, gestureEvery = self.cfg.HumanGestureEvery, gestureRest = self.cfg.HumanGestureRest, skipSame = (self.cfg.PoseSkipSame or 0) > 0, gestureMax = self.cfg.HumanGestureMax, actPoses = (self.cfg.HumanActPoses or 0) > 0, flowDebug = (self.cfg.HumanFlowDebug or 0) > 0, poseDebug = (self.cfg.PoseDebug or 0) > 0,
        })
    end
    for pi_, p in ipairs(self.parts) do
        local d = p.def
        if p.hd then
            if U.valid(p.comp) and self.cfg.HDAnimate ~= false then
                local h = Body.hdMotion(self.hdTime or 0, wing, headScale, self.cfg, actBody, actW, walk)
                U.ok(p.comp, "K2_SetRelativeTransform", h, false, {}, true)   -- 每帧 1 次引擎调用
            end
            goto continue
        end
        if p.hdPart then
            -- 部件多的时候隔一帧动一半（摆动很慢，看不出来），每帧引擎调用不会翻倍
            if U.valid(p.comp) and self.cfg.HDAnimate ~= false then
                p.slot = p.slot or (pi_ % 2)
                if self.hdPartCount <= 2 or (self.hdFrame % 2) == p.slot then
                    local rot = Body.partMotion(p.hdPart, self.hdTime or 0, wing, headScale, self.cfg, actParts, actW, walk)
                    U.ok(p.comp, "K2_SetRelativeLocationAndRotation", p.pivot, rot, false, {}, true)
                end
            end
            goto continue
        end
        if p.voxel or p.ue then goto continue end
        -- 静态部件（眼睛、触角等）只摆一次，省掉每帧的引擎调用
        local squash = d.squash or d.name == "head" or d.name == "dress" or d.name == "hair"
        local animated = d.wing or d.lamp or squash
        if U.valid(p.comp) and (animated or not p.placed) then
            p.placed = true
            local roll = d.rot[3]
            if d.wing then
                local amp = d.upper and 1 or 0.75
                roll = roll + d.wing * wing * amp
            end
            if d.hinge then
                -- 绕根部扇动：位置和角度一次设好，和普通翅膀一样每帧一次调用
                p.locSet = true
                U.ok(p.comp, "K2_SetRelativeLocationAndRotation", hingeCenter(d, d.rot[1], d.rot[2], roll),
                    { Pitch = d.rot[1], Yaw = d.rot[2], Roll = roll }, false, {}, true)
            elseif not p.locSet then
                p.locSet = true
                U.ok(p.comp, "K2_SetRelativeLocationAndRotation",
                    { X = d.loc[1], Y = d.loc[2], Z = d.loc[3] },
                    { Pitch = d.rot[1], Yaw = d.rot[2], Roll = roll }, false, {}, true)
            elseif d.wing then
                -- 翅膀每帧只改角度（位置、大小不变），少调用引擎
                U.ok(p.comp, "K2_SetRelativeRotation", { Pitch = d.rot[1], Yaw = d.rot[2], Roll = roll }, false, {}, true)
            end
            if d.wing and p.scaleSet then goto continue end
            p.scaleSet = true
            local sx, sy, sz = d.scale[1], d.scale[2], d.scale[3]
            if squash then
                sx, sy, sz = sx * headScale.X, sy * headScale.Y, sz * headScale.Z
            elseif d.lamp and glow then
                local k = 0.85 + glow * 0.3
                sx, sy, sz = sx * k, sy * k, sz * k
            end
            U.ok(p.comp, "SetRelativeScale3D", { X = sx, Y = sy, Z = sz })
        end
        ::continue::
    end
    if glow and U.valid(self.light) then
        U.ok(self.light, "SetIntensity", (self.cfg.LightIntensity or 0) * (self.lightScale or 1) * (0.55 + glow * 0.6))
    end
end

-- 给“落地走路检查”日志看：高清模型画没画出来（只在写日志时调，平时不调）
function Body:renderNote()
    if not self:alive() then return "精灵不在" end
    local out = {}
    local rr = U.call(self.actor, "WasRecentlyRendered", 0.2)
    out[#out + 1] = "最近画出来了 " .. tostring(rr)
    local sc = U.vec(U.call(self.actor, "GetActorScale3D"))
    if sc then out[#out + 1] = string.format("精灵缩放 %.2f", sc.X) end
    for _, p in ipairs(self.parts) do
        if p.hd and U.valid(p.comp) then
            local loc = U.vec(U.call(p.comp, "K2_GetComponentLocation"))
            local b = U.field(p.comp, "Bounds")
            local o = b and U.vec(U.field(b, "Origin"))
            local e = b and U.vec(U.field(b, "BoxExtent"))
            if not (o and e) then
                -- Bounds 读不出来时用 GetActorBounds（出参用表接）
                local oo, ee = {}, {}
                pcall(function() self.actor:GetActorBounds(false, oo, ee, false) end)
                o, e = U.vec(oo), U.vec(ee)
            end
            out[#out + 1] = string.format("模型位置 %s，包围盒中心 %s 半边长 %s，可见 %s，游戏里隐藏 %s，组件缩放 %s",
                loc and string.format("(%.0f, %.0f, %.0f)", loc.X, loc.Y, loc.Z) or "?",
                o and string.format("(%.0f, %.0f, %.0f)", o.X, o.Y, o.Z) or "?",
                e and string.format("(%.0f, %.0f, %.0f)", e.X, e.Y, e.Z) or "?",
                tostring(U.call(p.comp, "IsVisible")), tostring(U.field(p.comp, "bHiddenInGame")),
                tostring(U.vec(U.call(p.comp, "GetComponentScale")) and string.format("%.2f", U.vec(U.call(p.comp, "GetComponentScale")).Z) or "?"))
            break
        end
    end
    return table.concat(out, "，")
end

function Body:place(pos, yaw, pitch, roll, scale, teleport)
    if not self:alive() then return end
    U.ok(self.actor, "K2_SetActorLocationAndRotation", pos, { Pitch = pitch, Yaw = yaw, Roll = roll }, false, {}, teleport == true)
    if scale then U.ok(self.actor, "SetActorScale3D", { X = scale, Y = scale, Z = scale }) end
end

function Body:setHidden(h)
    if not self:alive() or self.hidden == h then return end
    self.hidden = h
    U.ok(self.actor, "SetActorHiddenInGame", h)
end

function Body:destroy()
    if self:alive() and not U.ok(self.actor, "K2_DestroyActor") then
        U.log("精灵销毁失败，先藏起来")
        U.ok(self.actor, "SetActorHiddenInGame", true)
    end
    self.actor, self.parts, self.light, self.trail = nil, {}, nil, nil
end

return Body
