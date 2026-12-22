"""联网搜攻略搜偏了（实机：搜“魔渊怎么打”回来的是电影《影》）：不是这个游戏的不要。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal.guides import WebGuides  # noqa: E402

FILM = {"title": "影（2018年张艺谋执导的武侠动作电影）", "url": "https://a", "snippet": "讲述替身的故事", "text": ""}
GAME = {"title": "《影之刃零》魔渊BOSS位置及打法", "url": "https://b", "snippet": "", "text": ""}


def run(hits):
    w = WebGuides()
    w._search = lambda q: list(hits)
    return w, w.search("魔渊 怎么打")


if __name__ == "__main__":
    assert run([FILM, GAME])[1] == [GAME]
    w, got = run([FILM])
    assert got == [] and not getattr(w, "_down_until", 0)   # 只是没搜对，下一句还能联网
    print("test_web_about_game OK")
