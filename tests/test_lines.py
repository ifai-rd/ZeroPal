"""台词质检：乱报数字、喝药判断读反、同一句话 / 同一个开头反复说、空闲时备台词。"""
import sys, time, tempfile, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
from spiritpal.config import load_config, load_persona
from spiritpal.lines import cn2int, numbers_in, allowed_numbers, bad_numbers, is_repeat, event_facts, pool_key
from spiritpal.brain import Brain, _duration
from spiritpal.llm import Chunk
from spiritpal.speaker import Speaker
from spiritpal.tts import NoTTS


class FakePlayer:
    playing = False; on_level = None
    def stop(self): pass
    def play(self, a, r): return True


class FakeLink:
    def __init__(self, in_game=False): self.in_game = in_game
    def state(self): return {"inGame": True} if self.in_game else {}
    def connected(self): return bool(self.state().get("inGame"))   # 游戏开着才算连上
    def __getattr__(self, name):
        return lambda *a, **k: None


class ScriptLLM:
    tools_supported = False; provider = "ollama"
    def can_see(self): return False
    """按顺序吐出准备好的回答，记下每次的请求和温度。"""
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []
    def stream(self, msgs, tools=None, max_tokens=0, temperature=None):
        self.calls.append((msgs, temperature))
        text = self.answers.pop(0) if self.answers else "【平静】嗯。"
        yield Chunk(text=text, done=True)


def make_brain(llm, in_game=False):
    spoken = []
    class UI:
        def subtitle(self, t, s): spoken.append(t)
        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): pass
    cfg = load_config()
    cfg["banter"]["mode"] = "chatty"   # 这里测的是话多模式下的事件和找话题
    link = FakeLink(in_game)
    sp = Speaker(NoTTS(), FakePlayer(), link, UI())
    b = Brain(cfg, load_persona("ayin"), llm, None, link, sp, pathlib.Path(tempfile.mkdtemp()), UI())
    b.line_pool = False
    return b, spoken


def settle(b, timeout=8):
    t = time.time()
    time.sleep(0.2)
    while (b.speaker.busy or not b._jobs.empty()) and time.time() - t < timeout:
        time.sleep(0.05)
    time.sleep(0.2)


def test_numbers():
    assert cn2int("七") == 7 and cn2int("十二") == 12 and cn2int("二十") == 20 and cn2int("一百零五") == 105
    assert numbers_in("第七次了！") == [7]
    assert numbers_in("站了十二个小时") == [12]
    assert bad_numbers("一起上，一下子就没了，万一呢", allowed_numbers()) == []   # 不是在报数
    ok = allowed_numbers({"deaths": 3, "bossHpRatio": 0.27})
    assert 3 in ok and 27 not in ok   # 比例不再换成百分数放行（回放：“残 8%”）
    assert bad_numbers("记下了，第七次！", ok) == [7]
    assert bad_numbers("第三次了，Boss 还剩 27% 血", ok) == [27]   # 血量比例要用话说
    assert bad_numbers("再死一次试试", ok) == []
    assert _duration(120) == "两个小时" and _duration(95) == "一个半小时" and _duration(40) == "40 分钟"


def test_repeat_and_facts():
    assert is_repeat("【开心】哎哟喂，又躺了！", ["哎哟喂又躺了"])
    assert is_repeat("哎哟喂，这下好了", ["别急", "哎哟喂今天手感不错"])          # 开头撞了
    assert not is_repeat("这下好了", ["哎哟喂今天手感不错"])
    assert "千万别说浪费" in event_facts("healed", {"wasLow": True, "wasted": False})
    assert "浪费药" in event_facts("healed", {"wasLow": False, "wasted": True})
    assert "别说打赢" in event_facts("boss_gone", {"playerDead": True, "likelyDefeated": True})
    assert "没有死" in event_facts("idle_long", {"seconds": 90})
    assert pool_key("healed", {"wasted": True}) == "healed:wasted"
    assert pool_key("big_hit", {"boss": "魔渊"}) is None and pool_key("fell", {}) == "fell"


def test_brain_retries_bad_numbers():
    llm = ScriptLLM(["【得意】记下了，第七次！", "【得意】又躺了？这回挺有创意。"])
    b, spoken = make_brain(llm)
    b._react({"type": "player_died", "deaths": 3})
    settle(b)
    assert "".join(spoken) == "又躺了？这回挺有创意。", spoken
    assert len(llm.calls) == 2 and llm.calls[0][1] == 0.9           # 事件台词用 0.9
    assert "资料里没有的数字 7" in llm.calls[1][0][-1]["content"]
    # 两次都不行：不说乱报数字的那句，改念写好的台词（不沉默）
    llm.answers = ["【得意】第九次了！", "【得意】第九次了！"]
    spoken.clear()
    b._react({"type": "idle_long", "seconds": 90})
    settle(b)
    assert spoken and "第九" not in "".join(spoken), spoken
    assert "没有死" in llm.calls[-2][0][-1]["content"]


def test_brain_avoids_repeat_and_bans_heads():
    llm = ScriptLLM(["【开心】哎哟喂，飞得真高！", "【开心】哎哟喂，飞得真高！", "【开心】摔得真响。"])
    b, spoken = make_brain(llm)
    b._react({"type": "fell", "meters": 12})
    settle(b)
    b._react({"type": "fell", "meters": 12})
    settle(b)
    assert spoken == ["哎哟喂，飞得真高！", "摔得真响。"], spoken
    assert "开头不要用" in llm.calls[1][0][-1]["content"] and "哎哟喂" in llm.calls[1][0][-1]["content"]


def test_healed_verdict_in_prompt():
    llm = ScriptLLM(["【开心】喝得及时！"])
    b, spoken = make_brain(llm)
    b._react({"type": "healed", "from": 15, "to": 60, "wasLow": True, "wasted": False})
    settle(b)
    assert "千万别说浪费" in llm.calls[0][0][-1]["content"]


def test_line_pool():
    llm = ScriptLLM(["【开心】这一跤摔得有排面。", "【惊讶】哇，又卡墙了？", "【开心】第五次摔了！"])
    b, spoken = make_brain(llm, in_game=True)
    b.line_pool = True
    b._last_spoke = 0
    b.pool.clear()
    for _ in range(3):
        b._pool_next = 0          # 正常每 20 秒最多备一句
        b._fill_pool()
    lines = [x for v in b.pool.values() for x in v]
    assert "【开心】这一跤摔得有排面。" in lines and len(lines) == 2, b.pool   # 带数字的那句被扔掉
    assert all(t is not None and t == 0.9 for _, t in llm.calls)
    key = next(k for k, v in b.pool.items() if "【开心】这一跤摔得有排面。" in v)
    n = len(llm.calls)
    b._react({"type": key.split(":")[0], "meters": 30} if key == "fell" else {"type": key})
    settle(b)
    assert len(llm.calls) == n, "备好的台词不用再问 AI"
    assert spoken == ["这一跤摔得有排面。"], spoken
    # 换角色 / 改性格后，旧的备用台词作废
    b.reload({**load_config(), "banter": {**load_config()["banter"], "mode": "chatty"}}, load_persona("ayin"))
    assert b.pool == {}
    # 打架时不备（显卡留给游戏）
    b.pool.clear(); b._pool_next = 0; n = len(llm.calls)
    b.link = type("L", (FakeLink,), {"state": lambda self: {"inGame": True, "combat": True}})()
    b._fill_pool()
    assert len(llm.calls) == n and b.pool == {}
    # 不在游戏里不备
    b2, _ = make_brain(ScriptLLM([]), in_game=False)
    b2.line_pool = True; b2._last_spoke = 0
    b2._fill_pool()
    assert b2.pool == {}


def test_retest_findings():
    """PC 复测发现的几处。"""
    # 满血喝药说成“九十九的血量”
    assert bad_numbers("堂堂九十九的血量还灌药？", allowed_numbers({"from": 85, "to": 100})) == [99]
    # 今日小结把“打过魔渊”读反
    assert "打败了 魔渊" in event_facts("session_end", {"beaten": "魔渊", "deaths": 2})
    assert "一个 Boss 都没打败" in event_facts("session_end", {"beaten": "没有"})
    # 人设里的口头禅不许拿来当事件台词的开头
    b, _ = make_brain(ScriptLLM([]))
    rules = b._style_rules()
    assert "本萤掐指" in rules and "哎哟喂" in rules, rules


def test_round1_replay_findings():
    """PC 第 1 轮回放发现的几处。"""
    # 0.08 不再放行“八层”；“八圈”也查
    ok = allowed_numbers({"minutes": 3, "meters": 80})
    assert bad_numbers("转了八圈还在原地打转？", ok) == [8]
    # 打 Boss 时冷场：只喊战斗里的话，不聊闲天
    llm = ScriptLLM(["【激动】稳住！"] * 3)
    b, _ = make_brain(llm, in_game=True)
    b.link = type("L", (FakeLink,), {"state": lambda self: {"inGame": True, "combat": True, "boss": "魔渊"}})()
    b._last_spoke = b._user_last = b._last_ambient = 0
    assert b._maybe_ambient()
    settle(b)
    assert "正在打架" in llm.calls[-1][0][-1]["content"]
    # 不打架时：话题 10 分钟内不重复
    b.link = FakeLink(True)
    topics = []
    for _ in range(len(b.AMBIENT_TOPICS)):
        b._last_spoke = b._user_last = b._last_ambient = 0
        b._maybe_ambient(); settle(b)
        ask = next(m["content"] for c in reversed(llm.calls) for m in c[0] if "这次的话题" in m.get("content", ""))
        topics.append(next(t for t in b.AMBIENT_TOPICS if t in ask))
    assert len(set(topics)) == len(topics), topics
    # 查不到攻略：只说一句
    llm2 = ScriptLLM(["【难过】这个本萤没查到。不过一般来说要看准前摇再出刀。"])
    b2, spoken = make_brain(llm2)
    b2.guides = FakeGuides("")
    b2._reply("新娘阿花怎么打")
    settle(b2)
    assert spoken == ["这个本萤没查到。"], spoken


class FakeGuides:
    def __init__(self, text): self.text = text
    def lookup_scored(self, q): return self.text, bool(self.text)
    def lookup(self, q): return self.text


def test_guide_must_mention_boss():
    """攻略资料没提到问的 Boss，就按没查到处理（实测小模型会把别的打法套上去）。"""
    llm = ScriptLLM(["【难过】没查到。"] * 4)
    b, _ = make_brain(llm)
    b.guides = FakeGuides("【本地攻略·战斗基础】蓝光可以弹反，红光要闪避。")
    b.memory.data["boss_log"] = {"魔渊": {"attempts": 2}}
    b._reply("魔渊二阶段怎么打")
    settle(b)
    assert "【没查到资料】" in llm.calls[-1][0][0]["content"]
    # 资料里有它：照常给
    b.guides = FakeGuides("【本地攻略·魔渊】二阶段跳劈往左闪。")
    b._reply("魔渊二阶段怎么打")
    settle(b)
    assert "二阶段跳劈往左闪" in llm.calls[-1][0][0]["content"]
    # 正在打 Boss 时问“这关怎么过”：也得资料里提到这个 Boss
    b.link = type("L", (FakeLink,), {"state": lambda self: {"inGame": True, "boss": "新娘阿花"}})()
    b.guides = FakeGuides("【本地攻略·战斗基础】蓝光可以弹反。")
    b._reply("这关怎么过")
    settle(b)
    assert "【没查到资料】" in llm.calls[-1][0][0]["content"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("PASS", name)
    print("test_lines OK")
