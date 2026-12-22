"""地图代号 → 中文区域名；看一眼时从游戏地图上认出区域并记住；问攻略时先找这片区域的。"""
import pathlib
import sys
import tempfile
import time
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
from spiritpal.brain import Brain  # noqa: E402
from spiritpal.config import load_config, load_persona  # noqa: E402
from spiritpal.llm import Chunk  # noqa: E402
from spiritpal.speaker import Speaker  # noqa: E402
from spiritpal.tts import NoTTS  # noqa: E402


class FakePlayer:
    playing = False
    on_level = None
    def stop(self): pass
    def play(self, a, r): return True


class Link:
    def __init__(self, m): self.st = {"inGame": True, "map": m}
    def state(self): return self.st
    def connected(self): return True
    def __getattr__(self, name): return lambda *a, **k: None


class LLM:
    tools_supported = False
    provider = "ollama"
    def __init__(self, answers): self.answers, self.msgs = list(answers), []
    def can_see(self): return True
    def with_image(self, msgs, img, provider): return msgs
    def stream(self, msgs, tools=None, max_tokens=0, temperature=None):
        self.msgs.append(msgs)
        yield Chunk(text=self.answers.pop(0) if self.answers else "【平静】嗯。", done=True)


class Guides:
    def __init__(self): self.queries = []
    def lookup_scored(self, q):
        self.queries.append(q)
        return "", False


def make(m, answers):
    spoken = []

    class UI:
        def subtitle(self, t, s): spoken.append(t)
        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): pass

    cfg = load_config()
    link = Link(m)
    sp = Speaker(NoTTS(), FakePlayer(), link, UI())
    g = Guides()
    b = Brain(cfg, load_persona("ayin"), LLM(answers), g, link, sp, pathlib.Path(tempfile.mkdtemp()), UI())
    b.line_pool = False
    b.cfg["banter"]["acks"] = False
    b._screenshot = lambda forced: "IMG"
    return b, g, spoken


def settle(b, timeout=6):
    t = time.time()
    time.sleep(0.2)
    while (b.speaker.busy or not b._jobs.empty() or getattr(b, "_answering", False)) and time.time() - t < timeout:
        time.sleep(0.05)
    time.sleep(0.2)


def test_table_and_lookup():
    maps = tomllib.loads((ROOT / "companion" / "guides" / "maps.toml").read_text(encoding="utf-8"))
    assert maps["PBZ_Xigu_WP"] == "悲泣溪谷"
    assert all(v for v in maps.values())
    b, g, _ = make("PBZ_Xigu_WP", [])
    assert b.map_cn("PBZ_Xigu_WP") == "悲泣溪谷" and b._region_known()
    assert b.map_cn("PBZ_WP_Unknown") == "" and b.map_cn(None) == ""


def test_guide_query_uses_region():
    b, g, _ = make("PBZ_Xigu_WP", [])
    b.user_said("这关怎么过")
    settle(b)
    assert g.queries and g.queries[0].startswith("悲泣溪谷"), g.queries


def test_where_no_made_up_landmarks():
    # “前面那个亮闪闪的箱子是入口”是编的；Boss 打完了还叫他去找教学 Boss
    b, g, _ = make("PBZ_Xigu_WP", [])
    g.lookup_scored = lambda q: ("悲泣溪谷：沿河往下游走，过红丝线屏障后是教学 Boss 天魔。", True)
    b.memory.data["boss_log"] = {"天魔": {"attempts": 1, "deaths": 0, "best": None, "beaten_at": 1}}
    b.user_said("我现在往哪里走？")
    settle(b)
    sys_prompt = b.llm.msgs[-1][0]["content"]
    assert "【玩家问往哪走】" in sys_prompt and "右上角的任务提示" in sys_prompt
    assert "天魔" in sys_prompt.split("【玩家问往哪走】")[1]       # 打过的 Boss 点名不要再提
    b.user_said("这关怎么过")
    settle(b)
    assert "【玩家问往哪走】" not in b.llm.msgs[-1][0]["content"]


def test_learn_region_from_map_screenshot():
    b, g, spoken = make("PBZ_WP_ZhuLinGuWu", ["【平静】地图上写着现在是在陆家村，进度才百分之十一。"])
    assert not b._region_known()
    b.look()
    settle(b)
    assert b.map_cn("PBZ_WP_ZhuLinGuWu") == "陆家村"
    assert b.memory.data["map_names"]["PBZ_WP_ZhuLinGuWu"] == "陆家村"


def test_dont_learn_from_chatter():
    b, g, _ = make("PBZ_WP_Other", ["【开心】陆家村和庞镇都挺远的。"])
    b.look()
    settle(b)
    assert b.map_cn("PBZ_WP_Other") == ""                    # 提到两个地名：不记
    b2, g2, _ = make("PBZ_WP_Other2", ["【开心】听说陆家村的鱼好吃。"])
    b2.look()
    settle(b2)
    assert b2.map_cn("PBZ_WP_Other2") == ""                  # 没说“地图上 / 现在在”：不记


if __name__ == "__main__":
    test_where_no_made_up_landmarks()
    test_table_and_lookup()
    test_guide_query_uses_region()
    test_learn_region_from_map_screenshot()
    test_dont_learn_from_chatter()
    print("test_map_names OK")
