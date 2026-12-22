"""人形角色眨眼（不会眨眼，有点愣）：眼珠骨头缩小 = 闭眼，只在睁闭变化时调引擎；打瞌睡一直闭着；没有眼睛骨头就不眨。"""
import pathlib

from lupa import lua54

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def new_lua():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute(r'''
U = require("util")
U.log = function() end
P = require("uebuddy")
CALLS = {}
function COMP(names)
  return { IsValid = function() return true end,
    GetBoneIndex = function(self, n) return names[n] or -1 end,
    GetBoneScaleByName = function(self, n, space) return { X = 2, Y = 2, Z = 2 } end,
    SetBoneScaleByName = function(self, n, sc, space) CALLS[#CALLS + 1] = n .. "=" .. sc.X .. "," .. sc.Y .. "," .. sc.Z end }
end
function RUN(buddy, secs, m)
  local n0 = #CALLS
  for i = 1, math.floor(secs * 60) do
    m.t = (m.t or 0) + 1 / 60
    P.blinkStep(buddy, m)
  end
  return #CALLS - n0
end
''')
    return L


def test_blinks_a_few_times():
    L = new_lua()
    L.execute('math.randomseed(3); C = COMP({ eye_L = 40, eye_R = 41 }); BUDDY = { comp = C, eyes = P.findEyes(C) }')
    assert L.eval("#BUDDY.eyes.names") == 2
    n = L.eval("RUN(BUDDY, 60, { blinkEvery = 4, blinkTime = 0.16 })")
    blinks = n / 8   # 每次 4 步（半闭、闭、半闭、睁），两只眼
    assert 8 <= blinks <= 30, blinks
    assert L.eval("BUDDY.eyes.level") in (0, 0.5, 1)
    seq = [L.eval(f"CALLS[{i}]") for i in (1, 3, 5, 7)]
    assert seq == ["eye_L=2,1.0,2", "eye_L=2,0.2,2", "eye_L=2,1.0,2", "eye_L=2,2,2"], seq
    print(f"60 秒眨了 {blinks:.0f} 次")


def test_talking_blinks_more():
    L = new_lua()
    L.execute('math.randomseed(5); C = COMP({ eye_L = 1, eye_R = 2 }); A = { comp = C, eyes = P.findEyes(C) }; B = { comp = C, eyes = P.findEyes(C) }')
    quiet = L.eval("RUN(A, 120, { blinkEvery = 4 })")
    talk = L.eval("RUN(B, 120, { blinkEvery = 4, talking = true })")
    assert talk > quiet * 1.3, (quiet, talk)


def test_flickering_talk_flag_does_not_spam():
    """实测：说话标记约 1.4 秒一跳，原来每跳一次都眨，75 秒眨了 68 次。"""
    L = new_lua()
    L.execute('math.randomseed(7); C = COMP({ eye_L = 1, eye_R = 2 }); A = { comp = C, eyes = P.findEyes(C) }')
    n = L.eval(r'''(function()
      local n0, m = #CALLS, { blinkEvery = 4 }
      for i = 1, 75 * 60 do
        m.t = i / 60
        m.talking = (m.t % 1.43) < 0.1
        P.blinkStep(A, m)
      end
      return #CALLS - n0 end)()''')
    assert n / 8 < 30, n / 8


def test_no_triple_blink():
    L = new_lua()
    L.execute('math.randomseed(11); C = COMP({ eye_L = 1, eye_R = 2 }); A = { comp = C, eyes = P.findEyes(C) }')
    gaps = L.eval(r'''(function()
      local m, last, short, run, worst = { blinkEvery = 4 }, nil, 0, 0, 0
      for i = 1, 600 * 60 do
        m.t = i / 60
        local before = A.eyes.level
        P.blinkStep(A, m)
        if before == 1 and A.eyes.level < 1 then
          if last and m.t - last < 1 then run = run + 1 else run = 0 end
          if run > worst then worst = run end
          last = m.t
        end
      end
      return worst end)()''')
    assert gaps <= 1, gaps


def test_doze_keeps_closed_and_off_switch():
    L = new_lua()
    L.execute('C = COMP({ ["eye.L"] = 1, ["eye.R"] = 2 }); BUDDY = { comp = C, eyes = P.findEyes(C) }')
    n = L.eval("RUN(BUDDY, 10, { eyesClosed = true })")
    assert n == 2 and L.eval("BUDDY.eyes.level") == 0, n
    assert L.eval("RUN(BUDDY, 10, { blink = 0 })") == 0, "关掉就不动"
    L.execute('C2 = COMP({}); BUDDY2 = { comp = C2, eyes = P.findEyes(C2) }')
    assert L.eval("BUDDY2.eyes") is None


if __name__ == "__main__":
    test_blinks_a_few_times()
    test_doze_keeps_closed_and_off_switch()
    test_talking_blinks_more()
    test_flickering_talk_flag_does_not_spam()
    test_no_triple_blink()
    print("ok")
