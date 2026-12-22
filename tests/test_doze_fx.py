"""yolumo 打瞌睡时鼻子冒泡泡、头顶冒 Zzz。检查：泡泡一呼一吸、惊醒时破掉；三个 Z 一个接一个冒出来；
平时藏着、不调引擎；站够 DozeAfter 秒才打瞌睡；PoseForce 写空能清掉。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_uebuddy_poses import new_lua  # noqa: E402


def test_bubble_breathes_and_pops_and_z_pop_in_order():
    L = new_lua()
    out = L.execute(r'''
    local r = {}
    for i = 0, 100 do
      local u = i / 100
      local b, z = P.dozeLevels(u, u * 7, {})
      r[#r + 1] = { u = u, b = b, z1 = z[1], z2 = z[2], z3 = z[3] }
    end
    return r
    ''')
    rows = [out[i] for i in range(1, len(out) + 1)]
    at = lambda u: min(rows, key=lambda r: abs(r.u - u))  # noqa: E731
    assert at(0).b < 0.01 and at(0).z1 < 0.01, "刚开始什么都没有"
    mid = [r.b for r in rows if 0.4 <= r.u < 0.75]
    print(f"泡泡：中段最小 {min(mid):.2f}、最大 {max(mid):.2f}；惊醒前 {at(0.84).b:.2f}，惊醒后 {at(0.9).b:.2f}")
    assert max(mid) - min(mid) > 0.2, "一呼一吸地鼓"
    assert max(r.b for r in rows) <= 1.3
    assert at(0.9).b == 0 and at(0.9).z3 == 0, "惊醒时泡泡破、Z 消失"
    assert at(0.2).z1 > 0.9 and at(0.2).z2 < 0.01, "Z 一个接一个冒出来"
    assert at(0.35).z2 > 0.9 and at(0.35).z3 < 0.01
    assert at(0.6).z3 > 0.9


def test_hidden_until_doze_and_no_calls_otherwise():
    L = new_lua()
    L.execute(r'''
    SC = {}
    COMP.GetBoneIndex = function(self, n) return 1 end
    COMP.GetBoneScaleByName = function(self, n, sp) return { X = 26.9, Y = 26.9, Z = 26.9 } end
    COMP.SetBoneScaleByName = function(self, n, s, sp) SETS[#SETS + 1] = n; SC[n] = s.X end
    BUDDY = { comp = COMP, doze = P.findDozeFx(COMP) }
    ''')
    assert L.eval("BUDDY.doze ~= nil")
    assert L.eval("SC.bubble") < 0.1 and L.eval("SC.z3") < 0.1, "一生成就藏起来"
    n0 = L.eval("#SETS")
    L.execute("for i = 1, 60 do P.dozeStep(BUDDY, { t = i / 60 }) end")
    assert L.eval("#SETS") == n0, "不打瞌睡时不调引擎"
    L.execute("for i = 1, 300 do P.dozeStep(BUDDY, { t = i / 60, eyesClosed = true, actU = i / 600, st = { yaw = 0, camYaw = 0 } }) end")
    calls = L.eval("#SETS") - n0
    print(f"打瞌睡 300 帧：{calls} 次引擎调用；泡泡 {L.eval('SC.bubble') / 26.9:.2f}")
    assert calls < 300 * 3
    assert L.eval("SC.bubble") > 0.3 * 26.9 and L.eval("SC.z1") > 0.9 * 26.9
    L.execute("P.dozeStep(BUDDY, { t = 6 })")
    assert L.eval("SC.bubble") < 0.1 and L.eval("SC.z1") < 0.1, "醒了就藏起来"
    # 没有这些骨头的模型
    L.execute("COMP.GetBoneIndex = function(self, n) return -1 end")
    assert L.eval("P.findDozeFx(COMP) == nil")


def test_doze_waits_for_long_calm():
    L = new_lua()
    L.execute(r'''
    IA = require("idleacts")
    A = IA.new({ HDActs = { "look", "doze" }, DozeAfter = 40, DozeDur = 7 }, IA.hasFrom({ "head" }), function() return 0.99 end)
    ''')
    assert list(L.eval("A:available()").values()) == ["look"]
    L.execute("for i = 1, 41 * 60 do A.calmT = A.calmT + 1/60 end")
    assert "doze" in list(L.eval("A:available()").values())
    # 站着时偶尔一两帧不算平静、做东张西望时，都接着计时
    L.execute("A.calmT = 0; A.wait = 1000")
    L.execute("for i = 1, 45 * 60 do A:update(1/60, (i % 50) ~= 0) end")
    assert L.eval("A.calmT") > 40
    L.execute("A.calmT = 0; A.wait = 0")
    L.execute("for i = 1, 45 * 60 do A:update(1/60, true) end")
    assert L.eval("A.calmT") > 40, "做小动作时也计时"
    L.execute("for i = 1, 120 do A:update(1/60, false) end")
    assert L.eval("A.calmT") == 0, "真的动起来就清零"
    # 打瞌睡时偶尔一两帧不平静，不会被打断
    L.execute("A.cur = nil; A.uncalm = 0; A:play('doze')")
    L.execute("for i = 1, 180 do A:update(1/60, (i % 40) ~= 0) end")
    assert L.eval("A.cur") == "doze" and L.eval("A.fade") is None, "轻微飘动不打断打瞌睡"
    L.execute("for i = 1, 150 do A:update(1/60, false) end")
    assert L.eval("A.cur") is None, "真的动起来就醒"
    L.execute("A.cur = nil; A:play('doze'); A.t = 3.5")
    assert L.eval("A.calmT") == 0, "睡醒重新计时"
    assert abs(L.eval("A:progress()") - 0.5) < 1e-6, "打瞌睡用 DozeDur 7 秒"


def test_act_cfg_reads_live_and_other_keys():
    L = new_lua()
    L.execute(r'''
    IA = require("idleacts")
    BASE = setmetatable({ HDActMin = 9 }, { __index = { HDActMax = 20 } })
    LIVE = { DozeAfter = 40, DozeDur = 7 }
    C = IA.actCfg(BASE, { "look", "doze" }, LIVE, true)
    ''')
    assert L.eval("C.HDActMin") == 9 and L.eval("C.HDActMax") == 20, "别的键照常读（原来会无限递归）"
    assert L.eval("C.Nothing") is None
    L.execute("LIVE.DozeAfter = 5")
    assert L.eval("C.DozeAfter") == 5, "改了马上生效"
    assert L.eval("IA.actCfg(BASE, {}, LIVE, false).DozeAfter") is None


def test_poseforce_empty_clears(tmp_path=None):
    import tempfile
    from lupa import LuaRuntime
    tmp = pathlib.Path(tmp_path or tempfile.mkdtemp())
    scripts = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"
    L = LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{scripts.as_posix()}/?.lua;]] .. package.path')
    L.execute('''
      U = require("util"); U.valid = function(x) return x ~= nil end; U.ok = function() return true end; U.log = function() end
      LC = require("livecfg"); cfg = { Mode = "follow" }; S = { follow = { setMode = function() end } }
    ''')
    (tmp / "settings.txt").write_text("PoseForce\tdoze\n", encoding="utf-8")
    L.execute(f'LC.poll(S, cfg, [[{tmp.as_posix()}]], 10)')
    assert L.eval("cfg.PoseForce") == "doze"
    (tmp / "settings.txt").write_text("PoseForce\t\nMode\t\n", encoding="utf-8")
    L.execute(f'LC.poll(S, cfg, [[{tmp.as_posix()}]], 20)')
    assert L.eval("cfg.PoseForce") is None, "写空值清掉"
    assert L.eval("cfg.Mode") == "follow", "别的键写空还是不动"


if __name__ == "__main__":
    test_bubble_breathes_and_pops_and_z_pop_in_order()
    test_hidden_until_doze_and_no_calls_otherwise()
    test_doze_waits_for_long_calm()
    test_act_cfg_reads_live_and_other_keys()
    test_poseforce_empty_clears()
    print("ok")
