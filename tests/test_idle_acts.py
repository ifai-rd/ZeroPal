"""待机小动作（平时要有一些简单的动作）：平静时每隔一阵做一个两三秒的小动作，
只用模型有的部件，开头结尾平滑，被打断时淡出，每帧不多调引擎。"""
import pathlib

from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    return L


def total(body, parts):
    s = 0.0
    if body:
        for k in ("pitch", "yaw", "roll", "z"):
            v = body[k]
            if v is not None:
                s += abs(v) if k != "yaw" else abs(((v + 180) % 360) - 180)
        for k in ("sx", "sz"):
            v = body[k]
            if v is not None:
                s += abs(v) * 100
    if parts:
        for _, a in parts.items():
            s += abs(a.Pitch or 0) + abs(a.Yaw or 0) + abs(a.Roll or 0)
    return s


def test_clips_smooth_and_visible():
    L = new_lua()
    IA = L.eval('require("idleacts")')[0]
    full = L.eval('require("idleacts").new({}, require("idleacts").hasFrom({"head", "arm_l", "arm_r", "tail", "ear_l", "ear_r", "skirt"}))')
    for key in IA.ORDER.values():
        clip = IA.CLIPS[key]
        b0, p0 = clip.f(0.0, full)
        b1, p1 = clip.f(0.999, full)
        assert total(b0, p0) < 3 and total(b1, p1) < 6, f"{key} 开头结尾要接近 0，不然一开始一结束会跳"
        peak = max(total(*clip.f(i / 50, full)) for i in range(51))
        assert peak > 15, f"{key} 动作要看得出来（{peak:.1f}）"
        prev = total(*clip.f(0, full))
        for i in range(1, 201):
            cur = total(*clip.f(i / 200, full))
            assert abs(cur - prev) < 40, f"{key} 第 {i} 步跳太大"
            prev = cur
    print("每个小动作：开头结尾平滑、幅度看得出来")


def test_only_uses_parts_model_has():
    L = new_lua()
    none = L.execute('local IA = require("idleacts"); return table.concat(IA.new({}, IA.hasFrom({})):available(), ",")')
    assert set(none.split(",")) == {"look", "spin", "hop", "doze"}, none
    arms = L.execute('local IA = require("idleacts"); return table.concat(IA.new({}, IA.hasFrom({"arm_l", "arm_r", "head"})):available(), ",")')
    assert "stretch" in arms and "wave" in arms and "wag" not in arms
    only = L.execute('local IA = require("idleacts"); return table.concat(IA.new({ HDActs = { "hop", "wag" } }, IA.hasFrom({})):available(), ",")')
    assert only == "hop", only


def test_schedule_calm_only_and_fade():
    L = new_lua()
    res = L.execute(r'''
local IA = require("idleacts")
local seq = { 0.0, 0.5, 0.99, 0.2, 0.7 }
local i = 0
local function rnd() i = i % #seq + 1; return seq[i] end
local a = IA.new({ HDActMin = 5, HDActMax = 10 }, IA.hasFrom({ "head", "arm_l", "arm_r" }), rnd)
-- 一直不平静：不做
for _ = 1, 60 * 30 do assert(a:update(1 / 60, false) == nil) end
-- 平静：5～10 秒内开始
local started, keys, last = nil, {}, nil
for f = 1, 60 * 60 do
  local _, _, key = a:update(1 / 60, true)
  if key and not started then started = f / 60 end
  if key and key ~= last then keys[#keys + 1] = key end
  last = key
end
-- 做到一半被打断：0.3 秒内淡出，权重一路变小
a:play("look")
for _ = 1, 30 do a:update(1 / 60, true) end
local ws = {}
for _ = 1, 60 do   -- 连续不平静 0.4 秒后才开始淡出，再 0.3 秒淡完
 local _, _, k, w = a:update(1 / 60, false); ws[#ws + 1] = w or 0 end
local off = IA.new({ HDIdleActs = false }, {}, rnd)
off:play("hop")
return started, table.concat(keys, ","), table.concat(ws, ","), off:update(1 / 60, true) == nil
''')
    started, keys, ws, off = res
    print("第一次开始：", round(started, 1), "秒；一分钟里做了：", keys)
    assert 4.9 <= started <= 11, started
    ks = keys.split(",")
    assert len(ks) >= 3, "一分钟里要做好几次"
    assert all(ks[i] != ks[i + 1] for i in range(len(ks) - 1)), "不连着做同一个"
    w = [float(x) for x in ws.split(",")]
    assert all(w[i + 1] <= w[i] + 1e-9 for i in range(len(w) - 1)) and w[-1] == 0, w
    assert off, "HDIdleActs = false 时不做"


def test_body_applies_acts_without_extra_engine_calls():
    L = new_lua()
    res = L.execute(r'''
U = require("util")
U.log = function() end
local Body = require("body")
local calls = 0
local function comp() return { IsValid = function() return true end,
  K2_SetRelativeTransform = function(self, h) calls = calls + 1; LASTH = h end,
  K2_SetRelativeLocationAndRotation = function(self, p, r) calls = calls + 1 end } end
local cfg = require("config")
local b = Body.new(cfg, nil)
b.hasHD = true
b.parts = { { def = { name = "hd" }, comp = comp(), hd = true },
            { def = { name = "hd_head" }, comp = comp(), hdPart = "head", pivot = { X = 0, Y = 0, Z = 5 } } }
local hs = { X = 1, Y = 1, Z = 1 }
local st = { idle = 1, perch = 0, combat = 0 }
-- 不做小动作时的每帧调用数
b.acts = require("idleacts").new({ HDIdleActs = true, HDActMin = 1000, HDActMax = 1000 }, { head = true })
calls = 0
for _ = 1, 60 do b:applyTransforms(0, hs, 0, 1 / 60, st) end
local base = calls
-- 转个圈：整体要转起来
b.acts:play("spin")
calls = 0
local maxYaw = 0
for _ = 1, 50 do
  b:applyTransforms(0, hs, 0, 1 / 60, st)
  local q = LASTH.Rotation
  local yaw = math.deg(2 * math.atan(q.Z, q.W))
  if math.abs(yaw) > maxYaw then maxYaw = math.abs(yaw) end
end
return base, calls * 60 / 50, maxYaw
''')
    base, during, max_yaw = res
    print(f"每帧调用：平时 {base / 60:.1f}，做动作时 {during / 60:.1f}；转圈最大转角 {max_yaw:.0f} 度")
    assert abs(base - during) < 1e-6, "做小动作不能多调引擎"
    assert max_yaw > 90, "转个圈时整体要转起来"


if __name__ == "__main__":
    test_clips_smooth_and_visible()
    test_only_uses_parts_model_has()
    test_schedule_calm_only_and_fade()
    test_body_applies_acts_without_extra_engine_calls()
    print("PASS idle acts")
