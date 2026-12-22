"""
1. 过 CG 一个字都不说：进过场时正在说的掐掉、排着的丢掉；开场白、退出小结、“现在说一句”在过场里也不说；只有玩家刚问了才回答。
   有的 CG 不开电影模式：视角和移动都被锁 1.5 秒以上也算过场（input_locked）。
2. 打架 / 打 Boss 要藏起来时不是“啪”一下消失：先飞走（往上、往旁边、缩小）再隐身，打完飞回来。
"""
import json, pathlib, re, shutil, sys, tempfile, threading, time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))


# ---------------------------------------------------------------- 陪伴程序：说话总闸
class FakePlayer:
    def __init__(self):
        self.played, self.playing, self._stop = [], False, threading.Event()

    def play(self, audio, rate):
        self.played.append(len(audio))
        self.playing = True
        self._stop.clear()
        end = time.time() + 2
        while time.time() < end and not self._stop.is_set():
            time.sleep(0.02)
        self.playing = False
        return not self._stop.is_set()

    def stop(self):
        self._stop.set()


class FakeTTS:
    def synth(self, text):
        import numpy as np
        return np.zeros(24000 * 2, dtype="float32"), 24000


class FakeLink:
    def __init__(self):
        self.said, self.s, self.conn = [], {"inGame": True}, True

    def say(self, text, dur): self.said.append(text)
    def talking(self, *a): pass
    def emote(self, *a): pass
    def clear(self): pass
    def state(self): return self.s
    def connected(self): return self.conn


def test_speaker_hush():
    from spiritpal.speaker import Speaker
    link, player = FakeLink(), FakePlayer()
    sp = Speaker(FakeTTS(), player, link)
    hush = {"on": True}
    sp.hush = lambda: hush["on"]
    sp.say("过场里不该说的话")
    time.sleep(0.6)
    assert not link.said and not player.played, (link.said, player.played)
    # 说着说着进了过场：0.25 秒内掐掉
    hush["on"] = False
    sp.say("正常说一句很长的话")
    t0 = time.time()
    while not player.playing and time.time() - t0 < 2:
        time.sleep(0.02)
    assert player.playing
    hush["on"] = True
    t0 = time.time()
    while player.playing and time.time() - t0 < 2:
        time.sleep(0.02)
    assert time.time() - t0 < 0.8, "进过场后没及时闭嘴"
    assert not sp.busy


def test_brain_hush_rules():
    from spiritpal import brain as brain_mod
    b = brain_mod.Brain.__new__(brain_mod.Brain)
    b.link = FakeLink()
    b._asked_at = 0.0
    assert not b.must_hush()
    b.link.s = {"inGame": True, "cutscene": True, "hiddenReason": "cinematic"}
    assert b.must_hush()
    b.link.s = {"inGame": True, "hiddenReason": "input_locked"}
    assert b.must_hush(), "输入被锁也算过场"
    b._asked_at = time.time()
    assert not b.must_hush(), "玩家刚问了，过场里也要回答"
    b._asked_at = 0.0
    b.link.conn = False
    assert not b.must_hush(), "游戏关了，state.json 停在过场那一刻，不能一直闭嘴"


def test_no_always_bypass():
    src = (ROOT / "companion/spiritpal/brain.py").read_text(encoding="utf-8")
    assert "ALWAYS_EVENTS" not in src, "开场、收尾、现在说一句在过场里也不说"


# ---------------------------------------------------------------- mod：飞走 / 飞回、输入锁
def _harness():
    from lupa import lua54
    src = (ROOT / "tests/test_main_mock.py").read_text(encoding="utf-8")
    setup = re.search(r"L\.execute\(r'''(.*?)'''\)", src, re.S).group(1)
    tmp = pathlib.Path(tempfile.mkdtemp()) / "SpiritPal"
    shutil.copytree(ROOT / "game-mod/ue4ss/Mods/SpiritPal", tmp)
    (tmp / "runtime").mkdir(exist_ok=True)
    (tmp / "runtime/settings.txt").write_text("CombatBehavior\thide\n", encoding="utf-8")
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{(tmp/"Scripts").as_posix()}/?.lua;]] .. package.path')
    L.execute(setup)
    L.execute('''
    keyed = {}
    RegisterKeyBind = function(k, a, b) keybinds[#keybinds+1] = b or a; keyed[k] = b or a end
    hiddenLog = {}
    actor.SetActorHiddenInGame = function(self, h) hiddenLog[#hiddenLog+1] = {_clock, h} end
    placedZ = {}
    actor.K2_SetActorLocationAndRotation = function(self, p, r) lastPlaced = {p.X,p.Y,p.Z}; placedZ[#placedZ+1] = {_clock, p.Z} end
    ''')
    L.execute(f'dofile([[{(tmp/"Scripts/main.lua").as_posix()}]])')
    return L, tmp


def _frames(L, a, b):
    for i in range(a, b):
        L.execute(f'_clock = {i/60}; Loop()')


def _hidden_changes(L):
    return [(round(t, 2), h) for t, h in (tuple(v.values()) for v in L.eval('hiddenLog').values())]


def test_leave_animation():
    L, tmp = _harness()
    _frames(L, 0, 120)                      # 正常跟着飞
    L.execute('keyed["LEFT_MOUSE_BUTTON"]()')  # 出刀：进战斗（CombatBehavior = hide）
    L.execute('hiddenLog = {}; placedZ = {}')
    _frames(L, 120, 240)
    ch = _hidden_changes(L)
    assert ch and ch[0][1] is True, ch
    hid_at = ch[0][0]
    assert 2.6 < hid_at < 3.2, f"应该先飞 0.9 秒再藏，实际 {hid_at}"
    zs = [tuple(v.values()) for v in L.eval('placedZ').values()]
    during = [z for t, z in zs if 2.0 <= t < hid_at]
    assert len(during) > 30 and during[-1] - during[0] > 120, "飞走时要往上飞"
    # 战斗中一直藏着，不反复飞（出刀后 4 秒算脱战，也就是 6 秒时）
    _frames(L, 240, 350)
    assert len(_hidden_changes(L)) == 1, _hidden_changes(L)
    # 脱战后飞回来：先出现在高处，再落回原位
    L.execute('hiddenLog = {}; placedZ = {}')
    _frames(L, 350, 600)
    ch = _hidden_changes(L)
    assert ch and ch[0][1] is False, ch
    back = ch[0][0]
    zs = [z for t, z in (tuple(v.values()) for v in L.eval('placedZ').values()) if t >= back]
    assert zs[0] - min(zs[:60]) > 120, "飞回来时应该从高处落回来"
    log = (tmp / "runtime/spiritpal.log").read_text(encoding="utf-8")
    assert "WARN" not in log, log[-800:]


def test_input_lock_is_cutscene():
    L, tmp = _harness()
    _frames(L, 0, 60)
    L.execute('pc.IgnoreLookInput = 1; pc.IgnoreMoveInput = 1; hiddenLog = {}')
    _frames(L, 60, 120)                     # 锁了 1 秒：处决、受身这种短锁不算
    assert not _hidden_changes(L)
    _frames(L, 120, 240)
    ch = _hidden_changes(L)
    # 镜头被锁多半是在跟人对话：也飞开（玩家“对话的时候也得飞走”），0.9 秒后藏好
    assert ch and ch[0][1] is True and ch[0][0] < 3.6, ch
    st = json.loads((tmp / "runtime/state.json").read_text(encoding="utf-8"))
    assert st["hiddenReason"] == "input_locked" and st["cutscene"] is True, st
    L.execute('pc.IgnoreLookInput = 0; pc.IgnoreMoveInput = 0')
    _frames(L, 240, 300)
    st = json.loads((tmp / "runtime/state.json").read_text(encoding="utf-8"))
    assert st["cutscene"] is False, st


if __name__ == "__main__":
    test_speaker_hush()
    test_brain_hush_rules()
    test_no_always_bypass()
    try:
        import lupa  # noqa: F401
    except ImportError:
        print("SKIP mod 部分（没装 lupa）")
    else:
        test_leave_animation()
        test_input_lock_is_cutscene()
    print("test_leave_and_cutscene OK")
