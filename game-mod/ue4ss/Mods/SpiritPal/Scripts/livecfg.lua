-- 实时设置：每 2 秒读一次 runtime/settings.txt（由“零伴设置”页面写入），内容变了就立即生效，不用重进游戏。
-- 文件格式：每行 "键\t值"，# 开头为注释。只接受下面白名单里的键，其它一律忽略。
-- 没有这个文件时完全使用 config.lua 的默认值。
local U = require("util")

local M = {}

local NUM = {
    Scale = { 0.4, 2.5 }, SideOffset = { 20, 250 }, HeightOffset = { 20, 220 }, BackOffset = { -60, 120 },
    LightIntensity = { 0, 5000 }, LightRadius = { 50, 800 }, BubbleFontSize = { 12, 40 },
    WingAmplitude = { 0.3, 1.8 }, IdleOrbitRadius = { 40, 250 },
    PerchDelay = { 2, 60 }, PerchSide = { 0, 80 }, PerchHeight = { 20, 140 },
    FlyZDeadband = { 0, 200 }, FlyZFollow = { 0.1, 10 }, FlyZCenter = { 0, 5 }, FlyZAirSpeed = { 50, 1000 }, FlyZAirHold = { 0, 5 }, HumanLeanScale = { 0, 1 }, HumanBobScale = { 0, 2 }, HumanFlowPerFrame = { 0, 30 }, HumanFlowStepDeg = { 0.05, 3 }, HumanAttention = { 0, 2 }, HumanAttnYaw = { 0, 20 }, HumanAttnAway = { 0, 1 }, HumanHeadIdleScale = { 0, 1 }, HumanBreathDeg = { 0, 5 }, HumanNodDeg = { 0, 20 }, HumanGaze = { 0, 2 }, HumanHeadScale = { 0.8, 1.2 }, HumanBodyBreath = { 0, 0.1 }, HumanFlowAmp = { 0, 3 }, HumanFlowDebug = { 0, 1 }, FollowDebug = { 0, 1 }, AvoidCenterMaxPush = { 0, 300 }, FlyZLead = { 0, 1 }, HumanTalkPose = { 0, 1 }, HumanTalkGesture = { 0, 1 }, HumanGestureEvery = { 0.5, 5 }, HumanGestureRest = { 0, 10 }, HumanGestureMax = { 0, 9 }, PoseSkipSame = { 0, 1 }, PoseDebug = { 0, 1 }, HumanActPoses = { 0, 1 }, BuddyMatProbe = { 0, 1 }, HumanFloatLayer = { 0, 1 }, HumanFloatSide = { 0, 0.5 }, HumanFloatUp = { 0, 0.5 }, HumanFastBob = { 0, 0.2 }, HumanFastBobHz = { 0.1, 3 }, HumanYawDrift = { 0, 30 }, HumanGlanceBody = { 0, 180 }, HumanGlanceHead = { 0, 80 }, HumanAnchorStill = { 0, 1 }, AnchorTurnRate = { 0, 10 }, LeadSmoothRate = { 0.5, 30 }, HumanAvoidUpScale = { 0, 1 }, HumanAccelLean = { 0, 0.2 }, HumanAccelLeanMul = { 1, 5 }, HumanLeanHz = { 0.2, 5 }, HumanLeanDamp = { 0.1, 2 }, BuddyUnlitBrightness = { 0.1, 2 }, FlyZLeadDead = { 0, 300 }, HumanIdleTurnToCamera = { 0, 180 }, HumanTalkTurn = { 0, 180 }, TalkWhileMovingFaceFwd = { 0, 1 }, TalkMoveHead = { 0, 60 }, HumanBubbleUp = { 0, 3 }, HumanBubbleOffset = { -200, 200 }, BubbleScreenW = { 0, 10000 }, BubbleSideGap = { 0, 400 }, HumanLayerSwayScale = { 0, 1 }, BuddyMatFade = { -5, 5 }, FlyZLeadMax = { 0, 200 }, PoseHold = { 0, 3 }, PoseFlyBlend = { 0.1, 5 }, PoseLegLag = { 0, 0.8 }, HumanFlyEnter = { 0, 1000 }, HumanFlyExit = { 0, 1000 }, HumanLandStill = { 0, 10 }, BodyClearance = { 0, 200 }, BodyAbove = { 0, 300 }, BodyBelow = { 0, 300 }, HumanLandLag = { 0, 1000 }, HumanBlink = { 0, 1 }, BlinkEvery = { 0.5, 30 }, BlinkTime = { 0.03, 1 }, BlinkClosed = { 0, 1 }, HairWind = { 0, 1 }, Rotor = { 0, 1 }, RotorHz = { 0, 10 }, RotorFastHz = { 0, 12 }, RotorDozeHz = { 0, 5 }, RotorTau = { 0.05, 5 }, DozeFx = { 0, 1 }, DozeAfter = { 0, 600 }, DozeDur = { 2, 30 }, BubbleHz = { 0.1, 2 }, ZzzYawSign = { -1, 1 }, HairWindMul = { 0, 5 }, HairFlapHz = { 0, 6 }, HairFlapDeg = { 0, 30 }, HairSpringHz = { 0.2, 6 }, HairSpringDamp = { 0.05, 2 }, SkirtWind = { 0, 1 }, SkirtWindDeg = { 0, 40 }, SkirtFlapDeg = { 0, 20 }, SkirtWindMaxDeg = { 0, 45 }, BuddyBrightness = { 0.2, 2 }, BuddyContrast = { 0.5, 2 }, BuddySaturation = { 0.3, 1.5 }, BlinkTalkMul = { 0.1, 2 },
    HumanBangs = { 0, 1 }, HumanBangAmp = { 0, 4 }, HumanBangSign = { -1, 1 },
    HumanMouth = { 0, 1 }, HumanMouthAmp = { 0, 1.5 }, SkirtSwayDeg = { 0, 12 }, HairWaveLag = { 0, 1.5 }, HairWindMax = { 0, 2 }, HairInertia = { 0, 3 }, HairInertiaHz = { 0.3, 5 }, HairInertiaDamp = { 0.05, 1.5 },
    PoseBlend = { 0.1, 3 }, HumanSwayScale = { 0, 2 }, HumanHairSway = { 0, 30 },
    BuddyScale = { 0.01, 200 }, SizeBaseH = { 10, 200 }, SizeSideK = { 0, 3 }, SizeUpK = { 0, 2 }, SizeFootK = { 0, 2 }, SizeRunBackK = { 0, 3 }, SizeClearK = { 0, 2 }, SizeAvoidK = { 0, 2 }, SizeCorridorK = { 0, 2 }, BuddyCharMaterialSkip = { 0, 20 }, BuddyYaw = { -180, 180 }, BuddyFootOffset = { -100, 200 },
}
-- 改了这些键要把精灵重新生成一遍才看得到（虚幻打包的模型：模型、大小、朝向、脚底高度）
local REBUILD = { BuddyCopyCharRender = true, BuddyCharNeutral = true, BuddyCharDry = true, BuddyAsset = true, BuddyScale = true, SizeFootK = true, SizeBaseH = true, BuddyYaw = true, BuddyFootOffset = true, BuddyAnimate = true, BuddyMaterial = true, BuddyAnimMode = true, BuddyCharMaterialSkip = true, BuddyCharFill = true, BuddyCharTexture = true, BuddyCharMaterialMatch = true, BuddyCharScalar = true, BuddyCharSource = true, BuddyCharVector = true, BuddyMatScalars = true, BuddyMatFade = true, BuddyMatVectors = true, BuddyUnlitBrightness = true, BuddyBrightness = true, BuddyUnlitTexture = true, BuddyContrast = true, BuddySaturation = true, BuddyUnlitSatSet = true, BuddyUnlitSatLevels = true, BuddyUnlitParent = true, BuddyUnlitTexParam = true, BuddyUnlitScalars = true, BuddyUnlitVectors = true, HumanMaterial = true }
-- 头顶名字（ShowName / ShowNameTag）不从 settings.txt 读：默认不显示，老设置里开着的也不能把它顶回来
local BOOL = { ShowBubble = true, HideInCombat = true, BuddyAnimate = true, BuddyCharNeutral = true, BuddyCharDry = true, BuddyCopyCharRender = true }
local COLOR = { BodyColor = "body", WingColor = "wing", AccentColor = "accent", HairColor = "hair" }
-- 写空值表示清掉的键（实机：PoseForce=doze 后写空清不掉，一直在打瞌睡）
local CLEARABLE = { PoseForce = true }
local STR = { Mode = true, NameTag = true, BossBehavior = true, IdleStyle = true, Skin = true, PoseForce = true, BuddyMatScalars = true, BuddyMatVectors = true, BlinkAxis = true, RotorAxis = true }

local function parseColor(s)
    local r, g, b = (s or ""):match("^%s*([%d%.]+)%s*,%s*([%d%.]+)%s*,%s*([%d%.]+)")
    r, g, b = tonumber(r), tonumber(g), tonumber(b)
    if not (r and g and b) then return nil end
    local function c(x) return math.max(0, math.min(1, x)) end
    return { R = c(r), G = c(g), B = c(b) }
end

local function readFile(path)
    local f = io.open(path, "rb")
    if not f then return nil end
    local s = f:read("*a")
    f:close()
    return s
end

-- 把一份设置应用到 cfg 和正在运行的精灵上。返回实际生效的键数。
function M.apply(text, cfg, S)
    local n, colors = 0, {}
    for line in (text or ""):gmatch("[^\r\n]+") do
        local k, v = line:match("^%s*([%w_]+)%s*\t%s*(.-)%s*$")
        if k and not line:match("^%s*#") then
            if NUM[k] then
                local x = tonumber(v)
                if x then
                    x = math.max(NUM[k][1], math.min(NUM[k][2], x))
                    if cfg[k] ~= x then
                        cfg[k] = x
                        if k == "Scale" then S.scaleSet = false end
                        if REBUILD[k] then S.pendingSkin = S.pendingSkin or S.skinId or cfg.Skin end
                    end
                    n = n + 1
                end
            elseif BOOL[k] then
                local b = (v == "1" or v == "true")
                if REBUILD[k] and cfg[k] ~= b and not (cfg[k] == nil and b) then S.pendingSkin = S.pendingSkin or S.skinId or cfg.Skin end
                cfg[k] = b
                n = n + 1
            elseif k == "BuddyMaterial" or k == "BuddyAnimMode" or k == "BuddyCharFill" or k == "BuddyCharTexture" or k == "BuddyCharMaterialMatch" or k == "BuddyCharScalar" or k == "BuddyCharSource" or k == "BuddyCharVector" or k == "BuddyUnlitParent" or k == "BuddyUnlitTexParam" or k == "BuddyUnlitScalars" or k == "BuddyUnlitVectors" or k == "HumanMaterial" or k == "BuddyUnlitTexture" or k == "BuddyUnlitSatSet" or k == "BuddyUnlitSatLevels" then
                if (cfg[k] or "") ~= v then
                    cfg[k] = v
                    S.pendingSkin = S.pendingSkin or S.skinId or cfg.Skin
                end
                n = n + 1
            elseif COLOR[k] then
                local c = parseColor(v)
                if c then cfg[k] = c; colors[COLOR[k]] = c; n = n + 1 end
            elseif k == "LightColor" then
                local c = parseColor(v)
                if c then
                    cfg.LightColor = { R = c.R * 255, G = c.G * 255, B = c.B * 255 }
                    if S.body and U.valid(S.body.light) then
                        U.ok(S.body.light, "SetLightColor", { R = c.R, G = c.G, B = c.B, A = 1 }, true)
                    end
                    n = n + 1
                end
            elseif k == "CombatMode" or (k == "CombatBehavior" and v == "hide") then
                -- 战斗时怎么办改用新键 CombatMode：老 settings.txt 里存的 CombatBehavior = dodge 不再认（进战斗一定飞走）
                if v == "hide" or v == "dodge" then
                    cfg.CombatBehavior = v
                    cfg.HideInCombat = (v == "hide")
                    n = n + 1
                end
            elseif k == "BuddyAsset" then
                -- 虚幻打包的模型：写打包时的名字（比如 MyBuddy）或完整路径；空或 none 表示不用
                if cfg.BuddyAsset ~= v then
                    cfg.BuddyAsset = v
                    S.pendingSkin = S.pendingSkin or S.skinId or cfg.Skin
                end
                n = n + 1
            elseif STR[k] and (v ~= "" or REBUILD[k] or CLEARABLE[k]) then
                -- 实测：BuddyMatScalars 改了模型不重新生成（这里原来不看 REBUILD）；写空值表示清掉
                local nv = (v ~= "") and v or nil
                if REBUILD[k] and cfg[k] ~= nv then S.pendingSkin = S.pendingSkin or S.skinId or cfg.Skin end
                cfg[k] = nv
                if k == "Mode" and S.follow then S.follow:setMode(v) end
                if k == "Skin" and S.skinId ~= v then S.pendingSkin = v end
                n = n + 1
            end
        end
    end
    -- 记下玩家配色（精灵重新生成时也用上）；没生成时只记不画
    if next(colors) and S.body and S.body.setColors then
        if S.body:alive() then
            S.body:setColors(colors)
        else
            for key, c in pairs(colors) do S.body.userColors[key] = c end
            if not S.body.skin then for key, c in pairs(colors) do S.body.colors[key] = c end end
        end
    end
    return n
end

-- 每帧调用，内部限流到每 2 秒读一次文件
function M.poll(S, cfg, runtime, now)
    if now < (S.nextLiveCfg or 0) then return end
    S.nextLiveCfg = now + 2
    local text = readFile(runtime .. "/settings.txt")
    if text == nil or text == S.liveCfgText then return end
    S.liveCfgText = text
    local ok, n = pcall(M.apply, text, cfg, S)
    if ok then U.log("实时设置已更新（" .. tostring(n) .. " 项）") else U.warn("livecfg", n) end
end

return M
