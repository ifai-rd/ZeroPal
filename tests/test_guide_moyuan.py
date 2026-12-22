"""自带攻略里有魔渊：不联网也查得到打法和位置（实机：问了 6 次都没讲出打法）。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
sys.path.insert(0, str(ROOT / "tests"))
from spiritpal.guides import GuideFinder  # noqa: E402

if __name__ == "__main__":
    g = GuideFinder({"web_search": False}, ROOT / "companion")
    for q, want in (("魔渊怎么打", "巨剑"), ("魔渊在哪", "龙柱")):
        ref, sure = g.lookup_scored(q)
        assert sure and want in ref, (q, sure, ref[:200])
    # 站在别的区域问：区域名不能把别的 Boss 的打法排到前面
    from test_character_card import make_brain
    from test_no_empty_memo import FakeLLM

    from spiritpal.config import load_persona
    from spiritpal.llm import Chunk

    b, _ = make_brain(load_persona("queen"), FakeLLM(Chunk(text="按住格挡，看见闪光再弹。", done=True), None))
    b.guides, asked = g, []
    b.map_cn = lambda code: "悲泣溪谷"
    real = b._lookup_scored
    b._lookup_scored = lambda q, **k: asked.append(real(q, **k)) or asked[-1]
    b._reply("主人，魔渊怎么打")
    assert asked and asked[0][1] and asked[0][0].startswith("【本地攻略·Boss 魔渊"), asked
    print("test_guide_moyuan OK")
