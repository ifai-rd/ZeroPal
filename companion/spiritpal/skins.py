"""形象（皮肤）：读写 .skin 文件、渲染预览图、把网上下载的 3D 模型转换成游戏里能用的“体素”形象。

为什么要转换：游戏 mod 没法在运行时直接读 .glb/.fbx（虚幻引擎只认打包好的资源，要装几十 GB 的 UE 编辑器才能做）。
所以导入时存两份：
  1. 高清版（export_hd）：原模型的三角形 + 贴图存成 .spm 和 .png，游戏里用“程序生成网格”直接画出来，清楚。
  2. 小方块版（voxelize）：几百个彩色小方块（像素风），高清版画不出来时游戏自动退回用它。

支持：.glb / .gltf / .vrm（VRoid 模型）/ .obj / .stl / .ply。FBX 请先用免费的 Blender 导出成 .glb。
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

MESHES = {"sphere", "cone", "cylinder", "cube"}
FLAGS = {"wingL", "wingR", "upper", "lamp", "squash", "hinge"}
MAX_VOXELS = 1500          # 和 skin.lua 保持一致
DEFAULT_VOXEL_BUDGET = 1100
IMPORT_FORMATS = (".glb", ".gltf", ".vrm", ".obj", ".stl", ".ply")
HD_NAME = re.compile(r"[A-Za-z0-9_\-\u4e00-\u9fff]{1,60}\.spm")
HD_MAX_TRIS = 60000        # 高清模型最多多少个三角形（游戏里会再画一遍反面，实际 ×2）
HD_MAX_SECTIONS = 16       # 最多几块（拆块动时每个部件一块）
HD_TEX_MAX = 1024        # 贴图最大边长（2048 太吃显存，实机显存吃到 11.5/12GB）

BUILTIN = {
    "ayin": "阿萤",
    "crane": "纸鹤",
    "lantern": "灯笼妖",
    "sword": "小剑灵",
    "sparrow": "团雀",
    "cat": "小橘",
}


@dataclass
class Part:
    name: str
    mesh: str
    color: str
    loc: tuple
    rot: tuple
    scale: tuple
    flags: list = field(default_factory=list)


@dataclass
class Skin:
    id: str = ""
    name: str = ""
    colors: dict = field(default_factory=dict)     # key -> (r, g, b)
    parts: list = field(default_factory=list)
    voxel_size: float = 0.0
    voxels: dict = field(default_factory=dict)     # key -> np.ndarray (N, 3) int
    hd: str = ""                                   # 高清模型文件名（同目录下的 .spm），游戏里优先用它，读不了再用体素

    @property
    def voxel_count(self) -> int:
        return int(sum(len(v) for v in self.voxels.values()))


def parse(text: str) -> Skin:
    s = Skin()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        w = line.split()
        k = w[0]
        try:
            if k == "name":
                s.name = line[4:].strip()
            elif k == "color" and len(w) >= 5:
                s.colors[w[1]] = tuple(max(0.0, min(1.0, float(x))) for x in w[2:5])
            elif k == "part" and len(w) >= 13 and w[2] in MESHES:
                n = [float(x) for x in w[4:13]]
                s.parts.append(Part(w[1], w[2], w[3], tuple(n[0:3]), tuple(n[3:6]), tuple(n[6:9]),
                                    [f for f in w[13:] if f in FLAGS]))
            elif k == "voxel":
                s.voxel_size = float(w[1])
            elif k == "hd" and len(w) >= 2 and HD_NAME.fullmatch(w[1]):
                s.hd = w[1]
            elif k == "v" and len(w) >= 5:
                nums = [int(float(x)) for x in w[2:]]
                arr = np.array(nums[: len(nums) // 3 * 3], dtype=int).reshape(-1, 3)
                prev = s.voxels.get(w[1])
                s.voxels[w[1]] = arr if prev is None else np.vstack([prev, arr])
        except ValueError:
            continue
    if s.voxels and not s.voxel_size:
        s.voxel_size = 2.5
    return s


def dumps(s: Skin, comment: str = "") -> str:
    out = []
    for c in comment.splitlines():
        out.append("# " + c)
    if s.name:
        out.append(f"name {s.name}")
    for k, c in s.colors.items():
        out.append(f"color {k} " + " ".join(f"{x:.3f}" for x in c))
    for p in s.parts:
        f = lambda t: " ".join(f"{x:g}" for x in t)
        out.append(" ".join(["part", p.name, p.mesh, p.color, f(p.loc), "", f(p.rot), "", f(p.scale)] + p.flags).rstrip())
    if s.hd:
        out.append(f"hd {s.hd}")
    if s.voxels:
        out.append(f"voxel {s.voxel_size:g}")
        for k, arr in s.voxels.items():
            flat = [str(int(x)) for x in np.asarray(arr).reshape(-1)]
            for i in range(0, len(flat), 60):   # 每行 20 个方块
                out.append(f"v {k} " + " ".join(flat[i:i + 60]))
    return "\n".join(out) + "\n"


def safe_id(name: str) -> str:
    """文件名：只留字母数字、下划线、横线和中文。"""
    t = re.sub(r"[^\w\-一-鿿]", "_", name.strip())[:40].strip("_")
    return t or "model"


def file_id(name: str) -> str:
    """导入形象用的文件名：只用英文字母、数字、下划线。
    游戏里的 Lua 在 Windows 上按本地编码开文件，中文文件名可能打不开（.skin、.spm、贴图都是），
    所以名字不是纯英文时改用“时间_短哈希”，中文名字照样写在 .skin 的 name 行里显示。"""
    import hashlib
    import time

    t = safe_id(name)
    if re.fullmatch(r"[A-Za-z0-9_\-]{1,40}", t):
        return t
    h = hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    return time.strftime("%Y%m%d%H%M%S") + "_" + h


# ---------------------------------------------------------------- 找形象文件
def skin_dirs(mod_dir: Path | None) -> list[Path]:
    """自带形象在仓库/mod 的 Scripts/skins，导入的在 runtime/skins。"""
    dirs = []
    if mod_dir:
        dirs += [Path(mod_dir) / "runtime" / "skins", Path(mod_dir) / "Scripts" / "skins"]
    repo = Path(__file__).resolve().parents[2] / "game-mod" / "ue4ss" / "Mods" / "SpiritPal" / "Scripts" / "skins"
    dirs.append(repo)
    return dirs


def list_skins(mod_dir: Path | None) -> list[tuple[str, str, Path]]:
    """[(id, 显示名, 路径)]，自带的排前面，同名以 runtime 里的为准。"""
    found: dict[str, tuple[str, Path]] = {}
    for d in reversed(skin_dirs(mod_dir)):
        if d.is_dir():
            for p in sorted(d.glob("*.skin")):
                try:
                    nm = parse(p.read_text(encoding="utf-8", errors="ignore")).name or p.stem
                except OSError:
                    continue
                found[p.stem] = (nm, p)
    order = [k for k in BUILTIN if k in found] + sorted(k for k in found if k not in BUILTIN)
    return [(k, found[k][0], found[k][1]) for k in order]


def load(skin_id: str, mod_dir: Path | None) -> Skin | None:
    for d in skin_dirs(mod_dir):
        p = d / f"{skin_id}.skin"
        if p.exists():
            s = parse(p.read_text(encoding="utf-8", errors="ignore"))
            s.id = skin_id
            return s
    return None


# ---------------------------------------------------------------- 预览渲染（纯 numpy，不需要显卡）
def _rot(pitch, yaw, roll):
    """虚幻的旋转：先绕 X 滚转（+Y 往下），再绕 Y 俯仰（机头抬起），再绕 Z 偏航（+X 转向 +Y）。"""
    r, p, y = map(math.radians, (roll, pitch, yaw))
    rx = np.array([[1, 0, 0], [0, math.cos(r), math.sin(r)], [0, -math.sin(r), math.cos(r)]])
    ry = np.array([[math.cos(p), 0, -math.sin(p)], [0, 1, 0], [math.sin(p), 0, math.cos(p)]])
    rz = np.array([[math.cos(y), -math.sin(y), 0], [math.sin(y), math.cos(y), 0], [0, 0, 1]])
    return rz @ ry @ rx


def _unit_surface(mesh: str, n: int = 90):
    """单位形状（直径 1）表面采样点和法线。"""
    u, v = np.meshgrid(np.linspace(0, 2 * np.pi, n), np.linspace(0, np.pi, n // 2))
    u, v = u.ravel(), v.ravel()
    if mesh == "sphere":
        pts = np.stack([np.cos(u) * np.sin(v), np.sin(u) * np.sin(v), np.cos(v)], 1) * 0.5
        nrm = pts * 2
    elif mesh == "cone":
        h = v / np.pi
        rr = (1 - h) * 0.5
        pts = np.stack([np.cos(u) * rr, np.sin(u) * rr, h - 0.5], 1)
        nrm = np.stack([np.cos(u), np.sin(u), np.full_like(u, 0.5)], 1)
        cap_r = np.sqrt(np.random.default_rng(1).random(len(u))) * 0.5
        cap = np.stack([np.cos(u * 3.1) * cap_r, np.sin(u * 3.1) * cap_r, np.full_like(u, -0.5)], 1)
        pts, nrm = np.vstack([pts, cap]), np.vstack([nrm, np.tile([0, 0, -1.0], (len(u), 1))])
    elif mesh == "cylinder":
        h = v / np.pi - 0.5
        pts = np.stack([np.cos(u) * 0.5, np.sin(u) * 0.5, h], 1)
        nrm = np.stack([np.cos(u), np.sin(u), np.zeros_like(u)], 1)
        rr = np.sqrt(np.random.default_rng(2).random(len(u))) * 0.5
        for zz in (-0.5, 0.5):
            cap = np.stack([np.cos(u * 3.1) * rr, np.sin(u * 3.1) * rr, np.full_like(u, zz)], 1)
            pts, nrm = np.vstack([pts, cap]), np.vstack([nrm, np.tile([0, 0, np.sign(zz)], (len(u), 1))])
    else:  # cube
        g = np.linspace(-0.5, 0.5, n // 2)
        a, b = np.meshgrid(g, g)
        a, b = a.ravel(), b.ravel()
        faces, norms = [], []
        for axis in range(3):
            for sgn in (-0.5, 0.5):
                f = np.zeros((len(a), 3))
                f[:, axis] = sgn
                f[:, (axis + 1) % 3] = a
                f[:, (axis + 2) % 3] = b
                nn = np.zeros(3)
                nn[axis] = np.sign(sgn)
                faces.append(f)
                norms.append(np.tile(nn, (len(a), 1)))
        pts, nrm = np.vstack(faces), np.vstack(norms)
    nrm = nrm / (np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9)
    return pts, nrm


def _gather(s: Skin, colors: dict | None, wing_deg: float):
    cols = dict(s.colors)
    if colors:
        cols.update(colors)
    P, N, C = [], [], []
    for p in s.parts:
        up, un = _unit_surface(p.mesh)
        sc = np.array(p.scale) * 100.0
        roll = p.rot[2]
        if "wingL" in p.flags or "wingR" in p.flags:
            sign = -1 if "wingL" in p.flags else 1
            roll += sign * wing_deg * (1 if "upper" in p.flags else 0.75)
        R = _rot(p.rot[0], p.rot[1], roll)
        center = np.array(p.loc, dtype=float)
        if "hinge" in p.flags:   # loc 是根部（本地 -Z 端）
            center = center + R @ np.array([0, 0, sc[2] / 2])
        pts = (R @ (up * sc).T).T + center
        nrm = (R @ (un / np.where(sc == 0, 1, sc)).T).T
        nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9
        P.append(pts)
        N.append(nrm)
        C.append(np.tile(cols.get(p.color, (0.8, 0.8, 0.8)), (len(pts), 1)))
    if s.voxels:
        up, un = _unit_surface("cube", 16)
        for k, arr in s.voxels.items():
            arr = np.asarray(arr, dtype=float)
            if not len(arr):
                continue
            pts = (arr[:, None, :] + up[None, :, :]) * s.voxel_size
            P.append(pts.reshape(-1, 3))
            N.append(np.tile(un, (len(arr), 1)))
            C.append(np.tile(cols.get(k, (0.8, 0.8, 0.8)), (len(arr) * len(up), 1)))
    if not P:
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 3))
    return np.vstack(P), np.vstack(N), np.vstack(C)


def render(s: Skin, size: int = 320, azim: float = 30.0, elev: float = 12.0, colors: dict | None = None,
           wing_deg: float = 18.0, bg=(0.10, 0.10, 0.12)) -> np.ndarray:
    """返回 size×size×3 的 uint8 图（正交投影 + 简单光照 + 深度缓冲）。"""
    P, N, C = _gather(s, colors, wing_deg)
    img = np.ones((size, size, 3)) * np.array(bg)
    if not len(P):
        return (img * 255).astype(np.uint8)
    # 镜头从前方（+X）偏 azim 度看过来
    a, e = math.radians(azim), math.radians(elev)
    view = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])   # 指向镜头
    right = np.array([math.sin(a), -math.cos(a), 0.0])   # 从正面看，精灵的右手（+Y）在画面左边
    up = np.cross(right, view)
    x, y, d = P @ right, P @ up, P @ view
    span = max(np.ptp(x), np.ptp(y), 1e-3) * 1.15
    cx, cy = (x.max() + x.min()) / 2, (y.max() + y.min()) / 2
    px = ((x - cx) / span + 0.5) * (size - 1)
    py = (0.5 - (y - cy) / span) * (size - 1)
    light = np.array([0.5, -0.3, 0.8])
    light /= np.linalg.norm(light)
    lam = np.clip(N @ light, 0, 1) * 0.65 + np.clip(N @ view, 0, 1) * 0.15 + 0.3
    col = np.clip(C * lam[:, None], 0, 1)
    zbuf = np.full((size, size), -1e9)
    r = max(1, size // 160)
    order = np.argsort(d)
    ix, iy = px[order].astype(int), py[order].astype(int)
    dd, cc = d[order], col[order]
    for ox in range(-r, r + 1):
        for oy in range(-r, r + 1):
            xx, yy = ix + ox, iy + oy
            ok = (xx >= 0) & (xx < size) & (yy >= 0) & (yy < size)
            xx, yy, d2, c2 = xx[ok], yy[ok], dd[ok], cc[ok]
            # 按深度从远到近写入，近的覆盖远的
            closer = d2 > zbuf[yy, xx] - 1e-6
            img[yy[closer], xx[closer]] = c2[closer]
            zbuf[yy[closer], xx[closer]] = np.maximum(zbuf[yy[closer], xx[closer]], d2[closer])
    return (np.clip(img, 0, 1) * 255).astype(np.uint8)


def save_png(arr: np.ndarray, path: Path) -> None:
    try:
        from PIL import Image

        Image.fromarray(np.ascontiguousarray(arr)).save(str(path))
        return
    except ImportError:
        pass
    from PySide6.QtGui import QImage

    h, w, _ = arr.shape
    img = QImage(np.ascontiguousarray(arr).data, w, h, 3 * w, QImage.Format_RGB888)
    img.copy().save(str(path))


# ---------------------------------------------------------------- 3D 模型 → 体素形象
class ImportErrorCN(Exception):
    pass


def _load_mesh(path: Path):
    try:
        import trimesh
    except ImportError as e:
        raise ImportErrorCN("缺少 trimesh 组件，请重新运行 setup.bat") from e
    ext = path.suffix.lower()
    if ext == ".fbx":
        raise ImportErrorCN("FBX 格式不能直接用：请用免费的 Blender 打开它，再“导出 → glTF 2.0（.glb）”")
    if ext not in IMPORT_FORMATS:
        raise ImportErrorCN(f"不支持 {ext}，支持：" + " ".join(IMPORT_FORMATS))
    try:
        ft = "glb" if ext == ".vrm" else None
        if ft:
            with open(path, "rb") as f:
                scene = trimesh.load(f, file_type=ft, force="scene")
        else:
            scene = trimesh.load(str(path), force="scene")
    except Exception as e:  # noqa: BLE001
        raise ImportErrorCN(f"模型读不出来：{e}") from e
    meshes = []
    for name, geom in getattr(scene, "geometry", {}).items():
        if not hasattr(geom, "faces") or len(geom.faces) == 0:
            continue
        try:
            nodes = scene.graph.geometry_nodes.get(name, [])
            for node in nodes or [None]:
                g = geom.copy()
                g.metadata["spm_name"] = str(node or name)
                if node is not None:
                    tf, _ = scene.graph[node]
                    g.apply_transform(tf)
                    g.metadata["spm_origin"] = np.asarray(tf, dtype=np.float64)[:3, 3].copy()   # Blender 里物体的原点
                meshes.append(g)
        except Exception:  # noqa: BLE001
            g = geom.copy()
            g.metadata["spm_name"] = str(name)
            meshes.append(g)
    if not meshes:
        raise ImportErrorCN("模型里没有找到网格（可能是空文件或只有骨骼/动画）")
    return meshes


def _glb_extensions(path: Path) -> list[str]:
    """读 .glb/.vrm 文件头里的 glTF JSON，返回用到的扩展名（用来区分 VRM 0.x 和 1.0）。"""
    import json
    import struct

    try:
        with open(path, "rb") as f:
            head = f.read(20)
            if head[:4] != b"glTF":
                return []
            n = struct.unpack("<I", head[12:16])[0]
            return list(json.loads(f.read(n)).get("extensionsUsed") or [])
    except (OSError, ValueError, struct.error):
        return []


def _vertex_colors(m) -> np.ndarray:
    """每个顶点的颜色（0~1）。有贴图就按贴图取色，没有就用材质颜色，再没有就灰色。"""
    n = len(m.vertices)
    vis = getattr(m, "visual", None)
    try:
        if vis is not None and vis.kind == "texture":
            cv = vis.to_color()
            vc = np.asarray(cv.vertex_colors, dtype=float)[:, :3] / 255.0
            if len(vc) == n:
                return vc
        if vis is not None and vis.kind == "vertex":
            vc = np.asarray(vis.vertex_colors, dtype=float)[:, :3] / 255.0
            if len(vc) == n:
                return vc
        if vis is not None and vis.kind == "face":
            fc = np.asarray(vis.face_colors, dtype=float)[:, :3] / 255.0
            vc = np.zeros((n, 3))
            cnt = np.zeros(n)
            for i in range(3):
                np.add.at(vc, m.faces[:, i], fc)
                np.add.at(cnt, m.faces[:, i], 1)
            return vc / np.maximum(cnt, 1)[:, None]
        mat = getattr(vis, "material", None)
        base = getattr(mat, "baseColorFactor", None)
        if base is None:
            base = getattr(mat, "main_color", None)
        if base is not None:
            b = np.asarray(base, dtype=float)[:3]
            if b.max() > 1:
                b = b / 255.0
            return np.tile(b, (n, 1))
    except Exception:  # noqa: BLE001
        pass
    return np.tile([0.75, 0.75, 0.78], (n, 1))


def _kmeans(cols: np.ndarray, k: int, iters: int = 12) -> tuple[np.ndarray, np.ndarray]:
    k = max(1, min(k, len(cols)))
    rng = np.random.default_rng(0)
    # 初始中心：按亮度排序后均匀取，结果稳定
    lum = cols @ np.array([0.3, 0.59, 0.11])
    centers = cols[np.argsort(lum)[np.linspace(0, len(cols) - 1, k).astype(int)]].copy()
    for _ in range(iters):
        d = ((cols[:, None, :] - centers[None, :, :]) ** 2).sum(-1)
        lab = d.argmin(1)
        for j in range(k):
            pts = cols[lab == j]
            centers[j] = pts.mean(0) if len(pts) else cols[rng.integers(len(cols))]
    d = ((cols[:, None, :] - centers[None, :, :]) ** 2).sum(-1)
    return centers, d.argmin(1)


def voxelize(path: Path, height_cm: float = 42.0, budget: int = DEFAULT_VOXEL_BUDGET, n_colors: int = 8,
             yaw_deg: float = 0.0, up_axis: str = "y", name: str = "") -> Skin:
    """把 3D 模型转成体素形象。height_cm：在游戏里的高度；budget：最多多少个方块。"""
    path = Path(path)
    meshes = _load_mesh(path)
    import trimesh

    combo = trimesh.util.concatenate(meshes)
    cols = np.vstack([_vertex_colors(m) for m in meshes])
    V = np.asarray(combo.vertices, dtype=float)
    # glTF/OBJ 一般 Y 朝上、面朝 +Z；游戏里 Z 朝上、面朝 +X
    if up_axis == "y":
        V = np.stack([V[:, 2], V[:, 0], V[:, 1]], 1)
    # VRM 0.x 的人物面朝 -Z（和一般 glTF 相反），自动转过来；VRM 1.0 面朝 +Z 不用转
    if path.suffix.lower() in (".vrm", ".glb") and "VRM" in _glb_extensions(path):
        yaw_deg += 180
    yaw = math.radians(yaw_deg)
    R = np.array([[math.cos(yaw), -math.sin(yaw), 0], [math.sin(yaw), math.cos(yaw), 0], [0, 0, 1]])
    V = V @ R.T
    lo, hi = V.min(0), V.max(0)
    h = hi[2] - lo[2]
    if h <= 1e-9:
        raise ImportErrorCN("模型是平的（高度为 0），换一个试试")
    V = (V - np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2])) * (height_cm / h)
    combo = trimesh.Trimesh(vertices=V, faces=combo.faces, process=False)
    from scipy.spatial import cKDTree

    tree = cKDTree(V)
    # 从粗到细试分辨率，选不超过预算的最细的一档
    best = None
    for res in (40, 36, 32, 28, 25, 22, 20, 18, 16, 14, 12, 10):
        pitch = height_cm / res
        try:
            vg = combo.voxelized(pitch)
            try:
                vg = vg.fill().hollow()
            except Exception:  # noqa: BLE001
                pass
            pts = np.asarray(vg.points)
        except Exception as e:  # noqa: BLE001
            raise ImportErrorCN(f"体素化失败：{e}") from e
        if len(pts) <= budget:
            best = (pitch, pts)
            break
    if best is None:
        raise ImportErrorCN("模型太复杂，体素数量超出上限")
    pitch, pts = best
    cells = np.round(pts / pitch).astype(int)
    cells, uniq_idx = np.unique(cells, axis=0, return_index=True)
    pts = pts[uniq_idx]
    _, near = tree.query(pts)
    vcol = np.clip(cols[near], 0, 1)
    centers, lab = _kmeans(vcol, n_colors)
    s = Skin(id=safe_id(name or path.stem), name=name or path.stem)
    s.voxel_size = round(float(pitch), 3)
    for j, c in enumerate(centers):
        sel = cells[lab == j]
        if len(sel):
            key = f"c{j + 1}"
            s.colors[key] = tuple(float(x) for x in c)
            s.voxels[key] = sel
    return s


# ---------------------------------------------------------------------------
# 高清模型：不转小方块，直接把三角形和贴图交给游戏（游戏里用“程序生成网格”画出来）
#
# .spm 文件（小端二进制，skin.lua 旁边的 hdmesh.lua 负责读）：
#   "SPM2"  u32 段数
#   每段：u32 顶点数  u32 三角形数  u16 贴图文件名长度 + 文件名(utf-8)
#         u8 角色名长度 + 角色名(ascii，空＝跟着身子整体动；head / arm_l / wing_r / skirt …)  3 个 f32 关节位置
#         顶点数 × (位置 xyz（相对关节）、法线 xyz、uv)  共 8 个 f32
#         三角形数 × 3 个 u32 顶点下标
#   （旧的 "SPM1" 没有角色和关节那一行，游戏里照样能读）
# 坐标已经是游戏里的：单位 cm，x 朝前、y 朝右、z 朝上，原点在模型中心。uv 原点在贴图左上角。

def _section_texture(m):
    """返回 (PIL 图片, uv 数组或 None)。有贴图就用贴图；没有就用材质颜色做一张纯色小图。"""
    from PIL import Image

    vis = getattr(m, "visual", None)
    uv = getattr(vis, "uv", None) if vis is not None else None
    mat = getattr(vis, "material", None) if vis is not None else None
    img = None
    if uv is not None and len(uv) == len(m.vertices) and mat is not None:
        img = getattr(mat, "baseColorTexture", None) or getattr(mat, "image", None)
    if img is not None:
        img = img.convert("RGB")
        if max(img.size) > HD_TEX_MAX:
            k = HD_TEX_MAX / max(img.size)
            img = img.resize((max(1, int(img.size[0] * k)), max(1, int(img.size[1] * k))), Image.LANCZOS)
        return img, np.asarray(uv, dtype=np.float64)
    col = np.clip(_vertex_colors(m).mean(0), 0, 1)
    return Image.new("RGB", (4, 4), tuple(int(c * 255) for c in col)), None


# 拆块动：模型在 Blender 里拆成几块、按下面的名字命名，导入后每块单独摆动（方案）。
# 名字里含这些词就认成对应部件（不分大小写）；左右看名字里的 L/R、左/右，没写就看它在身体哪一边。
PART_WORDS = [
    ("wing", ("wing", "翅", "翼")),
    ("arm", ("arm", "hand", "手", "臂")),
    ("leg", ("leg", "foot", "腿", "脚")),
    ("hair", ("hair", "头发", "辫", "发")),
    ("head", ("head", "头", "脑袋")),
    ("skirt", ("skirt", "dress", "裙")),
    ("tail", ("tail", "尾")),
    ("ear", ("ear", "耳")),
]
SIDED = {"wing", "arm", "leg", "ear"}


def part_role(name: str, center_y: float = 0.0) -> str:
    """部件名 → 角色：head / arm_l / arm_r / wing_l / skirt / tail …；认不出返回 ""（跟着身子整体动）。"""
    n = (name or "").lower()
    if any(w in n for w in ("body", "torso", "身")) and not any(w in n for w in ("arm", "手", "wing", "翅")):
        return ""
    for role, words in PART_WORDS:
        if any(w in n for w in words):
            if role not in SIDED:
                return role
            if re.search(r"(^|[^a-z])(l|left)([^a-z]|$)", n.replace(".", " ").replace("_", " ")) or "左" in n:
                return role + "_l"
            if re.search(r"(^|[^a-z])(r|right)([^a-z]|$)", n.replace(".", " ").replace("_", " ")) or "右" in n:
                return role + "_r"
            return role + ("_l" if center_y < 0 else "_r")   # 游戏里 -Y 是左边
    return ""


# 烘明暗：游戏里只能用不受光照的材质（实机：受光照的游戏母材质不吃我们的贴图，整只纯白），
# 直接贴原图会像在发光。导入时按每个面的朝向算一点假光照（上面亮、下面暗）和整体压暗，画进贴图里，游戏里不多调任何接口。
BAKE_LIGHT = np.array([0.35, 0.25, 1.0]) / np.linalg.norm([0.35, 0.25, 1.0])   # 光从上方偏前偏右来
BAKE_MAX = 0.8          # 最亮的地方是原色的几成（整体压暗，抵消“发光感”）
BAKE_AMBIENT = 0.55     # 背光面还剩几成亮（试过 0.45：实机裙子成了黑色、和暗台阶混在一起）
# 调色贴近游戏：实机截图量过，场景和主角的饱和度约 0.12～0.15，原贴图约 0.43，一眼看去就像贴上去的；
# 场景整体偏暖灰（蓝通道低约 6%）。烘明暗时顺手把饱和度压下来、往场景的色调靠
BAKE_SAT = 0.65         # 饱和度留几成（实机：0.55 时头发变灰蓝、轮廓不清）
BAKE_TINT = (1.0, 0.99, 0.93)   # 往场景的暖灰色调靠一点


def grade_for_game(arr):
    """arr：H×W×3 的 float 数组（0～255）。按亮度降饱和、乘场景色调。"""
    luma = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    out = luma[:, :, None] + (arr - luma[:, :, None]) * BAKE_SAT
    return out * np.array(BAKE_TINT, dtype=np.float32)


def bake_shading(img, tris_list, zmin: float, zmax: float):
    """img：PIL 图；tris_list：[(顶点 V, 法线 N, 贴图坐标 UV（v 朝下）, 三角形 F)]。返回烘好明暗的新图。"""
    from PIL import Image

    W, H = img.size
    fac = np.zeros((H, W), dtype=np.float32)
    hit = np.zeros((H, W), dtype=bool)
    hz = max(zmax - zmin, 1e-6)
    for V, N, UV, F in tris_list:
        n = N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
        lam = np.clip(n @ BAKE_LIGHT, 0, 1)
        h = (V[:, 2] - zmin) / hz
        shade = BAKE_MAX * (BAKE_AMBIENT + (1 - BAKE_AMBIENT) * lam) * (0.85 + 0.15 * h)   # 每个顶点的亮度
        P = np.stack([UV[:, 0] * W - 0.5, UV[:, 1] * H - 0.5], 1)                          # 像素坐标
        for a, b, c in F:
            pa, pb, pc = P[a], P[b], P[c]
            x0, x1 = int(max(0, np.floor(min(pa[0], pb[0], pc[0])))), int(min(W - 1, np.ceil(max(pa[0], pb[0], pc[0]))))
            y0, y1 = int(max(0, np.floor(min(pa[1], pb[1], pc[1])))), int(min(H - 1, np.ceil(max(pa[1], pb[1], pc[1]))))
            if x1 < x0 or y1 < y0:
                continue
            den = (pb[1] - pc[1]) * (pa[0] - pc[0]) + (pc[0] - pb[0]) * (pa[1] - pc[1])
            if abs(den) < 1e-12:
                continue
            xs, ys = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
            l1 = ((pb[1] - pc[1]) * (xs - pc[0]) + (pc[0] - pb[0]) * (ys - pc[1])) / den
            l2 = ((pc[1] - pa[1]) * (xs - pc[0]) + (pa[0] - pc[0]) * (ys - pc[1])) / den
            l3 = 1 - l1 - l2
            inside = (l1 >= -0.05) & (l2 >= -0.05) & (l3 >= -0.05)   # 稍微放宽一点，接缝处不留缝
            if not inside.any():
                continue
            val = l1 * shade[a] + l2 * shade[b] + l3 * shade[c]
            yy, xx = ys[inside], xs[inside]
            fac[yy, xx] = val[inside]
            hit[yy, xx] = True
    if hit.any():
        fac[~hit] = float(fac[hit].mean())       # 没被任何面用到的地方（贴图块之间的空隙）用平均亮度
    else:
        fac[:] = BAKE_MAX * (BAKE_AMBIENT + 1) / 2
    arr = grade_for_game(np.asarray(img.convert("RGB"), dtype=np.float32)) * fac[:, :, None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def raw_texture_name(tex_name: str, swap_rb: bool = False) -> str:
    """烘明暗前的原色贴图的文件名：x_0.png → x_0_raw.png；红蓝对调的那份是 x_0_rawbgr.png
    （游戏 mod 的 hdmesh.rawName 规则相同）。"""
    suf = "_rawbgr" if swap_rb else "_raw"
    stem, dot, ext = tex_name.rpartition(".")
    return f"{stem}{suf}.{ext}" if dot else f"{tex_name}{suf}"


def lit_texture_name(tex_name: str) -> str:
    """只调色不烘明暗的贴图：x_0.png → x_0_lit.png（游戏 mod 的 uebuddy / hdmesh.charMaterial 用同样的规则）。"""
    stem, dot, ext = tex_name.rpartition(".")
    return f"{stem}_lit.{ext}" if dot else f"{tex_name}_lit"


def export_hd(path: Path, out_dir: Path, sid: str, height_cm: float = 42.0, yaw_deg: float = 0.0,
              up_axis: str = "y", bake: bool = True) -> dict:
    """把 3D 模型存成游戏能直接画的高清网格：out_dir/<sid>.spm + 贴图 <sid>_<n>.png（同一张图只存一份）。
    模型拆成了几块并按部件命名的话（见 PART_WORDS），每块记下角色和关节位置，游戏里单独摆动。
    bake：把明暗烘进贴图（游戏里用的是不受光照的材质，不烘就像在发光，实机）。返回统计信息。"""
    import hashlib
    import struct

    path, out_dir = Path(path), Path(out_dir)
    meshes = _load_mesh(path)
    tris = sum(len(m.faces) for m in meshes)
    if tris > HD_MAX_TRIS:
        raise ImportErrorCN(f"模型有 {tris} 个三角形，太多了（最多 {HD_MAX_TRIS}）。生成模型时把面数选在 5000 左右再导出")
    if len(meshes) > HD_MAX_SECTIONS:   # 块太多：只留最大的几块
        meshes = sorted(meshes, key=lambda m: -len(m.faces))[:HD_MAX_SECTIONS]
    allv = np.vstack([np.asarray(m.vertices, dtype=np.float64) for m in meshes])

    def to_game(v):
        # glTF：右手系、Y 朝上、模型面朝 +Z、模型的左手边是 +X
        # 游戏：左手系、Z 朝上、面朝 +X、右手边是 +Y
        if up_axis == "y":
            v = np.stack([v[:, 2], -v[:, 0], v[:, 1]], 1)
        return v

    yaw = yaw_deg
    if path.suffix.lower() in (".vrm", ".glb") and "VRM" in _glb_extensions(path):
        yaw += 180
    a = math.radians(yaw)
    R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    g = to_game(allv) @ R.T
    lo, hi = g.min(0), g.max(0)
    h = hi[2] - lo[2]
    if h <= 1e-9:
        raise ImportErrorCN("模型是平的（高度为 0），换一个试试")
    center = (lo + hi) / 2
    k = height_cm / h

    out_dir.mkdir(parents=True, exist_ok=True)
    gv = [(to_game(np.asarray(m.vertices, dtype=np.float64)) @ R.T - center) * k for m in meshes]
    # 身子的中心：认不出角色的那几块的中心（都认出来了就用整个模型的中心）
    roles = [part_role(m.metadata.get("spm_name", ""), float(v[:, 1].mean())) for m, v in zip(meshes, gv)]
    body = [v for v, r in zip(gv, roles) if not r]
    body_c = np.vstack(body).mean(0) if body else np.zeros(3)
    parts = [b"SPM2", struct.pack("<I", len(meshes))]
    stats = {"sections": len(meshes), "tris": 0, "verts": 0, "textured": 0, "files": [], "parts": []}
    tex_by_hash: dict[str, str] = {}
    tex_imgs: dict = {}
    bake_tris: dict = {}      # 贴图名 → [(三角形在模型里的位置、法线、uv)]，存图前烘明暗用
    for i, m in enumerate(meshes):
        img, uv = _section_texture(m)
        hsh = hashlib.sha1(img.tobytes()).hexdigest()
        tex_name = tex_by_hash.get(hsh)
        if tex_name is None:   # 拆开的几块一般共用一张贴图：只存一份，游戏里也只读一次（省显存）
            tex_name = tex_by_hash[hsh] = f"{sid}_{len(tex_by_hash)}.png"
            tex_imgs[tex_name] = img
            stats["files"].append(tex_name)
        V = gv[i]
        role = roles[i]
        pivot = np.zeros(3)
        if role:
            org = m.metadata.get("spm_origin")
            if org is not None and np.abs(org).max() > 1e-6:
                # Blender 里这块的原点（建议放在关节处：肩、翅根、脖子、腰）
                pivot = (to_game(np.asarray(org, dtype=np.float64)[None, :]) @ R.T - center)[0] * k
            else:
                # 没设原点，按部件猜关节：手、腿、裙摆、头发取最上面一截的中心（肩、胯、腰、头顶），
                # 头取最下面一截的中心（脖子），翅膀、耳朵、尾巴取离身子最近的那一截（根部）
                kind = role.split("_")[0]
                z = V[:, 2]
                if kind in ("arm", "leg", "skirt", "hair"):
                    sel = V[z >= np.quantile(z, 0.85)]
                elif kind == "head":
                    sel = V[z <= np.quantile(z, 0.15)]
                else:
                    d = np.linalg.norm(V - body_c, axis=1)
                    sel = V[d <= np.quantile(d, 0.12)]
                pivot = sel.mean(0)
            stats["parts"].append(role)
        try:
            N = np.asarray(m.vertex_normals, dtype=np.float64)
            N = to_game(N) @ R.T
        except Exception:  # noqa: BLE001
            N = np.zeros_like(V)
            N[:, 2] = 1
        if uv is not None:
            UV = np.stack([uv[:, 0], 1.0 - uv[:, 1]], 1)   # trimesh 的 v 朝上，游戏贴图 v 朝下
            stats["textured"] += 1
        else:
            UV = np.full((len(V), 2), 0.5)
        F = np.asarray(m.faces, dtype=np.uint32)
        if bake and uv is not None:
            bake_tris.setdefault(tex_name, []).append((V, N, UV, F))
        name = tex_name.encode("utf-8")
        rb = role.encode("ascii")
        parts.append(struct.pack("<IIH", len(V), len(F), len(name)) + name)
        parts.append(struct.pack("<B", len(rb)) + rb + struct.pack("<fff", *pivot))
        parts.append(np.hstack([V - pivot, N, UV]).astype("<f4").tobytes())   # 部件的顶点相对关节存
        parts.append(F.astype("<u4").tobytes())
        stats["tris"] += len(F)
        stats["verts"] += len(V)
    zall = np.vstack(gv)[:, 2]
    for tex_name, img in tex_imgs.items():
        if bake:
            # 原色另存一份 <名字>_raw.png：游戏里找到受光照的材质时用它（明暗交给场景的光，不再画死）；
            # 只能用不受光照的材质时，才用烘过明暗的那张
            raw_name = raw_texture_name(tex_name)
            img.save(out_dir / raw_name)
            stats["files"].append(raw_name)
            # 只调色、不烘明暗的一份 <名字>_lit.png：给游戏角色那种受光照材质用（明暗交给场景的光，颜色和游戏一个色调）
            from PIL import Image as _Image
            lit_name = lit_texture_name(tex_name)
            graded = grade_for_game(np.asarray(img.convert("RGB"), dtype=np.float32))
            _Image.fromarray(np.clip(graded, 0, 255).astype(np.uint8)).save(out_dir / lit_name)
            stats["files"].append(lit_name)
            # 再存一份红蓝对调的：实机，游戏的 HLOD 受光照材质把蓝色显示成橙色（红蓝通道反了）
            bgr_name = raw_texture_name(tex_name, swap_rb=True)
            from PIL import Image
            rgb = img.convert("RGB")
            r, g, bl = rgb.split()
            Image.merge("RGB", (bl, g, r)).save(out_dir / bgr_name)
            stats["files"].append(bgr_name)
            img = bake_shading(img, bake_tris.get(tex_name, []), float(zall.min()), float(zall.max()))
        img.save(out_dir / tex_name)
    stats["baked"] = bool(bake)
    spm = f"{sid}.spm"
    (out_dir / spm).write_bytes(b"".join(parts))
    stats["files"].insert(0, spm)
    stats["spm"] = spm
    return stats
