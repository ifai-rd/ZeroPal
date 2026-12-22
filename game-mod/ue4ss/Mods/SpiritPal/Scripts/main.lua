-- SpiritPal（零伴）· 影之刃零 AI 飞行陪伴精灵 —— 游戏内部分（UE4SS Lua）
-- 负责：生成并驱动小精灵跟随飞行、头顶气泡字幕、导出游戏状态/事件给桌面陪伴程序、执行程序发来的指令。
-- 所有引擎调用都在游戏线程里进行；任何一步出错只关闭对应功能，不影响游戏。
local VERSION = "1.5.0"

-- 定位本 mod 目录（.../ue4ss/Mods/SpiritPal）
local function modDir()
    local src = debug.getinfo(1, "S").source or ""
    src = src:gsub("^@", ""):gsub("\\", "/")
    local dir = src:match("^(.*)/Scripts/[^/]+$")
    return dir or "ue4ss/Mods/SpiritPal"
end
local MOD_DIR = modDir()
local RUNTIME = MOD_DIR .. "/runtime"

local U = require("util")
U.setLogFile(RUNTIME .. "/spiritpal.log")
do local f = io.open(RUNTIME .. "/spiritpal.log", "wb"); if f then f:close() end end

local cfg = require("config")
local Follow = require("follow")
local Body = require("body")
local Bubble = require("bubble")
local Bridge = require("bridge")
local GameState = require("gamestate")
local LiveCfg = require("livecfg")
local Dialogue = require("dialogue")
local Medicine = require("medicine")
local Skin = require("skin")
local UEHelpers = require("UEHelpers")

U.log("v" .. VERSION .. " 加载中，目录=" .. MOD_DIR)

-- 读形象文件；读不到就用内置的阿萤
local function loadSkin(name)
    if not name or name == "" or name == "ayin" then return nil, "ayin" end
    local sk, err = Skin.load(name, MOD_DIR)
    if not sk then
        U.log("形象 " .. tostring(name) .. " 读取失败，用阿萤：" .. tostring(err))
        return nil, "ayin"
    end
    if type(err) == "table" and #err > 0 then U.log("形象 " .. name .. " 提示：" .. table.concat(err, "；")) end
    return sk, name
end
local initialSkin, initialSkinId = loadSkin(cfg.Skin)

local S = {
    enabled = cfg.Enabled ~= false,
    userHidden = false,
    follow = Follow.new(cfg),
    ground = require("ground").new(cfg),
    body = Body.new(cfg, initialSkin),
    skinId = initialSkinId,
    pendingSkin = nil,
    bubble = Bubble.new(cfg),
    bridge = cfg.BridgeEnabled and Bridge.new(RUNTIME) or nil,
    gs = nil,
    worldKey = nil,
    lastClock = nil,
    talkingUntil = 0,
    talking = false,
    emoteExcite = 0, emoteUntil = 0,
    nextState = 0, nextInbox = 0, nextGS = 0,
    spawnRetryAt = 0, spawnFails = 0,
    faults = 0,
    snapshot = {},
    lastHiddenReason = nil,
    normalView = {},      -- 正常游戏时的视角目标类型
    playerActive = false, -- 玩家这一帧是否在移动（说明不是过场）
    scaleSet = false,
    lockedSince = nil,    -- 视角和移动输入都被游戏锁住的起始时间（过场动画常见；每 0.25 秒看一次）
    leave = nil,          -- 正在飞走 / 飞回来：{ kind = "out"|"in", t = 0..1 }
    softGone = false,     -- 是因为打架 / 打 Boss 飞走的（回来时要飞回来）
    npcTalkUntil = 0,     -- 游戏里的人物在说话，到这个时间为止（os.clock）
}

local function emit(name, data)
    if S.bridge then S.bridge:event(name, data) end
    if cfg.Debug then U.log("事件 " .. name .. " " .. U.json(data or {})) end
end
S.gs = GameState.new(cfg, emit)

---------------------------------------------------------------- 上下文
local function context()
    local pc = UEHelpers.GetPlayerController()
    if not U.valid(pc) then return nil end
    local pawn = U.field(pc, "Pawn")
    if not U.valid(pawn) then return nil end
    local world = U.call(pawn, "GetWorld")
    if not U.valid(world) then return nil end
    if not U.valid(S.statics) then S.statics = U.find("/Script/Engine.Default__GameplayStatics") end
    local statics = S.statics
    if not statics then return nil end
    return { pc = pc, pawn = pawn, world = world, statics = statics }
end

-- 返回 镜头 yaw、镜头管理器、镜头 pitch、镜头位置（拿不到就是 nil）
local function cameraYaw(ctx)
    local cam = U.field(ctx.pc, "PlayerCameraManager")
    if U.valid(cam) then
        local r = U.call(cam, "GetCameraRotation")
        if r and U.num(r.Yaw) then
            return r.Yaw, cam, U.num(r.Pitch) and r.Pitch or 0, U.vec(U.call(cam, "GetCameraLocation"))
        end
    end
    local r = U.call(ctx.pc, "GetControlRotation")
    return (r and U.num(r.Yaw)) or 0, cam, 0, nil
end

-- 现在算不算在战斗：游戏状态判断（挨打、Boss 血条）或刚按过攻击键
local function inCombat()
    return (S.gs and S.gs.combat) or os.clock() < (S.attackUntil or 0)
end

-- 是否应该隐藏，返回原因
-- 打架 / 打 Boss 时不是“啪”一下消失：先往上、往旁边飞走并缩小，再隐身；回来时从那边飞回来
-- 过场动画、暂停、玩家手动隐藏还是马上藏（过场一帧都不该看到她）
-- 跟 NPC 对话（npc_talk、镜头被锁的对话 input_locked）也飞开，别挡画面（“对话的时候也得飞走”）
local SOFT_HIDE = { combat = true, boss = true, npc_talk = true, input_locked = true }
local function easeIn(t) return t * t end
local function easeOut(t) return 1 - (1 - t) * (1 - t) end
local function leaveOffset(out, yaw, e)
    local r = math.rad(yaw or 0)
    local sgn = (S.follow.mode == "shoulder_left") and -1 or 1
    local side = (cfg.LeaveSide or 140) * e * sgn
    return { X = out.pos.X - math.sin(r) * side, Y = out.pos.Y + math.cos(r) * side, Z = out.pos.Z + (cfg.LeaveRise or 220) * e }
end
-- 返回这一帧的位置和额外缩放；位置是 nil 表示该藏起来
local function leaveStep(reason, out, yaw, dt)
    local outSec, inSec = cfg.LeaveSeconds or 0.9, cfg.ArriveSeconds or 0.7
    if reason ~= nil and not SOFT_HIDE[reason] then
        S.leave = nil
        return nil, 1
    end
    if reason ~= nil then
        if S.softGone then return nil, 1 end
        if outSec <= 0 or S.body.hidden then S.softGone, S.leave = true, nil; return nil, 1 end
        if not S.leave or S.leave.kind ~= "out" then
            -- 正在飞回来又要走：从当前进度接着往外飞，不跳
            S.leave = { kind = "out", t = (S.leave and S.leave.kind == "in") and (1 - S.leave.t) or 0 }
            S.follow:pulseHop()
        end
        S.leave.t = S.leave.t + dt / outSec
        if S.leave.t >= 1 then
            S.leave, S.softGone, S.scaleSet = nil, true, false
            return nil, 1
        end
        local e = easeIn(S.leave.t)
        return leaveOffset(out, yaw, e), 1 - 0.9 * e
    end
    if S.softGone then
        S.softGone = false
        if inSec > 0 then S.leave = { kind = "in", t = 0 }; S.leaveJump = true end
    end
    if S.leave and S.leave.kind == "out" then S.leave = { kind = "in", t = 1 - S.leave.t } end
    if S.leave and S.leave.kind == "in" then
        S.leave.t = S.leave.t + dt / inSec
        if S.leave.t >= 1 then
            S.leave, S.scaleSet = nil, false
            return out.pos, 1
        end
        local e = 1 - easeOut(S.leave.t)
        return leaveOffset(out, yaw, e), 1 - 0.9 * e
    end
    return out.pos, 1
end

local function hiddenReason(ctx, cam)
    if not S.enabled or S.userHidden then return "user" end
    if cfg.HideWhenPaused then
        local ok, paused = pcall(function() return ctx.statics:IsGamePaused(ctx.world) end)
        if ok and paused == true then return "paused" end
    end
    if cfg.HideInCutscene then
        if U.field(ctx.pc, "bCinematicMode") == true then return "cinematic" end
        if U.field(ctx.pawn, "bHidden") == true then return "player_hidden" end
        -- 有的 CG 不开 bCinematicMode：视角和移动都被锁住超过 1.5 秒也算过场（处决、受身这种短锁不算）
        if S.lockedSince and os.clock() - S.lockedSince > (cfg.InputLockCutsceneSeconds or 1.5) then return "input_locked" end
        if U.valid(cam) then
            local ok, target = pcall(function() return cam:GetViewTarget() end)
            if ok and U.valid(target) and U.addr(target) ~= U.addr(ctx.pawn) then
                local cls = ""
                pcall(function() cls = target:GetClass():GetFName():ToString() end)
                if S.playerActive then
                    -- 玩家正在操作角色时看到的视角目标类型 = 正常游戏镜头
                    S.normalView[cls] = true
                elseif not S.normalView[cls] then
                    local owner = U.call(target, "GetOwner")
                    if U.addr(owner) ~= U.addr(ctx.pawn) and U.addr(owner) ~= U.addr(ctx.pc) then return "viewtarget" end
                end
            end
        end
    end
    -- 游戏人物在说话：飞开；对话中间停顿几秒不飞回来，免得一句一飞
    if cfg.HideWhenNpcTalk ~= false and (S.npcTalkUntil or 0) > 0 and os.clock() < S.npcTalkUntil + (cfg.NpcTalkReturnDelay or 6) then return "npc_talk" end
    if cfg.HideInCombat or cfg.CombatBehavior == "hide" then
        -- 不靠 Boss 识别（实机那只 Boss 没认出来）：只要在打架就飞走；脱战后再等几秒才回来
        if inCombat() then S.combatSeen = os.clock(); return "combat" end
        if S.combatSeen and os.clock() - S.combatSeen < (cfg.CombatReturnDelay or 3) then return "combat" end
    end
    -- 打 Boss 时别挡画面：3D 精灵藏起来，话照说（桌面右下角的小圆头像会冒字幕）
    if cfg.BossBehavior ~= "follow" and S.gs and S.gs.boss then return "boss" end
    -- 镜头被挤得太近（比如贴墙），精灵会糊在脸上，先隐身
    if S.follow.tooClose then return "camera_close" end
    return nil
end

---------------------------------------------------------------- 指令
local EMOTES = {
    happy = { excite = 0.8, hop = true, secs = 1.6 },
    excited = { excite = 1.0, hop = true, secs = 2.0 },
    surprised = { excite = 1.0, hop = true, secs = 1.0 },
    angry = { excite = 1.0, hop = false, secs = 2.0 },
    smug = { excite = 0.5, hop = true, secs = 1.5 },
    sad = { excite = 0.0, hop = false, secs = 2.5 },
    neutral = { excite = 0.0, hop = false, secs = 0.1 },
    -- 按说话键时她跳一下很奇怪。改成不跳，转头看主角一眼（像在听）
    listen = { excite = 0.2, hop = false, secs = 1.0, look = 2.0 },
}

local function parseColor(s)
    local r, g, b = tostring(s or ""):match("^%s*([%d%.]+)%s*,%s*([%d%.]+)%s*,%s*([%d%.]+)")
    r, g, b = tonumber(r), tonumber(g), tonumber(b)
    if r and g and b then return { R = r, G = g, B = b } end
end

local function runCommand(c)
    local cmd = c[1]
    if cmd == "say" then
        S.bubble:say(c[2] or "", tonumber(c[3]))
    elseif cmd == "talk" then
        S.talking = c[2] == "1"
        S.talkingUntil = os.clock() + (tonumber(c[3]) or 30)
    elseif cmd == "emote" then
        local e = EMOTES[c[2] or ""]
        if e then
            S.emoteExcite = e.excite
            S.emoteUntil = os.clock() + e.secs
            if e.hop then S.follow:pulseHop() end
            if e.look then S.follow:lookAtPlayer(e.look) end
        end
    elseif cmd == "visible" then
        S.userHidden = c[2] == "0"
    elseif cmd == "mode" then
        S.follow:setMode(c[2])
    elseif cmd == "skin" then
        S.pendingSkin = c[2]
    elseif cmd == "colors" then
        local cols = {}
        cols.body = parseColor(c[2]); cols.wing = parseColor(c[3]); cols.accent = parseColor(c[4])
        S.body:setColors(cols)
    elseif cmd == "name" then
        cfg.NameTag = c[2] or cfg.NameTag
    elseif cmd == "clear" then
        S.bubble:clear()
    elseif cmd == "scan_nearby" then
        -- 陪伴程序问攻略时要：扫一次附近的敌人，结果放进下一次 state.json（nearby）
        S.pendingScan = { id = c[2] or "", radius = tonumber(c[3]) }
    elseif cmd == "ping" then
        emit("pong", { version = VERSION })
    end
end

---------------------------------------------------------------- 每帧
local function frame()
    local now = os.clock()
    local dt = S.lastClock and (now - S.lastClock) or 0.016
    S.lastClock = now
    -- 统计实际刷新率（诊断用）
    S.perfFrames = (S.perfFrames or 0) + 1
    if not S.perfT0 then S.perfT0 = now end
    if now - S.perfT0 >= 2 then
        S.updateHz = math.floor(S.perfFrames / (now - S.perfT0) + 0.5)
        S.perfFrames, S.perfT0 = 0, now
    end

    -- 指令（就算没进地图也要读，保证“清空”之类能及时生效）
    if S.bridge and now >= S.nextInbox then
        S.nextInbox = now + cfg.InboxIntervalMs / 1000
        for _, c in ipairs(S.bridge:poll()) do
            local ok, err = pcall(runCommand, c)
            if not ok then U.warn("cmd", err) end
        end
    end

    -- 设置页面改的选项，实时生效
    LiveCfg.poll(S, cfg, RUNTIME, now)

    local ctx = context()
    if not ctx then
        S.bubble:hideAll()
        if S.bridge and now >= S.nextState then
            S.nextState = now + 1
            S.bridge:writeState({ inGame = false, t = os.time(), version = VERSION })
        end
        return
    end

    -- 换图：旧 Actor 已随旧世界销毁
    local wk = U.addr(ctx.world)
    if wk ~= S.worldKey then
        S.worldKey = wk
        S.body.actor = nil
        S.body.parts = {}
        S.scaleSet = false
        S.follow.pos = nil
        S.spawnRetryAt = now + 1.5   -- 等场景稳定一点再生成
    end

    -- 游戏状态与事件
    if now >= S.nextGS then
        S.nextGS = now + 0.25
        local ok, snap = pcall(function() return S.gs:update(ctx) end)
        if ok then S.snapshot = snap else U.warn("gamestate", snap) end
        -- 输入锁只读两个字段，跟着游戏状态 4 次/秒，不加每帧的引擎调用
        local look, move = U.field(ctx.pc, "IgnoreLookInput"), U.field(ctx.pc, "IgnoreMoveInput")
        if type(look) == "number" and type(move) == "number" and look > 0 and move > 0 then
            S.lockedSince = S.lockedSince or now
        else
            S.lockedSince = nil
        end
    end

    if S.pendingScan then
        local req = S.pendingScan
        S.pendingScan = nil
        local ok, list = pcall(S.gs.scanNearby, S.gs, ctx.pawn, req.radius or cfg.NearbyScanRadius or 6000,
            (req.radius and req.radius <= 0) and 200 or 12)
        if not ok then U.warn("scan", list); list = {} end
        S.nearby = { id = req.id, list = list }
        S.nextState = 0   -- 马上写出去，陪伴程序在等
        if req.radius and req.radius <= 0 then
            local names = {}
            for _, e in ipairs(list) do names[#names + 1] = string.format("%s(%s 血%s @%d,%d,%d)", e.name, tostring(e.cls), tostring(e.max), e.x, e.y, e.z) end
            U.log("诊断 整张图的敌人：" .. (#names > 0 and table.concat(names, "、") or "（没有）"))
        end
    end

    local yaw, cam, camPitch, camPos = cameraYaw(ctx)
    local v0 = U.vec(U.call(ctx.pawn, "GetVelocity"))
    S.playerActive = v0 ~= nil and (v0.X * v0.X + v0.Y * v0.Y) > 2500 and U.field(ctx.pc, "bCinematicMode") ~= true
    local reason = hiddenReason(ctx, cam)
    -- 过场动画 / 暂停：陪伴程序不说话，也不算“站着发呆”（只用上面已经算好的原因，不多调引擎）
    S.gs.quiet = reason == "cinematic" or reason == "viewtarget" or reason == "player_hidden" or reason == "paused"
        or reason == "input_locked"

    -- 换形象（设置页改了 Skin）
    if S.pendingSkin then
        local want = S.pendingSkin
        S.pendingSkin = nil
        local sk, id = loadSkin(want)
        S.skinId = id
        S.body:setSkin(sk)
        S.spawnRetryAt = 0
        U.log("换形象：" .. id)
        emit("skin_changed", { skin = id })
    end

    -- 生成身体
    if not S.body:alive() and now >= S.spawnRetryAt then
        local ok, err = S.body:spawn(ctx.world, ctx.pawn)
        if ok then
            U.log("精灵已生成：" .. U.json(S.body.report))
            S.spawnFails = 0
            S.body.hidden = false
            S.scaleSet = false
        else
            S.spawnFails = S.spawnFails + 1
            S.spawnRetryAt = now + math.min(30, 2 * S.spawnFails)
            U.warn("spawn", err)
        end
    end

    local talkingNow = S.talking and now < S.talkingUntil
    local excite = now < S.emoteUntil and S.emoteExcite or 0
    local ploc = U.vec(U.call(ctx.pawn, "K2_GetActorLocation"))
    if not ploc then return end
    local pvel = U.vec(U.call(ctx.pawn, "GetVelocity")) or { X = 0, Y = 0, Z = 0 }

    -- 用游戏自己的帧间隔，动画和画面同步（os.clock 只有毫秒精度，会抖）
    local wdt = U.call(ctx.statics, "GetWorldDeltaSeconds", ctx.world)
    if U.num(wdt) and wdt > 0 and wdt < 0.25 then dt = wdt end
    dt = math.max(0.001, math.min(dt, 0.1))
    S.gameFps = S.gameFps and (S.gameFps + (1 / dt - S.gameFps) * 0.05) or 1 / dt

    -- 落地走路（高清模型才走；小方块精灵一直飞）：玩家脚底高度 + 精灵脚下的地面，射线 5 次/秒
    local canWalk = cfg.GroundWalk ~= false and S.body.hasHD == true
    local footZ, groundZ = nil, nil
    if canWalk then footZ, groundZ = S.ground:update(now, ctx.world, ctx.pawn, ploc, S.follow.groundSpot or S.follow.pos, S.body.actor) end

    -- 躲东西：每 0.15 秒从角色肩膀高度往她想去的位置打一条射线（每帧平均约 0.1 次引擎调用），射线出错 3 次就不打了
    if cfg.AvoidObstacles ~= false and S.body.actor and (S.clearFails or 0) < 3 and now >= (S.nextClear or 0) then
        S.nextClear = now + 0.15
        local tg = S.follow.wantTarget
        -- 角色原地一跳，她就往角色身上靠。原因：起点跟着角色跳高了，她的目标点却不跟着跳（高度冻住），
        -- 射线斜着往下打，常常擦到地面或台阶，算成“被挡住”，于是往右肩上方收。角色在空中时不重新打，沿用起跳前的结果
        if S.follow.airT then tg = nil end
        if tg then
            -- 起点往她那边挪 35 厘米，不打到角色身上背的武器
            local hx, hy = tg.X - ploc.X, tg.Y - ploc.Y
            local hl = math.sqrt(hx * hx + hy * hy)
            local k = hl > 1 and math.min(35, hl * 0.5) / hl or 0
            local from = { X = ploc.X + hx * k, Y = ploc.Y + hy * k, Z = ploc.Z + 50 }
            local f = S.ground:clearance(ctx.world, { ctx.pawn, S.body.actor }, from, tg, 30)
            if f == nil then S.clearFails = (S.clearFails or 0) + 1 else S.clear = f end
        end
    end

    local out = S.follow:step(dt, {
        clear = S.clear,
        -- 人形角色：分层漂浮开着时，跟随里的上下起伏关掉（快层起伏在 body.lua 里做，不叠两份）
        bobScale = (S.body.ueBuddy and S.body.ueBuddy.poses) and ((cfg.HumanFloatLayer or 1) > 0 and 0 or (cfg.HumanBobScale or 0.35)) or 1,
        -- 人形角色的分层漂浮（HumanFloatLayer=1，默认开）：慢层随机飘的幅度按她的身高（约 43 厘米 × BuddyScale）算
        buddyH = (S.body.ueBuddy and S.body.ueBuddy.poses) and 43 * (cfg.Scale or 1) * (cfg.BuddyScale or 1) or nil,
        floatLayer = (S.body.ueBuddy and S.body.ueBuddy.poses and (cfg.HumanFloatLayer or 1) > 0) and (function()
            local h = 43 * (cfg.BuddyScale or 1)
            return { side = h * (cfg.HumanFloatSide or 0.10), up = h * (cfg.HumanFloatUp or 0.07), fwd = h * 0.03 }
        end)() or nil,
        -- 人形角色“看一眼”角色或镜头：上身最多转 HumanGlanceBody 度，头再转最多 HumanGlanceHead 度（不再整个人转过去露后背）
        -- 人形角色：没有翅膀，不跟扇翅节奏上下颠、前后窜；角色站着时不跟镜头转
        noFlap = (S.body.ueBuddy and S.body.ueBuddy.poses) and true or nil,
        anchorStill = (S.body.ueBuddy and S.body.ueBuddy.poses) and (cfg.HumanAnchorStill or 1) > 0 or nil,
        glanceLimit = (S.body.ueBuddy and S.body.ueBuddy.poses) and
            { body = cfg.HumanGlanceBody or 15, head = cfg.HumanGlanceHead or 30,
              toCam = cfg.HumanIdleTurnToCamera or 120, talkBody = cfg.HumanTalkTurn or 20 } or nil,
        fps = S.gameFps,
        player = ploc, playerVel = pvel, camYaw = yaw, camPitch = camPitch, camPos = camPos,
        combat = inCombat(), talking = talkingNow, emoteExcite = excite,
        canWalk = canWalk, playerFootZ = footZ, groundZ = groundZ,
        -- 脚底偏移：默认用模型真实的最低点（导入的网格里算出来的），再乘精灵现在的缩放
        footOffset = (cfg.GroundFootOffset or S.body.hdFoot or 21) * (S.curScale or cfg.Scale or 1),
    })

    -- 跟随排查（FollowDebug=1，默认关）：每 0.2 秒记一行跟随的数字，查上台阶时她为什么在左边、偏低
    if (cfg.FollowDebug or 0) > 0 and now >= (S.nextFollowLog or 0) then
        S.nextFollowLog = now + 0.2
        local F, tg, pp, wt = S.follow, out.target or {}, out.pos or {}, S.follow.wantTarget or {}
        local yr = math.rad(yaw or 0)
        local function side(q) return q.X and ((q.X - ploc.X) * -math.sin(yr) + (q.Y - ploc.Y) * math.cos(yr)) or 0 end
        local function fwd(q) return q.X and ((q.X - ploc.X) * math.cos(yr) + (q.Y - ploc.Y) * math.sin(yr)) or 0 end
        U.log(string.format("跟随排查 角色Z %.0f 爬升速度 %.0f 镜头yaw %.0f 飞行高度 %.0f 空中 %s 挡住 %.2f(射线 %.2f) "
            .. "锚点 右%.0f 前%.0f 高%.0f 目标 右%.0f 前%.0f 高%.0f 她 右%.0f 前%.0f 高%.0f 走路 %.2f 站定 %.2f 落肩 %.2f 推开 %s",
            ploc.Z, S.follow.vzS or 0, yaw or 0, F.zRef or 0, F.airT and string.format("%.2f", F.airT) or "否",
            F.clear or 1, S.clear or 1, side(wt), fwd(wt), (wt.Z or 0) - ploc.Z, side(tg), fwd(tg), (tg.Z or 0) - ploc.Z,
            side(pp), fwd(pp), (pp.Z or 0) - ploc.Z, F.walkBlend or 0, F.idleBlend or 0, F.perchBlend or 0, tostring(F.tooClose))
            .. (function()
                -- 实测：日志说她在身后、截图里她在前面。再记一下她在游戏里的实际位置（只在排查时多一次引擎调用）
                local a = S.body.actor and U.valid(S.body.actor) and U.vec(U.call(S.body.actor, "K2_GetActorLocation"))
                if not a then return " 实际 读不到" end
                return string.format(" 实际 右%.0f 前%.0f 高%.0f", side(a), fwd(a), a.Z - ploc.Z)
            end)())
    end

    -- 落地走路的实机检查：前 20 次每 3 秒记一行数字（实机落到地面以下看不见，要知道是哪个数不对）
    if canWalk and (S.groundLogs or 0) < 20 and now >= (S.nextGroundLog or 0) then
        S.groundLogs = (S.groundLogs or 0) + 1
        S.nextGroundLog = now + 3
        local tg, pp = out.target or {}, out.pos or {}
        U.log(string.format("落地走路检查：角色 (%.0f, %.0f, %.0f)，精灵 (%.0f, %.0f, %.0f)，目标点 (%.0f, %.0f, %.0f)，"
            .. "镜头 yaw %.0f，站位 yaw %.0f，角色走向 yaw %s，在地上 %.2f，脚底偏移 %.0f，藏起来的原因 %s，隐藏 %s；",
            ploc.X, ploc.Y, ploc.Z, pp.X or 0, pp.Y or 0, pp.Z or 0, tg.X or 0, tg.Y or 0, tg.Z or 0,
            yaw or 0, S.follow.groundYaw or 0, S.follow.faceYaw and string.format("%.0f", S.follow.faceYaw) or "无",
            out.walk or 0, (cfg.GroundFootOffset or S.body.hdFoot or 21) * (S.curScale or cfg.Scale or 1), tostring(reason), tostring(S.body.hidden))
            .. S.ground:describe() .. "；" .. S.body:renderNote())
    end

    if S.body:alive() then
        local pos, sc = leaveStep(reason, out, yaw, dt)
        S.body:setHidden(pos == nil)
        if pos then
            -- 大小只在变化时才设置（战斗缩小、设置页面改大小），平时不多调用引擎；飞走 / 飞回的那不到一秒每帧都设
            local wantScale = cfg.Scale * (out.scaleMul or 1) * sc
            local scl = nil
            if not S.scaleSet or math.abs(wantScale - (S.curScale or 0)) > 0.01 then scl = wantScale; S.curScale = wantScale end
            -- 人形角色（有关键姿势表）：快飞姿势本身已经前倾，整体再按速度前倾就几乎趴平了（用力过猛），收小
            local pitch, roll = out.pitch, out.roll
            if S.body.ueBuddy and S.body.ueBuddy.poses then
                local k = cfg.HumanLeanScale or 0.35
                pitch, roll = (pitch or 0) * k, (roll or 0) * k
            end
            S.body:place(pos, out.yaw, pitch, roll, scl, out.teleported or S.leaveJump)
            S.leaveJump = false
            S.scaleSet = true
            S.body:applyTransforms(out.wing, out.scale, out.glow, dt, out)
            if out.teleported then S.follow:pulseHop() end
        end
    end
    if reason ~= S.lastHiddenReason then
        local was = S.lastHiddenReason
        S.lastHiddenReason = reason
        -- 实机看日志要知道她什么时候藏、为什么藏；镜头贴脸会来回闪，不记，其余每局最多 200 行
        local noisy = (reason == nil or reason == "camera_close") and (was == nil or was == "camera_close")
        if cfg.Debug or (not noisy and (S.hideLogs or 0) < 200) then
            S.hideLogs = (S.hideLogs or 0) + 1
            if reason then U.log("藏起来：" .. tostring(reason) .. (SOFT_HIDE[reason] and "（飞走）" or ""))
            else U.log("回来了（刚才是 " .. tostring(was) .. "）") end
        end
    end

    -- 人形角色（实测）：她比小精灵高，气泡正好盖在脸和胸口上，往上抬 HumanBubbleUp 倍身高
    -- 实测：原来是“32×Scale + 0.2 倍身高”，32 那一项不随 BuddyScale 变大，BuddyScale 2 时压到头顶。
    -- 实测：身高 43 厘米时抬 22 厘米、90 厘米时抬 48 厘米。按直线算：HumanBubbleUp 倍身高 + HumanBubbleOffset 厘米
    local human = S.body.ueBuddy and S.body.ueBuddy.poses
    local up = human and math.max(5, 43 * (cfg.BuddyScale or 1) * (cfg.HumanBubbleUp or 0.56) + (cfg.HumanBubbleOffset or -2))
        or 32 * cfg.Scale
    S.bubble.human = human and true or false
    S.bubble:update(ctx.pc, ctx.world, { X = out.pos.X, Y = out.pos.Y, Z = out.pos.Z + up }, reason ~= nil)

    if S.bridge and now >= S.nextState then
        S.nextState = now + cfg.StateIntervalMs / 1000
        local s = S.snapshot or {}
        S.bridge:writeState({
            inGame = true, version = VERSION, t = os.time(),
            map = s.map, hp = s.hp, hpMax = s.hpMax, dead = s.dead, combat = s.combat,
            boss = s.boss, bossHp = s.bossHp, bossHpMax = s.bossHpMax,
            deaths = s.deaths, idleSeconds = s.idleSeconds, sessionMinutes = s.sessionMinutes,
            pos = s.pos and { X = math.floor(s.pos.X), Y = math.floor(s.pos.Y), Z = math.floor(s.pos.Z) } or nil,
            nearby = S.nearby,
            buddyVisible = reason == nil, hiddenReason = reason, cutscene = S.gs.quiet == true, mode = S.follow.mode,
            npcTalk = os.clock() < (S.npcTalkUntil or 0),
            speed = math.floor(math.sqrt(pvel.X * pvel.X + pvel.Y * pvel.Y)),
            updateHz = S.updateHz, gameFps = S.gameFps and math.floor(S.gameFps) or nil, loop = S.loopKind,
        })
    end
end

local function guarded()
    local ok, err = pcall(frame)
    if not ok then
        S.faults = S.faults + 1
        U.warn("frame", err)
        if S.faults > 200 then
            S.enabled = false
            U.log("错误过多，精灵已自动关闭。请把 runtime/spiritpal.log 发给作者。")
        end
    end
end

---------------------------------------------------------------- 循环
if cfg.UpdateEveryFrame ~= false and type(LoopInGameThreadAfterFrames) == "function" and EngineTickAvailable ~= false then
    -- 每一帧都刷新一次，精灵的移动和翅膀跟画面完全同步，不会忽快忽慢
    LoopInGameThreadAfterFrames(1, guarded)
    S.loopKind = "every-frame"
elseif type(LoopInGameThreadWithDelay) == "function" then
    LoopInGameThreadWithDelay(cfg.UpdateMs, guarded)
    S.loopKind = "delay-" .. cfg.UpdateMs .. "ms"
else
    local pending = false
    S.loopKind = "async-" .. cfg.UpdateMs .. "ms"
    LoopAsync(cfg.UpdateMs, function()
        if not pending then
            pending = true
            ExecuteInGameThread(function() guarded(); pending = false end)
        end
        return false
    end)
end

if type(RegisterLoadMapPostHook) == "function" then
    RegisterLoadMapPostHook(function()
        S.worldKey = nil
    end)
end

---------------------------------------------------------------- 快捷键
local function key(name) return Key[name] or Key.F10 end
local function inGame(fn) ExecuteInGameThread(function() local ok, e = pcall(fn); if not ok then U.warn("key", e) end end) end

RegisterKeyBind(key(cfg.KeyToggle), function()
    inGame(function()
        S.userHidden = not S.userHidden
        U.log(S.userHidden and "精灵：隐藏" or "精灵：显示")
        emit("buddy_toggled", { visible = not S.userHidden })
    end)
end)
-- Ctrl+F10 换位置已去掉（组合快捷键都不要）。位置在设置页“位置”里改
RegisterKeyBind(key(cfg.KeyDiagnostics), { ModifierKey.CONTROL, ModifierKey.SHIFT }, function()
    inGame(function()
        local ctx = context()
        U.log("诊断 enabled=" .. tostring(S.enabled) .. " faults=" .. S.faults .. " body=" .. U.json(S.body.report)
            .. " alive=" .. tostring(S.body:alive()) .. " hidden=" .. tostring(S.lastHiddenReason))
        U.log("诊断 姿态=" .. tostring(S.follow.gait) .. " 战斗=" .. tostring(inCombat()) .. " 镜头太近=" .. tostring(S.follow.tooClose))
        U.log("诊断 刷新方式=" .. tostring(S.loopKind) .. " 刷新率=" .. tostring(S.updateHz) .. "/秒 游戏帧率≈" .. tostring(S.gameFps and math.floor(S.gameFps) or "?"))
        U.log("诊断 state=" .. U.json(S.snapshot or {}))
        if ctx then
            U.log("诊断 pawn=" .. tostring(ctx.pawn:GetFullName()))
            local hp, mx = GameState.readHealth(ctx.pawn)
            U.log("诊断 hp=" .. tostring(hp) .. "/" .. tostring(mx))
            U.log("诊断 属性名=" .. table.concat(GameState.listAttrs(ctx.pawn), ","))
            -- 认 Boss：整张图有哪些带血量的角色（看 Boss 开打前是不是已经站在场地里、类名长什么样）
            S.pendingScan = { id = "diag", radius = 0 }
            -- 能不能在游戏里直接画高清模型（不用虚幻编辑器）
            local okp, perr = pcall(function() require("probe").run(S.body, ctx.world, MOD_DIR .. "/Scripts") end)
            if not okp then U.log("高清模型检查 出错：" .. tostring(perr)) end
        end
        S.bubble:say("诊断信息写好啦，在 runtime/spiritpal.log 里～", 3)
    end)
end)

-- 游戏人物说话：陪伴程序看 state.json 的 npcTalk 闭嘴；马上写一次状态，不等下一个 0.4 秒
Dialogue.install(cfg, function(src)
    local was = os.clock() < (S.npcTalkUntil or 0)
    S.npcTalkUntil = os.clock() + (cfg.DialogueHoldSeconds or 4)
    if not was then
        S.nextState = 0
        if cfg.Debug then U.log("人物在说话：" .. tostring(src)) end
    end
end)

-- 喝药：游戏调用“用药”函数时报一次 healed（满血喝药也认得出来，算浪费）
Medicine.install(cfg, function(id)
    if S.gs then S.gs.antics:potionUsed(os.clock(), id) end
end)

-- 按攻击键就算进入战斗（不用等挨打），精灵会马上躲开
for _, name in ipairs(cfg.CombatKeys or {}) do
    if Key[name] then
        pcall(RegisterKeyBind, Key[name], function() S.attackUntil = os.clock() + (cfg.CombatHoldSeconds or 4) end)
    end
end

U.log("v" .. VERSION .. " 已加载。F10 显示/隐藏 · Ctrl+Shift+F10 诊断")
