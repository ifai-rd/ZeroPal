# 奥瑞莉 Aurelia

默认角色。金色双马尾、小王冠、白裙子。

| 项目 | 数值 |
|---|---|
| 模型 | [Aurelia.glb](Aurelia.glb)，10,369 个三角形，一张 2048 基色贴图 |
| 身高 | 1.600 米，脚底 z = 0，脸朝 −Y，头朝 +Z |
| 骨骼 | 文件里没有。`tools/ue_buddy/rig_humanoid.py` 会自动加 |
| 材质 | 游戏里用不受光材质（`HumanMaterial = "unlit"`） |

重新绑骨、看预览图：

```
blender -b -P tools/ue_buddy/rig_humanoid.py -- assets/models/aurelia/Aurelia.glb out/aurelia --preview
```

`rig_humanoid.py` 的关节表就是照她的身材量的，做身材接近的人形角色可以直接沿用。

打包参数（绑骨之后，见 [tools/ue_buddy/README.md](../../../tools/ue_buddy/README.md)）：

```
powershell -File tools\ue_buddy\build_buddy_pak.ps1 -UnrealRoot "C:\Program Files\Epic Games\UE_5.7" -Fbx out\aurelia\Aurelia.fbx -Name Aurelia -WithMaterial -ExtraArgs "--vec=Albedo_Controls=1.45,0.95,1.35,0 --mix=0.6,1,0"
```
