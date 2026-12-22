"""两条双马尾像巨大的触手。原来每节比上一节慢 0.9 弧度，整条扭成 S 形；默认改成 0.15，整条一起荡、发梢慢一点。"""
import math
import pathlib
from lupa import lua54

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def corr(lag):
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute('M = require("uebuddy")')
    H = "nil" if lag is None else f"{{ lift = 0, waveLag = {lag} }}"
    a = [L.eval(f"M.flowQuat({{ kind = 'tail', k = 0, side = 1 }}, {t / 20}, 1, nil, {H}).X") for t in range(400)]
    b = [L.eval(f"M.flowQuat({{ kind = 'tail', k = 4, side = 1 }}, {t / 20}, 1, nil, {H}).X") for t in range(400)]
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** 0.5
    return num / den


def test_tail_swings_as_one_by_default():
    assert corr(None) > 0.8, "默认：发根和发梢基本同向荡"
    assert corr(0.9) < 0, "旧的 0.9：发根和发梢反着摆，就是 S 形"


def test_fast_flight_wind_only_blows_backward():
    """实机：快飞时两条马尾被甩到头两侧、几乎水平。风只留绕左右轴往后扬的部分，在快飞姿势上最多再扬约 15°"""
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute(r'''
    M = require("uebuddy")
    local COMP = {}
    function COMP:IsValid() return true end
    function COMP:GetBoneIndex(n) if n:match("^hairlock") then return -1 end return 1 end   -- v3.7：没有分束骨头
    function COMP:GetBoneRotationByName(n, sp) return { Pitch = 0, Yaw = 0, Roll = 0 } end
    P = M.loadPoses(COMP, "/Game/Buddies/SK_Velissea.SK_Velissea")
    ''')
    n = 0
    for b in ("twintail1.L", "twintail3.L", "twintail5.R"):
        w = L.eval(f'P.wind["{b}"]')
        if w is None:
            continue
        n += 1
        assert w.X == 0 and w.Z == 0
        assert 0.35 * 2 * math.degrees(math.acos(min(1, abs(w.W)))) < 20, "默认最多再扬约 15°"
    assert n >= 2
    src = (SCRIPTS / "uebuddy.lua").read_text(encoding="utf-8")
    assert "M.sclamp(H.lift * (m.hairWindMul or 1.8), -0.2 * mx, mx" in src and "m.hairWindMax or 0.35" in src


def test_flow_debug_logs_both_tails():
    """悬停时右马尾一阵一阵外翘，排查日志要两边都记，并带上姿势、速度、风"""
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute(r'''
    M = require("uebuddy")
    local U = require("util")
    LOGS = {}
    U.log = function(s) LOGS[#LOGS + 1] = s end
    local COMP = {}
    function COMP:IsValid() return true end
    function COMP:GetBoneIndex(n) if n:match("^hairlock") then return -1 end return 1 end   -- v3.7：没有分束骨头
    function COMP:GetBoneRotationByName(n, sp) return { Pitch = 0, Yaw = 0, Roll = 0 } end
    P = M.loadPoses(COMP, "/Game/Buddies/SK_Velissea.SK_Velissea")
    for i = 1, 30 do M.flowDebug({ comp = COMP }, P, { t = i / 60, frame = i, st = { speed = 3 } }, {}) end
    ''')
    logs = list(L.eval("LOGS").values())
    assert 3 <= len(logs) <= 6
    assert "L 朝向" in logs[0] and "R 朝向" in logs[0] and "风" in logs[0] and "速度" in logs[0]


def test_idle_sway_mostly_front_back_not_sideways():
    """实机：悬停时她的右马尾每隔几秒往外翘。绕朝前的轴（X，往左右甩）只留小幅度，前后（绕 Y）为主"""
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute('M = require("uebuddy")')
    sx = max(abs(L.eval(f"M.flowQuat({{ kind = 'tail', k = 5, side = -1 }}, {t / 20}, 1, nil, {{ lift = 0 }}).X")) for t in range(400))
    sy = max(abs(L.eval(f"M.flowQuat({{ kind = 'tail', k = 5, side = -1 }}, {t / 20}, 1, nil, {{ lift = 0 }}).Y")) for t in range(400))
    assert 2 * math.degrees(math.asin(sx)) < 8, "发梢往左右甩不超过 8°（两边马尾已拉平，不会一边甩出去）"
    assert sy > sx


def test_rig_levels_hanging_tails():
    """实机：悬停、站着时右马尾比左马尾往外多翘十几度（头歪了，马尾跟着歪）。绑骨时垂着的动作每帧把两边拉平"""
    rig = (SCRIPTS.parents[4] / "tools/ue_buddy/rig_humanoid.py").read_text(encoding="utf-8")
    assert "def sym_tails(rig)" in rig
    rec = rig[rig.index("def record_actions"):]
    rec = rec[:rec.index("\ndef ", 10)]
    assert "if name in SYM_TAIL_ACTS:" in rec and "sym_tails(rig)" in rec
    acts = rig[rig.index("SYM_TAIL_ACTS = {"):].split("}", 1)[0]
    for a in ("standfloat", "float", "talka"):
        assert f'"{a}"' in acts
    assert '"wave"' not in acts   # 举手时马尾故意让开，不拉平
