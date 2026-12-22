"""大模型跑在 NPU 时，事件台词不过质检：回什么就说什么（NPU 时质检老拦）。"""
import sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "companion"))
from test_lines import ScriptLLM, make_brain

# 平时：太短的句子会被拦下重来
llm = ScriptLLM(["挑战", "好的"])
brain, _ = make_brain(llm)
assert brain._gen_line([{"role": "user", "content": "x"}], {0, 1}) == ""
assert len(llm.calls) == 2

# NPU：同样的句子直接放行，只问一次
llm = ScriptLLM(["挑战"])
llm.provider = "npu"
brain, _ = make_brain(llm)
assert brain._gen_line([{"role": "user", "content": "x"}], {0, 1}) == "挑战"
assert len(llm.calls) == 1

# NPU：乱报数字也放行
llm = ScriptLLM(["你已经死了 99 次了"])
llm.provider = "npu"
brain, _ = make_brain(llm)
assert brain._gen_line([{"role": "user", "content": "x"}], {0, 1}) == "你已经死了 99 次了"

# NPU：什么都没回还是不说
llm = ScriptLLM([""])
llm.provider = "npu"
brain, _ = make_brain(llm)
assert brain._gen_line([{"role": "user", "content": "x"}], {0, 1}) == ""
print("PASS npu no qc")

# 聊天边说边拦的几道：重复的、编了名字的、查不到攻略还给打法的，NPU 时都照说
def run(provider, sent, **st):
    llm = ScriptLLM([]); llm.provider = provider
    brain, _ = make_brain(llm)
    said = []
    brain.speaker.say = lambda t, e=None: said.append(t)
    brain.history.append({"role": "assistant", "content": "仆人你今天又在这块石头前面站了好久了。"})
    state = {"count": 0, "limit": 3, "said": [], "dedupe": True, **st}
    brain._say_limited(sent, None, state)
    return said

fake = "血煞魔君就在前面等你。"
rep = "仆人你今天又在这块石头前面站了好久了。"
adv = "一般要看准前摇再出刀。"
assert run("ollama", fake) == [] and run("npu", fake) == [fake]
assert run("ollama", rep) == [] and run("npu", rep) == [rep]
assert run("ollama", adv, nofound=True) == [] and run("npu", adv, nofound=True) == [adv]
print("PASS npu no filter in chat")

# 只剩标点的“句子”不送去念（实机 一个引号卡了 55 秒）
assert run("npu", "”") == [] and run("ollama", "……") == []
print("PASS punctuation only")
