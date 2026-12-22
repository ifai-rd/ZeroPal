-- “整活”检测：摔下去、撞墙卡住、原地绕圈（像迷路）、血快空、残血该喝药、喝药回血（满血还喝）、体力见底。
-- 这里只做计算，不调用任何引擎函数：位置、血量、移动输入都由 gamestate 每 0.25 秒传进来，
-- 所以不增加每帧开销。所有阈值都在 config.lua 里，可以按游戏手感调。
local A = {}
A.__index = A

local function get(cfg, k, d)
    local v = cfg[k]
    if v == nil then return d end
    return v
end

function A.new(cfg, emit)
    return setmetatable({
        cfg = cfg, emit = emit,
        last = nil,            -- 上一次采样 {t, x, y, z}
        fall = nil,            -- 正在下落：{top, startT}
        stuckSince = nil,
        trail = {},            -- 每秒一个点，用来判断“绕圈”
        nextTrailAt = 0,
        lastCombatAt = -1e9,
        lowSince = nil, healNagged = false, critical = false,
        prevHp = nil, prevDead = false, heal = nil,
        staminaLow = false,
        fired = {},
    }, A)
end

function A:_fire(kind, data, now, gap)
    local t = self.fired[kind]
    if t and now - t < gap then return false end
    self.fired[kind] = now
    self.emit(kind, data or {})
    return true
end

-- 游戏里真的用了一次药（medicine.lua 挂的函数报上来的）。按当时的血量判断浪费没浪费：
-- 八成血以上喝就算浪费，满血喝也认得出来。报完以后这几秒的血量上涨不再重复报“喝药”。
function A:potionUsed(now, id)
    local cfg = self.cfg
    if now - (self.potionAt or -1e9) < get(cfg, "MedicineDedupSeconds", 1.5) then return false end
    self.potionAt = now
    local hp, mx = self.prevHp, self.prevMax
    local pr = (hp and mx and mx > 0) and hp / mx or nil
    if self.prevDead then return false end
    local lowR = get(cfg, "LowHpRatio", 0.25)
    self.fired.healed = now   -- 接下来药效慢慢回血，血量那边就不再报一次
    self.emit("healed", { from = pr and math.floor(100 * pr) or nil, to = pr and math.floor(100 * pr) or nil,
        wasLow = pr ~= nil and pr <= lowR + 0.05, wasted = pr ~= nil and pr >= 0.8,
        potion = true, medicine = id })
    return true
end

-- 刚才是不是正在往下掉、掉了多高（给 gamestate 判断“摔死”用）
function A:fallingDrop(z, now)
    if not z then return 0 end
    local d = 0
    if self.fall then d = self.fall.top - z end
    if self.last and now and now - self.last.t < 1.5 then d = math.max(d, self.last.z - z) end
    return d
end

local function dist2(a, b)
    local dx, dy = a.x - b.x, a.y - b.y
    return math.sqrt(dx * dx + dy * dy)
end

-- s = { now, pos={X,Y,Z}, accel={X,Y,Z}|nil, hp, hpMax, dead, combat, boss, stamina, staminaMax }
function A:update(s)
    local cfg, now = self.cfg, s.now
    if s.combat then self.lastCombatAt = now end

    -- ---------------------------------------------------------------- 血量：该喝药 / 喝药了
    local hp, mx = s.hp, s.hpMax
    if hp and mx and mx > 0 then
        local r = hp / mx
        local lowR = get(cfg, "LowHpRatio", 0.25)
        local critR = get(cfg, "CriticalHpRatio", 0.10)
        if not s.dead and hp > 0 and r <= critR and not self.critical then
            self.critical = true
            self:_fire("critical_hp", { percent = math.floor(100 * r + 0.5), boss = s.boss,
                combat = s.combat and true or false }, now, 25)
        elseif s.dead or r > critR + 0.1 then
            self.critical = false
        end
        if not s.dead and hp > 0 and r <= lowR then
            self.lowSince = self.lowSince or now
            if not self.healNagged and now - self.lowSince >= get(cfg, "HealNagSeconds", 5) then
                self.healNagged = true
                self:_fire("need_heal", { ratio = r, boss = s.boss, combat = s.combat and true or false,
                    seconds = math.floor(now - self.lowSince) }, now, 20)
            end
        elseif s.dead or r > lowR + 0.1 then
            self.lowSince, self.healNagged = nil, false
        end
        -- 喝药 / 回血技能：游戏里喝药是一两秒内慢慢涨上去的，0.25 秒采一次，单次涨幅到不了门槛，
        -- 以前只看相邻两次的涨幅，实测喝药从来不报（实机日志 0 条 healed）。
        -- 现在把连着往上涨的一段血量加起来算（中间停顿不超过 HealGapSeconds 算同一口药），
        -- HealWindowSeconds 秒内累计涨够 HealJumpRatio 就报一次；慢慢自然回血不算。
        -- 八成血以上开始喝、一直回到满：哪怕只涨了一点（WastedHealMinGain）也算浪费药。
        if self.prevHp and not s.dead and not self.prevDead and self.prevHp > 0 then
            if hp > self.prevHp then
                local h = self.heal
                if not h or now - h.last > get(cfg, "HealGapSeconds", 1.0) then
                    h = { from = self.prevHp, t = now, last = now, fired = false }
                    self.heal = h
                end
                h.last = now
                local pr = h.from / mx
                local gain = (hp - h.from) / mx
                local wasted = pr >= 0.8
                local enough = gain >= get(cfg, "HealJumpRatio", 0.15)
                    or (wasted and r >= 0.99 and gain >= get(cfg, "WastedHealMinGain", 0.05))
                if not h.fired and enough and now - h.t <= get(cfg, "HealWindowSeconds", 5) then
                    h.fired = true
                    self:_fire("healed", { from = math.floor(100 * pr), to = math.floor(100 * r),
                        wasLow = pr <= lowR + 0.05, wasted = wasted }, now, get(cfg, "HealEventGap", 8))
                end
            elseif hp < self.prevHp then
                self.heal = nil   -- 挨打了，这一口药算完
            end
        else
            self.heal = nil       -- 死了 / 复活：复活回满血不算喝药
        end
        self.prevHp, self.prevMax, self.prevDead = hp, mx, s.dead and true or false
    end

    -- ---------------------------------------------------------------- 体力（属性名要实机确认，读不到就跳过）
    if s.stamina and s.staminaMax and s.staminaMax > 0 then
        local r = s.stamina / s.staminaMax
        if not self.staminaLow and r <= get(cfg, "LowStaminaRatio", 0.12) then
            self.staminaLow = true
            self:_fire("low_stamina", { ratio = r, combat = s.combat and true or false }, now, 60)
        elseif self.staminaLow and r >= 0.5 then
            self.staminaLow = false
        end
    end

    -- ---------------------------------------------------------------- 位置相关
    local p = s.pos
    if not p then return end
    local cur = { t = now, x = p.X, y = p.Y, z = p.Z }
    local prev = self.last
    self.last = cur
    if s.dead then
        self.fall, self.stuckSince = nil, nil
        return
    end
    if not prev then return end
    local dt = now - prev.t
    if dt <= 0 then return end
    local hmove = dist2(cur, prev)
    local dz = cur.z - prev.z
    -- 传送（复活、读档、过场）：一步挪了 30 米以上，全部重来
    if hmove > 3000 or math.abs(dz) > 3000 then
        self.fall, self.stuckSince, self.trail = nil, nil, {}
        return
    end

    -- 摔下去：持续往下掉，落地后统计落差
    local vz = dz / dt
    if vz < -500 then
        self.fall = self.fall or { top = prev.z, startT = prev.t }
        self.fall.low = cur.z
    elseif self.fall then
        local drop = self.fall.top - math.min(self.fall.low or cur.z, cur.z)
        self.fall = nil
        if drop >= get(cfg, "FallHeight", 1200) then
            self:_fire("fell", { meters = math.floor(drop / 100 + 0.5) }, now, 30)
        end
    end

    -- 撞墙卡住：一直在推摇杆（有移动输入），人却几乎没动
    local ax = s.accel
    local pushing = ax and (ax.X * ax.X + ax.Y * ax.Y) > 100 * 100
    if pushing and not s.combat and hmove / dt < 40 and math.abs(vz) < 100 then
        self.stuckSince = self.stuckSince or prev.t
        if now - self.stuckSince >= get(cfg, "StuckSeconds", 4) then
            self.stuckSince = nil
            self:_fire("stuck", {}, now, get(cfg, "StuckGapSeconds", 150))
        end
    else
        self.stuckSince = nil
    end

    -- 绕圈：最近几分钟一直在跑，走了很远的路，结果还在原地附近
    if now >= self.nextTrailAt then
        self.nextTrailAt = now + 1
        local tr = self.trail
        tr[#tr + 1] = cur
        local win = get(cfg, "WanderWindowSeconds", 150)
        while #tr > 0 and now - tr[1].t > win do table.remove(tr, 1) end
        if #tr >= 2 and now - tr[1].t >= win * 0.95 and now - self.lastCombatAt > win then
            local path, far = 0, 0
            for i = 2, #tr do
                path = path + dist2(tr[i], tr[i - 1])
                local d = dist2(tr[i], tr[1])
                if d > far then far = d end
            end
            local net = dist2(tr[#tr], tr[1])
            if path >= get(cfg, "WanderPathCm", 6000) and net <= get(cfg, "WanderNetCm", 1500) and far <= path * 0.35 then
                if self:_fire("wander", { minutes = math.floor(win / 60 + 0.5), meters = math.floor(path / 100) },
                        now, get(cfg, "WanderGapSeconds", 420)) then
                    self.trail = {}
                end
            end
        end
    end
end

return A
