"""人形角色的关键姿势（奥瑞莉）：游戏放打包动作必崩，改成 Lua 按状态在几个关键姿势之间平滑切换。
检查：能读到 pose_aurelia.lua、按状态选对姿势、只在切换时多调引擎、切换完平时调用不变多、四元数插值两头对。"""
import math
import pathlib

from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute(r'''
U = require("util")
U.log = function() end
SETS = {}
local function obj(name, extra)
  local o = { name = name, IsValid = function() return true end }
  for k, v in pairs(extra or {}) do o[k] = v end
  return o
end
MESH = obj("SK_Aurelia", { GetBounds = function() return { BoxExtent = { X = 14, Y = 13, Z = 19 } } end })
LoadAsset = function(p) if p:find("SK_Aurelia") then return MESH end end
StaticFindObject = function(p) return obj("cls") end
COMP = obj("pose", {
  SetSkinnedAssetAndUpdate = function() end, SetCollisionEnabled = function() end, SetCastShadow = function() end,
  K2_SetRelativeTransform = function() end,
  GetMaterial = function() return obj("MI_Aurelia", { GetFullName = function() return "/Game/ZeroPal/Aurelia/MI_Aurelia" end }) end,
  GetNumMaterials = function() return 1 end,
  GetBoneIndex = function(self, n) if n == "rotor" or n == "bubble" or n:match("^hairlock") then return -1 end return 1 end,   -- 奥瑞莉没有螺旋桨、鼻涕泡、分束骨头
  GetBoneRotationByName = function(self, n, sp) return { Pitch = 0, Yaw = 0, Roll = 0 } end,
  SetBoneRotationByName = function(self, n, r, sp) SETS[#SETS + 1] = n end,
})
BODY = { _addComponent = function() return COMP end }
CFG = { BuddyAsset = "/Game/ZeroPal/Aurelia/SK_Aurelia.SK_Aurelia", BuddyAnimMode = "bones" }
P = require("uebuddy")
function RUN(buddy, n, st, talking, act, f0)
  local before = #SETS
  for i = 1, n do
    P.pose(buddy, { part = function() return { Pitch = 0, Yaw = 0, Roll = 0 } end, frame = (f0 or 0) + i,
      dt = 1 / 60, st = st, talking = talking, act = act, blend = 0.45, hold = HOLD or 0, talkPose = TP, actPoses = AP })
  end
  return #SETS - before
end
''')
    return L


def test_pose_table_loads_and_picks():
    L = new_lua()
    buddy, note = L.eval("P.build(BODY, CFG)")
    print("虚幻模型：", note)
    assert "关键姿势" in note and "hover" in note and "wave" in note
    Pz = buddy.poses
    assert Pz is not None
    pick = lambda st, talking=False, act=None, opts=None: L.globals().P.posePick(Pz, L.eval(st), talking, act, None, L.eval(opts or "{}"))  # noqa: E731
    # 停着就是一个待机漂浮姿势（直立、手垂着），说话不抬手，抬手的小动作默认不摆
    assert pick("{ speed = 0 }") == "stand"
    assert pick("{ speed = 600 }") == "flyfast"
    Pz.flying = False
    assert pick("{ speed = 120 }") == "stand", "慢慢飘（没过 HumanFlyEnter）不换飞行姿势"
    assert pick("{ speed = 200 }") is None, "正常跟飞就是静止姿势（飞行姿势）"
    assert pick("{ speed = 130 }") is None, "进了飞行姿势，降到 HumanFlyExit 以下才回漂浮"
    assert pick("{ speed = 0 }", True) == "stand", "说话时保持漂浮"
    assert pick("{ speed = 200 }", True) is None, "跟着飞时说话也不抬手"
    assert pick("{ speed = 50 }") == "stand"
    assert pick("{ perch = 1 }", True) == "stand"
    assert pick("{ walk = 1, speed = 50 }") == "stand"
    assert pick("{ speed = 0 }", False, "wave") == "stand", "挥手不抬手"
    # 打开开关时还能用原来的说话、小动作姿势
    on = "{ talkPose = true, actPoses = true }"
    assert pick("{ speed = 200 }", True, None, on) == "talk"
    assert pick("{ speed = 600 }", True, None, on) == "flyfast"
    assert pick("{ speed = 0 }", False, "wave", on) == "wave"
    assert pick("{ speed = 0 }", False, "spin", on) == "stand", "姿势表里没有的小动作照旧"
    # 角色走几步停下，她自己还在飘、被推开，速度一直在飞行线上面，于是一直翘着脚。
    # 角色站定 0.6 秒以上、她也不是在追（lag 小），就一定落停、也不再起飞
    Pz.flying = False
    assert pick("{ speed = 300, still = 0.1, lag = 30 }") is None, "角色刚停：照常飞"
    assert pick("{ speed = 300, still = 1.0, lag = 30 }") == "stand", "角色站定了：她自己再快也落停"
    assert not Pz.flying
    for sp in (130, 200, 400, 700):
        assert pick("{ speed = %d, still = 3, lag = 60 }" % sp) == "stand", sp
    assert pick("{ speed = 400, still = 3, lag = 300 }") is None, "离得远、正在追：照常飞"
    Pz.flying = False
    assert pick("{ speed = 200, still = 0 }") is None, "角色在走：照常飞"
    force = lambda f: L.globals().P.posePick(Pz, L.eval("{ speed = 0 }"), False, None, f)  # noqa: E731
    assert force("wave") == "wave" and force("rest") is None and force("") == "stand"


def test_engine_calls_only_while_switching():
    L = new_lua()
    L.execute("BUDDY = P.build(BODY, CFG)")
    # 飘荡骨头（双马尾、裙摆）切换时不另外设，由飘荡轮流设；只数切换时真正要设的
    nb = int(L.eval("(function() local n = 0; for _, b in ipairs(BUDDY.poses.bones) do if not BUDDY.poses.flowOf[b] then n = n + 1 end end; return n end)()"))
    nroles = int(L.eval("#BUDDY.roles"))
    assert 6 <= nb <= 20, nb
    # 跟飞（静止姿势）：一开始就是它，不用切换，每帧只有原来的骨头轮流摆
    # 马尾（第 1、3、5 节）每帧都设，不再轮流（轮流会卡）；裙摆、刘海按“偏了多少”设，平时每帧约 4～6 根
    nevery = int(L.eval("#P.flowLists(BUDDY.poses)")) + 6
    steady = L.eval("RUN(BUDDY, 60, { speed = 200 }, false, nil, 0)")
    assert steady <= 60 * (nroles // 2 + 1 + nevery), steady
    # 停下来悬停：0.45 秒内切过去，隔一帧设一遍姿势表的骨头
    switch = L.eval("RUN(BUDDY, 30, { speed = 0 }, false, nil, 60)")
    # 落停用 PoseFlyBlend（默认 1.4 秒）慢慢过去，再跑完
    switch = switch + L.eval("RUN(BUDDY, 90, { speed = 0 }, false, nil, 90)")
    assert switch > steady / 2, (switch, steady)
    assert L.eval("BUDDY.poses.t") == 1 and L.eval("BUDDY.poses.to") == "stand"
    assert L.eval("BUDDY.poses.legFirst") is True and L.eval("BUDDY.poses.blendNow") >= 1.4, "落停：腿先垂、慢慢过去"
    # 切完以后又回到平时的调用量
    after = L.eval("RUN(BUDDY, 60, { speed = 0 }, false, nil, 180)")
    assert after <= 60 * (nroles // 2 + 1 + nevery), after
    per_frame_switch = switch / 120
    # 切换中姿势表的骨头每帧全设（隔帧轮流会一跳一跳），只在切换的零点几秒里
    assert per_frame_switch <= nroles // 2 + 1 + nevery + nb + 1, per_frame_switch
    print(f"平时每帧 {after / 60:.1f} 次，切换时每帧 {per_frame_switch:.1f} 次（{nb} 根骨头隔帧设）")


def test_slerp_ends():
    L = new_lua()
    q = L.eval("P.slerp(P.ID, { X = 0, Y = math.sin(0.5), Z = 0, W = math.cos(0.5) }, 1)")
    assert abs(q.Y - math.sin(0.5)) < 1e-6 and abs(q.W - math.cos(0.5)) < 1e-6
    q0 = L.eval("P.slerp(P.ID, { X = 0, Y = math.sin(0.5), Z = 0, W = math.cos(0.5) }, 0)")
    assert abs(q0.W - 1) < 1e-6
    # 反号的四元数是同一个朝向，插值要走近路
    qh = L.eval("P.slerp({ X = 0, Y = 0, Z = 0, W = 1 }, { X = 0, Y = 0, Z = 0, W = -1 }, 0.5)")
    assert abs(abs(qh.W) - 1) < 1e-6


def test_arm_sway_damped_in_pose():
    """摆着姿势时手的轻摆收小（手举起来时轻摆会让两只手往里收、一高一低）。"""
    L = new_lua()
    L.execute("PZ = { to = 'stretch' }; D = { Pitch = 10, Yaw = 0, Roll = -5 }")
    a = L.eval("P.poseSway(PZ, 'arm_l', D)")
    assert abs(a.Pitch - 10 * float(L.eval("P.POSE_ARM_SWAY"))) < 1e-9
    assert L.eval("P.poseSway(PZ, 'head', D)").Pitch == 10, "头不收"
    assert L.eval("P.poseSway({ to = false }, 'arm_l', D)").Pitch == 10, "不摆姿势时照旧"


def test_pose_hold_no_flapping():
    """飘着时自己的速度在 60 上下来回，姿势不能跟着来回切（实机：双马尾一甩一甩）。"""
    L = new_lua()
    L.execute("BUDDY = P.build(BODY, CFG); HOLD = 0.6; AP = true")
    L.execute("RUN(BUDDY, 60, { speed = 0 }, false, nil, 0)")
    assert L.eval("BUDDY.poses.to") == "stand"
    for k in range(10):   # 0.25 秒快、0.25 秒慢，来回 10 次
        L.execute(f"RUN(BUDDY, 15, {{ speed = 90 }}, false, nil, {60 + k * 30})")
        L.execute(f"RUN(BUDDY, 15, {{ speed = 0 }}, false, nil, {75 + k * 30})")
        assert L.eval("BUDDY.poses.to") == "stand", k
    L.execute("RUN(BUDDY, 60, { speed = 200 }, false, nil, 500)")
    assert L.eval("BUDDY.poses.to") is False, "真的飞起来了就换"
    L.execute("RUN(BUDDY, 2, { speed = 200 }, false, 'wave', 600)")
    assert L.eval("BUDDY.poses.to") == "wave", "小动作马上换"


def test_talk_pose_does_not_pop_in_and_out():
    """手抬起来嗖一下又收回去。边说话边飞、速度在快飞线上下，说话姿势不能一进一出。"""
    L = new_lua()
    L.execute("BUDDY = P.build(BODY, CFG); HOLD = 0.6; TP = true")
    L.execute("RUN(BUDDY, 60, { speed = 200 }, true, nil, 0)")
    assert L.eval("BUDDY.poses.to") == "talk"
    changes, last = 0, "talk"
    for k in range(8):   # 0.7 秒快飞、0.4 秒慢，来回
        for sp, n, f0 in ((500, 42, 60 + k * 66), (200, 24, 102 + k * 66)):
            L.execute(f"RUN(BUDDY, {n}, {{ speed = {sp} }}, true, nil, {f0})")
            cur = L.eval("BUDDY.poses.to")
            if cur != last:
                changes, last = changes + 1, cur
    assert changes == 0, ("说话姿势一进一出", changes)
    L.execute("RUN(BUDDY, 20, { speed = 0 }, false, nil, 800)")
    assert L.eval("BUDDY.poses.to") == "talk", "话说完了也不马上收手"
    L.execute("RUN(BUDDY, 120, { speed = 0 }, false, nil, 820)")
    assert L.eval("BUDDY.poses.to") == "stand"


def test_flow_hair_and_skirt():
    """头发、裙摆一直小幅度飘：每根角度小、发梢比发根摆得大、各片相位错开。
    马尾第 1、3、5 节每帧都设（轮流设会卡），其余每帧轮流设两根。"""
    import math
    L = new_lua()
    L.execute("BUDDY = P.build(BODY, CFG)")
    assert int(L.eval("#BUDDY.poses.flow")) == 18   # 双马尾 5 节 × 2 + 裙摆 8 片
    ang = lambda f, t: 2 * math.degrees(math.acos(min(1, abs(L.eval(f"P.flowQuat(BUDDY.poses.flow[{f}], {t}).W")))))  # noqa: E731
    mx = {f: max(ang(f, t / 10) for t in range(60)) for f in range(1, 19)}
    assert all(0.5 < a < 15 for a in mx.values()), mx
    assert mx[5] > mx[1], "发梢比发根摆得大"
    assert mx[9] > mx[5], "第 5 节（发梢）比第 3 节摆得大"
    assert abs(ang(11, 1.0) - ang(12, 1.0)) > 0.1, "裙摆每片相位不同"
    n = L.eval("P.flowStep(BUDDY, BUDDY.poses, { t = 1, flowPerFrame = 2 }, {})")
    assert n == 6 + 2


def test_tails_do_not_jitter_while_switching():
    """双马尾疯狂抖动。切换姿势时姿势表和飘荡两边轮流设同一根发束，角度要接得上，不能来回跳。"""
    L = new_lua()
    L.execute(r'''
    BUDDY = P.build(BODY, CFG)
    ROT = {}
    COMP.SetBoneRotationByName = function(self, n, r, sp)
      SETS[#SETS + 1] = n
      if n == "twintail3.L" then ROT[#ROT + 1] = { r = P.rotToQuat(r), f = FR } end
    end
    function RUN2(n, st, f0, t0)
      for i = 1, n do
        FR = f0 + i
        P.pose(BUDDY, { part = function() return { Pitch = 0, Yaw = 0, Roll = 0 } end, frame = FR,
          dt = 1 / 60, t = t0 + i / 60, st = st, talking = false, blend = 0.9, hold = 0, flowPerFrame = 2 })
      end
    end
    RUN2(120, { speed = 200 }, 0, 0)
    for k = 1, 4 do RUN2(90, { speed = 0 }, k * 180, k * 3); RUN2(90, { speed = 400 }, k * 180 + 90, k * 3 + 1.5) end
    ''')
    rots = L.eval("ROT")
    worst = 0
    prev = None
    for i in range(1, len(rots) + 1):
        e = rots[i]
        q = e.r
        if prev is not None:
            d = abs(q.X * prev.X + q.Y * prev.Y + q.Z * prev.Z + q.W * prev.W)
            gap = max(1, e.f - pf)
            worst = max(worst, 2 * math.degrees(math.acos(min(1, d))) / gap)
        prev, pf = q, e.f
    assert len(rots) > 50
    # 起发梢每帧都设，量到的是每帧真实转速（切姿势那零点几秒最快），不再被“隔几帧设一次”平均掉
    assert worst < 5, ("发梢相邻两次设的角度差太大（会抖）", worst)
    print(f"发梢每帧最多变 {worst:.1f} 度")


def test_material_scalars_at_spawn():
    """实测：BuddyMatScalars 在生成模型时给材质设标量参数（下划线当空格）。"""
    L = new_lua()
    L.execute(r'''
    SETP = {}
    local mid = { IsValid = function() return true end,
      SetScalarParameterValue = function(self, n, v) SETP[n] = v end,
      K2_GetScalarParameterValue = function(self, n) return SETP[n] end }
    COMP.CreateDynamicMaterialInstance = function() return mid end
    local c = setmetatable({ BuddyMatScalars = "Roughness_Min=0.7; Wetness Specular=0", BuddyMatFade = 1 }, { __index = CFG })
    BUDDY = P.build(BODY, c)
    ''')
    assert L.eval('SETP["Roughness Min"]') == 0.7
    assert L.eval('SETP["Wetness Specular"]') == 0
    assert L.eval('SETP["Fade"]') == 1


def test_talking_flag_from_follow():
    """说话时头部挤压一跳一跳，跟随状态里要有整句话期间都为真的 talking。"""
    src = (SCRIPTS / "follow.lua").read_text(encoding="utf-8")
    assert "talking = input.talking" in src
    body = (SCRIPTS / "body.lua").read_text(encoding="utf-8")
    assert "st.talking" in body


if __name__ == "__main__":
    test_arm_sway_damped_in_pose()
    test_pose_hold_no_flapping()
    test_flow_hair_and_skirt()
    test_talking_flag_from_follow()
    test_pose_table_loads_and_picks()
    test_engine_calls_only_while_switching()
    test_tails_do_not_jitter_while_switching()
    test_talk_pose_does_not_pop_in_and_out()
    test_material_scalars_at_spawn()
    test_slerp_ends()
    print("ok")
