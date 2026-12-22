"""高清模型烘明暗：游戏里用不受光照的材质，导入时把“上亮下暗”和整体压暗画进贴图（实机：直接贴像在发光）。"""
import pathlib
import sys
import time

import numpy as np
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal import skins  # noqa: E402


def test_up_bright_down_dark():
    img = Image.new("RGB", (64, 32), (200, 200, 200))
    # 左半张贴给朝上的面（z=10），右半张贴给朝下的面（z=-10）
    V = np.array([[0, 0, 10], [1, 0, 10], [0, 1, 10], [0, 0, -10], [1, 0, -10], [0, 1, -10]], float)
    N = np.array([[0, 0, 1]] * 3 + [[0, 0, -1]] * 3, float)
    UV = np.array([[0, 0], [0.5, 0], [0, 1], [0.5, 0], [1, 0], [0.5, 1]], float)
    F = np.array([[0, 1, 2], [3, 4, 5]])
    out = np.asarray(skins.bake_shading(img, [(V, N, UV, F)], -10, 10), dtype=float)
    top = out[4:12, 2:8].mean()
    bottom = out[4:12, 34:40].mean()
    print(f"朝上 {top:.0f}，朝下 {bottom:.0f}（原色 200）")
    assert top > bottom + 40, "上面要比下面亮"
    assert top <= 200 * skins.BAKE_MAX + 1, "整体压暗"
    assert bottom >= 200 * skins.BAKE_MAX * skins.BAKE_AMBIENT * 0.85 * min(skins.BAKE_TINT) - 1, "背光面也不要太黑"
    # 没被面用到的空隙用平均亮度，不会是黑的
    gap = out[28:31, 60:63].mean()
    assert gap > 50


def test_speed_real_size():
    import trimesh
    m = trimesh.creation.uv_sphere(count=[64, 72])          # 约 9000 个三角形，和实机的小动物模型差不多
    uv = np.stack([np.arctan2(m.vertices[:, 1], m.vertices[:, 0]) / (2 * np.pi) + 0.5,
                   np.arccos(np.clip(m.vertices[:, 2] / np.linalg.norm(m.vertices, axis=1), -1, 1)) / np.pi], 1)
    img = Image.new("RGB", (1024, 1024), (180, 180, 220))
    t0 = time.time()
    out = skins.bake_shading(img, [(np.asarray(m.vertices) * 20, np.asarray(m.vertex_normals), uv, np.asarray(m.faces))], -20, 20)
    dt = time.time() - t0
    print(f"{len(m.faces)} 个三角形、1024 贴图：烘明暗用时 {dt:.1f} 秒")
    assert dt < 30
    a = np.asarray(out, dtype=float)
    assert a[:40].mean() > a[-40:].mean() + 20, "球的上半（贴图上方）更亮"


if __name__ == "__main__":
    test_up_bright_down_dark()
    test_speed_real_size()
    print("PASS hd bake")
