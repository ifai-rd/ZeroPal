-- 游戏里的人物在说话（不是过场动画：比如边走边聊、NPC 搭话）时，让陪伴程序立刻闭嘴。
-- 游戏里开始播人物对话的时候一定不要插话。
--
-- 做法：挂几个“播对话语音”的游戏函数（Hook 只在游戏真的调用时才跑，不加每帧开销）：
--   1. 虚幻自带的 PlayDialogue2D / SpawnDialogue… 系列
--   2. Wwise 的 PostEvent：事件名里带对话关键词（vo_、dialog…）才算，打斗的喊叫、脚步不算。
--      默认关（DialogueAkEnabled = false）：打 Boss 时游戏崩溃，嫌疑最大的就是它
-- 哪个真的管用要在游戏电脑上看：DialogueDebug 打开时，把见到的 Wwise 事件名（最多 200 个，不重复）写进日志，
-- 照着日志改 config.lua 里的 DialogueAkPatterns。
local U = require("util")

local M = {}

local function lower(s) return string.lower(s or "") end

-- 事件名算不算人物对话：命中关键词、且不命中排除词
function M.isDialogue(name, cfg)
    local n = lower(name)
    if n == "" then return false end
    for _, x in ipairs(cfg.DialogueAkExclude or {}) do
        if n:find(lower(x), 1, true) then return false end
    end
    for _, p in ipairs(cfg.DialogueAkPatterns or {}) do
        if n:find(lower(p)) then return true end
    end
    return false
end

local function objName(param)
    local ok, name = pcall(function()
        local o = param
        if type(o) ~= "userdata" and type(o) ~= "table" then return nil end
        if o.get then o = o:get() end
        -- 先确认对象还活着再取名字（回调里碰到已经释放的对象会读到空指针偏移）
        if o == nil or not o.IsValid or not o:IsValid() then return nil end
        return o:GetFName():ToString()
    end)
    return ok and name or nil
end

-- onTalk(来源说明)：有人在说话时调用
function M.install(cfg, onTalk)
    if cfg.DialogueSilence == false or type(RegisterHook) ~= "function" then return {} end
    local installed, seen, nseen = {}, {}, 0
    for _, fn in ipairs(cfg.DialogueHooks or {}) do
        local ok = pcall(RegisterHook, fn, function() pcall(onTalk, fn) end)
        if ok then installed[#installed + 1] = fn end
    end
    for _, fn in ipairs(cfg.DialogueAkEnabled and cfg.DialogueAkHooks or {}) do
        local ok = pcall(RegisterHook, fn, function(_ctx, ev)
            local name = objName(ev)
            if not name then return end
            if cfg.DialogueDebug and not seen[name] and nseen < 200 then
                seen[name], nseen = true, nseen + 1
                U.log("声音事件：" .. name .. (M.isDialogue(name, cfg) and "（算人物对话）" or ""))
            end
            if M.isDialogue(name, cfg) then pcall(onTalk, name) end
        end)
        if ok then installed[#installed + 1] = fn end
    end
    U.log("人物对话检测：挂上了 " .. #installed .. " 个函数" .. (#installed > 0 and ("（" .. table.concat(installed, "、") .. "）") or ""))
    return installed
end

return M
