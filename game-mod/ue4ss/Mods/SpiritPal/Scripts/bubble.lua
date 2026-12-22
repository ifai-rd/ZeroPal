-- 屏幕上的对话气泡：跟着精灵的屏幕位置走，显示 AI 说的话。
-- 一个常驻的 CanvasPanel（挂在 GameInstance 下、加入根集防止被回收），里面一个 Border + TextBlock，
-- 外加一个名字标签。不接收鼠标/键盘输入。只能在游戏线程调用。
local U = require("util")

local Bubble = {}
Bubble.__index = Bubble

local VIS_COLLAPSED, VIS_HIT_TEST_INVISIBLE = 1, 3

function Bubble.new(cfg)
    return setmetatable({
        cfg = cfg, root = nil, border = nil, text = nil, tag = nil, slot = nil, tagSlot = nil,
        subsystem = nil, font = nil, fontScans = 0, lastText = nil, lastFontKey = nil,
        message = nil, until_ = 0, visible = false, failed = 0,
    }, Bubble)
end

-- 借用游戏里已经在显示中文的字体（HUD 数字字体可能不含汉字）
function Bubble:_refreshFont()
    if U.valid(self.font) then return end
    self.fontScans = self.fontScans + 1
    if self.fontScans % 30 ~= 1 then return end
    local best, bestCount, votes = nil, 0, {}
    local ok, list = pcall(FindAllOf, "TextBlock")
    if not ok or not list then return end
    for i, w in ipairs(list) do
        if i > 400 then break end
        pcall(function()
            if w == self.text or w == self.tag then return end
            local s = w:GetText():ToString()
            for _, cp in utf8.codes(s) do
                if cp >= 0x4E00 and cp <= 0x9FFF then
                    local f = w.Font.FontObject
                    if U.valid(f) then
                        local k = f:GetFullName()
                        local e = votes[k] or { font = f, n = 0 }
                        e.n = e.n + 1
                        votes[k] = e
                        if e.n > bestCount then best, bestCount = e.font, e.n end
                    end
                    break
                end
            end
        end)
    end
    if best then
        self.font = best
        U.log("气泡字体: " .. tostring(best:GetFullName()))
    end
end

function Bubble:_ensure()
    if U.valid(self.root) and U.valid(self.text) and U.valid(self.subsystem) then
        local ok, added = pcall(function() return self.subsystem:IsWidgetAdded(self.root) end)
        if ok and added then return true end
        -- 换图后会被自动移出视口，重新加回去
        local re = pcall(function()
            self.subsystem:AddWidget(self.root, {
                Anchors = { Minimum = { X = 0, Y = 0 }, Maximum = { X = 1, Y = 1 } },
                Offsets = { Left = 0, Top = 0, Right = 0, Bottom = 0 },
                Alignment = { X = 0, Y = 0 }, ZOrder = 880, bAutoRemoveOnWorldRemoved = true })
        end)
        return re
    end
    local lib = U.find("/Script/Engine.Default__SubsystemBlueprintLibrary")
    local subCls = U.find("/Script/UMG.GameViewportSubsystem")
    local instance = require("UEHelpers").GetGameInstance()
    if not (lib and subCls and U.valid(instance)) then return false end
    self.subsystem = lib:GetEngineSubsystem(subCls)
    if not U.valid(self.subsystem) then return false end
    -- RF_Transient | RF_MarkAsRootSet：整个会话常驻，不随地图销毁
    self.root = StaticConstructObject(U.find("/Script/UMG.CanvasPanel"), instance, 0, 0xC0)
    if not U.valid(self.root) then return false end
    self.root:SetVisibility(VIS_HIT_TEST_INVISIBLE)

    self.border = StaticConstructObject(U.find("/Script/UMG.Border"), self.root, FName("SpiritPalBubble"))
    self.text = StaticConstructObject(U.find("/Script/UMG.TextBlock"), self.root, FName("SpiritPalText"))
    self.tag = StaticConstructObject(U.find("/Script/UMG.TextBlock"), self.root, FName("SpiritPalTag"))
    if not (U.valid(self.border) and U.valid(self.text)) then return false end

    self.border:SetVisibility(VIS_HIT_TEST_INVISIBLE)
    pcall(function() self.border:SetBrushColor({ R = 0.04, G = 0.035, B = 0.06, A = 0.78 }) end)
    pcall(function() self.border:SetPadding({ Left = 16, Top = 10, Right = 16, Bottom = 12 }) end)
    pcall(function() self.border:SetContent(self.text) end)
    self.text:SetVisibility(VIS_HIT_TEST_INVISIBLE)
    pcall(function() self.text:SetColorAndOpacity({ SpecifiedColor = { R = 1, G = 0.95, B = 0.86, A = 1 }, ColorUseRule = 0 }) end)
    pcall(function() self.text:SetShadowColorAndOpacity({ R = 0, G = 0, B = 0, A = 0.9 }) end)
    pcall(function() self.text:SetShadowOffset({ X = 1, Y = 1 }) end)
    pcall(function() self.text:SetJustification(0) end)

    self.slot = self.root:AddChildToCanvas(self.border)
    pcall(function()
        self.slot:SetAutoSize(true)
        self.slot:SetAlignment({ X = 0.5, Y = 1.0 })   -- 底部中点对准精灵上方
        self.slot:SetZOrder(2)
    end)
    if U.valid(self.tag) then
        self.tag:SetVisibility(VIS_HIT_TEST_INVISIBLE)
        pcall(function() self.tag:SetColorAndOpacity({ SpecifiedColor = { R = 1, G = 0.84, B = 0.45, A = 0.95 }, ColorUseRule = 0 }) end)
        pcall(function() self.tag:SetShadowColorAndOpacity({ R = 0, G = 0, B = 0, A = 1 }) end)
        pcall(function() self.tag:SetShadowOffset({ X = 1, Y = 1 }) end)
        self.tagSlot = self.root:AddChildToCanvas(self.tag)
        pcall(function() self.tagSlot:SetAutoSize(true); self.tagSlot:SetAlignment({ X = 0.5, Y = 0 }) end)
    end
    self.border:SetVisibility(VIS_COLLAPSED)
    return self:_ensure()
end

function Bubble:say(text, seconds)
    self.message = tostring(text or "")
    local n = U.utf8len(self.message)
    local dur = tonumber(seconds) or 0
    if dur <= 0 then dur = math.max(self.cfg.BubbleMinSeconds, 1.2 + n * 0.22) end
    self.until_ = os.clock() + dur
end

function Bubble:clear() self.message = nil end

function Bubble:_setText(widget, s, size, key)
    if key and self[key] == s then return end
    pcall(function() widget:SetText(FText(s)) end)
    if key then self[key] = s end
end

function Bubble:_applyFont()
    local fkey = (U.addr(self.font) or 0) .. ":" .. self.cfg.BubbleFontSize
    if fkey == self.lastFontKey then return end
    pcall(function()
        local info = self.text.Font
        if U.valid(self.font) then info.FontObject = self.font end
        info.Size = self.cfg.BubbleFontSize
        self.text:SetFont(info)
    end)
    if U.valid(self.tag) then
        pcall(function()
            local info = self.tag.Font
            if U.valid(self.font) then info.FontObject = self.font end
            info.Size = math.max(11, math.floor(self.cfg.BubbleFontSize * 0.7))
            pcall(function() info.OutlineSettings.OutlineSize = 1 end)
            self.tag:SetFont(info)
        end)
    end
    self.lastFontKey = fkey
end

-- 气泡（底部中点对齐）推回屏幕里，四边各留 margin。纯计算，方便测试
local function clampBubble(x, y, w, h, vw, vh, margin, sideGap)
    margin = margin or 12
    w, h = w or 0, h or 0
    if vh and vh > 0 and sideGap and vw and vw > 0 and y - h < margin then
        -- 头顶放不下（实测：近景两行长句往下推，压住她的脸）：贴着屏幕顶，挪到她旁边（往屏幕中间那侧）
        y = h + margin
        local toLeft = x > vw / 2
        x = toLeft and (x - w / 2 - sideGap) or (x + w / 2 + sideGap)
        x = math.max(w / 2 + margin, math.min(vw - w / 2 - margin, x))
        return x, y
    end
    if vw and vw > 0 then
        x = math.max(w / 2 + margin, math.min(vw - w / 2 - margin, x))
    end
    if vh and vh > 0 then
        -- 头顶放不下：翻到精灵下面（气泡底边对齐，所以往下挪一个气泡高再加精灵身高）
        if y - h < margin then y = y + h + 70 end
        y = math.max(h + margin, math.min(vh - margin, y))
    end
    return x, y
end
Bubble.clampBubble = clampBubble

-- 按文字估一个气泡宽度（像素）：最长一行的字数 × 字号（磅换成像素 ×4/3）+ 左右内边距。
-- 实测：她在画面右边时气泡右半边被切掉，量到的大小有时是旧的或量不到，就用这个兜底
local function estimateWidth(wrapped, fontSize)
    local longest = 0
    for line in tostring(wrapped or ""):gmatch("[^\n]+") do
        local n = 0
        for _, cp in utf8.codes(line) do n = n + (cp < 128 and 0.55 or 1) end
        longest = math.max(longest, n)
    end
    return longest * (fontSize or 20) * 4 / 3 + 32
end
Bubble.estimateWidth = estimateWidth

-- 自己算屏幕宽（摆放单位）：精灵在镜头里的横向比例 f（0 左 ~ 1 右），屏幕宽 = sx ÷ f。
-- 精灵太靠中间（f 接近 0.5 也能算，但离 0 太近不行）或在镜头后面时返回 nil
function Bubble.widthFromFraction(sx, camPos, camYaw, camPitch, fovDeg, wp)
    if not (sx and camPos and wp and fovDeg and fovDeg > 1) then return nil end
    local dx, dy, dz = wp.X - camPos.X, wp.Y - camPos.Y, wp.Z - camPos.Z
    local cy, sy_ = math.cos(math.rad(camYaw)), math.sin(math.rad(camYaw))
    local cp, sp = math.cos(math.rad(camPitch or 0)), math.sin(math.rad(camPitch or 0))
    -- 镜头坐标：前、右（UE：X 前、Y 右、Z 上；pitch 抬头为正）
    local fwd = (dx * cy + dy * sy_) * cp + dz * sp
    local right = -dx * sy_ + dy * cy
    if fwd < 10 then return nil end
    local f = 0.5 + 0.5 * (right / fwd) / math.tan(math.rad(fovDeg) / 2)
    if f < 0.2 or f > 1.05 then return nil end
    return sx / f, f
end

function Bubble.calibrateWidth(pc, wp, sx)
    local cam = U.field(pc, "PlayerCameraManager")
    if not U.valid(cam) then return nil end
    local loc = U.vec(U.call(cam, "GetCameraLocation"))
    local rot = U.call(cam, "GetCameraRotation")
    local fov = U.call(cam, "GetFOVAngle")
    if not (loc and rot and U.num(rot.Yaw) and U.num(fov)) then return nil end
    return Bubble.widthFromFraction(sx, loc, rot.Yaw, U.num(rot.Pitch) and rot.Pitch or 0, fov, wp)
end

-- 每帧调用。worldPos = 精灵头顶的世界坐标；hidden = 精灵是否隐藏
function Bubble:update(pc, world, worldPos, hidden)
    if not self.cfg.ShowBubble and not self.cfg.ShowNameTag then return end
    local ok, err = pcall(function()
        if not self:_ensure() then return end
        self:_refreshFont()
        self:_applyFont()
        local now = os.clock()
        local showMsg = self.cfg.ShowBubble and self.message and now < self.until_ and not hidden
        -- 人形角色的名字放头顶上方，和气泡同一个位置，所以说话时先让给气泡
        local showTag = self.cfg.ShowNameTag and not hidden and not (self.human and showMsg)
        local sx, sy
        if (showMsg or showTag) and worldPos and U.valid(pc) then
            local screen = { X = 0, Y = 0 }
            local projected = pc:ProjectWorldLocationToScreen(worldPos, screen, false)
            if projected == true then
                local layout = U.find("/Script/UMG.Default__WidgetLayoutLibrary")
                local scale = layout and layout:GetViewportScale(world) or 1
                if type(scale) ~= "number" or scale <= 0 then scale = 1 end
                sx, sy = screen.X / scale, screen.Y / scale
                -- 屏幕大小每 2 秒读一次就够（窗口很少变）
                if showMsg and (not self.viewW or now >= (self.nextViewAt or 0)) then
                    self.nextViewAt = now + 2
                    local vs = layout and U.vec2(layout:GetViewportSize(world))
                    if vs and vs.X > 0 then self.viewW, self.viewH = vs.X / scale, vs.Y / scale end
                    -- 实测：2560×1440 屏幕上，按“视口大小 ÷ 缩放”算出 1920 宽，但气泡摆放用的单位里
                    -- 整个屏幕只有约 1380 宽（她在 90% 处，日志却说 62%），所以从来没推。改成直接量气泡所在画布的大小，
                    -- 它和 SetPosition 用的是同一套单位
                    local okG, cs = pcall(function()
                        local sl = U.find("/Script/UMG.Default__SlateBlueprintLibrary")
                        return sl and U.vec2(sl:GetLocalSize(self.root:GetCachedGeometry()))
                    end)
                    self.viewSrc = "视口"
                    if okG and cs and cs.X > 100 and cs.Y > 100 then
                        self.canvasW, self.canvasH = cs.X, cs.Y
                        self.viewW, self.viewH, self.viewSrc = cs.X, cs.Y, "画布"
                    end
                    -- 实测：游戏设置里的分辨率读出来是 3840（可能是 Windows 显示缩放 150%），投影坐标却是 2560 宽。
                    -- 投影用的是玩家控制器的视口，直接问它要宽高（整数输出参数），和投影一定是同一套像素
                    local okP, pw, ph = pcall(function()
                        local sxT, syT = {}, {}
                        pc:GetViewportSize(sxT, syT)
                        local function iv(t) return U.num(t) and t or (type(t) == "table" and (U.num(t[1]) and t[1] or U.num(t.SizeX) and t.SizeX or U.num(t.SizeY) and t.SizeY or U.num(t.Value) and t.Value)) or nil end
                        return iv(sxT), iv(syT)
                    end)
                    self.pcVp = okP and (tostring(pw) .. "×" .. tostring(ph)) or "读不到"
                    if self.viewSrc ~= "画布" and okP and pw and ph and pw > 100 and ph > 100 then
                        self.viewW, self.viewH, self.viewSrc = pw / scale, ph / scale, "控制器视口"
                    elseif self.viewSrc ~= "画布" then
                        -- 实测：画布量不到（nil）。视口大小读到 3840 宽（内部渲染分辨率），可投影坐标是真实屏幕 2560 宽的像素。
                        -- 用游戏设置里的屏幕分辨率（和投影是同一套像素）÷ 缩放
                        local okR, res = pcall(function()
                            local gus = U.find("/Script/Engine.Default__GameUserSettings")
                            local st = gus and gus:GetGameUserSettings()
                            return st and U.vec2(st:GetScreenResolution())
                        end)
                        if okR and res and res.X > 100 and res.Y > 100 then
                            self.viewW, self.viewH, self.viewSrc = res.X / scale, res.Y / scale, "分辨率"
                        end
                    end
                    -- 实测：控制器视口、分辨率都报 3840，可投影坐标和气泡摆放用的是约 2560 那一套（游戏开了渲染缩放/超分，
                    -- 质量档 66.7%）。接口都不可靠，就自己算：用镜头位置、朝向、视野角算出精灵在屏幕上的横向比例 f，
                    -- 那么屏幕宽 = 投影出来的 x ÷ f。和投影、摆放天然是同一套单位
                    local okC, cw = pcall(Bubble.calibrateWidth, pc, worldPos, sx)
                    if okC and cw and self.viewW and self.viewH and self.viewW > 0 then
                        local aspect = self.viewH / self.viewW
                        -- 平滑一下，避免每次量的小误差让气泡跳
                        self.calW = self.calW and (self.calW * 0.7 + cw * 0.3) or cw
                        self.viewW, self.viewH, self.viewSrc = self.calW, self.calW * aspect, "自己算"
                    elseif self.calW and self.viewW and self.viewW > 0 then
                        local aspect = self.viewH / self.viewW
                        self.viewW, self.viewH, self.viewSrc = self.calW, self.calW * aspect, "自己算（上次）"
                    end
                    if (self.cfg.BubbleScreenW or 0) > 0 then
                        -- 实在量不准时手动填：真实屏幕宽（像素），按缩放换算
                        self.viewW = self.cfg.BubbleScreenW / scale
                        self.viewH = (self.cfg.BubbleScreenH or self.cfg.BubbleScreenW * 9 / 16) / scale
                        self.viewSrc = "手动"
                    end
                    self.rawScreen, self.rawScale = screen.X, scale
                end
            end
        end
        local offscreen = false
        if not sx then
            showTag = false
            -- 精灵转到镜头后面：话照说，字幕改放屏幕下方中间（以前直接不显示，说了却看不到字）
            if showMsg and self.viewW then
                sx, sy, offscreen = self.viewW / 2, self.viewH - 110, true
            else
                showMsg = false
            end
        end
        if showMsg then
            local wrapped = U.wrap(self.message, self.cfg.BubbleMaxCharsPerLine, 6)
            self:_setText(self.text, wrapped, nil, "lastText")
            -- 实玩反馈：精灵飞高了气泡会出画。按气泡实际大小把它推回屏幕里（大小每 0.5 秒量一次）
            if self.bwMsg ~= self.message and self.bw then
                -- 换了一句话：上一句的大小不能再用（不然长句之后的短句会被推得太远），先按文字估
                self.bw, self.nextSizeAt = nil, math.min(self.nextSizeAt or 0, now + 0.1)
            end
            if now >= (self.nextSizeAt or 0) then
                self.nextSizeAt = now + 0.5
                local ds = U.vec2(U.call(self.border, "GetDesiredSize"))
                if ds and ds.X > 0 then
                    -- 实测：刚换新话时量到的还是上一句的大小，晚一句；换话后第一次量的不算
                    if self.bwMsg == self.message then self.bw, self.bh = ds.X, ds.Y end
                    self.bwMsg = self.message
                end
            end
            local okW, estW = pcall(estimateWidth, wrapped, self.cfg.BubbleFontSize)
            local bw = math.max(self.bw or 0, okW and estW or 0)
            -- 气泡高也按文字估（行数 × 行高 + 内边距），换话后第一次量不到时不至于当成 0
            local lines = 1
            for _ in tostring(wrapped):gmatch("\n") do lines = lines + 1 end
            local bh = math.max(self.bh or 0, lines * (self.cfg.BubbleFontSize or 20) * 4 / 3 * 1.25 + 22)
            local side = (not offscreen) and (self.cfg.BubbleSideGap or 70) or nil
            local bx, by = clampBubble(sx, offscreen and sy or sy - 18, bw, bh, self.viewW, self.viewH, nil, side)
            self.slot:SetPosition({ X = bx, Y = by })
            if self.loggedMsg ~= self.message then
                -- 每句话记一行（实测：靠边被切，要看屏幕大小、气泡大小量到没有）
                self.loggedMsg = self.message
                U.log(string.format("气泡位置：屏幕 %s×%s（来自%s，控制器视口 %s，画布 %s，原始 x=%s，缩放 %s），气泡宽 %s（估 %.0f），精灵 x=%.0f → 气泡 x=%.0f",
                    tostring(self.viewW and math.floor(self.viewW)), tostring(self.viewH and math.floor(self.viewH)), tostring(self.viewSrc), tostring(self.pcVp),
                    tostring(self.canvasW and math.floor(self.canvasW)), tostring(self.rawScreen and math.floor(self.rawScreen)),
                    tostring(self.rawScale), tostring(self.bw and math.floor(self.bw)), okW and estW or -1, sx or -1, bx or -1))
            end
            self.border:SetVisibility(VIS_HIT_TEST_INVISIBLE)
        else
            self.border:SetVisibility(VIS_COLLAPSED)
        end
        if U.valid(self.tag) then
            if showTag then
                self:_setText(self.tag, self.cfg.NameTag or "", nil, "lastTag")
                self.tagSlot:SetPosition({ X = sx, Y = self.human and sy - 40 or sy + 25 })
                self.tag:SetVisibility(VIS_HIT_TEST_INVISIBLE)
            else
                self.tag:SetVisibility(VIS_COLLAPSED)
            end
        end
    end)
    if not ok then
        self.failed = self.failed + 1
        U.warn("bubble", err)
    end
end

function Bubble:hideAll()
    pcall(function()
        if U.valid(self.border) then self.border:SetVisibility(VIS_COLLAPSED) end
        if U.valid(self.tag) then self.tag:SetVisibility(VIS_COLLAPSED) end
    end)
end

return Bubble
