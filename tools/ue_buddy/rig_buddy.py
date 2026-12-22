"""Blender 脚本：把拆好块的模型（.glb）自动加骨骼、做好一套动作，导出给虚幻用的 .fbx。

“虚幻打包”方案：小动物模型在游戏里要有真骨骼动画、用自己的受光照材质。
这一步在 Blender 里做（不用手绑骨骼）：

    blender -b -P tools/ue_buddy/rig_buddy.py -- 小动物模型.glb 输出.fbx [--height 42] [--preview 预览文件夹]

做了什么：
1. 读入模型。各块按名字认部位（和设置页导入的规则一样）：head 头、arm 手、leg 腿、wing 翅膀、skirt 裙摆、tail 尾巴、
   ear 耳朵、hair 头发，带 L/R 或 左/右；认不出的都算身子。
2. 摆正：缩放到 --height 厘米高，脚底放在原点，面朝 -Y（Blender 的正面）。
3. 加骨骼：root（脚底）→ body（身子中心）→ 每个部位一根骨头，关节用那块的原点（在 Blender 里设到肩、脖子、尾根最好），
   没设就按部位猜（手取最上面一截、头取最下面一截、尾巴取离身子最近的一截）。每块整块跟着自己的骨头动（不会扭曲变形）。
4. 做动作（30 帧/秒，都在原地，不带位移）：
   idle 待机、walk 走路、fly 飞、flyfast 快飞、hover 悬停、talk 说话，
   以及小动作 stretch 伸懒腰、look 东张西望、spin 转圈、hop 蹦、wag 甩尾、wave 挥手、scratch 挠头、doze 打瞌睡。
   没有对应部位的动作照样导出（比如没有尾巴，甩尾就只有身子晃）。
5. 导出 .fbx：一个骨骼模型 + 每个动作一段（虚幻导入时每段变成一个动作资源）。贴图一起打进去。
--turn / --unlift：先改“定型姿势”再绑骨头（小动物模型一直拎着裙角、尾巴翘向一边，飞起来不合理）。
    --turn 部位:轴:角度    绕那块的原点（关节）转，轴是 X/Y/Z（Blender 坐标，面朝 -Y），可写多次；
                          比如 arm.L:Y:85 把举着的左手放下，tail:Z:62 把尾巴转到身后。
    --unlift 方向,下压,收拢[,腰高]   把裙子朝某个方向（-x/+x/-y/+y）被拎起的那片压回去：
                          越靠那个方向、越靠下摆，往下压“下压×身高”、往里收“收拢”比例；腰高（身高比例，默认 0.66）以上不动。
    小动物模型的飞行姿势：--turn arm.L:Y:85 --turn arm.R:Y:-28 --turn tail:Z:62 --turn tail:X:-10 --unlift -x,0.125,0.4
--preview：每个动作截四帧，并拼成一张总图 _sheet.png，方便先看效果再进虚幻（--preview-size 改单帧大小，默认 512）。
"""
import math
import os
import re
import sys

import bpy
from mathutils import Euler, Matrix, Vector

FPS = 30

# ---------------- 参数
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 2:
    raise SystemExit("用法：blender -b -P rig_buddy.py -- 输入.glb 输出.fbx [--height 42] [--preview 文件夹] [--preview-size 512]")
SRC, OUT = argv[0], argv[1]
HEIGHT_CM = 42.0
PREVIEW = None
PREVIEW_SIZE = 512
TURNS = []      # --turn 部位:轴:角度，比如 arm.L:Y:85（绕那块的原点转，改“定型姿势”）
UNLIFTS = []    # --unlift 方向,下压,收拢[,腰高]，比如 -x,0.125,0.4（把被手拎起的裙角压回去）
i = 2
while i < len(argv):
    if argv[i] == "--height":
        HEIGHT_CM = float(argv[i + 1])
        i += 2
    elif argv[i] == "--preview":
        PREVIEW = argv[i + 1]
        i += 2
    elif argv[i] == "--preview-size":
        PREVIEW_SIZE = int(argv[i + 1])
        i += 2
    elif argv[i] == "--turn":
        TURNS.append(argv[i + 1])
        i += 2
    elif argv[i] == "--unlift":
        UNLIFTS.append(argv[i + 1])
        i += 2
    else:
        raise SystemExit("不认识的参数：" + argv[i])

# ---------------- 部位名（和 companion/spiritpal/skins.py 的 part_role 一致）
KINDS = [
    ("hair", ("hair", "头发", "发")), ("head", ("head", "头", "脸", "face")),
    ("arm", ("arm", "hand", "手", "臂", "胳膊")), ("leg", ("leg", "foot", "腿", "脚")),
    ("wing", ("wing", "翅")), ("skirt", ("skirt", "dress", "apron", "裙", "围裙")),
    ("tail", ("tail", "尾")), ("ear", ("ear", "耳")),
]


def part_role(name, x_center):
    n = name.lower()
    kind = None
    for k, words in KINDS:
        if any(w in n for w in words):
            kind = k
            break
    if kind is None:
        return ""
    if kind in ("head", "skirt", "tail", "hair"):
        return kind
    side = None
    if re.search(r"(^|[^a-z])(l|left)([^a-z]|$)", n) or "左" in n or n.endswith(".l") or n.endswith("_l"):
        side = "l"
    elif re.search(r"(^|[^a-z])(r|right)([^a-z]|$)", n) or "右" in n or n.endswith(".r") or n.endswith("_r"):
        side = "r"
    if side is None:
        side = "l" if x_center > 0 else "r"     # 面朝 -Y 时，角色的左边在 +X
    return f"{kind}_{side}"


# ---------------- 读模型
bpy.ops.wm.read_factory_settings(use_empty=True)
ext = os.path.splitext(SRC)[1].lower()
if ext in (".glb", ".gltf"):
    bpy.ops.import_scene.gltf(filepath=SRC)
elif ext == ".fbx":
    bpy.ops.import_scene.fbx(filepath=SRC)
elif ext == ".obj":
    bpy.ops.wm.obj_import(filepath=SRC)
else:
    raise SystemExit("只认 .glb / .gltf / .fbx / .obj")

meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not meshes:
    raise SystemExit("模型里没有网格")
# 去掉模型自带的骨骼（拆块模型一般没有；有也不用，下面重新绑）
for o in list(bpy.context.scene.objects):
    if o.type == "ARMATURE":
        for m in meshes:
            for mod in list(m.modifiers):
                if mod.type == "ARMATURE":
                    m.modifiers.remove(mod)
        bpy.data.objects.remove(o)

# 记下每块的原点（关节），再把变换应用掉
origins = {}
for m in meshes:
    origins[m.name] = m.matrix_world.translation.copy()
    m.parent = None
bpy.ops.object.select_all(action="DESELECT")
for m in meshes:
    m.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


# ---------------- 改定型姿势（--turn / --unlift）
def world_verts(o):
    return [v.co.copy() for v in o.data.vertices]


def turn_part(spec):
    try:
        name, axis, deg = spec.rsplit(":", 2)
        deg = float(deg)
    except ValueError:
        raise SystemExit("--turn 要写成 部位:轴:角度，比如 arm.L:Y:85")
    axis = axis.upper()
    if axis not in ("X", "Y", "Z"):
        raise SystemExit("--turn 的轴只能是 X / Y / Z：" + spec)
    hits = [m for m in meshes if m.name.lower() == name.lower()]
    if not hits:
        raise SystemExit("--turn 找不到部位 %s（有：%s）" % (name, "、".join(m.name for m in meshes)))
    for m in hits:
        piv = origins[m.name]
        T = Matrix.Translation(piv) @ Matrix.Rotation(math.radians(deg), 4, axis) @ Matrix.Translation(-piv)
        m.data.transform(T)
        m.data.update()
    print("定型姿势：%s 绕 %s 轴转 %g 度" % (name, axis, deg))


def unlift(spec):
    bits = spec.split(",")
    try:
        side, drop, squeeze = bits[0].strip().lower(), float(bits[1]), float(bits[2])
        waist_k = float(bits[3]) if len(bits) > 3 else 0.66
    except (IndexError, ValueError):
        raise SystemExit("--unlift 要写成 方向,下压,收拢[,腰高]，比如 -x,0.125,0.4")
    dirs = {"-x": (-1, 0), "+x": (1, 0), "x": (1, 0), "-y": (0, -1), "+y": (0, 1), "y": (0, 1)}
    if side not in dirs:
        raise SystemExit("--unlift 方向只能是 -x/+x/-y/+y：" + spec)
    dx, dy = dirs[side]
    vs = [v for m in meshes for v in world_verts(m)]
    zlo = min(v.z for v in vs)
    hgt = max(v.z for v in vs) - zlo
    feet = [v for v in vs if v.z < zlo + 0.05 * hgt] or vs     # 中轴：脚底那一圈的中心（不受裙子歪的影响）
    cx = sum(v.x for v in feet) / len(feet)
    cy = sum(v.y for v in feet) / len(feet)
    waist = zlo + waist_k * hgt
    # 那个方向上裙摆最低处有多高（只看离中轴够远的点，不算腿）
    hem = None
    for m in meshes:
        if part_role(m.name, 0):
            continue
        for v in m.data.vertices:
            p = v.co
            r = math.hypot(p.x - cx, p.y - cy)
            if r > 0.08 * hgt and p.z < waist and ((p.x - cx) * dx + (p.y - cy) * dy) > 0.97 * r:
                hem = p.z if hem is None else min(hem, p.z)
    if hem is None or waist - hem < 1e-6:
        print("裙角：%s 方向没找到要压的裙子，跳过" % side)
        return
    n = 0
    for m in meshes:
        if part_role(m.name, 0):        # 只动身子（裙子在身子里）；手、头、尾巴各自另转
            continue
        for v in m.data.vertices:
            p = v.co
            if p.z >= waist:
                continue
            ox, oy = p.x - cx, p.y - cy
            r = math.hypot(ox, oy)
            if r < 0.08 * hgt:
                continue
            w = max(0.0, (ox * dx + oy * dy) / r) ** 1.5      # 越靠那个方向越多
            kz = min(1.0, (waist - p.z) / (waist - hem))         # 越靠下摆越多
            kz *= min(1.0, max(0.0, (p.z - zlo - 0.10 * hgt) / (0.06 * hgt)))   # 脚和鞋（身高 10% 以下）不动
            kk = w * kz
            if kk <= 0:
                continue
            s = 1 - squeeze * kk
            # 拎起的方向上收拢多些，侧面少收一点
            sx = s if dx else 1 - 0.25 * squeeze * kk
            sy = s if dy else 1 - 0.25 * squeeze * kk
            v.co = Vector((cx + ox * sx, cy + oy * sy, p.z - drop * hgt * kk))
            n += 1
        m.data.update()
    print("裙角：%s 方向压回 %d 个点（下摆原来高 %.2f，腰 %.2f）" % (side, n, hem - zlo, waist - zlo))


for spec in TURNS:
    turn_part(spec)
for spec in UNLIFTS:
    unlift(spec)


allv = [v for m in meshes for v in world_verts(m)]
lo = Vector((min(v.x for v in allv), min(v.y for v in allv), min(v.z for v in allv)))
hi = Vector((max(v.x for v in allv), max(v.y for v in allv), max(v.z for v in allv)))
h = hi.z - lo.z
if h <= 1e-9:
    raise SystemExit("模型是平的")
k = (HEIGHT_CM / 100.0) / h          # Blender 里 1 = 1 米
shift = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
for m in meshes:
    for v in m.data.vertices:
        v.co = (v.co - shift) * k
    m.data.update()
for name in origins:
    origins[name] = (origins[name] - shift) * k
H = HEIGHT_CM / 100.0                # 摆正后的高度（米）

# ---------------- 部位和关节
parts = []        # (物体, 角色, 关节)
for m in meshes:
    vs = world_verts(m)
    xc = sum(v.x for v in vs) / len(vs)
    role = part_role(m.name, xc)
    parts.append([m, role, None])
body_vs = [v for m, r, _ in parts if not r for v in world_verts(m)] or allv
body_c = sum((v for v in body_vs), Vector()) / len(body_vs) if body_vs is not allv else Vector((0, 0, H / 2))
if body_vs is allv:
    body_c = Vector((0, 0, H / 2))
for p in parts:
    m, role, _ = p
    if not role:
        continue
    org = origins.get(m.name)
    vs = world_verts(m)
    # 在 Blender 里把这块的原点设到了关节上（原点落在这块的包围盒里、又不在正中间）就用它；
    # 原点还在整个模型的原点（导出时没设，常见）就按部位猜
    cen = sum(vs, Vector()) / len(vs)
    blo = Vector((min(v.x for v in vs), min(v.y for v in vs), min(v.z for v in vs)))
    bhi = Vector((max(v.x for v in vs), max(v.y for v in vs), max(v.z for v in vs)))
    pad = (bhi - blo) * 0.1
    inside = org is not None and all(blo[a] - pad[a] <= org[a] <= bhi[a] + pad[a] for a in range(3))
    if inside and (org - cen).length > 0.15 * (bhi - blo).length:
        p[2] = org
        continue
    kind = role.split("_")[0]
    zs = sorted(v.z for v in vs)
    if kind in ("arm", "leg", "skirt", "hair"):
        th = zs[int(len(zs) * 0.85)]
        sel = [v for v in vs if v.z >= th]
    elif kind == "head":
        th = zs[int(len(zs) * 0.15)]
        sel = [v for v in vs if v.z <= th]
    else:
        ds = sorted((v - body_c).length for v in vs)
        th = ds[int(len(ds) * 0.12)]
        sel = [v for v in vs if (v - body_c).length <= th]
    p[2] = sum(sel, Vector()) / len(sel)

# 同一个角色有几块（比如头发分了好几块）就合在一根骨头上，关节取平均
bones = {}
for m, role, piv in parts:
    if role:
        bones.setdefault(role, []).append(piv)
bones = {r: sum(ps, Vector()) / len(ps) for r, ps in bones.items()}

# ---------------- 建骨骼（每根骨头都竖直朝上、不转，骨头的局部轴和世界轴一致，方便下面按世界轴写动作）
arm_data = bpy.data.armatures.new("BuddyRig")
rig = bpy.data.objects.new("BuddyRig", arm_data)
bpy.context.scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
eb = arm_data.edit_bones
L = H * 0.15


def add_bone(name, head, parent=None):
    b = eb.new(name)
    b.head = head
    b.tail = head + Vector((0, 0, L))
    b.roll = 0
    if parent:
        b.parent = eb[parent]
    return b


add_bone("root", Vector((0, 0, 0)))
add_bone("body", body_c.copy(), "root")
for role, piv in sorted(bones.items()):
    add_bone(role, piv.copy(), "body")
bpy.ops.object.mode_set(mode="OBJECT")

# ---------------- 合成一个网格，每块整块跟自己的骨头
for m, role, _ in parts:
    vg = m.vertex_groups.new(name=role or "body")
    vg.add(list(range(len(m.data.vertices))), 1.0, "REPLACE")
bpy.ops.object.select_all(action="DESELECT")
for m, _, _ in parts:
    m.select_set(True)
bpy.context.view_layer.objects.active = parts[0][0]
if len(parts) > 1:
    bpy.ops.object.join()
buddy = bpy.context.view_layer.objects.active
buddy.name = "Buddy"
# 检查贴图坐标：合并时各块的 UV 层名字不一样，会多出几层、有的块落在 (0,0) 上，游戏里整只变成一个颜色
uvl = buddy.data.uv_layers
if len(uvl):
    uv0 = uvl[0].data
    n = len(uv0)
    zero = sum(1 for d in uv0 if abs(d.uv.x) < 1e-6 and abs(d.uv.y) < 1e-6)
    uniq = len({(round(d.uv.x, 4), round(d.uv.y, 4)) for d in uv0})
    print(f"贴图坐标：{len(uvl)} 层（{', '.join(l.name for l in uvl)}），第一层 {n} 个点，落在 (0,0) 的 {zero} 个，不同坐标 {uniq} 个")
else:
    print("贴图坐标：没有！游戏里贴图会是一个颜色")
buddy.data.name = "Buddy"
mod = buddy.modifiers.new("Armature", "ARMATURE")
mod.object = rig
buddy.parent = rig

# ---------------- 动作
s = math.sin
pi2 = 2 * math.pi


def bell(u, edge=0.2):
    if u <= 0 or u >= 1:
        return 0.0
    a = min(1.0, u / edge, (1 - u) / edge)
    return a * a * (3 - 2 * a)


def has(role):
    return role in bones


# 每个动作：(帧数, 是否循环, f(u) -> {骨头: (前俯, 侧倾, 转头, 抬高米, 缩放)})
# 前俯：绕世界 X 轴（正值往前 -Y 倒）；侧倾：绕世界 Y 轴（正值往角色右边倒）；转头：绕 Z（正值往角色左边转）
def pose(**kw):
    return kw


def idle(u):
    p = u * pi2
    return pose(
        body=(s(p) * 2, s(p + 1.3) * 3, 0, abs(s(p)) * 0.02 * H, 1 + s(p) * 0.02),
        head=(s(p * 2) * 3, s(p + 0.8) * 4, s(p + 2.1) * 8, 0, 1),
        arm_l=(s(p) * 6, -8 - 3 * s(p), 0, 0, 1), arm_r=(-s(p) * 6, 8 + 3 * s(p), 0, 0, 1),
        tail=(s(p) * 4, 0, s(p * 2) * 14, 0, 1), skirt=(s(p * 2) * 2, s(p * 2 + 0.5) * 3, 0, 0, 1),
        wing_l=(0, -10 - 8 * s(p * 2), 0, 0, 1), wing_r=(0, 10 + 8 * s(p * 2), 0, 0, 1),
        ear_l=(0, -s(p * 2) * 5, 0, 0, 1), ear_r=(0, s(p * 2) * 5, 0, 0, 1),
    )


def walk(u):
    p = u * pi2
    st = s(p)
    if not (has("leg_l") or has("leg_r")):
        # 没有腿（比如小动物模型是长裙）：靠左右摇摆 + 每步一颠来表现走路，幅度要大才看得出不是待机
        step = abs(st)
        return pose(
            body=(6 + step * 3, st * 11, st * 7, step * 0.08 * H, 1 - step * 0.03),
            head=(-step * 6, -st * 7, -st * 4, 0, 1),
            arm_l=(st * 32, -14, 0, 0, 1), arm_r=(-st * 32, 14, 0, 0, 1),
            tail=(6, 0, st * 26, 0, 1), skirt=(-step * 6, -st * 9, st * 5, 0, 1),
            wing_l=(0, -15, 0, 0, 1), wing_r=(0, 15, 0, 0, 1),
            ear_l=(0, -step * 10, 0, 0, 1), ear_r=(0, step * 10, 0, 0, 1),
        )
    return pose(
        body=(4, st * 6, st * 4, abs(st) * 0.06 * H, 1),
        head=(-abs(st) * 4, -st * 4, 0, 0, 1),
        leg_l=(-st * 28, 0, 0, 0, 1), leg_r=(st * 28, 0, 0, 0, 1),
        arm_l=(st * 20, -10, 0, 0, 1), arm_r=(-st * 20, 10, 0, 0, 1),
        tail=(4, 0, st * 16, 0, 1), skirt=(-abs(st) * 4, st * 4, 0, 0, 1),
        wing_l=(0, -15, 0, 0, 1), wing_r=(0, 15, 0, 0, 1),
    )


def fly_like(speed, tilt):
    def f(u):
        p = u * pi2 * 2      # 一个循环扇两下
        flap = s(p)
        bob = s(p - 0.8)     # 身体跟着扇的节奏一起一落，比扇动慢半拍
        return pose(
            body=(tilt, s(u * pi2) * 5, s(u * pi2) * 3, (0.04 + 0.03 * speed) * H * bob, 1),
            head=(-tilt * 0.6 - bob * 4, -s(u * pi2) * 3, s(u * pi2) * 6, 0, 1),
            arm_l=(-15 * speed, -(60 + 35 * flap), 0, 0, 1), arm_r=(-15 * speed, 60 + 35 * flap, 0, 0, 1),
            wing_l=(0, -(40 + 40 * flap), 0, 0, 1), wing_r=(0, 40 + 40 * flap, 0, 0, 1),
            leg_l=(20 * speed, 0, 0, 0, 1), leg_r=(20 * speed, 0, 0, 0, 1),
            # 裙摆和尾巴往后飘，并跟着扇动甩
            tail=(-12 * speed - 6 * bob, 0, s(p * 1.5) * (24 + 12 * speed), 0, 1),
            skirt=(-(8 + 14 * speed) - 5 * bob, s(p) * 4, 0, 0, 1),
            ear_l=(0, -8 * flap, 0, 0, 1), ear_r=(0, 8 * flap, 0, 0, 1),
        )
    return f


def talk(u):
    p = u * pi2
    return pose(body=(s(p * 2) * 2, 0, 0, 0, 1 + abs(s(p * 2)) * 0.02),
                head=(s(p * 2) * 8, s(p) * 4, 0, 0, 1),
                arm_r=(-20 - 10 * s(p * 2), 20, 0, 0, 1), arm_l=(0, -8, 0, 0, 1),
                tail=(0, 0, s(p) * 10, 0, 1))


def stretch(u):
    up = bell(u, 0.3)
    return pose(body=(-6 * up, 0, 0, 0.04 * H * up, 1 + 0.06 * up), head=(-18 * up, 0, 0, 0, 1),
                arm_l=(0, -150 * up, 0, 0, 1), arm_r=(0, 150 * up, 0, 0, 1))


def look(u):
    y = s(u * pi2) * 40 * bell(u, 0.15)
    return pose(body=(0, 0, y * 0.25, 0, 1), head=(-4 * bell(u), 0, y, 0, 1))


def spin(u):
    sm = u * u * (3 - 2 * u)
    hop = s(u * math.pi)
    return pose(body=(0, 0, 360 * sm, 0.1 * H * hop, 1), skirt=(-8 * hop, 0, 0, 0, 1))


def hop(u):
    kk = (u * 2) % 1
    up = max(0.0, s(kk * math.pi))
    return pose(body=(0, 0, 0, 0.2 * H * up, 1 + 0.05 * up), arm_l=(0, -40 * up, 0, 0, 1), arm_r=(0, 40 * up, 0, 0, 1),
                ear_l=(0, -15 * up, 0, 0, 1), ear_r=(0, 15 * up, 0, 0, 1))


def wag(u):
    b = bell(u, 0.15)
    return pose(body=(0, s(u * pi2 * 4) * 4 * b, 0, 0, 1), tail=(6 * b, 0, s(u * pi2 * 5) * 35 * b, 0, 1))


def wave(u):
    b = bell(u, 0.2)
    side = "arm_r" if has("arm_r") else "arm_l"
    sg = 1 if side == "arm_r" else -1
    d = {"body": (0, sg * 3 * b, 0, 0, 1), "head": (0, sg * 8 * b, 0, 0, 1)}
    d[side] = (s(u * pi2 * 3) * 25 * b, sg * 140 * b, 0, 0, 1)
    return d


def scratch(u):
    b = bell(u, 0.25)
    side = "arm_l" if has("arm_l") else "arm_r"
    sg = -1 if side == "arm_l" else 1
    d = {"head": (0, -sg * 10 * b, 0, 0, 1)}
    d[side] = (-30 * b + s(u * pi2 * 6) * 8 * b, sg * 150 * b, 0, 0, 1)
    return d


def doze(u):
    sink = (u / 0.85) ** 2 if u < 0.85 else max(0.0, 1 - (u - 0.85) / 0.05)
    jolt = s((u - 0.85) / 0.12 * math.pi) if 0.85 < u < 0.97 else 0
    return pose(body=(4 * sink, 0, 0, -0.03 * H * sink + 0.03 * H * jolt, 1),
                head=(28 * sink - 10 * jolt, 6 * sink, 0, 0, 1),
                arm_l=(0, 5 * sink, 0, 0, 1), arm_r=(0, -5 * sink, 0, 0, 1))


ACTIONS = [
    ("idle", 60, idle), ("walk", 24, walk), ("fly", 24, fly_like(0.5, 12)), ("flyfast", 18, fly_like(1.0, 24)),
    ("hover", 36, fly_like(0.2, 3)), ("talk", 30, talk),
    ("stretch", 78, stretch), ("look", 90, look), ("spin", 48, spin), ("hop", 42, hop), ("wag", 66, wag),
    ("wave", 72, wave), ("scratch", 66, scratch), ("doze", 120, doze),
]


rig.animation_data_create()
pb = rig.pose.bones
for b in pb:
    b.rotation_mode = "XYZ"
made = []
for name, frames, fn in ACTIONS:
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    rig.animation_data.action = act
    for f in range(frames + 1):
        u = f / frames
        d = fn(u)
        for b in pb:
            v = d.get(b.name)
            if v is None:
                v = (0, 0, 0, 0, 1)
            pitch, roll, yaw, lift, sc = v
            if b.name.startswith(("arm_", "wing_")):
                # 上面写手和翅膀时，侧倾的正负按“往外张开”记：左手（+X 那边）往外张＝整根骨头往右倒，所以这里取反
                roll = -roll
            # 骨头局部轴：X=世界 X，Y=世界 Z（骨头方向），Z=世界 -Y
            # 世界：前俯绕 X（往 -Y 倒是 +），侧倾往角色右边（-X）倒＝绕世界 Y 转负角，转头绕世界 Z
            b.rotation_euler = Euler((math.radians(pitch), math.radians(yaw), math.radians(roll)), "XYZ")
            b.location = Vector((0, lift, 0))        # 骨头局部 Y＝世界向上
            b.scale = Vector((1 + (sc - 1) * 0.5, sc, 1 + (sc - 1) * 0.5))
            b.keyframe_insert("rotation_euler", frame=f + 1)
            b.keyframe_insert("location", frame=f + 1)
            b.keyframe_insert("scale", frame=f + 1)
    made.append((name, frames))
    # 放进 NLA 轨道（导出时每个动作一段）
    tr = rig.animation_data.nla_tracks.new()
    tr.name = name
    strip = tr.strips.new(name, 1, act)
    tr.mute = True
rig.animation_data.action = None

scene = bpy.context.scene
scene.render.fps = FPS
scene.frame_start = 1
scene.frame_end = max(fr for _, fr in made) + 1

# ---------------- 预览（每个动作 4 帧，正面偏一点的角度，拼成一张图）
if PREVIEW:
    os.makedirs(PREVIEW, exist_ok=True)
    try:
        # 正交相机，按模型高度取景，人物占画面约八成高
        cam_d = bpy.data.cameras.new("cam")
        cam_d.type = "ORTHO"
        cam_d.ortho_scale = H * 1.45
        cam = bpy.data.objects.new("cam", cam_d)
        scene.collection.objects.link(cam)
        aim = Vector((0, 0, H * 0.55))
        cam.location = aim + Vector((0.45, -1.0, 0.18)).normalized() * H * 4
        cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.camera = cam
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.display.shading.light = "STUDIO"
        scene.display.shading.color_type = "VERTEX" if not any(img for img in bpy.data.images) else "TEXTURE"
        # 中灰背景：深色衣服在黑底上看不清
        scene.display.shading.background_type = "VIEWPORT"
        scene.display.shading.background_color = (0.42, 0.44, 0.47)
        scene.world = scene.world or bpy.data.worlds.new("w")
        scene.world.color = (0.42, 0.44, 0.47)
        scene.view_settings.view_transform = "Standard"
        R = PREVIEW_SIZE
        scene.render.resolution_x = R
        scene.render.resolution_y = R
        scene.render.resolution_percentage = 100
        scene.render.film_transparent = False
        shots = []
        for name, frames in made:
            rig.animation_data.action = bpy.data.actions[name]
            row = []
            for j, fr in enumerate((1, frames // 4 + 1, frames // 2 + 1, frames * 3 // 4 + 1)):
                scene.frame_set(fr)
                fp = os.path.join(PREVIEW, f"{name}_{j}.png")
                scene.render.filepath = fp
                bpy.ops.render.render(write_still=True)
                row.append(fp)
            shots.append(row)
        rig.animation_data.action = None
        # 拼成一张总图（每行一个动作，四帧）
        try:
            import numpy as np
            cell = R // 2
            sheet = np.zeros((cell * len(shots), cell * 4, 4), dtype=np.float32)
            for r, row in enumerate(shots):
                for c, fp in enumerate(row):
                    img = bpy.data.images.load(fp)
                    img.scale(cell, cell)
                    px = np.array(img.pixels[:], dtype=np.float32).reshape(cell, cell, 4)
                    y0 = (len(shots) - 1 - r) * cell     # Blender 图片的第 0 行在最下面
                    sheet[y0:y0 + cell, c * cell:(c + 1) * cell] = px
                    bpy.data.images.remove(img)
            out = bpy.data.images.new("sheet", cell * 4, cell * len(shots), alpha=True)
            out.pixels = sheet.ravel().tolist()
            out.filepath_raw = os.path.join(PREVIEW, "_sheet.png")
            out.file_format = "PNG"
            out.save()
            print("总图：", out.filepath_raw, "（从上到下：" + "、".join(n for n, _ in made) + "）")
        except Exception as e:  # noqa: BLE001
            print("总图没拼出来：", e)
        print("预览：", PREVIEW)
    except Exception as e:  # noqa: BLE001
        print("预览没出来（不影响导出）：", e)

# ---------------- 导出
for tr in rig.animation_data.nla_tracks:
    tr.mute = False
bpy.ops.object.select_all(action="DESELECT")
rig.select_set(True)
buddy.select_set(True)
bpy.ops.export_scene.fbx(
    filepath=OUT, use_selection=True, object_types={"ARMATURE", "MESH"},
    apply_unit_scale=True, apply_scale_options="FBX_SCALE_UNITS", add_leaf_bones=False,
    bake_anim=True, bake_anim_use_all_actions=True, bake_anim_use_nla_strips=False,
    bake_anim_force_startend_keying=True, bake_anim_simplify_factor=0.0,
    path_mode="COPY", embed_textures=True, mesh_smooth_type="FACE",
)
print("骨头：", ", ".join(["root", "body"] + sorted(bones)))
print("动作：", ", ".join(f"{n}({f}帧)" for n, f in made))
print("OK", OUT)
