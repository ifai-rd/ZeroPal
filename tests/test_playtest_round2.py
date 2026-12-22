"""玩家第二轮实测：
- 游戏里人物说话时立刻闭嘴（不在过场里的对话也算）
- 有事才说之外，1 分钟没人说话再主动找一句；打架时少说，只说战斗相关或加油
- 说话时朝向角色，不朝屏幕
- 头顶不显示名字
- Boss 别念成 B-O-S-S
- 按说话键时把当前画面一起给模型当参考
"""
import json, math, pathlib, re, shutil, sys, tempfile, time, types

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
sys.path.insert(0, str(ROOT / "tools"))
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def test_boss_spoken_in_chinese():
    from spiritpal.tts import clean_for_speech as c
    assert c("这个BOSS的HP还剩一半") == "这个波斯的血量还剩一半"
    assert c("Boss战加油，boss 快倒了") == "波斯战加油，波斯 快倒了"
    assert "bossy" in c("bossy不变"), "英文单词中间的不换"


def test_npc_talk_counts_as_cutscene():
    from spiritpal import brain as brain_mod
    assert brain_mod._cutscene({"inGame": True, "npcTalk": True})
    assert not brain_mod._cutscene({"inGame": True, "npcTalk": False})


def _lua():
    from lupa import lua54
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    return L


def test_face_player_when_talking():
    L = _lua()
    yaw, want = L.execute(r'''
    local cfg = require("config")
    local f = require("follow").new(cfg)
    local player = {X=0,Y=0,Z=0}
    local out
    for i = 1, 240 do out = f:step(1/60, {player=player, playerVel={X=0,Y=0,Z=0}, camYaw=0, talking=true}) end
    return out.yaw, math.deg(math.atan(player.Y - out.pos.Y, player.X - out.pos.X))
    ''')
    d = (yaw - want + 180) % 360 - 180
    assert abs(d) < 10, f"说话时没朝向角色：yaw={yaw:.0f}，应是 {want:.0f}"
    # 不说话时：不再正对镜头，和角色同向、朝镜头侧过来最多 50 度（镜头朝 +X 看，正对镜头是 180 度）
    yaw2 = L.execute(r'''
    local cfg = require("config")
    local f = require("follow").new(cfg)
    local out
    for i = 1, 240 do out = f:step(1/60, {player={X=0,Y=0,Z=0}, playerVel={X=0,Y=0,Z=0}, camYaw=0}) end
    return out.yaw''')
    assert abs((yaw2 - 180 + 180) % 360 - 180) > 100, yaw2


def test_no_name_tag_by_default():
    L = _lua()
    assert L.execute('return require("config").ShowNameTag') is False
    # 老的 settings.txt 里存着 ShowNameTag = 1，不能把名字顶回来；ShowName 也不认了
    r = L.execute(r'''
    local cfg = require("config")
    local Live = require("livecfg")
    Live.apply("ShowNameTag\t1\n", cfg, {})
    local a = cfg.ShowNameTag
    Live.apply("ShowName\t1\n", cfg, {})
    return a, cfg.ShowNameTag''')
    assert r == (False, False), r
    from spiritpal.settings_store import GAME_DEFAULTS
    assert "ShowName" not in GAME_DEFAULTS and "ShowNameTag" not in GAME_DEFAULTS


def test_wwise_hook_off_by_default():
    """打 Boss 时游戏崩溃，嫌疑是 Wwise PostEvent 钩子。默认不挂。"""
    L = _lua()
    L.execute('U = require("util"); D = require("dialogue"); cfg = require("config"); hooked = {}')
    L.execute('RegisterHook = function(fn, cb) hooked[#hooked + 1] = fn end')
    L.execute('D.install(cfg, function() end)')
    hooked = list(L.eval('hooked').values())
    assert hooked and not any("AkAudio" in h for h in hooked), hooked


def test_combat_always_flies_away():
    """打 Boss 时没飞走（Boss 没认出来，普通战斗是“躲到一边”）。进战斗就一定飞走。"""
    L = _lua()
    assert L.execute('return require("config").CombatBehavior') == "hide"
    r = L.execute(r'''
    local cfg = require("config")
    local Live = require("livecfg")
    Live.apply("CombatBehavior\tdodge\n", cfg, {})      -- 老设置页存的 dodge：不再认
    local a = cfg.CombatBehavior
    Live.apply("CombatMode\tdodge\n", cfg, {})          -- 新键：玩家自己选了躲开才躲开
    local b = cfg.CombatBehavior
    Live.apply("CombatMode\thide\n", cfg, {})
    return a, b, cfg.CombatBehavior, cfg.HideInCombat''')
    assert r == ("hide", "dodge", "hide", True), r
    from spiritpal.settings_store import GAME_DEFAULTS, SettingsStore
    assert GAME_DEFAULTS["CombatMode"] == "hide" and "CombatBehavior" not in GAME_DEFAULTS


def test_settings_txt_no_duplicates():
    from spiritpal import settings_store as ss
    rd = pathlib.Path(tempfile.mkdtemp()) / "runtime"
    rd.mkdir()
    st = ss.SettingsStore.__new__(ss.SettingsStore)
    st.runtime_dir = lambda: rd
    (rd / "settings.txt").write_text("CombatBehavior\tdodge\nShowNameTag\t1\nNameTag\t阿萤\nBodyColor\t1,0,0\n", encoding="utf-8")
    vals = st.load_game()
    st.save_game(vals, {"body": [0, 1, 0]}, "小萤")
    keys = [l.split("\t")[0] for l in (rd / "settings.txt").read_text(encoding="utf-8").splitlines() if "\t" in l]
    assert len(keys) == len(set(keys)), keys
    assert "CombatBehavior" not in keys and "ShowNameTag" not in keys, keys
    txt = (rd / "settings.txt").read_text(encoding="utf-8")
    assert "NameTag\t小萤" in txt and "CombatMode\thide" in txt, txt


def test_boss_bar_fallbacks():
    """实机：Boss 没认出来。血条类名、指向 Boss 的字段名都能在 config 里改；血条在显示但找不到是谁的，也算在打 Boss。"""
    L = _lua()
    r = L.execute(r'''
    U = require("util")
    local GS = require("gamestate")
    local cfg = require("config")
    cfg.BossBarClasses = { "WB_Other_C", "WB_EnemyBossBar_C" }
    local function W(extra)
      local w = extra or {}
      w.IsValid = function() return true end
      w.GetAddress = function() return tostring(w) end
      w.IsInViewport = function() return true end
      w.GetVisibility = function() return 0 end
      return w
    end
    local boss = { IsValid = function() return true end, GetAddress = function() return "b" end,
                   GetFName = function() return { ToString = function() return "BP_Elder_Wolf_C_3" end } end }
    FindAllOf = function(cls)
      if cls == "WB_EnemyBossBar_C" then return { W({ OwnerCharacter = boss }) } end
      return nil
    end
    local g = GS.new(cfg, function() end)
    local a = g:_scanBoss()
    FindAllOf = function(cls) if cls == "WB_EnemyBossBar_C" then return { W() } end end
    local b = g:_scanBoss()
    return a and a.name, b and b.name''')
    assert r == ("Elder_Wolf", "Boss"), r


def test_dialogue_patterns():
    L = _lua()
    L.execute('U = require("util"); D = require("dialogue"); cfg = require("config")')
    yes = ["VO_NPC_Village_Elder_01", "Play_Dialog_Chief", "Ch2_vox_Lady", "npc_conversation_12"]
    no = ["Play_Footstep_Stone", "VO_Player_Attack_01", "Player_Pain_Grunt", "Play_BGM_Boss", "Sword_Hit", ""]
    for n in yes:
        assert L.eval(f'D.isDialogue([[{n}]], cfg)'), n
    for n in no:
        assert not L.eval(f'D.isDialogue([[{n}]], cfg)'), n


def test_dialogue_hook_sets_npc_talk():
    """挂上 Wwise 的 PostEvent，播一句对话语音后 state.json 里 npcTalk = true，4 秒后恢复。"""
    from lupa import lua54
    src = (ROOT / "tests/test_main_mock.py").read_text(encoding="utf-8")
    setup = re.search(r"L\.execute\(r'''(.*?)'''\)", src, re.S).group(1)
    tmp = pathlib.Path(tempfile.mkdtemp()) / "SpiritPal"
    shutil.copytree(ROOT / "game-mod/ue4ss/Mods/SpiritPal", tmp)
    (tmp / "runtime").mkdir(exist_ok=True)
    # Wwise 钩子默认关，这里测的是打开以后的行为
    c = tmp / "Scripts/config.lua"
    c.write_text(c.read_text(encoding="utf-8").replace("DialogueAkEnabled = false", "DialogueAkEnabled = true")
                 .replace("DialogueDebug = false", "DialogueDebug = true"), encoding="utf-8")
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{(tmp/"Scripts").as_posix()}/?.lua;]] .. package.path')
    L.execute(setup)
    L.execute('''
    hooks = {}
    RegisterHook = function(fn, cb)
      if not fn:find("AkAudio") and not fn:find("Dialogue") then error("no such function") end
      hooks[fn] = cb
    end
    function FakeEvent(name) return { get = function() return { IsValid = function() return true end, GetFName = function() return { ToString = function() return name end } end } end } end
    ''')
    L.execute(f'dofile([[{(tmp/"Scripts/main.lua").as_posix()}]])')
    st = lambda: json.loads((tmp / "runtime/state.json").read_text(encoding="utf-8"))
    for i in range(0, 60):
        L.execute(f'_clock = {i/60}; Loop()')
    assert st()["npcTalk"] is False
    # 回调里拿到已经释放的对象（IsValid = false）：不碰它，也不报错
    L.execute('hooks["/Script/AkAudio.AkGameplayStatics:PostEvent"](nil, { get = function() return { IsValid = function() return false end, GetFName = function() error("freed") end } end })')
    L.execute('hooks["/Script/AkAudio.AkGameplayStatics:PostEvent"](nil, nil)')
    L.execute('hooks["/Script/AkAudio.AkGameplayStatics:PostEvent"](nil, FakeEvent("Play_Footstep_Grass"))')
    for i in range(60, 90):
        L.execute(f'_clock = {i/60}; Loop()')
    assert st()["npcTalk"] is False, "脚步声不算人物说话"
    L.execute('hooks["/Script/AkAudio.AkGameplayStatics:PostEvent"](nil, FakeEvent("VO_NPC_Elder_Greet"))')
    L.execute('_clock = 91/60; Loop()')
    assert st()["npcTalk"] is True, "对话一开始就该马上写出去，不等 0.4 秒"
    # 人物说话时精灵飞开（不是“啪”一下消失），说完再等几秒飞回来
    L.execute('hiddenLog = {}; actor.SetActorHiddenInGame = function(self, h) hiddenLog[#hiddenLog+1] = {_clock, h} end')
    for i in range(92, 92 + 60 * 5):
        L.execute(f'_clock = {i/60}; Loop()')
    assert st()["npcTalk"] is False
    ch = [tuple(v.values()) for v in L.eval('hiddenLog').values()]
    assert ch and ch[0][1] is True and 0.8 < ch[0][0] - 91 / 60 < 1.2, f"应该先飞 0.9 秒再藏：{ch}"
    assert len(ch) == 1, "对话后 6 秒内不飞回来"
    for i in range(392, 392 + 60 * 8):
        L.execute(f'_clock = {i/60}; Loop()')
    ch = [tuple(v.values()) for v in L.eval('hiddenLog').values()]
    assert len(ch) == 2 and ch[1][1] is False, ch
    log = (tmp / "runtime/spiritpal.log").read_text(encoding="utf-8")
    assert "人物对话检测：挂上了" in log and "声音事件：VO_NPC_Elder_Greet（算人物对话）" in log, log[-600:]
    assert "WARN" not in log, log[-600:]


# ---------------------------------------------------------------- 陪伴程序：大定时器、打架少说、按键截图
def _sim_brain(can_see=False, no_worker=False):
    import sim_session
    from spiritpal import brain as brain_mod
    from spiritpal.config import load_config, load_persona
    from spiritpal.speaker import Speaker
    from spiritpal.tts import NoTTS
    sent = []

    class LLM(sim_session.FakeLLM):
        def can_see(self): return can_see
        def stream(self, msgs, tools=None, **k):
            sent.append(msgs)
            return super().stream(msgs, tools, **k)
        with_image = staticmethod(brain_mod.LLM.with_image)

    class UI:
        def subtitle(self, t, s): pass
        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): pass

    cfg = load_config()
    link = sim_session.Link()
    sp = Speaker(NoTTS(), types.SimpleNamespace(playing=False, stop=lambda: None, play=lambda a, r: True), link, UI())
    orig = brain_mod.Brain._worker
    if no_worker:
        brain_mod.Brain._worker = lambda self: None   # 不让后台线程把排队的话取走，方便检查队列
    try:
        b = brain_mod.Brain(cfg, load_persona("ayin"), LLM(), None, link, sp, pathlib.Path(tempfile.mkdtemp()), UI())
    finally:
        brain_mod.Brain._worker = orig
    b.line_pool = False
    b.chattiness, b.quiet_seconds = 0.8, 35.0   # 按“正常”那一档测
    return b, link, sent


def test_minute_timer_and_combat_topics():
    from spiritpal import brain as brain_mod
    b, link, sent = _sim_brain()
    clock = types.SimpleNamespace(t=1_000_000.0)
    brain_mod.time = types.SimpleNamespace(time=lambda: clock.t, strftime=time.strftime, sleep=time.sleep)
    try:
        b._last_spoke = b._user_last = b._last_ambient = clock.t
        link.s = {"inGame": True}
        clock.t += 50
        assert not b._moment_ambient(clock.t), "不到 1 分钟不找话"
        clock.t += 15
        assert b._moment_ambient(clock.t), "1 分钟没人说话就找一句"
        b._last_spoke = clock.t
        link.s = {"inGame": True, "combat": True}
        clock.t += 70
        assert not b._moment_ambient(clock.t), "打架时间隔翻倍"
        clock.t += 60
        n = len(sent)
        assert b._moment_ambient(clock.t)
        time.sleep(0.3)
        prompt = sent[n][-1]["content"]
        assert "加油" in prompt and "只说跟这场战斗有关" in prompt, prompt
        assert all(t in brain_mod.Brain.MOMENT_COMBAT_TOPICS for t in brain_mod.Brain.MOMENT_COMBAT_TOPICS)
        assert not any("冷笑话" in t or "自夸" in t for t in brain_mod.Brain.MOMENT_TOPICS)
    finally:
        brain_mod.time = time


def test_talk_shot_is_reference_only():
    """按的这一次对话，就给这一次的截图，不要给上次的。截图跟着这一句走，松开说话键那一刻截。"""
    import spiritpal.vision as vision
    b, link, sent = _sim_brain(can_see=True, no_worker=True)
    old = vision.grab_screen
    shots = iter(["SHOT1", "SHOT2", "SHOT3", "SHOT4"])
    vision.grab_screen = lambda side=1024: (next(shots), "ok")
    try:
        # 连着说两句：按键截 SHOT1 → 说第一句；按键截 SHOT2 → 说第二句。两句还在排队
        b.talk_key_up(); b.user_said("你少说两句吧")
        b.talk_key_up(); b.user_said("这是什么")
        jobs = sorted(b._jobs.queue)
        assert [j[2][1][1] for j in jobs] == ["SHOT1", "SHOT2"], jobs
        n = len(sent)
        b._reply(jobs[0][2][1][0], shot=jobs[0][2][1][1])
        last = sent[n][-1]
        assert last.get("images") == ["SHOT1"] and "只当参考" in last["content"], last
        assert "设置" in sent[n][0]["content"], "带图也要能调设置（按文字判断）"
        n = len(sent)
        b._reply("今天天气不错")
        assert not sent[n][-1].get("images"), "没有自己的截图就不带图，不拿上次的"
        # 打字（没按键）：说的时候现在截
        b.user_said("打字问一句")
        assert sorted(b._jobs.queue)[-1][2][1][1] == "SHOT3"
        # 看一眼自己截，不用说话截图
        b.user_said("", look=True)
        assert sorted(b._jobs.queue)[-1][2][0] == "look"
        # 看不了图的模型不截；设置里关掉也不截
        b2, _, _ = _sim_brain(can_see=False)
        assert b2._talk_shot_now() is None
        b.cfg["vision"]["on_talk"] = False
        assert b._talk_shot_now() is None
    finally:
        vision.grab_screen = old


if __name__ == "__main__":
    test_boss_spoken_in_chinese()
    test_npc_talk_counts_as_cutscene()
    test_minute_timer_and_combat_topics()
    test_talk_shot_is_reference_only()
    test_settings_txt_no_duplicates()
    try:
        import lupa  # noqa: F401
    except ImportError:
        print("SKIP mod 部分（没装 lupa）")
    else:
        test_face_player_when_talking()
        test_no_name_tag_by_default()
        test_wwise_hook_off_by_default()
        test_combat_always_flies_away()
        test_boss_bar_fallbacks()
        test_dialogue_patterns()
        test_dialogue_hook_sets_npc_talk()
    print("test_playtest_round2 OK")
