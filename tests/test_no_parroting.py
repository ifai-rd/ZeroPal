"""她把以前的回答原样又说一遍。重复的句子不说，整段都重复就让她重说；带截图时只给最近两轮聊天。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import test_self_tune as t  # noqa: E402

OLD = "【平静】这破天赋图本喵才懒得看，你自己点点就知道了。"


def test_repeat_answer_is_redone():
    b, llm, spoken = t.make([OLD, OLD, "【平静】累了就歇会儿，本萤给你扇扇风。"])
    b.user_said("天赋怎么点")
    t.settle(b)
    assert any("天赋图" in x for x in spoken)
    spoken.clear()
    b.user_said("今天打得好累啊")              # 新问题，她却照抄旧回答
    t.settle(b)
    assert not any("天赋图" in x for x in spoken), spoken
    assert any("扇扇风" in x for x in spoken), spoken
    assert "别重复你前面说过的话" in llm.msgs[-1][-1]["content"]


def test_same_question_may_get_same_answer():
    b, llm, spoken = t.make([OLD, OLD])
    b.user_said("天赋怎么点")
    t.settle(b)
    spoken.clear()
    b.user_said("天赋怎么点")                   # 玩家自己又问了一遍：照答
    t.settle(b)
    assert any("天赋图" in x for x in spoken), spoken


def test_image_keeps_two_rounds():
    b, *_ = t.make([])
    hist = []
    for i in range(6):
        hist += [{"role": "user", "content": f"问{i}"}, {"role": "assistant", "content": f"答{i}"}]
    msgs = [{"role": "system", "content": "s"}, *hist, {"role": "user", "content": "看", "images": ["x"]}]
    out = b._trim_for_image(msgs)
    assert out[0]["role"] == "system" and len(out) == 1 + 4 + 1 and out[1]["content"] == "问4"
    # 以前看着截图说的话不给她看
    b._img_answers = ["答5"]
    msgs2 = [{"role": "system", "content": "s"}, *hist[:-2], {"role": "user", "content": "问5"},
             {"role": "assistant", "content": "答5"}, {"role": "user", "content": "看", "images": ["x"]}]
    out = b._trim_for_image(msgs2)
    assert out[-2]["content"].startswith("（这是看着之前那张截图说的") and out[-2]["content"].endswith("答5"), out
    assert len(out) == 6                                  # 聊天上下文还在
    plain = [{"role": "system", "content": "s"}, *hist, {"role": "user", "content": "嗯"}]
    assert b._trim_for_image(plain) == plain


if __name__ == "__main__":
    test_image_keeps_two_rounds()
    test_same_question_may_get_same_answer()
    test_repeat_answer_is_redone()
    print("test_no_parroting OK")
