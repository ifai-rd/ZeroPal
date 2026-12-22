"""她自己调设置。不写死关键词：模型自己决定调什么，程序只认标记、限范围、照办。"""
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
from spiritpal import self_tune  # noqa: E402
from spiritpal.brain import Brain  # noqa: E402
from spiritpal.config import load_config, load_persona  # noqa: E402
from spiritpal.llm import Chunk  # noqa: E402
from spiritpal.speaker import Speaker  # noqa: E402
from spiritpal.tts import NoTTS  # noqa: E402


def test_extract_and_clamp():
    text, ch = self_tune.extract("行啦行啦，本萤这就安静十分钟。【设置 暂停说话=10】")
    assert text == "行啦行啦，本萤这就安静十分钟。" and ch == [("暂停说话", 10, None)]
    _, ch = self_tune.extract("好【设置 话多少=30 嘴毒=5】")
    assert ch == [("话多少", 0.3, None), ("嘴毒", 0.5, None)]           # 30 当百分比；5 当十分制
    _, ch = self_tune.extract("嗯【设置 头顶字幕=关 分钟=20】【设置 语速=慢】")
    assert ch == [("头顶字幕", False, 20), ("语速", "slow", None)]
    _, ch = self_tune.extract("【设置 模型=gpt-9 llm.model=x 找话间隔=99999】")
    assert ch == [("找话间隔", 600, None)]                               # 白名单外的不认，越界截断
    assert self_tune.extract("这个 Boss 怎么打？先闪再打。")[1] == []
    d = self_tune.describe({"话多少": 0.8, "语速": "normal", "声音": True})
    assert "话多少" in d and "现在：0.8" in d and "正常" in d and "【设置" in d


class FakePlayer:
    playing = False
    on_level = None
    def stop(self): pass
    def play(self, a, r): return True


class Link:
    def state(self): return {"inGame": True, "sessionMinutes": 10, "deaths": 1}
    def connected(self): return True
    def __getattr__(self, name): return lambda *a, **k: None


class LLM:
    tools_supported = False
    provider = "ollama"
    def __init__(self, answers): self.answers, self.msgs = list(answers), []
    def can_see(self): return False
    def stream(self, msgs, tools=None, max_tokens=0, temperature=None):
        self.msgs.append(msgs)
        yield Chunk(text=self.answers.pop(0) if self.answers else "【平静】嗯。", done=True)


def make(answers):
    spoken = []

    class UI:
        def subtitle(self, t, s): spoken.append(t)
        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): pass

    cfg = load_config()
    sp = Speaker(NoTTS(), FakePlayer(), Link(), UI())
    llm = LLM(answers)
    b = Brain(cfg, load_persona("ayin"), llm, None, Link(), sp, pathlib.Path(tempfile.mkdtemp()), UI())
    b.line_pool = False
    b.cfg["banter"]["acks"] = False
    return b, llm, spoken


def settle(b, timeout=6):
    t = time.time()
    time.sleep(0.2)
    while (b.speaker.busy or not b._jobs.empty() or getattr(b, "_answering", False)) and time.time() - t < timeout:
        time.sleep(0.05)
    time.sleep(0.2)


def test_model_decides_and_it_really_happens():
    b, llm, spoken = make(["【平静】行啦行啦，本萤这就闭嘴，十分钟后再来烦你。【设置 暂停说话=10】"])
    saved = []
    b.on_setting = lambda n, v, m: saved.append((n, v, m))
    b.user_said("你能不能少说两句话？")
    settle(b)
    sys_prompt = llm.msgs[0][0]["content"]
    assert "你能自己调的设置" in sys_prompt                        # 她知道自己能调什么
    assert spoken and "【" not in spoken[-1] and "闭嘴" in spoken[-1]  # 标记不念出来
    assert b.paused()
    b._last_spoke = b._last_ambient = b._user_last = 0
    assert b._maybe_ambient() is False                           # 真的不主动说了
    n = len(spoken)
    b.game_event({"type": "big_hit", "lost": 100, "hp": 900, "max": 1000})
    settle(b)
    assert len(spoken) == n
    assert saved == []                                           # 暂停只在内存里，不存盘


def test_chattiness_saved_and_synced():
    b, llm, spoken = make(["【开心】好嘞，那我少说点。【设置 话多少=0.3】"])
    saved = []
    b.on_setting = lambda n, v, m: saved.append((n, v, m))
    b.user_said("好吵啊你")
    settle(b)
    assert abs(b.chattiness - 0.3) < 1e-9 and saved[0] == ("话多少", 0.3, None)


def test_less_talk_at_least_doubles_gap():
    # 0.45 → 0.3 间隔只从 62 秒到 71 秒，玩家感觉不出来。现在找话间隔跟着至少翻倍
    b, llm, spoken = make(["【平静】行，本萤少说点。【设置 话多少=0.3】"])
    saved = []
    b.on_setting = lambda n, v, m: saved.append((n, v, m))
    b.chattiness, b.quiet_seconds = 0.45, 35
    b.user_said("你能不能少说两句话？")
    settle(b)
    assert ("找话间隔", 70, None) in saved and b.quiet_seconds == 70, saved
    # 她自己也调了间隔，就照她的，不再翻
    b2, *_ = make(["【平静】好。【设置 话多少=0.3 找话间隔=50】"])
    b2.chattiness, b2.quiet_seconds = 0.45, 35
    b2.user_said("话太多了吧")
    settle(b2)
    assert b2.quiet_seconds == 50
    # 想多聊：间隔减半
    b3, *_ = make(["【开心】好嘞！【设置 话多少=0.9】"])
    b3.chattiness, b3.quiet_seconds = 0.45, 60
    b3.user_said("你多说点嘛")
    settle(b3)
    assert b3.quiet_seconds == 30


def test_boss_please_be_quiet():
    # “你先别说了，我打 Boss”她当成“Boss 是谁”。玩家像在提要求时也再问她一次，她自己判断
    b, llm, spoken = make(["【惊讶】谁呢？先说名字。", "【设置 暂停说话=10】"])
    b.user_said("你先别说了，我打 Boss")
    settle(b)
    assert b.paused()
    assert "我打 Boss" in llm.msgs[0][0]["content"]          # 例子里有这句原话
    assert "你先别说了，我打 Boss" in llm.msgs[1][-1]["content"]


def test_failure_is_admitted():
    b, llm, spoken = make(["【开心】好，字幕给你关了。【设置 头顶字幕=关】"])
    b.on_setting = lambda n, v, m: "游戏没开"
    b.user_said("头上的字挡住我了")
    settle(b)
    assert any("没调成" in t for t in spoken), spoken


def test_events_never_change_settings():
    b, llm, spoken = make(["【开心】又躺了！【设置 话多少=1】"])
    saved = []
    b.on_setting = lambda n, v, m: saved.append(n)
    b._react({"type": "player_died", "deaths": 1})
    settle(b)
    assert saved == []


def test_promise_without_tag_gets_confirmed():
    # 第一次只嘴上答应；程序再问一次，她给出标记
    b, llm, spoken = make(["【平静】好好好，本萤这就收一收。", "【设置 暂停说话=15】"])
    b.user_said("好吵啊")
    settle(b)
    assert b.paused(), "嘴上答应了就得真做"
    assert len(llm.msgs) == 2 and "只输出对应的设置标记" in llm.msgs[1][-1]["content"]
    assert all("设置" not in t for t in spoken)
    # 没答应什么的普通回答不会多问一次
    b2, llm2, _ = make(["【开心】彭猛先闪黑光再打。"])
    b2.user_said("彭猛怎么打")   # 点了名：“这个 Boss”没认出是谁时会先问玩家，不调大模型
    settle(b2)
    assert len(llm2.msgs) == 1


def test_lower_chattiness_really_lengthens_gaps():
    b, *_ = make([])
    b.quiet_seconds, b.chattiness = 35, 0.8
    now = time.time()
    b._last_spoke = b._last_ambient = b._user_last = now - 40
    b._ambient_streak = 0
    b.chattiness = 0.3
    b._last_spoke = b._last_ambient = b._user_last = now - 40
    assert b._maybe_ambient() is False, "话多少降到 0.3 后，40 秒不该再找话"


def test_user_speaking_drops_queued_chatter():
    b, llm, spoken = make([])
    b._push(5, ("event", {"type": "ambient"}))
    b._push(5, ("event", {"type": "map_changed", "map": "X", "from": "Y"}))
    b._drop_chatter()
    assert all(j[2][0] in ("user", "look") for j in list(b._jobs.queue))
    from spiritpal.brain import ACTION_RE
    assert ACTION_RE.sub("", "（压低声音凑近）大侠，小心后面。") == "大侠，小心后面。"


if __name__ == "__main__":
    test_promise_without_tag_gets_confirmed()
    test_less_talk_at_least_doubles_gap()
    test_boss_please_be_quiet()
    test_lower_chattiness_really_lengthens_gaps()
    test_user_speaking_drops_queued_chatter()
    test_extract_and_clamp()
    test_model_decides_and_it_really_happens()
    test_chattiness_saved_and_synced()
    test_failure_is_admitted()
    test_events_never_change_settings()
    print("test_self_tune OK")


def test_one_change_per_sentence():
    # “好吵啊”她连语速也调慢了。一句话只调一项
    b, *_ = make(["【平静】行行行，本萤小声点、慢点说。【设置 话多少=0.2 语速=慢】"])
    saved = []
    b.on_setting = lambda n, v, m: saved.append(n)
    b.chattiness, b.quiet_seconds = 0.45, 35
    b.user_said("好吵啊")
    settle(b)
    assert saved == ["话多少", "找话间隔"], saved
    # 玩家明说了两件事：两项都调
    b2, *_ = make(["【平静】好。【设置 语速=慢 头像字幕=关】"])
    saved2 = []
    b2.on_setting = lambda n, v, m: saved2.append(n)
    b2.user_said("说慢点，字幕也关了吧")
    settle(b2)
    assert saved2 == ["语速", "头像字幕"], saved2


def test_less_never_goes_up():
    # 实测：第二次说“少说点”，她把 0.1 调回了 0.3，间隔也没变
    b, *_ = make(["【平静】好好好。【设置 话多少=0.3】"])
    b.chattiness, b.quiet_seconds = 0.1, 45
    b.user_said("你还是太吵了，少说点")
    settle(b)
    assert b.chattiness == 0.05 and b.quiet_seconds == 90, (b.chattiness, b.quiet_seconds)


def test_director_expires():
    b, *_ = make([])
    b._apply_director({"director": True, "quiet_seconds": 45})          # 老版本开的、没有期限：当已关
    assert not b.director and b.quiet_seconds == 45
    b._apply_director({"director": True, "director_until": time.time() + 600, "quiet_seconds": 45})
    assert b.director and b.quiet_seconds == 15
    b._apply_director({"director": True, "director_until": time.time() - 1, "quiet_seconds": 45})
    assert not b.director


if __name__ == "__main__":
    test_less_never_goes_up()
    test_director_expires()
    test_one_change_per_sentence()
    print("test_one_change_per_sentence OK")
