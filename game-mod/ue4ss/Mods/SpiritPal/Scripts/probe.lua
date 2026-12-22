-- 高清模型检查（诊断快捷键 Ctrl+Shift+F10 时顺带跑一次，结果写进 runtime/spiritpal.log，行首是“高清模型检查”）。
-- 想知道：不用虚幻编辑器、在游戏里直接把 .glb 的几万个面和贴图画出来，这个游戏支不支持。
--   1. 程序生成网格：ProceduralMeshComponent（插件）或 UE5 的 DynamicMeshComponent
--   2. 运行时读贴图文件：KismetRenderingLibrary.ImportFileAsTexture2D
--   3. 能挂贴图的现成材质（引擎自带、带贴图参数的）
-- 只在按诊断键时跑，不影响平时的性能。
local U = require("util")

local M = {}

local function log(s) U.log("高清模型检查 " .. s) end

local function has(path)
    local o = U.find(path)
    return o ~= nil, o
end

function M.run(body, world, scriptsDir)
    -- 1. 类和函数在不在
    local checks = {
        { "程序生成网格组件", "/Script/ProceduralMeshComponent.ProceduralMeshComponent" },
        { "程序网格：建面函数", "/Script/ProceduralMeshComponent.ProceduralMeshComponent:CreateMeshSection_LinearColor" },
        { "UE5 动态网格组件", "/Script/GeometryFramework.DynamicMeshComponent" },
        { "UE5 几何脚本：加三角形", "/Script/GeometryScriptingCore.GeometryScriptLibrary_MeshBasicEditFunctions" },
        { "读贴图文件", "/Script/Engine.KismetRenderingLibrary:ImportFileAsTexture2D" },
        { "读贴图内存", "/Script/Engine.KismetRenderingLibrary:ImportBufferAsTexture2D" },
        { "运行时 glTF 插件", "/Script/glTFRuntime.glTFRuntimeFunctionLibrary" },
    }
    for _, c in ipairs(checks) do
        log(c[1] .. "：" .. (has(c[2]) and "有" or "没有") .. "（" .. c[2] .. "）")
    end
    -- 2. 带贴图参数、可以拿来贴模型贴图的引擎材质
    for _, p in ipairs({
        "/Engine/EngineMaterials/Widget3DPassThrough.Widget3DPassThrough",
        "/Engine/EngineMaterials/DefaultMaterial.DefaultMaterial",
        "/Engine/EngineMaterials/WorldGridMaterial.WorldGridMaterial",
        "/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial",
        "/Engine/EngineDebugMaterials/VertexColorMaterial.VertexColorMaterial",
        "/Engine/EngineDebugMaterials/VertexColorViewMode_ColorOnly.VertexColorViewMode_ColorOnly",
    }) do
        local ok, m = pcall(LoadAsset, p)
        log("材质 " .. p .. "：" .. ((ok and U.valid(m)) and "能加载" or "加载不了"))
    end
    -- 3. 真试一下：在精灵身上画一个彩色三角形（10 秒后自己消失）
    if has("/Script/ProceduralMeshComponent.ProceduralMeshComponent") and body and body:alive() then
        local comp, err = body:_addComponent("/Script/ProceduralMeshComponent.ProceduralMeshComponent")
        if not comp then
            log("试画三角形：组件加不上（" .. tostring(err) .. "）")
        else
            local ok, e = pcall(function()
                comp:CreateMeshSection_LinearColor(0,
                    { { X = 0, Y = -40, Z = 60 }, { X = 0, Y = 40, Z = 60 }, { X = 0, Y = 0, Z = 130 } },
                    { 0, 1, 2 },
                    { { X = -1, Y = 0, Z = 0 }, { X = -1, Y = 0, Z = 0 }, { X = -1, Y = 0, Z = 0 } },
                    { { X = 0, Y = 0 }, { X = 1, Y = 0 }, { X = 0.5, Y = 1 } },
                    {}, {}, {},
                    { { R = 1, G = 0, B = 0, A = 1 }, { R = 0, G = 1, B = 0, A = 1 }, { R = 0, G = 0, B = 1, A = 1 } },
                    {}, false, false)
            end)
            local n = U.call(comp, "GetNumSections")
            log("试画三角形：" .. (ok and "调用成功" or ("出错 " .. tostring(e))) .. "，网格段数=" .. tostring(n)
                .. "（段数是 1 就说明能画；请看精灵头顶有没有一个红绿蓝三角形）")
            if type(ExecuteWithDelay) == "function" then
                ExecuteWithDelay(10000, function() ExecuteInGameThread(function() U.ok(comp, "K2_DestroyComponent", comp) end) end)
            end
        end
    end
    -- 4. 真试一下读贴图文件
    local rl = U.find("/Script/Engine.Default__KismetRenderingLibrary")
    if rl and scriptsDir then
        local png = scriptsDir .. "/probe.png"
        local ok, tex = pcall(function() return rl:ImportFileAsTexture2D(world, png) end)
        local w = ok and U.valid(tex) and U.call(tex, "Blueprint_GetSizeX") or nil
        log("试读贴图 " .. png .. "：" .. ((ok and U.valid(tex)) and ("成功，宽 " .. tostring(w)) or ("失败 " .. tostring(tex))))
    end
    -- 5. 受光照材质候选：游戏已加载的材质实例里，带底色贴图的（高清模型 auto 按这个顺序用；
    --    第一个效果不好时，在 config.lua 设 HDMaterialSkip = 1、2 …… 试下一个）
    local okm, HD = pcall(require, "hdmesh")
    if okm then
        HD._mics = nil
        local okc, list = pcall(HD.scanMIC, (body and body.cfg) or {})
        if not okc then
            log("受光照材质候选：查找出错 " .. tostring(list))
        else
            log("受光照材质候选：" .. #list .. " 个（只列前 15）")
            for i = 1, math.min(#list, 15) do
                local c = list[i]
                log(string.format("  %d. %s 底色参数=%s 分数=%d 母材质=%s 全部贴图：%s", i, c.path, c.param, c.score,
                    c.base, c.desc))
            end
        end
    end
end

return M
