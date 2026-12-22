-- SpiritPal 跟随运动学：纯数学，不碰任何 UE 对象，可离线测试。
-- 坐标系同 UE：X 前、Y 右、Z 上，单位厘米；Yaw 以度为单位，从 X 转向 Y。
local Follow = {}
Follow.__index = Follow

local sin, cos, rad, sqrt, abs, min, max, pi = math.sin, math.cos, math.rad, math.sqrt, math.abs, math.min, math.max, math.pi

local function clamp(v, lo, hi) return v < lo and lo or (v > hi and hi or v) end
local function lerp(a, b, t) return a + (b - a) * t end
local function len3(x, y, z) return sqrt(x * x + y * y + z * z) end

-- Unity 式 SmoothDamp（临界阻尼弹簧），对每个分量独立求解，帧率无关。
local function smoothDamp(cur, target, vel, smoothTime, maxSpeed, dt)
    smoothTime = max(0.0001, smoothTime)
    local omega = 2 / smoothTime
    local x = omega * dt
    local exp = 1 / (1 + x + 0.48 * x * x + 0.235 * x * x * x)
    local change = cur - target
    local maxChange = maxSpeed * smoothTime
    change = clamp(change, -maxChange, maxChange)
    local tgt = cur - change
    local temp = (vel + omega * change) * dt
    local newVel = (vel - omega * temp) * exp
    local out = tgt + (change + temp) * exp
    if (target - cur > 0) == (out > target) then
        out = target
        newVel = (out - target) / dt
    end
    return out, newVel
end
Follow.smoothDamp = smoothDamp

-- 角度平滑（处理 ±180 环绕）
local function angleDelta(a, b)
    local d = (b - a) % 360
    if d > 180 then d = d - 360 end
    return d
end
Follow.angleDelta = angleDelta

local MODES = { shoulder_right = true, shoulder_left = true, above = true }
Follow.MODES = { "shoulder_right", "shoulder_left", "above" }

function Follow.new(cfg)
    local self = setmetatable({}, Follow)
    self.cfg = cfg
    self.mode = MODES[cfg.Mode] and cfg.Mode or "shoulder_right"
    self.pos = nil                  -- {X,Y,Z}
    self.vel = { X = 0, Y = 0, Z = 0 }
    self.yaw, self.pitch, self.roll = 0, 0, 0
    self.t = 0
    self.idleTime = 0
    self.idleBlend = 0
    self.perchBlend = 0              -- 0..1 落在肩上歇着
    self.walkBlend = 0               -- 0..1 落地走路
    self.stepPhase = 0               -- 走路的步子相位（弧度）
    self.faceYaw = nil               -- 玩家最后移动的方向（站着时就当作他面朝的方向）
    self.flapPhase = 0
    self.excite = 0                  -- 0..1，说话/情绪时拉高
    self.hop = 0                     -- 情绪小跳跃剩余时间
    self.squash = 0
    self.teleported = false
    self.combatBlend = 0             -- 0..1 战斗姿态混合
    self.gait = "hover"
    self.gp = nil                    -- 当前混合后的姿态参数
    self.lastWing = nil
    return self
end

local GAIT_ORDER = { "hover", "walk", "run", "dash" }
local GAIT_KEYS = { "hz", "amp", "raise", "down", "lift", "lean", "surge" }
local DEFAULT_GAITS = {
    hover = { from = 0,   hz = 4.2, amp = 38, raise = 0,  down = 0.15, lift = 0,   lean = 0,  surge = 0 },
    walk  = { from = 70,  hz = 3.4, amp = 46, raise = 4,  down = 0.30, lift = 2.5, lean = 4,  surge = 0 },
    run   = { from = 280, hz = 4.6, amp = 50, raise = 6,  down = 0.45, lift = 4,   lean = 10, surge = 6 },
    dash  = { from = 900, hz = 6.0, amp = 8,  raise = 38, down = 0,    lift = 0,   lean = 16, surge = 0 },
}
Follow.GAIT_ORDER = GAIT_ORDER

-- 按速度选姿态，带滞回：升档要超过门槛，降档要低于门槛的 (1 - 滞回)
function Follow:pickGait(speed)
    local G = self.cfg.Gaits or DEFAULT_GAITS
    local h = self.cfg.GaitHysteresis or 0.15
    local curIdx = 1
    for i, name in ipairs(GAIT_ORDER) do if name == self.gait then curIdx = i end end
    local want = 1
    for i, name in ipairs(GAIT_ORDER) do
        local g = G[name]
        if g then
            local th = g.from
            if i <= curIdx then th = th * (1 - h) end
            if speed >= th then want = i end
        end
    end
    self.gait = GAIT_ORDER[want]
    return self.gait
end

function Follow:setMode(mode)
    if MODES[mode] then self.mode = mode end
end

function Follow:cycleMode()
    for i, m in ipairs(Follow.MODES) do
        if m == self.mode then
            self.mode = Follow.MODES[i % #Follow.MODES + 1]
            return self.mode
        end
    end
    self.mode = Follow.MODES[1]
    return self.mode
end

function Follow:pulseHop() self.hop = 0.45 end
-- 转头看主角 secs 秒（按说话键时：像在听他说话）
function Follow:lookAtPlayer(secs)
    self.glance, self.glanceLeft = "player", secs or 2
    self.nextGlance = math.max(self.nextGlance or 0, (secs or 2) + 1)
end

-- 平时（不说话、没在快飞）的朝向。老对着镜头很怪，要优先看角色或角色看的方向，偶尔看一眼镜头。
-- 做法：平时和角色看同一个方向，但朝镜头那边侧过来一点（最多 IdleTurnToCamera 度，看得到侧脸，不是一直后脑勺）；
-- 每隔 GlanceEvery 秒左右随机“看一眼”：多数是转头看角色，少数（GlanceCameraChance）看一眼镜头，看完转回去。
function Follow:_rand()
    -- 自己的小随机数（不动全局 math.random，测试可重复）
    self.seed = (self.seed * 1103515245 + 12345) % 2147483648
    return self.seed / 2147483648
end

-- 平时的朝向（不含“看一眼”）：和角色同向，往镜头那边侧过来最多 lim 度
function Follow:idleBase(camYaw, gl, tdx, tdy)
    local toCam = camYaw + 180
    local base = self.faceYaw or camYaw              -- 角色朝向；不知道就当和镜头同向
    -- 人形角色（实测）：侧 50° 时镜头里还是一直看到后背，要侧到能看见侧脸
    local lim = (gl and gl.toCam) or self.cfg.IdleTurnToCamera or 50
    local d = angleDelta(base, toCam)
    if gl and tdx and tdx * tdx + tdy * tdy > 100 and math.abs(d) > 150 then
        -- 镜头在角色正后方时左转右转都行：往角色那一侧转，脸朝着角色，不扭开
        local dp = angleDelta(base, math.deg(math.atan(tdy, tdx)))
        if dp * d < 0 then d = -d end
    end
    return base + math.max(-lim, math.min(lim, d))
end

function Follow:idleYaw(dt, camYaw, tdx, tdy, fixed, gl)
    local c = self.cfg
    self.glanceHeadWant = 0
    local toCam = camYaw + 180
    if c.IdleFace == "camera" then return fixed or toCam end   -- 旧行为：一直面朝镜头
    self.seed = self.seed or 20261212
    local want = fixed or self:idleBase(camYaw, gl, tdx, tdy)
    -- 看一眼
    self.glanceLeft = (self.glanceLeft or 0) - dt
    if self.glanceLeft <= 0 and self.glance then self.glance = nil end
    self.nextGlance = (self.nextGlance or ((c.GlanceEvery or 9) * (0.6 + self:_rand() * 0.8))) - dt
    if self.nextGlance <= 0 then
        local every = c.GlanceEvery or 9
        self.nextGlance = every * (0.6 + self:_rand() * 0.8)
        if self:_rand() < (c.GlanceCameraChance or 0.2) then
            self.glance, self.glanceLeft = "camera", 1.3 + self:_rand() * 0.8
        else
            self.glance, self.glanceLeft = "player", 1.5 + self:_rand() * 1.5
        end
    end
    local g
    if self.glance == "camera" then
        g = toCam
    elseif self.glance == "player" and tdx * tdx + tdy * tdy > 100 then
        g = math.deg(math.atan(tdy, tdx))
    end
    if g and gl then
        -- 人形角色（实测）：她在角色右边，看一眼角色要整个人转 120~180°，露出后背 2 秒。
        -- 改成上身最多转 gl.body 度，剩下的交给头（最多 gl.head 度），再多就不看了
        local d = angleDelta(want, g)
        local b = math.max(-gl.body, math.min(gl.body, d))
        self.glanceHeadWant = math.max(-gl.head, math.min(gl.head, d - b))
        return want + b
    end
    return g or want
end

-- 计算目标锚点。input 字段：
--   player {X,Y,Z}, playerVel {X,Y,Z}, camYaw（度）, combat(bool), talking(bool)
function Follow:anchor(input)
    local c = self.cfg
    local yaw = rad(self.anchorYaw or input.camYaw or 0)
    local fx, fy = cos(yaw), sin(yaw)          -- 镜头前方（水平）
    local rx, ry = -sin(yaw), cos(yaw)         -- 镜头右方
    local side, back, up = c.SideOffset, c.BackOffset, c.HeightOffset
    -- 人形角色变大（大小可调，最大 1.2 米）：比默认身高高出 grow 厘米，就按比例离远一点、放低一点，
    -- 跑起来时不往里收、往侧后方让（人一大，飞在前面路中间就挡路）。默认大小 grow = 0，什么都不变
    local grow = self.buddyGrow or 0
    side = side + grow * (c.SizeSideK or 0.75)
    up = up - grow * (c.SizeUpK or 0.5)
    local gk = min(1, grow / 83)
    -- 跑起来时往里收一点（实机：离远了以后，冲刺时她常在画面外）
    do
        local pv = input.playerVel or { X = 0, Y = 0 }
        local run = math.min(1, math.max(0, (len3(pv.X or 0, pv.Y or 0, 0) - 250) / 400))
        side = side * (1 - (1 - (c.RunSideScale or 0.65)) * run * (1 - gk))
        -- 往“跑的方向的后面”让（不是往镜头这边：实测，角色朝镜头跑时她被拉到镜头和角色之间）
        local pl = len3(pv.X or 0, pv.Y or 0, 0)
        if pl > 1 then self.runBack = { X = -(pv.X or 0) / pl * grow * (c.SizeRunBackK or 0.6) * run,
                                        Y = -(pv.Y or 0) / pl * grow * (c.SizeRunBackK or 0.6) * run }
        else self.runBack = nil end
    end
    -- 头顶模式：大个子（比默认高出 25 厘米以上）在头顶上会飞出画面（实测：1.2 米时只看得到腿），退回肩膀模式
    local above = self.mode == "above" and grow < 25
    if self.mode == "shoulder_left" then side = -side
    elseif above then side, back, up = 0, c.BackOffset * 0.3, c.HeightOffset + 70 end
    local cb = self.combatBlend
    if cb > 0 then
        -- 战斗：飞到右上方（左肩模式就是左上方），往远离镜头的方向躲
        up = up + (c.CombatExtraHeight or 55) * cb
        back = back - (c.CombatForward or 60) * cb
        side = side * (1 + ((c.CombatSideScale or 1.3) - 1) * cb)
        if above then side = side + (c.SideOffset or 70) * 0.8 * cb end
    end
    if input.talking then
        -- 说话时往镜头这侧靠一点，保证玩家看得到它
        back = back + 35
        side = side * 0.85
    end
    local p = input.player
    -- 角色一跳、走石子路高度一抖，她也跟着在空中一蹦一抖，像绑着的溜溜球。高度用自己的“飞行高度”
    -- （zRef：角色高度的慢跟随，小起伏不理），只有角色真的上下了一段（台阶、坡、跳下去）才慢慢跟过去
    local pz = self.zRef or p.Z
    -- 实测：爬台阶时飞行高度落后约 20、她追目标又落后 20～30，加起来在腰的高度。爬的时候按爬升速度往前多算一点
    if self.vzS and not self.airT and (self.zNoLead or 0) <= 0 then
        local zl = c.FlyZLead or 0.3
        -- 不平的路每一步都有一点上下速度，领先跟着一上一下。小于 FlyZLeadDead 的不算
        local dz = c.FlyZLeadDead or 60
        local vz = abs(self.vzS) > dz and (self.vzS - (self.vzS > 0 and dz or -dz)) or 0
        pz = pz + clamp(vz * zl, -(c.FlyZLeadMax or 70), c.FlyZLeadMax or 70) * min(1, abs(vz) / 120)
    end
    local ax = p.X + rx * side - fx * back + (self.runBack and self.runBack.X or 0)
    local ay = p.Y + ry * side - fy * back + (self.runBack and self.runBack.Y or 0)
    local az = pz + up

    -- 移动时轻微领先，跟得更“灵”
    local v = input.playerVel or { X = 0, Y = 0, Z = 0 }
    -- 角色走路每一步速度都有起伏，领先量跟着一前一后地顿。用平滑过的速度（step 里算）
    if self.leadV then v = { X = self.leadV.X, Y = self.leadV.Y, Z = v.Z } end
    -- 领先最多 LeadMax 厘米（实机：冲刺时她跑到前方远处，画面里只剩一个小点）
    local lx, ly = v.X * c.LeadSeconds, v.Y * c.LeadSeconds
    local ll = len3(lx, ly, 0)
    local lm = (c.LeadMax or 60) * (1 - 0.8 * gk)   -- 大个子几乎不往前领先
    if ll > lm then lx, ly = lx * lm / ll, ly * lm / ll end
    ax = ax + lx
    ay = ay + ly

    -- 站着不动一段时间后：float（默认）就在原来的位置（身侧偏后）轻轻飘，orbit / perch 切到绕着玩家飞的椭圆巡游
    if self.idleBlend > 0.001 and (c.IdleStyle or "float") == "float" then
        -- 不要落肩（人形角色会和角色穿模），站定时就飘在身侧或身后。慢慢地、小幅度地漂
        local ib = self.idleBlend * (1 - self.walkBlend)
        local L = input.floatLayer
        if L then
            -- （参考开源“数字生命”工程量的漂浮小伙伴数字）：慢层随机飘，三路周期不同、各自两个正弦叠加，看不出规律：
            -- 左右 ±side（约 5 秒）、上下 ±up（约 6 秒）、前后 ±fwd（约 7 秒）。快层的身体起伏在 body.lua 里
            local t, w = self.t, 2 * pi
            local sd = (sin(t * w / 5.0 + 0.3) * 0.75 + sin(t * w / 2.9 + 1.7) * 0.25) * (L.side or 4)
            local fw = (sin(t * w / 7.1 + 2.1) * 0.7 + sin(t * w / 3.7) * 0.3) * (L.fwd or 1.5)
            local up = (sin(t * w / 6.0 + 0.9) * 0.75 + sin(t * w / 2.3 + 2.6) * 0.25) * (L.up or 3)
            ax = ax + (fx * fw + rx * sd) * ib
            ay = ay + (fy * fw + ry * sd) * ib
            az = az + up * ib
        else
            local a = self.t * 2 * pi / (c.FloatPeriod or 11)
            local R = c.FloatRadius or 14
            ax = ax + (fx * R * sin(a) + rx * R * 0.7 * sin(a * 0.63 + 1.1)) * ib
            ay = ay + (fy * R * sin(a) + ry * R * 0.7 * sin(a * 0.63 + 1.1)) * ib
            az = az + 8 * (input.bobScale or 1) * sin(a * 1.4 + 0.5) * ib
        end
    elseif self.idleBlend > 0.001 then
        local w = 2 * pi / c.IdleOrbitPeriod
        local a = self.t * w
        local R = c.IdleOrbitRadius
        -- 平缓的椭圆（比 8 字更自然，也更少穿过画面中间）
        local ox = R * 0.6 * sin(a)
        local oy = R * 0.45 * cos(a)
        -- 以“肩膀锚点”为中心偏向玩家，绕玩家头部附近飞
        local cx = lerp(ax, p.X - fx * 20, 0.5)
        local cy = lerp(ay, p.Y - fy * 20, 0.5)
        local ix = cx + fx * ox + rx * oy
        local iy = cy + fy * ox + ry * oy
        local iz = az + 25 * sin(a * 1.5)
        local ib = self.idleBlend * (1 - self.walkBlend)
        ax = lerp(ax, ix, ib)
        ay = lerp(ay, iy, ib)
        az = lerp(az, iz, ib)
    end

    -- 站得更久：落到玩家肩上歇着（跟着玩家朝向，不随镜头转动绕圈）
    local pb = self.perchBlend
    if pb > 0.001 then
        local fy2 = rad(self.faceYaw or input.camYaw or 0)
        local pfx, pfy = cos(fy2), sin(fy2)
        local prx, pry = -sin(fy2), cos(fy2)
        local ps = c.PerchSide or 24
        if self.mode == "shoulder_left" then ps = -ps end
        local px = p.X + prx * ps - pfx * (c.PerchBack or 4)
        local py = p.Y + pry * ps - pfy * (c.PerchBack or 4)
        local ppz = p.Z + (c.PerchHeight or 62)
        ax, ay, az = lerp(ax, px, pb), lerp(ay, py, pb), lerp(az, ppz, pb)
    end

    -- 落地走路：站在镜头看得见的地上，跟着角色走（脚踩地面：地面高度 + 模型脚底到中心的距离）。
    -- 实机：放在角色身边稍后，镜头从背后取景、画面底边在角色腰部，42cm 高的她正好出画。
    -- 现在按镜头朝向放到角色前方 GroundAhead、侧面 GroundSide；镜头转动时慢慢跟过去，不会一转就跑
    local wb = self.walkBlend
    if input.canWalk and input.playerFootZ then
        local fy2 = rad(self.groundYaw or input.camYaw or self.faceYaw or 0)
        local wfx, wfy = cos(fy2), sin(fy2)
        local wrx, wry = -sin(fy2), cos(fy2)
        local gs = c.GroundSide or 80
        if self.mode == "shoulder_left" then gs = -gs end
        local ga = c.GroundAhead or 180
        local gx = p.X + wrx * gs + wfx * ga + v.X * c.LeadSeconds
        local gy = p.Y + wry * gs + wfy * ga + v.Y * c.LeadSeconds
        self.groundSpot = { X = gx, Y = gy }
        local gz = (type(input.groundZ) == "number" and input.groundZ or input.playerFootZ) + (input.footOffset or 21)
        ax, ay, az = lerp(ax, gx, wb), lerp(ay, gy, wb), lerp(az, gz, wb)
    end
    return { X = ax, Y = ay, Z = az }
end

-- 每帧推进。返回 transform 结果表：
-- { pos, yaw, pitch, roll, wing (度), scale {X,Y,Z}, teleported(bool), glow(0..1) }
function Follow:step(dt, input)
    local c = self.cfg
    dt = clamp(dt, 0, 0.1)
    self.t = self.t + dt
    self.teleported = false

    local v = input.playerVel or { X = 0, Y = 0, Z = 0 }
    local speed = len3(v.X, v.Y, 0)
    if speed < c.IdleSpeedThreshold and not input.combat then
        self.idleTime = self.idleTime + dt
    else
        self.idleTime = 0
    end
    local wantIdle = (self.idleTime > c.IdleDelay and not input.talking) and 1 or 0
    self.idleBlend = self.idleBlend + (wantIdle - self.idleBlend) * min(1, dt * 1.2)
    -- 记下玩家移动方向；站着时玩家一般面朝最后走的方向
    if speed > 60 then self.faceYaw = math.deg(math.atan(v.Y, v.X)) end
    do
        local k = min(1, dt * (c.LeadSmoothRate or 4))
        self.leadV = self.leadV or { X = v.X, Y = v.Y }
        self.leadV.X = self.leadV.X + (v.X - self.leadV.X) * k
        self.leadV.Y = self.leadV.Y + (v.Y - self.leadV.Y) * k
    end
    -- 摆放她用的方向（anchorYaw）。角色站着原地转镜头时，她跟着镜头绕着角色飘来飘去很怪。
    -- input.anchorStill 时：角色不动就不跟镜头转；角色走起来才慢慢转到镜头方向（保证走路时还在画面里）
    local camY = input.camYaw or 0
    if not input.anchorStill or self.anchorYaw == nil then
        self.anchorYaw = camY
    else
        local k = clamp((speed - 30) / 300, 0, 1) * (c.AnchorTurnRate or 2.5)
        self.anchorYaw = self.anchorYaw + angleDelta(self.anchorYaw, camY) * min(1, dt * k)
    end
    -- 落地走路：角色在地上走或站着、不在战斗时，落到身边地上跟着走；一跑、一跳、一打架就起飞。
    -- 脚下是空的、和角色脚底差太多（台阶太高、悬崖）、离得太远要追，也先飞着
    local wantWalk = 0
    if input.canWalk and input.playerFootZ then
        local airborne = abs(v.Z or 0) > (c.GroundAirSpeed or 80)
        local gz = input.groundZ
        -- 台阶：落地要高差小于 GroundLandStep，已经在地上要超过 GroundMaxStep 才起飞（实机卡在 70 附近来回落地、起飞）
        local stepLimit = self.walkBlend > 0.5 and (c.GroundMaxStep or 90) or (c.GroundLandStep or 50)
        local groundOk = gz ~= false and (type(gz) ~= "number" or abs(gz - input.playerFootZ) < stepLimit)
        local far = false
        if self.pos and input.player then
            far = len3(self.pos.X - input.player.X, self.pos.Y - input.player.Y, 0) > (c.GroundCatchUp or 450)
        end
        if not input.combat and not airborne and groundOk and not far and speed < (c.GroundMaxSpeed or 420) then wantWalk = 1 end
    end
    -- 站位跟着镜头朝向，但慢慢转（约 1 秒跟上），镜头一晃她不会满地乱跑
    local cy = input.camYaw or self.faceYaw or 0
    if self.groundYaw == nil or self.walkBlend < 0.01 then self.groundYaw = cy
    else self.groundYaw = self.groundYaw + angleDelta(self.groundYaw, cy) * min(1, dt * (c.GroundTurnRate or 1.2)) end
    local wrate = wantWalk > self.walkBlend and (c.GroundLandRate or 1.6) or (c.GroundTakeoffRate or 5)
    self.walkBlend = self.walkBlend + (wantWalk - self.walkBlend) * min(1, dt * wrate)
    if self.walkBlend < 1e-3 then self.walkBlend = 0 end

    -- 落肩：站够 PerchDelay 秒才落；一动就立刻起飞（起飞比落下快）。能下地走路时就在地上待着，不落肩
    local perchOn = (c.IdleStyle or "float") == "perch" and wantWalk == 0 and self.walkBlend < 0.5
    local wantPerch = (perchOn and self.idleTime > (c.PerchDelay or 7) and not input.talking) and 1 or 0
    local prate = wantPerch > self.perchBlend and 1.0 or 6.0
    self.perchBlend = self.perchBlend + (wantPerch - self.perchBlend) * min(1, dt * prate)

    -- 战斗姿态平滑过渡
    local wantCombat = input.combat and 1 or 0
    -- 进战斗快、出战斗慢：实玩一打一停，精灵在两个位置之间来回飞，看着忽远忽近、忽大忽小
    local crate = wantCombat > self.combatBlend and 5 or 0.8
    self.combatBlend = self.combatBlend + (wantCombat - self.combatBlend) * min(1, dt * crate)

    -- 自己的飞行高度（角色一跳她也一蹦、走石子路她在空中抖）：
    --   角色在空中（跳、落）的那一会儿不跟；落回起跳高度附近或者 1.2 秒后还没回来（跳上了台子、冲下了坡）再跟。
    --   平时小起伏（石子路）在 FlyZDeadband 内不理，超出的部分按 FlyZFollow 跟上，死区内慢慢回中。
    do
        local pzNow = input.player.Z
        local vz = (input.playerVel and input.playerVel.Z) or 0
        if not self.zRef or self.teleported then self.zRef = pzNow end
        -- 实测：游戏给的角色速度竖直分量一直是 0（爬台阶时也是），所以按位置变化自己算
        local vzPos = (self.pzLast and not self.teleported) and (pzNow - self.pzLast) / max(dt, 1e-3) or 0
        self.pzLast = pzNow
        local climbing = abs(self.vzS or 0) > 100   -- 这一帧之前就已经在一直往上爬 / 往下走（台阶、坡）
        self.vzS = (self.vzS or 0) + (vzPos - (self.vzS or 0)) * min(1, dt / 0.2)   -- 平滑后的爬升速度
        if abs(vz) < 1 then vz = vzPos end
        -- 实测：上台阶时每一级都被当成一次跳，高度一直冻着，她总比肩膀低。
        --   所以：落地（竖直速度小了一小会儿）就不算在空中；竖直速度一直差不多（跑楼梯、冲坡，不是抛物线）也不算；
        --   超时放开以后冷却一会儿不再算跳。
        self.zCool = max(0, (self.zCool or 0) - dt)
        self.zNoLead = max(0, (self.zNoLead or 0) - dt)
        self.zLow = (abs(vz) < 60) and (self.zLow or 0) + dt or 0
        if self.airT then
            self.airT = self.airT + dt
            if self.airT > (c.FlyZAirHold or 1.2) then
                self.airT, self.zCool = nil, 0.8
            elseif self.airT < 0.2 and self.zLow > 0.03 then
                -- 一下子升上去又马上停住（不到 0.2 秒就不动了）是迈上一级台阶，不是跳（跳要往上冲 0.3 秒左右）
                self.airT = nil
            elseif (abs(pzNow - self.airZ) < 20 and abs(vz) < 60) or (self.airT > 0.2 and self.zLow > 0.12) then
                -- 跳完落地：实测，落地时平滑的爬升速度还是很大的负数，高度预判把她往下拉了半个头。清零，一会儿内不预判
                self.airT, self.vzS, self.zNoLead = nil, 0, 0.5
            elseif self.airT > 0.25 and abs(vz - self.airV) < 150 then
                self.airT, self.zCool = nil, 0.8
            end
        elseif self.zCool <= 0 and not climbing and abs(vz) > (c.FlyZAirSpeed or 280) and abs(vz - (self.zPrevV or 0)) > 150 then
            -- 起跳是竖直速度一下子变大；一直这么快（长楼梯）不算
            self.airT, self.airZ, self.airV = 0, pzNow - vz * dt, vz
        end
        self.zPrevV = vz
        if not self.airT then
            local d = pzNow - self.zRef
            local dead = c.FlyZDeadband or 15
            local over = (d > dead and d - dead) or (d < -dead and d + dead) or 0
            self.zRef = self.zRef + over * min(1, dt * (c.FlyZFollow or 6.0)) + (d - over) * min(1, dt * (c.FlyZCenter or 0.5))
            -- 一直在往上爬（往下走）就按爬升速度一起走，不是等落后了才追（实测：爬台阶时她落后 30～50 厘米）
            if over ~= 0 and (over > 0) == (self.vzS > 0) and abs(self.vzS) > 40 then
                self.zRef = self.zRef + self.vzS * dt * min(1, abs(over) / 10)
            end
        end
    end
    -- 躲东西（竹子、墙）：main.lua 从角色到目标点打射线，挡住了就给 input.clear（0～1，能飞出去多远的比例）
    local wantClear = input.clear or 1
    self.clear = self.clear or 1
    self.clear = self.clear + (wantClear - self.clear) * min(1, dt * (wantClear < self.clear and 6 or 1.2))
    -- 人形角色的身高（main 传进来，43 厘米 × Scale × BuddyScale）比默认的 37 厘米高出多少
    self.buddyGrow = input.buddyH and max(0, input.buddyH - (c.SizeBaseH or 37)) or 0
    local target = self:anchor(input)
    self.wantTarget = target
    if self.clear < 0.999 and self.perchBlend < 0.5 and self.walkBlend < 0.5 then
        local p = input.player
        -- 挡住了（实机：上台阶时右边是木栏，跟随点在栏杆外）：不沿射线往回收（会收到角色身后、另一边），
        -- 而是往“右肩正上方”靠：横向缩到 AvoidSide、再抬高 AvoidLift。挡得越多靠得越多
        local k = min(1, (1 - self.clear) / 0.7)
        local yaw = rad(self.anchorYaw or input.camYaw or 0)   -- 和锚点同一个方向（人形原地转镜头时不跟镜头）
        local rx, ry = -sin(yaw), cos(yaw)
        local sg = self.mode == "shoulder_left" and -1 or 1
        -- 大个子（实测）：靠到 25 厘米就进了身体避让的圆柱里，她被顶在圆柱外边、目标却在里面，卡住不动。
        -- 横向至少留到圆柱外面
        local aside = c.AvoidSide or 25
        if self.buddyGrow > 10 and (c.BodyClearance or 0) > 0 then
            aside = max(aside, c.BodyClearance + self.buddyGrow * (c.SizeClearK or 0.55) + 5)
        end
        local ox = p.X + rx * aside * sg
        local oy = p.Y + ry * aside * sg
        target = { X = lerp(target.X, ox, k), Y = lerp(target.Y, oy, k), Z = target.Z + k * (c.AvoidLift or 60) }
    end

    -- 防遮挡：精灵离镜头正前方太近（夹角小）就往侧面推开
    local t0 = { X = target.X, Y = target.Y, Z = target.Z }
    self.tooClose = false
    local cp = input.camPos
    if cp then
        local cy, cpit = rad(input.camYaw or 0), rad(input.camPitch or 0)
        local fx, fy, fz = cos(cpit) * cos(cy), cos(cpit) * sin(cy), sin(cpit)
        local rx, ry = -sin(cy), cos(cy)
        local dx, dy, dz = target.X - cp.X, target.Y - cp.Y, target.Z - cp.Z
        local along = dx * fx + dy * fy + dz * fz
        if along > 1 then
            local px, py, pz = dx - fx * along, dy - fy * along, dz - fz * along
            local lateral = len3(px, py, pz)
            -- 她变大了，身子在画面里也宽：要离开中心线更远（实测：1.2 米时从镜头前穿过、挡住角色半秒）
            local need = along * math.tan(rad(c.AvoidCenterDeg or 14)) + (self.buddyGrow or 0) * (c.SizeAvoidK or 0.5)
            if lateral < need then
                -- 沿“离开画面中心”的方向推开；正好在中心线上就按跟随模式往右（或左）推
                -- 实测：爬台阶时镜头仰着，目标点在画面中心线偏左一点，“离开中心”就把她推到了角色左边约 1 米。
                -- 现在横向只往跟随这一侧（右肩模式往右）推，上下按离开中心的方向；推开的距离最多 AvoidCenterMaxPush
                local sgn = (self.mode == "shoulder_left") and -1 or 1
                local ux, uy, uz = rx * sgn, ry * sgn, 0
                local sideNow = (dx * rx + dy * ry) * sgn   -- 目标点在镜头中心线哪一侧（正 = 跟随这一侧）
                local push
                if sideNow > 0 and lateral > 1 then
                    ux, uy, uz = px / lateral, py / lateral, pz / lateral   -- 已经在这一侧：照旧沿离开中心的方向推
                    push = need - lateral
                else
                    push = need - sideNow                                  -- 在另一侧或正中：横着推回这一侧
                end
                push = min((c.AvoidCenterMaxPush or 90) + (self.buddyGrow or 0) * (c.SizeAvoidK or 0.5) * 2, max(0, push)) * (1 - self.perchBlend) -- 落在肩上时和玩家重叠，不另外让开
                -- 被墙、台阶挡着、已经靠到右肩上方时不再让镜头（实机：往旁边推会推到角色另一边，往上推又窜到很高很远）
                push = push * max(0, ((self.clear or 1) - 0.6) / 0.4)
                -- 实测：角色停步时她跟到画面中线附近，被这里往上推了 17～40 厘米，像往上冲一下。
                -- 人形角色（noFlap）往上下推得少，主要往旁边让
                if input.noFlap then uz = uz * (c.HumanAvoidUpScale or 0.3) end
                -- 在地上时只往旁边让，不往上下推（推下去就钻进地里了）
                target = { X = target.X + ux * push, Y = target.Y + uy * push, Z = target.Z + uz * push * (1 - self.walkBlend) }
            end
        end
        if self.pos then
            local d = len3(self.pos.X - cp.X, self.pos.Y - cp.Y, self.pos.Z - cp.Z)
            self.tooClose = d < (c.HideNearCameraCm or 55)
        end
    end
    -- 角色原地一跳她就横着贴到角色身上。角色带着镜头往上走、她的高度冻着，在画面里落到中心线下面，
    -- 不算挡镜头了，推开量一下变 0。角色在空中时沿用起跳前的推开量
    if self.airT and self.camPush then
        target = { X = t0.X + self.camPush.X, Y = t0.Y + self.camPush.Y, Z = t0.Z + self.camPush.Z }
    else
        self.camPush = { X = target.X - t0.X, Y = target.Y - t0.Y, Z = target.Z - t0.Z }
    end

    if not self.pos then
        self.pos = { X = target.X, Y = target.Y, Z = target.Z }
        self.teleported = true
    else
        local dx, dy, dz = target.X - self.pos.X, target.Y - self.pos.Y, target.Z - self.pos.Z
        if len3(dx, dy, dz) > c.TeleportDistance then
            self.pos = { X = target.X, Y = target.Y, Z = target.Z }
            self.vel = { X = 0, Y = 0, Z = 0 }
            self.teleported = true
        end
    end

    local smooth = lerp(lerp(c.SmoothTime, c.IdleSmoothTime, self.idleBlend), c.SmoothTime, self.perchBlend)
    local maxSpeed = max(c.MaxSpeed, speed * 1.6)
    local p, vel = self.pos, self.vel
    local prevVX, prevVY = vel.X, vel.Y
    p.X, vel.X = smoothDamp(p.X, target.X, vel.X, smooth, maxSpeed, max(dt, 1e-4))
    p.Y, vel.Y = smoothDamp(p.Y, target.Y, vel.Y, smooth, maxSpeed, max(dt, 1e-4))
    p.Z, vel.Z = smoothDamp(p.Z, target.Z, vel.Z, smooth * 0.8, maxSpeed, max(dt, 1e-4))

    -- 不穿进角色身体：换位置、绕到另一侧、角色转身时，她飞的路线会从角色身上穿过去。
    -- 角色身体当成一根竖着的圆柱（半径 BodyClearance，高度从脚到头顶），她进到里面就沿水平方向推出去，
    -- 并去掉往里的速度。纯计算，不多调引擎。落肩、落地走路时不管（那时本来就贴着）
    local pl0 = input.player
    self.bodyPushedNow = false
    local bc = c.BodyClearance or 0
    if bc > 0 then bc = bc + (self.buddyGrow or 0) * (c.SizeClearK or 0.55) end   -- 她变大了身子也宽
    if bc > 0 and pl0 and self.perchBlend < 0.5 and self.walkBlend < 0.5 then
        local dz = p.Z - pl0.Z
        if dz > -(c.BodyBelow or 100) and dz < (c.BodyAbove or 95) then
            local dx, dy = p.X - pl0.X, p.Y - pl0.Y
            local d = sqrt(dx * dx + dy * dy)
            if d < bc then
                local ux, uy
                if d > 1 then ux, uy = dx / d, dy / d
                else
                    -- 正好在中心：往目标那一侧推
                    local tx, ty = target.X - pl0.X, target.Y - pl0.Y
                    local tl = sqrt(tx * tx + ty * ty)
                    if tl > 1 then ux, uy = tx / tl, ty / tl else ux, uy = 0, 1 end
                end
                -- 目标在圆柱另一边（换肩）：光往外推会顶在原地不动（实测：大个子换肩卡 2 秒再猛冲过去）。
                -- 沿圆柱绕过去，走离镜头远的那半圈（从角色身后绕，不从镜头前过）
                local tx, ty = target.X - pl0.X, target.Y - pl0.Y
                local tl = sqrt(tx * tx + ty * ty)
                if tl > 1 and (tx * ux + ty * uy) / tl < 0.5 then
                    local cx, cy = -uy, ux                                -- 逆时针切向
                    local cpp = input.camPos
                    local bx, by = 0, 0
                    if cpp then bx, by = pl0.X - cpp.X, pl0.Y - cpp.Y end   -- 镜头 → 角色，指向“角色身后”
                    -- 先按近的那半圈转向目标；近的那半圈要经过镜头这一侧（中点朝镜头）就走另一半圈；
                    -- 正好在对面时走角色身后
                    local txn, tyn = tx / tl, ty / tl
                    local mx, my = ux + txn, uy + tyn
                    local dir
                    if mx * mx + my * my > 0.04 then
                        dir = (cx * txn + cy * tyn) >= 0 and 1 or -1
                        if mx * bx + my * by < 0 then dir = -dir end
                    else
                        dir = (bx * cx + by * cy) >= 0 and 1 or -1
                    end
                    cx, cy = cx * dir, cy * dir
                    local ang = min(0.6, (200 + (self.buddyGrow or 0) * 4) / bc * dt)
                    local ca, sa = cos(ang), sin(ang)
                    local nx = ux * ca + cx * sa
                    local ny = uy * ca + cy * sa
                    ux, uy = nx, ny
                end
                p.X, p.Y = pl0.X + ux * bc, pl0.Y + uy * bc
                local vin = vel.X * ux + vel.Y * uy
                if vin < 0 then vel.X, vel.Y = vel.X - vin * ux, vel.Y - vin * uy end
                self.bodyPushes = (self.bodyPushes or 0) + 1
                self.bodyPushedNow = true
            end
        end
    end

    -- 大个子不挡在镜头和角色之间（实测：1.2 米时角色从面向镜头转身往前跑，她留在原地，
    -- 正好落在镜头转过去以后和角色的连线上，挡住角色约 1 秒，横着追回来太慢）。
    -- 她实际的位置在“镜头 → 角色”这条通道里（水平距离小于 30 + 0.6 × 多出来的身高）就快速横着让出去，
    -- 往目标点那一侧让，速度随身高加快。默认大小不管（grow 小于 10）
    local grow2 = self.buddyGrow or 0
    local cp2 = input.camPos
    if grow2 > 10 and cp2 and pl0 and self.perchBlend < 0.5 and not self.bodyPushedNow then
        local sx, sy = pl0.X - cp2.X, pl0.Y - cp2.Y
        local sl2 = sx * sx + sy * sy
        if sl2 > 100 then
            local qx, qy = p.X - cp2.X, p.Y - cp2.Y
            local tpar = (qx * sx + qy * sy) / sl2                 -- 0 = 镜头，1 = 角色
            if tpar > 0.05 and tpar < 1.05 then
                local sl = sqrt(sl2)
                local nx, ny = -sy / sl, sx / sl                     -- 通道的法向（镜头右侧为正）
                local lat = qx * nx + qy * ny
                local rc = 30 + grow2 * (c.SizeCorridorK or 0.6)
                if abs(lat) < rc then
                    local tl = (target.X - cp2.X) * nx + (target.Y - cp2.Y) * ny
                    local sg = (abs(tl) > 5) and (tl > 0 and 1 or -1) or ((self.mode == "shoulder_left") and -1 or 1)
                    local want = sg * rc - lat
                    local stepMax = (300 + grow2 * 6) * dt
                    local mv = max(-stepMax, min(stepMax, want))
                    p.X, p.Y = p.X + nx * mv, p.Y + ny * mv
                    local vl = vel.X * nx + vel.Y * ny
                    if vl * sg < 0 then vel.X, vel.Y = vel.X - vl * nx, vel.Y - vl * ny end
                    self.corridorPushes = (self.corridorPushes or 0) + 1
                end
            end
        end
    end

    -- 情绪/说话的兴奋度
    local wantExcite = input.talking and 1 or (input.emoteExcite or 0)
    self.excite = self.excite + (wantExcite - self.excite) * min(1, dt * 4)

    -- 悬浮起伏 + 情绪跳跃
    local bob = sin(self.t * 2 * pi * c.BobHz) * c.BobAmplitude * (1 + self.excite * 0.5) * (1 - 0.85 * self.perchBlend)
        * (input.bobScale or 1)   -- 人形角色上下飘得小一点（晃荡幅度太大）
        * (1 - self.walkBlend)
    local hopZ = 0
    self.nodK = nil
    if self.hop > 0 then
        local k = 1 - self.hop / 0.45
        if input.noFlap then
            -- 刚开始说话时“噔”一下。每句话带的情绪（开心、得意…）会让她原地蹦 28 厘米，0.45 秒弹起落下，
            -- 起落都很急。蹦一下是给小飞鱼那种模型的，人形角色不蹦，改成轻轻点一下头（uebuddy 按 nod 的进度做）
            self.nodK = k
        else
            hopZ = sin(k * pi) * 28 * (1 - 0.6 * self.walkBlend)
        end
        self.hop = max(0, self.hop - dt)
    end

    -- 朝向：说话时转向玩家的角色（像在跟角色说话，不要对着屏幕）；快速移动时朝运动方向；
    -- 平时和角色看同一个方向、偶尔看一眼角色或镜头（见 idleYaw）
    local myspeed = len3(vel.X, vel.Y, 0)
    local camYaw = input.camYaw or 0
    local wantYaw
    local pl = input.player
    local tdx, tdy = pl and (pl.X - p.X) or 0, pl and (pl.Y - p.Y) or 0
    self.glanceHeadWant = 0
    local gl = input.glanceLimit
    -- 往前走的时候说话，不用转向角色，朝前飞优先。走着（速度过 80，降到 50 以下才算停）就朝前，
    -- 说话时头最多往角色那边偏 TalkMoveHead 度
    if self.movingFace then
        if myspeed < 50 then self.movingFace = false end
    elseif myspeed > 80 then
        self.movingFace = true
    end
    if input.talking and self.movingFace and (c.TalkWhileMovingFaceFwd or 1) > 0 then
        wantYaw = math.deg(math.atan(vel.Y, vel.X))
        if gl and tdx * tdx + tdy * tdy > 100 then
            local d = angleDelta(wantYaw, math.deg(math.atan(tdy, tdx)))
            local h = c.TalkMoveHead or 15
            self.glanceHeadWant = math.max(-h, math.min(h, d))
        end
    elseif input.talking and (c.TalkFacePlayer ~= false) and tdx * tdx + tdy * tdy > 100 then
        wantYaw = math.deg(math.atan(tdy, tdx))
        if gl and gl.talkBody and c.IdleFace ~= "camera" then
            -- 人形角色说话（实测）：整个人转 90° 朝角色，侧面对镜头 5~6 秒。
            -- 改成身体从平时朝向往角色转最多 talkBody 度，头再补最多 head 度
            local base = self:idleBase(camYaw, gl, tdx, tdy)
            local d = angleDelta(base, wantYaw)
            local b = math.max(-gl.talkBody, math.min(gl.talkBody, d))
            self.glanceHeadWant = math.max(-gl.head, math.min(gl.head, d - b))
            wantYaw = base + b
        end
    elseif myspeed > 80 and not input.talking then
        wantYaw = math.deg(math.atan(vel.Y, vel.X))
    elseif self.perchBlend > 0.5 and self.faceYaw then
        -- 落肩时和玩家看同一个方向，稍微侧过来一点；也会偶尔看一眼
        wantYaw = self:idleYaw(dt, camYaw, tdx, tdy, self.faceYaw + 35, gl)
    else
        wantYaw = self:idleYaw(dt, camYaw, tdx, tdy, nil, gl)
    end
    -- 头慢慢转过去、转回来（约 0.4 秒），不一下跳到。卡顿检查：原来一阶平滑，开始转的那一帧速度一下跳上去（头“咔”一下），
    -- 改成临界阻尼弹簧，起步和停下都是慢慢加速、减速
    do
        local w = 2 * pi * (c.GlanceHeadHz or 0.9)
        local x, v = self.glanceHead or 0, self.glanceHeadV or 0
        local h = min(dt, 0.05)
        v = v + ((self.glanceHeadWant or 0) - x) * w * w * h - 2 * w * v * h
        self.glanceHead, self.glanceHeadV = x + v * h, v
    end
    -- 转身：想转的速度 = 差多少 × TurnRate，最快 MaxTurnSpeed（大角度转身不会“甩”过去）。
    -- 刚开始说话时“噔”一下。开口时要朝主角转，原来转身速度第一帧就从 0 跳到最快，看着一顿；
    -- 现在转身速度用 TurnSmooth 秒（默认 0.05，和 TurnRate 5 配成临界阻尼，不会转过头）追上去，起步、停下都是渐变的
    local maxRate = c.MaxTurnSpeed or 300
    local wantRate = math.max(-maxRate, math.min(maxRate, angleDelta(self.yaw, wantYaw) * c.TurnRate))
    self.yawRate = (self.yawRate or 0) + (wantRate - (self.yawRate or 0)) * min(1, dt / math.max(0.01, c.TurnSmooth or 0.05))
    self.yaw = self.yaw + self.yawRate * dt

    -- 前倾/侧倾：按自身速度和加速度
    local fwdx, fwdy = cos(rad(self.yaw)), sin(rad(self.yaw))
    local rgtx, rgty = -fwdy, fwdx
    local ax, ay = (vel.X - prevVX) / max(dt, 1e-3), (vel.Y - prevVY) / max(dt, 1e-3)
    local fwdSpeed = vel.X * fwdx + vel.Y * fwdy
    local latAcc = ax * rgtx + ay * rgty
    local wantPitch = clamp(-fwdSpeed * 0.025, -c.MaxLean, c.MaxLean) * (1 - 0.75 * self.walkBlend)   -- 走路不前倾
    local wantRoll = clamp(latAcc * 0.004, -c.MaxLean, c.MaxLean)
    if input.noFlap then
        -- 人形角色（飞起来没有前摇后摇，像气球）：
        -- 前倾跟着“加速度”走一部分（起步先猛地前冲、停下先往后一仰），再用欠阻尼弹簧过去（停下时多仰一点再回正）
        local fwdAcc = ax * fwdx + ay * fwdy
        self.accS = (self.accS or 0) + (fwdAcc - (self.accS or 0)) * min(1, dt * 8)
        local lean = c.MaxLean * (c.HumanAccelLeanMul or 1.6)
        wantPitch = clamp(wantPitch - self.accS * (c.HumanAccelLean or 0.012), -lean, lean)
        local w = 2 * pi * (c.HumanLeanHz or 1.1)
        local z = c.HumanLeanDamp or 0.4
        self.pitchV = (self.pitchV or 0) + ((wantPitch - self.pitch) * w * w - 2 * z * w * (self.pitchV or 0)) * dt
        self.pitch = self.pitch + self.pitchV * dt
        local latA = clamp(latAcc * 0.004, -lean, lean)
        self.rollV = (self.rollV or 0) + ((latA - self.roll) * w * w - 2 * z * w * (self.rollV or 0)) * dt
        self.roll = self.roll + self.rollV * dt
    else
        self.pitch = self.pitch + (wantPitch - self.pitch) * min(1, dt * 6)
        self.roll = self.roll + (wantRoll - self.roll) * min(1, dt * 6)
    end

    -- 飞行姿态：按玩家水平速度选档，参数平滑混合
    local G = c.Gaits or DEFAULT_GAITS
    local gname = self:pickGait(speed)
    local tg = G[gname] or DEFAULT_GAITS[gname]
    if not self.gp then
        self.gp = {}
        for _, k in ipairs(GAIT_KEYS) do self.gp[k] = tg[k] or 0 end
    else
        local k = min(1, dt / max(0.01, c.GaitBlendTime or 0.2))
        for _, key in ipairs(GAIT_KEYS) do self.gp[key] = self.gp[key] + ((tg[key] or 0) - self.gp[key]) * k end
    end
    local gp = self.gp
    local amp = gp.amp * (c.WingAmplitude or 1) * (1 + self.excite * 0.15)

    -- 扇翅频率：兴奋时快一点；再按“每帧最多转 MaxWingStepDeg 度”限速，帧率低时扇慢但幅度不变
    local hz = gp.hz + self.excite * 1.2
    local fps = input.fps or (1 / max(dt, 1e-3))
    local stepDeg = c.MaxWingStepDeg or 30
    if amp > 1 then
        -- 正弦最大角速度 = amp * 2π * hz（度/秒）；下拍加速会让最大值再放大 (1 + down)
        local hzCap = stepDeg * fps / (2 * pi * amp * (1 + gp.down))
        hz = min(hz, max(1.2, hzCap))
    end
    self.flapHz = (self.flapHz or hz) + (hz - (self.flapHz or hz)) * min(1, dt * 4)
    self.flapPhase = (self.flapPhase + dt * self.flapHz * 2 * pi) % (2 * pi)
    -- 非对称扇动：下拍（相位前半）快、上抬慢
    local ph = self.flapPhase
    local warped = ph + gp.down * sin(ph)
    local wing = gp.raise + sin(warped) * amp
    -- 落肩：翅膀收拢，偶尔轻轻抖一下
    local pbw = max(self.perchBlend, self.walkBlend)   -- 落肩、在地上走：翅膀都收着
    if pbw > 0.001 then
        local twitch = (sin(self.t * 0.9) > 0.985) and sin(self.t * 40) * 12 or 0
        -- 实玩：落在肩上时翅膀一动不动，直愣愣的。收拢后也慢慢轻扇（约 0.7 次/秒，幅度 PerchFlutter 度）
        local flutter = sin(self.t * 2 * pi * (c.PerchFlutterHz or 0.7)) * (c.PerchFlutter or 8)
        wing = lerp(wing, (c.PerchWingFold or -20) + flutter + twitch, pbw)
    end
    -- 硬保险：无论如何一帧不超过 stepDeg
    if self.lastWing and not self.teleported then
        local dw = wing - self.lastWing
        if dw > stepDeg then wing = self.lastWing + stepDeg elseif dw < -stepDeg then wing = self.lastWing - stepDeg end
    end
    self.lastWing = wing

    -- 每扇一下身体被托起一点（下拍时）；奔跑时一窜一窜往前
    -- 人形角色没有翅膀，角色走路时她跟着扇翅节奏一颠一颠（每秒 3～4 下、2.5～4 厘米）。noFlap 时不托
    local liftZ = input.noFlap and 0 or gp.lift * max(0, sin(warped)) * (1 - pbw)
    -- 走路的步子：按自己的水平速度推进，步长 GroundStride 厘米（一步走半个相位）
    self.stepPhase = (self.stepPhase + dt * myspeed / max(5, c.GroundStride or 22) * pi) % (2 * pi)
    local surge = input.noFlap and 0 or gp.surge * sin(ph) * (1 - self.walkBlend)
    local sfx, sfy = 0, 0
    if myspeed > 1 then sfx, sfy = vel.X / myspeed * surge, vel.Y / myspeed * surge end
    -- 呼吸式缩放 + 说话时的“嘴巴”节奏（身体轻微挤压）
    local breathe = 1 + sin(self.t * 2 * pi * 0.35) * 0.025
    local talkSquash = input.talking and (math.abs(sin(self.t * 13)) * 0.06) or 0
    local s = 1 -- 整体大小由 Actor 缩放（config.Scale）负责，这里只做相对的呼吸/挤压
    local scale = { X = s * breathe * (1 + talkSquash * 0.5), Y = s * breathe * (1 + talkSquash * 0.5), Z = s * breathe * (1 - talkSquash) }

    local glow = clamp(0.65 + 0.35 * sin(self.t * 2 * pi * 0.5) * 0.5 + self.excite * 0.35, 0, 1.5)

    local cb = self.combatBlend
    -- 跑起来稍微小一点（不挡前路），走路和站着是正常大小；慢慢变，不跳
    local wantSize = (gname == "dash" and (c.DashScale or 0.8)) or (gname == "run" and (c.RunScale or 0.88)) or 1
    -- 人形角色走路、奔跑时不要变小（看起来一会儿大一会儿小）
    if input.noFlap then wantSize = 1 end
    self.sizeMul = (self.sizeMul or wantSize) + (wantSize - (self.sizeMul or wantSize)) * min(1, dt * 1.5)
    return {
        pos = { X = p.X + sfx, Y = p.Y + sfy, Z = p.Z + bob + hopZ + liftZ },
        target = target,
        yaw = self.yaw, pitch = self.pitch - gp.lean, roll = self.roll,
        camYaw = input.camYaw,                       -- 镜头朝向（打瞌睡的 Zzz 转向镜头用）
        wing = wing, scale = scale, glow = glow * (1 - (1 - (c.CombatLight or 0.35)) * cb),
        scaleMul = (1 - (1 - (c.CombatScale or 1)) * cb) * self.sizeMul,
        combat = cb, gait = gname, tooClose = self.tooClose,
        teleported = self.teleported, speed = myspeed, idle = self.idleBlend, perch = self.perchBlend,
        still = self.idleTime,                       -- 角色站着不动多少秒了（人形角色落停用，见 uebuddy.posePick）
        lag = len3(target.X - p.X, target.Y - p.Y, 0), -- 她离自己该在的位置还差多远（厘米，水平）
        walk = self.walkBlend, step = self.stepPhase,
        talking = input.talking and true or false,
        nod = self.nodK,                             -- 人形角色收到开心、得意这类情绪时点一下头的进度（0～1，没有就是 nil）
        glanceHead = self.glanceHead or 0,           -- 看一眼时头额外转的角度（人形角色，见 idleYaw 的 gl）   -- 在说话（整句话期间一直为真；头部挤压是一跳一跳的，不能拿来判断）
    }
end

return Follow
