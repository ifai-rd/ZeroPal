-- 喝药检测：直接挂游戏“用药”的函数，不再只靠血量往上涨来猜。
-- 满血时喝药血量一点不变，光看血量认不出来（实测：满血喝了几次，一次都没算“浪费药”，拿不到“药罐子”）。
--
-- 函数名来自游戏电脑上的 UE4SS 对象转储（UE4SS_ObjectDump.txt）：
--   /Script/ProjectPBZ.PBZBackPackSubsystem:UseMedicine(MedicineID: Name, Num: Int)
-- Hook 只在游戏真的调用时才跑，不加每帧开销。回调里只取药的名字，不碰别的游戏对象。
local U = require("util")

local M = {}

local function nameOf(param)
    local ok, s = pcall(function()
        local v = param
        if type(v) == "userdata" or type(v) == "table" then
            if v.get then v = v:get() end
            if v and v.ToString then return v:ToString() end
        end
        return tostring(v)
    end)
    return ok and s or "?"
end

-- 这个药算不算回血药：名字命中 MedicineIgnore 里的词就不算（比如以后发现某些是加攻击的功能药）
function M.counts(id, cfg)
    local n = string.lower(id or "")
    for _, w in ipairs(cfg.MedicineIgnore or {}) do
        if w ~= "" and n:find(string.lower(w), 1, true) then return false end
    end
    return true
end

-- onUse(药的名字)：玩家用了一次药
function M.install(cfg, onUse)
    if cfg.MedicineHook == false or type(RegisterHook) ~= "function" then return {} end
    local installed, seen = {}, {}
    for _, fn in ipairs(cfg.MedicineHooks or {}) do
        local ok = pcall(RegisterHook, fn, function(_ctx, id)
            local name = nameOf(id)
            if not seen[name] then
                seen[name] = true
                U.log("喝药：" .. name .. (M.counts(name, cfg) and "" or "（功能药，不算喝药）"))
            end
            if M.counts(name, cfg) then pcall(onUse, name) end
        end)
        if ok then installed[#installed + 1] = fn end
    end
    U.log("喝药检测：挂上了 " .. #installed .. " 个函数" .. (#installed > 0 and ("（" .. table.concat(installed, "、") .. "）") or "（只能靠血量上涨来认）"))
    return installed
end

return M
