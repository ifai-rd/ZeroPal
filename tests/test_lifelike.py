"""去掉洋娃娃感（二次元角色放进写实的游戏像洋娃娃，有点恐怖谷）。
检查：头的“注意力”是看一处停住、再很快转向下一处（不是正弦慢摇），转的过程平顺（不咔一下）；
胸口呼吸每帧设、幅度小；人形角色不再整个模型一胀一缩；头每帧都设；转头看人用弹簧（起步不跳）。"""
import math
import pathlib

from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    return L


def attention_track(talking=False, secs=120, fps=95):
    L = new_lua()
    L.execute(r'''
    M = require("uebuddy")
    local seed = 12345
    RAND = function() seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648 end
    ''')
    rows = L.execute(f'''
    local A, out = {{}}, {{}}
    for i = 1, {secs * fps} do
      local a = M.attention(A, {{ t = i / {fps}, talking = {str(talking).lower()}, rand = RAND }})
      out[i] = {{ a.Pitch, a.Yaw, a.Roll, A.bigAt or -1 }}
    end
    return out
    ''')
    return [tuple(rows[i][j] for j in (1, 2, 3, 4)) for i in range(1, secs * fps + 1)]


def test_attention_holds_then_shifts_smoothly():
    tr = attention_track()
    n = len(tr)
    vel = [math.dist(tr[i][:3], tr[i - 1][:3]) for i in range(1, n)]
    still = sum(1 for v in vel if v < 1e-4) / len(vel)
    assert still > 0.6, f"大部分时间应该停在一个注视点上（现在只有 {still:.0%}）"
    # 换注视点的次数：120 秒里约 40 次（每次停 1.5～4 秒，加上看一眼旁边的）
    shifts = sum(1 for i in range(1, len(vel)) if vel[i] > 1e-4 and vel[i - 1] < 1e-4)
    assert 25 <= shifts <= 70, shifts
    yaw = [r[1] for r in tr]
    assert max(abs(y) for y in yaw) <= 16.5 and max(abs(y) for y in yaw) >= 10, "偶尔往旁边看一眼（10～16°）"
    assert max(abs(r[0]) for r in tr) <= 4 and max(abs(r[2]) for r in tr) <= 3.5
    # 转得快但平顺：每帧最多转约 1.5°，相邻两帧的速度差很小（不会咔一下）
    assert max(vel) < 1.6, max(vel)
    jerk = max(abs(vel[i] - vel[i - 1]) for i in range(1, len(vel)))
    assert jerk < 0.3, jerk
    # 大幅转移视线时会记下时间（眨眼用）
    assert len({r[3] for r in tr if r[3] >= 0}) >= 5


def test_attention_shifts_more_often_while_talking():
    def count(tr):
        vel = [math.dist(tr[i][:3], tr[i - 1][:3]) for i in range(1, len(tr))]
        return sum(1 for i in range(1, len(vel)) if vel[i] > 1e-4 and vel[i - 1] < 1e-4)
    assert count(attention_track(True)) > count(attention_track(False)) * 1.3


def test_blink_nudged_by_big_gaze_shift():
    L = new_lua()
    lv = L.execute(r'''
    local M = require("uebuddy")
    local E = { next = 100 }
    local out = {}
    for i = 1, 30 do
      out[i] = M.blinkLevel(E, 10 + i / 95, { attnShiftAt = 10, blinkEvery = 4 })
    end
    return out
    ''')
    assert min(lv[i] for i in range(1, 31)) == 0, "视线大幅移开时顺势眨一下"


def build_buddy():
    L = new_lua()
    L.execute(r'''
U = require("util")
U.log = function() end
SETS = {}
local function obj(name, extra)
  local o = { name = name, IsValid = function() return true end }
  for k, v in pairs(extra or {}) do o[k] = v end
  return o
end
MESH = obj("SK_Velissea", { GetBounds = function() return { BoxExtent = { X = 14, Y = 13, Z = 19 } } end })
LoadAsset = function(p) if p:find("SK_Velissea") then return MESH end end
StaticFindObject = function(p) return obj("cls") end
COMP = obj("pose", {
  SetSkinnedAssetAndUpdate = function() end, SetCollisionEnabled = function() end, SetCastShadow = function() end,
  K2_SetRelativeTransform = function() end, SetBoneScaleByName = function() end,
  GetBoneScaleByName = function() return { X = 1, Y = 1, Z = 1 } end,
  GetMaterial = function() return obj("MI", { GetFullName = function() return "/Game/MI" end }) end,
  GetNumMaterials = function() return 1 end,
  GetBoneIndex = function(self, n) if n == "rotor" or n == "bubble" or n == "wing_l" or n == "wing_r" or n == "tail" or n:match("^ear") or n:match("^hairlock") then return -1 end return 1 end,
  GetBoneRotationByName = function(self, n, sp) return { Pitch = 0, Yaw = 0, Roll = 0 } end,
  SetBoneRotationByName = function(self, n, r, sp) SETS[#SETS + 1] = { n, r } end,
})
BODY = { _addComponent = function() return COMP end }
CFG = { BuddyAsset = "/Game/ZeroPal/Velissea/SK_Velissea.SK_Velissea", BuddyAnimMode = "bones" }
P = require("uebuddy")
BUDDY = P.build(BODY, CFG)
function RUN(n, extra)
  local cnt, chest = {}, {}
  for i = 1, n do
    SETS = {}
    local m = { part = function() return { Pitch = 0, Yaw = 0, Roll = 0 } end, frame = i, t = i / 95,
      dt = 1 / 95, st = { speed = 0 }, talking = false, blend = 0.45, hold = 0 }
    for k, v in pairs(extra or {}) do m[k] = v end
    P.pose(BUDDY, m)
    for _, s in ipairs(SETS) do
      cnt[s[1]] = (cnt[s[1]] or 0) + 1
      if s[1] == "chest" then chest[#chest + 1] = s[2].Pitch end
    end
  end
  return cnt, chest
end
''')
    return L


def test_head_every_frame_and_chest_breathes():
    L = build_buddy()
    L.execute("RUN(200)")   # 先等落停姿势切完
    cnt, chest = L.eval("RUN(950)")
    cnt = dict(cnt.items())
    chest = [chest[i] for i in range(1, len(chest) + 1)]
    assert cnt.get("head") == 950, cnt.get("head")
    assert cnt.get("chest") == 950
    amp = max(chest) - min(chest)
    assert 1.2 < amp < 3.5, amp   # ±1° 左右（再加一点二次谐波）
    # 平顺：相邻两帧胸骨角度差很小
    assert max(abs(chest[i] - chest[i - 1]) for i in range(1, len(chest))) < 0.05
    cnt, chest = L.eval("RUN(95, { breathDeg = 0 })")
    assert dict(cnt.items()).get("chest") is None, "HumanBreathDeg = 0 关掉呼吸"


def test_human_body_does_not_inflate():
    """人形角色不再整个模型一胀一缩（像充气娃娃）"""
    src = (SCRIPTS / "body.lua").read_text(encoding="utf-8")
    assert "cfgM.HDBreath = self.cfg.HumanBodyBreath or 0" in src
    L = new_lua()
    L.execute('Body = require("body")')
    sc = [L.eval(f"Body.hdMotion({t / 10}, 0, nil, {{ HDBreath = 0 }}).Scale3D.X") for t in range(50)]
    assert max(sc) - min(sc) < 1e-9


def test_glance_head_uses_spring():
    src = (SCRIPTS / "follow.lua").read_text(encoding="utf-8")
    assert "self.glanceHead, self.glanceHeadV = x + v * h, v" in src
    assert "* min(1, dt * 4)\n" not in src.split("头慢慢转过去")[1][:600]


def test_head_steady_while_talking_with_gestures():
    """说话时疯狂摇头、有残影。说话时手势姿势一直在切换，切换中头由姿势表隔帧设（不带注意力），
    其余帧带注意力，两个角度来回跳。现在头只由每帧那一处设，一帧一根；相邻帧的转动平顺"""
    L = build_buddy()
    L.execute("RUN(200)")
    L.execute(r'''
    HEADS = {}
    PERFRAME = {}
    local orig = COMP.SetBoneRotationByName
    COMP.SetBoneRotationByName = function(self, n, r, sp)
      if n == "head" then HEADS[#HEADS + 1] = P.rotToQuat(r); PERFRAME[FRAME] = (PERFRAME[FRAME] or 0) + 1 end
      orig(self, n, r, sp)
    end
    for i = 1, 760 do
      FRAME = i
      P.pose(BUDDY, { part = function(role) if role == "head" then return { Pitch = 0, Yaw = 20, Roll = 0 } end return { Pitch = 0, Yaw = 0, Roll = 0 } end,
        frame = 200 + i, t = (200 + i) / 95, dt = 1 / 95, st = { speed = 0 }, talking = true, blend = 0.45, hold = 0,
        talkGesture = true, gestureEvery = 1.2, gestureRest = 0.3 })
    end
    ''')
    per = dict(L.eval("PERFRAME").items())
    assert len(per) == 760 and set(per.values()) == {1}, "头每帧只设一次"
    hs = L.eval("HEADS")
    qs = [hs[i] for i in range(1, len(hs) + 1)]

    def ang(a, b):
        d = abs(a.X * b.X + a.Y * b.Y + a.Z * b.Z + a.W * b.W)
        return 2 * math.degrees(math.acos(min(1, d)))
    steps = [ang(qs[i], qs[i - 1]) for i in range(1, len(qs))]
    assert max(steps) < 2.0, max(steps)
    jerk = max(abs(steps[i] - steps[i - 1]) for i in range(1, len(steps)))
    assert jerk < 1.0, jerk


def test_turn_starts_smoothly():
    """刚开始说话时“噔”一下。开口要朝主角转身，转身速度不能第一帧就跳到最快"""
    src = (SCRIPTS / "follow.lua").read_text(encoding="utf-8")
    assert "self.yawRate = (self.yawRate or 0) + (wantRate - (self.yawRate or 0))" in src
    # 同样的算法：从静止开始转 40°，每帧的转动逐渐加快、不跳，也不转过头
    yaw, rate, dt, want = 0.0, 0.0, 1 / 95, 40.0
    steps = []
    for _ in range(190):
        wr = max(-300, min(300, (want - yaw) * 5.0))
        rate += (wr - rate) * min(1, dt / 0.05)
        y0, yaw = yaw, yaw + rate * dt
        steps.append(yaw - y0)
    assert steps[0] < 0.6, steps[0]   # 原来第一帧就转 2.1°
    assert max(abs(steps[i] - steps[i - 1]) for i in range(1, len(steps))) < 0.6
    assert yaw <= want + 0.5


def test_pose_switch_sets_every_frame():
    """切换姿势（说话手势抬手）时姿势表的骨头每帧都设，不再隔两帧一跳"""
    L = build_buddy()
    L.execute("RUN(200)")
    cnt, _ = L.eval("RUN(60, { talking = true, talkGesture = true, gestureEvery = 1.2, gestureRest = 0.3 })")
    cnt = dict(cnt.items())
    assert cnt.get("forearm.L", 0) >= 40 or cnt.get("forearm.R", 0) >= 40, cnt


def test_human_emote_nods_instead_of_hop():
    """刚开始说话时“噔”一下——每句话带的情绪让她原地蹦 28 厘米。人形角色改成点一下头，不蹦"""
    L = new_lua()
    L.execute('F = require("follow")')
    src = (SCRIPTS / "follow.lua").read_text(encoding="utf-8")
    assert "if input.noFlap then" in src and "self.nodK = k" in src
    body = (SCRIPTS / "body.lua").read_text(encoding="utf-8")
    assert "nod = st and st.nod" in body
    # 点头：头的俯仰按 sin² 走，起止平顺，最大 nodDeg
    L2 = build_buddy()
    L2.execute("RUN(200)")
    L2.execute(r'''
    PITCH = {}
    local orig = COMP.SetBoneRotationByName
    COMP.SetBoneRotationByName = function(self, n, r, sp) if n == "head" then PITCH[#PITCH + 1] = r.Pitch end orig(self, n, r, sp) end
    for i = 1, 43 do
      P.pose(BUDDY, { part = function() return { Pitch = 0, Yaw = 0, Roll = 0 } end, frame = 200 + i, t = 300, dt = 1 / 95,
        st = { speed = 0 }, blend = 0.45, hold = 0, attention = 0, breathDeg = 0, nod = (i - 1) / 42, nodDeg = 5 })
    end
    ''')
    p = L2.eval("PITCH")
    ps = [p[i] for i in range(1, len(p) + 1)]
    assert abs(ps[0] - ps[-1]) < 0.05 and 4 < max(abs(x - ps[0]) for x in ps) < 6, (ps[0], ps[-1])
    assert max(abs(ps[i] - ps[i - 1]) for i in range(1, len(ps))) < 0.5
