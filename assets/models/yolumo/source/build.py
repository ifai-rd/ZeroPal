"""按 reference.jpeg 的正、侧轮廓重建。坐标为原图像素，最后转换到米。"""

import sys

import fast_simplification
import numpy as np
import trimesh
import xatlas
from PIL import Image
from scipy.interpolate import CubicSpline
from scipy.ndimage import distance_transform_edt, gaussian_filter
from skimage.measure import marching_cubes


# 高度行、横向半宽、侧面前后边缘。头顶和腹底使用平方半径插值，端点光滑。
def section(table):
    z, x, y, w, d = np.array(table, float).T
    spline = CubicSpline(z, np.stack([x, y, w * w, d * d], axis=1))

    def evaluate(h):
        a, b, r, s = np.moveaxis(spline(h.clip(z[0], z[-1])), -1, 0)
        return a, b, np.sqrt(np.maximum(0.01, r)), np.sqrt(np.maximum(0.01, s))

    return evaluate


body = section(
    [
        (t, 0, (f + b) / 2 - 1360, w, (b - f) / 2)
        for t, w, f, b in [
            (262, 0, 1316, 1316),
            (271, 46, 1269, 1361),
            (295, 86, 1225, 1400),
            (332, 109, 1209, 1427),
            (365, 118, 1201, 1444),
            (389, 124, 1196, 1456),
            (411, 130, 1206, 1468),
            (448, 143, 1230, 1488),
            (490, 166, 1238, 1511),
            (542, 193, 1223, 1536),
            (610, 197, 1180, 1562),
            (676, 210, 1140, 1585),
            (746, 239, 1106, 1611),
            (815, 259, 1090, 1629),
            (871, 260, 1093, 1630),
            (933, 248, 1112, 1613),
            (984, 221, 1148, 1580),
            (1026, 175, 1202, 1529),
            (1058, 101, 1276, 1451),
            (1073, 0, 1364, 1364),
        ]
    ]
)
# 高度行、横向中心、纵深中心、横向半径、纵深半径
arm = section(
    [
        (513, 168, 14, 0, 0),
        (548, 184, 18, 54, 61),
        (600, 231, 25, 58, 80),
        (668, 276, 35, 65, 75),
        (735, 307, 38, 59, 69),
        (808, 330, 26, 52, 63),
        (866, 342, 11, 31, 48),
        (894, 340, 6, 32, 43),
        (934, 344, 5, 32, 47),
        (963, 342, 6, 0, 0),
    ]
)
leg = section(
    [
        (906, 127, 5, 0, 0),
        (980, 139, 5, 84, 97),
        (1048, 143, 6, 78, 91),
        (1110, 134, 8, 74, 76),
        (1183, 131, 23, 59, 59),
        (1232, 132, 34, 37, 39),
        (1267, 134, 39, 23, 28),
        (1297, 134, 37, 24, 29),
        (1318, 134, 37, 0, 0),
    ]
)


def blend(a, b, r):
    return np.minimum(a, b) - np.maximum(r - np.abs(a - b), 0) ** 2 / (4 * r)


def muzzle(x, z):
    return np.exp(-((x / 42) ** 4)) * (
        18 * np.exp(-(((z - 383) / 17) ** 2))
        + 9 * np.exp(-(((z - 397) / 10) ** 2))
        - 12 * np.exp(-(((z - 389) / 3.1) ** 2))
    )


def field(x, y, z, part):
    def tube(profile, low, high, lip=False):
        cx, cy, rx, ry = profile(z)
        dy = y - cy
        if lip:
            dy = dy + muzzle(x, z) * np.clip((-dy - 50) / 55, 0, 1)
        if lip:
            power = 2 + 0.44 * np.exp(-(((z - 342) / 68) ** 4))
            v = (
                (abs((x - cx) / rx) ** power + abs(dy / ry) ** power) ** (1 / power) - 1
            ) * np.minimum(rx, ry)
        else:
            v = (np.sqrt(((x - cx) / rx) ** 2 + (dy / ry) ** 2) - 1) * np.minimum(
                rx, ry
            )
        return np.maximum(v, np.maximum(low - z, z - high))

    torso = tube(body, 262, 1073, True)
    limb = tube(arm, 513, 963)

    # 三根长指及向内收的拇指
    def capsule(a, b, r):
        dx, dy, dz = x - a[0], y - a[1], z - a[2]
        u, v, w = np.subtract(b, a)
        t = np.clip((dx * u + dy * v + dz * w) / (u * u + v * v + w * w), 0, 1)
        return np.sqrt((dx - u * t) ** 2 + (dy - v * t) ** 2 + (dz - w * t) ** 2) - r

    if z.max() > 885 and z.min() < 1025:
        fingers = 999.0
        for i in (-1, 0, 1):
            start = (344 + 8 * i, 6 + 29 * i, 933)
            mid = (348 + 9 * i, 4 + 30 * i, 967 - 3 * abs(i))
            end = (337 + 10 * i, 1 + 31 * i, 995 - 10 * abs(i))
            fingers = blend(
                fingers, blend(capsule(start, mid, 15), capsule(mid, end, 13.5), 10), 3
            )
        fingers = blend(fingers, capsule((322, -15, 917), (304, -49, 948), 12.5), 7)
        limb = blend(limb, fingers, 15)
    lower = tube(leg, 906, 1318)
    if z.max() > 1250:
        # 脚尖稍向外，三趾独立，脚掌压平
        u = (x - 134) * 0.903 + (y - 38) * 0.43
        v = (y - 38) * 0.903 - (x - 134) * 0.43

        def oval(a, b, c, r, s, t):
            return (
                (
                    (abs(u - a) / r) ** 2.3
                    + (abs(v - b) / s) ** 2.3
                    + (abs(z - c) / t) ** 2.3
                )
                ** (1 / 2.3)
                - 1
            ) * t

        foot = oval(0, -45, 1319, 58, 108, 31)
        for i in (-1, 0, 1):
            foot = blend(
                foot, oval(42 * i, -146 + 11 * i, 1330, 21 - i, -1 * i * 9 + 46, 22), 4
            )
        foot = -blend(-foot, 1349 - z, 5)
        lower = blend(lower, foot, 22)
    # 拆件版在颈部做相互嵌入的封口，抬手、摆腿时不露空腔。
    if part == "Head":
        cap = z - 470 + 0.0028 * (x * x + (y - 10) ** 2 - 151**2)
        return -blend(-torso, -cap, 6)
    if part == "Body":
        cap = 470 - z + 0.0027 * (x * x + (y - 10) ** 2 - 151**2)
        return -blend(-torso, -cap, 6)
    if part == "Arm.L":
        socket = np.sqrt((x - 178) ** 2 + (y - 19) ** 2 + (z - 568) ** 2) - 60
        return blend(limb, socket, 19)
    if part == "Leg.L":
        return lower
    return blend(
        blend(torso, limb, 40 * np.clip((740 - z) / 175, 0, 1) + 0.01), lower, 37
    )


def sculpt(part="Yolumo", triangles=26500):
    pitch = 2
    x = np.arange(0, 406, pitch, dtype="f")
    y = np.arange(-300, 301, pitch, dtype="f")
    lo, hi = {
        "Head": (246, 560),
        "Body": (388, 1090),
        "Arm.L": (494, 1028),
        "Leg.L": (890, 1370),
    }.get(part, (246, 1370))
    z = np.arange(lo, hi, pitch, dtype="f")
    a = np.empty((len(x), len(y), len(z)), np.float32)
    for i in range(0, len(z), 12):
        a[:, :, i : i + 12] = field(
            x[:, None, None], y[None, :, None], z[None, None, i : i + 12], part
        )
    # 只柔化肩颈过渡，保留嘴缝与趾缝。
    band = (z > 464) & (z < 650)
    weight = (ramp(z[band], 464, 508) * ramp(z[band], 650, 600))[None, None, :]
    region = a[:, :, band]
    a[:, :, band] = region + weight * (gaussian_filter(region, 3) - region)
    offset = 0
    if not part.endswith(".L"):
        a = np.concatenate((a[:0:-1], a))
        offset = -x[-1]
    p, f, _, _ = marching_cubes(a, -0.217, allow_degenerate=False)
    p = p * pitch + [offset, y[0], z[0]]
    p, f = fast_simplification.simplify(p, f, target_count=triangles)
    m = trimesh.Trimesh(p.round(1), f, validate=True)
    assert m.is_volume and m.euler_number == 2
    if m.volume < 0:
        m.invert()
    trimesh.smoothing.filter_taubin(m, lamb=0.5, nu=0.51, iterations=6)
    print("体表", m.is_volume, m.euler_number, len(m.faces), m.bounds, flush=True)
    return m


# 对每个图集像素求回三角形内的三维位置，跨 UV 岛统一染色。
def bake(m):
    atlas = xatlas.Atlas()
    atlas.add_mesh(np.asarray(m.vertices, "f"), np.asarray(m.faces, np.uint32))
    pack = xatlas.PackOptions()
    pack.padding = 10
    pack.resolution = 1850
    atlas.generate(pack_options=pack)
    ids, faces, uv = atlas[0]
    uv = uv * [0.99, 0.79] + [0.005, 0.005]
    verts = m.vertices[ids]
    normals = m.vertex_normals[ids]
    n = 2048
    tex = np.zeros((n, n, 3), np.uint8)
    for start in range(0, len(faces), 1200):
        tri = faces[start : start + 1200]
        xy = uv[tri] * n - 0.5
        lo = np.floor(xy.min(1)).astype(int)
        size = np.ceil(xy.max(1)).astype(int) - lo + 1
        count = np.prod(size, 1)
        ix = np.repeat(np.arange(len(tri)), count)
        j = np.arange(len(ix)) - (np.cumsum(count) - count)[ix]
        u, v = (lo[ix] + np.stack([j % size[ix, 0], j // size[ix, 0]], 1)).T
        mat = xy[:, 1:] - xy[:, :1]
        w = np.einsum(
            "ni,nij->nj", np.stack([u, v], 1) - xy[ix, 0], np.linalg.inv(mat)[ix]
        )
        w = np.column_stack([1 - w.sum(1), w])
        ok = w.min(1) >= -1e-7
        p = np.einsum("ni,nij->nj", w[ok], verts[tri[ix[ok]]])
        norm = np.einsum("ni,nij->nj", w[ok], normals[tri[ix[ok]]])
        tex[v[ok], u[ok]] = paint(p, norm)
    mask = tex[:, :, 0] == 0
    nearest = distance_transform_edt(mask, return_distances=False, return_indices=True)
    tex = tex[tuple(nearest)]
    return verts, faces, normals, uv, tex, ids


def ramp(t, a, b):
    u = np.clip((t - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


def mix(a, b, t):
    t = t[:, None]
    return a * (1 - t) + b * t


def paint(p, norm):
    x, y, h = p.T
    x = abs(x)
    col = mix(np.array([246, 212, 88]), np.array([215, 151, 49]), ramp(h, 510, 1120))
    col = mix(
        col,
        np.array([236, 171, 50]),
        0.76 * np.exp(-(((h - 430) / 71) ** 2)) * ramp(y, -5, -122),
    )
    col = mix(col, np.array([245, 222, 106]), ramp(h, 388, 270))
    d = (x / 222) ** 2 + abs((h - 790) / np.where(h < 790, 218, 132)) ** 2.15
    col = mix(col, np.array([237, 210, 157]), ramp(d, 1.02, 0.98) * (y < 0))
    col = mix(col, np.array([107, 81, 40]), ramp(h, 874, 947) * ramp(x, 261, 281))
    col = mix(col, np.array([156, 113, 48]), ramp(h, 1205, 1308))
    col = mix(col, np.array([80, 66, 34]), ramp(h, 1289, 1342) * ramp(y, 23, -60))
    # 嘴缝、上下唇和闭眼弧线
    front = y < -82
    lips = np.exp(-(((h - 389) / 10) ** 2) - (x / 44) ** 4) * front
    col = mix(col, np.array([210, 146, 76]), lips * 0.73)
    line = (h - 388 - 0.0008 * x * x) / 2.45
    col = mix(
        col, np.array([59, 22, 12]), ramp(line**2 + (x / 47) ** 2, 1.6, 0.35) * front
    )
    eye = (x - 69) / 26
    lid = ((h - 353 + 7 * eye**2) / 1.9) ** 2 + (eye / 0.64) ** 4
    col = mix(col, np.array([81, 50, 20]), ramp(lid, 1.6, 0.25) * front)
    # 局部遮蔽，保留原图中的黄色到褐色过渡。
    shadow = np.exp(-(((x - 216) / 48) ** 2) - ((h - 678) / 114) ** 2 - (y / 90) ** 2)
    shadow += 0.18 * np.exp(-(((h - 443) / 62) ** 2)) * ramp(y, -50, -125)
    shadow += 0.7 * np.exp(-(((h - 1071) / 46) ** 2) - (x / 105) ** 2)
    shade = (
        1
        - 0.17 * shadow
        - 0.082 * np.maximum(norm[:, 2], 0)
        + 0.025 * np.minimum(-norm[:, 2] + 1, 1)
    )
    return np.clip(col * shade[:, None], 1, 255).round().astype("uint8")


def eyes(tex, sg):
    # 弯曲的眼片随脸部曲面收边，虹膜和高光直接绘在眼片上。
    cx = 0.232 if sg > 0 else 0.328
    cy = 0.885
    yy, xx = np.mgrid[1640:1980, round(cx * 2048) - 96 : round(cx * 2048) + 96]
    u = ((xx + 0.5) / 2048 - cx) / 0.042
    v = ((yy + 0.5) / 2048 - cy) / 0.064
    r = u * u + v * v
    col = np.array([189, 211, 121]) + (
        np.clip(v * 0.49 - r * 0.5, -1, 0)[..., None] * [83, 75, 49]
    )
    col *= 1 - 0.21 * ramp(r, 0.82, 1)[..., None]
    pupil = ((u + 0.015 * sg - 0.1 * v * sg) / 0.549) ** 2 + ((v - 0.09) / 0.536) ** 2
    col = mix(
        col.reshape(-1, 3), np.array([9, 13, 6]), ramp(pupil, 1.09, 0.93).ravel()
    ).reshape(col.shape)
    glint = np.exp(-(((u - 0.16) / 0.142) ** 2) - ((v + 0.135) / 0.137) ** 2)
    tex[yy, xx] = np.clip(col + glint[..., None] * 97, 1, 255).round()
    k = 52
    vtx = [[0, 0]]
    f = []
    for ring in range(11):
        for j in range(k):
            theta = j * 2 * np.pi / k
            vtx.append(
                [(ring + 1) * np.cos(theta) / 11, (ring + 1) * np.sin(theta) / 11]
            )
            a = 1 + ring * k + j
            b = 1 + ring * k + (j + 1) % k
            if ring == 0:
                f.append([0, b, a])
            else:
                f.extend([[a - k, b, a], [a - k, b - k, b]])
    u, v = np.array(vtx).T
    x = sg * 66 + 26 * u + 3 * v * sg
    h = 332 + 29.5 * v
    _, b, rx, ry = body(h)
    power = 2 + 0.44 * np.exp(-(((h - 342) / 68) ** 4))
    y = (
        b
        - ry * (1 - abs(x / rx) ** power) ** (1 / power)
        - 12 * (1 - u * u - v * v)
        + 0.17
    )
    m = trimesh.Trimesh(np.stack([x, y, h], 1), np.array(f), process=False)
    if m.vertex_normals[0, 1] > 0:
        m.invert()
    return (
        m.vertices,
        m.faces,
        m.vertex_normals,
        np.stack([cx + u * 0.042, cy + v * 0.064], 1),
    )


def build(split):
    if split:
        parts = {"Body": sculpt("Body", 5600), "Head": sculpt("Head", 4400)}
        for name, count in [("Arm", 4100), ("Leg", 3200)]:
            left = sculpt(name + ".L", count)
            parts[name + ".L"] = left
            parts[name + ".R"] = left.copy().apply_transform(np.diag([-1, 1, 1, 1]))
        m = trimesh.util.concatenate(list(parts.values()))
    else:
        parts = {"Yolumo": sculpt()}
        m = parts["Yolumo"]
    p, f, n, uv, tex, ids = bake(m)
    groups = np.repeat(
        np.arange(len(parts)), [len(v.vertices) for v in parts.values()]
    )[ids]
    for sg in (1, -1):
        q, g, s, t = eyes(tex, sg)
        groups = np.append(groups, np.full(len(q), int(split)))
        f = np.vstack([f, g + len(p)])
        p = np.vstack([p, q])
        n = np.vstack([n, s])
        uv = np.vstack([uv, t])
    # 转成 glTF 的 Y 向上、Z 朝前，导入 Blender 后为 Z 向上、-Y 朝前。
    p = p[:, [0, 2, 1]] * [1, -1, -1]
    floor = -p[:, 1].min()
    p[:, 1] += floor
    scale = 1.6 / p[:, 1].max()
    p *= scale
    n = n[:, [0, 2, 1]] * [1, -1, -1]
    mat = trimesh.visual.material.PBRMaterial(
        name="Yolumo",
        baseColorTexture=Image.fromarray(tex),
        metallicFactor=0.0,
        roughnessFactor=0.72,
        doubleSided=False,
    )
    scene = trimesh.Scene()
    for i, name in enumerate(parts):
        pivot = {
            "Body": (0, 0, 812),
            "Head": (0, 10, 471),
            "Arm.L": (174, 19, 562),
            "Arm.R": (-174, 19, 562),
            "Leg.L": (139, 5, 992),
            "Leg.R": (-139, 5, 992),
            "Yolumo": (0, 0, floor),
        }[name]
        x, y, h = pivot
        origin = np.array([x, floor - h, -y]) * scale
        sel = groups == i
        idx = np.cumsum(sel) - 1
        tri = f[sel[f[:, 0]]]
        assert np.all(sel[tri])
        mesh = trimesh.Trimesh(
            p[sel] - origin,
            idx[tri[:, ::-1]],
            vertex_normals=n[sel],
            process=False,
            visual=trimesh.visual.TextureVisuals(
                uv=uv[sel] * [1, -1] + [0, 1], material=mat
            ),
        )
        scene.add_geometry(
            mesh,
            node_name=name,
            geom_name=name,
            transform=trimesh.transformations.translation_matrix(origin),
        )
        print(name, origin[[0, 2, 1]] * [1, -1, 1])
    scene.export("source/parts.glb" if split else "yolumo.glb")
    print("顶点、三角形", len(p), len(f), scene.bounds)


if __name__ == "__main__":
    build("--parts" in sys.argv)
