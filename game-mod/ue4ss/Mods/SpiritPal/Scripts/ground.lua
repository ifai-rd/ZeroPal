-- 落地走路用的地面高度（不一定一直飘着，能下地走路更好）。
--   1. 玩家脚底高度：玩家位置 − 胶囊体半高。半高只在换角色时读一次，平时不多调引擎。
--   2. 射线（以它为准）：每 GroundTraceEvery 秒（默认 0.2）轮流在角色脚下、精灵脚下往下打一条，台阶、坡、坑都能跟上。
--      射线调用出错两次就不再打，只用玩家脚底高度（平地照样能走）。
-- 每帧平均不到 0.1 次引擎调用。
local U = require("util")

local Ground = {}
Ground.__index = Ground

function Ground.new(cfg)
    return setmetatable({ cfg = cfg, half = nil, pawnAddr = nil, nextTrace = 0, groundZ = nil, traceFails = 0,
        lastHit = false }, Ground)
end

-- 玩家胶囊体半高（读不到就用 90cm，一般人形角色差不多）
function Ground:halfHeight(pawn)
    local addr = U.addr(pawn)
    if self.half and addr == self.pawnAddr then return self.half end
    self.pawnAddr = addr
    local cap = U.field(pawn, "CapsuleComponent")
    local h = U.valid(cap) and U.num(U.call(cap, "GetScaledCapsuleHalfHeight")) or nil
    self.half = (h and h > 10 and h < 400) and h or (self.cfg.GroundCapsuleHalf or 90)
    return self.half
end

-- 打一条向下的射线，返回地面高度或 nil
function Ground:trace(world, ignore, x, y, top, bottom)
    local ksl = U.find("/Script/Engine.Default__KismetSystemLibrary")
    if not ksl then return nil, "没有 KismetSystemLibrary" end
    local hit = {}
    local ok, r = pcall(function()
        return ksl:LineTraceSingle(world, { X = x, Y = y, Z = top }, { X = x, Y = y, Z = bottom }, 0, false, ignore, 0, hit,
            true, { R = 0, G = 0, B = 0, A = 0 }, { R = 0, G = 0, B = 0, A = 0 }, 0)
    end)
    if not ok then return nil, tostring(r) end
    if not r then return false end
    local p = U.vec(U.field(hit, "ImpactPoint")) or U.vec(U.field(hit, "Location"))
    if not p then return nil, "读不到落点" end
    return p.Z
end

-- 躲东西（不能穿过竹子）：从 from 到 to 打一条射线，返回能飞出去的比例（1＝没挡着），出错返回 nil
function Ground:clearance(world, ignore, from, to, margin)
    local ksl = U.find("/Script/Engine.Default__KismetSystemLibrary")
    if not ksl then return nil end
    local hit = {}
    local ok, r = pcall(function()
        return ksl:LineTraceSingle(world, from, to, 0, false, ignore, 0, hit,
            true, { R = 0, G = 0, B = 0, A = 0 }, { R = 0, G = 0, B = 0, A = 0 }, 0)
    end)
    if not ok then return nil end
    if not r then return 1 end
    local p = U.vec(U.field(hit, "ImpactPoint")) or U.vec(U.field(hit, "Location"))
    if not p then return 1 end
    local dx, dy, dz = to.X - from.X, to.Y - from.Y, to.Z - from.Z
    local total = math.sqrt(dx * dx + dy * dy + dz * dz)
    if total < 1 then return 1 end
    local hx, hy, hz = p.X - from.X, p.Y - from.Y, p.Z - from.Z
    local d = math.sqrt(hx * hx + hy * hy + hz * hz)
    return math.max(0.15, math.min(1, (d - (margin or 30)) / total))
end

-- 每帧调用。返回 角色脚下的地面高度, 精灵脚下的地面高度（nil＝不知道，false＝脚下是空的）
-- 实机：只按“角色位置 − 胶囊体半高”算脚底，精灵落到了地面以下看不见。现在角色脚下也打射线，以射线为准；
-- 两条射线轮流打（每条 0.4 秒一次），每帧平均调用次数不变。
function Ground:update(now, world, pawn, ploc, buddyPos, buddyActor)
    local half = self:halfHeight(pawn)
    local capFoot = ploc.Z - half
    self.capFoot = capFoot
    if self.cfg.GroundTrace ~= false and self.traceFails < 2 and now >= self.nextTrace then
        self.nextTrace = now + (self.cfg.GroundTraceEvery or 0.2)
        self.turn = not self.turn
        local atBuddy = self.turn and buddyPos ~= nil
        local x, y = ploc.X, ploc.Y
        if atBuddy then x, y = buddyPos.X, buddyPos.Y end
        -- 从角色头顶往下打到脚下 3 米：不依赖胶囊体有多高、角色位置在腰还是在脚
        local z, err = self:trace(world, { pawn, buddyActor }, x, y, ploc.Z + 60, ploc.Z - 300)
        if z == nil then
            self.traceFails = self.traceFails + 1
            U.log("地面检测出错（" .. self.traceFails .. "/2，出错两次就只用角色脚底高度）：" .. tostring(err))
            self.groundZ, self.playerGround = nil, nil
        elseif atBuddy then
            self.groundZ = z          -- false：脚下是空的（悬崖、桥边），别下地
        else
            self.playerGround = z ~= false and z or nil
        end
    end
    local tracing = self.cfg.GroundTrace ~= false and self.traceFails < 2
    local foot = (tracing and self.playerGround) or capFoot
    self.foot = foot
    if not tracing then return foot, nil end
    return foot, self.groundZ
end

-- 给日志看的一行数字
function Ground:describe()
    local function f(v) return type(v) == "number" and string.format("%.0f", v) or tostring(v) end
    return "胶囊半高 " .. f(self.half) .. "，按胶囊算的脚底 " .. f(self.capFoot) .. "，角色脚下射线 " .. f(self.playerGround)
        .. "，精灵脚下射线 " .. f(self.groundZ) .. "，用的脚底 " .. f(self.foot) .. "，射线出错 " .. self.traceFails .. " 次"
end

return Ground
