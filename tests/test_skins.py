"""形象文件：Lua 和 Python 两边解析一致、自带形象都能读、3D 模型转体素、名字防路径穿越。"""
import pathlib
import sys
import tempfile

import numpy as np
from lupa import lua54

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal import skins  # noqa: E402

L = lua54.LuaRuntime(unpack_returned_tuples=True)
L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path; FName = function(s) return s end')
Skin = L.eval('require("skin")')[0]
Body = L.eval('require("body")')[0]

# 1) 自带形象：Lua 和 Python 读出来的部件数一致，没有警告
for sid in skins.BUILTIN:
    text = (SCRIPTS / "skins" / f"{sid}.skin").read_text(encoding="utf-8")
    sk, warns = Skin.parse(text)
    assert sk is not None, sid
    assert len(warns) == 0, (sid, list(warns.values()))
    py = skins.parse(text)
    assert len(sk.parts) == len(py.parts) and len(py.parts) >= 8, sid
    assert py.name == sk.name, sid
    if sid != "sword":
        assert sk.hasWings, sid
    print(f"{sid:8s} {py.name} 部件 {len(py.parts)}")
# 阿萤的文件和 body.lua 内置的一致
ay = skins.parse((SCRIPTS / "skins/ayin.skin").read_text(encoding="utf-8"))
assert len(ay.parts) == len(Body.PARTS)

# 2) 铰链：根部不动、中心在根部沿本地 +Z 半个长度处（Lua 与 Python 一致）
d = L.eval('{ loc = {0, 2, 2}, scale = {0.16, 0.012, 0.26} }')
for roll in (72, 30, 110):
    c = Body.hingeCenter(d, 0, 0, roll)
    R = skins._rot(0, 0, roll)
    pc = np.array([0, 2, 2]) + R @ np.array([0, 0, 13])
    assert np.allclose([c.X, c.Y, c.Z], pc, atol=1e-6), (roll, c.X, c.Y, c.Z, pc)

# 3) 名字防路径穿越
for bad in ("../x", "a/b", "a\\b", "", "a.b", "x" * 80):
    assert Skin.safeName(bad) is None, bad
assert Skin.safeName("我的_model-1") == "我的_model-1"

# 4) 坏文件不崩：乱写的行跳过，完全没内容返回 nil
sk, warns = Skin.parse("name 坏\npart a sphere\ncolor x 1 2\nv c1 1 2\n")
assert sk is None
sk, warns = Skin.parse("part a sphere body 0 0 0 0 0 0 0.1 0.1 0.1 notaflag\n")
assert sk is not None and len(sk.parts) == 1

# 5) 3D 模型 → 体素：造一个 Y 朝上、面朝 +Z 的测试模型（白身体 + 前面一个橙色鼻子）
import trimesh  # noqa: E402

tmp = pathlib.Path(tempfile.mkdtemp())
body = trimesh.creation.icosphere(3, 0.5)
body.visual.vertex_colors = np.tile([240, 240, 250, 255], (len(body.vertices), 1))
nose = trimesh.creation.icosphere(2, 0.12).apply_translation([0, 0, 0.5])
nose.visual.vertex_colors = np.tile([250, 140, 30, 255], (len(nose.vertices), 1))
glb = tmp / "ball.glb"
trimesh.Scene([body, nose]).export(glb)
s = skins.voxelize(glb, height_cm=30, name="测试球")
assert 100 < s.voxel_count <= skins.DEFAULT_VOXEL_BUDGET, s.voxel_count
assert len(s.colors) >= 2
# 鼻子（橙色）应该转到了 +X（游戏里的正前方）
orange = min(s.colors, key=lambda k: np.linalg.norm(np.array(s.colors[k]) - [0.98, 0.55, 0.12]))
assert s.voxels[orange][:, 0].mean() > 3, s.voxels[orange][:, 0].mean()
txt = skins.dumps(s)
sk, warns = Skin.parse(txt)
assert sk.voxel.count == s.voxel_count, (sk.voxel.count, s.voxel_count)
assert abs(sk.voxel.size - s.voxel_size) < 1e-6
# 同样的文件 VRM 后缀也能读（VRM 本质是 glb）
vrm = tmp / "ball.vrm"
vrm.write_bytes(glb.read_bytes())
assert skins.voxelize(vrm, height_cm=30).voxel_count == s.voxel_count
# VRM 0.x（扩展名 VRM）面朝 -Z：自动转 180°，鼻子还是朝 +X
import json, struct
def make_vrm0(src, dst):
    b = src.read_bytes()
    n = struct.unpack("<I", b[12:16])[0]
    js = json.loads(b[20:20 + n])
    js["extensionsUsed"] = ["VRM"]
    for node in js.get("nodes", []):   # 把模型整个转 180°（面朝 -Z）
        node["rotation"] = [0, 1, 0, 0]
    nj = json.dumps(js).encode()
    nj += b" " * ((4 - len(nj) % 4) % 4)
    rest = b[20 + n:]
    out = b[:12] + struct.pack("<I", len(nj)) + b"JSON" + nj + rest
    out = out[:8] + struct.pack("<I", len(out)) + out[12:]
    dst.write_bytes(out)
vrm0 = tmp / "old.vrm"
make_vrm0(glb, vrm0)
s0 = skins.voxelize(vrm0, height_cm=30)
o0 = min(s0.colors, key=lambda k: np.linalg.norm(np.array(s0.colors[k]) - [0.98, 0.55, 0.12]))
assert s0.voxels[o0][:, 0].mean() > 3, s0.voxels[o0][:, 0].mean()
# FBX 给出中文提示
try:
    skins.voxelize(tmp / "x.fbx")
    raise AssertionError("fbx 应该报错")
except skins.ImportErrorCN as e:
    assert "Blender" in str(e)
# 预览能渲染
img = skins.render(skins.parse(txt), 120)
assert img.shape == (120, 120, 3) and img.std() > 5
print(f"体素：{s.voxel_count} 个方块，边长 {s.voxel_size}cm，{len(s.colors)} 种颜色")
print("PASS skins")

# 6) 命令行工具：预览和转换（给 AI 助手用）
import subprocess  # noqa: E402
env = dict(__import__("os").environ, QT_QPA_PLATFORM="offscreen")
out = tmp / "p.png"
r = subprocess.run([sys.executable, "-m", "spiritpal", "--preview-skin", "sparrow", str(out)],
                   cwd=ROOT / "companion", env=env, capture_output=True, text=True, timeout=120)
assert r.returncode == 0 and out.exists() and out.stat().st_size > 5000, r.stdout + r.stderr
r = subprocess.run([sys.executable, "-m", "spiritpal", "--voxelize", str(glb), str(tmp / "b.skin")],
                   cwd=ROOT / "companion", env=env, capture_output=True, text=True, timeout=120)
assert r.returncode == 0 and (tmp / "b.skin").exists(), r.stdout + r.stderr
print("PASS skin tools")
