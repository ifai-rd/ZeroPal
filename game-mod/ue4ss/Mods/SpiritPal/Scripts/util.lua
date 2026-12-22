-- 通用小工具：日志、对象有效性、安全调用、极简 JSON 编码。
local U = {}

U.TAG = "[SpiritPal] "
local logFile = nil

function U.setLogFile(path) logFile = path end

function U.log(msg)
    local line = U.TAG .. tostring(msg)
    print(line .. "\n")
    if logFile then
        local f = io.open(logFile, "ab")
        if f then f:write(os.date("%H:%M:%S "), line, "\n"); f:close() end
    end
end

local warned = {}
-- 同一类错误只打印前几次，避免刷屏
function U.warn(key, msg)
    local n = (warned[key] or 0) + 1
    warned[key] = n
    if n <= 3 then U.log("WARN " .. key .. ": " .. tostring(msg)) end
end

function U.valid(o)
    if o == nil then return false end
    local ok, r = pcall(function() return o:IsValid() end)
    return ok and r == true
end

function U.addr(o)
    if not U.valid(o) then return nil end
    local ok, a = pcall(function() return o:GetAddress() end)
    return ok and a or nil
end

-- 读属性，失败返回 nil
function U.field(o, name)
    if o == nil then return nil end
    local ok, v = pcall(function() return o[name] end)
    if ok then return v end
    return nil
end

-- 调方法，失败返回 nil, err
function U.call(o, name, ...)
    if not U.valid(o) then return nil, "invalid object" end
    local args = table.pack(...)
    local ok, r = pcall(function() return o[name](o, table.unpack(args, 1, args.n)) end)
    if ok then return r end
    return nil, r
end

function U.ok(o, name, ...)
    if not U.valid(o) then return false end
    local args = table.pack(...)
    return (pcall(function() return o[name](o, table.unpack(args, 1, args.n)) end))
end

function U.num(v)
    if type(v) == "number" and v == v and v ~= math.huge and v ~= -math.huge then return v end
    return nil
end

function U.vec(v)
    if v == nil then return nil end
    local ok, r = pcall(function() return { X = v.X, Y = v.Y, Z = v.Z } end)
    if ok and U.num(r.X) and U.num(r.Y) and U.num(r.Z) then return r end
    return nil
end

-- 二维向量（FVector2D，比如屏幕大小、控件大小）：没有 Z，不能用 U.vec（它要求 Z 也是数，会一直返回 nil）
function U.vec2(v)
    if v == nil then return nil end
    local ok, r = pcall(function() return { X = v.X, Y = v.Y } end)
    if ok and U.num(r.X) and U.num(r.Y) then return r end
    return nil
end

function U.str(v)
    if type(v) == "string" then return v end
    if v == nil then return nil end
    local ok, s = pcall(function() return v:ToString() end)
    if ok and type(s) == "string" then return s end
    return nil
end

local cache = {}
function U.find(path)
    local c = cache[path]
    if U.valid(c) then return c end
    local ok, o = pcall(StaticFindObject, path)
    if ok and U.valid(o) then cache[path] = o; return o end
    return nil
end

-- 先找已加载的，再尝试加载（只能在游戏线程调用）
function U.load(path)
    if type(path) ~= "string" or path == "" then return nil end
    local o = U.find(path)
    if o then return o end
    if type(LoadAsset) == "function" then
        local ok, r = pcall(LoadAsset, path)
        if ok and U.valid(r) then cache[path] = r; return r end
    end
    -- UE4SS 的 LoadAsset 在影之刃零里读不到 ~mods 包里的新资源，
    -- 改走软引用 + KismetSystemLibrary.LoadAsset_Blocking 就能读到
    local ksl = U.find("/Script/Engine.Default__KismetSystemLibrary")
    if ksl then
        local ok, r = pcall(function()
            return ksl:LoadAsset_Blocking(ksl:Conv_SoftObjPathToSoftObjRef(ksl:MakeSoftObjectPath(path)))
        end)
        if ok and U.valid(r) then cache[path] = r; return r end
    end
    return nil
end

---------------------------------------------------------------- JSON
local escapes = { ['"'] = '\\"', ['\\'] = '\\\\', ['\b'] = '\\b', ['\f'] = '\\f', ['\n'] = '\\n', ['\r'] = '\\r', ['\t'] = '\\t' }
local function encStr(s)
    return '"' .. s:gsub('[%c"\\]', function(c)
        return escapes[c] or string.format("\\u%04x", c:byte())
    end) .. '"'
end

local function isArray(t)
    local n = 0
    for k in pairs(t) do
        if type(k) ~= "number" then return false end
        n = n + 1
    end
    return n == #t
end

function U.json(v)
    local t = type(v)
    if t == "nil" then return "null"
    elseif t == "boolean" then return v and "true" or "false"
    elseif t == "number" then
        if v ~= v or v == math.huge or v == -math.huge then return "null" end
        if math.type and math.type(v) == "integer" then return tostring(v) end
        local s = string.format("%.3f", v):gsub("0+$", "")
        s = s:gsub("%.$", "")
        return s
    elseif t == "string" then return encStr(v)
    elseif t == "table" then
        local parts = {}
        if next(v) ~= nil and isArray(v) then
            for i = 1, #v do parts[i] = U.json(v[i]) end
            return "[" .. table.concat(parts, ",") .. "]"
        end
        local keys = {}
        for k in pairs(v) do keys[#keys + 1] = tostring(k) end
        table.sort(keys)
        for _, k in ipairs(keys) do
            local val = v[k]
            if val == nil then val = v[tonumber(k)] end
            parts[#parts + 1] = encStr(k) .. ":" .. U.json(val)
        end
        return "{" .. table.concat(parts, ",") .. "}"
    end
    return "null"
end

-- 按 UTF-8 字符数自动换行（中文友好）
function U.wrap(text, perLine, maxLines)
    text = tostring(text or ""):gsub("[\r\n]+", " ")
    local lines, cur, n = {}, {}, 0
    for _, cp in utf8.codes(text) do
        local ch = utf8.char(cp)
        cur[#cur + 1] = ch
        -- 半角字符按半个宽度算
        n = n + (cp < 0x2E80 and 0.55 or 1)
        if n >= perLine then
            lines[#lines + 1] = table.concat(cur); cur = {}; n = 0
        end
    end
    if #cur > 0 then lines[#lines + 1] = table.concat(cur) end
    if maxLines and #lines > maxLines then
        local keep = {}
        for i = #lines - maxLines + 1, #lines do keep[#keep + 1] = lines[i] end
        lines = keep
    end
    return table.concat(lines, "\n")
end

function U.utf8len(s)
    local ok, n = pcall(utf8.len, s)
    return ok and n or #s
end

return U
