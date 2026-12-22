# Yolumo

圆滚滚的黄色双足小动物。大肚子、短腿、脚尖外撇，动作慢半拍。

![预览](preview/front.jpg)

| 文件 | 内容 | 三角形 |
|---|---|---:|
| [yolumo.glb](yolumo.glb) | 主模型，头、身体、四肢连成一体，眼片单独。打包用这个 | 28,634 |
| [source/parts.glb](source/parts.glb) | 拆件版：头、身体、左右手臂、左右腿共六件。给 `rig_buddy.py` 用 | 26,742 |
| [source/build.py](source/build.py) | 从设定图轮廓生成模型的脚本 | |
| [concept/reference.jpeg](concept/reference.jpeg) | 三视图设定图 | |

身高 1.600 米，脚底 z = 0，脸朝 −Y，头朝 +Z。一张 2048 基色贴图，没有骨骼。

## 关节位置（米，左正右负）

| 关节 | X | Y | Z |
|---|---:|---:|---:|
| 颈 | 0 | 0.015 | 1.293 |
| 肩 | ±0.256 | 0.028 | 1.159 |
| 肘 | ±0.452 | 0.056 | 0.904 |
| 腕 | ±0.501 | 0.009 | 0.670 |
| 髋 | ±0.205 | 0.007 | 0.526 |
| 膝 | ±0.195 | 0.024 | 0.300 |
| 踝 | ±0.197 | 0.057 | 0.120 |

## 眨眼

左右眼片各 573 个顶点。脸上已画好闭眼线，眼片压到 0.02 时看着才像闭上。UV 范围（左下角为原点）：

| 眼片 | u 左 | u 右 | v 下 | v 上 |
|---|---:|---:|---:|---:|
| 左眼（+X） | 0.190 | 0.274 | 0.051 | 0.179 |
| 右眼（−X） | 0.286 | 0.370 | 0.051 | 0.179 |

头顶的小螺旋桨、打瞌睡时的鼻涕泡和 Zzz 由绑骨脚本加上（`--rotor`、`--doze-fx`），所以上面的预览图里没有。

重新绑骨、看预览图：

```
blender -b -P tools/ue_buddy/rig_humanoid.py -- assets/models/yolumo/yolumo.glb out/yolumo --profile creature --rotor --bake-shading 0.35 --doze-fx --preview
```

打包参数（绑骨之后，见 [tools/ue_buddy/README.md](../../../tools/ue_buddy/README.md)）：

```
powershell -File tools\ue_buddy\build_buddy_pak.ps1 -UnrealRoot "C:\Program Files\Epic Games\UE_5.7" -Fbx out\yolumo\yolumo.fbx -Name Yolumo -WithMaterial
```
