-- 形象（皮肤）文件：纯文本数据，不执行任何代码，玩家之间互传也安全。
-- 文件放在 Scripts/skins/<名字>.skin（自带）或 runtime/skins/<名字>.skin（设置页导入的）。
--
-- 格式（每行一条，# 开头是注释，数字用空格隔开）：
--   name 阿萤                         显示用的名字
--   color body 1 0.86 0.62            颜色键 → RGB(0~1)。部件用颜色键上色；角色配色会覆盖同名键
--   part head sphere body  0 0 6  0 0 0  0.17 0.17 0.165  squash
--        名字 形状  颜色键  位置xyz(cm) 旋转 pitch yaw roll(度)  缩放xyz(基础形状直径 100cm)  [标记…]
--        形状：sphere / cone / cylinder / cube
--        标记：wingL / wingR（会扇动，左右相反） upper（扇得更大） lamp（跟着呼吸发光） squash（说话时一缩一缩）
--              hinge（位置填的是根部＝形状本地 -Z 那一端，扇动时绕根部转，适合翅膀、穗子）
--   voxel 2.5                         体素模型：每个小方块边长（cm）
--   v body 0 0 0  1 0 0  ...           体素：颜色键 + 一串格子坐标（整数 x y z，x 朝前 z 朝上）
--   hd 名字.spm                        高清模型（同一文件夹里的网格文件，见 hdmesh.lua）；游戏里画得出来就用它，画不出来再用部件/体素
-- 一个文件里可以同时有 part 和 v。
local Skin = {}

local MESHES = { sphere = true, cone = true, cylinder = true, cube = true }
local FLAGS = { wingL = true, wingR = true, upper = true, lamp = true, squash = true, hinge = true }
Skin.MAX_VOXELS = 1500

local function words(line)
    local t = {}
    for w in line:gmatch("%S+") do t[#t + 1] = w end
    return t
end

local function clampNum(x, lo, hi)
    x = tonumber(x)
    if not x or x ~= x then return nil end
    return math.max(lo, math.min(hi, x))
end

-- 解析成 { name, colors = {key={R,G,B}}, parts = {...同 body.lua 的 PARTS 格式}, voxel = { size, groups = { key = {x,y,z,x,y,z...} }, count } }
-- 返回 skin, 警告列表。完全读不出东西时 skin 为 nil。
function Skin.parse(text)
    local s = { colors = {}, parts = {}, voxel = nil }
    local warns = {}
    local n = 0
    for raw in (text or ""):gmatch("[^\r\n]+") do
        n = n + 1
        local line = raw:gsub("^%s+", "")
        if line ~= "" and line:sub(1, 1) ~= "#" then
            local w = words(line)
            local kind = w[1]
            if kind == "name" then
                s.name = line:match("^name%s+(.-)%s*$")
            elseif kind == "color" and #w >= 5 then
                local r, g, b = clampNum(w[3], 0, 1), clampNum(w[4], 0, 1), clampNum(w[5], 0, 1)
                if r and g and b then s.colors[w[2]] = { R = r, G = g, B = b } else warns[#warns + 1] = "第" .. n .. "行颜色不对" end
            elseif kind == "part" and #w >= 13 then
                local nums = {}
                for i = 5, 13 do nums[#nums + 1] = clampNum(w[i], -1000, 1000) end
                if MESHES[w[3]] and #nums == 9 then
                    local def = {
                        name = w[2], mesh = w[3], color = w[4],
                        loc = { nums[1], nums[2], nums[3] }, rot = { nums[4], nums[5], nums[6] },
                        scale = { math.max(0.001, nums[7]), math.max(0.001, nums[8]), math.max(0.001, nums[9]) },
                    }
                    for i = 14, #w do
                        local f = w[i]
                        if FLAGS[f] then
                            if f == "wingL" then def.wing = -1 elseif f == "wingR" then def.wing = 1 else def[f] = true end
                        end
                    end
                    if #s.parts < 80 then s.parts[#s.parts + 1] = def end
                else
                    warns[#warns + 1] = "第" .. n .. "行部件不对"
                end
            elseif kind == "hd" and w[2] then
                local f = w[2]
                if #f <= 200 and f:sub(-4) == ".spm" and not f:find("[/\\:]") and not f:find("%.%.") then s.hd = f
                else warns[#warns + 1] = "第" .. n .. "行高清模型文件名不对" end
            elseif kind == "voxel" then
                s.voxel = s.voxel or { groups = {}, count = 0 }
                s.voxel.size = clampNum(w[2], 0.2, 20) or 2.5
            elseif kind == "v" and #w >= 5 then
                s.voxel = s.voxel or { size = 2.5, groups = {}, count = 0 }
                local g = s.voxel.groups[w[2]] or {}
                s.voxel.groups[w[2]] = g
                for i = 3, #w - 2, 3 do
                    if s.voxel.count >= Skin.MAX_VOXELS then break end
                    local x, y, z = tonumber(w[i]), tonumber(w[i + 1]), tonumber(w[i + 2])
                    if x and y and z then
                        g[#g + 1] = x; g[#g + 1] = y; g[#g + 1] = z
                        s.voxel.count = s.voxel.count + 1
                    end
                end
            end
        end
    end
    if #s.parts == 0 and not (s.voxel and s.voxel.count > 0) and not s.hd then return nil, warns end
    if s.voxel and s.voxel.count >= Skin.MAX_VOXELS then warns[#warns + 1] = "体素太多，只用了前 " .. Skin.MAX_VOXELS .. " 个" end
    s.hasWings = false
    for _, p in ipairs(s.parts) do if p.wing then s.hasWings = true end end
    return s, warns
end

local function readFile(path)
    local f = io.open(path, "rb")
    if not f then return nil end
    local t = f:read("*a")
    f:close()
    return t
end

-- 只允许字母数字、下划线、横线和中文，防止 ../ 之类的路径
function Skin.safeName(name)
    if type(name) ~= "string" or name == "" or #name > 64 then return nil end
    if name:find("[/\\%.%s:]") then return nil end
    return name
end

-- 按名字找形象文件：先找 runtime/skins（导入的），再找 Scripts/skins（自带的）
function Skin.load(name, modDir)
    name = Skin.safeName(name)
    if not name then return nil, "名字不合法" end
    for _, dir in ipairs({ modDir .. "/runtime/skins/", modDir .. "/Scripts/skins/" }) do
        local text = readFile(dir .. name .. ".skin")
        if text then
            local s, warns = Skin.parse(text)
            if s then
                s.id = name
                s.dir = dir
                return s, warns
            end
            return nil, "文件里没有可用的部件: " .. dir .. name .. ".skin"
        end
    end
    return nil, "找不到形象 " .. name
end

return Skin
