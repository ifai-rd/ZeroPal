"""一张图 → 带颜色的 3D 模型（.glb），给“换模型”导入用。

在混元 3D 2.1 的环境里运行（只用它的“形状生成”，不需要编译贴图扩展）：
    set HY3DGEN_MODELS=C:\\ZeroPal\\models
    C:\\ZeroPal\\Hunyuan3D-2.1\\.venv\\Scripts\\python tools\\image_to_buddy.py 照片.png 输出.glb

步骤：去背景 → 混元 3D 生成形状 → 减面 → 找出模型正面对着照片的方向（比轮廓重合度）
→ 把照片颜色按正面投影涂到每个顶点（背面用最近的正面颜色）→ 存 .glb（顶点色）。
效果：形状和主要颜色像；细花纹会糊。要贴图级精细，用混元 3D 网页版导出的 .glb。
"""
import argparse
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def remove_bg(img: Image.Image) -> Image.Image:
    if img.mode == "RGBA" and np.asarray(img)[..., 3].min() < 250:
        return img
    from rembg import new_session, remove

    return remove(img.convert("RGB"), session=new_session())


def gen_shape(img: Image.Image, steps: int, octree: int, seed: int):
    root = Path(os.environ.get("HY3D_ROOT", r"C:\ZeroPal\Hunyuan3D-2.1"))
    sys.path.insert(0, str(root / "hy3dshape"))
    import torch
    from hy3dshape.pipelines import Hunyuan3DDiTFlowMatchingPipeline

    os.environ.setdefault("HY3DGEN_MODELS", r"C:\ZeroPal\models")
    pipe = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained("Hunyuan3D-2.1")
    g = torch.Generator(device="cuda").manual_seed(seed)
    mesh = pipe(image=img, num_inference_steps=steps, octree_resolution=octree, generator=g)[0]
    del pipe
    torch.cuda.empty_cache()
    return mesh


def simplify(mesh, faces: int):
    import pymeshlab

    ms = pymeshlab.MeshSet()
    ms.add_mesh(pymeshlab.Mesh(mesh.vertices, mesh.faces))
    ms.meshing_remove_duplicate_vertices()
    ms.meshing_remove_unreferenced_vertices()
    if len(mesh.faces) > faces:
        ms.meshing_decimation_quadric_edge_collapse(targetfacenum=faces, preservenormal=True, preservetopology=True)
    m = ms.current_mesh()
    import trimesh

    return trimesh.Trimesh(m.vertex_matrix(), m.face_matrix(), process=True)


VIEWS = {  # 名字: (横轴, 竖轴, 朝相机的轴) —— 模型坐标 Y 朝上
    "+z": (np.array([1, 0, 0]), np.array([0, 1, 0]), np.array([0, 0, 1])),
    "-z": (np.array([-1, 0, 0]), np.array([0, 1, 0]), np.array([0, 0, -1])),
    "+x": (np.array([0, 0, -1]), np.array([0, 1, 0]), np.array([1, 0, 0])),
    "-x": (np.array([0, 0, 1]), np.array([0, 1, 0]), np.array([-1, 0, 0])),
}


def fit(points2d, bbox):
    """把模型投影的外框对齐到照片里物体的外框，返回像素坐标。"""
    lo, hi = points2d.min(0), points2d.max(0)
    x0, y0, x1, y1 = bbox
    s = min((x1 - x0) / max(hi[0] - lo[0], 1e-6), (y1 - y0) / max(hi[1] - lo[1], 1e-6))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    mid = (lo + hi) / 2
    px = cx + (points2d[:, 0] - mid[0]) * s
    py = cy - (points2d[:, 1] - mid[1]) * s
    return np.stack([px, py], 1)


def best_view(mesh, alpha):
    h, w = alpha.shape
    ys, xs = np.nonzero(alpha > 128)
    bbox = (xs.min(), ys.min(), xs.max(), ys.max())
    best = None
    for name, (u, v, n) in VIEWS.items():
        p2 = fit(np.stack([mesh.vertices @ u, mesh.vertices @ v], 1), bbox)
        # 用面中心画出轮廓，和照片轮廓比重合度；正面/背面轮廓一样，再看左右是否镜像
        sil = np.zeros_like(alpha, dtype=bool)
        xi = np.clip(p2[:, 0].astype(int), 0, w - 1)
        yi = np.clip(p2[:, 1].astype(int), 0, h - 1)
        sil[yi, xi] = True
        iou_like = (sil & (alpha > 128)).sum() / max(sil.sum(), 1)
        # 左右镜像分数：顶点投到 alpha 里的比例对 +z/-z 一样，用颜色区分不了时取 +z
        score = iou_like + (0.01 if name == "+z" else 0)
        if best is None or score > best[0]:
            best = (score, name, p2)
    return best[1], best[2], bbox


def paint(mesh, rgba: np.ndarray):
    import trimesh

    alpha = rgba[..., 3]
    view, p2, bbox = best_view(mesh, alpha)
    u, v, n = VIEWS[view]
    h, w = alpha.shape
    xi = np.clip(np.round(p2[:, 0]).astype(int), 0, w - 1)
    yi = np.clip(np.round(p2[:, 1]).astype(int), 0, h - 1)
    col = rgba[yi, xi, :3].astype(np.float32)
    ok = alpha[yi, xi] > 128
    normals = mesh.vertex_normals
    front = normals @ n > -0.2
    good = ok & front
    # 背面和照片外的点：取离它最近的“好”顶点的颜色（背面一般和正面同色系）
    if good.sum() and (~good).sum():
        from scipy.spatial import cKDTree

        tree = cKDTree(mesh.vertices[good])
        _, idx = tree.query(mesh.vertices[~good])
        col[~good] = col[good][idx]
    # 稍微压暗背面，免得整只一片平
    col[~front] *= 0.88
    rgba_v = np.concatenate([np.clip(col, 0, 255), np.full((len(col), 1), 255)], 1).astype(np.uint8)
    mesh.visual = trimesh.visual.ColorVisuals(mesh, vertex_colors=rgba_v)
    return view


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("out")
    ap.add_argument("--faces", type=int, default=20000, help="减面目标（导入游戏时还会再简化到 6000 以内）")
    ap.add_argument("--steps", type=int, default=30)
    ap.add_argument("--octree", type=int, default=256)
    ap.add_argument("--seed", type=int, default=1234)
    a = ap.parse_args()
    t0 = time.time()
    img = remove_bg(Image.open(a.image))
    img.save(Path(a.out).with_suffix(".nobg.png"))
    log("去背景完成")
    mesh = gen_shape(img, a.steps, a.octree, a.seed)
    log(f"形状生成完成：{len(mesh.vertices)} 顶点 {len(mesh.faces)} 面")
    mesh = simplify(mesh, a.faces)
    log(f"减面到 {len(mesh.faces)} 面")
    view = paint(mesh, np.asarray(img.convert("RGBA")))
    log(f"上色完成（正面方向 {view}）")
    mesh.export(a.out)
    log(f"写好了 {a.out}，共 {time.time() - t0:.0f} 秒")


if __name__ == "__main__":
    main()
