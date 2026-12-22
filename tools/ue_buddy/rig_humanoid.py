"""Blender 脚本：给“人形”角色（比如奥瑞莉 Aurelia）加一套能柔和弯曲的骨骼，摆飞行姿势，出预览图。

和 rig_buddy.py 的区别：rig_buddy.py 是每块整块跟一根骨头硬转（适合小动物模型那种拆块模型）；
这里是真正的蒙皮：肩、肘、膝、腰这些关节处的顶点按离骨头的远近分权重，弯起来是柔和的。
另外给裙摆加 8 根骨头、每条双马尾加 5 节骨链，飞的时候能往后飘。

    blender -b -P tools/ue_buddy/rig_humanoid.py -- 输入.glb 输出文件夹 [--preview]
    （也可以 pip install bpy 后直接 python rig_humanoid.py -- ...）

两种体型（--profile）：
- girl（默认）：奥瑞莉那种穿裙子、双马尾、由很多零件拼成的人形，下面 1～8 步都按她写的。
- creature（yolumo 用的）：一整块连着的圆身子小动物，没有裙子、头发。关节表用 CREATURE_JOINTS
  （在模型上量的），不分零件、不补髋，接缝顶点合并后用 Blender 自动权重；姿势用 c_float_ops / c_fly_ops
  （手垂在肚子两侧、飞时略前倾收腿、说话只转头）；默认不调暖白、不调鲜艳，先看原色；眨眼压扁到 0.02（写进姿势表）。
    python tools/ue_buddy/rig_humanoid.py -- assets/models/yolumo/yolumo.glb 输出文件夹 --profile creature --rotor --bake-shading 0.35 --doze-fx --preview

做了什么：
1. 读入模型，按“互不相连的部件”分组，再按位置认出是头、双马尾、身子、袖子、手臂、手指、裙子、腿、鞋。
2. 补结构（检查发现衣服下面没有身体）：在裙子里补一个髋部（白色衬裤），腿往后弯时大腿根不会露出空洞。
   手臂上端藏在袖子里，袖子和上臂绑在同一根骨头上，抬手时一起动，不会露缝。
3. 加骨骼（关节位置在 JOINTS 里，按 Aurelia 量好的；换别的模型要重新量）。
4. 算权重：每个顶点只在“它那类部件允许的骨头”里，按到骨头线段的距离分权重（距离 4 次方反比，最多 3 根）。
   裙摆按高度从髋部渐变到裙摆骨头。
5. 摆飞行姿势（照设定图）：身体前倾、双臂往后张开、一条腿往后弯、双马尾往后飘。
6. 做 14 段动作（名字和 rig_buddy.py 一样：idle walk hover fly flyfast talk stretch look spin hop wag wave scratch doze），
   飞行类动作都在第 5 步的姿势上加起伏；双马尾和裙摆带波浪，越往梢越慢半拍。
7. 导出前（实机第一轮后改）：默认把飞行姿势做成静止姿势（--rest fly），因为游戏只能用 Lua 每帧转几根骨头，
   放打包动作会崩；上臂、大腿、头、裙摆总根、双马尾总根用游戏认的名字（arm_l arm_r leg_l leg_r head skirt hair），
   Lua 在飞行姿势上叠小幅摆动。导出时缩到 --height 厘米（默认 43，游戏里 BuddyScale=1）、转 --turn 度（默认 90，实机测定；游戏里 BuddyYaw=0）。
   进虚幻打包时颜色用（实测定的 V1：饱和度 1.45、亮度 0.95、对比 1.35，比之前的 D/W 不发灰）：
   build_buddy_pak.ps1 ... -Name Aurelia -WithMaterial -ExtraArgs '--vec="Albedo_Controls=1.45,0.95,1.35,0"'
   贴图白色改暖白（--warm-whites，默认开）；贴图预先调鲜艳（--tex-vivid，默认 1，抵消游戏写实材质的压淡）；游戏里 config 的 BuddyMatScalars 把粗糙度下限提到 0.85，少吃竹林的绿色反光
8. 关键姿势表 pose_<名字>.lua（游戏放打包动作必崩）：从动作里挑几帧，写每根骨头相对静止姿势的转角，
   拷到 game-mod/ue4ss/Mods/SpiritPal/Scripts/，游戏里 uebuddy.lua 按状态在这几个姿势之间平滑切换。
9. 输出：<名字>.fbx（骨骼模型 + 14 段动作，直接给 build_buddy_pak.ps1）、rigged.blend、<名字>_rigged.glb，
   --preview 时出 preview_rest.png、preview_fly.png（各四个角度）和 preview_actions.png（每段动作 4 帧）。
"""
import math
import os
import sys

import bpy  # 必须在 bmesh 之前（用 pip 装的 bpy 时）
import bmesh
import numpy as np
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 2:
    raise SystemExit("用法：rig_humanoid.py -- 输入.glb 输出文件夹 [--preview] [--size 512] [--height 43] [--rest fly|a] [--turn 90]"
                     " [--profile girl|creature]")
SRC, OUT = argv[0], argv[1]
# 体型：girl = 奥瑞莉那种穿裙子、双马尾、拆成很多零件的人形（默认）；
# creature = yolumo 那种一整块连着的圆身子小动物（没有裙子、头发），关节表用 CREATURE_JOINTS，权重用 Blender 自动权重
PROFILE = argv[argv.index("--profile") + 1] if "--profile" in argv else "girl"
if PROFILE not in ("girl", "creature"):
    raise SystemExit("--profile 只能是 girl 或 creature：" + PROFILE)
CREATURE = PROFILE == "creature"
PREVIEW = "--preview" in argv
SIZE = int(argv[argv.index("--size") + 1]) if "--size" in argv else 512
# 导出高度（厘米）。实机：160 厘米原大要 BuddyScale=0.27 才和小动物模型一样大（约 43 厘米）。导出时直接缩好，游戏里 BuddyScale=1
HEIGHT_CM = float(argv[argv.index("--height") + 1]) if "--height" in argv else 43.0
# 静止姿势：fly（默认）= 把飞行姿势做成模型的静止姿势。实机：游戏只能“Lua 每帧转几根骨头”（放打包动作会崩），
# 静止姿势是 A 字站姿的话，她在游戏里就一直站着悬空。a = 保留原来的 A 字站姿（以后能放动作了再用）
REST = argv[argv.index("--rest") + 1] if "--rest" in argv else "fly"
# 导出前绕竖轴转几度（Blender 里逆时针为正；虚幻里相当于 BuddyYaw 取反）。
# 实机第三轮：转 180 度导出后要 BuddyYaw=90 才对（跑远看到后脑勺、朝镜头跑看到脸），所以默认转 90 度，游戏里 BuddyYaw=0
TURN_DEG = float(argv[argv.index("--turn") + 1]) if "--turn" in argv else 90.0
# 白色部分（裙子、丝袜、袖子）往暖白、米白靠，再压暗一点：实机游戏的光把白裙子、白丝袜照得发蓝发白，
# 像灯笼一样亮；打包调色参数和混合图都试过，几乎没用。--warm-whites 0 关掉
WARM_WHITES = float(argv[argv.index("--warm-whites") + 1]) if "--warm-whites" in argv else (0.0 if CREATURE else 1.0)
# 对比（DigitalLife 的卡通材质 vs 游戏借来的写实材质）：同一张贴图在写实材质下被光照和色调映射压淡，
# 发白发灰。打包前先在贴图上补回来：饱和度、对比度提高，亮部压一点。--tex-vivid 0 关掉，1 是默认强度
# 小动物（--profile creature）默认 0：yolumo 要先看原图配色进游戏的样子，再定补偿
TEX_VIVID = float(argv[argv.index("--tex-vivid") + 1]) if "--tex-vivid" in argv else (0.0 if CREATURE else 1.0)
# 不受光版又黄又亮，要莫兰迪那种不那么亮的颜色。--tex-morandi 饱和度,明度,灰度混合[,对比度]（比如 0.70,0.88,0.10），
# 给不受光版单独出一个包用（配 --tex-vivid 0）；游戏里 BuddyUnlitTexture 写这个包的名字，写实版仍用原来的包
TEX_MORANDI = ([float(x) for x in argv[argv.index("--tex-morandi") + 1].split(",")]
               if "--tex-morandi" in argv else None)
# yolumo 头顶加一个会转的小螺旋桨（两片叶子形桨叶 + 圆帽座 + 短杆，不照搬现有作品的道具）。
# --rotor 加上；单独一根 rotor 骨头挂在 head 下面，游戏里 Lua 转它（uebuddy.lua 的 rotorStep）。只对 --profile creature
ROTOR = "--rotor" in argv
# --doze-fx 加上：打瞌睡时鼻子冒一个泡泡、头顶冒“Zzz”。bubble 骨头挂 head，z1 z2 z3 挂 zzz（zzz 挂 root，
# 游戏里转它让 Z 朝着镜头）。平时游戏里把它们缩到看不见（uebuddy.lua 的 dozeStep）。只对 --profile creature
DOZE_FX = "--doze-fx" in argv
# yolumo 在游戏里（不受光材质）一整块纯黄、没有明暗。--bake-shading 强度（比如 0.35）：
# 用 Cycles 把环境光遮蔽（腋下、腿根、脖子下变暗）和“从上面来的柔光”（头顶、肩膀亮，肚子下面、脚底暗）
# 烘进贴图，乘到原贴图上。光的方向是固定的，但不受光材质也能看出立体感。0 = 不烘
BAKE_SHADING = float(argv[argv.index("--bake-shading") + 1]) if "--bake-shading" in argv else 0.0
# 受光材质版（docs/建模指南.md）：受光版的 glb 按 Skin / Hair / Cloth / Metal 分材质，带法线、
# 粗糙度金属度、AO 贴图。--base-image 画了明暗的颜色图.png：用这张替换底色图（不受光分档包用 <名字>_unlit.png，
# 受光版用 glb 里不画明暗的那张）；同一套 UV，尺寸不同会缩放
BASE_IMAGE = argv[argv.index("--base-image") + 1] if "--base-image" in argv else None
NAME = os.path.splitext(os.path.basename(SRC))[0]
os.makedirs(OUT, exist_ok=True)

# ---------------- 关节位置（Blender 坐标：Z 朝上、脸朝 -Y、角色的左手在 +X），单位米，模型高 1.6
# 按 Aurelia.glb 各部件的截面中心量出来的。左右对称，只写左边（+X），右边自动镜像。
JOINTS = {
    "pelvis": ((0, -0.025, 0.86), (0, -0.03, 1.00)),
    "spine": ((0, -0.03, 1.00), (0, -0.025, 1.12)),
    "chest": ((0, -0.025, 1.12), (0, -0.01, 1.24)),
    "neck": ((0, -0.01, 1.24), (0, -0.01, 1.30)),
    "head": ((0, -0.01, 1.30), (0, -0.01, 1.55)),
    "upperarm.L": ((0.125, 0.015, 1.19), (0.19, 0.02, 1.0)),
    "forearm.L": ((0.19, 0.02, 1.0), (0.245, 0.02, 0.855)),
    "hand.L": ((0.245, 0.02, 0.855), (0.31, 0.02, 0.73)),
    "thigh.L": ((0.068, -0.025, 0.86), (0.066, -0.01, 0.47)),
    "shin.L": ((0.066, -0.01, 0.47), (0.056, 0.0, 0.09)),
    "foot.L": ((0.056, 0.0, 0.09), (0.052, -0.085, 0.02)),
}
PARENT = {
    "pelvis": None, "spine": "pelvis", "chest": "spine", "neck": "chest", "head": "neck",
    "upperarm": "chest", "forearm": "upperarm", "hand": "forearm", "fingers": "hand",
    "thigh": "pelvis", "shin": "thigh", "foot": "shin",
}
# 圆身子小动物 yolumo（建模交付，assets/models/yolumo/README.md 里的肩、肘、腕、髋、膝、踝、脖子坐标）。
# 身高也是 1.6 米；肚子圆、腿短，手臂垂在肚子两侧。--profile creature 时用这张表
CREATURE_JOINTS = {
    "pelvis": ((0, 0.0, 0.53), (0, 0.0, 0.79)),
    "spine": ((0, 0.0, 0.79), (0, 0.005, 1.0)),
    "chest": ((0, 0.005, 1.0), (0, 0.01, 1.2)),
    "neck": ((0, 0.01, 1.2), (0, 0.015, 1.293)),
    "head": ((0, 0.015, 1.293), (0, 0.015, 1.58)),
    "upperarm.L": ((0.256, 0.028, 1.159), (0.452, 0.056, 0.904)),
    "forearm.L": ((0.452, 0.056, 0.904), (0.501, 0.009, 0.67)),
    "hand.L": ((0.501, 0.009, 0.67), (0.52, 0.0, 0.55)),
    "thigh.L": ((0.205, 0.007, 0.526), (0.195, 0.024, 0.3)),
    "shin.L": ((0.195, 0.024, 0.3), (0.197, 0.057, 0.12)),
    "foot.L": ((0.197, 0.057, 0.12), (0.23, -0.1, 0.02)),
}
if CREATURE:
    JOINTS = CREATURE_JOINTS
# 按模型名微调的关节（建模交付时在 README.md 里量好的），没列的关节沿用上面的表。
# velissea（薇莉瑟）：身材几乎照 Aurelia 做的，双马尾、裙子位置都对得上；
# 只有手腕更低、更靠外（0.273, 0.819），膝、踝也略低
MODEL_JOINTS = {
    "velissea": {
        "upperarm.L": ((0.124, 0.013, 1.194), (0.19, 0.019, 0.996)),
        "forearm.L": ((0.19, 0.019, 0.996), (0.273, 0.009, 0.819)),
        "hand.L": ((0.273, 0.009, 0.819), (0.33, 0.0, 0.70)),
        "thigh.L": ((0.069, -0.024, 0.856), (0.062, -0.012, 0.452)),
        "shin.L": ((0.062, -0.012, 0.452), (0.053, -0.005, 0.109)),
        "foot.L": ((0.053, -0.005, 0.109), (0.05, -0.1, 0.02)),
    },
}
JOINTS = {**JOINTS, **MODEL_JOINTS.get(NAME.lower(), {})}
# 手指（手指一直张着、有点呆）：手掌后半截单独一根骨头 fingers，四指连着一起弯（没有一根根的指骨）。
# 手骨缩到指根，指骨从指根到原来的手尖。所有姿势里手指都自然收拢 FINGER_CURL 度（静止姿势也一样），
# 所以姿势表里手指相对手不转，不多调引擎；小动物的手太短，不加
# 实机第一版：绕前后轴弯了 35°，薇莉瑟的手掌其实朝前，手指是往小指那边侧着折的，像断了。
# 改成按手的网格算手掌朝向（见 skin），绕指根那条横线往掌心弯，角度也收小
FINGER_KNUCKLE = 0.58   # 指根在手骨的这个比例处（从手腕算）。薇莉瑟的手掌顶点在 0.3～0.6，手指从 0.6 开始
# 实机放大看：模型手指是五根直圆柱、只有一个指根关节，四指连拇指一起弯像爪子。改成由建模把手直接做成放松微握的样子，
# 这里默认不再弯（0 = 不加指骨）；以后模型手指有了指节再按需打开
FINGER_CURL = float(argv[argv.index("--finger-curl") + 1]) if "--finger-curl" in argv else 0.0
FINGER_AXIS = {}   # 每只手往掌心弯绕的轴（A 字站姿里，世界坐标），skin 时按手的网格算
PALM = {}          # 每只手掌心朝向（A 字站姿里，世界坐标），skin 时按手的网格算；站姿据此把掌心转向大腿
if not CREATURE and FINGER_CURL > 0:
    _h, _t = (Vector(v) for v in JOINTS["hand.L"])
    _k = _h + (_t - _h) * FINGER_KNUCKLE
    JOINTS["hand.L"] = (tuple(_h), tuple(_k))
    JOINTS["fingers.L"] = (tuple(_k), tuple(_t))
# 刘海、鬓发短骨头（头发非常僵硬，刘海、鬓发一动不动）。按模型给发梢位置（米，A 字站姿），
# 绑骨时找发梢落在哪个独立零件上，从零件离发梢最远的点（发根）到发梢放一根骨头，挂在头上。
# 游戏里在头的局部空间里轻轻摆（不会和脸分开）。位置是在模型上量的
BANG_TIPS = {
    "velissea": [(0.0095, -0.1135, 1.3752), (0.0128, -0.1129, 1.3844), (-0.0442, -0.1036, 1.3985),
                 (0.0642, -0.0921, 1.3965), (-0.0642, -0.0921, 1.3965),
                 (0.0586, -0.0836, 1.3288), (-0.0586, -0.0836, 1.3288),
                 (0.0512, -0.0542, 1.2998), (-0.0512, -0.0542, 1.2998)],
}.get(NAME.lower(), [])
BANGS = []   # 找到的：(骨头名, 发根, 发梢, 零件顶点下标)
# 说话张嘴（嘴有点小，说话会张嘴吗）。薇莉瑟的嘴里藏了一片口腔（深色口腔、舌面、上缘一点牙色），
# 闭嘴时埋在脸里 0.3 毫米。按 UV 找它（u 左、u 右、v 下、v 上，Blender 左下原点；见 assets/models/velissea/README.md v3.7）。
# 建模时给的张嘴变形：整片往前 3 毫米盖住唇线，上下沿各展开约 7 毫米（全开 15.2 毫米），上沿顺着脸往前、下沿往后。
# 游戏里只能转骨头，所以用两根挂在头上的骨头：mouth_up 管上沿、mouth_lo 管下沿，中间的顶点按高度在两根之间分权重；
# 每根骨头的转轴放在离嘴边 8 厘米、和要走的方向垂直的位置，转一个小角度就近似平移到 建模时给的位置
MOUTH_UV = {"velissea": (0.4175, 0.5590, 0.0180, 0.0600)}.get(NAME.lower())
MOUTH_OPEN_H = 0.00722    # 全开时上、下沿各离开中线多少（米）：(15.2 - 0.76) / 2 毫米
MOUTH_FWD = 0.004         # 整片往前多少（米）：建模参考值 3 毫米；多 1 毫米，半开时也稳稳盖住唇线
MOUTH_SLOPE_UP = 0.3      # 上沿每张开 1 毫米往前多少（建模参考值 0.66；本地渲染侧面看上沿翘出脸太多，减到 0.3）
MOUTH_SLOPE_LO = 0.66     # 下沿每张开 1 毫米往后多少（顺着下巴的斜面）
MOUTH_PIVOT_R = 0.08
MOUTH = []                # 找到的：(骨头名, 转轴, 边上的点, 顶点号, 权重, 绕头的左右轴转多少度)
MOUTH_OPEN = {}           # 导出用：骨头名 → 全开时的转角（虚幻组件空间四元数 X Y Z W）
HEAD_X_LOCAL = None       # 头骨自己的哪根轴是左右（build_armature 里量）
HEAD_FWD_LOCAL = HEAD_UP_LOCAL = None
# 双马尾骨链：从发圈往下沿发束中心
TAIL_PTS = [(0.146, 0.078, 1.494), (0.182, 0.104, 1.407), (0.21, 0.121, 1.27),
            (0.27, 0.165, 1.132), (0.298, 0.176, 1.007), (0.312, 0.171, 0.88)]
# 双马尾分束（v4.0：建模时把每条马尾做成 4 大束 + 细发丝，整条挂在一根骨链上还是“一坨一起动”）。
# 每边的大束按绕马尾一圈的位置隔一个分一组，分成 HAIR_LOCK_GROUPS 组；每组从马尾第 3 节末端到发梢一根短骨头
# hairlock{组}.{边}（挂在 twintail3 上），这组大束和挂在它们上的细发丝的下半截跟它走。游戏里每组错开相位摆，
# 几束之间就有前后错开的层次。每边只多 2 根（每帧多设 2 根，第 4、5 节不用再设，净多 2 次引擎调用）
HAIR_LOCK_GROUPS = 2
HAIR_LOCK_MIN_VERTS = 200     # 大束：顶点至少这么多、竖着至少 HAIR_LOCK_MIN_LEN 米长
HAIR_LOCK_MIN_LEN = 0.3
HAIR_LOCKS = {}               # 找到的：边 → [(组号 1..N, 顶点下标数组), ...]（发丝也归到最近的大束那组）
# 裙摆：腰口（高 0.93、半径约 0.1）到下摆（高 0.61、半径约 0.26），8 个方向
SKIRT_TOP, SKIRT_BOT, SKIRT_R0, SKIRT_R1, SKIRT_CY = 0.93, 0.61, 0.10, 0.26, -0.025
SKIRT_N = 8


# 游戏里 Lua 按名字找骨头来转（uebuddy.lua 的 BONE_ROLES：head arm_l arm_r leg_l leg_r skirt hair ……），
# 这几根用游戏认的名字，其余照常。arm=上臂（前臂、手跟着动），leg=大腿，hair=两条双马尾的总根，skirt=裙摆总根
GAME_NAMES = {"upperarm.L": "arm_l", "upperarm.R": "arm_r", "thigh.L": "leg_l", "thigh.R": "leg_r"}


def N(name):
    return GAME_NAMES.get(name, name)


# 贴图修补（检查：后脑发片贴图上画了一道锯齿分缝，近看像头裂开）。
# 每项 (上, 下, 左, 右)，像素坐标（2048 贴图、左上角为原点）：这几行用上下两行的颜色渐变盖掉。换模型要重新找
# 只对量过的那张贴图生效（发现：原来对所有人形都修，把薇莉瑟 v2 外裙提花盖掉了一条）
TEXTURE_FIXES_BY_MODEL = {"aurelia": [(1044, 1078, 440, 735)]}
TEXTURE_FIXES = TEXTURE_FIXES_BY_MODEL.get(NAME.lower(), [])
# 眼睛（不会眨眼，有点愣）：眼珠是脸前面单独的两小片（每只 44 个顶点），贴图在 UV 这个范围
# （u 左、u 右、v 下、v 上，Blender UV 原点在左下）。脸的贴图上眼珠后面本来就画着闭眼的睫毛线，
# 所以给每只眼睛一根骨头 eye.L / eye.R：管眼珠，加上旁边的上睫毛、睫毛尖、眼角线这几小片（不含眉毛），
# 游戏里把它上下压扁，睫毛压到眼睛下沿成一条线，就像闭上了。换模型要重新找
EYE_UV = (0.18, 0.38, 0.04, 0.19)
# v4.0 B2 起：眼睛分两层，眼白、虹膜各自是独立零件，各有自己的 UV 格子（见 assets/models/<名字>/README.md）。
# 格子 (u 左, u 右, v 下, v 上)，Blender 左下原点；按 [左眼, 右眼] 写（找零件时两格都认、按左右位置分边）。只认 material 这个材质槽的面
# 找得到虹膜层就走这条路：眼白 + 睫毛小片跟 eye.L/R 眨眼；虹膜另挂一根 iris.L/R（eye 的子骨头，眨眼一起压扁），
# 转轴在虹膜中心往后 radius 米（虚拟眼球球心），游戏里左右最多转 yaw 度、上下 pitch 度看东西。找不到就照旧用 EYE_UV（老模型一片眼珠）
EYE_LAYERS_BY_MODEL = {
    "velissea": {"white": [(0.190430, 0.268555, 0.051758, 0.178711), (0.380859, 0.458984, 0.051758, 0.178711)],
                 "iris": [(0.488281, 0.571289, 0.096680, 0.179688), (0.585938, 0.668945, 0.096680, 0.179688)],
                 "radius": 0.041, "yaw": 15.0, "pitch": 8.0, "material": "Skin"},
}
EYE_LAYERS = EYE_LAYERS_BY_MODEL.get(NAME.lower())
IRIS = {}          # 找到的虹膜：边 → (顶点号数组, 转轴（虚拟球心）, 虹膜中心)
EYE_WHITES = {}    # 找到的眼白：边 → 顶点号列表
# 头整体缩小（头大了约 5%）。不改模型：游戏里把 head 骨头按这个比例缩（脸、眼睛、刘海、发根、双马尾都挂在头上，
# 一起缩，发根不会错位；脖子和头之间本来就是渐变权重，接缝跟着平滑过渡）。写进 pose_<名字>.lua，游戏里 HumanHeadScale 可再乘
MODEL_HEAD_SCALE = {"velissea": 0.95}
HEAD_SCALE = MODEL_HEAD_SCALE.get(NAME.lower())
EYE_PIVOT = 0.15   # 压扁的中心在眼珠高度的这个比例（从下往上）：睫毛往下合到这里
EYE_EXTRA_TOP = 0.014   # 睫毛这些小片的上沿最多高出眼珠这么多（米），再高是眉毛，不算
# 闭眼时压扁到原来的多少，写进 pose_<名字>.lua，游戏里优先用它（没写就用 config 的 BlinkClosed）。
# yolumo 的眼珠有一圈绿边，0.1 还露着，在 Blender 里比过 0.02 才像闭上
# velissea：在 Blender 里比过，0.1 和 0.02 特写都还剩一条细线，0.001 才闭严
MODEL_BLINK = {"velissea": 0.001}
# 按模型名开的避让（做 velissea v2 时列的穿模，见 assets/models/velissea/README.md）。只对列出的模型生效，
# 奥瑞莉的姿势是实机调了几十轮的，不动。
#   hair_avoid：举手（挥手、伸懒腰、挠头）时手臂往前一点、同侧马尾往后外让开；快飞时手臂少往后甩、马尾多往后扬
#   rigid_small：躯干上的小饰件（胸针、领结、扣子，200 个顶点以内）整块跟一组权重走，不会被挤扁
#   sash_follows_skirt：腰后垂带（躯干类、在背后、比裙腰低）跟后片裙摆一起摆，不再被裙子顶穿
#   arms_close：实机复盘“像商店里的假人”：悬停时手臂张开约 45°、飞行时正面看两臂平伸像飞机。
#     悬停的手臂改成和站着一样自然垂在身体两侧（双马尾 v3.7 起在身后，不再挡手）；飞行时手臂贴着身体往后收
MODEL_TWEAKS = {"velissea": {"hair_avoid", "rigid_small", "sash_follows_skirt", "arms_close"}}
TWEAKS = MODEL_TWEAKS.get(NAME.lower(), set())
BLINK_CLOSED = MODEL_BLINK.get(NAME.lower(), 0.02 if CREATURE else None)


def warm_whites(px, amount):
    """亮而不饱和的像素（白布）乘上暖白：R 0.94 G 0.90 B 0.80（amount=1），越白乘得越多，彩色部分不动。"""
    rgb = px[..., :3]
    mx, mn = rgb.max(-1), rgb.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1e-4)
    w = np.clip((mx - 0.55) / 0.3, 0, 1) * np.clip((0.25 - sat) / 0.15, 0, 1) * amount
    tint = np.array([0.94, 0.90, 0.80], dtype=np.float32)
    px[..., :3] = rgb * (1 - w[..., None] + w[..., None] * tint)
    return float(w.mean())


def vivid(px, amount):
    """贴图预补偿：饱和度 ×(1+0.45a)、以 0.45 为中心的对比度 ×(1+0.25a)、亮部用伽马压一点（1+0.25a）。返回平均改动。"""
    rgb = px[..., :3].copy()
    lum = (rgb * np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)).sum(-1, keepdims=True)
    out = lum + (rgb - lum) * (1 + 0.45 * amount)
    out = 0.45 + (out - 0.45) * (1 + 0.25 * amount)
    out = np.clip(out, 0, 1) ** (1 + 0.25 * amount)
    px[..., :3] = out
    return float(np.abs(out - rgb).mean())


def morandi(px, sat, val, mix, contrast=1.0, grey=(0.62, 0.58, 0.56)):
    """莫兰迪调色：饱和度乘 sat、整体乘 val，再往暖灰里混 mix，最后以 0.45 为中心对比度乘 contrast。返回平均改动。"""
    rgb = px[..., :3].copy()
    lum = (rgb * np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)).sum(-1, keepdims=True)
    out = (lum + (rgb - lum) * sat) * val
    out = out * (1 - mix) + np.array(grey, dtype=np.float32) * mix * val
    out = 0.45 * val + (out - 0.45 * val) * contrast
    px[..., :3] = np.clip(out, 0, 1)
    return float(np.abs(px[..., :3] - rgb).mean())


def _linked_image(sock):
    """顺着连线往上找贴图节点（中间可能隔着法线贴图、拆分通道之类的节点），找不到返回 None"""
    seen, stack = set(), [sock]
    while stack:
        s = stack.pop()
        for link in s.links:
            n = link.from_node
            if n.name in seen:
                continue
            seen.add(n.name)
            if n.type == "TEX_IMAGE" and n.image:
                return n.image
            stack.extend(i for i in n.inputs if i.is_linked)
    return None


def material_maps():
    """glTF 导入后每个材质用的贴图：{材质名: {base, normal, rough, metal, occlusion, rough_val, metal_val}}"""
    out = {}
    for m in bpy.data.materials:
        if not (m.use_nodes and m.node_tree):
            continue
        bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        d = {k: _linked_image(bsdf.inputs[i]) for k, i in
             (("base", "Base Color"), ("normal", "Normal"), ("rough", "Roughness"), ("metal", "Metallic"))}
        d["rough_val"] = float(bsdf.inputs["Roughness"].default_value)
        d["metal_val"] = float(bsdf.inputs["Metallic"].default_value)
        # glTF 的 AO 放在一个叫 glTF Material Output / glTF Settings 的节点组的 Occlusion 输入上
        occ = next((n for n in m.node_tree.nodes if n.type == "GROUP" and "Occlusion" in n.inputs), None)
        d["occlusion"] = _linked_image(occ.inputs["Occlusion"]) if occ else None
        out[m.name] = d
    return out


def base_images():
    """只调底色图：法线、粗糙度这些线性贴图不能拿去调暖白、调色（受光材质版起 glb 里会有）。
    一张底色都认不出（老模型的节点不标准）就照旧全调"""
    bases = {d["base"].name for d in material_maps().values() if d["base"] is not None}
    return [im for im in bpy.data.images if im.name in bases] or list(bpy.data.images)


def replace_base(path):
    import os.path as op
    bases = [im for im in base_images() if im.size[0] > 0]
    if len(bases) != 1:
        raise SystemExit(f"--base-image 只支持一张底色图的模型（这个模型有 {len(bases)} 张）")
    im, src = bases[0], bpy.data.images.load(op.abspath(path))
    if tuple(src.size) != tuple(im.size):
        src.scale(*im.size)
    im.pixels[:] = src.pixels[:]
    im.pack()
    print(f"底色图换成 {path}（{im.size[0]}×{im.size[1]}）")


def fix_texture():
    if BASE_IMAGE:
        replace_base(BASE_IMAGE)
    for im in base_images():
        w, h = im.size
        if w == 0 or (not TEXTURE_FIXES and WARM_WHITES <= 0 and TEX_VIVID <= 0 and not TEX_MORANDI):
            continue
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1]   # 翻成左上角原点
        if WARM_WHITES > 0:
            print(f"白色部分调成暖白：{im.name} 平均改动 {warm_whites(px, WARM_WHITES):.3f}")
        if TEX_VIVID > 0:
            print(f"贴图调鲜艳（抵消游戏写实材质的压淡）：{im.name} 平均改动 {vivid(px, TEX_VIVID):.3f}")
        if TEX_MORANDI:
            print(f"贴图调成莫兰迪色：{im.name} 平均改动 {morandi(px, *TEX_MORANDI[:4]):.3f}")
        k = w / 2048.0
        for y0, y1, x0, x1 in TEXTURE_FIXES:
            y0, y1, x0, x1 = int(y0 * k), int(y1 * k), int(x0 * k), int(x1 * k)
            top, bot = px[y0 - 1, x0:x1].copy(), px[y1, x0:x1].copy()
            for y in range(y0, y1):
                t = (y - y0 + 1) / (y1 - y0 + 1)
                px[y, x0:x1] = top * (1 - t) + bot * t
        im.pixels[:] = px[::-1].ravel()
        im.pack()


def mirror(p):
    return (-p[0], p[1], p[2])


# ---------------- 读入、分部件
def load():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=SRC)
    obj = [o for o in bpy.context.scene.objects if o.type == "MESH"][0]
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    fix_texture()
    return obj


def loose_parts(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    seen, parts = set(), []
    for v in bm.verts:
        if v.index in seen:
            continue
        stack, comp = [v], []
        seen.add(v.index)
        while stack:
            x = stack.pop()
            comp.append(x.index)
            for e in x.link_edges:
                y = e.other_vert(x)
                if y.index not in seen:
                    seen.add(y.index)
                    stack.append(y)
        parts.append(comp)
    bm.free()
    return _join_material_seams(obj.data, parts)


def _join_material_seams(me, parts):
    """受光材质版：glb 每个材质是单独一块（glTF 的 primitive），材质交界处的顶点是断开的，同一个零件
    会被切成几段（比如长袜和鞋分在两个材质，就认不出整条腿）。位置相同、但所在面的材质不同的顶点接回同一个零件；
    同一材质里的贴图接缝照旧不接（和以前一样）"""
    if len(me.materials) < 2:
        return parts
    mats = [set() for _ in me.vertices]
    for poly in me.polygons:
        for vi in poly.vertices:
            mats[vi].add(poly.material_index)
    comp_of = {vi: ci for ci, comp in enumerate(parts) for vi in comp}
    root = list(range(len(parts)))

    def find(a):
        while root[a] != a:
            root[a] = root[root[a]]
            a = root[a]
        return a
    bykey = {}
    for v in me.vertices:
        bykey.setdefault(tuple(round(x, 6) for x in v.co), []).append(v.index)
    for vs in bykey.values():
        for a in vs[1:]:
            if mats[a] != mats[vs[0]]:
                root[find(comp_of[a])] = find(comp_of[vs[0]])
    merged = {}
    for ci, comp in enumerate(parts):
        merged.setdefault(find(ci), []).extend(comp)
    return list(merged.values())


def classify(co, idx):
    p = co[idx]
    mn, mx, c = p.min(0), p.max(0), p.mean(0)
    side = "L" if c[0] > 0 else "R"
    if mx[2] < 0.11:
        return "foot." + side
    if mn[2] < 0.05 and mx[2] > 0.8:
        return "leg." + side
    if abs(c[0]) > 0.2 and mn[2] > 0.68 and mx[2] < 0.8:
        return "finger." + side
    if mx[2] < 0.96 and mn[2] > 0.55 and (mx[0] - mn[0]) > 0.3:
        return "skirt"
    if abs(c[0]) > 0.15 and mn[2] < 0.8 and mx[2] < 1.1:
        return "arm." + side
    if mn[2] < 1.2 and abs(c[0]) > 0.18 and c[1] > 0.05:
        return "twintail." + side
    if abs(c[0]) > 0.09 and 0.99 < c[2] < 1.25 and mx[2] < 1.24:
        return "sleeve." + side
    if c[2] < 1.28:
        return "torso"
    return "head"


# ---------------- 补髋部：裙子里一个白色的椭球（衬裤），挡住大腿根
def add_hips(obj, co, kinds, parts):
    me = obj.data
    uv = me.uv_layers.active.data
    # 取长袜（腿部件靠上一点）的 UV，颜色是白的
    leg = [i for i, k in zip(range(len(parts)), kinds) if k == "leg.L"][0]
    legv = parts[leg]
    ref_v = min(legv, key=lambda v: abs(co[v][2] - 0.7) + abs(co[v][1] - 0.04))
    ref_uv = None
    for loop in me.loops:
        if loop.vertex_index == ref_v:
            ref_uv = uv[loop.index].uv.copy()
            break
    bm = bmesh.new()
    bm.from_mesh(me)
    n0 = len(bm.verts)
    ret = bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=1.0)
    for v in ret["verts"]:
        v.co = Vector((v.co.x * 0.135, v.co.y * 0.10 - 0.028, v.co.z * 0.075 + 0.875))
    uvl = bm.loops.layers.uv.active
    # 衬裤用长袜那块的材质（受光材质版分了材质槽：0 号不一定是布料）
    leg_mat = 0
    legset = set(legv)
    for poly in me.polygons:
        if poly.vertices[0] in legset:
            leg_mat = poly.material_index
            break
    for f in {f for v in ret["verts"] for f in v.link_faces}:
        f.material_index = leg_mat
        for loop in f.loops:
            loop[uvl].uv = ref_uv
    bm.to_mesh(me)
    bm.free()
    return list(range(n0, len(me.vertices)))


# ---------------- 骨骼
def _uv_faces(obj, boxes, mat=None, tol=1e-4):
    """所有角的 UV 都落在某个格子里的面（只看材质 mat 的面：别的材质槽用自己的贴图，UV 会落在同一块地方）：
    返回 顶点号集合、{顶点号: UV}"""
    me = obj.data
    uv = me.uv_layers.active.data
    slots = [ms.material.name if ms.material else "" for ms in obj.material_slots]
    idx, at = set(), {}
    for p in me.polygons:
        if mat and (p.material_index >= len(slots) or slots[p.material_index] != mat):
            continue
        for u0, u1, v0, v1 in boxes:
            if all(u0 - tol < uv[i].uv.x < u1 + tol and v0 - tol < uv[i].uv.y < v1 + tol for i in p.loop_indices):
                idx |= set(p.vertices)
                for i in p.loop_indices:
                    at[me.loops[i].vertex_index] = tuple(uv[i].uv)
                break
    return idx, at


def _eye_tex_check(obj, layers):
    """左右眼最终取样检查（不能一只只有眼白、另一只只有虹膜）：每层每边用到的 UV 范围、在底色图上取的平均颜色。
    眼白应该亮、不带色；虹膜应该有颜色；左右两边应该差不多。不对就打“注意”"""
    imgs = [d["base"] for nm, d in material_maps().items() if d["base"] is not None]
    pix = _pixels(imgs[0]) if imgs else None
    res = {}
    for layer, sides in layers.items():
        for side, uvs in sides.items():
            a = np.array(uvs)
            col = None
            if pix is not None and len(a):
                h, w = pix.shape[:2]
                xs = np.clip((a[:, 0] * w).astype(int), 0, w - 1)
                ys = np.clip((a[:, 1] * h).astype(int), 0, h - 1)
                col = pix[ys, xs, :3].mean(0)
            res[(layer, side)] = (a.min(0), a.max(0), col)
            print(f"眼睛取样 {layer}.{side}：UV u {a[:, 0].min():.3f}～{a[:, 0].max():.3f} v {a[:, 1].min():.3f}～{a[:, 1].max():.3f}"
                  + (f"，底色平均 RGB {tuple(round(float(c), 2) for c in col)}" if col is not None else ""))
    for layer in layers:
        L, R = res.get((layer, "L")), res.get((layer, "R"))
        if not L or not R:
            print(f"注意：{layer} 只找到一边")
            continue
        if L[2] is not None and float(np.abs(L[2] - R[2]).max()) > 0.12:
            print(f"注意：左右{layer}的颜色差很多（左 {np.round(L[2], 2)} 右 {np.round(R[2], 2)}），检查 UV 格子")
    for side in ("L", "R"):
        w = res.get(("white", side))
        if w and w[2] is not None:
            c = w[2]
            if float(c.min()) < 0.55 or float(c.max() - c.min()) > 0.25:
                print(f"注意：{side} 眼白取到的颜色不像眼白（RGB {np.round(c, 2)}），眼白格里可能画着虹膜、睫毛")
    return res


def eye_layer_parts(obj, parts):
    """分层的眼睛（EYE_LAYERS）：返回 ({边: 眨眼的顶点（眼白 + 睫毛小片 + 虹膜）}, {边: 眼白顶点}) ，并填好 IRIS。
    找不到虹膜层返回 None（走老办法）"""
    me = obj.data
    co = np.array([v.co[:] for v in me.vertices])
    mat = EYE_LAYERS.get("material")
    widx, wuv = _uv_faces(obj, EYE_LAYERS["white"], mat)
    iidx, iuv = _uv_faces(obj, EYE_LAYERS["iris"], mat)
    if not iidx or not widx:
        return None

    # 边上几个面的 UV 稍微出格（v 到 0.180）也算：找到的面所在的整个零件都算进来。零件按位置焊起来算
    # （glb 里贴图接缝处顶点是断开的，一片眼白会被切成几块）
    root = list(range(len(me.vertices)))

    def find(a):
        while root[a] != a:
            root[a] = root[root[a]]
            a = root[a]
        return a
    for e in me.edges:
        a, b = find(e.vertices[0]), find(e.vertices[1])
        if a != b:
            root[a] = b
    bykey = {}
    for i, c in enumerate(co):
        bykey.setdefault(tuple(np.round(c, 6)), []).append(i)
    for vs in bykey.values():
        for a in vs[1:]:
            ra, rb = find(a), find(vs[0])
            if ra != rb:
                root[ra] = rb
    comps = {}
    for i in range(len(co)):
        comps.setdefault(find(i), []).append(i)

    def whole(idx):
        out_ = set()
        for r in {find(i) for i in idx}:
            pt = comps[r]
            if sum(1 for i in pt if i in idx) >= 0.3 * len(pt):
                out_ |= set(pt)
        return out_
    widx, iidx = whole(widx), whole(iidx)
    IRIS.clear()
    EYE_WHITES.clear()
    out, balls, tex = {}, {}, {"white": {}, "iris": {}}
    for side, sg in (("L", 1), ("R", -1)):
        wi = sorted(i for i in widx if co[i][0] * sg > 0)
        ii = sorted(i for i in iidx if co[i][0] * sg > 0)
        if not wi or not ii:
            continue
        tex["white"][side] = [wuv[i] for i in wi if i in wuv]
        tex["iris"][side] = [iuv[i] for i in ii if i in iuv]
        balls[side] = wi
        EYE_WHITES[side] = wi
        cen = co[ii].mean(0)
        piv = cen + np.array((0.0, EYE_LAYERS["radius"], 0.0))   # 往后（+Y）radius 米
        IRIS[side] = (np.array(ii), tuple(float(x) for x in piv), tuple(float(x) for x in cen))
        mn, mx = co[wi].min(0), co[wi].max(0)
        extra = []
        used = widx | iidx
        for pt in parts or []:   # 睫毛、眼线小片：和老办法一样，挨着眼白上沿的小零件
            if len(pt) > 100 or pt[0] in used:
                continue
            p = co[pt]
            pmn, pmx = p.min(0), p.max(0)
            if (pmx[2] <= mx[2] + EYE_EXTRA_TOP + 0.01 and pmn[2] >= mn[2] - 0.005 and pmx[2] - mx[2] < EYE_EXTRA_TOP
                    and pmn[0] * sg > 0 and pmx[0] * sg > 0 and min(abs(pmn[0]), abs(pmx[0])) < max(abs(mn[0]), abs(mx[0])) + 0.012 and pmn[1] < mx[1] + 0.02):
                extra += list(pt)
        out[side] = wi + extra
        print(f"眼睛 {side}（分层）：眼白 {len(wi)} 个顶点，虹膜 {len(ii)} 个，睫毛等小片 {len(extra)} 个；"
              f"虹膜中心 {tuple(round(float(x), 4) for x in cen)}，转轴（往后 {EYE_LAYERS['radius']} 米）{tuple(round(x, 4) for x in IRIS[side][1])}")
    if not IRIS:
        return None
    _eye_tex_check(obj, tex)
    return out, balls


def eye_parts(obj, parts=None):
    """按 UV 找眼珠的顶点，再加上眼珠旁边的睫毛等小片，左右分开：{"L": [顶点号…], "R": […]}。找不到返回 {}。
    返回第二个值：每只眼珠自己的顶点（定压扁中心用）。模型的眼睛分了眼白、虹膜两层（EYE_LAYERS）就走 eye_layer_parts"""
    if EYE_LAYERS:
        r = eye_layer_parts(obj, parts)
        if r:
            return r
        print("眼睛：没找到分层的眼白、虹膜（老模型？），按一片眼珠找")
    me = obj.data
    uv = me.uv_layers.active.data
    u0, u1, v0, v1 = EYE_UV
    idx = set()
    for p in me.polygons:
        if all(u0 < uv[i].uv.x < u1 and v0 < uv[i].uv.y < v1 for i in p.loop_indices):
            idx |= set(p.vertices)
    out, balls = {}, {}
    co = np.array([v.co[:] for v in me.vertices])
    for side, sg in (("L", 1), ("R", -1)):
        ids = [i for i in idx if me.vertices[i].co.x * sg > 0]
        if not ids:
            continue
        balls[side] = ids
        mn, mx = co[ids].min(0), co[ids].max(0)
        extra = []
        for pt in parts or []:
            if len(pt) > 100 or pt[0] in idx:
                continue
            p = co[pt]
            pmn, pmx = p.min(0), p.max(0)
            if (pmx[2] <= mx[2] + EYE_EXTRA_TOP + 0.01 and pmn[2] >= mn[2] - 0.005 and pmx[2] - mx[2] < EYE_EXTRA_TOP
                    and pmn[0] * sg > 0 and pmx[0] * sg > 0 and min(abs(pmn[0]), abs(pmx[0])) < max(abs(mn[0]), abs(mx[0])) + 0.012 and pmn[1] < mx[1] + 0.02):
                extra += pt
        out[side] = ids + extra
    return out, balls


def eye_pivot(co, ids):
    p = co[ids]
    mn, mx = p.min(0), p.max(0)
    return ((mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2] + (mx[2] - mn[2]) * EYE_PIVOT)


def build_armature(eyes=None, rotor_at=None, doze=None):
    arm = bpy.data.armatures.new(NAME + "_Skeleton")
    rig = bpy.data.objects.new(NAME + "_Rig", arm)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.edit_bones
    root = eb.new("root")
    root.head, root.tail = (0, 0, 0), (0, 0, 0.15)

    def add(name, h, t, parent):
        b = eb.new(N(name))
        b.head, b.tail = h, t
        b.parent = eb[N(parent)] if parent else root
        b.use_connect = False
        return b

    for name, (h, t) in JOINTS.items():
        base = name.split(".")[0]
        par = PARENT[base]
        if name.endswith(".L"):
            add(name, h, t, par + ".L" if par in ("upperarm", "forearm", "hand", "thigh", "shin") else par)
            add(name[:-2] + ".R", mirror(h), mirror(t),
                par + ".R" if par in ("upperarm", "forearm", "hand", "thigh", "shin") else par)
        else:
            add(name, h, t, par)
    if CREATURE:   # 没有裙子、头发
        for side, piv in (eyes or {}).items():
            add(f"eye.{side}", piv, (piv[0], piv[1], piv[2] + 0.02), "head")
        if rotor_at:   # 螺旋桨骨头：头在帽座，尾巴朝上（游戏里绕骨头方向那根轴转）
            add("rotor", rotor_at, (rotor_at[0], rotor_at[1], rotor_at[2] + 0.12), "head")
        if doze:   # 泡泡骨头头在鼻孔（从这里鼓出来）；Z 的总骨头在头的中轴上，三个 Z 各一根，头在字中心
            n = doze["nose"]
            add("bubble", n, (n[0], n[1] - 0.05, n[2]), "head")
            pv = doze["pivot"]
            add("zzz", pv, (pv[0], pv[1], pv[2] + 0.1), None)
            for i, (c, hgt) in enumerate(doze["zs"], 1):
                add(f"z{i}", c, (c[0], c[1], c[2] + hgt), "zzz")
        bpy.ops.object.mode_set(mode="OBJECT")
        return rig
    add("hair", (0, 0.06, 1.47), (0, 0.13, 1.42), "head")       # 双马尾总根（后脑），没有权重，转它两条一起甩
    add("skirt", (0, SKIRT_CY, SKIRT_TOP), (0, SKIRT_CY, SKIRT_BOT + 0.1), "pelvis")   # 裙摆总根
    for side, f in (("L", lambda p: p), ("R", mirror)):
        prev = "hair"
        for i in range(len(TAIL_PTS) - 1):
            nm = f"twintail{i + 1}.{side}"
            add(nm, f(TAIL_PTS[i]), f(TAIL_PTS[i + 1]), prev)
            prev = nm
        for g, tip in HAIR_LOCK_TIPS.get(side, []):   # 分束短骨头：从第 3 节末端到这组发梢
            add(f"hairlock{g}.{side}", f(TAIL_PTS[3]), tip, "twintail3." + side)
    for i in range(SKIRT_N):
        a = 2 * math.pi * i / SKIRT_N
        d = (math.sin(a), -math.cos(a))  # i=0 正前方（-Y）
        h = (d[0] * SKIRT_R0, SKIRT_CY + d[1] * SKIRT_R0, SKIRT_TOP)
        t = (d[0] * SKIRT_R1, SKIRT_CY + d[1] * SKIRT_R1, SKIRT_BOT)
        add(f"skirt{i}", h, t, "skirt")
    for side, piv in (eyes or {}).items():   # 眼睛骨头：头在压扁中心，尾巴朝上（游戏里压扁沿骨头方向那根轴）
        add(f"eye.{side}", piv, (piv[0], piv[1], piv[2] + 0.02), "head")
        if side in IRIS:   # 虹膜：头在虚拟眼球球心，尾巴指向虹膜中心（朝前）；挂在 eye 上，眨眼一起压扁
            _, ctr, cen = IRIS[side]
            add(f"iris.{side}", ctr, cen, f"eye.{side}")
    for nm, r, tp, _ in BANGS:
        add(nm, tuple(r), tuple(tp), "head")
    for nm, piv, edge, _, _, _ in MOUTH:   # 张嘴骨头：头在转轴上，尾巴指向嘴边
        add(nm, tuple(piv), tuple(edge), "head")
    bpy.ops.object.mode_set(mode="OBJECT")
    global HEAD_X_LOCAL
    hb = rig.data.bones[N("head")]
    # 头骨自己的哪根轴是世界的 +X（左右）：在静止 A 字姿势里量，做飞行静止姿势后按它找头现在的左右轴
    HEAD_X_LOCAL = (hb.matrix_local.to_3x3().inverted() @ Vector((1, 0, 0))).normalized()
    global HEAD_FWD_LOCAL, HEAD_UP_LOCAL   # 头自己的朝前（-Y）、朝上（+Z）轴，查虹膜转动时用
    HEAD_FWD_LOCAL = (hb.matrix_local.to_3x3().inverted() @ Vector((0, -1, 0))).normalized()
    HEAD_UP_LOCAL = (hb.matrix_local.to_3x3().inverted() @ Vector((0, 0, 1))).normalized()
    return rig


def find_bangs(co, parts):
    """按 BANG_TIPS 找刘海、鬓发零件：发梢 6 毫米内有顶点的独立零件；发根取零件里离发梢最远的点"""
    BANGS.clear()
    used = set()
    for i, tip in enumerate(BANG_TIPS, 1):
        tip = np.array(tip)
        best = None
        for j, pt in enumerate(parts):
            if j in used or len(pt) > 3000:
                continue
            d = float(np.linalg.norm(co[pt] - tip, axis=1).min())
            if d < 0.006 and (best is None or d < best[0]):
                best = (d, j)
        if best is None:
            print(f"刘海/鬓发 {i}：发梢 {tuple(tip)} 附近没找到零件，跳过")
            continue
        used.add(best[1])
        pt = np.array(parts[best[1]])
        far = co[pt][np.argmax(np.linalg.norm(co[pt] - tip, axis=1))]
        BANGS.append((f"bang{i}", far, tip, pt))
    if BANG_TIPS:
        print("刘海/鬓发短骨头：", len(BANGS), "根", [(n, len(pt)) for n, _, _, pt in BANGS])


def find_mouth(obj):
    """按 MOUTH_UV 找口腔片，定 mouth_up / mouth_lo 的转轴和每个顶点的权重"""
    MOUTH.clear()
    if not MOUTH_UV:
        return
    me = obj.data
    uv = me.uv_layers.active.data
    u0, u1, v0, v1 = MOUTH_UV
    idx = set()
    for p in me.polygons:
        if all(u0 < uv[i].uv.x < u1 and v0 < uv[i].uv.y < v1 for i in p.loop_indices):
            idx |= set(p.vertices)
    if not idx:
        print("口腔片：没找到（MOUTH_UV 不对？），不加张嘴骨头")
        return
    ids = np.array(sorted(idx))
    co = np.array([me.vertices[i].co[:] for i in ids])
    z0, z1 = co[:, 2].min(), co[:, 2].max()
    yf = co[np.abs(co[:, 0]) < 0.003, 1].min() if (np.abs(co[:, 0]) < 0.003).any() else co[:, 1].min()
    w_lo = np.clip((z1 - co[:, 2]) / max(1e-5, z1 - z0), 0, 1)
    H, F, ku, kl = MOUTH_OPEN_H, MOUTH_FWD, MOUTH_SLOPE_UP, MOUTH_SLOPE_LO
    for nm, edge_z, d, w in (("mouth_up", z1, (-F - ku * H, H), 1 - w_lo), ("mouth_lo", z0, (-F + kl * H, -H), w_lo)):
        d = np.array(d)
        L = float(np.linalg.norm(d))
        perp = np.array((abs(d[1]), -d[0] * np.sign(d[1]))) / L   # 和 d 垂直、朝后（+Y）
        if perp[0] < 0:
            perp = -perp
        edge = np.array((0.0, yf, edge_z))
        piv = edge + np.array((0.0, perp[0], perp[1])) * MOUTH_PIVOT_R
        ang = 2 * math.asin(min(1.0, L / (2 * MOUTH_PIVOT_R)))
        # 绕 +X 转 ang：边上的点往哪走，和 d 同向就是正
        r = edge - piv
        moved = np.array((r[0], r[1] * math.cos(ang) - r[2] * math.sin(ang), r[1] * math.sin(ang) + r[2] * math.cos(ang)))
        if (moved - r)[1:] @ d < 0:
            ang = -ang
        MOUTH.append((nm, piv, edge, ids, w, math.degrees(ang)))
    print(f"口腔片 {len(ids)} 个顶点（高 {z0 * 1000:.2f}～{z1 * 1000:.2f} 毫米），张嘴骨头：",
          [(nm, tuple(round(float(x), 4) for x in piv), round(a, 2)) for nm, piv, _, _, _, a in MOUTH])


def skin_mouth(obj):
    for nm, _, _, ids, w, _ in MOUTH:
        if nm == "mouth_up":
            for g in obj.vertex_groups:
                g.remove(ids.tolist())
        g = obj.vertex_groups[nm]
        for vi, wi in zip(ids.tolist(), w.tolist()):
            if wi > 0.0005:
                g.add([vi], float(wi), "REPLACE")


def mouth_open_quats(rig):
    """全开时两根张嘴骨头在组件空间里转多少（换到虚幻：同 export_pose_lib）。
    转轴是头自己的左右轴（静止姿势是飞行姿势，头已经低着、偏着，所以按头现在的朝向算）"""
    MOUTH_OPEN.clear()
    if not MOUTH:
        return
    t = Matrix.Rotation(math.radians(TURN_DEG), 3, "Z")
    hb = rig.data.bones[N("head")]
    ax = (hb.matrix_local.to_3x3() @ HEAD_X_LOCAL).normalized()
    for nm, _, _, _, _, ang in MOUTH:
        q = (t @ Matrix.Rotation(math.radians(ang), 3, ax) @ t.inverted()).to_quaternion()
        if q.w < 0:
            q = -q
        MOUTH_OPEN[nm] = (-q.x, q.y, -q.z, q.w)
    print("张嘴骨头全开转角（虚幻组件空间）：", {k: tuple(round(x, 4) for x in v) for k, v in MOUTH_OPEN.items()})


def skin_neck_top(obj, co, idx):
    """飞行抬头时下巴和脖子交界露一条浅线。头整块跟 head，脖子按距离分：脖子底下一半跟头、
    顶上伸进头里的几圈反而只九成跟头，头一抬下巴底下就和脖子错开。
    改成脖子（身体里离头骨中轴近的那段）从脖子骨头起点到头骨起点平滑地从跟脖子过渡到跟头，再往上全跟头"""
    if not idx:
        return
    idx = np.array(idx)
    h0, n0 = np.array(JOINTS["head"][0]), np.array(JOINTS["neck"][0])
    p = co[idx]
    r = np.hypot(p[:, 0] - h0[0], p[:, 1] - h0[1])
    sel = (r < 0.075) & (p[:, 2] > n0[2])
    if not sel.any():
        return
    ids, z = idx[sel], p[sel, 2]
    w = np.clip((z - n0[2]) / max(0.02, h0[2] + 0.005 - n0[2]), 0, 1)
    w = w * w * (3 - 2 * w)
    for g in obj.vertex_groups:
        g.remove(ids.tolist())
    hg, ng = obj.vertex_groups[N("head")], obj.vertex_groups[N("neck")]
    for vi, wi in zip(ids.tolist(), w.tolist()):
        if wi < 0.999:
            ng.add([vi], 1 - wi, "REPLACE")
        if wi > 0.001:
            hg.add([vi], wi, "REPLACE")
    print(f"脖子 {len(ids)} 个顶点从跟脖子平滑过渡到跟头（高 {n0[2]:.3f}～{h0[2] + 0.005:.3f} 米）")


def skin_bangs(obj):
    """刘海、鬓发：发根跟头，往发梢渐渐交给自己的短骨头"""
    co = np.array([v.co[:] for v in obj.data.vertices])
    for nm, r, tp, pt in BANGS:
        d = tp - r
        t = np.clip((co[pt] - r) @ d / (d @ d), 0, 1)
        w = np.clip((t - 0.1) / 0.5, 0, 1)
        w = w * w * (3 - 2 * w)
        for g in obj.vertex_groups:
            g.remove(pt.tolist())
        hg, bg = obj.vertex_groups[N("head")], obj.vertex_groups[nm]
        for vi, wi in zip(pt.tolist(), w.tolist()):
            if wi < 0.999:
                hg.add([vi], 1 - wi, "REPLACE")
            if wi > 0.001:
                bg.add([vi], wi, "REPLACE")


HAIR_LOCK_TIPS = {}   # 边 → [(组号, 发梢位置), ...]（build_armature 用）


def find_hair_locks(co, parts, kinds):
    """双马尾分束：每边找出大束（顶点多、竖着长），按绕马尾一圈的角度排好、隔一个分一组；
    细发丝归到离它最近的大束那组。大束不够两束（老模型整条一坨）就不分"""
    HAIR_LOCKS.clear()
    HAIR_LOCK_TIPS.clear()
    for side in ("L", "R"):
        tp = [np.array(p) for k, p in zip(kinds, parts) if k == "twintail." + side]
        big = [p for p in tp if len(p) >= HAIR_LOCK_MIN_VERTS and np.ptp(co[p][:, 2]) >= HAIR_LOCK_MIN_LEN]
        if len(big) < HAIR_LOCK_GROUPS:
            continue
        cen = np.mean([co[p].mean(0) for p in big], 0)
        ang = [math.atan2(*(co[p].mean(0)[:2] - cen[:2])[::-1]) for p in big]
        order = np.argsort(ang)
        grp = {}
        for r, i in enumerate(order):
            grp.setdefault(r % HAIR_LOCK_GROUPS + 1, []).append(big[i])
        ids = {id(p) for p in big}
        for p in tp:   # 细发丝、小片：归到最近的大束
            if id(p) in ids:
                continue
            c = co[p].mean(0)
            best = min(((float(np.linalg.norm(co[q] - c, axis=1).min()), g) for g, qs in grp.items() for q in qs))
            grp[best[1]].append(p)
        HAIR_LOCKS[side] = [(g, np.concatenate(ps)) for g, ps in sorted(grp.items())]
        tips = []
        for g, ps in sorted(grp.items()):
            pts = np.concatenate([co[q] for q in ps if any(q is b for b in big)])
            low = pts[pts[:, 2] <= np.percentile(pts[:, 2], 3)]
            tips.append((g, tuple(float(x) for x in low.mean(0))))
        HAIR_LOCK_TIPS[side] = tips
        print(f"双马尾分束 {side}：大束 {len(big)} 束分 {len(grp)} 组，每组顶点",
              [len(ix) for _, ix in HAIR_LOCKS[side]], "发梢", [tuple(round(x, 3) for x in t) for _, t in tips])


def skin_hair_locks(obj, rig):
    """分束的马尾：上半截照常跟骨链（头、第 1～3 节），下半截交给这组的短骨头（按到骨头的距离分，和 skin 一样）"""
    if not HAIR_LOCKS:
        return
    co = np.array([v.co[:] for v in obj.data.vertices])
    bones = {b.name: (np.array(b.head_local), np.array(b.tail_local)) for b in rig.data.bones}
    vg = {g.name: g for g in obj.vertex_groups}
    for side, groups in HAIR_LOCKS.items():
        for g, idx in groups:
            names = [N(n.format(s=side)) for n in ["head", "twintail1.{s}", "twintail2.{s}", "twintail3.{s}"]]
            names.append(f"hairlock{g}.{side}")
            names = [n for n in names if n in bones]
            for gr in obj.vertex_groups:
                gr.remove(idx.tolist())
            p = co[idx]
            d = np.stack([seg_dist(p, *bones[n])[0] * BIAS.get(n, 1.0) for n in names], 1)
            _assign(1.0 / (d + 0.004) ** 4, names, idx, vg)


def seg_dist(p, a, b):
    ab = b - a
    t = np.clip(((p - a) @ ab) / (ab @ ab), 0, 1)
    return np.linalg.norm(p - (a + t[:, None] * ab), axis=1), t


ALLOWED = {  # 写的是本脚本里的骨头名，用 N() 换成实际名字
    "head": ["head"],
    "torso": ["pelvis", "spine", "chest", "neck", "head"],
    "sleeve": ["upperarm.{s}", "chest"],
    "arm": ["upperarm.{s}", "forearm.{s}", "hand.{s}"],
    "finger": ["hand.{s}", "fingers.{s}"],
    "leg": ["thigh.{s}", "shin.{s}", "foot.{s}"],
    "foot": ["foot.{s}"],
    "twintail": ["head"] + [f"twintail{i}.{{s}}" for i in range(1, len(TAIL_PTS))],
    "hips": ["pelvis", "thigh.L", "thigh.R"],
}
BIAS = {"chest": 3.0, "head": 0.6}   # 袖子主要跟上臂；双马尾根部才跟头


def skin(obj, rig, co, groups):
    bones = {b.name: (np.array(b.head_local), np.array(b.tail_local)) for b in rig.data.bones}
    vg = {n: obj.vertex_groups.new(name=n) for n in bones if n != "root"}
    for kind, idx in groups.items():
        idx = np.array(idx)
        p = co[idx]
        base, _, side = kind.partition(".")
        if base == "skirt":
            _skin_skirt(p, idx, bones, vg)
            continue
        if base == "finger":
            _palm_normal(p, side, bones)
            if N("fingers." + side) in bones:
                _skin_fingers(p, idx, side, bones, vg)
                continue
        names = [N(n.format(s=side)) for n in ALLOWED[base] if N(n.format(s=side)) in bones]
        d = np.stack([seg_dist(p, *bones[n])[0] * BIAS.get(n, 1.0) for n in names], 1)
        w = 1.0 / (d + 0.004) ** 4
        _assign(w, names, idx, vg)


def _skin_fingers(p, idx, side, bones, vg):
    """手：按沿手骨的位置分给手掌和手指，指根前后一小段渐变（不是按距离，不然指根折出一道硬棱）。
    再算手掌朝向：手的网格是扁的，最薄的方向是手掌法线；指尖本来就往掌心那边弯一点，用它定正负。
    手指往掌心弯 = 绕 (手的方向 × 掌心方向) 转"""
    h0 = bones[N("hand." + side)][0]
    t1 = bones[N("fingers." + side)][1]
    L = np.linalg.norm(t1 - h0)
    d = (t1 - h0) / L
    t = (p - h0) @ d / L
    k = FINGER_KNUCKLE
    wf = np.clip((t - (k - 0.08)) / 0.18, 0, 1)
    wf = wf * wf * (3 - 2 * wf)
    _assign(np.stack([1 - wf + 1e-6, wf + 1e-6], 1), [N("hand." + side), N("fingers." + side)], idx, vg)
    ax = np.cross(d, np.array(PALM[side]))
    FINGER_AXIS[side] = tuple(ax / np.linalg.norm(ax))
    print(f"手 {side}：手指弯曲轴 {tuple(round(float(x), 2) for x in FINGER_AXIS[side])}")


def _palm_normal(p, side, bones):
    """手掌朝向：手的网格是扁的，最薄的方向是手掌法线；指尖本来就往掌心那边弯一点，用它定正负"""
    h0, t1 = bones[N("hand." + side)][0], bones[N("hand." + side)][1]
    if N("fingers." + side) in bones:
        t1 = bones[N("fingers." + side)][1]
    L = np.linalg.norm(t1 - h0)
    d = (t1 - h0) / L
    t = (p - h0) @ d / L
    c = p - p.mean(0)
    n = np.linalg.eigh(c.T @ c)[1][:, 0]
    n = n - d * (n @ d)
    n /= np.linalg.norm(n)
    tips = t > FINGER_KNUCKLE + 0.1
    off = float(((p[tips] - h0) @ n).mean()) if tips.any() else 0.0
    palm = n if off > 0 else -n
    PALM[side] = tuple(float(x) for x in palm)
    print(f"手 {side}：掌心朝 {tuple(round(float(x), 2) for x in palm)}")


def _skin_skirt(p, idx, bones, vg):
    names = [f"skirt{i}" for i in range(SKIRT_N)]
    ang = np.arctan2(p[:, 0], -(p[:, 1] - SKIRT_CY))
    w = []
    for i in range(SKIRT_N):
        a = 2 * math.pi * i / SKIRT_N
        da = np.abs((ang - a + math.pi) % (2 * math.pi) - math.pi)
        w.append(np.clip(1 - da / (2 * math.pi / SKIRT_N), 0, 1))
    w = np.stack(w, 1)
    t = np.clip((SKIRT_TOP - p[:, 2]) / (SKIRT_TOP - SKIRT_BOT), 0, 1) ** 0.8
    w = w / w.sum(1, keepdims=True) * t[:, None]
    w = np.concatenate([w, (1 - t)[:, None]], 1)
    _assign(w, names + ["pelvis"], idx, vg)


def rigid_part(obj, idx):
    """一小片网格整块用同一组权重（各顶点权重的平均），转起来不变形（胸针、扣子被挤扁的问题）。"""
    me, tot = obj.data, {}
    for vi in idx:
        for g in me.vertices[vi].groups:
            tot[g.group] = tot.get(g.group, 0.0) + g.weight
    s = sum(tot.values()) or 1.0
    for g in obj.vertex_groups:
        g.remove(idx)
    for gi, w in tot.items():
        if w / s > 0.01:
            obj.vertex_groups[gi].add(idx, w / s, "REPLACE")


def _assign(w, names, idx, vg):
    k = min(3, len(names))
    top = np.argsort(-w, 1)[:, :k]
    for row, vi in enumerate(idx):
        ws = w[row, top[row]]
        ws = ws / ws.sum()
        for j, wt in zip(top[row], ws):
            if wt > 0.01:
                vg[names[j]].add([int(vi)], float(wt), "ADD")


# ---------------- 摆姿势：在骨架空间里绕关节转（世界轴），从父到子依次做
def rotate_bone(rig, name, axis, deg):
    pb = rig.pose.bones[N(name)]
    bpy.context.view_layer.update()
    head = pb.matrix.to_translation()
    if axis == "twist":   # 绕骨头自己的方向拧（手腕翻转：掌心朝上、朝里、朝下）
        axis = (pb.tail - pb.head).normalized()
    elif axis == "curl":   # 手指往掌心弯：绕 skin 时算好的轴（A 字站姿里），手转了就跟着手转
        par = pb.parent
        side = name.rsplit(".", 1)[-1]
        axis = (par.matrix.to_3x3() @ par.bone.matrix_local.to_3x3().inverted()) @ Vector(FINGER_AXIS.get(side, Y))
    r = Matrix.Rotation(math.radians(deg), 4, Vector(axis).normalized())
    pb.matrix = Matrix.Translation(head) @ r @ Matrix.Translation(-head) @ pb.matrix
    bpy.context.view_layer.update()


X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
DEPTH = {}


def bone_depth(rig, name):
    if name not in DEPTH:
        b, d = rig.data.bones[N(name)], 0
        while b.parent:
            b, d = b.parent, d + 1
        DEPTH[name] = d
    return DEPTH[name]


def apply_pose(rig, ops, lift=0.0, turn=0.0):
    """ops：[(骨头, 世界轴, 角度), ...]。先清空，再按“父在前”的顺序绕关节转；lift 整体抬高（米），turn 绕竖轴转（度）。"""
    for pb in rig.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    root = rig.pose.bones["root"]
    root.matrix = Matrix.Translation((0, 0, lift)) @ Matrix.Rotation(math.radians(turn), 4, "Z") @ root.matrix
    if ops and not CREATURE and FINGER_CURL > 0:   # 手指自然收拢（每个姿势都一样，所以相对手不转）
        ops = list(ops) + [(f"fingers.{s}", "curl", FINGER_CURL) for s in ("L", "R")]
    ops = [op for op in ops if N(op[0]) in rig.pose.bones]   # 小动物没有双马尾、裙摆，那些转角跳过
    order = sorted(range(len(ops)), key=lambda i: (bone_depth(rig, ops[i][0]), i))
    for i in order:
        name, axis, deg = ops[i]
        if abs(deg) > 1e-4:
            rotate_bone(rig, name, axis, deg)


def sides(fn):
    return [op for s, sg in (("L", 1), ("R", -1)) for op in fn(s, sg)]


def tails_ops(back, sway=0.0, wave=0.0, phase=0.0):
    """双马尾：back 往后飘的程度（度/节），sway 左右甩，wave 沿发束传的波（越往梢越慢半拍）。"""
    ops = []
    for s, sg in (("L", 1), ("R", -1)):
        for i in range(1, len(TAIL_PTS)):
            w = wave * math.sin(phase - i * 0.7)
            ops.append((f"twintail{i}.{s}", X, back * (0.5 + 0.1 * i) + w))
            ops.append((f"twintail{i}.{s}", Y, -3 * sg + sway))
    return ops


def skirt_ops(back_flare, front_flare=-3.0, extra_left_back=0.0, ripple=0.0, phase=0.0):
    ops = []
    for i in range(SKIRT_N):
        a = 2 * math.pi * i / SKIRT_N
        back = -math.cos(a)
        flare = front_flare * (1 - back) / 2 + back_flare * (1 + back) / 2
        if math.sin(a) > 0.3 and back > 0.3:
            flare += extra_left_back
        flare += ripple * math.sin(phase + i * 2 * math.pi / SKIRT_N * 2)
        ops.append((f"skirt{i}", (math.cos(a), math.sin(a), 0), -flare))
    return ops


ARMS_CLOSE_FLY_OUT = -8.0   # arms_close：飞行时上臂往身体收多少（负 = 往里），静止 A 字本身外张约 18°


def fly_ops(lean=24.0, arms_back=40.0, arms_out=12.0, knee=70.0, thigh=30.0, other_knee=22.0, tail_back=15.0,
            skirt_back=7.0, head_up=None):
    """飞行姿势（照设定图）：身体前倾、双臂往后张开、左腿屈膝往后、双马尾往后飘。
    角度都绕世界轴（右手定则）：绕 X 转正角度 = 朝下的骨头往后（+Y）摆、朝上的骨头往前（-Y）倒。"""
    if CREATURE:   # 圆身子：前倾、手往后摆都减半，短腿往后收
        return c_fly_ops(lean * 0.5, arms_back * 0.4, knee * 0.5, thigh * 0.8)
    head_up = lean * 0.75 if head_up is None else head_up
    ops = [("pelvis", X, lean), ("chest", X, -lean / 3), ("head", X, -head_up), ("head", Z, -8)]
    if "arms_close" in TWEAKS:
        arms_out = ARMS_CLOSE_FLY_OUT
    ops += sides(lambda s, sg: [(f"upperarm.{s}", Y, -arms_out * sg), (f"upperarm.{s}", X, arms_back),
                                (f"forearm.{s}", X, arms_back * 0.3)])
    ops += [("upperarm.R", Y, 0 if "arms_close" in TWEAKS else 14),
            # 飞的时候腿不用翘那么高（脚跟穿出裙子），比平时飘着（float_ops：大腿 -10、小腿 42）多抬约 30° 就好
            ("thigh.L", X, -3 + min(thigh, 30) * 0.3), ("shin.L", X, 42 + min(knee, 80) * 0.2), ("foot.L", X, 25),
            ("thigh.R", X, thigh * 0.2), ("shin.R", X, other_knee), ("foot.R", X, 30)]
    ops += tails_ops(tail_back)
    ops += skirt_ops(skirt_back, 3.0, 6.0)
    return ops


# ---------------- 圆身子小动物（--profile creature）的姿势
# yolumo：要保留原图那种呆呆的、慢半拍的感觉。悬停时双臂自然垂在肚子两侧，不要平举；
# 飞行时身体略前倾、短腿往后收、手臂轻轻摆；说话只轻轻转头，不挥手。
# 手臂本来就贴着肚子垂着，往里收会插进肚子，所以只往外、往后转，角度都小
def c_float_ops(bob=0.0, arm=0.0, leg=0.0):
    ops = [("pelvis", X, 3 + bob), ("chest", X, -bob * 0.5), ("head", X, -2)]
    ops += sides(lambda s, sg: [(f"upperarm.{s}", Y, -(3 + arm * 0.5) * sg), (f"upperarm.{s}", X, 3 - arm * 0.3),
                                (f"forearm.{s}", X, -6)])
    ops += [("thigh.L", X, 10 + leg * 0.5), ("shin.L", X, 15 + leg * 0.5), ("foot.L", X, 20),
            ("thigh.R", X, 6 - leg * 0.3), ("shin.R", X, 20 - leg * 0.3), ("foot.R", X, 18)]
    return ops


def c_fly_ops(lean=12.0, arms_back=16.0, knee=35.0, thigh=24.0):
    # 第一轮实测：飞行侧面腿往后甩得很远，大腿根被拉成长管。腿是跟着骨盆前倾一起往后转的，
    # 所以大腿先往回转掉大半前倾，只留一点往后收，膝盖也少弯
    thigh, knee = thigh * 0.25 - lean * 0.6, knee * 0.6
    ops = [("pelvis", X, lean), ("chest", X, -lean / 3), ("head", X, -lean * 0.7)]
    ops += sides(lambda s, sg: [(f"upperarm.{s}", Y, -4 * sg), (f"upperarm.{s}", X, arms_back),
                                (f"forearm.{s}", X, arms_back * 0.2)])
    ops += [("thigh.L", X, thigh), ("shin.L", X, knee), ("foot.L", X, 25),
            ("thigh.R", X, thigh * 0.7), ("shin.R", X, knee * 0.8), ("foot.R", X, 25)]
    return ops


def fly_pose(rig):
    apply_pose(rig, fly_ops())


# ---------------- 动作（30 帧/秒，原地，名字和 rig_buddy.py 一样，游戏里 config 的 BuddyAnims 直接对得上）
FPS = 30
MODEL_H = 1.60   # 原模型高（米）
s_, pi2 = math.sin, 2 * math.pi


def bell(u, edge=0.2):
    if u <= 0 or u >= 1:
        return 0.0
    a = min(1.0, u / edge, (1 - u) / edge)
    return a * a * (3 - 2 * a)


def stand_ops(breath=0.0, sway=0.0):
    """站着：手臂比 A 字站姿收一点，自然下垂。"""
    ops = [("pelvis", Y, sway), ("chest", X, -breath), ("head", X, breath * 0.5)]
    if CREATURE:   # 手本来就垂在肚子两侧，不再往里收
        return ops
    ops += sides(lambda s, sg: [(f"upperarm.{s}", Y, 14 * sg), (f"forearm.{s}", X, -8)])
    ops += tails_ops(0, sway * 0.5)
    return ops


def a_idle(u):
    p = u * pi2
    ops = stand_ops(1.5 * s_(p), 1.2 * s_(p + 1.3))
    ops += [("head", Z, 6 * s_(p + 2.1)), ("head", Y, 3 * s_(p + 0.8))]
    return ops, 0.0, 0.0


def float_ops(bob=0.0, arm=0.0, leg=0.0):
    """待机漂浮（停下来还像在飞、手张着；要一个正常的待机漂浮）。
    按开源“数字生命”工程量的漂浮小伙伴待机姿态调过（只参考数字，没用它的资源）：
    躯干略前倾 5°、头相对后仰 4°；两手往外张 30° 左右自然下垂、肘几乎直；大腿近乎竖直，
    两条小腿往后收、一条弯得少（约 40°）一条弯得多（约 75°），不对称更自然；脚尖绷直。
    说话和闲着的小动作都在这上面做。bob/arm/leg：随时间的小幅变化，由 a_float 给（游戏里另有 Lua 叠加）。"""
    if CREATURE:
        return c_float_ops(bob, arm, leg)
    ops = [("pelvis", X, 5 + bob), ("chest", X, -1 - bob * 0.5), ("head", X, -4), ("head", Y, 2)]
    if "arms_close" in TWEAKS:
        ops += stand_arm_ops(arm, STAND_PALM_IN)
        ops += [("thigh.L", X, -10 - leg), ("shin.L", X, 42 + leg * 1.5), ("foot.L", X, 38),
                ("thigh.R", X, -4 + leg * 0.6), ("shin.R", X, 75 - leg), ("foot.R", X, 32),
                ("thigh.L", Y, -3), ("thigh.R", Y, 3)]
        return ops
    # 实测：手贴着身体被双马尾挡住、正面看不见。改成离身体约 45°（Y 取负是往外张），前臂再往外、往前一点，手离开身体和头发
    ops += sides(lambda s, sg: [(f"upperarm.{s}", Y, -(14 + arm) * sg), (f"upperarm.{s}", X, 4 - arm * 0.3),
                                (f"forearm.{s}", Y, -10 * sg), (f"forearm.{s}", X, -12 - arm)])
    ops += [("thigh.L", X, -10 - leg), ("shin.L", X, 42 + leg * 1.5), ("foot.L", X, 38),
            ("thigh.R", X, -4 + leg * 0.6), ("shin.R", X, 75 - leg), ("foot.R", X, 32),
            ("thigh.L", Y, -3), ("thigh.R", Y, 3)]
    return ops


def a_float(u):
    """原地漂浮：在 float_ops 上加很小的呼吸、手和腿的上下，双马尾、裙摆自然垂着轻轻飘。"""
    p = u * pi2
    ops = float_ops(1.5 * s_(p), 3 * s_(p + 0.6), 3 * s_(p + 1.4))
    ops += [("head", Z, 3 * s_(p + 0.7)), ("head", Y, 2 * s_(p + 1.9))]
    ops += tails_ops(0, 2 * s_(p + 0.4), 3, p) + skirt_ops(0, 0, 0, 1.5, p)
    return ops, 0.015 * s_(p - 0.8), 0.0


def wrist_twist(s, sg, deg):
    """手腕翻转：deg 正 = 掌心往身体里翻（左右手同号）。骨架没有前臂扭转骨，前臂、手各拧一半，手腕不拧成麻花"""
    return [(f"forearm.{s}", "twist", deg * sg * 0.5), (f"hand.{s}", "twist", deg * sg * 0.5)]


# 站着时掌心翻向大腿（像游戏主角那样手掌自然垂下；原来掌心朝前，像在展示手）。
# 实机放大看：固定拧 80° 拧反了，站着手背朝前、掌心朝后偏外。改成绑骨时按手的网格算：
# 摆好站姿后试不同拧法，挑掌心最朝大腿（略朝后）、拇指朝前的那个，左右手各算各的（solve_stand_palm）
STAND_PALM_IN = {"L": 0.0, "R": 0.0}
PALM_TARGET_BACK = 0.25   # 掌心朝里，稍微朝后一点（真人放松站着的样子）


def _twist_of(palm_in, s):
    return palm_in.get(s, 0.0) if isinstance(palm_in, dict) else palm_in


def palm_world(rig, s):
    """当前姿势下 s 侧掌心朝向（世界坐标）"""
    pb = rig.pose.bones[N("hand." + s)]
    r = pb.matrix.to_3x3() @ pb.bone.matrix_local.to_3x3().inverted()
    return (r @ Vector(PALM.get(s, (0, -1, 0)))).normalized()


def solve_stand_palm(rig):
    if CREATURE or not PALM:
        return
    best = {}
    for s, sg in (("L", 1), ("R", -1)):
        want = Vector((-sg, PALM_TARGET_BACK, 0)).normalized()   # 左手在 +X，朝身体是 -X；身后是 +Y
        cands = [(-180 + 10 * i) for i in range(36)]
        for step in (None, 5, 1):
            if step:
                c0 = best[s][1]
                cands = [c0 + step * j for j in range(-2, 3)]
            for deg in cands:
                apply_pose(rig, stand_float_ops(palm_in={s: deg}))
                score = palm_world(rig, s).dot(want)
                if s not in best or score > best[s][0]:
                    best[s] = (score, deg)
        STAND_PALM_IN[s] = float(best[s][1])
        apply_pose(rig, stand_float_ops())
        print(f"站姿 {s} 手：拧 {STAND_PALM_IN[s]:.0f}°，掌心朝 {tuple(round(x, 2) for x in palm_world(rig, s))}（和目标夹角 {math.degrees(math.acos(min(1, best[s][0]))):.0f}°）")
    apply_pose(rig, [])


def stand_arm_ops(arm, palm_in):
    return sides(lambda s, sg: [(f"upperarm.{s}", Y, -(2 + arm * 0.5) * sg), (f"upperarm.{s}", X, -6 - arm * 0.3),
                                (f"forearm.{s}", Y, 4 * sg), (f"forearm.{s}", X, -30 - arm * 0.5)] + wrist_twist(s, sg, _twist_of(palm_in, s)))


def stand_float_ops(bob=0.0, arm=0.0, leg=0.0, palm_in=STAND_PALM_IN):
    """站稳后的待机（主角站稳了，她还一只脚翘着，像在飞）。
    上身和手沿用 float_ops；腿自然垂下：大腿竖直，小腿只弯十度左右、两条略有差别，脚尖朝下。"""
    ops = [o for o in float_ops(bob, arm, 0.0) if not o[0].startswith(("thigh", "shin", "foot"))]
    if CREATURE:   # 短腿直直垂着
        return ops + [("thigh.L", X, 2 + leg * 0.3), ("shin.L", X, 4), ("thigh.R", X, -1 - leg * 0.2), ("shin.R", X, 3)]
    # 两只手一直支棱着，胳膊不会打弯。站着时手臂不再往外张 45°（那是飞着时防头发挡手的），
    # 收回到 A 字站姿那样（约 20°），肘往前弯约 30°，手落在身体两侧偏前，不被双马尾挡住
    ops = [o for o in ops if not o[0].startswith(("upperarm", "forearm", "hand"))]
    ops += stand_arm_ops(arm, palm_in)
    ops += [("thigh.L", X, -2 - leg * 0.3), ("shin.L", X, 12 + leg * 0.5), ("foot.L", X, 30),
            ("thigh.R", X, 2 + leg * 0.2), ("shin.R", X, 8 - leg * 0.3), ("foot.R", X, 26),
            ("thigh.L", Y, -2), ("thigh.R", Y, 2)]
    return ops


def a_standfloat(u):
    """站稳后原地待机：和 a_float 一样轻轻呼吸、飘，只是腿垂着。"""
    p = u * pi2
    ops = stand_float_ops(1.5 * s_(p), 3 * s_(p + 0.6), 2 * s_(p + 1.4))
    ops += [("head", Z, 3 * s_(p + 0.7)), ("head", Y, 2 * s_(p + 1.9))]
    ops += tails_ops(0, 2 * s_(p + 0.4), 3, p) + skirt_ops(0, 0, 0, 1.5, p)
    return ops, 0.015 * s_(p - 0.8), 0.0


def a_walk(u):
    p = u * pi2
    st = s_(p)
    ops = [("pelvis", Z, st * 5), ("pelvis", X, 3), ("chest", Z, -st * 7)]
    ops += sides(lambda s, sg: [(f"upperarm.{s}", Y, 12 * sg), (f"upperarm.{s}", X, -st * 22 * sg),
                                (f"forearm.{s}", X, -12)])
    ops += [("thigh.L", X, st * 26), ("thigh.R", X, -st * 26),
            ("shin.L", X, max(0.0, -s_(p + 1.2)) * 40), ("shin.R", X, max(0.0, s_(p + 1.2)) * 40)]
    ops += tails_ops(4, 0, 6, p * 2) + skirt_ops(2, 2, 0, 3, p * 2)
    return ops, abs(st) * 0.012, 0.0


def make_fly(lean, flutter, bob, tail, skirt, arms_back, knee):
    if "hair_avoid" in TWEAKS and not CREATURE:   # v2 交接：快飞第 1 帧前臂穿马尾。手少往后甩，马尾多往后扬
        arms_back, tail = arms_back * 0.55, tail * 1.8

    def f(u):
        p = u * pi2
        ops = fly_ops(lean + 2 * s_(p), arms_back + 6 * s_(p + 0.5), 12, knee + flutter * s_(p * 2),
                      28 + flutter * 0.4 * s_(p * 2 + 1), 22 + flutter * 0.5 * s_(p * 2 + 2.5),
                      tail, skirt)
        ops += tails_ops(0, 0, 4 + tail * 0.3, p * 2) + skirt_ops(0, 0, 0, 2 + skirt * 0.3, p * 2)
        ops += [("head", Z, 4 * s_(p))]
        return ops, bob * s_(p - 0.8), 0.0
    return f


def a_talk(u):
    p = u * pi2
    if CREATURE:   # 说话只轻轻点头、转头，不比划
        return float_ops() + [("head", X, 4 * s_(p * 3)), ("head", Z, 8 * s_(p)), ("head", Y, 3 * s_(p + 1))], 0.01 * s_(p), 0.0
    ops = float_ops()
    ops += [("head", X, 6 * s_(p * 3)), ("head", Y, 4 * s_(p)),
            ("upperarm.R", X, -75 - 8 * s_(p * 2)), ("upperarm.R", Y, -22), ("forearm.R", X, -35)]
    # 右手往前抬到胸口比划（实机：原来 -50 从正面看像往侧下方伸，加大往前、往里收一点）
    return ops, 0.01 * s_(p), 0.0


def talk_gesture_ops(which):
    """说话手势（说话时胳膊稍微动一下、先伸个手，像正常人说话；又说一直手心朝上、抬起放下很机械）。
    站着的待机姿势上，几种不同的手、不同的掌心朝向，游戏里每句话随机挑几个、快慢也随机：
    a = 右手往前伸、掌心朝上；c = 左手往前伸、掌心朝上；b = 两手往前抬、掌心相对；
    d = 右手低一点往前、掌心朝下、手腕往下压（像在说“这个”）；e = 左手往外摊开、掌心朝上朝外。
    X 取负 = 往前；twist 正 = 掌心往身体里翻（左手），右手反过来。手在腰到胸口之间，不碰脸和双马尾"""
    # 手势时手腕从“掌心朝大腿”翻回来（抬手的过程里就是一次自然的翻腕）
    ops = stand_float_ops(palm_in=0.0)
    if CREATURE:   # 圆身子说话只轻轻点头
        return ops + [("head", X, 4 if which in "bd" else -2)]
    # 往前伸：上臂往前抬、稍往里收，前臂再往前抬，手在身前胸口下面（伸平时掌心自然朝上）
    reach = lambda s, sg, tw: [(f"upperarm.{s}", X, -28), (f"upperarm.{s}", Y, 10 * sg),   # noqa: E731
                               (f"forearm.{s}", X, -35), (f"hand.{s}", X, -10)] + wrist_twist(s, sg, tw)
    if which == "a":
        ops += reach("R", -1, 15) + [("forearm.L", X, -8), ("head", Z, -4), ("head", X, 3)]
    elif which == "c":
        ops += reach("L", 1, 15) + [("forearm.R", X, -8), ("head", Z, 4), ("head", X, 3)]
    elif which == "b":
        ops += sides(lambda s, sg: [(f"upperarm.{s}", X, -14), (f"upperarm.{s}", Y, 4 * sg),
                                    (f"forearm.{s}", X, -30)] + wrist_twist(s, sg, 70))
        ops += [("head", X, -3)]
    elif which == "d":
        ops += [("upperarm.R", X, -16), ("upperarm.R", Y, -8), ("forearm.R", X, -38),
                ("hand.R", X, 12)] + wrist_twist("R", -1, -120) + [ ("forearm.L", X, -6), ("head", X, 5), ("head", Z, -3)]
    else:   # e
        ops += [("upperarm.L", X, -12), ("upperarm.L", Y, -14), ("forearm.L", X, -38),
                ("forearm.R", X, -6)] + wrist_twist("L", 1, -35) + [ ("head", Z, 6), ("head", Y, 4)]
    return ops


def make_talk_gesture(which):
    def f(u):
        return talk_gesture_ops(which), 0.0, 0.0
    return f


def a_stretch(u):
    up = bell(u, 0.3)
    if "hair_avoid" in TWEAKS and not CREATURE:   # v2 交接：第 39 帧双臂穿过马尾。手往前举，两边马尾往后外分开
        ops = stand_ops() + [("chest", X, 8 * up), ("head", X, 12 * up)]
        ops += sides(lambda s, sg: [(f"upperarm.{s}", Y, -140 * up * sg), (f"upperarm.{s}", X, -25 * up),
                                    (f"twintail1.{s}", X, 25 * up), (f"twintail1.{s}", Y, -6 * up * sg)])
        return ops, 0.02 * up, 0.0
    if CREATURE:   # 第一轮实测：举过头顶两只上臂插进头两侧。圆身子头大手短，往斜上方张开就好
        ops = stand_ops() + [("chest", X, 6 * up), ("head", X, 10 * up)]
        ops += sides(lambda s, sg: [(f"upperarm.{s}", Y, -110 * up * sg), (f"forearm.{s}", Y, -25 * up * sg)])
        return ops, 0.02 * up, 0.0
    ops = stand_ops() + [("chest", X, 10 * up), ("head", X, 18 * up)]
    ops += sides(lambda s, sg: [(f"upperarm.{s}", Y, -150 * up * sg)])
    return ops, 0.02 * up, 0.0


def a_look(u):
    y = s_(u * pi2) * 40 * bell(u, 0.15)
    return float_ops() + [("chest", Z, y * 0.3), ("head", Z, y)], 0.0, 0.0


def a_spin(u):
    sm = u * u * (3 - 2 * u)
    hop = s_(u * math.pi)
    ops = fly_ops(4, 10, 40 * hop + 10, 30, 10, 10, 30 * hop, 25 * hop)
    return ops, 0.08 * hop, 360 * sm


def a_hop(u):
    k = (u * 2) % 1
    up = max(0.0, s_(k * math.pi))
    ops = stand_ops() + sides(lambda s, sg: [(f"upperarm.{s}", Y, -40 * up * sg)])
    ops += [("thigh.L", X, -25 * up), ("thigh.R", X, -25 * up), ("shin.L", X, 50 * up), ("shin.R", X, 50 * up)]
    ops += tails_ops(-15 * up) + skirt_ops(-6 * up, -6 * up)
    return ops, 0.12 * up, 0.0


def a_wag(u):
    """没有尾巴：甩双马尾 + 裙摆转一圈。"""
    b = bell(u, 0.15)
    p = u * pi2 * 4
    ops = float_ops() + [("pelvis", Z, 12 * s_(p) * b), ("head", Y, 8 * s_(p) * b)]
    ops += tails_ops(0, 18 * s_(p - 0.6) * b, 10 * b, p) + skirt_ops(0, 0, 0, 8 * b, p)
    return ops, 0.0, 0.0


def a_wave(u):
    b = bell(u, 0.2)
    if "hair_avoid" in TWEAKS:   # v2 交接：第 37 帧前臂、泡袖和马尾相交。手往前抬、右边马尾往后外让
        ops = float_ops()
        ops += [("upperarm.R", Y, 120 * b), ("upperarm.R", X, -25 * b),
                ("forearm.R", Y, (30 + 25 * s_(u * pi2 * 3)) * b), ("head", Y, -8 * b),
                ("twintail1.R", X, 22 * b), ("twintail1.R", Y, 14 * b)]
        return ops, 0.0, 0.0
    if CREATURE:   # 第一轮实测：上臂转 130 度整条被拉细。上臂只抬到水平，前臂竖起来摆
        ops = float_ops() + [("upperarm.R", Y, 90 * b), ("forearm.R", Y, (75 + 25 * s_(u * pi2 * 3)) * b),
                             ("head", Y, -6 * b)]
        return ops, 0.0, 0.0
    ops = float_ops()
    ops += [("upperarm.R", Y, 130 * b), ("forearm.R", Y, (30 + 25 * s_(u * pi2 * 3)) * b), ("head", Y, -8 * b)]
    return ops, 0.0, 0.0


def a_scratch(u):
    b = bell(u, 0.25)
    if "hair_avoid" in TWEAKS:   # v2 交接：第 18/34/50 帧左肩和泡袖脱节。少抬一点、手往前到头侧，马尾让开
        ops = float_ops()
        ops += [("upperarm.L", Y, -125 * b), ("upperarm.L", X, -20 * b),
                ("forearm.L", Y, -(95 + 10 * s_(u * pi2 * 6)) * b), ("head", Y, 10 * b),
                ("twintail1.L", X, 20 * b), ("twintail1.L", Y, -14 * b)]
        return ops, 0.0, 0.0
    if CREATURE:   # 第一轮实测：手插进头顶。上臂抬到水平，前臂竖起来，手在头侧边挠
        ops = float_ops() + [("upperarm.L", Y, -95 * b), ("upperarm.L", X, -10 * b),
                             ("forearm.L", Y, -(105 + 8 * s_(u * pi2 * 6)) * b), ("head", Y, 12 * b)]
        return ops, 0.0, 0.0
    ops = float_ops()
    ops += [("upperarm.L", Y, -150 * b), ("forearm.L", Y, -(100 + 10 * s_(u * pi2 * 6)) * b), ("head", Y, 10 * b)]
    return ops, 0.0, 0.0


def a_doze(u):
    sink = (u / 0.85) ** 2 if u < 0.85 else max(0.0, 1 - (u - 0.85) / 0.05)
    jolt = s_((u - 0.85) / 0.12 * math.pi) if 0.85 < u < 0.97 else 0
    ops = float_ops() + [("head", X, 28 * sink - 10 * jolt), ("head", Y, 6 * sink),
                                                  ("chest", X, 6 * sink)]
    return ops, -0.03 * sink + 0.03 * jolt, 0.0


ACTIONS = [
    ("idle", 60, a_idle), ("walk", 24, a_walk),
    ("hover", 48, make_fly(10, 8, 0.02, 5, 3, 22, 40)), ("float", 90, a_float), ("standfloat", 90, a_standfloat),
    ("fly", 36, make_fly(24, 12, 0.015, 15, 7, 40, 70)),
    ("flyfast", 24, make_fly(28, 14, 0.01, 20, 12, 50, 80)),   # 原来 36 度趴太平
    ("talk", 30, a_talk),
    ("talka", 4, make_talk_gesture("a")), ("talkb", 4, make_talk_gesture("b")), ("talkc", 4, make_talk_gesture("c")),
    ("talkd", 4, make_talk_gesture("d")), ("talke", 4, make_talk_gesture("e")),
    ("stretch", 78, a_stretch), ("look", 90, a_look), ("spin", 48, a_spin), ("hop", 42, a_hop), ("wag", 66, a_wag),
    ("wave", 72, a_wave), ("scratch", 66, a_scratch), ("doze", 120, a_doze),
]


# 实机：悬停、站着时她的右马尾比左马尾往外多翘十几度，再加上轻摆就像隔几秒往外翘一下。原因是这些姿势里头往她左边
# 歪了约 4°（待机的歪头），马尾挂在头上跟着歪：左边往里收、右边往外甩。马尾该受重力往下垂，不该跟着头歪。
# 这几段垂着的动作每一帧摆完以后，把两条马尾第 1 节绕前后轴各转一点，让左右往外张的角度一样（取两边的平均）
SYM_TAIL_ACTS = {"float", "standfloat", "talk", "talka", "talkb", "talkc", "talkd", "talke", "doze", "look"}


def _tail_out_deg(rig, s):
    a = rig.pose.bones.get(f"twintail1.{s}")
    b = rig.pose.bones.get(f"twintail{len(TAIL_PTS) - 1}.{s}")
    if not a or not b:
        return None
    d = b.tail - a.head
    out = d.x if s == "L" else -d.x
    return math.degrees(math.atan2(out, -d.z))


def sym_tails(rig):
    if CREATURE:
        return None
    oL, oR = _tail_out_deg(rig, "L"), _tail_out_deg(rig, "R")
    if oL is None or oR is None:
        return None
    m = (oL + oR) / 2
    # 绕世界 +Y 转正角度：朝下的骨头往 -X 摆（左边往里收、右边往外）
    rotate_bone(rig, "twintail1.L", Y, oL - m)
    rotate_bone(rig, "twintail1.R", Y, m - oR)
    return oL - oR


def record_actions(rig):
    """先按原来的 A 字静止姿势算出每段动作每一帧每根骨头的姿势（骨架空间矩阵），记下来；
    换静止姿势以后再写关键帧，动作看起来不变。"""
    rec = []
    names = sorted((pb.name for pb in rig.pose.bones), key=lambda n: bone_depth(rig, n))
    for name, frames, fn in ACTIONS:
        fr = []
        for f in range(frames + 1):
            ops, lift, turn = fn(f / frames)
            apply_pose(rig, ops, lift, turn)
            if name in SYM_TAIL_ACTS:
                diff = sym_tails(rig)
                if f == 0 and diff is not None:
                    print(f"{name}：两条马尾往外张的角度差 {diff:.1f}°，已拉平")
            fr.append({n: rig.pose.bones[n].matrix.copy() for n in names})
        rec.append((name, frames, fr))
    apply_pose(rig, [])
    return names, rec


def bake_actions(rig, names, rec):
    rig.animation_data_create()
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
    made = []
    for name, frames, fr in rec:
        act = bpy.data.actions.new(name)
        act.use_fake_user = True
        rig.animation_data.action = act
        for f, mats in enumerate(fr):
            for n in names:
                rig.pose.bones[n].matrix = mats[n]
                bpy.context.view_layer.update()
            for pb in rig.pose.bones:
                pb.keyframe_insert("rotation_quaternion", frame=f + 1)
                pb.keyframe_insert("location", frame=f + 1)
        made.append((name, frames))
        tr = rig.animation_data.nla_tracks.new()
        tr.name = name
        tr.strips.new(name, 1, act)
        tr.mute = True
    rig.animation_data.action = None
    sc = bpy.context.scene
    sc.render.fps = FPS
    sc.frame_start, sc.frame_end = 1, max(fr for _, fr in made) + 1
    return made


def turn_around(obj, rig, back=False):
    """导出前把模型和骨架整个绕竖轴转 TURN_DEG 度（back=True 转回来），游戏里 BuddyYaw 用默认的 0。
    只转静止姿势，动作是相对骨头的，不受影响。"""
    r = Matrix.Rotation(math.radians(-TURN_DEG if back else TURN_DEG), 4, "Z")
    obj.data.transform(r)
    rig.data.transform(r)
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    rig.select_set(True)


# ---------------- 给游戏 Lua 用的“关键姿势表”
# 实机：游戏放打包动作必崩，只能 Lua 转骨头。所以从做好的动作里挑几帧当关键姿势，
# 算出每根骨头相对静止姿势（飞行姿势）的转角，写成 Lua 表；游戏里 uebuddy.lua 按状态在这几个姿势之间平滑切换。
# 姿势名: (取哪段动作, 取那段的第几成)
POSE_FRAMES = {
    "hover": ("float", 0.0), "flyfast": ("flyfast", 0.0), "talk": ("talk", 0.25),
    # 说话手势：游戏里说话时在这三个之间轮流慢慢换
    "talka": ("talka", 0.0), "talkb": ("talkb", 0.0), "talkc": ("talkc", 0.0), "talkd": ("talkd", 0.0),
    "talke": ("talke", 0.0),
    # 停着就用待机漂浮姿势（游戏里停着都摆 stand）。站稳了还翘着一只脚像在飞，
    # stand 改成腿自然垂下的 standfloat；hover（跟飞时偶尔慢下来）仍是两腿往后收的漂浮
    "stand": ("standfloat", 0.0),
    "wave": ("wave", 0.5), "stretch": ("stretch", 0.5), "scratch": ("scratch", 0.5), "doze": ("doze", 0.8),
}
# 裙摆 8 片、双马尾第 4 节以后、脚不写（太多根，游戏里由 skirt、hair 总根整体摆）
# 裙摆也写进去——静止姿势（飞行）里裙摆往后飘，停下来站着也像顶着风（实测）
POSE_SKIP = ("root",
             "twintail4.L", "twintail4.R", "twintail5.L", "twintail5.R")   # 脚要写：漂浮时脚尖朝下
# 双马尾写到第 3 节：静止姿势（飞行）里双马尾往后飘，停下来时要垂下来，不然像钢针一样立在半空
POSE_MIN_DEG = 6.0   # 所有姿势里相对父骨头都转不到这么多的骨头不写（省引擎调用）


def export_pose_lib(rig, rec, path):
    """转角换到虚幻组件空间：先按导出时转的 TURN_DEG 度转，再把 Blender 的 Y 翻过来（虚幻 = (X, -Y, Z)，
    实机朝向测定和这个一致），四元数 (w,x,y,z) → (w,-x,y,-z)。游戏里：新朝向 = 转角 × 静止朝向（组件空间）。
    实机第五轮试过不取反：手臂全往身后斜下方伸，明显错了，取反是对的。
    （第四轮以为左右反了，其实是侧面看两只手叠在一起、只看得到一只，误判。看左右手要拿正面图和 preview_poses.png 对照。）"""
    t = Matrix.Rotation(math.radians(TURN_DEG), 3, "Z")
    frames = {n: fr for n, _, fr in rec}
    rest = {b.name: b.matrix_local.to_3x3() for b in rig.data.bones}
    out, used = {}, set()
    for pose, (act, u) in POSE_FRAMES.items():
        fr = frames[act]
        mats = fr[min(len(fr) - 1, round(u * (len(fr) - 1)))]
        d = {}
        for n, m in mats.items():
            if n in POSE_SKIP:
                continue
            q = (t @ (m.to_3x3() @ rest[n].inverted()) @ t.inverted()).to_quaternion()
            if q.w < 0:
                q = -q
            # 只写“相对父骨头”转了的骨头：游戏里骨头存的是相对父骨头的姿势，父骨头转了，子骨头自动跟着
            par = rig.data.bones[n].parent
            if par and par.name in mats:
                lp = (mats[par.name].to_3x3().inverted() @ m.to_3x3())
                lr = (rest[par.name].inverted() @ rest[n])
                local = math.degrees((lp @ lr.inverted()).to_quaternion().angle)
            else:
                local = math.degrees(q.angle)
            d[n] = (local, (-q.x, q.y, -q.z, q.w))   # 虚幻 FQuat 顺序 X Y Z W
        out[pose] = d
        used |= {n for n, (a, _) in d.items() if a >= POSE_MIN_DEG}
    order = [b.name for b in sorted(rig.data.bones, key=lambda b: bone_depth(rig, b.name)) if b.name in used]
    lines = ["-- 由 tools/ue_buddy/rig_humanoid.py 生成，别手改。模型 " + NAME + " 的关键姿势：",
             "-- 每根骨头相对静止姿势的转角（虚幻组件空间四元数 X Y Z W）。bones 按父骨头在前排好。",
             "return {", "    bones = { " + ", ".join(f'"{n}"' for n in order) + " },"]
    if BLINK_CLOSED is not None:
        lines.append(f"    blinkClosed = {BLINK_CLOSED},   -- 闭眼时眼睛压扁到原来的多少（这个模型专用，优先于 config 的 BlinkClosed）")
    if IRIS and EYE_LAYERS:
        lim = {k: IRIS_LIMIT.get(k, EYE_LAYERS["yaw" if k in ("left", "right") else "pitch"]) for k in ("left", "right", "up", "down")}
        lines.append(f"    -- 虹膜（iris.L/R）往她自己的左、右、上、下最多转几度（绑骨时按“不穿出眼白”量过）")
        lines.append(f"    iris = {{ left = {lim['left']:g}, right = {lim['right']:g}, up = {lim['up']:g}, down = {lim['down']:g} }},")
    if HEAD_SCALE:
        lines.append(f"    headScale = {HEAD_SCALE},   -- 头整体缩放（游戏里缩 head 骨头，脸、眼、发根、马尾一起缩）")
    if MOUTH_OPEN:
        lines.append("    -- 说话张嘴：全开时这几根骨头的转角（组件空间，乘在静止朝向前；游戏里按张嘴程度从 0 插值到它）")
        lines.append("    mouth = {")
        for n, (x, y, z, w) in MOUTH_OPEN.items():
            lines.append(f'        ["{n}"] = {{ {x:.5f}, {y:.5f}, {z:.5f}, {w:.5f} }},')
        lines.append("    },")
    lines.append("    poses = {")
    for pose in POSE_FRAMES:
        lines.append(f"        {pose} = {{")
        for n in order:
            x, y, z, w = out[pose][n][1]
            lines.append(f'            ["{n}"] = {{ {x:.4f}, {y:.4f}, {z:.4f}, {w:.4f} }},')
        lines.append("        },")
    lines += ["    },", "}", ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("关键姿势：", ", ".join(POSE_FRAMES), "；骨头：", " ".join(order))


def make_fly_rest(obj, rig):
    """把飞行姿势变成静止姿势：模型按飞行姿势变形后固定下来（权重不变），骨架的静止姿势也换成飞行姿势。"""
    fly_pose(rig)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier="Armature")
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="POSE")
    bpy.ops.pose.armature_apply(selected=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    mod = obj.modifiers.new("Armature", "ARMATURE")
    mod.object = rig


# ---------------- 渲染预览
# 拼图用 Pillow；Blender 5.3 自带的 Python 没有 Pillow（游戏电脑实测 --preview 报 No module named 'PIL'），
# 没有就用 Blender 自己读写 png 拼，只是不写动作名字
try:
    from PIL import Image, ImageDraw
except ImportError:
    class Image:
        """只实现预览拼图用到的几个：open / new / convert / paste / save / size。像素存成 numpy（上到下、RGB、0～255）。"""

        def __init__(self, px):
            self.px = px

        @property
        def size(self):   # 宽, 高（和 Pillow 一样）。游戏电脑：eye_sheet 用到它，没有就报错、后面的预览都没出
            return self.px.shape[1], self.px.shape[0]

        @staticmethod
        def open(path):
            im = bpy.data.images.load(path)
            w, h = im.size
            px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1, :, :3]
            bpy.data.images.remove(im)
            return Image((np.clip(px, 0, 1) * 255).astype(np.uint8))

        @staticmethod
        def new(mode, size, color="white"):
            return Image(np.full((size[1], size[0], 3), 255, np.uint8))

        def convert(self, mode):
            return self

        def paste(self, other, xy):
            x, y = xy
            h, w = other.px.shape[:2]
            h, w = min(h, self.px.shape[0] - y), min(w, self.px.shape[1] - x)
            self.px[y:y + h, x:x + w] = other.px[:h, :w]

        def save(self, path, **kw):
            h, w = self.px.shape[:2]
            im = bpy.data.images.new("_sheet", w, h)
            rgba = np.concatenate([self.px[::-1].astype(np.float32) / 255, np.ones((h, w, 1), np.float32)], 2)
            im.pixels[:] = rgba.ravel()
            im.filepath_raw = path
            im.file_format = "PNG"
            im.save()
            bpy.data.images.remove(im)

    class ImageDraw:
        @staticmethod
        def Draw(sheet):
            class _D:
                def text(self, *a, **k):
                    pass
            return _D()


def setup_render():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 24
    sc.cycles.use_denoising = True
    sc.render.resolution_x = sc.render.resolution_y = SIZE
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("W")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (1, 1, 1, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.9
    sc.world = w
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sun.data.energy = 2.0
    sun.rotation_euler = (math.radians(50), 0, math.radians(-30))
    sc.collection.objects.link(sun)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 1.9
    sc.collection.objects.link(cam)
    sc.camera = cam
    return cam


def shoot(cam, path, views):
    tiles = []
    for i, yaw in enumerate(views):
        a = math.radians(yaw)
        cam.location = (math.sin(a) * 4, -math.cos(a) * 4, 0.82)
        cam.rotation_euler = (math.radians(90), 0, a)
        bpy.context.scene.render.filepath = f"{path}_{i}.png"
        bpy.ops.render.render(write_still=True)
        tiles.append(Image.open(f"{path}_{i}.png").convert("RGB"))
        os.remove(f"{path}_{i}.png")
    sheet = Image.new("RGB", (SIZE * len(tiles), SIZE), "white")
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * SIZE, 0))
    sheet.save(path + ".png")


def action_sheet(cam, rig, path, cols=4):
    """每个动作截 cols 帧（斜前方 30 度），一行一个动作，左边写名字。"""
    cell = SIZE
    sc = bpy.context.scene
    sc.render.resolution_x = sc.render.resolution_y = cell
    a = math.radians(-30)
    cam.location = (math.sin(a) * 4, -math.cos(a) * 4, 0.85)
    cam.rotation_euler = (math.radians(90), 0, a)
    sheet = Image.new("RGB", (cell * cols + 90, cell * len(ACTIONS)), "white")
    dr = ImageDraw.Draw(sheet)
    for r, (name, frames, _) in enumerate(ACTIONS):
        rig.animation_data.action = bpy.data.actions[name]
        dr.text((8, r * cell + cell // 2), name, fill=(0, 0, 0))
        for c in range(cols):
            sc.frame_set(1 + round(frames * c / cols))
            sc.render.filepath = path + "_tmp.png"
            bpy.ops.render.render(write_still=True)
            sheet.paste(Image.open(path + "_tmp.png").convert("RGB"), (90 + c * cell, r * cell))
    os.remove(path + "_tmp.png")
    sheet.save(path)
    sc.render.resolution_x = sc.render.resolution_y = SIZE


def pose_sheet(cam, rig, path, views=(0, 90)):
    """关键姿势表对照图：静止姿势 + 每个关键姿势，一列一个，上排正面、下排侧面。和游戏截图对着看手脚方向。"""
    cell = SIZE
    sc = bpy.context.scene
    cols = [("rest", None, 0.0)] + [(k, a, u) for k, (a, u) in POSE_FRAMES.items()]
    sheet = Image.new("RGB", (cell * len(cols), cell * len(views) + 24), "white")
    dr = ImageDraw.Draw(sheet)
    for c, (name, act, u) in enumerate(cols):
        dr.text((c * cell + 8, 6), name, fill=(0, 0, 0))
        if act:
            n = dict((a, f) for a, f, _ in ACTIONS)[act]
            rig.animation_data.action = bpy.data.actions[act]
            sc.frame_set(1 + round(u * (n - 1)))
        else:
            rig.animation_data.action = None
            apply_pose(rig, [])
        for r, yaw in enumerate(views):
            a = math.radians(yaw)
            cam.location = (math.sin(a) * 4, -math.cos(a) * 4, 0.82)
            cam.rotation_euler = (math.radians(90), 0, a)
            sc.render.filepath = path + "_tmp.png"
            bpy.ops.render.render(write_still=True)
            sheet.paste(Image.open(path + "_tmp.png").convert("RGB"), (c * cell, 24 + r * cell))
    os.remove(path + "_tmp.png")
    sheet.save(path)


def main():
    obj = load()
    rig = rig_creature(obj) if CREATURE else rig_girl(obj)
    finish(obj, rig)


def rig_creature(obj):
    """一整块连着的圆身子：不分零件，用 Blender 的自动权重（按骨头到表面的“热扩散”算，关节处过渡柔和，
    肚子这种大块不会被手臂骨头随便拽走）。眼珠单独两片，只跟自己的眼睛骨头。"""
    # glb 读进来时贴图接缝处的顶点是断开的，自动权重会整块算失败（“Bone Heat Weighting: failed”），先按位置合并
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    n0 = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    print("合并接缝顶点：", n0, "→", len(bm.verts))
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    co = np.array([v.co[:] for v in obj.data.vertices])
    eyes, balls = eye_parts(obj, loose_parts(obj))
    print("眼睛：", {k: len(v) for k, v in eyes.items()} or "没找到（EYE_UV 不对？），不加眨眼骨头")
    rotor_at = rotor_base(co) if ROTOR else None
    doze = doze_points(co) if DOZE_FX else None
    rig = build_armature({k: eye_pivot(co, balls[k]) for k in eyes}, rotor_at, doze)
    off = [b for b in rig.data.bones if b.name in ("root", "rotor") + DOZE_BONES or b.name.startswith("eye.")]
    for b in off:   # 自动权重只算身体骨头
        b.use_deform = False
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    for b in off:
        b.use_deform = b.name != "root"
    for side, ids in eyes.items():   # 眼珠只跟自己的骨头（头转它跟着转）
        if "eye." + side not in obj.vertex_groups:
            obj.vertex_groups.new(name="eye." + side)
        for g in obj.vertex_groups:
            g.remove(ids)
        obj.vertex_groups["eye." + side].add(ids, 1.0, "REPLACE")
    if rotor_at:
        obj = add_rotor(obj, rig, rotor_at)
    if BAKE_SHADING > 0:
        bake_shading(obj, BAKE_SHADING)
    if doze:   # 烘完明暗再加：泡泡和 Z 不挡鼻子、头顶的明暗
        obj = add_doze_fx(obj, doze)
    print("自动权重：", ", ".join(g.name for g in obj.vertex_groups))
    return rig


# ---------------- 头顶小螺旋桨（--rotor）
# 贴图左下角没用到的一小块（yolumo 的 UV 从 v=0.05 往上才有东西）：涂两块纯色，螺旋桨的面 UV 都指到色块中间
ROTOR_LEAF = (0.035, 0.022, (0.47, 0.73, 0.31))   # 叶子形桨叶：嫩绿
ROTOR_WOOD = (0.095, 0.022, (0.86, 0.72, 0.46))   # 帽座、短杆、顶上的小圆球：浅木色


def rotor_base(co):
    """帽座的位置：头顶正中最高点往下一点点（坐进头里，转起来看不到缝）。"""
    top = co[np.abs(co[:, 0]) < 0.08]
    p = top[top[:, 2].argmax()]
    return (0.0, float(p[1]), float(p[2]) - 0.012)


def paint_rotor_colors():
    for im in bpy.data.images:
        w, h = im.size
        if w == 0:
            continue
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        for u, v, rgb in (ROTOR_LEAF, ROTOR_WOOD):
            x0, x1 = int((u - 0.025) * w), int((u + 0.025) * w)
            y0, y1 = int((v - 0.018) * h), int((v + 0.018) * h)
            px[y0:y1, x0:x1, :3] = rgb
            px[y0:y1, x0:x1, 3] = 1.0
        im.pixels[:] = px.ravel()
        im.pack()


def add_rotor(obj, rig, at):
    """帽座（扁圆柱）+ 短杆 + 顶上小圆球 + 两片叶子形桨叶（略微翘起、带一点扭角，像真的桨），
    全部只跟 rotor 骨头，合进身体同一个网格、同一张贴图（不受光材质只认 1 个材质槽）。"""
    x0, y0, z0 = at
    parts = []

    def prim(op, uv, **kw):
        op(**kw)
        o = bpy.context.active_object
        for d in o.data.uv_layers.active.data if o.data.uv_layers else []:
            d.uv = uv
        parts.append(o)
        return o

    wood, leaf = ROTOR_WOOD[:2], ROTOR_LEAF[:2]
    prim(bpy.ops.mesh.primitive_cylinder_add, wood, vertices=16, radius=0.045, depth=0.03, location=(x0, y0, z0 + 0.012))
    prim(bpy.ops.mesh.primitive_cylinder_add, wood, vertices=10, radius=0.011, depth=0.1, location=(x0, y0, z0 + 0.075))
    prim(bpy.ops.mesh.primitive_uv_sphere_add, wood, segments=12, ring_count=8, radius=0.02, location=(x0, y0, z0 + 0.13))
    for sgn in (1, -1):
        b = prim(bpy.ops.mesh.primitive_uv_sphere_add, leaf, segments=16, ring_count=8, radius=1.0,
                 location=(x0 + sgn * 0.15, y0, z0 + 0.125))
        b.scale = (0.14, 0.045, 0.007)
        # 叶尖往上翘 6°、绕长轴扭 10°（两片方向相反，转起来像桨不是像风车片）
        b.rotation_euler = (math.radians(10 * sgn), math.radians(-6 * sgn), 0)
    for o in parts:
        if not o.data.uv_layers:
            o.data.uv_layers.new()
    bpy.ops.object.select_all(action="DESELECT")
    for o in parts:
        o.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    for o in parts:   # 新建的 uv 层可能是空的：再指一遍
        uvp = ROTOR_LEAF[:2] if o.dimensions.x > 0.2 else ROTOR_WOOD[:2]
        for d in o.data.uv_layers.active.data:
            d.uv = uvp
        g = o.vertex_groups.new(name="rotor")
        g.add(list(range(len(o.data.vertices))), 1.0, "REPLACE")
        o.data.materials.clear()
        o.data.materials.append(obj.data.materials[0])
        for poly in o.data.polygons:
            poly.use_smooth = True
    paint_rotor_colors()
    bpy.ops.object.select_all(action="DESELECT")
    for o in parts:
        o.select_set(True)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    uvname = obj.data.uv_layers.active.name
    for o in parts:
        o.data.uv_layers.active.name = uvname
    bpy.ops.object.join()
    print("头顶螺旋桨：已加上，位置", at)
    return obj


# ---------------- 打瞌睡的鼻涕泡和头顶 Zzz（--doze-fx）
# 和螺旋桨一样画在贴图左下角没用的地方：泡泡是一块渐变（中间浅、边上淡蓝、左上角白高光），Z 是一块纯色
DOZE_BONES = ("bubble", "zzz", "z1", "z2", "z3")
BUBBLE_UV = (0.155, 0.022)
BUBBLE_R = 0.075                                   # 泡泡最大时的半径（米，模型高 1.6）
ZZZ_UV = (0.215, 0.022, (0.56, 0.68, 0.98))        # 天蓝色的 Z
# 三个 Z：相对 zzz 骨头（头的中轴）的位置和字高，一个比一个高、一个比一个大，在脸的右上方（从正面看在右边）
ZZZ_LAYOUT = (((0.30, 0.0, 0.10), 0.09), ((0.41, 0.0, 0.25), 0.12), ((0.55, 0.0, 0.44), 0.16))


def doze_points(co):
    """鼻孔：嘴（脸最往前的地方）往上 3 厘米、脸的表面上，稍微偏左一点点；zzz 的中心在头的中轴上、嘴的高度。"""
    mid = co[(np.abs(co[:, 0]) < 0.03) & (co[:, 2] > 1.25)]
    tip = mid[mid[:, 1].argmin()]
    nz = float(tip[2]) + 0.03
    band = mid[np.abs(mid[:, 2] - nz) < 0.006]
    ny = float(band[:, 1].min()) if len(band) else float(tip[1])
    nose = (0.012, ny + 0.004, nz)
    pivot = (0.0, -0.05, float(tip[2]))
    zs = [((pivot[0] + dx, pivot[1] + dy, pivot[2] + dz), h) for (dx, dy, dz), h in ZZZ_LAYOUT]
    print("打瞌睡道具：鼻孔", tuple(round(v, 3) for v in nose), "Z 的中心", tuple(round(v, 3) for v in pivot))
    return {"nose": nose, "pivot": pivot, "zs": zs}


def paint_doze_colors():
    for im in bpy.data.images:
        w, h = im.size
        if w == 0:
            continue
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        # 泡泡：u、v 各 ±1 映射到 ±0.022、±0.016
        u0, v0 = BUBBLE_UV
        x0, x1 = int((u0 - 0.024) * w), int((u0 + 0.024) * w)
        y0, y1 = int((v0 - 0.018) * h), int((v0 + 0.018) * h)
        yy, xx = np.mgrid[y0:y1, x0:x1]
        a = ((xx + 0.5) / w - u0) / 0.022
        b = ((yy + 0.5) / h - v0) / 0.016
        r = np.clip(np.sqrt(a * a + b * b), 0, 1)
        center, rim = np.array((0.84, 0.94, 1.0)), np.array((0.52, 0.74, 0.96))
        col = center + (rim - center) * (r[..., None] ** 2)
        hl = np.exp(-(((a + 0.38) ** 2 + (b - 0.42) ** 2) / 0.03))   # 左上角的高光
        col = col + (1 - col) * hl[..., None]
        px[y0:y1, x0:x1, :3] = col
        px[y0:y1, x0:x1, 3] = 1.0
        u, v, rgb = ZZZ_UV
        x0, x1 = int((u - 0.025) * w), int((u + 0.025) * w)
        y0, y1 = int((v - 0.018) * h), int((v + 0.018) * h)
        px[y0:y1, x0:x1, :3] = rgb
        px[y0:y1, x0:x1, 3] = 1.0
        im.pixels[:] = px.ravel()
        im.pack()


def add_doze_fx(obj, doze):
    """鼻涕泡（一个球，从鼻孔往前下方鼓出来）+ 三个 Z（三根方条拼的，有一点厚度，正面朝前）。
    全部合进身体同一个网格、同一张贴图；泡泡只跟 bubble 骨头，每个 Z 只跟自己的骨头。"""
    made = []   # (物体, 骨头名, uv 函数)
    n = doze["nose"]
    R = BUBBLE_R
    c = (n[0], n[1] - R * 0.85, n[2] - R * 0.35)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=R, location=c)
    o = bpy.context.active_object
    u0, v0 = BUBBLE_UV
    made.append((o, "bubble", lambda p, c=c: (u0 + (p[0] - c[0]) / R * 0.022, v0 + (p[2] - c[2]) / R * 0.016)))
    for i, (zc, hgt) in enumerate(doze["zs"], 1):
        w, t, d = hgt * 0.8, hgt * 0.18, 0.022
        bars = []
        for dz in (hgt / 2 - t / 2, -hgt / 2 + t / 2):   # 上下两横
            bpy.ops.mesh.primitive_cube_add(size=1, location=(zc[0], zc[1], zc[2] + dz))
            bars.append(bpy.context.active_object)
            bars[-1].scale = (w, d, t)
        # 斜杠：从右上到左下（正面看，Blender 正视图 X 朝右）
        dx, dz = w - t, hgt - 2 * t
        bpy.ops.mesh.primitive_cube_add(size=1, location=zc)
        bars.append(bpy.context.active_object)
        bars[-1].scale = (math.hypot(dx, dz) + t * 0.6, d, t)
        bars[-1].rotation_euler = (0, -math.atan2(dz, dx), 0)
        bpy.ops.object.select_all(action="DESELECT")
        for b in bars:
            b.select_set(True)
        bpy.context.view_layer.objects.active = bars[0]
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
        bpy.ops.object.join()
        zu = ZZZ_UV[:2]
        made.append((bpy.context.active_object, f"z{i}", lambda p, zu=zu: zu))
    for o, bone, uvf in made:
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
        if not o.data.uv_layers:
            o.data.uv_layers.new()
        mw = o.matrix_world
        uvl = o.data.uv_layers.active.data
        for poly in o.data.polygons:
            poly.use_smooth = bone == "bubble"
            for li in poly.loop_indices:
                uvl[li].uv = uvf(mw @ o.data.vertices[o.data.loops[li].vertex_index].co)
        g = o.vertex_groups.new(name=bone)
        g.add(list(range(len(o.data.vertices))), 1.0, "REPLACE")
        o.data.materials.clear()
        o.data.materials.append(obj.data.materials[0])
    paint_doze_colors()
    bpy.ops.object.select_all(action="DESELECT")
    for o, _, _ in made:
        o.select_set(True)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    uvname = obj.data.uv_layers.active.name
    for o, _, _ in made:
        o.data.uv_layers.active.name = uvname
    bpy.ops.object.join()
    print("打瞌睡道具：鼻涕泡、三个 Z 已加上")
    return obj


# ---------------- 把明暗烘进贴图（--bake-shading）
def bake_shading(obj, strength):
    """Cycles 烘两张图：环境光遮蔽（AO）、物体空间法线。明暗 = AO × (0.55 + 0.45 × 朝上程度)，
    贴图乘 1 - strength × (1 - 明暗)。烘 1024 再放大到原贴图大小（明暗是低频的，够用）。"""
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 48
    mat = obj.data.materials[0]
    nt = mat.node_tree
    src = next((n.image for n in nt.nodes if n.type == "TEX_IMAGE" and n.image), None)
    if src is None:
        print("烘明暗：材质里没找到贴图，跳过")
        return
    W, H = src.size
    R = 1024
    res = {}
    for kind in ("AO", "NORMAL"):
        img = bpy.data.images.new("bake_" + kind, R, R, alpha=False, float_buffer=True)
        node = nt.nodes.new("ShaderNodeTexImage")
        node.image = img
        nt.nodes.active = node
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        if kind == "NORMAL":
            bpy.ops.object.bake(type="NORMAL", normal_space="OBJECT", margin=8)
        else:
            sc.world = sc.world or bpy.data.worlds.new("W")
            bpy.ops.object.bake(type="AO", margin=8)
        res[kind] = np.array(img.pixels[:], dtype=np.float32).reshape(R, R, 4)
        nt.nodes.remove(node)
    ao = res["AO"][..., 0]
    up = res["NORMAL"][..., 2]          # 物体空间法线 z（0～1 存的是 -1～1）
    up = np.clip(up * 2 - 1, -1, 1)
    shade = ao * (0.55 + 0.45 * (up * 0.5 + 0.5))
    shade = shade / max(1e-3, float(np.percentile(shade, 95)))   # 最亮的地方 ≈ 原色
    shade = np.clip(shade, 0, 1)
    # 放大到原贴图大小（双线性）
    ys = np.linspace(0, R - 1, H)
    xs = np.linspace(0, R - 1, W)
    y0 = np.floor(ys).astype(int); y1 = np.minimum(y0 + 1, R - 1); fy = (ys - y0)[:, None]
    x0 = np.floor(xs).astype(int); x1 = np.minimum(x0 + 1, R - 1); fx = (xs - x0)[None, :]
    big = (shade[y0][:, x0] * (1 - fx) + shade[y0][:, x1] * fx) * (1 - fy) + \
          (shade[y1][:, x0] * (1 - fx) + shade[y1][:, x1] * fx) * fy
    px = np.array(src.pixels[:], dtype=np.float32).reshape(H, W, 4)
    k = 1 - strength * (1 - big)
    px[..., :3] *= k[..., None]
    src.pixels[:] = px.ravel()
    src.pack()
    print(f"烘明暗：强度 {strength}，平均变暗 {float((1 - k).mean()):.3f}，最暗 {float(k.min()):.2f}")


def rig_girl(obj):
    parts = loose_parts(obj)
    co = np.array([v.co[:] for v in obj.data.vertices])
    kinds = [classify(co, p) for p in parts]
    groups = {}
    for k, p in zip(kinds, parts):
        groups.setdefault(k, []).extend(p)
    print("部件分类：", {k: len(v) for k, v in sorted(groups.items())})
    # v4.0 B2：GLB 里鼻子那块有 885 个顶点伸到脸前 0.46 米（Blender 工程里没有，导出时坏的），进游戏是一根长刺。
    # 头上的东西离头的中轴不会超过 0.2 米，超过就提醒（只提醒，不改模型）
    hd = [i for k in ("head",) for i in groups.get(k, [])]
    if hd:
        p = co[hd]
        far = p[:, 1] < np.median(p[:, 1]) - 0.2   # 往脸前伸（后脑勺有马尾根、发饰，不查）
        if far.any():
            q = p[far]
            print(f"注意：头上有 {int(far.sum())} 个顶点伸到脸前太远（前后 y {q[:, 1].min():.3f}～{q[:, 1].max():.3f}，"
                  f"高 z {q[:, 2].min():.3f}～{q[:, 2].max():.3f}），进游戏会是一根刺，退回模型")
    groups["hips"] = add_hips(obj, co, kinds, parts)
    co = np.array([v.co[:] for v in obj.data.vertices])
    lp = loose_parts(obj)
    eyes, balls = eye_parts(obj, lp)
    print("眼睛：", {k: len(v) for k, v in eyes.items()} or "没找到（EYE_UV 不对？），不加眨眼骨头")
    find_bangs(co, lp)
    find_hair_locks(co, [np.array(p) for p in parts], kinds)
    find_mouth(obj)
    rig = build_armature({k: eye_pivot(co, balls[k]) for k in eyes})
    skin(obj, rig, co, groups)
    torso_parts = [pt for k, pt in zip(kinds, parts) if k == "torso"]
    if "sash_follows_skirt" in TWEAKS:
        bones = {b.name: (np.array(b.head_local), np.array(b.tail_local)) for b in rig.data.bones}
        vg = {g.name: g for g in obj.vertex_groups}
        sash = [pt for pt in torso_parts if co[pt].mean(0)[1] > 0.07 and co[pt].mean(0)[2] < SKIRT_TOP + 0.03]
        for pt in sash:
            for g in obj.vertex_groups:
                g.remove(pt)
            _skin_skirt(co[pt], np.array(pt), bones, vg)
        print("腰后垂带跟裙摆：", len(sash), "片")
    if "rigid_small" in TWEAKS:
        sash_ids = {pt[0] for pt in sash} if "sash_follows_skirt" in TWEAKS else set()
        small = [pt for pt in torso_parts if len(pt) <= 200 and pt[0] not in sash_ids]
        for pt in small:
            rigid_part(obj, pt)
        print("小饰件整块跟随：", len(small), "片")
    skin_bangs(obj)
    skin_hair_locks(obj, rig)
    skin_neck_top(obj, co, groups.get("torso", []))
    skin_mouth(obj)
    for side, ids in eyes.items():   # 眼珠只跟自己的骨头（头转它跟着转）
        for g in obj.vertex_groups:
            g.remove(ids)
        obj.vertex_groups["eye." + side].add(ids, 1.0, "REPLACE")
    for side, (ids, _, _) in IRIS.items():   # 虹膜只跟虹膜骨头（它挂在 eye 上，眨眼一起压扁）
        ids = ids.tolist()
        for g in obj.vertex_groups:
            g.remove(ids)
        obj.vertex_groups["iris." + side].add(ids, 1.0, "REPLACE")
    obj.parent = rig
    mod = obj.modifiers.new("Armature", "ARMATURE")
    mod.object = rig
    solve_stand_palm(rig)
    return rig


def _pixels(im, size=None):
    """贴图像素（左下角原点、RGBA 浮点），size 不同时先缩放一份副本"""
    if size and tuple(im.size) != tuple(size):
        im = im.copy()
        im.scale(*size)
    return np.array(im.pixels[:], dtype=np.float32).reshape(im.size[1], im.size[0], 4)


def _save_png(path, px, srgb):
    h, w = px.shape[:2]
    im = bpy.data.images.new(os.path.basename(path), w, h, alpha=True)
    if not srgb:
        im.colorspace_settings.name = "Non-Color"
    im.pixels[:] = px.ravel()
    im.filepath_raw = path
    im.file_format = "PNG"
    im.save()
    bpy.data.images.remove(im)


def export_lit_maps():
    """受光材质版：按材质写出虚幻要用的贴图和 <名字>_lit.json（打包时 import_buddy_ue.py --lit-dir 读）。
    几个材质共用一套贴图就只写一套。法线从 glTF（OpenGL，绿色朝上）翻成虚幻的 DirectX（绿色朝下）；
    ARM：R = AO（没有就 1）、G = 粗糙度、B = 金属度（glTF 的 metallicRoughness 是 G 粗糙度、B 金属度）。
    glb 里没有任何法线、粗糙度贴图（老模型）就不写"""
    import json
    maps = material_maps()
    if not any(d["normal"] or d["rough"] or d["metal"] for d in maps.values()):
        return None
    written, slots = {}, {}   # 同一张图只写一次：底色、法线按贴图名，ARM 按（AO、粗糙度、金属度）的来源

    def once(key, suffix, make):
        if key not in written:
            fn = f"{NAME}_lit{len(written)}_{suffix}.png"
            _save_png(os.path.join(OUT, fn), *make())
            written[key] = fn
        return written[key]
    for mname, d in maps.items():
        base = d["base"]
        size = tuple(base.size) if base else (1024, 1024)
        files = {}
        if base:
            files["bc"] = once(("bc", base.name), "BC", lambda: (_pixels(base), True))
        if d["normal"]:
            def make_n(im=d["normal"]):
                n = _pixels(im, size)
                n[..., 1] = 1.0 - n[..., 1]
                return n, False
            files["n"] = once(("n", d["normal"].name), "N", make_n)

        def make_arm(d=d):
            arm = np.ones((size[1], size[0], 4), dtype=np.float32)
            if d["occlusion"]:
                arm[..., 0] = _pixels(d["occlusion"], size)[..., 0]
            arm[..., 1] = _pixels(d["rough"], size)[..., 1] if d["rough"] else d["rough_val"]
            arm[..., 2] = _pixels(d["metal"], size)[..., 2] if d["metal"] else d["metal_val"]
            return arm, False
        akey = ("arm", d["occlusion"].name if d["occlusion"] else None,
                d["rough"].name if d["rough"] else round(d["rough_val"], 3),
                d["metal"].name if d["metal"] else round(d["metal_val"], 3))
        files["arm"] = once(akey, "ARM", make_arm)
        slots[mname] = files
    path = os.path.join(OUT, f"{NAME}_lit.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"name": NAME, "slots": slots}, f, ensure_ascii=False, indent=1)
    print(f"受光材质贴图：{len(written)} 张，材质 {', '.join(slots)} → {path}")
    return path


def unlink_extra_maps():
    """FBX 里只留底色图：法线、粗糙度这些已经单独写出去了，留在 FBX 里打包时会被当成底色图（取第一张贴图）"""
    for m in bpy.data.materials:
        if not (m.use_nodes and m.node_tree):
            continue
        bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        for i in ("Normal", "Roughness", "Metallic"):
            for link in list(bsdf.inputs[i].links):
                m.node_tree.links.remove(link)


def _head_axes(rig):
    """头现在（摆着姿势）的朝前、朝上、左右轴（世界）"""
    bpy.context.view_layer.update()
    rot = rig.pose.bones[N("head")].matrix.to_3x3()
    f = (rot @ HEAD_FWD_LOCAL).normalized()
    u = (rot @ HEAD_UP_LOCAL).normalized()
    x = (rot @ HEAD_X_LOCAL).normalized()
    return f, u, x


IRIS_LOOKS = (("正前", 0, 0), ("往左", 1, 0), ("往右", -1, 0), ("往上", 0, 1), ("往下", 0, -1))
IRIS_LIMIT = {}   # 每个方向最多转几度（check_iris 按“不穿出”量出来的，写进姿势表）：left right up down


def iris_limit(yaw_k, pitch_k):
    if yaw_k:
        return IRIS_LIMIT.get("left" if yaw_k > 0 else "right", EYE_LAYERS["yaw"])
    return IRIS_LIMIT.get("up" if pitch_k > 0 else "down", EYE_LAYERS["pitch"])


def look_iris(rig, yaw_k, pitch_k, deg=None):
    """把两只虹膜转到 左右 yaw_k / 上下 pitch_k（±1）方向、deg 度（默认这个方向的上限）；0, 0 = 回正。
    左 = 她自己的左边，上 = 往上看"""
    f, u, x = _head_axes(rig)
    for side in IRIS:
        pb = rig.pose.bones["iris." + side]
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    if not yaw_k and not pitch_k:
        return
    d = deg if deg is not None else iris_limit(yaw_k, pitch_k)
    for side in IRIS:
        if yaw_k:
            rotate_bone(rig, "iris." + side, u, d * yaw_k)
        if pitch_k:
            rotate_bone(rig, "iris." + side, x, -d * pitch_k)


def check_iris(obj, rig):
    """先确认正面、左右、上下视线都没有穿出眼眶。从脸正前方对每个虹膜顶点打一条线：
    最先打到虹膜、虹膜后面紧挨着的不是眼白而是皮肤 = 虹膜跑到眼白外面、盖在脸上了（穿出）。
    最先打到的是眼白 = 虹膜被眼白挡住（陷进去了）。被眼皮、睫毛、头发挡住的不算"""
    if not IRIS:
        return
    from mathutils.bvhtree import BVHTree
    me0 = obj.data
    iris_v = set(int(i) for ids, _, _ in IRIS.values() for i in ids)
    white_v = set(int(i) for side in IRIS for i in EYE_WHITES.get(side, []))
    lab = []
    for p in me0.polygons:
        vs = set(p.vertices)
        lab.append(1 if vs <= iris_v else (2 if vs <= white_v else 0))
    dg = bpy.context.evaluated_depsgraph_get()

    def measure(yk, pk, deg):
        look_iris(rig, yk, pk, deg)
        dg.update()
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        mw = obj.matrix_world
        verts = [mw @ v.co for v in me.vertices]
        tree = BVHTree.FromPolygons(verts, [tuple(p.vertices) for p in me.polygons])
        f, _, _ = _head_axes(rig)
        poke = hidden = seen = 0
        for side, (ids, _, _) in IRIS.items():
            for vi in ids.tolist():
                v = verts[vi]
                o = v + f * 0.2
                loc, _, fi, _ = tree.ray_cast(o, -f, 0.5)
                if fi is None:
                    continue
                if lab[fi] == 2:
                    hidden += 1
                    continue
                if lab[fi] != 1:
                    continue   # 被眼皮、睫毛、头发挡住
                seen += 1
                nxt = None
                q = loc
                for _ in range(6):   # 往里找虹膜后面第一个不是虹膜的面
                    loc2, _, fi2, _ = tree.ray_cast(q - f * 1e-5, -f, 0.05)
                    if fi2 is None:
                        break
                    if lab[fi2] != 1:
                        nxt = lab[fi2]
                        break
                    q = loc2
                if nxt != 2:
                    poke += 1
        ev.to_mesh_clear()
        return seen, poke, hidden

    IRIS_LIMIT.clear()
    for nm, yk, pk in IRIS_LOOKS:
        if not yk and not pk:
            seen, poke, hidden = measure(0, 0, 0)
            print(f"虹膜{nm}：看得到的虹膜顶点 {seen}，穿出眼白（盖在脸上）{poke}，陷进眼白 {hidden}")
            continue
        key = ("left" if yk > 0 else "right") if yk else ("up" if pk > 0 else "down")
        want = EYE_LAYERS["yaw"] if yk else EYE_LAYERS["pitch"]
        deg = want
        while True:   # 穿出就每次收 1°，最少留 2°
            seen, poke, hidden = measure(yk, pk, deg)
            if poke == 0 or deg <= 2:
                break
            deg -= 1
        IRIS_LIMIT[key] = deg
        print(f"虹膜{nm} {deg:g}°：看得到的虹膜顶点 {seen}，穿出眼白（盖在脸上）{poke}，陷进眼白 {hidden}"
              + (f"（{want:g}° 会穿出，收到 {deg:g}°）" if deg < want else "")
              + ("  ← 注意" if poke else ""))
    look_iris(rig, 0, 0)


def eye_sheet(cam, rig, path):
    """虹膜五个方向（正前、左、右、上、下）的脸部特写，一行排开（--preview 时出）"""
    if not IRIS:
        return
    sc = bpy.context.scene
    old = (cam.data.ortho_scale, sc.render.resolution_x, sc.render.resolution_y, tuple(cam.location), tuple(cam.rotation_euler))
    sc.render.resolution_x, sc.render.resolution_y = SIZE, SIZE * 2 // 3
    cam.data.ortho_scale = 0.2
    tiles = []
    for i, (nm, yk, pk) in enumerate(IRIS_LOOKS):
        look_iris(rig, yk, pk)
        f, u, _ = _head_axes(rig)
        ctr = sum((rig.pose.bones["iris." + s_].tail for s_ in IRIS), Vector()) / len(IRIS)
        cam.location = ctr + f * 1.0 + u * 0.005
        cam.rotation_euler = f.to_track_quat("Z", "Y").to_euler()   # 相机的 -Z 朝向脸（相机 +Z 和 f 同向）
        sc.render.filepath = f"{path}_{i}.png"
        bpy.ops.render.render(write_still=True)
        t = Image.open(f"{path}_{i}.png").convert("RGB")
        ImageDraw.Draw(t).text((6, 6), ("front", "her left", "her right", "up", "down")[i], fill=(255, 0, 0))   # 默认字体没有中文
        tiles.append(t)
        os.remove(f"{path}_{i}.png")
    look_iris(rig, 0, 0)
    w, h = tiles[0].size
    sheet = Image.new("RGB", (w * len(tiles), h), "white")
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * w, 0))
    sheet.save(path + ".png")
    cam.data.ortho_scale, sc.render.resolution_x, sc.render.resolution_y = old[:3]
    cam.location, cam.rotation_euler = old[3], old[4]


def finish(obj, rig):
    if export_lit_maps():
        unlink_extra_maps()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "rigged.blend"))
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    rig.select_set(True)
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, NAME + "_rigged.glb"), use_selection=True,
                              export_animations=False)
    names, rec = record_actions(rig)
    if REST == "fly":
        make_fly_rest(obj, rig)
    mouth_open_quats(rig)
    check_iris(obj, rig)
    made = bake_actions(rig, names, rec)
    export_pose_lib(rig, rec, os.path.join(OUT, "pose_" + NAME.lower() + ".lua"))
    for tr in rig.animation_data.nla_tracks:
        tr.mute = False
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    rig.select_set(True)
    turn_around(obj, rig)
    fbx = os.path.join(OUT, NAME + ".fbx")
    bpy.ops.export_scene.fbx(
        filepath=fbx, use_selection=True, object_types={"ARMATURE", "MESH"},
        apply_unit_scale=True, apply_scale_options="FBX_SCALE_UNITS", add_leaf_bones=False,
        global_scale=HEIGHT_CM / 100.0 / MODEL_H,
        bake_anim=True, bake_anim_use_all_actions=True, bake_anim_use_nla_strips=False,
        bake_anim_force_startend_keying=True, bake_anim_simplify_factor=0.0,
        path_mode="COPY", embed_textures=True, mesh_smooth_type="FACE",
    )
    turn_around(obj, rig, back=True)   # 转回来，预览图的相机按面朝 -Y 摆
    for tr in rig.animation_data.nla_tracks:
        tr.mute = True
    print("动作：", ", ".join(f"{n}({f}帧)" for n, f in made))
    print("导出：", fbx)
    if PREVIEW:
        cam = setup_render()
        action_sheet(cam, rig, os.path.join(OUT, "preview_actions.png"))
        pose_sheet(cam, rig, os.path.join(OUT, "preview_poses.png"))
        rig.animation_data.action = None
        apply_pose(rig, [])
        eye_sheet(cam, rig, os.path.join(OUT, "preview_eyes"))
        views = [0, 90, 180, 35]
        if REST == "fly":   # 静止姿势就是飞行姿势
            shoot(cam, os.path.join(OUT, "preview_fly"), [0, 90, 180, -55])
        else:
            shoot(cam, os.path.join(OUT, "preview_rest"), views)
            fly_pose(rig)
            shoot(cam, os.path.join(OUT, "preview_fly"), [0, 90, 180, -55])
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "rigged_flypose.blend"))
    print("完成：", OUT)


main()
