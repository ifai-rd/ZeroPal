-- 高清模型：把设置页导入时存下的 .spm 网格文件（原模型的三角形 + 贴图）直接画进游戏，不再拼小方块。
-- 用的是游戏自带的“程序生成网格”组件（ProceduralMeshComponent）和“运行时读图片”（ImportFileAsTexture2D），
-- 在实机上检查过两样都有。只在生成精灵时跑一次，平时每帧不多一次引擎调用。
--
-- .spm 格式见 companion/spiritpal/skins.py 的 export_hd：
--   "SPM1" u32 段数；每段：u32 顶点数 u32 三角形数 u16 名字长度 + 贴图文件名，
--   顶点 × 8 个 f32（位置 xyz、法线 xyz、uv），三角形 × 3 个 u32
local U = require("util")

local M = {}

M.MAX_TRIS = 60000
M.MAX_SECTIONS = 16

-- 能贴图片的材质，按顺序试，第一个真把贴图挂上的就用它：
--   1. 受光照的（有明暗，和游戏场景融在一起）：Paper2D 的精灵材质（游戏没带 Paper2D 就没有），再在游戏自己已加载的材质里找
--      “不透明 / 遮罩、受光照、有一个底色贴图参数”的通用材质；
--   2. 都没有才用不受光照的 Widget3DPassThrough（颜色原样，但在亮处会显得发白，实机就是这样）。
M.LIT = {
    { "/Paper2D/DefaultLitSpriteMaterial.DefaultLitSpriteMaterial", "SpriteTexture" },
}
M.UNLIT = {
    -- 不要用 Widget3DPassThrough_Opaque：实机试过，贴图不显示，整只纯黑剪影
    { "/Engine/EngineMaterials/Widget3DPassThrough.Widget3DPassThrough", "SlateUI" },
    { "/Paper2D/MaskedUnlitSpriteMaterial.MaskedUnlitSpriteMaterial", "SpriteTexture" },
}
-- 游戏材质里“底色贴图”参数常见的名字（只试这些，免得把颜色贴进法线、粗糙度之类的参数）
M.BASE_PARAMS = { "BaseColor", "Base Color", "BaseColorTexture", "BaseColorMap", "BaseColor_Texture", "Albedo",
    "AlbedoTexture", "Diffuse", "DiffuseTexture", "DiffuseMap", "Base_Color", "BaseTexture", "Tex_BaseColor",
    "T_BaseColor", "ColorTexture", "MainTex", "Texture" }
-- 名字里有这些的材质不用（地形、植被、水、头发眼睛、贴花、界面、后处理之类要特殊网格或会很怪）
M.SKIP_WORDS = { "landscape", "terrain", "foliage", "grass", "tree", "water", "ocean", "sky", "cloud", "hair", "eye",
    "decal", "ui", "widget", "hud", "post", "pp_", "font", "text", "particle", "fx", "niagara", "cascade", "volume",
    "fog", "glass", "translucent", "skin", "debug", "editor", "preview", "wireframe",
    "basepbr" }   -- BasePBR：实机读得到 BaseColor 参数，但贴图不参与出色，整只纯白
M.BAD_BASE_WORDS = { "environment", "env_", "statue", "moss", "rock", "stone", "cliff", "ground", "wall", "blend", "layer" }
M.MAX_SCAN = 400       -- 最多看多少个已加载的材质
M.MAX_TRY = 30         -- 最多真去试多少个

local function lower(s) return type(s) == "string" and s:lower() or "" end

local function skipName(name)
    local n = lower(name)
    for _, w in ipairs(M.SKIP_WORDS) do
        if n:find(w, 1, true) then return true end
    end
    return false
end

-- 在游戏已加载的材质里挑候选：表面材质、不透明或遮罩、默认受光照模型；名字像“通用 / 母材质”的排前面
function M.scanLit()
    if M._scanned then return M._scanned end
    local out = {}
    M._scanned = out
    if type(FindAllOf) ~= "function" then return out end
    local ok, all = pcall(FindAllOf, "Material")
    if not ok or type(all) ~= "table" then return out end
    local scored = {}
    for i, m in ipairs(all) do
        if i > M.MAX_SCAN then break end
        if U.valid(m) then
            local path = U.str(U.call(m, "GetFullName")) or ""
            local domain = tonumber(U.field(m, "MaterialDomain")) or 0
            local blend = tonumber(U.field(m, "BlendMode")) or 0
            local shading = tonumber(U.field(m, "ShadingModel"))
            if domain == 0 and (blend == 0 or blend == 1) and (shading == nil or shading == 1)
                and path:find("/Game/", 1, true) and not skipName(path) then
                local n = lower(path)
                local score = 0
                for _, w in ipairs({ "master", "base", "standard", "std", "prop", "general", "common", "opaque", "simple", "default" }) do
                    if n:find(w, 1, true) then score = score + 1 end
                end
                scored[#scored + 1] = { m = m, path = path, score = score }
            end
        end
    end
    table.sort(scored, function(a, b) if a.score ~= b.score then return a.score > b.score end return a.path < b.path end)
    for i = 1, math.min(#scored, M.MAX_TRY) do out[#out + 1] = scored[i] end
    return out
end

-- 烘明暗前的原色贴图：x_0.png → x_0_raw.png（和 companion/spiritpal/skins.py 的 raw_texture_name 相同）
-- 这个受光照材质要不要用红蓝对调的贴图。实机：HLOD 的 FlattenMaterial 红蓝是反的（要对调），
-- Approximate_L1_xxx（近似网格 HLOD）是正的（对调了反而变橙）。HDLitSwapRB：true / false 强制，"auto"（默认）按名字
function M.swapRB(path, cfg)
    local v = cfg and cfg.HDLitSwapRB
    if v == nil then v = true end   -- 实机三种 HLOD 材质对调后都最接近原色，默认对调
    if v == true or v == false then return v end
    local n = lower(path)
    if n:find("approximate", 1, true) then return false end
    return n:find("flatten", 1, true) ~= nil
end

-- swapRB：红蓝对调的那份 x_0_rawbgr.png
function M.rawName(file, swapRB)
    if type(file) ~= "string" then return nil end
    local suf = swapRB and "_rawbgr" or "_raw"
    local stem, ext = file:match("^(.*)%.([^.]+)$")
    if stem then return stem .. suf .. "." .. ext end
    return file .. suf
end

-- 参数名像“底色贴图”的（不分大小写）
M.BASE_WORDS = { "basecolor", "base color", "base_color", "albedo", "diffuse", "maintex", "colortex", "colormap", "bc" }
-- 游戏里现成贴图的名字结尾像底色图的（T_Xxx_D、_BC、_Albedo、_BaseColor……）
M.BASE_TEX_SUFFIX = { "_d", "_bc", "_b", "_albedo", "_basecolor", "_diffuse", "_diff", "_col", "_color", "_c" }
-- 其它贴图参数：换成中性的引擎贴图，免得原材质的法线、自发光图按我们的贴图坐标印在模型身上
M.NEUTRAL = {
    { words = { "normal", "nrm", "_n" }, tex = "/Engine/EngineMaterials/FlatNormal.FlatNormal" },
    { words = { "emissive", "emit", "glow" }, tex = "/Engine/EngineResources/Black.Black" },
}

local function looksBase(param, texName)
    local p = lower(param)
    for _, w in ipairs(M.BASE_WORDS) do
        if p == w or p:find(w, 1, true) and w ~= "bc" then return true end
    end
    if p == "bc" or p:match("^bc[_ ]") or p:match("[_ ]bc$") then return true end
    local t = lower(texName)
    for _, suf in ipairs(M.BASE_TEX_SUFFIX) do
        if #t > #suf and t:sub(-#suf) == suf and (p:find("color", 1, true) or p:find("tex", 1, true) or p == "") then return true end
    end
    return false
end

-- 读材质实例自己记着的贴图参数（名字是材质里真有的，比按常见名字瞎猜准）：返回 { {name=, tex=物体, texName=} }
function M.micTextures(mic)
    local out = {}
    local arr = U.field(mic, "TextureParameterValues")
    if arr == nil then return out end
    local n = 0
    local okn, num = pcall(function() return arr:GetArrayNum() end)
    if okn and tonumber(num) then n = tonumber(num) elseif type(arr) == "table" then n = #arr end
    for i = 1, math.min(n, 24) do
        local e = U.field(arr, i)
        if e ~= nil then
            local info = U.field(e, "ParameterInfo")
            local name = U.str(info and U.field(info, "Name"))
            local tex = U.field(e, "ParameterValue")
            if name and name ~= "" then
                local tn = U.valid(tex) and (U.str(U.call(tex, "GetName")) or "") or ""
                out[#out + 1] = { name = name, tex = tex, texName = tn }
            end
        end
    end
    return out
end

-- 读材质实例自己记着的数值参数：返回 { {name=, value=} }
function M.micScalars(mic)
    local out = {}
    local arr = U.field(mic, "ScalarParameterValues")
    if arr == nil then return out end
    local n = 0
    local okn, num = pcall(function() return arr:GetArrayNum() end)
    if okn and tonumber(num) then n = tonumber(num) elseif type(arr) == "table" then n = #arr end
    for i = 1, math.min(n, 40) do
        local e = U.field(arr, i)
        local info = e ~= nil and U.field(e, "ParameterInfo") or nil
        local name = U.str(info and U.field(info, "Name"))
        if name and name ~= "" then out[#out + 1] = { name = name, value = tonumber(U.field(e, "ParameterValue")) } end
    end
    return out
end

-- 读材质实例记着的颜色参数（连同父材质实例往上找 3 层）：返回 { {name=, value={R,G,B,A}} }
function M.micVectors(mic)
    local out, seen = {}, {}
    local m, up = mic, 0
    while U.valid(m) and up <= 3 do
        local arr = U.field(m, "VectorParameterValues")
        if arr ~= nil then
            local n = 0
            local okn, num = pcall(function() return arr:GetArrayNum() end)
            if okn and tonumber(num) then n = tonumber(num) elseif type(arr) == "table" then n = #arr end
            for i = 1, math.min(n, 24) do
                local e = U.field(arr, i)
                local info = e ~= nil and U.field(e, "ParameterInfo") or nil
                local name = U.str(info and U.field(info, "Name"))
                if name and name ~= "" and not seen[name] then
                    seen[name] = true
                    local v = U.field(e, "ParameterValue")
                    local function c(k) return tonumber(v and U.field(v, k)) or 0 end
                    out[#out + 1] = { name = name, value = { c("R"), c("G"), c("B"), c("A") } }
                end
            end
        end
        m, up = U.field(m, "Parent"), up + 1
    end
    return out
end

-- 场景材质里“按离地高度 / 地形混色”的开关：实机落到地上整只变鲜绿（像混进了草地颜色），这些数值清零
M.BLEND_WORDS = { "rvt", "virtualtexture", "landscape", "terrain", "blend", "ground", "height", "moss", "grass", "snow",
    "wet", "puddle", "dirt", "dust", "fade", "tint", "foliage", "worldaligned", "world_aligned" }

-- 在游戏已加载的“材质实例”里找能贴底色图的受光照材质：材质实例记着自己用的每张贴图的参数名，
-- 有一张底色图（T_Xxx_D 之类）挂在某个参数上，说明这个参数真的决定颜色（的 BasePBR 是按名字猜的，猜错了整只纯白）。
-- 其它贴图越少越好（法线、ORM 之类会按我们的贴图坐标印出怪纹理）。
-- HLOD（远处简化模型）的材质：实机颜色不稳定、贴着地形会被吃掉看不见，默认不用（HDAllowHLOD = true 才用）
M.HLOD_WORDS = { "hlod", "approximate", "flatten", "simplified", "proxy" }
local function isHLOD(n)
    for _, w in ipairs(M.HLOD_WORDS) do if n:find(w, 1, true) then return true end end
    return false
end

function M.scanMIC(cfg)
    local allowHLOD = cfg and cfg.HDAllowHLOD == true
    if M._mics and M._micsHLOD == allowHLOD then return M._mics end
    M._micsHLOD = allowHLOD
    local out = {}
    M._mics = out
    if type(FindAllOf) ~= "function" then return out end
    local ok, all = pcall(FindAllOf, "MaterialInstanceConstant")
    if not ok or type(all) ~= "table" then return out end
    local scored = {}
    for i, mic in ipairs(all) do
        if i > (M.MAX_SCAN_MIC or 1500) then break end
        if U.valid(mic) then
            local path = U.str(U.call(mic, "GetFullName")) or ""
            local base = U.call(mic, "GetBaseMaterial")
            if not U.valid(base) then   -- 没有这个函数就顺着 Parent 往上找
                base = mic
                for _ = 1, 8 do
                    local p = U.field(base, "Parent")
                    if not U.valid(p) then break end
                    base = p
                end
            end
            local bpath = U.valid(base) and (U.str(U.call(base, "GetFullName")) or "") or ""
            local domain = tonumber(U.field(base, "MaterialDomain")) or 0
            local blend = tonumber(U.field(base, "BlendMode")) or 0
            local shading = tonumber(U.field(base, "ShadingModel"))
            if path:find("/Game/", 1, true) and not skipName(path) and not skipName(bpath)
                and (allowHLOD or not isHLOD(lower(path .. " " .. bpath)))
                and domain == 0 and (blend == 0 or blend == 1) and (shading == nil or shading == 1) then
                local texs = M.micTextures(mic)
                local param, others = nil, 0
                for _, t in ipairs(texs) do
                    if not param and looksBase(t.name, t.texName) then param = t.name else others = others + 1 end
                end
                if param then
                    local n = lower(path .. bpath)
                    local score = 10 - others * 2 + (blend == 0 and 1 or 0)
                    for _, w in ipairs({ "prop", "master", "base", "standard", "simple", "common", "general", "opaque", "char", "npc" }) do
                        if n:find(w, 1, true) then score = score + 1 end
                    end
                    -- 实机：HLOD 的 FlattenMaterial 贴图和明暗都对（就是个简单的“底色 + 法线”材质），排最前；
                    -- 环境母材质（MA_Environment 之类）会混自己的苔藓、石头纹，贴图不生效，排最后
                    if n:find("flatten", 1, true) then score = score + 20 end
                    if n:find("approximate", 1, true) then score = score + 10 end   -- 近似网格 HLOD：实机也能用，排在 Flatten 后面
                    for _, w in ipairs(M.BAD_BASE_WORDS) do
                        if n:find(w, 1, true) then score = score - 20 end
                    end
                    local names = {}
                    for _, t in ipairs(texs) do names[#names + 1] = t.name .. "=" .. (t.texName ~= "" and t.texName or "?") end
                    scored[#scored + 1] = { m = mic, param = param, path = path, base = bpath, score = score,
                        texs = texs, scalars = M.micScalars(mic), desc = table.concat(names, " ") }
                end
            end
        end
    end
    table.sort(scored, function(a, b) if a.score ~= b.score then return a.score > b.score end return a.path < b.path end)
    for i = 1, math.min(#scored, M.MAX_TRY) do out[#out + 1] = scored[i] end
    return out
end

-- 把材质实例里底色以外的贴图换成中性的（平的法线、黑的自发光）
local function neutralize(mid, cand)
    cand.zeroed = cand.zeroed or {}
    for _, sc in ipairs(cand.scalars or {}) do
        local n = lower(sc.name)
        for _, w in ipairs(M.BLEND_WORDS) do
            if n:find(w, 1, true) then
                U.ok(mid, "SetScalarParameterValue", FName(sc.name), 0)
                cand.zeroed[sc.name] = true
                break
            end
        end
    end
    for _, t in ipairs(cand.texs or {}) do
        if t.name ~= cand.param then
            local n = lower(t.name)
            for _, rule in ipairs(M.NEUTRAL) do
                local hit = false
                for _, w in ipairs(rule.words) do if n:find(w, 1, true) then hit = true end end
                if hit then
                    local nt = U.load(rule.tex)
                    if nt then M.setTexAll(mid, t.name, nt) end
                    break
                end
            end
        end
    end
end

-- 试着把贴图挂到某个材质的某个参数上：成功返回动态材质
-- 实机：游戏角色材质的贴图参数挂在“材质图层 0”上（Association 0 = LayerParameter，Index 0），
-- 只按名字设（全局参数）游戏不读。全局、图层 0 两种都设一遍。
function M.setTexAll(mid, name, tex)
    U.ok(mid, "SetTextureParameterValue", FName(name), tex)
    U.ok(mid, "SetTextureParameterValueByInfo", { Name = FName(name), Association = 0, Index = 0 }, tex)
end

local function tryParent(comp, index, parent, params, tex)
    local mid = U.call(comp, "CreateDynamicMaterialInstance", index, parent, FName("None"))
    if not U.valid(mid) then return nil end
    for _, p in ipairs(params) do
        M.setTexAll(mid, p, tex)
        local got = U.call(mid, "K2_GetTextureParameterValue", FName(p))
        if U.valid(got) and (U.addr(got) == nil or U.addr(got) == U.addr(tex)) then return mid, p end
    end
    return nil
end

-- 读 .spm。返回 { sections = { { tex = 文件名, role = 角色("" 表示跟身子), pivot = {X,Y,Z}, verts = {...}, normals = {...},
-- uvs = {...}, tris = {...} } }, tris = 总数 }。SPM2 的部件顶点是相对关节（pivot）存的。
-- 出错返回 nil, 原因。纯 Lua，测试里可以直接跑。
function M.parse(data, doubleSided)
    local magic = type(data) == "string" and data:sub(1, 4) or ""
    if magic ~= "SPM1" and magic ~= "SPM2" then return nil, "不是高清模型文件" end
    local v2 = magic == "SPM2"
    local ok, res = pcall(function()
        local pos = 5
        local nsec
        nsec, pos = string.unpack("<I4", data, pos)
        if nsec < 1 or nsec > M.MAX_SECTIONS then error("段数不对：" .. nsec) end
        local out, total = { sections = {} }, 0
        for _ = 1, nsec do
            local nv, nt, nlen
            nv, nt, nlen, pos = string.unpack("<I4I4I2", data, pos)
            total = total + nt
            if total > M.MAX_TRIS then error("三角形太多：" .. total) end
            if nv < 3 or nv > M.MAX_TRIS * 3 then error("顶点数不对：" .. nv) end
            local tex = data:sub(pos, pos + nlen - 1)
            pos = pos + nlen
            local role, pivot = "", { X = 0, Y = 0, Z = 0 }
            if v2 then
                local rlen
                rlen, pos = string.unpack("<B", data, pos)
                role = data:sub(pos, pos + rlen - 1)
                pos = pos + rlen
                if not role:match("^[%a_]*$") then error("部件名不对") end
                local px, py, pz
                px, py, pz, pos = string.unpack("<fff", data, pos)
                pivot = { X = px, Y = py, Z = pz }
            end
            if pos + nv * 32 + nt * 12 - 1 > #data then error("文件不完整") end
            local verts, normals, uvs = {}, {}, {}
            for i = 1, nv do
                local x, y, z, nx, ny, nz, u, v
                x, y, z, nx, ny, nz, u, v, pos = string.unpack("<ffffffff", data, pos)
                verts[i] = { X = x, Y = y, Z = z }
                normals[i] = { X = nx, Y = ny, Z = nz }
                uvs[i] = { X = u, Y = v }
            end
            local tris, n = {}, 0
            for _ = 1, nt do
                local a, b, c
                a, b, c, pos = string.unpack("<I4I4I4", data, pos)
                if a >= nv or b >= nv or c >= nv then error("顶点下标越界") end
                tris[n + 1], tris[n + 2], tris[n + 3] = a, b, c
                n = n + 3
            end
            if doubleSided then
                -- 再画一遍反面：不管模型的正反面朝向是哪种约定，从外面都看得见
                for i = 1, nt * 3, 3 do
                    tris[n + 1], tris[n + 2], tris[n + 3] = tris[i], tris[i + 2], tris[i + 1]
                    n = n + 3
                end
            end
            out.sections[#out.sections + 1] = { tex = tex, role = role, pivot = pivot, verts = verts, normals = normals,
                uvs = uvs, tris = tris, nt = nt }
        end
        out.tris = total
        return out
    end)
    if not ok then return nil, tostring(res) end
    return res
end

local function readFile(path)
    local f = io.open(path, "rb")
    if not f then return nil end
    local t = f:read("*a")
    f:close()
    return t
end

local function safeFile(name)
    return type(name) == "string" and name ~= "" and #name <= 200 and not name:find("[/\\:]") and not name:find("%.%.")
end

-- 材质有哪些参数（引擎不提供列出全部参数的接口，只能按常见名字试）：贴图参数读回来不是空的就算有；
-- 数值参数记下默认值不是 0 的。写进日志，方便实机对比“为什么发白”。
M.PROBE_TEX = { "BaseColor", "Base Color", "BaseColorTexture", "BaseColorMap", "Albedo", "Diffuse", "Texture", "MainTex",
    "Normal", "NormalMap", "NormalTexture", "ORM", "ARM", "RMA", "MRA", "Mask", "MaskMap", "MaskTexture", "Roughness",
    "RoughnessMap", "Metallic", "MetallicMap", "Specular", "AO", "AmbientOcclusion", "Emissive", "EmissiveMap", "Height",
    "Opacity", "OpacityMask", "Detail", "DetailNormal" }
M.PROBE_SCALAR = { "Roughness", "RoughnessMult", "RoughnessScale", "Metallic", "Metalness", "MetallicMult", "Specular",
    "SpecularMult", "Brightness", "BaseColorMult", "BaseColorIntensity", "Saturation", "Contrast", "EmissiveIntensity",
    "Emissive", "Opacity", "NormalIntensity", "NormalStrength", "AO", "AOIntensity", "Tint", "Desaturation", "Fresnel",
    "RimIntensity", "SubsurfaceIntensity" }
M.PROBE_VECTOR = { "BaseColorTint", "Tint", "Color", "BaseColor", "Emissive", "EmissiveColor", "RimColor", "FresnelColor" }

-- 骨骼模型能用的受光照材质：借玩家角色身上的材质实例（实机：Widget3DPassThrough 贴到骨骼模型上不显示，
-- 整只灰白，因为它没开“用于骨骼模型”；角色自己的材质一定开了，而且就是游戏角色的光照和质感）。
-- 找底色参数（材质实例记着的贴图参数里像底色图的那个），换成我们的贴图；法线、自发光换成中性的。
-- 实机：主角身上只有 Cloth_01~04，这些衣服材质把底色图按固定方式平铺（改 ColorTiling 也没用），贴出来是碎斑块。
-- 所以也去场景里别的角色（NPC、敌人）身上找：脸、皮肤、身体这类材质一般按模型自己的贴图坐标采样，不平铺。
M.CHAR_SKIP = { "hair", "eye", "teeth", "brow", "lash", "fx", "glow", "trans", "zeropal", "widget", "decal", "outline" }
M.CHAR_PREFER = { "face", "skin", "body", "head", "torso", "arm", "leg", "hand" }
M.CHAR_AVOID = { "cloth", "fabric", "tile", "detail" }

function M.charCandidates(player, match, source)
    match = (match and match ~= "") and lower(match) or nil
    local out, seen = {}, {}
    local diag = { comps = 0, mats = {} }
    M.charDiag = diag
    if not U.valid(player) then diag.noPlayer = true; return out end
    local comps = {}
    local cls = U.find("/Script/Engine.SkinnedMeshComponent")
    local arr = cls and U.call(player, "K2_GetComponentsByClass", cls)
    if arr ~= nil then
        pcall(function() arr:ForEach(function(_, c) comps[#comps + 1] = c:get() end) end)
    end
    if #comps == 0 then
        local m = U.field(player, "Mesh")
        if U.valid(m) then comps[1] = m; diag.fromMesh = true end
    end
    if source ~= "player" and type(FindAllOf) == "function" then
        -- 场景里所有骨骼模型组件（只在生成精灵时找一次，不是每帧）
        local ok, all = pcall(FindAllOf, "SkeletalMeshComponent")
        if ok and type(all) == "table" then
            local n0 = #comps
            for _, c in ipairs(all) do
                if #comps - n0 >= 300 then break end
                if U.valid(c) then comps[#comps + 1] = c end
            end
            diag.world = #comps - n0
        end
    end
    diag.comps = #comps
    for _, c in ipairs(comps) do
        local n = tonumber((U.call(c, "GetNumMaterials"))) or 0
        for i = 0, math.min(n, 12) - 1 do
            local mi = U.call(c, "GetMaterial", i)
            local name = U.valid(mi) and (U.str(U.call(mi, "GetFullName")) or "") or ""
            if name ~= "" and not seen[name] then
                seen[name] = true
                -- 只看材质自己的名字（路径里常有 Character/Skin 之类的目录名，会误伤）
                local short = name:match("([^/%.]+)$") or name
                local low = lower(short)
                local skip = false
                if match then
                    -- 指定了名字（BuddyCharMaterialMatch）：只要名字里带这几个字的，不管跳过表
                    skip = not low:find(match, 1, true)
                else
                    for _, w in ipairs(M.CHAR_SKIP) do if low:find(w, 1, true) then skip = true end end
                end
                local texs = M.micTextures(mi)
                -- 运行时生成的动态材质常常自己不记贴图，往上找父材质实例（最多 3 层），借的时候也借那个父材质
                local up = 0
                while #texs == 0 and up < 3 do
                    local par = U.field(mi, "Parent")
                    if not U.valid(par) then break end
                    mi, up = par, up + 1
                    texs = M.micTextures(mi)
                end
                if up > 0 then short = short .. "^" .. up end
                local pnames = {}
                for _, tx in ipairs(texs) do pnames[#pnames + 1] = tx.name end
                diag.mats[#diag.mats + 1] = short .. (skip and "(跳过)" or "") .. "[" .. table.concat(pnames, " ") .. "]"
                if not skip and #texs > 0 then
                    local base = nil
                    for _, tx in ipairs(texs) do
                        if looksBase(tx.name, tx.texName) then base = tx.name; break end
                    end
                    -- 参数名认不出来时，拿第一个贴图参数凑合（排在后面，认得出来的优先）
                    local score = base and 0 or -20
                    if #texs <= 4 then score = score + 5 end
                    for _, w in ipairs(M.CHAR_PREFER) do if low:find(w, 1, true) then score = score + 10; break end end
                    for _, w in ipairs(M.CHAR_AVOID) do if low:find(w, 1, true) then score = score - 15; break end end
                    out[#out + 1] = { m = mi, path = name, param = base or texs[1].name, texs = texs, scalars = M.micScalars(mi), vectors = M.micVectors(mi), score = score }
                end
            end
        end
    end
    table.sort(out, function(a, b) return a.score > b.score end)
    return out
end

-- 诊断用：角色身上找到几个组件、每个材质叫什么、有哪些贴图参数（最多列 8 个材质）
function M.charDiagText()
    local d = M.charDiag
    if not d then return "" end
    if d.noPlayer then return "没拿到玩家角色" end
    local list = {}
    for i = 1, math.min(#d.mats, 16) do list[i] = d.mats[i] end
    return ("组件 %d 个%s%s，材质 %d 个：%s"):format(d.comps, d.fromMesh and "（读 Mesh 字段）" or "",
        d.world and ("（场景里 " .. d.world .. " 个）") or "", #d.mats,
        #list > 0 and table.concat(list, "，") or "无")
end

-- 纯色小贴图（用渲染目标做，不用打包）：把借来材质上的 Mix、MaskTex 之类换成固定颜色，去掉主角衣服的旧布纹。
-- spec 是 "r,g,b,a"（0~1），缓存起来，同一种颜色只做一张
function M.solidTex(world, spec)
    M.solidCache = M.solidCache or {}
    local t = M.solidCache[spec]
    if U.valid(t) then return t end
    local v = {}
    for x in tostring(spec):gmatch("[%d%.]+") do v[#v + 1] = tonumber(x) end
    if #v < 3 then return nil end
    local col = { R = v[1], G = v[2], B = v[3], A = v[4] or 1 }
    local rl = U.find("/Script/Engine.Default__KismetRenderingLibrary")
    if not rl then return nil end
    -- 2 = RTF_RGBA8（线性，遮罩图都是线性的）
    local ok, rt = pcall(function() return rl:CreateRenderTarget2D(world, 4, 4, 2, col, false, false) end)
    if not (ok and U.valid(rt)) then return nil end
    pcall(function() rl:ClearRenderTarget2D(world, rt, col) end)
    M.solidCache[spec] = rt
    return rt
end

-- BuddyCharFill："Mix=1,0.5,0,1; MaskTex=0,0,0,0"。参数名不分大小写，也可以写参数名的一部分；值写 keep 就不换
function M.parseFill(s)
    local out = {}
    for item in tostring(s or ""):gmatch("[^;]+") do
        local k, v = item:match("^%s*([^=]-)%s*=%s*(.-)%s*$")
        if k and k ~= "" and v and v ~= "" then out[#out + 1] = { key = lower(k), val = v } end
    end
    return out
end

-- BuddyCharScalar："ColorTiling=1; NormalIntensity=0"：改借来材质的数值参数（实机：Cloth_02/04 把底色图平铺了 40 倍）。
-- 名字和材质里记着的参数对上（不分大小写，也可以写一部分）就用材质里的写法，对不上照原样设。
local function applyScalars(mid, cand, cfg)
    local done = {}
    for item in tostring(M.charScalarText(cfg)):gmatch("[^;]+") do
        local k, v = item:match("^%s*([^=]-)%s*=%s*(.-)%s*$")
        local x = tonumber(v)
        if k and k ~= "" and x then
            local name = k
            local lk = lower(k)
            for _, sc in ipairs(cand.scalars or {}) do
                local n = lower(sc.name)
                if n == lk then name = sc.name; break end
                if n:find(lk, 1, true) then name = sc.name end
            end
            U.ok(mid, "SetScalarParameterValue", FName(name), x)
            -- 游戏角色材质的参数放在材质图层 0 上（贴图已证实），图层参数也写一份
            U.ok(mid, "SetScalarParameterValueByInfo", { Name = FName(name), Association = 0, Index = 0 }, x)
            local back = tonumber((U.call(mid, "K2_GetScalarParameterValue", FName(name))))
            done[#done + 1] = name .. "=" .. v .. (back and ("(读回 " .. ("%.2f"):format(back) .. ")") or "(读不回)")
        end
    end
    return done
end

-- BuddyCharVector："SkinColor=1,1,1,1; Tint=1,1,1"：改借来材质的颜色参数（皮肤材质可能把底色和固定肤色混在一起）
local function applyVectors(mid, cand, cfg)
    local done = {}
    for item in tostring(cfg.BuddyCharVector or ""):gmatch("[^;]+") do
        local k, v = item:match("^%s*([^=]-)%s*=%s*(.-)%s*$")
        local x = {}
        for s in tostring(v or ""):gmatch("[%d%.%-]+") do x[#x + 1] = tonumber(s) end
        if k and k ~= "" and #x >= 3 then
            local name, lk = k, lower(k)
            for _, vc in ipairs(cand.vectors or {}) do
                local n = lower(vc.name)
                if n == lk then name = vc.name; break end
                if n:find(lk, 1, true) then name = vc.name end
            end
            U.ok(mid, "SetVectorParameterValue", FName(name), { R = x[1], G = x[2], B = x[3], A = x[4] or 1 })
            U.ok(mid, "SetVectorParameterValueByInfo", { Name = FName(name), Association = 0, Index = 0 },
                { R = x[1], G = x[2], B = x[3], A = x[4] or 1 })
            done[#done + 1] = name .. "=" .. v
        end
    end
    return done
end

-- 实机（对照 Karin 换装 MOD）：借来的角色材质里残留的主角贴图（Mix、SCMT_Map、细节图）会按我们的 UV 印成绿斑和脏灰。
-- 默认把它们都换成中性纯色（BuddyCharNeutral = false 关掉）；BuddyCharFill 里写了的以 BuddyCharFill 为准。
-- Mix：R = AO、G = 粗糙度、B = 金属度，布料全哑光；SCMT_Map 实测纯色 1 最干净；Dissolve 之类不动
M.NEUTRAL_FILL = { { key = "mix", val = "1,1,0,1" }, { key = "scmt", val = "1,1,1,1" }, { key = "detailcolor", val = "0.5,0.5,0.5,1" } }
-- 游戏角色材质默认六成“雨水湿润”（MAI_Character：Wetness Min/Max 0.6），默认关掉（BuddyCharDry = false 不关）
M.DRY = "Wetness Min=0;Wetness Max=0;RainDrops | StaticDrops Intensity=0;RainDrops | DrippingDrop Intensity=0"

function M.fillRules(cfg)
    local rules = M.parseFill(cfg.BuddyCharFill)
    if cfg.BuddyCharNeutral ~= false then
        for _, r in ipairs(M.NEUTRAL_FILL) do rules[#rules + 1] = r end
    end
    return rules
end

function M.charScalarText(cfg)
    local s = cfg.BuddyCharScalar or ""
    if cfg.BuddyCharDry ~= false then s = M.DRY .. ";" .. s end
    return s
end

local function applyFill(mid, cand, world, cfg)
    local done = {}
    local rules = M.fillRules(cfg)
    if #rules == 0 then return done end
    for _, tx in ipairs(cand.texs or {}) do
        if tx.name ~= cand.param then
            local n = lower(tx.name)
            for _, r in ipairs(rules) do
                if n == r.key or n:find(r.key, 1, true) then
                    if r.val ~= "keep" then
                        local st = M.solidTex(world, r.val)
                        if st then M.setTexAll(mid, tx.name, st) end
                        if st then
                            done[#done + 1] = tx.name .. "=" .. r.val
                        else
                            done[#done + 1] = tx.name .. "=失败"
                        end
                    end
                    break
                end
            end
        end
    end
    return done
end

-- 给骨骼模型的第 index 个材质槽套角色材质。贴图默认用原色 _raw.png（受场景光照，用不着再调暗调灰），
-- BuddyCharTexture = "lit" 时先用 _lit.png（只调色不烘明暗）；都没有就用烘过的。
function M.charMaterial(comp, index, player, skin, world, cfg)
    if not (skin and skin.hd and skin.dir) then return nil, "没有导入的贴图" end
    local stem = skin.hd:gsub("%.spm$", "") .. "_0"
    local tex, used = nil, nil
    local rl = U.find("/Script/Engine.Default__KismetRenderingLibrary")
    M.charTexCache = M.charTexCache or {}
    local order = { stem .. "_raw.png", stem .. "_lit.png", stem .. ".png" }
    if cfg.BuddyCharTexture == "lit" then order = { stem .. "_lit.png", stem .. "_raw.png", stem .. ".png" } end
    -- 写文件名（比如 uv_test.png，放在皮肤文件夹里）：排查用，看贴图坐标和颜色能不能正常出来
    local ct = cfg.BuddyCharTexture
    if type(ct) == "string" and ct:match("%.png$") then order = { ct, stem .. "_raw.png" } end
    -- 包里的贴图（打包时 -WithMaterial 生成）：默认先用虚拟贴图版 T_<名字>_VT，再普通版 T_<名字>，最后才用 png。
    -- 实机：游戏角色材质的底色取样器多半是虚拟贴图，塞 png 建的普通贴图会被忽略，画面还是原来的贴图。
    local pakDir, pakName = cfg._buddyDir, cfg._buddyName
    if pakDir and pakName and (ct == nil or ct == "" or ct == "auto" or ct == "pakvt" or ct == "pak") then
        local tries = ct == "pak" and { "T_" .. pakName } or { "T_" .. pakName .. "_VT", "T_" .. pakName }
        for _, nm in ipairs(tries) do
            local tx = U.load(pakDir .. "/" .. nm .. "." .. nm)
            if tx then tex, used = tx, nm; break end
        end
    end
    for _, f in ipairs(tex and {} or order) do
        local fh = safeFile(f) and io.open(skin.dir .. f, "rb")
        if fh then
            fh:close()
            tex = M.charTexCache[skin.dir .. f]
            if not U.valid(tex) and rl then
                local okt, t = pcall(function() return rl:ImportFileAsTexture2D(world, skin.dir .. f) end)
                tex = okt and U.valid(t) and t or nil
                if tex then
                    if U.field(tex, "SRGB") == false then pcall(function() tex.SRGB = true end); U.ok(tex, "UpdateResource") end
                    M.charTexCache[skin.dir .. f] = tex
                end
            end
            if tex then used = f; break end
        end
    end
    if not tex then return nil, "读不了贴图" end
    if not (M.charList and #M.charList > 0) then M.charList = M.charCandidates(player, cfg.BuddyCharMaterialMatch, cfg.BuddyCharSource) end
    local skipN = cfg.BuddyCharMaterialSkip or 0
    for i, c in ipairs(M.charList) do
        if i > skipN then
            local mid, p = tryParent(comp, index, c.m, { c.param }, tex)
            if mid then
                neutralize(mid, c)
                local function nm(o)
                    if o == nil then return "nil" end
                    if not U.valid(o) then return "无效(" .. type(o) .. ")" end
                    local s = U.str(U.call(o, "GetFullName")) or U.str(U.call(o, "GetName"))
                    return s and (s:match("([^/%.:]+)$") or s) or ("?" .. type(o))
                end
                local back = U.call(mid, "K2_GetTextureParameterValue", FName(p))
                if not U.valid(back) then back = U.call(mid, "GetTextureParameterValue", FName(p)) end
                -- 槽上实际挂的是不是我们这个动态材质
                local onSlot = U.call(comp, "GetMaterial", index)
                local same = (U.addr(onSlot) and U.addr(mid)) and (U.addr(onSlot) == U.addr(mid)) or nil
                -- 母材质链（给打包时做“替身母材质”用）：每层的完整路径
                local chain, pm = {}, c.m
                for _ = 1, 4 do
                    if not U.valid(pm) then break end
                    chain[#chain + 1] = U.str(U.call(pm, "GetFullName")) or "?"
                    pm = U.field(pm, "Parent")
                end
                M.charChain = table.concat(chain, " → ")
                U.log("借来的材质链：" .. M.charChain)
                used = used .. "（读回 " .. nm(back) .. "；槽上 " .. nm(onSlot) .. (same == true and " =我们的" or same == false and " ≠我们的" or "") .. "）"
                local filled = applyFill(mid, c, world, cfg)
                for _, s in ipairs(applyScalars(mid, c, cfg)) do filled[#filled + 1] = s end
                for _, s in ipairs(applyVectors(mid, c, cfg)) do filled[#filled + 1] = s end
                local short = c.path:match("([^/%.]+)$") or c.path
                local others, scal = {}, {}
                for _, tx in ipairs(c.texs) do if tx.name ~= c.param then others[#others + 1] = tx.name end end
                for _, sc in ipairs(c.scalars or {}) do
                    if #scal < 16 then scal[#scal + 1] = ("%s=%.2f"):format(sc.name, tonumber(sc.value) or 0) end
                end
                for _, vc in ipairs(c.vectors or {}) do
                    if #scal < 28 then
                        scal[#scal + 1] = ("%s=(%.2f,%.2f,%.2f,%.2f)"):format(vc.name, vc.value[1], vc.value[2], vc.value[3], vc.value[4])
                    end
                end
                local names = {}
                for j, cc in ipairs(M.charList) do
                    if j <= 12 then names[#names + 1] = (cc.path:match("([^/%.]+)$") or cc.path):gsub("^MID_", ""):gsub("_%d+$", "") end
                end
                return mid, ("%s（%s）+ %s，候选 %d 个（" .. table.concat(names, " ") .. "），其它贴图参数：%s；改了：%s；数值参数：%s"):format(short, p, used, #M.charList,
                    #others > 0 and table.concat(others, " ") or "无", #filled > 0 and table.concat(filled, " ") or "无",
                    #scal > 0 and table.concat(scal, " ") or "无")
            end
        end
    end
    local why = "玩家角色身上没找到能贴底色的材质（候选 " .. #M.charList .. " 个；" .. M.charDiagText() .. "）"
    M.charList = nil   -- 空的不留着，下次生成再找（可能主角那时还没加载好）
    return nil, why
end

-- 给别的组件（比如虚幻打包的骨骼模型）贴上导入模型那张烘好调好色的贴图，用不受光照材质。
-- 贴图名按 export_hd 的规则：<spm 文件名去掉 .spm>_<序号>.png，这里取第 0 张。成功返回 动态材质, 说明
function M.skinMaterial(comp, index, skin, world, cfg)
    if not (skin and skin.hd and skin.dir) then return nil, "没有导入的贴图" end
    local file = skin.hd:gsub("%.spm$", "") .. "_0.png"
    if not safeFile(file) then return nil, "贴图名不对" end
    M.skinTexCache = M.skinTexCache or {}
    local tex = M.skinTexCache[skin.dir .. file]
    if not U.valid(tex) then
        local rl = U.find("/Script/Engine.Default__KismetRenderingLibrary")
        if not rl then return nil, "没有 KismetRenderingLibrary" end
        local okt, t = pcall(function() return rl:ImportFileAsTexture2D(world, skin.dir .. file) end)
        if not (okt and U.valid(t)) then return nil, "读不了贴图 " .. file end
        tex = t
        if U.field(tex, "SRGB") == false and (cfg.HDTextureSRGB == nil or cfg.HDTextureSRGB == true) then
            pcall(function() tex.SRGB = true end)
            U.ok(tex, "UpdateResource")
        end
        M.skinTexCache[skin.dir .. file] = tex
    end
    for _, m in ipairs(M.UNLIT) do
        local parent = U.load(m[1])
        local mid = parent and tryParent(comp, index, parent, { m[2] }, tex)
        if mid then return mid, file .. " + " .. (m[1]:match("([^/%.]+)$") or m[1]) end
    end
    return nil, "没有能贴图的材质"
end

function M.describe(mid)
    local tex, sc, vec = {}, {}, {}
    for _, n in ipairs(M.PROBE_TEX) do
        local t = U.call(mid, "K2_GetTextureParameterValue", FName(n))
        if U.valid(t) then
            local nm = U.str((U.call(t, "GetName"))) or "?"
            tex[#tex + 1] = n .. "=" .. nm
        end
    end
    for _, n in ipairs(M.PROBE_SCALAR) do
        local v = (U.call(mid, "K2_GetScalarParameterValue", FName(n)))
        v = tonumber(v)
        if v and v ~= 0 then sc[#sc + 1] = string.format("%s=%.2f", n, v) end
    end
    for _, n in ipairs(M.PROBE_VECTOR) do
        local v = (U.call(mid, "K2_GetVectorParameterValue", FName(n)))
        local r, g, b = v and tonumber(U.field(v, "R")), v and tonumber(U.field(v, "G")), v and tonumber(U.field(v, "B"))
        if r and g and b and (r ~= 0 or g ~= 0 or b ~= 0) then vec[#vec + 1] = string.format("%s=(%.2f,%.2f,%.2f)", n, r, g, b) end
    end
    return "贴图参数 " .. (#tex > 0 and table.concat(tex, " ") or "无") .. "；数值 " .. (#sc > 0 and table.concat(sc, " ") or "无")
        .. "；颜色 " .. (#vec > 0 and table.concat(vec, " ") or "无")
end

-- 给一段网格找一个能贴图的材质，返回 动态材质, 材质名, 是否受光照。找到的组合记下来，后面几段和下次生成直接用。
-- texLit：给受光照材质用的原色贴图；texUnlit：给不受光照材质用的、烘过明暗的贴图
-- texLit 也可以是函数 texLit(材质路径)：按材质挑红蓝对调还是原样的那张（实机：两种 HLOD 材质不一样）
local function texturedMaterial(comp, index, texLit, texUnlit, cfg)
    local litFor = type(texLit) == "function" and texLit or function() return texLit end
    texUnlit = texUnlit or litFor("")
    local function lt(path) return litFor(path or "") or texUnlit end
    if cfg.HDMaterial == "unlit" then
        -- 手动切到不受光照的材质（对比颜色用）
        for _, m in ipairs(M.UNLIT) do
            local parent = U.load(m[1])
            local mid = parent and tryParent(comp, index, parent, { m[2] }, texUnlit)
            if mid then return mid, m[1], false end
        end
        return nil
    end
    if type(cfg.HDMaterial) == "string" and cfg.HDMaterial ~= "" and cfg.HDMaterial ~= "auto" then
        local parent = U.load(cfg.HDMaterial) or U.find(cfg.HDMaterial)
        local lit = cfg.HDMaterialLit ~= false
        local mid = parent and tryParent(comp, index, parent, { cfg.HDMaterialParam or "Texture" }, lit and lt(cfg.HDMaterial) or texUnlit)
        if mid then return mid, cfg.HDMaterial, lit end
        return nil
    end
    if M.chosen then
        local mid = tryParent(comp, index, M.chosen.parent, { M.chosen.param }, M.chosen.lit and lt(M.chosen.path) or texUnlit)
        if mid then
            if M.chosen.cand then neutralize(mid, M.chosen.cand) end
            return mid, M.chosen.path, M.chosen.lit
        end
    end
    local function remember(mid, parent, param, path, lit, cand)
        M.chosen = { parent = parent, param = param, path = path, lit = lit, cand = cand }
        return mid, path, lit
    end
    if cfg.HDPreferLit ~= false then
        for _, m in ipairs(M.LIT) do
            local parent = U.load(m[1])
            local mid = parent and tryParent(comp, index, parent, { m[2] }, lt(m[1]))
            if mid then return remember(mid, parent, m[2], m[1], true) end
        end
        if cfg.HDScanGameMaterials ~= false then
            local skip = math.max(0, math.floor(tonumber(cfg.HDMaterialSkip) or 0))   -- 实机试下一个候选用
            for _, c in ipairs(M.scanMIC(cfg)) do
                local mid = tryParent(comp, index, c.m, { c.param }, lt(c.path))
                if mid then
                    if skip > 0 then
                        skip = skip - 1
                    else
                        neutralize(mid, c)
                        return remember(mid, c.m, c.param, c.path .. "（" .. c.param .. "）", true, c)
                    end
                end
            end
            if cfg.HDGuessParams == true then   -- 按常见名字猜（猜中 BasePBR 却纯白，默认不猜）
                for _, c in ipairs(M.scanLit()) do
                    local mid, p = tryParent(comp, index, c.m, M.BASE_PARAMS, lt(c.path))
                    if mid then return remember(mid, c.m, p, c.path .. "（" .. p .. "）", true) end
                end
            end
        end
    end
    for _, m in ipairs(M.UNLIT) do
        local parent = U.load(m[1])
        local mid = parent and tryParent(comp, index, parent, { m[2] }, texUnlit)
        if mid then return remember(mid, parent, m[2], m[1], false) end
    end
    return nil
end

-- 在 body 上画高清模型。成功返回 身子组件, 说明, 有没有贴上图, 部件列表 { {comp, role, pivot} }；失败返回 nil, 原因（调用方退回小方块）
function M.build(body, skin, world, cfg)
    if not (skin and skin.hd and skin.dir) then return nil, "没有高清模型" end
    if not safeFile(skin.hd) then return nil, "文件名不对" end
    local t0 = os.clock()
    local data = readFile(skin.dir .. skin.hd)
    if not data then return nil, "读不到 " .. skin.dir .. skin.hd end
    local mesh, err = M.parse(data, cfg.HDDoubleSided ~= false)
    if not mesh then return nil, err end
    local function newComp()
        local c, cerr = body:_addComponent("/Script/ProceduralMeshComponent.ProceduralMeshComponent")
        if c then
            U.ok(c, "SetCollisionEnabled", 0)
            -- 投影子：场景的光照下地上有它的影子，才像在同一个世界里（之前关着，看着像贴在画面上）
            U.ok(c, "SetCastShadow", cfg.HDCastShadow ~= false)
            -- 包围盒放大：贴着地面时引擎按包围盒做遮挡剔除，包围盒算小了或偏了就会整只不画（实机落地后看不见）
            if (cfg.HDBoundsScale or 1) ~= 1 then U.ok(c, "SetBoundsScale", cfg.HDBoundsScale) end
        end
        return c, cerr
    end
    local comp, cerr = newComp()
    if not comp then return nil, "程序网格组件加不上：" .. tostring(cerr) end
    local rl = U.find("/Script/Engine.Default__KismetRenderingLibrary")
    local used, plain = nil, 0
    local srgbNote = nil
    local usedLit = nil
    local paramNote = nil
    local texCache = {}
    local function loadTex(file)
        if texCache[file] ~= nil then return texCache[file] or nil end
        local tex = nil
        if rl and safeFile(file) then
            local okt, t = pcall(function() return rl:ImportFileAsTexture2D(world, skin.dir .. file) end)
            if okt and U.valid(t) then tex = t end
        end
        if tex then
            -- 颜色发白多半是贴图的 sRGB 标记不对（颜色被当成线性值，中间调整体变亮）。记下来，并按配置改
            local was = U.field(tex, "SRGB")
            srgbNote = "贴图 sRGB=" .. tostring(was)
            local want = cfg.HDTextureSRGB
            if want == nil then want = true end
            if want ~= "keep" and was ~= nil and was ~= want then
                local okw = pcall(function() tex.SRGB = want end)
                U.ok(tex, "UpdateResource")
                srgbNote = srgbNote .. (okw and ("→" .. tostring(want)) or "（改不了）")
            end
        end
        texCache[file] = tex or false
        return tex
    end
    -- 画一段并贴图。出错返回错误信息
    local function addSection(c, idx, sec, verts)
        local ok, e = pcall(function()
            -- 贴图坐标四个通道都填同一份：有的游戏材质从第 2、3 套坐标取底色，空着就会整只一个颜色（实机纯白）
            local extra = cfg.HDAllUVChannels ~= false and sec.uvs or {}
            c:CreateMeshSection_LinearColor(idx, verts or sec.verts, sec.tris, sec.normals, sec.uvs, extra, extra, extra, {}, {}, false, false)
        end)
        if not ok then return "画网格出错：" .. tostring(e) end
        local tex = loadTex(sec.tex)
        -- 原色贴图（导入时另存的 _raw.png）给受光照材质用；旧导入的没有，就用烘过的那张
        -- 原色贴图：按选中的材质决定用红蓝对调的还是原样的（M.swapRB），用到时才读
        local function litTex(path)
            if cfg.HDMaterial == "unlit" then return nil end
            M.lastSwap = M.swapRB(path, cfg)
            local names = M.lastSwap and { M.rawName(sec.tex, true), M.rawName(sec.tex) } or { M.rawName(sec.tex) }
            for _, nm in ipairs(names) do
                local f = io.open(skin.dir .. nm, "rb")
                if f then
                    f:close()
                    local t = loadTex(nm)
                    if t then return t end
                end
            end
            return nil
        end
        local mid, name, lit = nil, nil, nil
        if tex then mid, name, lit = texturedMaterial(c, idx, litTex, tex, cfg) end
        if mid and lit and not paramNote then
            local okd, d = pcall(M.describe, mid)   -- 先记下母材质原来的参数，再改
            paramNote = okd and d or ("参数读不出：" .. tostring(d))
        end
        if mid and lit then
            -- 受光照材质：调成哑光、不反光（游戏母材质默认值可能偏亮偏滑，看起来发白）。没有这些参数也不要紧
            for pname, v in pairs({ Roughness = cfg.HDRoughness or 0.85, Specular = cfg.HDSpecular or 0.2, Metallic = 0,
                                    Metalness = 0, RoughnessMult = 1, SpecularMult = 0.4 }) do
                U.ok(mid, "SetScalarParameterValue", FName(pname), v)
            end
        end
        if mid then used, usedLit = name, lit else plain = plain + 1 end
        return nil
    end
    -- 部件（头、手、翅膀……）：各自一个组件，挂在身子上、放在关节处，游戏里单独摆动；超过 HDMaxParts 个的并回身子
    local maxParts = cfg.HDParts == false and 0 or (cfg.HDMaxParts or 6)
    local parts, mainIdx = {}, 0
    for _, sec in ipairs(mesh.sections) do
        local verts = sec.verts
        local asPart = sec.role ~= "" and #parts < maxParts
        if asPart then
            local pc = newComp()
            if pc and U.ok(pc, "K2_AttachToComponent", comp, FName("None"), 0, 0, 0, false) then
                local err = addSection(pc, 0, sec)
                if err then
                    U.ok(pc, "K2_DestroyComponent", pc)
                    asPart = false
                else
                    U.ok(pc, "K2_SetRelativeLocationAndRotation", sec.pivot, { Pitch = 0, Yaw = 0, Roll = 0 }, false, {}, true)
                    parts[#parts + 1] = { comp = pc, role = sec.role, pivot = sec.pivot }
                end
            else
                if pc then U.ok(pc, "K2_DestroyComponent", pc) end
                asPart = false
            end
        end
        if not asPart then
            if sec.role ~= "" then
                -- 并回身子：顶点从“相对关节”换回“相对模型中心”
                local p = sec.pivot
                verts = {}
                for i, v in ipairs(sec.verts) do verts[i] = { X = v.X + p.X, Y = v.Y + p.Y, Z = v.Z + p.Z } end
            end
            local err = addSection(comp, mainIdx, sec, verts)
            if err then
                for _, pt in ipairs(parts) do U.ok(pt.comp, "K2_DestroyComponent", pt.comp) end
                U.ok(comp, "K2_DestroyComponent", comp)
                return nil, err
            end
            mainIdx = mainIdx + 1
        end
    end
    local n = U.call(comp, "GetNumSections")
    if n == 0 and #parts == 0 then
        U.ok(comp, "K2_DestroyComponent", comp)
        return nil, "网格段数是 0"
    end
    local note = string.format("%d 段、%d 个三角形，用时 %.1f 秒，材质 %s", #mesh.sections, mesh.tris, os.clock() - t0,
        used and ((used:match("([^/.]+)$") or used) .. (usedLit and "（受光照）" or "（不受光照）")) or "（没有能贴图的材质，显示成灰色）")
    if plain > 0 and used then note = note .. "，" .. plain .. " 段没贴上图" end
    if srgbNote then note = note .. "，" .. srgbNote end
    if #parts > 0 then
        local names = {}
        for _, pt in ipairs(parts) do names[#names + 1] = pt.role end
        note = note .. "，单独动的部件：" .. table.concat(names, " ")
    end
    if usedLit and M.lastSwap ~= nil then note = note .. "，红蓝对调 " .. (M.lastSwap and "是" or "否") end
    if M.chosen and M.chosen.cand then
        local zs, all = {}, {}
        for k in pairs(M.chosen.cand.zeroed or {}) do zs[#zs + 1] = k end
        for _, sc in ipairs(M.chosen.cand.scalars or {}) do all[#all + 1] = sc.name .. "=" .. tostring(sc.value) end
        note = note .. "，材质数值参数 " .. (#all > 0 and table.concat(all, " ") or "无") .. "，清零 " .. (#zs > 0 and table.concat(zs, " ") or "无")
    end
    -- 模型最低点（脚底）在中心下方多少厘米：落地走路用它算站多高（实机：按 21cm 猜，整只陷在地下）
    local minZ = nil
    for _, sec in ipairs(mesh.sections) do
        local pz = sec.pivot and sec.pivot.Z or 0
        for _, v in ipairs(sec.verts) do
            local z = v.Z + pz
            if minZ == nil or z < minZ then minZ = z end
        end
    end
    M.lastMinZ = minZ
    if minZ then note = note .. string.format("，脚底在中心下方 %.0f 厘米", -minZ) end
    if cfg.HDCastShadow ~= false then note = note .. "，投影子" end
    if paramNote then note = note .. "。材质原来的" .. paramNote end
    M.lastLit = usedLit
    return comp, note, used ~= nil, parts, usedLit
end

return M
