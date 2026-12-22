# 薇莉瑟 Velissea

金色双马尾、红蝴蝶结、白衬衫配深色裙子和酒红长靴。三个里最细的一个：5 个材质槽，受游戏灯光影响，说话会张嘴。

![预览](preview/front.jpg)

| 文件 | 内容 |
|---|---|
| [velissea.glb](velissea.glb) | 模型，64,460 个三角形，一套 UV，5 个材质，无骨骼 |
| [source/velissea.blend](source/velissea.blend) | Blender 工程，按部件保留了顶点组 |
| `velissea_basecolor.png` | 颜色图（sRGB） |
| `velissea_normal.png` | 法线图（OpenGL，绿色朝上） |
| `velissea_orm.png` | R = AO，G = 粗糙度，B = 金属度 |
| `velissea_unlit.png` | 不受光材质用的颜色图，画了明暗 |
| `velissea_opaque.png` | 不透明的备用颜色图 |
| [concept/](concept) | 全身和五官设定图 |

身高 1.600 米，脚底 z = 0，脸朝 −Y，头朝 +Z。

## 材质

| 材质 | 三角形 | 包括 |
|---|---:|---|
| Skin | 21,704 | 脸、脖子、耳朵、眼片、嘴 |
| SkinBody | 4,528 | 手臂、手、大腿 |
| Hair | 17,664 | 头发、刘海、双马尾、发结 |
| Cloth | 14,684 | 衬衫、裙子、长袜、靴子 |
| Metal | 5,880 | 皇冠、宝石、金边、搭扣 |

游戏里用包里自带的受光材质（`config.lua` 的 `BuddyLooks.Velissea`，`HumanMaterial = "keep"`）。

## 关节位置（米，左正右负）

| 关节 | X | Y | Z |
|---|---:|---:|---:|
| 肩 | ±0.124 | 0.013 | 1.194 |
| 肘 | ±0.190 | 0.019 | 0.996 |
| 腕 | ±0.273 | 0.009 | 0.819 |
| 髋 | ±0.069 | −0.024 | 0.856 |
| 膝 | ±0.062 | −0.012 | 0.452 |
| 踝 | ±0.053 | −0.005 | 0.109 |
| 颈根 | 0 | −0.008 | 1.242 |

## 绑骨用到的细节

- **双马尾**：每边 4 个主体束加细发片，绑骨脚本分成两组，各挂一根短骨头。
- **刘海和鬓发**：9 片，各有一根短骨头。发梢坐标写在 `rig_humanoid.py` 里。
- **眨眼**：左右眼片各 375 个顶点，单独成块。沿骨头方向压到 0.001 才完全闭合。
- **张嘴**：脸里藏着一片口腔，125 个顶点，UV 范围 u 0.418～0.559、v 0.019～0.060（左下角为原点）。闭嘴时在脸里面，张开时由 `mouth_up`、`mouth_lo` 两根骨头推出来。

重新绑骨、看预览图：

```
blender -b -P tools/ue_buddy/rig_humanoid.py -- assets/models/velissea/velissea.glb out/velissea --tex-vivid 0 --warm-whites 0 --preview
```

打包参数（绑骨之后，见 [tools/ue_buddy/README.md](../../../tools/ue_buddy/README.md)）：

```
powershell -File tools\ue_buddy\build_buddy_pak.ps1 -UnrealRoot "C:\Program Files\Epic Games\UE_5.7" -Fbx out\velissea\velissea.fbx -Name Velissea -WithMaterial -ExtraArgs "--lit-dir=out/velissea --scmt=0.5,0,0"
```

`--lit-dir` 要写完整路径，不能有空格。
