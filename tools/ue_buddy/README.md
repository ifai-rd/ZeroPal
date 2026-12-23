# 虚幻打包模型（真骨骼，动作由 mod 转骨头）

方案：模型在虚幻编辑器里做成骨骼模型 + 材质，打成 pak 放进游戏，动作由 Lua 每帧转骨头。
下面的“三步”用 `rig_buddy.py`，适合拆好块的小动物；人形和一整块的模型用 `rig_humanoid.py`，命令见 `assets/models/` 里每个模型的 README。

需要：游戏电脑装 **虚幻 5.7**（只装 Windows 平台，约 40GB，要登录 Epic）和 Blender。

## 三步

```
# 1. Blender：自动加骨骼、做 14 段动作，导出 fbx（模型要先拆块并命名：Head、Arm.L、Arm.R、Tail……）
blender -b -P tools\ue_buddy\rig_buddy.py -- C:\ZeroPal\buddies\小动物模型.glb C:\ZeroPal\buddies\mybuddy.fbx --height 42 --preview C:\ZeroPal\buddies\mybuddy_preview
#    静止姿势不对时先改成飞行姿势（放下手、压回被拎起的裙角、尾巴转到身后），在上面这行末尾加：
#    --turn arm.L:Y:85 --turn arm.R:Y:-28 --turn tail:Z:62 --turn tail:X:-10 --unlift -x,0.125,0.4

# 2. 虚幻：导入、建材质、烹饪、打包
powershell -File tools\ue_buddy\build_buddy_pak.ps1 -UnrealRoot "C:\Program Files\Epic Games\UE_5.7" -Fbx C:\ZeroPal\buddies\mybuddy.fbx -Name MyBuddy -WithMaterial

# 3. 产物 C:\ZeroPal\ue\out\~mods\zzz_ZeroPal_MyBuddy_P.{pak,utoc,ucas} 复制到
#    <游戏>\ProjectPBZ\Content\Paks\~mods\（没有就新建），把脚本最后打印的 BuddyAsset 填进 config.lua：
#    BuddyAsset = "/Game/ZeroPal/MyBuddy/SK_MyBuddy.SK_MyBuddy",
#    （脚本还会打印 BuddyAnims，不用填：动作资源在游戏里一放就崩，保持 BuddyAnimMode = "bones"）
```

进游戏后日志里有一行“虚幻模型 …：动作 …”。加载不了会写原因，并自动退回导入的模型。
朝向不对就调 config 的 `BuddyYaw`（90 / -90 / 180），脚陷进地里或悬空就调 `BuddyFootOffset`。

## 材质（实机调通）

游戏不认我们自己烹的着色器，所以模型的材质用 Mod 圈通用的“替身母材质”：

- 加 `-WithMaterial` 打包时，脚本在虚幻工程里按游戏女匪身体材质的路径建一个空壳（工程 Plugins 下要有一个空内容插件
  `AkashaEffects`，`"CanContainContent": true`），以它为父建 `MI_<名字>`，把模型贴图写进去。空壳不进包，
  游戏加载时 `MI_<名字>` 接到游戏真正的角色材质上，用游戏现成的着色器，所以有光照、有影子。
- 游戏角色材质的贴图参数挂在 **材质图层 0** 上（只写全局参数游戏不读），底色取样器是 **虚拟贴图**
  （给普通贴图模型会整个看不见）。脚本默认都处理好了。
- 可调：`-ExtraArgs "--mix=0.6,1,0"`（混合图颜色，默认 0.6,1,0）、`--vec="Albedo_Controls=0.7,1.1,1.5,0"`（游戏材质的调色：饱和度、亮度、对比度；这是默认值，名字里的空格写成下划线，`--vec=none` 关掉）、`--dummy-parent=… --dummy-base=…`（换别的游戏材质当父）。
- 游戏里 `BuddyMaterial` 默认 `auto`：包里有 `MI_<名字>` 就用它。

## 受光材质版：按部位分材质槽

模型按 `Skin` / `Hair` / `Cloth` / `Metal` 分材质、带法线和粗糙度金属度贴图时（要求见 `docs/建模指南.md` 第 2.2 节）：

```
# 1. 绑骨：glb 里有法线、粗糙度贴图就会额外写出 <Name>_lit.json 和 <Name>_lit0_BC/_N/_ARM.png
python tools/ue_buddy/rig_humanoid.py -- assets/models/velissea/velissea.glb C:\ZeroPal\ue\velissea --tex-vivid 0 --warm-whites 0.5
# 2. 打包：--lit-dir 指向上一步的输出文件夹
build_buddy_pak.ps1 ... -Name Velissea -WithMaterial -ExtraArgs "--lit-dir=C:/ZeroPal/ue/velissea"
```

- 每个槽一个材质实例 `MI_<Name>_<槽名>`：`Skin`（脸和脖子）接主角皮肤材质（`MI_Hero_Hun_Young_Skin`），其余（包括手臂、手、腿露出的皮肤 `SkinBody`）接女匪身体材质。主角皮肤材质对某些 UV 区域有隐藏取样，v3 的手臂落进去就发青，所以身体皮肤不要放进 `Skin`；`--slot-parent-<槽名>=<游戏材质完整路径>` 换。
- 只写图层 0 的 `Albedo`、`Normal`、`Mix`（ARM），皮肤再加纯色 `SCMT_Map`（默认 1,0,0，`--scmt=r,g,b` 改；1,1,1 脸灰白没血色）、平的 `SkinNormal_MICRO` 和 `SkinMicroNormalIntensity=0`；雨水湿润四项设 0。贴图全是虚拟贴图。
- 颜色：`--slot-albedo=1,0.9,1`（Albedo Controls：饱和度、亮度、对比度，全部槽）或 `--slot-albedo-Skin=…`（单个槽）。皮肤默认 1.3,0.85,1，`SkinBody` 默认 1.15,0.9,0.95，其余 1,1,1。游戏里也能实时试：`BuddyMatVectors = "Albedo_Controls@Skin=1.3,0.85,1,0"`。
- 游戏里 `HumanMaterial = "keep"` 用这些材质实例；不受光回退照旧（分档包用 `--base-image <名字>_unlit.png` 另外打）。

## 动作

`rig_buddy.py` 会做下面这些动作，用来在 Blender 里看效果；游戏里不播放它们。

| 名字 | 是什么 |
|---|---|
| idle | 在地上站着 |
| walk | 在地上走 |
| hover / fly / flyfast | 悬停、跟着飞、快飞 |
| talk | 说话 |
| stretch look spin hop wag wave scratch doze | 平静时隔一阵随机放一个（伸懒腰、东张西望、转圈、蹦、甩尾、挥手、挠头、打瞌睡） |

没有的动作会退回待机。动作的样子在 `rig_buddy.py` 里按部位写的，想改哪个就改对应的函数，`--preview` 出截图先看。

## 原理

- 工程必须叫 `ProjectPBZ`，资源路径 `/Game/ZeroPal/...` 才和游戏对上；只打包我们自己的资源，不碰游戏原有文件。
- 游戏用 IoStore（.utoc/.ucas），容器名以 `_P` 结尾放进 `~mods` 才会被优先加载，旁边要有一个同名的小 .pak。
- 参考了社区给这个游戏做换装 mod 的公开做法。自带的三个精细模型都是这样打包的，已在游戏里跑通。

## 容易踩的坑

- 工程必须叫 `ProjectPBZ`，资源放在 `/Game/ZeroPal/...`；产物是 `~mods` 里以 `_P` 结尾的 `.pak/.utoc/.ucas` 三件套。
- UE4SS 的 `LoadAsset` 读不到 `~mods` 里的新资源，要用软引用加 `LoadAsset_Blocking`。
- 从 Blender 导出时单位要对：小动物模型第一次只有 0.4 厘米高，导入时放大了 100 倍。
- 动作资源一放就崩：改用 Lua 每帧转骨头（`BuddyAnimMode = "bones"`），不要设成 `anim`。
- 材质：用“替身母材质”，以游戏女匪身体材质为父建 `MI_<名字>`。贴图参数写到材质图层 0，底色用虚拟贴图，贴图不要关 mip。调色用 `Albedo_Controls=0.7,1.1,1.5,0`。
- 打包脚本 `.ps1` 要存成带 BOM 的 UTF-8，路径用正斜杠，5.7.4 用老的 FBX 导入器；改了材质槽要真正存盘。
- 姿势不对（比如一直拎着裙子），用 `rig_buddy.py` 的 `--turn` 和 `--unlift` 改定型姿势。
