"""实机：让她“去网上查攻略”，她说只能翻手上的资料。
1) 搜索词前自动加了区域名“悲泣溪谷”，本地撞上悲泣溪谷那篇就当查到了，没去联网；
2) “你去网上查一下呗”没说查什么，也没接上一句；
3) ddgs 新版没有 bing 了，国内网络下别的引擎都超时，改成直接请求 cn.bing.com。"""
import base64
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
sys.path.insert(0, str(ROOT / "tests"))
from spiritpal.guides import GuideFinder, WebGuides, parse_bing  # noqa: E402

BING_HTML = """<html><body><ol id="b_results">
<li class="b_algo" data-id=""><div class="b_tpcn"><a class="tilk" href="https://www.bilibili.com/x">B站</a></div>
<h2><a href="https://www.bing.com/ck/a?!&amp;&amp;p=abc&amp;u=a1%s&amp;ntb=1" h="ID=SERP,5">影之刃零 <strong>破军</strong>获取位置</a></h2>
<div class="b_caption"><p class="b_lineclamp2">庞镇群架路口打赢后奖励破军武器&ensp;…</p></div></li>
<li class="b_algo"><h2><a href="https://www.gamersky.com/handbook/1.shtml">破军武器图鉴</a></h2>
<div class="b_caption"><p>破军：重武器。</p></div></li>
<li class="b_ans"><h2>相关搜索</h2></li>
</ol></body></html>""" % base64.urlsafe_b64encode(b"https://www.bilibili.com/read/cv1").decode().rstrip("=")


def test_parse_bing():
    hits = parse_bing(BING_HTML)
    assert len(hits) == 2, hits
    assert hits[0]["title"] == "影之刃零 破军获取位置"
    assert hits[0]["url"] == "https://www.bilibili.com/read/cv1", hits[0]["url"]
    assert "奖励破军武器" in hits[0]["snippet"]
    assert hits[1]["url"].startswith("https://www.gamersky.com")


def test_bing_backend_used_first():
    w = WebGuides(backend="bing,auto")
    called = []
    w._baidu = lambda q: called.append(("baidu", q)) or []   # 百度没结果才用必应
    w._bing = lambda q: called.append(("bing", q)) or [{"title": "t", "url": "", "snippet": "s"}]
    w._ddgs = lambda q, b: called.append(("ddgs", b)) or []
    hits = w._search("破军在哪")
    assert called == [("baidu", "影之刃零 破军 在哪"), ("bing", "影之刃零 破军 在哪")] and hits[0]["snippet"] == "s"
    # 必应没结果才退到 ddgs，而且不再把 bing 传给 ddgs
    called.clear()
    w._bing = lambda q: called.append(("bing", q)) or []
    w._search("破军在哪")
    assert called[-1] == ("ddgs", "auto")


def test_force_skips_backoff():
    import time
    w = WebGuides()
    w._down_until = time.time() + 600
    w._search = lambda q: [{"title": "x", "url": "", "snippet": "y", "text": ""}]
    assert w.search("破军") == []
    assert w.search("破军", force=True)


class StubWeb:
    def __init__(self):
        self.queries = []

    def search(self, q, force=False):
        self.queries.append((q, force))
        return [{"title": "网页", "url": "", "snippet": "玄铁剑在庞镇", "text": ""}]


def _finder():
    f = GuideFinder({"local_dir": str(ROOT / "companion" / "guides"), "web_search": False}, ROOT / "companion")
    f.web = StubWeb()
    return f


def test_region_word_not_a_hit():
    f = _finder()
    ref, ok = f.lookup_scored("悲泣溪谷 玄铁剑在哪", web=True, ignore=("悲泣溪谷",))
    assert f.web.queries and "悲泣溪谷" not in f.web.queries[0][0], f.web.queries
    assert ok and "玄铁剑在庞镇" in ref


def test_force_web_even_if_local_found():
    f = _finder()
    f.lookup_scored("新娘阿花 怎么打", web=True)
    assert not f.web.queries, "本地查到了，平时不联网"
    f.lookup_scored("新娘阿花 怎么打", web=True, force_web=True)
    assert f.web.queries == [("新娘阿花 怎么打", True)]


def test_brain_web_ask_carries_topic():
    from test_map_names import make, settle
    b, g, spoken = make("PBZ_Xigu_WP", [])
    calls = []

    def lookup(q, web=None, ignore=(), force_web=False):
        calls.append((q, web, tuple(ignore), force_web))
        return "", False
    g.lookup_scored = lookup
    b.llm.answers = ["【平静】没查到。"] * 5
    b.user_said("破军在哪")
    settle(b)
    assert calls and "破军" in calls[-1][0] and calls[-1][2] == ("悲泣溪谷",) and not calls[-1][3], calls
    b.user_said("你去网上查一下呗，帮我查一下攻略呗")
    settle(b)
    q, web, ignore, force = calls[-1]
    assert force and web and "破军" in q, calls


def test_baidu_first_and_clean_query():
    assert WebGuides.clean_query("你刚帮我去翻破军在哪，现在翻出来了没了，快告诉我。") == "破军 在哪"
    w = WebGuides(backend="bing,auto")
    called = []
    w._baidu = lambda q: called.append(("baidu", q)) or [{"title": "破军获取方法", "url": "", "snippet": "庞镇"}]
    w._bing = lambda q: called.append(("bing", q)) or []
    assert w._search("破军在哪")[0]["title"] == "破军获取方法" and called == [("baidu", "影之刃零 破军 在哪")]


def test_parse_baidu():
    from spiritpal.guides import parse_baidu
    html = ('<div class="result c-container xpath-log new-pmd" mu="https://www.gamersky.com/handbook/2.shtml">'
            '<h3 class="t"><a href="http://www.baidu.com/link?url=x">影之刃零<em>破军</em>获取方法</a></h3>'
            '<span>庞镇前三战掉落破军</span></div>'
            '<div class="result c-container" mu="https://baike.baidu.com/item/x"><h3>百科</h3></div>')
    hits = parse_baidu(html)
    assert len(hits) == 1 and hits[0]["title"] == "影之刃零破军获取方法"
    assert hits[0]["url"].startswith("https://www.gamersky.com") and "庞镇" in hits[0]["snippet"]
