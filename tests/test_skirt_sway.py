"""实机复盘：裙子像个固定的钟，走动、飞行时基本不动。平时再叠一层整条裙子像钟摆一样的慢摆：
左边的片往外时右边的往里；SkirtSwayDeg = 0 时和原来一样。"""
import math
import pathlib
from lupa import lua54

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def angles(sway):
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
    L.execute(f'''M = require("uebuddy")
    function th(i, t)
      local f = {{ kind = "skirt", i = i, a = 2 * math.pi * i / 8 }}
      local q = M.flowQuat(f, t, 1, nil, {{ lift = 0, skirtSway = {sway} }})
      local s = math.sqrt(q.X * q.X + q.Y * q.Y)
      local sign = (q.X * math.sin(f.a) + q.Y * math.cos(f.a)) >= 0 and 1 or -1
      return sign * 2 * math.deg(math.asin(math.min(1, s)))
    end''')
    left = [L.eval(f"th(2, {t / 10})") for t in range(0, 300)]
    right = [L.eval(f"th(6, {t / 10})") for t in range(0, 300)]
    return left, right


def test_whole_skirt_sways_side_to_side():
    l0, r0 = angles(0)
    l1, r1 = angles(3)
    assert max(map(abs, l0)) <= 3.6 and max(map(abs, l1)) > 5, "原来最多 3.5°，加了钟摆后更大"
    # 左右两片的钟摆部分方向相反
    dl = [a - b for a, b in zip(l1, l0)]
    dr = [a - b for a, b in zip(r1, r0)]
    corr = sum(a * b for a, b in zip(dl, dr))
    assert corr < 0
    assert max(map(abs, dl)) <= 3.0 * 1.71
