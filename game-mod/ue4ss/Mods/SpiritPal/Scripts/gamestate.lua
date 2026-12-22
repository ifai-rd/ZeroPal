-- 读取游戏状态并识别“值得吐槽”的事件。全部只读，不修改游戏数据。
-- 事件：map_changed / player_died / player_respawned / big_hit / low_hp / recovered /
--       boss_appeared / boss_gone / combat_start / combat_end / idle_long
--       以及 antics.lua 里的 need_heal / healed / fell / stuck / wander / low_stamina
local U = require("util")
local Antics = require("antics")

local GS = {}
GS.__index = GS

function GS.new(cfg, emit)
    return setmetatable({
        cfg = cfg, emit = emit,
        map = nil, hp = nil, hpMax = nil, dead = false, lowWarned = false,
        lastHitAt = -1e9, combat = false, boss = nil, bossHp = nil, bossHpMax = nil,
        idleSince = os.clock(), idleFired = 0, lastPos = nil,
        deaths = 0, bossesSeen = {}, sessionStart = os.time(),
        nextBossScan = 0, lastSnapshot = {},
        antics = Antics.new(cfg, emit), attrFails = 0,
        idleStages = cfg.IdleChatStages or { cfg.IdleChatSeconds or 15, 60, 180 },
    }, GS)
end

local function readHealth(pawn)
    local hp, mx
    pcall(function()
        local a = pawn.AttributeSetBase
        if U.valid(a) then
            hp = U.num(a.Health.CurrentValue)
            -- 影之刃零里最大血量叫 Health_Max（实机属性列表：Level,Health,Health_Max,...）；MaxHealth 留作兼容
            for _, name in ipairs({ "Health_Max", "MaxHealth" }) do
                local okm, m = pcall(function() return a[name].CurrentValue end)
                local v = okm and U.num(m) or nil
                if v and v > 0 and (not hp or v >= hp) then mx = v; break end
            end
        end
    end)
    return hp, mx
end
GS.readHealth = readHealth

-- 读任意一个属性（比如体力）。属性名要实机确认（Ctrl+Shift+F10 诊断会把属性名列进日志）。
local function readAttr(pawn, name)
    if not name or name == "" then return nil end
    local v
    pcall(function()
        local a = pawn.AttributeSetBase
        if U.valid(a) then v = U.num(a[name].CurrentValue) end
    end)
    return v
end
GS.readAttr = readAttr

-- 列出属性集里所有属性的名字（诊断用）
function GS.listAttrs(pawn)
    local names = {}
    pcall(function()
        local a = pawn.AttributeSetBase
        a:GetClass():ForEachProperty(function(prop)
            names[#names + 1] = prop:GetFName():ToString()
        end)
    end)
    return names
end

local function prettyName(actor)
    local name
    pcall(function()
        local s = U.find("/Script/Engine.Default__KismetSystemLibrary")
        if s then name = s:GetDisplayName(actor) end
    end)
    if type(name) ~= "string" or name == "" then
        pcall(function() name = actor:GetFName():ToString() end)
    end
    name = tostring(name or "?")
    name = name:gsub("^BP_", ""):gsub("_C_%d+$", ""):gsub("_C$", ""):gsub("_%d+$", "")
    return name
end

-- 血条上写的 Boss 名字（中文，和攻略本对得上）。问攻略时认错 Boss，
-- 一个原因是 prettyName 读到的是内部代号（英文），攻略本里是中文名。字段名在 config.lua 的 BossBarNameFields 改。
local function barName(w, fields)
    for _, f in ipairs(fields or {}) do
        local tb = U.field(w, f)
        if U.valid(tb) then
            local ok, t = pcall(function() return tb:GetText() end)
            local s = ok and U.str(t) or nil
            if s then s = s:gsub("^%s+", ""):gsub("%s+$", "") end
            if s and s ~= "" and s:find("[\128-\255]") then return s end   -- 只认带中文的
        end
    end
    return nil
end
GS.barName = barName

-- 诊断：血条上有哪些属性（名字读不出来时，照着日志把文字控件的名字填进 BossBarNameFields）。每种血条只写一次
function GS:_barFieldsDiag(w)
    if not self.cfg.BossDiag then return end
    local cls
    pcall(function() cls = w:GetClass():GetFName():ToString() end)
    self.barDiagDone = self.barDiagDone or {}
    if not cls or self.barDiagDone[cls] then return end
    self.barDiagDone[cls] = true
    local names = {}
    pcall(function()
        w:GetClass():ForEachProperty(function(prop) names[#names + 1] = prop:GetFName():ToString() end)
    end)
    U.log("诊断 Boss 血条 " .. cls .. " 上读不到中文名字，它的属性有：" .. (#names > 0 and table.concat(names, "、") or "（读不到）"))
end

-- 找当前显示中的 Boss 血条（游戏自己的血条控件），读出 Boss 名字和血量。
-- 控件类名和“血条属于谁”的字段名都可以在 config.lua 改（BossBarClasses / BossBarActorFields）：
-- 实机悲泣溪谷那只 Boss 没认出来，多半是类名或字段名不对。打开 BossDiag 后，每次开打会把屏幕上
-- 名字像血条的控件类名写进日志，照着填。
function GS:_scanBoss()
    local found
    local cfg = self.cfg
    for _, cls in ipairs(cfg.BossBarClasses or { "WB_BossHPBar_C" }) do
        local ok, list = pcall(FindAllOf, cls)
        if ok and list then
            for _, w in ipairs(list) do
                pcall(function()
                    if found or not U.valid(w) then return end
                    if w:IsInViewport() ~= true then return end
                    local vis = w:GetVisibility()
                    if vis == 1 or vis == 2 then return end   -- Collapsed / Hidden
                    local ch
                    for _, f in ipairs(cfg.BossBarActorFields or { "Character" }) do
                        local v = U.field(w, f)
                        if U.valid(v) then ch = v; break end
                    end
                    if ch then
                        local hp, mx = readHealth(ch)
                        local key = U.addr(ch)
                        -- 名字只在换了 Boss 时读一次（每 0.5 秒扫一次，不重复读文字）
                        local name = self.boss and self.boss.key == key and self.boss.name or nil
                        if not name then
                            name = barName(w, cfg.BossBarNameFields)
                            if not name then
                                name = prettyName(ch)
                                pcall(self._barFieldsDiag, self, w)
                            end
                        end
                        found = { actor = ch, name = name, hp = hp, max = mx, key = key }
                    else
                        -- 血条在显示，但不知道是谁的：照样算在打 Boss（飞走、少说话），只是没有名字和血量
                        found = { name = "Boss", key = U.addr(w) }
                    end
                end)
            end
        end
        if found then break end
    end
    return found
end

-- 问攻略时扫一次附近的敌人（不在每帧里，只在陪伴程序要的时候跑一次）：
-- 没开打、血条还没出来时，靠它认出眼前是哪个 Boss。返回最近的若干个活着的角色：名字、类名、血量、距离、坐标。
-- radius <= 0 表示整张图（实机确认“Boss 开打前是不是已经站在场地里”用）。
function GS:scanNearby(pawn, radius, limit)
    local cfg = self.cfg
    local me = U.vec(U.call(pawn, "K2_GetActorLocation"))
    if not me then return {} end
    local meKey = U.addr(pawn)
    local out, seen = {}, {}
    for _, cls in ipairs(cfg.NearbyScanClasses or { "Character" }) do
        local ok, list = pcall(FindAllOf, cls)
        if ok and list then
            for _, a in ipairs(list) do
                pcall(function()
                    if not U.valid(a) then return end
                    local key = U.addr(a)
                    if not key or key == meKey or seen[key] then return end
                    seen[key] = true
                    local p = U.vec(a:K2_GetActorLocation())
                    if not p then return end
                    local dx, dy, dz = p.X - me.X, p.Y - me.Y, p.Z - me.Z
                    local d = math.sqrt(dx * dx + dy * dy + dz * dz)
                    if radius and radius > 0 and d > radius then return end
                    local hp, mx = readHealth(a)
                    if not mx or (hp and hp <= 0) then return end   -- 没有血量的（NPC、道具）和死了的不要
                    local cn
                    pcall(function() cn = a:GetClass():GetFName():ToString() end)
                    out[#out + 1] = { name = prettyName(a), cls = cn, hp = hp, max = mx, d = math.floor(d),
                                      x = math.floor(p.X), y = math.floor(p.Y), z = math.floor(p.Z) }
                end)
            end
        end
    end
    table.sort(out, function(a, b) return a.d < b.d end)
    while #out > (limit or 12) do out[#out] = nil end
    return out
end

-- 诊断：屏幕上名字像血条的控件类名（开打时调，最多每分钟一次、每局 5 次，不在每帧里）
function GS:_bossDiag()
    local cfg = self.cfg
    if not cfg.BossDiag then return end
    local now = os.clock()
    self.diagCount = self.diagCount or 0
    if self.diagCount >= 5 or now - (self.lastDiag or -1e9) < 60 then return end
    self.lastDiag, self.diagCount = now, self.diagCount + 1
    local ok, list = pcall(FindAllOf, "UserWidget")
    if not ok or not list then return end
    local names, seen = {}, {}
    for _, w in ipairs(list) do
        pcall(function()
            local n = w:GetClass():GetFName():ToString()
            local low = n:lower()
            if seen[n] or not (low:find("boss") or low:find("hp") or low:find("health") or low:find("enemy") or low:find("blood")) then return end
            if w:IsInViewport() ~= true then return end
            seen[n] = true
            names[#names + 1] = n
        end)
    end
    U.log("诊断 开打时屏幕上像血条的控件：" .. (#names > 0 and table.concat(names, "、") or "（没有）")
        .. "；现在认 Boss 用的是：" .. table.concat(cfg.BossBarClasses or { "WB_BossHPBar_C" }, "、"))
end

-- 找体力属性：先用 config 里写的名字；读不到就在属性集里找名字带 Stamina / Endurance 的
function GS:_findStamina(pawn)
    local cfg = self.cfg
    if (cfg.StaminaAttr or "") ~= "" and readAttr(pawn, cfg.StaminaAttr) then
        self.staminaName, self.maxStaminaName = cfg.StaminaAttr, cfg.MaxStaminaAttr
        return
    end
    if self.staminaScanned then return end
    self.staminaScanned = true
    local names, set = GS.listAttrs(pawn), {}
    for _, n in ipairs(names) do set[n] = true end
    for _, n in ipairs(names) do
        local low = n:lower()
        if (low:find("stamina") or low:find("endurance")) and not low:find("^max") and not low:find("regen") then
            self.staminaName = n
            self.maxStaminaName = set["Max" .. n] and ("Max" .. n) or nil
            U.log("找到体力属性：" .. n .. (self.maxStaminaName and (" / " .. self.maxStaminaName) or "（没找到上限）"))
            return
        end
    end
    if #names > 0 then U.log("属性集里没有体力：" .. table.concat(names, ",")) end
end

function GS:update(ctx)
    local now = os.clock()
    local pawn, world = ctx.pawn, ctx.world
    local cfg = self.cfg

    -- 地图
    local map
    pcall(function() map = ctx.statics:GetCurrentLevelName(world, true) end)
    if type(map) ~= "string" then map = U.str(map) end
    if map and map ~= self.map then
        local old = self.map
        self.map = map
        if old then self.emit("map_changed", { map = map, from = old }) end
        self.boss = nil
    end

    -- 血量 / 死亡
    local hp, mx = readHealth(pawn)
    if hp then
        local maxv = mx or self.hpMax or hp
        if mx then self.hpMax = mx end
        if self.hp then
            local drop = self.hp - hp
            if drop > 0 then
                self.lastHitAt = now
                if maxv > 0 and drop / maxv >= cfg.BigHitRatio and hp > 0 then
                    self.emit("big_hit", { lost = math.floor(drop), hp = math.floor(hp), max = math.floor(maxv) })
                end
            end
            -- 实机见过血量停在 0.x：按不到 1 点血算死
            if hp < 1 and not self.dead then
                self.dead = true
                self.deaths = self.deaths + 1
                local p = U.vec(pawn:K2_GetActorLocation())
                local fellCm = p and self.antics:fallingDrop(p.Z, now) or 0
                self.emit("player_died", { deaths = self.deaths, boss = self.boss and self.boss.name or nil,
                    cause = fellCm >= (cfg.FallHeight or 1200) * 0.5 and "fall" or nil,
                    bossHpRatio = (self.boss and self.boss.hp and self.boss.max and self.boss.max > 0) and (self.boss.hp / self.boss.max) or nil })
            elseif hp >= 1 and self.dead then
                self.dead = false
                self.lowWarned = false
                self.emit("player_respawned", { deaths = self.deaths })
            end
            if maxv > 0 and hp > 0 then
                local r = hp / maxv
                if r <= cfg.LowHpRatio and not self.lowWarned then
                    self.lowWarned = true
                    self.emit("low_hp", { ratio = r, percent = math.floor(100 * r + 0.5), boss = self.boss and self.boss.name or nil,
                        combat = self.combat and true or false })
                elseif r >= 0.9 and self.lowWarned then
                    self.lowWarned = false
                    self.emit("recovered", { ratio = r })
                end
            end
        end
        self.hp = hp
    end

    -- Boss（每 0.5 秒扫一次）
    if now >= self.nextBossScan then
        self.nextBossScan = now + 0.5
        local b = self:_scanBoss()
        if b and (not self.boss or self.boss.key ~= b.key) then
            local first = not self.bossesSeen[b.name]
            self.bossesSeen[b.name] = (self.bossesSeen[b.name] or 0) + 1
            self.emit("boss_appeared", { boss = b.name, firstTime = first, hp = b.hp, max = b.max })
        elseif not b and self.boss then
            local last = self.boss
            local beaten = (last.hp ~= nil and last.hp <= 0) or (not self.dead and last.max and last.hp and last.hp / last.max < 0.08)
            self.emit("boss_gone", { boss = last.name, likelyDefeated = beaten and true or false, playerDead = self.dead })
        end
        if b then
            self.boss = b
        else
            self.boss = nil
        end
    elseif self.boss and U.valid(self.boss.actor) then
        local h, m = readHealth(self.boss.actor)
        if h then self.boss.hp = h end
        if m then self.boss.max = m end
    end

    -- 战斗状态：最近 8 秒挨过打，或者 Boss 血条在显示
    local combat = (now - self.lastHitAt < 8) or self.boss ~= nil
    if combat ~= self.combat then
        self.combat = combat
        self.emit(combat and "combat_start" or "combat_end", { boss = self.boss and self.boss.name or nil })
        if combat and not self.boss then pcall(self._bossDiag, self) end
    end

    -- 发呆
    local pos = U.vec(pawn:K2_GetActorLocation())
    if pos and self.lastPos then
        local d = math.abs(pos.X - self.lastPos.X) + math.abs(pos.Y - self.lastPos.Y) + math.abs(pos.Z - self.lastPos.Z)
        -- 过场动画、暂停、10 秒内挨过打、残血时都不算发呆（实玩：残血时她说“你站这儿发呆”）
        local lowHp = self.hp and self.hpMax and self.hpMax > 0 and self.hp / self.hpMax < (cfg.LowHpRatio or 0.3)
        if d > 30 or combat or self.quiet or now - self.lastHitAt < 10 or lowHp then
            self.idleSince = now
            self.idleFired = 0
            self.lastPos = pos
        end
    elseif pos then
        self.lastPos = pos
    end
    -- 站着不动：75 秒、3 分钟、6 分钟各说一次，一次比一次升级（闲聊 → 提醒去干正事 → 劝休息）
    local stage = self.idleFired + 1
    local due = self.idleStages[stage]
    if due and now - self.idleSince > due then
        self.idleFired = stage
        self.emit("idle_long", { seconds = math.floor(now - self.idleSince), stage = stage })
    end

    -- 整活检测（摔、卡墙、绕圈、喝药、体力）。移动输入每 0.25 秒读一次，不是每帧。
    local accel, stam, stamMax
    if cfg.AnticsEnabled ~= false then
        if not combat then
            pcall(function() accel = U.vec(pawn.CharacterMovement:GetCurrentAcceleration()) end)
        end
        if self.attrFails < 20 then
            if not self.staminaName then self:_findStamina(pawn) end
            if self.staminaName then
                stam = readAttr(pawn, self.staminaName)
                stamMax = readAttr(pawn, self.maxStaminaName)
            end
            if not stam then
                self.attrFails = self.attrFails + 1
                if self.attrFails == 20 then U.log("读不到体力属性，体力提醒先关掉（Ctrl+Shift+F10 诊断能看到全部属性名，填进 config.lua 的 StaminaAttr）") end
            end
        end
        self.antics:update({ now = now, pos = pos, accel = accel, hp = self.hp, hpMax = self.hpMax,
            dead = self.dead, combat = combat, boss = self.boss and self.boss.name or nil,
            stamina = stam, staminaMax = stamMax })
    end

    return {
        map = self.map, hp = self.hp, hpMax = self.hpMax, dead = self.dead, combat = self.combat,
        boss = self.boss and self.boss.name or nil,
        bossHp = self.boss and self.boss.hp or nil, bossHpMax = self.boss and self.boss.max or nil,
        deaths = self.deaths, pos = pos,
        stamina = stam, staminaMax = stamMax,
        idleSeconds = math.floor(now - self.idleSince),
        sessionMinutes = math.floor((os.time() - self.sessionStart) / 60),
    }
end

return GS
