"""做角色模型的小工具：不用 Blender、不用虚幻引擎，把一个 3D 模型（.glb 等）检查、拆块、出预览图、放进游戏。

给 AI 助手和玩家用，步骤见 skills/zeropal-model-from-image/SKILL.md。在 companion 目录里运行：

    .venv\\Scripts\\python -m spiritpal.model_kit check   模型.glb
    .venv\\Scripts\\python -m spiritpal.model_kit preview 模型.glb 预览.png [--yaw 90]
    .venv\\Scripts\\python -m spiritpal.model_kit joints  模型.glb 关节.json [--kind humanoid|creature] [--yaw 90]
    .venv\\Scripts\\python -m spiritpal.model_kit split   模型.glb 拆好.glb [--joints 关节.json] [--yaw 90]
    .venv\\Scripts\\python -m spiritpal.model_kit preview 拆好.glb 分块.png --parts
    .venv\\Scripts\\python -m spiritpal.model_kit import  拆好.glb --name 小黄 [--yaw 90] [--use]

坐标（关节文件、预览图上的刻度都用这一套）：单位厘米，模型先按 --height（默认 42）缩放，
脚底在 z=0、左右前后居中；+X 是正前方（脸朝的方向），+Y 是它自己的右手边，+Z 朝上。和 .skin 文件、游戏里一样。

“拆块”：游戏里不能给导入的模型加骨骼动画，只能把头、手、腿、翅膀、尾巴拆成单独的块，每块绕自己的关节摆动。
这里按“关节文件”里的几根线段（每根代表一个部件）把每个三角形分给离它最近的部件，再存成一个新的 .glb，
每块的原点放在关节上。导入时（skins.export_hd）按块名认出部件，游戏里就会单独摆动。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

from . import skins as skinlib

# 游戏里能单独摆动的部件（见 game-mod 的 body.lua Body.partMotion）。名字就用这些，左右加 _l / _r
ROLES = ("head", "arm_l", "arm_r", "leg_l", "leg_r", "wing_l", "wing_r", "ear_l", "ear_r", "tail", "skirt", "hair")
MAX_PARTS = 6            # 和 config.lua 的 HDMaxParts 一致：再多的部件会并回身子，不单独动
GOOD_TRIS = 20000        # 建议的三角形数（再多也能用，最多 skins.HD_MAX_TRIS）
PART_COLORS = [(0.62, 0.62, 0.62), (0.95, 0.35, 0.30), (0.30, 0.62, 0.95), (0.35, 0.80, 0.40), (0.95, 0.75, 0.20),
               (0.75, 0.40, 0.90), (0.20, 0.85, 0.85), (0.95, 0.55, 0.75), (0.55, 0.45, 0.30)]


class KitError(Exception):
    """给人看的错误（中文、说清楚怎么办）。"""


# ---------------------------------------------------------------- 读模型、坐标换算
class Model:
    """读进来的模型。tris_game：每个三角形三个顶点在“游戏坐标（厘米、脚底 z=0）”里的位置。"""

    def __init__(self, path: Path, yaw_deg: float = 0.0, height_cm: float = 42.0, up_axis: str = "y"):
        self.path = Path(path)
        try:
            self.meshes = skinlib._load_mesh(self.path)
        except skinlib.ImportErrorCN as e:
            raise KitError(str(e)) from e
        self.up_axis = up_axis
        yaw = yaw_deg
        if self.path.suffix.lower() in (".vrm", ".glb") and "VRM" in skinlib._glb_extensions(self.path):
            yaw += 180   # 和 skins.export_hd 一样：VRM 默认背对
        a = math.radians(yaw)
        self.R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        allv = np.vstack([np.asarray(m.vertices, dtype=np.float64) for m in self.meshes])
        g = self._rot(allv)
        lo, hi = g.min(0), g.max(0)
        h = hi[2] - lo[2]
        if h <= 1e-9:
            raise KitError("模型是平的（高度为 0），换一个试试")
        self.k = height_cm / h
        self.base = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
        self.height = height_cm

    def _rot(self, v):
        v = np.asarray(v, dtype=np.float64)
        if self.up_axis == "y":   # glTF：Y 朝上、面朝 +Z、模型左手是 +X → 游戏：Z 朝上、面朝 +X、右手 +Y
            v = np.stack([v[:, 2], -v[:, 0], v[:, 1]], 1)
        return v @ self.R.T

    def to_game(self, v):
        return (self._rot(v) - self.base) * self.k

    def from_game(self, g):
        g = np.asarray(g, dtype=np.float64) / self.k + self.base
        g = g @ self.R            # R 是正交矩阵，转回去
        if self.up_axis == "y":
            g = np.stack([-g[:, 1], g[:, 2], g[:, 0]], 1)
        return g

    @property
    def tris(self) -> int:
        return int(sum(len(m.faces) for m in self.meshes))


# ---------------------------------------------------------------- 检查
def check(path: Path, yaw_deg: float = 0.0) -> dict:
    """返回 {ok, tris, parts, size_cm, textures, problems[], tips[]}。problems 是必须改的，tips 是建议。"""
    m = Model(path, yaw_deg)
    out = {"ok": True, "tris": m.tris, "meshes": len(m.meshes), "problems": [], "tips": [], "textures": [], "parts": []}
    if path.suffix.lower() in (".gltf",):
        out["tips"].append("用 .glb（单个文件、贴图打包在里面）更省事；.gltf 要和它的 .bin、贴图放在同一个文件夹")
    if m.tris > skinlib.HD_MAX_TRIS:
        out["problems"].append(f"三角形太多：{m.tris}（最多 {skinlib.HD_MAX_TRIS}）。生成模型时把面数选 1 万～2 万再导出")
    elif m.tris > GOOD_TRIS:
        out["tips"].append(f"三角形 {m.tris} 个，能用；1 万～2 万最好（游戏里正反两面都画）")
    elif m.tris < 500:
        out["tips"].append(f"只有 {m.tris} 个三角形，可能很粗糙")
    textured = 0
    for mesh in m.meshes:
        img, uv = skinlib._section_texture(mesh)
        if uv is not None:
            textured += 1
            out["textures"].append(f"{img.size[0]}x{img.size[1]}")
        role = skinlib.part_role(mesh.metadata.get("spm_name", ""))
        if role:
            out["parts"].append(role)
    if textured == 0:
        out["tips"].append("没有贴图，只会用顶点色或一种颜色。图生 3D 时记得选“带贴图/纹理”导出")
    if len(m.meshes) > skinlib.HD_MAX_SECTIONS:
        out["problems"].append(f"模型分成了 {len(m.meshes)} 块（最多 {skinlib.HD_MAX_SECTIONS}），多出来的小块会被丢掉")
    g = np.vstack([m.to_game(x.vertices) for x in m.meshes])
    size = g.max(0) - g.min(0)
    out["size_cm"] = [round(float(s), 1) for s in size]   # 前后、左右、上下（已按 42 厘米高缩放）
    if size[0] > 2.5 * size[2] or size[1] > 2.5 * size[2]:
        out["tips"].append("模型很扁或像是躺着的：看预览图，如果是躺着，生成时换成站立的图，或者换个朝上的轴")
    if len(out["parts"]) > MAX_PARTS:
        out["tips"].append(f"认出 {len(out['parts'])} 个部件，游戏里最多 {MAX_PARTS} 个单独动，多的跟着身子走")
    out["ok"] = not out["problems"]
    return out


# ---------------------------------------------------------------- 关节（每个部件一根线段）
def _slice(P, z0, z1):
    return P[(P[:, 2] >= z0) & (P[:, 2] < z1)]


def guess_joints(model: Model, kind: str = "humanoid") -> dict:
    """按身材猜关节。humanoid：头、左右手、左右腿；creature：只猜头（翅膀、尾巴、耳朵让 AI 看图自己加）。"""
    P = np.vstack([model.to_game(m.vertices) for m in model.meshes])
    H = model.height
    # 脖子：中线附近，身体最前面那一点最“缩进去”的高度（下巴和胸口之间）。
    # 不用左右宽度找：长头发、双马尾垂在脖子两边，宽度看不出脖子（Aurelia 实测）
    col = P[np.abs(P[:, 1]) < 0.04 * H]
    zs = np.linspace(0.62 * H, 0.9 * H, 30)   # 从 62% 往上找，免得把细腰当成脖子
    front = []
    for z in zs:
        s = _slice(col, z - 0.01 * H, z + 0.01 * H)
        front.append(float(s[:, 0].max()) if len(s) else 1e9)
    neck_z = float(zs[int(np.argmin(front))]) if min(front) < 1e8 else 0.75 * H
    head = _slice(P, neck_z + 0.03 * H, H + 1)
    head_half = _torso_half_width(head[:, 1], H) if len(head) else 0.1 * H
    # 身子的宽度：胸口那一截里，挨着中线、连成一片的那一团（A 字站姿的手臂和身子之间有空隙）
    chest = _slice(P, neck_z - 0.22 * H, neck_z - 0.08 * H)
    half = _torso_half_width(chest[:, 1], H) if len(chest) else 0.15 * H
    joints = {
        "说明": "单位厘米。x 朝前、y 朝右（负数是左边）、z 朝上，脚底 z=0。每个部件是从 a（关节，转动的中心）到 b（末端）"
                "的一根线段，r 是粗细。每个三角形分给离它最近的部件，剩下的归身子。看 --parts 预览图调。",
        "kind": kind,
        "height_cm": H,
        "body": {"a": [0, 0, round(0.25 * H, 1)], "b": [0, 0, round(neck_z, 1)], "r": round(half, 1)},
        "parts": {},
    }
    parts = joints["parts"]
    parts["head"] = {"a": [0, 0, round(neck_z, 1)], "b": [0, 0, round(H - head_half, 1)], "r": round(head_half, 1)}
    if kind == "humanoid":
        sh_z = neck_z - 0.04 * H
        side = P[(np.abs(P[:, 1]) > half * 1.05) & (P[:, 2] < sh_z) & (P[:, 2] > 0.25 * H)]
        if len(side) > 20:
            hand_z = float(np.quantile(side[:, 2], 0.02))
            hand = side[side[:, 2] < hand_z + 0.05 * H]   # 只看手那一小截（两边垂下来的头发一般比手高）
            hand_y = float(np.median(np.abs(hand[:, 1])))
        else:
            hand_z, hand_y = 0.45 * H, half * 1.4
        # 胯：从脚踝往上，只看身子宽度以内的部分，宽度突然变大（裙摆、屁股）的地方；夹在身高的 25%～55%
        mid = P[np.abs(P[:, 1]) < half * 1.3]
        s0 = _slice(mid, 0.10 * H, 0.14 * H)
        e0 = float(np.ptp(s0[:, 1])) if len(s0) > 3 else 0.2 * H
        crotch = 0.45 * H
        for z in np.linspace(0.14 * H, 0.55 * H, 42):
            s = _slice(mid, z - 0.01 * H, z + 0.01 * H)
            if len(s) > 3 and np.ptp(s[:, 1]) > 1.35 * e0:
                crotch = float(z)
                break
        crotch = float(np.clip(crotch, 0.25 * H, 0.55 * H))
        legs = P[(P[:, 2] < crotch * 0.6) & (np.abs(P[:, 1]) < half * 1.3)]
        leg_y = float(np.median(np.abs(legs[:, 1]))) if len(legs) > 10 else 0.08 * H
        hip_z = crotch + 0.04 * H   # 关节稍微往上放一点（穿裙子时腿从裙子里面转）
        joints["body"]["a"][2] = round(hip_z, 1)
        for s, sign in (("l", -1), ("r", 1)):
            parts[f"arm_{s}"] = {"a": [0, round(sign * half * 0.95, 1), round(sh_z, 1)],
                                 "b": [0, round(sign * hand_y, 1), round(hand_z, 1)], "r": round(0.05 * H, 1)}
            parts[f"leg_{s}"] = {"a": [0, round(sign * leg_y, 1), round(hip_z, 1)],
                                 "b": [0, round(sign * leg_y, 1), 0.0], "r": round(0.06 * H, 1)}
    return joints


def _torso_half_width(y, H):
    """胸口那一截顶点的 y：从中线往两边找第一个空隙，返回身子的半宽。没有空隙（手贴着身子）就取外缘的 6 成。"""
    y = np.sort(np.abs(y))
    if not len(y):
        return 0.15 * H
    gaps = np.diff(y)
    big = np.nonzero(gaps > 0.025 * H)[0]
    if len(big):
        return float(y[big[0]])
    return float(y[-1] * 0.6)


def load_joints(path: Path) -> dict:
    try:
        j = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        raise KitError(f"关节文件读不出来：{e}") from e
    validate_joints(j)
    return j


def validate_joints(j: dict) -> None:
    parts = j.get("parts") or {}
    if not isinstance(parts, dict):
        raise KitError("关节文件里 parts 要写成 {\"部件名\": {\"a\": [x,y,z], \"b\": [x,y,z], \"r\": 粗细}}")
    for name, seg in [("body", j.get("body"))] + list(parts.items()):
        if name != "body" and name not in ROLES:
            raise KitError(f"不认识的部件名 {name}。能用的：{'、'.join(ROLES)}")
        if not isinstance(seg, dict) or len(seg.get("a", [])) != 3 or len(seg.get("b", [])) != 3:
            raise KitError(f"部件 {name} 要有 a、b 两个点，每个点三个数 [x, y, z]")
    if len(parts) > MAX_PARTS:
        raise KitError(f"部件最多 {MAX_PARTS} 个（游戏每帧要转它们，多了会卡），现在有 {len(parts)} 个")


def _seg_dist(X, a, b):
    """点到线段的距离。超出线段两端的部分再多算两倍：肩膀以上不归手、脖子以上不归身子（胖身子的圆头不会吞掉脑袋）。"""
    a, b = np.asarray(a, float), np.asarray(b, float)
    ab = b - a
    L2 = max(float(ab @ ab), 1e-9)
    t = ((X - a) @ ab) / L2
    tc = np.clip(t, 0, 1)
    over = np.abs(t - tc) * math.sqrt(L2)
    return np.linalg.norm(X - (a + tc[:, None] * ab), axis=1) + 2.0 * over


def assign_faces(model: Model, joints: dict):
    """返回 [(网格序号, 每个三角形分到的部件名数组)]，"" 表示身子。"""
    names = [""] + list(joints["parts"].keys())
    segs = [joints["body"]] + list(joints["parts"].values())
    out = []
    for i, m in enumerate(model.meshes):
        V = model.to_game(m.vertices)
        C = V[np.asarray(m.faces)].mean(1)
        D = np.stack([_seg_dist(C, s["a"], s["b"]) - float(s.get("r", 0)) for s in segs], 1)
        out.append((i, np.array(names, dtype=object)[np.argmin(D, 1)]))
    return out


# ---------------------------------------------------------------- 拆块，存成新的 .glb
def split(path: Path, out_path: Path, joints: dict | None = None, kind: str = "humanoid", yaw_deg: float = 0.0) -> dict:
    """按关节把模型拆成 身子 + 几个部件，存成 .glb：每块一个物体，名字是部件名（head、arm_l…），原点在关节上。
    存出来的模型和原来的朝向、大小完全一样（只是拆开了），导入时照样填原来的 --yaw。"""
    import trimesh

    model = Model(path, yaw_deg)
    if joints is None:
        joints = guess_joints(model, kind)
    validate_joints(joints)
    hz = float(joints.get("height_cm") or model.height)
    if abs(hz - model.height) > 1e-6:   # 关节文件按别的身高写的：换算到这边
        s = model.height / hz
        for seg in [joints["body"], *joints["parts"].values()]:
            seg["a"] = [c * s for c in seg["a"]]
            seg["b"] = [c * s for c in seg["b"]]
            seg["r"] = float(seg.get("r", 0)) * s
    scene = trimesh.Scene()
    stats = {"parts": {}, "body_tris": 0}
    for i, labels in assign_faces(model, joints):
        m = model.meshes[i]
        for name in dict.fromkeys(labels):
            idx = np.nonzero(labels == name)[0]
            if not len(idx):
                continue
            sub = m.submesh([idx], append=True, repair=False)
            if name:
                pivot = model.from_game(np.array([joints["parts"][name]["a"]], dtype=float))[0]
                stats["parts"][name] = stats["parts"].get(name, 0) + len(idx)
                node = name if name not in scene.graph.nodes else f"{name}.{i}"
            else:
                pivot = np.zeros(3)
                stats["body_tris"] += len(idx)
                node = f"body.{i}"
            sub.apply_translation(-pivot)
            T = np.eye(4)
            T[:3, 3] = pivot
            scene.add_geometry(sub, node_name=node, geom_name=node, transform=T)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(scene.export(file_type="glb"))
    stats["joints"] = joints
    return stats


# ---------------------------------------------------------------- 预览图（四个角度）
VIEWS = [("正面", 0.0), ("右侧", 90.0), ("背面", 180.0), ("斜前", 35.0)]


def _face_colors(m, by_part: str | None):
    if by_part is not None:
        return None
    img, uv = skinlib._section_texture(m)
    F = np.asarray(m.faces)
    if uv is None:
        c = np.asarray(img.convert("RGB"), dtype=np.float64).reshape(-1, 3).mean(0) / 255
        vc = skinlib._vertex_colors(m)
        if len(vc) == len(m.vertices):
            return vc[F].mean(1)
        return np.tile(c, (len(F), 1))
    arr = np.asarray(img.convert("RGB"), dtype=np.float64) / 255
    h, w = arr.shape[:2]
    cu = uv[F].mean(1)
    x = np.clip((cu[:, 0] % 1.0) * (w - 1), 0, w - 1).astype(int)
    y = np.clip((1 - (cu[:, 1] % 1.0)) * (h - 1), 0, h - 1).astype(int)
    return arr[y, x]


def _font(px: int):
    """能写中文的字体（Windows 自带微软雅黑/黑体；Linux、Mac 找常见的）。都没有返回 None，图上改写英文。"""
    from PIL import ImageFont

    for f in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "simsun.ttc", "C:/Windows/Fonts/msyh.ttc",
              "/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Medium.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
              "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"):
        try:
            return ImageFont.truetype(f, px)
        except OSError:
            continue
    return None


VIEWS_EN = {"正面": "FRONT", "右侧": "RIGHT SIDE", "背面": "BACK", "斜前": "3/4"}


def render_views(path: Path, out_png: Path, yaw_deg: float = 0.0, parts: bool = False, size: int = 420) -> Path:
    """出一张四格图：正面、右侧、背面、斜前。带厘米刻度（和关节文件同一套坐标）。
    parts=True 时每个部件一种颜色（灰色是身子），用来检查拆块拆得对不对。"""
    from PIL import Image, ImageDraw

    model = Model(path, yaw_deg)
    tris, cols = [], []
    legend = {}
    for m in model.meshes:
        V = model.to_game(m.vertices)
        F = np.asarray(m.faces)
        tris.append(V[F])
        if parts:
            role = skinlib.part_role(m.metadata.get("spm_name", ""), float(V[:, 1].mean()))
            if role not in legend:
                n_other = sum(1 for k in legend if k)
                legend[role] = PART_COLORS[0] if not role else PART_COLORS[1 + n_other % (len(PART_COLORS) - 1)]
            cols.append(np.tile(legend[role], (len(F), 1)))
        else:
            cols.append(_face_colors(m, None))
    T = np.concatenate(tris)
    C = np.concatenate(cols)
    H = model.height
    pad = 36
    font = _font(13)
    cn = font is not None

    def T_(zh, en):
        return zh if cn else en

    canvas = Image.new("RGB", (size * len(VIEWS), size + pad), (26, 26, 30))
    for vi, (title, az) in enumerate(VIEWS):
        img = Image.new("RGB", (size, size), (26, 26, 30))
        d = ImageDraw.Draw(img)
        a = math.radians(az)
        view = np.array([math.cos(a), math.sin(a), 0.0])          # 指向镜头
        right = np.array([math.sin(a), -math.cos(a), 0.0])        # 画面往右的方向（正面看时是它的左手 -Y）
        span = max(H, float(np.ptp(T[..., 0])), float(np.ptp(T[..., 1]))) * 1.12
        sc = (size - 1) / span
        ox, oy = size / 2, size - 0.05 * size

        def to_px(X):
            return np.stack([ox + (X @ right) * sc, oy - X[..., 2] * sc], -1)

        # 刻度：每 5 厘米一条横线，每 10 厘米写数字
        for z in range(0, int(H) + 6, 5):
            yy = oy - z * sc
            d.line([(0, yy), (size, yy)], fill=(48, 48, 56) if z % 10 else (70, 70, 82))
            if z % 10 == 0:
                d.text((3, yy - 12), f"z{z}", fill=(150, 150, 160), font=font)
        for s in range(-60, 61, 10):
            xx = ox + s * sc
            if 0 <= xx < size:
                d.line([(xx, 0), (xx, size)], fill=(48, 48, 56) if s else (90, 90, 104))
        N = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
        light = np.array([0.5, -0.3, 0.8])
        light /= np.linalg.norm(light)
        lam = np.abs(N @ light) * 0.6 + np.abs(N @ view) * 0.15 + 0.32
        depth = T.mean(1) @ view
        Px = to_px(T)
        for t in np.argsort(depth):   # 远的先画，近的盖上去
            c = tuple(int(min(1.0, x * lam[t]) * 255) for x in C[t])
            d.polygon([tuple(p) for p in Px[t]], fill=c)
        d.text((6, 6), T_(f"{title}（镜头转 {int(az)}°）", f"{VIEWS_EN[title]} ({int(az)} deg)"), fill=(230, 230, 235), font=font)
        canvas.paste(img, (vi * size, 0))
    dd = ImageDraw.Draw(canvas)
    note = T_(f"高 {H:g} 厘米；横线每 5 厘米，竖线每 10 厘米（粗线是中线）；正面图里它的右手（+y）在画面左边",
              f"height {H:g} cm; lines every 5 cm (z) / 10 cm (y, thick = 0); in FRONT its right hand (+y) is on the left")
    dd.text((8, size + 2), note, fill=(200, 200, 205), font=font)
    if parts:
        x = 8
        for k, col in legend.items():
            dd.rectangle([x, size + 20, x + 10, size + 30], fill=tuple(int(v * 255) for v in col))
            dd.text((x + 14, size + 18), k or T_("身子", "body"), fill=(220, 220, 225), font=font)
            x += 80
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png)
    return out_png


# ---------------------------------------------------------------- 放进游戏
def import_model(path: Path, name: str = "", yaw_deg: float = 0.0, height_cm: float = 42.0,
                 skins_dir: Path | None = None, use: bool = False) -> dict:
    """和设置页“＋ 导入模型”做的事一样：存一份高清版（.spm + 贴图）和一份小方块兜底（.skin）到 runtime/skins/。
    use=True 时顺便在 settings.txt 里换上它（游戏 2 秒内生效）。返回 {id, dir, tris, parts, used}。"""
    path = Path(path)
    store = None
    if skins_dir is None:
        from .settings_store import SettingsStore

        store = SettingsStore()
        rd = store.runtime_dir()
        if not rd or not rd.parent.exists():
            raise KitError("没找到游戏里的 SpiritPal mod 目录。先装好 mod（install_mod.bat），"
                           "或者在 config.local.toml 的 [game] 里填 game_dir")
        skins_dir = rd / "skins"
    skins_dir = Path(skins_dir)
    skins_dir.mkdir(parents=True, exist_ok=True)
    label = name or path.stem
    sid = skinlib.file_id(label)
    if sid in skinlib.BUILTIN:
        sid += "_imported"
    try:
        sk = skinlib.voxelize(path, height_cm=height_cm, yaw_deg=yaw_deg, name=label)
        st = skinlib.export_hd(path, skins_dir, sid, height_cm=height_cm, yaw_deg=yaw_deg)
    except skinlib.ImportErrorCN as e:
        raise KitError(str(e)) from e
    sk.id, sk.hd = sid, st["spm"]
    (skins_dir / f"{sid}.skin").write_text(skinlib.dumps(sk, f"由 {path.name} 导入（model_kit）"), encoding="utf-8")
    used = False
    if use and store is not None:
        vals = store.load_game()
        vals["Skin"] = sid
        used = store.save_game(vals) is not None
    return {"id": sid, "dir": str(skins_dir), "tris": st["tris"], "parts": st["parts"], "used": used}


# ---------------------------------------------------------------- 命令行
def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")   # Windows 终端里中文不乱码
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(prog="python -m spiritpal.model_kit", description="不用 Blender/虚幻引擎做角色模型")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="检查模型能不能用")
    p.add_argument("model")
    p.add_argument("--yaw", type=float, default=0.0)
    p = sub.add_parser("preview", help="出四个角度的预览图")
    p.add_argument("model")
    p.add_argument("out")
    p.add_argument("--yaw", type=float, default=0.0, help="绕竖轴转多少度，让脸朝正面（常用 0/90/180/270）")
    p.add_argument("--parts", action="store_true", help="按部件上色，检查拆块")
    p = sub.add_parser("joints", help="按身材猜关节，写成关节文件（可以手改）")
    p.add_argument("model")
    p.add_argument("out")
    p.add_argument("--kind", choices=("humanoid", "creature"), default="humanoid")
    p.add_argument("--yaw", type=float, default=0.0)
    p = sub.add_parser("split", help="按关节拆成几块，存成新的 .glb")
    p.add_argument("model")
    p.add_argument("out")
    p.add_argument("--joints", help="关节文件（不填就按 --kind 自动猜）")
    p.add_argument("--kind", choices=("humanoid", "creature"), default="humanoid")
    p.add_argument("--yaw", type=float, default=0.0)
    p = sub.add_parser("import", help="放进游戏（runtime/skins）")
    p.add_argument("model")
    p.add_argument("--name", default="")
    p.add_argument("--yaw", type=float, default=0.0)
    p.add_argument("--height", type=float, default=42.0, help="游戏里的身高（厘米）")
    p.add_argument("--out-dir", help="不放进游戏，存到这个文件夹（测试用）")
    p.add_argument("--use", action="store_true", help="导入后马上换上")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            r = check(Path(a.model), a.yaw)
            print(f"三角形 {r['tris']}，{r['meshes']} 块，贴图 {', '.join(r['textures']) or '无'}，"
                  f"大小（前后×左右×高，厘米）{r['size_cm']}")
            print("认出的部件：" + ("、".join(r["parts"]) or "没有（整块，只会整体浮动；要单独动就 split）"))
            for x in r["problems"]:
                print("✗ " + x)
            for x in r["tips"]:
                print("· " + x)
            print("✓ 可以用" if r["ok"] else "✗ 先改好上面的问题")
            return 0 if r["ok"] else 1
        if a.cmd == "preview":
            print(f"预览图：{render_views(Path(a.model), Path(a.out), a.yaw, a.parts)}")
        elif a.cmd == "joints":
            j = guess_joints(Model(Path(a.model), a.yaw), a.kind)
            Path(a.out).write_text(json.dumps(j, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"关节文件：{a.out}（部件：{'、'.join(j['parts'])}）")
        elif a.cmd == "split":
            j = load_joints(Path(a.joints)) if a.joints else None
            st = split(Path(a.model), Path(a.out), j, a.kind, a.yaw)
            print(f"拆好了：{a.out}；身子 {st['body_tris']} 个三角形，"
                  + "，".join(f"{k} {v}" for k, v in st["parts"].items()))
            empty = [k for k in st["joints"]["parts"] if k not in st["parts"]]
            if empty:
                print("· 这些部件一个三角形都没分到，检查关节位置：" + "、".join(empty))
        elif a.cmd == "import":
            r = import_model(Path(a.model), a.name, a.yaw, a.height, Path(a.out_dir) if a.out_dir else None, a.use)
            print(f"导入好了：形象名 {r['id']}，{r['tris']} 个三角形，单独动的部件：{'、'.join(r['parts']) or '无'}")
            print(f"文件在 {r['dir']}")
            print("已经换上，游戏里 2 秒内生效" if r["used"] else f"在设置页“形象”里点它，或者 settings.txt 写 Skin\t{r['id']}")
    except KitError as e:
        print("✗ " + str(e))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
