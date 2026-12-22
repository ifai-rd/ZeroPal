"""气泡宽度兜底（实测）：她在画面右边时气泡右半边超出屏幕。按文字估宽度，再夹回屏幕里。"""
import pathlib
from lupa import lua54
ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"

L = lua54.LuaRuntime(unpack_returned_tuples=True)
L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
B = L.execute('return (require("bubble"))')
est, clamp = B.estimateWidth, B.clampBubble
w = est("哼，仆人终于来了。", 20)
print("一行 9 个中文字估宽", w)
assert 260 < w < 300
w2 = est("短\n这一行比较长一些的中文", 20)
assert w2 > est("这一行比较长一些", 20)
assert est("abc", 20) < est("中文字", 20)
# 估出来的宽度夹回屏幕：她在最右边 1900，气泡右边不超出 1920
x, _ = clamp(1900, 500, w, 60, 1920, 1080)
assert x + w / 2 <= 1920 - 12 + 0.01
print("PASS bubble width")

# 实测：靠边还是被切。原因：屏幕大小、气泡大小是二维向量（没有 Z），用 U.vec 读永远是 nil，夹边从来没生效
U = L.execute('return (require("util"))')
v2 = L.table_from({"X": 1920, "Y": 1080})
assert U.vec(v2) is None, "U.vec 要求有 Z，读不了二维向量"
r = U.vec2(v2)
assert r is not None and r.X == 1920 and r.Y == 1080
src = (SCRIPTS / "bubble.lua").read_text(encoding="utf-8")
assert "U.vec(layout:GetViewportSize" not in src and "U.vec(U.call(self.border" not in src, "屏幕大小、气泡大小要用 U.vec2 读"
print("PASS bubble vec2")

# 实测：各种“屏幕大小”接口都报 3840，可投影坐标是 2560 那一套。自己按镜头算横向比例，屏幕宽 = sx ÷ f
wf = B.widthFromFraction
cam = L.table_from({"X": 0, "Y": 0, "Z": 0})
import math
# 镜头朝 +X，视野 90°，精灵在前方 100、右边 86（f = 0.5 + 0.5*0.86 = 0.93）
wp = L.table_from({"X": 100, "Y": 86, "Z": 0})
W, f = wf(0.93 * 1280, cam, 0, 0, 90, wp)
print("自己算的屏幕宽", W, "比例", f)
assert abs(f - 0.93) < 0.001 and abs(W - 1280) < 1
# 镜头转 90°（朝 +Y），精灵在镜头左边
wp2 = L.table_from({"X": 50, "Y": 100, "Z": 0})
W2, f2 = wf(0.25 * 1280, cam, 90, 0, 90, wp2)
assert abs(f2 - 0.25) < 0.001 and abs(W2 - 1280) < 1
# 在镜头后面、离中线太近：不算
assert wf(600, cam, 0, 0, 90, L.table_from({"X": -100, "Y": 0, "Z": 0})) is None
print("PASS bubble self-calibrate")

# 实测：近景两行长句头顶放不下，以前翻到精灵下面，压住她的脸。现在贴屏幕顶、挪到她旁边（往屏幕中间那侧）
x, y = clamp(1200, 100, 500, 140, 1920, 1080, None, 70)
assert y == 140 + 12, y
assert x + 250 <= 1200 - 70 + 0.01, "气泡右边缘要在精灵左边，不盖住她"
x2, _ = clamp(500, 100, 500, 140, 1920, 1080, None, 70)
assert x2 - 250 >= 500 + 70 - 0.01, "她在左半边时气泡放她右边"
# 放得下时不动
assert clamp(1200, 500, 500, 140, 1920, 1080, None, 70) == (1200, 500)
print("PASS bubble side")
