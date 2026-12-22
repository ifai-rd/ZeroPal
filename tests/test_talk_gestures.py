"""说话手势（说话时两只手一直支棱着，胳膊不打弯，像个呆子；要像正常人说话先伸个手）。
检查：停着说话时在几个手势间轮流换、先伸手；飞着说话不比划；不说话回到待机；换手势时不动的骨头不设（省引擎调用）。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_uebuddy_poses import new_lua  # noqa: E402


def _with_gestures(L):
    L.execute(r'''
    BUDDY = P.build(BODY, CFG)
    local poses = BUDDY.poses.lib.poses
    local function copy(t) local o = {} for k, v in pairs(t) do o[k] = { v[1], v[2], v[3], v[4] } end return o end
    -- 用 stand 拼出三个手势：只有手臂不一样
    for i, g in ipairs({ "talka", "talkb", "talkc", "talkd", "talke" }) do
      local p = copy(poses.stand)
      p["forearm.L"] = { 0, 0.05 * i, 0, math.sqrt(1 - 0.0025 * i * i) }
      p["forearm.R"] = { 0, -0.05 * i, 0, math.sqrt(1 - 0.0025 * i * i) }
      poses[g] = p
    end
    ''')


def test_gestures_a_few_then_rest():
    """抬起来做几个动作就行，不要一直举着；每次都一样很机械。
    做一个放下歇一会儿，一句话最多 3 个；先伸一只手；不连着重复；每句话挑的、快慢不一样。"""
    L = new_lua()
    _with_gestures(L)
    L.execute("math.randomseed(7)")
    plans = []
    for k in range(6):
        seq, up = [], 0
        for i in range(int(60 * 15)):
            g = L.eval("P.gestureStep(BUDDY.poses, { talkGesture = true, talking = true, dt = 1 / 60 })")
            up += 1 if g else 0
            if not seq or seq[-1] != g:
                seq.append(g)
        L.eval("P.gestureStep(BUDDY.poses, { talkGesture = true, talking = false, dt = 1 / 60 })")
        names = [g for g in seq if g]
        assert seq[0] in ("talka", "talkc"), ("开口先伸一只手", seq)
        assert len(names) == 3 and seq[1] is None and seq[-1] is None, seq
        assert all(a != b for a, b in zip(names, names[1:])), ("不连着重复", seq)
        assert up / (60 * 15) < 0.4, "说话时大部分时间手是放下的"
        plans.append((tuple(names), up))
    assert len(set(plans)) > 2, ("每句话都一样，太机械", plans)
    assert L.eval("P.gestureStep(BUDDY.poses, { talkGesture = false, talking = true, dt = 1 / 60 })") is None


def test_pick_gesture_only_when_stopped():
    L = new_lua()
    _with_gestures(L)
    pick = lambda st, talking, g: L.globals().P.posePick(L.eval("BUDDY.poses"), L.eval(st), talking, None, None, L.eval(f'{{ gesture = "{g}" }}'))  # noqa: E731
    assert pick("{ speed = 0 }", True, "talkb") == "talkb"
    assert pick("{ speed = 0 }", False, "talkb") == "stand", "不说话就待机"
    L.execute("BUDDY.poses.flying = false")
    assert pick("{ speed = 600 }", True, "talka") == "flyfast", "飞着说话不比划"


def _switch_names(skip):
    L = new_lua()
    _with_gestures(L)
    L.execute(r'''
    NAMES = {}
    COMP.SetBoneRotationByName = function(self, n, r, sp) SETS[#SETS + 1] = n; NAMES[n] = (NAMES[n] or 0) + 1 end
    function RUNG(n, talking, f0)
      for i = 1, n do
        P.pose(BUDDY, { part = function() return { Pitch = 0, Yaw = 0, Roll = 0 } end, frame = f0 + i, dt = 1 / 60,
          st = { speed = 0 }, talking = talking, blend = 0.45, hold = 0, talkGesture = true, gestureEvery = 1.6, flowPerFrame = 2,
          skipSame = SKIP })
      end
    end
    RUNG(120, false, 0)          -- 先站稳
    RUNG(60, true, 120)          -- 开口：stand → talka
    NAMES = {}
    BUDDY.poses.gPlan = { { g = "talka", t0 = 0, t1 = 2 }, { g = "talkb", t0 = 2, t1 = 9 } }   -- 定死顺序好检查
    RUNG(160, true, 180)         -- talka → talkb
    '''.replace("SKIP", "true" if skip else "nil"))
    assert L.eval("BUDDY.poses.to") == "talkb"
    return L, dict(L.eval("NAMES").items())


def test_gesture_switch_sets_all_bones_by_default():
    # 实机：跳过“没变”的骨头后，说完话切回站姿有一只胳膊停在比划的角度（父骨头动了，子骨头跟着歪）。默认全设
    L, names = _switch_names(skip=False)
    bones = [b for b in L.eval("BUDDY.poses.bones").values() if not b.startswith(("twintail", "skirt"))]
    missed = [b for b in bones if names.get(b, 0) == 0]
    assert not missed, ("切换姿势时有骨头没设", missed)


def test_skip_same_only_when_turned_on():
    L, names = _switch_names(skip=True)
    assert names.get("forearm.L", 0) > 0 and names.get("forearm.R", 0) > 0, names
    roles = set(dict(L.eval("BUDDY.bones or {}").items()))
    unmoved = [n for n in names if n not in roles and not n.startswith(("forearm", "twintail", "skirt", "bang")) and n != "chest"]   # 胸骨每帧呼吸
    assert not unmoved, ("打开 PoseSkipSame 时不动的骨头也设了", unmoved)


def test_rig_and_pose_table_have_gestures_and_fingers():
    root = pathlib.Path(__file__).resolve().parents[1]
    rig = (root / "tools/ue_buddy/rig_humanoid.py").read_text(encoding="utf-8")
    assert '"talka": ("talka", 0.0)' in rig and '"fingers": "hand"' in rig
    assert '"finger": ["hand.{s}", "fingers.{s}"]' in rig, "手指权重分到指骨上"
    pose = (root / "game-mod/ue4ss/Mods/SpiritPal/Scripts/pose_velissea.lua").read_text(encoding="utf-8")
    for g in ("talka", "talkb", "talkc", "talkd", "talke"):
        assert f"        {g} = {{" in pose, g
    assert '"fingers.L"' not in pose, "手指在每个姿势里都一样收拢，不进姿势表（不多调引擎）"


def test_pose_debug_logs_readback():
    L = new_lua()
    _with_gestures(L)
    L.execute(r'''
    LOGS = {}
    local U = require("util")
    local old = U.log
    U.log = function(s) LOGS[#LOGS + 1] = s end
    for i = 1, 300 do
      P.pose(BUDDY, { part = function() return { Pitch = 0, Yaw = 0, Roll = 0 } end, frame = i, dt = 1 / 60,
        st = { speed = 0 }, talking = false, blend = 0.45, hold = 0, flowPerFrame = 2, poseDebug = true })
    end
    U.log = old
    ''')
    logs = [s for s in L.eval("LOGS").values() if "姿势排查" in s]
    assert len(logs) >= 2, logs
    assert "forearm.R 差" in logs[0] and "第1帧" in logs[0] and "第60帧" in logs[1]
