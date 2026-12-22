"""事件台词太短（实机 只念了“挑战”两个字）：当成没说完，重来；两次都不行就念写好的台词。"""
import sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "companion"))
from test_lines import ScriptLLM, make_brain
from spiritpal.brain import _too_short

assert _too_short("挑战")
assert not _too_short("仆人，今天手感怎么样？")
assert not _too_short("哼，发什么呆。")

llm = ScriptLLM(["挑战", "哼，仆人站着发什么呆，等本小姐请你？"])
brain, spoken = make_brain(llm)
line = brain._gen_line([{"role": "user", "content": "x"}], {0, 1})
assert line == "哼，仆人站着发什么呆，等本小姐请你？", line
assert len(llm.calls) == 2

llm = ScriptLLM(["挑战", "好的"])
brain, spoken = make_brain(llm)
assert brain._gen_line([{"role": "user", "content": "x"}], {0, 1}) == ""
print("PASS short line")
assert not _too_short("稳住！")   # 打架时的短喊照样放行
