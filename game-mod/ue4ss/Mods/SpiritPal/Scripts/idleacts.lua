-- 高清模型的待机小动作（平时要有一些简单的动作，现在只是一直匀速轻摆，看着像没动）。
-- 平静的时候（没在使劲飞、没在说话）每隔 HDActMin～HDActMax 秒随机做一个两三秒的小动作：
-- 伸懒腰、东张西望、转个圈、蹦一下、甩尾巴、挥手、挠头、打瞌睡。
-- 纯 Lua 计算，结果叠加到 Body.hdMotion（整体）和 Body.partMotion（部件）上，每帧不多一次引擎调用。
-- 只用模型有的部件：没拆块的模型只做整体动作（转圈、蹦、东张西望用整个身子转、打瞌睡用整个身子点头）。
local M = {}

local pi = math.pi
local sin, cos, min, max = math.sin, math.cos, math.min, math.max

-- 0→1→0 的平滑包络：开头和结尾都是 0，叠上去不会跳
local function bell(u, edge)
    edge = edge or 0.2
    if u <= 0 or u >= 1 then return 0 end
    local a = min(1, u / edge, (1 - u) / edge)
    return a * a * (3 - 2 * a)
end
M.bell = bell

-- 每个动作：dur 秒；needs 需要的部件种类（有一个就行，空表示整体就能做）；
-- f(u, e) 返回 body = { pitch, yaw, roll, z, sx, sz }（度、厘米、缩放增量），parts = { 种类 或 种类_l/_r = {Pitch,Yaw,Roll} }
M.CLIPS = {
    stretch = { name = "伸懒腰", dur = 2.6, needs = { "arm" }, f = function(u, e)
        local up = bell(u, 0.3)
        return { pitch = -6 * up, sz = 0.07 * up, sx = -0.03 * up },
            { arm_l = { Pitch = 0, Yaw = 0, Roll = 75 * up }, arm_r = { Pitch = 0, Yaw = 0, Roll = -75 * up },
              head = { Pitch = 18 * up, Yaw = 0, Roll = 0 } }
    end },
    look = { name = "东张西望", dur = 3.0, needs = {}, f = function(u, e)
        local y = sin(u * 2 * pi) * 40 * bell(u, 0.15)
        if e.has.head then
            return { yaw = y * 0.25 }, { head = { Pitch = 4 * bell(u), Yaw = y, Roll = 0 } }
        end
        return { yaw = y * 0.8 }, {}
    end },
    spin = { name = "转个圈", dur = 1.6, needs = {}, f = function(u, e)
        local s = u * u * (3 - 2 * u)
        local hop = sin(min(1, u) * pi)
        return { yaw = 360 * s, z = 6 * hop, sz = -0.04 * hop }, { skirt = { Pitch = -8 * hop, Yaw = 0, Roll = 0 } }
    end },
    hop = { name = "蹦一下", dur = 1.4, needs = {}, f = function(u, e)
        -- 两下：先蹲再跳
        local k = (u * 2) % 1
        local up = max(0, sin(k * pi))
        local squat = k < 0.15 and sin(k / 0.15 * pi) or 0
        return { z = 8 * up, sz = 0.06 * up - 0.08 * squat, sx = 0.05 * squat },
            { arm_l = { Pitch = 0, Yaw = 0, Roll = 25 * up }, arm_r = { Pitch = 0, Yaw = 0, Roll = -25 * up },
              ear_l = { Pitch = 0, Yaw = 0, Roll = 12 * up }, ear_r = { Pitch = 0, Yaw = 0, Roll = -12 * up } }
    end },
    wag = { name = "甩尾巴", dur = 2.2, needs = { "tail" }, f = function(u, e)
        local b = bell(u, 0.15)
        return { roll = sin(u * 2 * pi * 4) * 4 * b }, { tail = { Pitch = 6 * b, Yaw = sin(u * 2 * pi * 5) * 35 * b, Roll = 0 } }
    end },
    wave = { name = "挥手", dur = 2.4, needs = { "arm" }, f = function(u, e)
        local b = bell(u, 0.2)
        local side = e.has.arm_r and "arm_r" or "arm_l"
        local sg = side == "arm_r" and -1 or 1
        return { roll = sg * -3 * b }, { [side] = { Pitch = 0, Yaw = sin(u * 2 * pi * 3) * 25 * b, Roll = sg * 110 * b },
            head = { Pitch = 0, Yaw = 0, Roll = sg * 8 * b } }
    end },
    scratch = { name = "挠头", dur = 2.2, needs = { "arm" }, f = function(u, e)
        local b = bell(u, 0.25)
        local side = e.has.arm_l and "arm_l" or "arm_r"
        local sg = side == "arm_l" and 1 or -1
        return {}, { [side] = { Pitch = -30 * b + sin(u * 2 * pi * 6) * 8 * b, Yaw = 0, Roll = sg * 120 * b },
            head = { Pitch = 0, Yaw = 0, Roll = -sg * 10 * b } }
    end },
    doze = { name = "打瞌睡", dur = 4.0, needs = {}, f = function(u, e)
        -- 慢慢低头往下沉，最后一下惊醒
        local sink = u < 0.85 and (u / 0.85) or max(0, 1 - (u - 0.85) / 0.05)
        sink = sink * sink
        local jolt = (u > 0.85 and u < 0.97) and sin((u - 0.85) / 0.12 * pi) or 0
        if e.has.head then
            return { z = -3 * sink + 3 * jolt, pitch = 4 * sink }, { head = { Pitch = -28 * sink + 10 * jolt, Yaw = 0, Roll = 6 * sink },
                arm_l = { Pitch = 0, Yaw = 0, Roll = -5 * sink }, arm_r = { Pitch = 0, Yaw = 0, Roll = 5 * sink } }
        end
        return { z = -4 * sink + 3 * jolt, pitch = 14 * sink - 6 * jolt }, {}
    end },
}
M.ORDER = { "stretch", "look", "spin", "hop", "wag", "wave", "scratch", "doze" }

-- has：模型有哪些部件 { head = true, arm = true, arm_l = true, ... }
function M.new(cfg, has, rand)
    local self = { cfg = cfg or {}, has = has or {}, rand = rand or math.random, t = 0, wait = nil, cur = nil, last = nil, calmT = 0 }
    return setmetatable(self, { __index = M })
end

-- 部件名单 → has 表
function M.hasFrom(roles)
    local has = {}
    for _, r in ipairs(roles or {}) do
        has[r] = true
        local kind = r:match("^(%a+)_[lr]$") or r
        has[kind] = true
    end
    return has
end

function M:available()
    local out = {}
    local only = self.cfg.HDActs   -- 可以在 config.lua 里只留几个，比如 { "look", "hop" }
    for _, k in ipairs(type(only) == "table" and only or M.ORDER) do
        local c = M.CLIPS[k]
        -- 打瞌睡：设了 DozeAfter 的话，要平静够这么多秒才打（不会刚停下就睡）
        if k == "doze" and self.cfg.DozeAfter and self.calmT < self.cfg.DozeAfter then c = nil end
        if c then
            local ok = #c.needs == 0
            for _, n in ipairs(c.needs) do if self.has[n] then ok = true end end
            if ok then out[#out + 1] = k end
        end
    end
    return out
end

-- 小动作配置：HDActs 用 list，DozeAfter、DozeDur 每次现读 live（有打瞌睡道具才用），其他键照 base
-- （实机：原来闭包里引用了被改掉的自己，查别的键无限递归，游戏一启动就崩）
function M.actCfg(base, list, live, hasDoze)
    return setmetatable({ HDActs = list }, { __index = function(_, k)
        if k == "DozeAfter" or k == "DozeDur" then return hasDoze and live[k] or nil end
        return base[k]
    end })
end

-- 某个动作要做多久（打瞌睡可以用 DozeDur 改长）
function M:dur(key)
    if key == "doze" and self.cfg.DozeDur then return self.cfg.DozeDur end
    return M.CLIPS[key].dur
end

-- 现在这个动作做到哪了（0~1）；没在做返回 nil
function M:progress()
    if not self.cur then return nil end
    return math.min(1, self.t / self:dur(self.cur))
end

function M:nextWait()
    local lo, hi = self.cfg.HDActMin or 9, self.cfg.HDActMax or 20
    return lo + (hi - lo) * self.rand()
end

-- 开始一个动作（也给以后“说到开心时蹦一下”之类用）。成功返回动作的中文名
function M:play(key)
    local c = M.CLIPS[key]
    if not c then return nil end
    self.cur, self.t, self.last, self.fade = key, 0, key, nil
    if key == "doze" then self.calmT = 0 end   -- 睡醒了重新计时：下一次又要平静 DozeAfter 秒（不然之后每半分钟睡一次）
    return c.name
end

-- 每帧：dt 秒，calm＝现在适合做小动作（没在使劲飞、没在说话）。
-- 返回 body, parts, 动作名, 权重(0~1)；没在做就返回 nil。被打断（开始飞、开始说话）时 0.3 秒内淡出，不会一下跳回去
function M:update(dt, calm)
    if self.cfg.HDIdleActs == false then return nil end
    dt = dt or 1 / 60
    -- 平静了多久（打瞌睡要够 DozeAfter 秒）。做小动作时也算；站着时轻微飘动偶尔有一两帧不算平静，
    -- 连续 1.5 秒不平静才清零（实机：一帧不平静就清零，站 6 分钟都没打过瞌睡）
    if calm then
        self.calmT, self.uncalm = self.calmT + dt, 0
    else
        self.uncalm = (self.uncalm or 0) + dt
        if self.uncalm > 1.5 then self.calmT = 0 end
    end
    if self.cur then
        local c = M.CLIPS[self.cur]
        self.t = self.t + dt
        -- 不平静了就淡出。站着轻微飘动时偶尔一两帧不算平静：要连续不平静一会儿才打断（打瞌睡 1.5 秒，别的 0.4 秒）
        -- （实机：一帧不平静就打断，日志里在打瞌睡，画面上一直睁着眼）
        local tol = self.cur == "doze" and 1.5 or 0.4
        if not calm and not self.fade and (self.uncalm or 0) > tol then self.fade = 1 end
        if self.fade then self.fade = self.fade - dt / 0.3 end
        local u = self.t / self:dur(self.cur)
        if u >= 1 or (self.fade and self.fade <= 0) then
            self.cur, self.fade = nil, nil
            self.wait = self:nextWait()
            return nil
        end
        local body, parts = c.f(u, self)
        return body, parts, self.cur, self.fade or 1
    end
    self.wait = self.wait or self:nextWait()
    if calm then
        self.wait = self.wait - dt
        if self.wait <= 0 then
            local list = self:available()
            if #list > 0 then
                -- 不连着做同一个
                local pick = list[min(#list, 1 + math.floor(self.rand() * #list))]
                if pick == self.last and #list > 1 then
                    pick = list[(self:indexOf(list, pick) % #list) + 1]
                end
                self:play(pick)
            else
                self.wait = self:nextWait()
            end
        end
    end
    return nil
end

function M:indexOf(list, v)
    for i, x in ipairs(list) do if x == v then return i end end
    return 1
end

return M
