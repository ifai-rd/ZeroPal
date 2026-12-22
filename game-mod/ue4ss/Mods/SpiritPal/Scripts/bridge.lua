-- 和桌面陪伴程序之间的文件桥（runtime/ 目录下）：
--   state.json   游戏 → 程序：当前游戏状态快照（覆盖写）
--   events.jsonl 游戏 → 程序：事件流（追加写，过大时清空，程序按长度变化自动重置）
--   inbox.txt    程序 → 游戏：指令。首行 "#epoch\t<id>"，之后每行 "cmd\targ1\targ2..."
--   ack.txt      游戏 → 程序："<epoch>\t<已处理行数>"，程序据此决定何时清空 inbox
-- 只读写这几个固定文件，不执行任何外部内容。
local U = require("util")

local Bridge = {}
Bridge.__index = Bridge

local MAX_EVENTS_BYTES = 262144
local MAX_INBOX_BYTES = 65536

function Bridge.new(dir)
    local self = setmetatable({ dir = dir, seq = 0, epoch = nil, done = 0, broken = false }, Bridge)
    -- 启动时清掉上次残留的事件，避免程序把旧事件当新事件
    local f = io.open(dir .. "/events.jsonl", "wb")
    if f then f:close() else
        self.broken = true
        U.log("无法写入 " .. dir .. "（runtime 目录不存在或没有写权限），桥接关闭")
    end
    return self
end

function Bridge:writeState(tbl)
    if self.broken then return end
    local f = io.open(self.dir .. "/state.json", "wb")
    if not f then return end
    f:write(U.json(tbl))
    f:close()
end

function Bridge:event(name, data)
    if self.broken then return end
    self.seq = self.seq + 1
    local rec = data or {}
    rec.type = name
    rec.seq = self.seq
    rec.t = os.time()
    local path = self.dir .. "/events.jsonl"
    local f = io.open(path, "ab")
    if not f then return end
    local size = f:seek("end") or 0
    if size > MAX_EVENTS_BYTES then
        f:close()
        f = io.open(path, "wb")
        if not f then return end
    end
    f:write(U.json(rec), "\n")
    f:close()
end

local function split(line)
    local out, start = {}, 1
    while true do
        local at = line:find("\t", start, true)
        if not at then out[#out + 1] = line:sub(start); break end
        out[#out + 1] = line:sub(start, at - 1)
        start = at + 1
    end
    return out
end
Bridge.split = split

-- 返回新指令列表：{ {cmd, args...}, ... }
function Bridge:poll()
    if self.broken then return {} end
    local f = io.open(self.dir .. "/inbox.txt", "rb")
    if not f then return {} end
    local content = f:read("a") or ""
    f:close()
    if #content == 0 or #content > MAX_INBOX_BYTES then return {} end
    local lines = {}
    for line in content:gmatch("([^\n]*)\n") do
        lines[#lines + 1] = line:gsub("\r$", "")
    end
    if #lines == 0 then return {} end
    local head = split(lines[1])
    if head[1] ~= "#epoch" or not head[2] then return {} end
    if head[2] ~= self.epoch then
        self.epoch = head[2]
        self.done = 0
    end
    local cmds = {}
    for i = 2 + self.done, #lines do
        local parts = split(lines[i])
        if parts[1] and parts[1] ~= "" then cmds[#cmds + 1] = parts end
    end
    local total = #lines - 1
    if total ~= self.done then
        self.done = total
        local a = io.open(self.dir .. "/ack.txt", "wb")
        if a then a:write(self.epoch, "\t", tostring(self.done)); a:close() end
    end
    return cmds
end

return Bridge
