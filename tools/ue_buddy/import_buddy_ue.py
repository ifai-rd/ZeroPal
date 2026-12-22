"""在虚幻编辑器（命令行）里运行：把 rig_buddy.py 导出的 .fbx 导入成骨骼模型 + 动作，建受光照材质，保存。

UnrealEditor-Cmd.exe ProjectPBZ.uproject -run=pythonscript -script="import_buddy_ue.py <fbx> <Name>"

产出（都在 /Game/ZeroPal/<Name>/）：
  SK_<Name>（骨骼模型）、SK_<Name>_Skeleton、A_idle / A_walk / A_fly …（每段动作一个）、M_<Name>（材质）
最后打印 config.lua 要填的 BuddyAsset / BuddyAnims 两行。
材质：底色贴图 × Tint（颜色倍数，默认 1）→ 底色；Roughness 0.75、Specular 0.3（哑光，不发白）。
这几个是材质参数，游戏里可以再调。
"""
import sys

import unreal

fbx, name = sys.argv[1].replace("\\", "/"), sys.argv[2]
# 默认不在包里放自己的材质和贴图：实机，带自建材质的包整个加载不了；别人做的影之刃零模型 mod 都只引用游戏
# 已有的材质。模型的材质槽留引擎默认材质，游戏里由 mod 换成导入模型那张调好色的贴图（uebuddy.lua，BuddyMaterial = "skin"）。
# 加 --with-material 才建 M_<Name>（受光照，留作以后试）。
WITH_MAT = "--with-material" in sys.argv[3:]
dest = f"/Game/ZeroPal/{name}"
eal = unreal.EditorAssetLibrary
tools = unreal.AssetToolsHelpers.get_asset_tools()
mel = unreal.MaterialEditingLibrary

# 用老的 FBX 导入器（5.x 默认走 Interchange，会不认下面这些 FbxImportUI 选项）
try:
    unreal.SystemLibrary.execute_console_command(None, "Interchange.FeatureFlags.Import.FBX False")
except Exception as e:  # noqa: BLE001
    unreal.log_warning(f"关不掉 Interchange：{e}")


def setp(obj, key, value):
    """不同小版本的虚幻选项名不一样：有就设，没有就跳过并记一笔。"""
    try:
        obj.set_editor_property(key, value)
    except Exception:  # noqa: BLE001
        unreal.log_warning(f"这个版本没有导入选项 {key}，跳过")


if eal.does_directory_exist(dest):
    try:
        eal.delete_directory(dest)      # 重新打包时清掉旧的
    except Exception as e:  # noqa: BLE001
        unreal.log_warning(f"旧目录删不掉（打包脚本会先删文件），接着覆盖导入：{e}")

task = unreal.AssetImportTask()
task.filename = fbx
task.destination_path = dest
task.destination_name = f"SK_{name}"
task.automated = True
task.replace_existing = True
task.save = True
opt = unreal.FbxImportUI()
setp(opt, "import_mesh", True)
setp(opt, "import_as_skeletal", True)
setp(opt, "mesh_type_to_import", unreal.FBXImportType.FBXIT_SKELETAL_MESH)
setp(opt, "import_animations", True)
setp(opt, "create_physics_asset", False)
setp(opt, "import_materials", WITH_MAT)
setp(opt, "import_textures", WITH_MAT)
sk = opt.get_editor_property("skeletal_mesh_import_data")
setp(sk, "import_morph_targets", False)
setp(sk, "convert_scene", True)
# Blender 导出的 fbx 进来小了 100 倍（实机 0.2×0.2×0.4 厘米，应该是 42 厘米高）：导入时放大 100 倍，模型和动作一起
SCALE = 100.0
for a in sys.argv[3:]:
    if a.startswith("--scale="):
        SCALE = float(a.split("=", 1)[1])
setp(sk, "import_uniform_scale", SCALE)
an = opt.get_editor_property("anim_sequence_import_data")
setp(an, "import_bone_tracks", True)
setp(an, "import_uniform_scale", SCALE)
setp(an, "animation_length", unreal.FBXAnimationLengthImportType.FBXALIT_EXPORTED_TIME)
task.options = opt
tools.import_asset_tasks([task])

mesh = unreal.load_asset(f"{dest}/SK_{name}")
if not mesh:
    print("导入失败：没有生成 SK_" + name)     # 打包脚本靠这行和下面的 OK 行判断成败
    raise SystemExit(1)


def assets_of(cls_name):
    out = []
    for a in eal.list_assets(dest, recursive=True, include_folder=False):
        d = eal.find_asset_data(a)
        if str(d.get_editor_property("asset_class_path").get_editor_property("asset_name")) == cls_name:
            out.append(a.split(".")[0])
    return out


# 动作改名成 A_<动作名>（FBX 导入时叫 SK_<Name>_Anim_<动作名> 之类）
TAKES = ["idle", "walk", "flyfast", "fly", "hover", "talk", "stretch", "look", "spin", "hop", "wag", "wave", "scratch", "doze"]
anims = {}
for path in assets_of("AnimSequence"):
    base = path.rsplit("/", 1)[-1]
    low = base.lower()
    take = None
    for t in TAKES:     # flyfast 排在 fly 前面，先认长的
        if low.endswith("_" + t) or low.endswith("anim_" + t) or low == t:
            take = t
            break
    if take is None or take in anims:
        unreal.log_warning(f"认不出的动作：{base}")
        continue
    new = f"{dest}/A_{take}"
    if path != new:
        eal.rename_asset(path, new)
    anims[take] = new

# 动作压缩：实机，一放我们的动作游戏就崩。虚幻 5.3 起默认用 ACL 插件的压缩，游戏的定制引擎多半没带这个插件，
# 解压时就崩。改成引擎自带的 BitwiseCompressOnly，不依赖插件。
acs = None
try:
    fac = unreal.AnimBoneCompressionSettingsFactory()
    acs = tools.create_asset(f"ACS_{name}", dest, unreal.AnimBoneCompressionSettings, fac)
    # 这个类在 Python 里没直接暴露（unreal.AnimCompress_BitwiseCompressOnly 拿不到），按类路径建
    codec_cls = unreal.load_class(None, "/Script/Engine.AnimCompress_BitwiseCompressOnly")
    codec = unreal.new_object(codec_cls, outer=acs)
    acs.set_editor_property("codecs", [codec])
    eal.save_loaded_asset(acs)
except Exception as e:  # noqa: BLE001
    unreal.log_warning(f"建不了动作压缩设置：{e}")
    acs = None
if acs is None:
    # 退而求其次：引擎自带的录制用压缩设置（不依赖 ACL 插件）
    acs = unreal.load_asset("/Engine/Animation/DefaultRecorderBoneCompression")
    if acs is None:
        unreal.log_warning("也找不到 /Engine/Animation/DefaultRecorderBoneCompression，动作保持默认压缩")
if acs is not None:
    try:
        print("动作压缩用：" + acs.get_path_name() + " 编解码器：" + ", ".join(c.get_class().get_name() for c in acs.get_editor_property("codecs")))
    except Exception:  # noqa: BLE001
        pass
codec_note = "默认"
for take, path in anims.items():
    a = unreal.load_asset(path)
    if a and acs:
        try:
            a.set_editor_property("bone_compression_settings", acs)
            eal.save_loaded_asset(a)
            codec_note = acs.get_name()
        except Exception as e:  # noqa: BLE001
            unreal.log_warning(f"动作 {take} 改不了压缩：{e}")
print(f"动作压缩：{codec_note}")

textures = []
if WITH_MAT:
    # 受光照材质
    textures = assets_of("Texture2D")
    # 模型的贴图是切得很碎的图集：屏幕上只有一百多像素高时，显卡用小 mip 会把碎块平均成一个灰蓝色。
    # 所以不生成 mip、不走流式加载；--nearest 再加最近点采样（像素风，排查用）
    for tp in textures:
        tx = unreal.load_asset(tp)
        if not tx:
            continue
        setp(tx, "mip_gen_settings", unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS)
        setp(tx, "never_stream", True)
        setp(tx, "srgb", True)
        if "--nearest" in sys.argv[3:]:
            setp(tx, "filter", unreal.TextureFilter.TF_NEAREST)
        try:
            tx.post_edit_change()
        except Exception:  # noqa: BLE001
            pass
        eal.save_loaded_asset(tx)
        try:
            size = f"{tx.blueprint_get_size_x()}×{tx.blueprint_get_size_y()}"
        except Exception:  # noqa: BLE001
            size = "读不到"
        print(f"贴图 {tp}：不生成 mip，大小 {size}")
    # 实机：游戏不认我们烹的材质，只能借游戏的材质、在游戏里把贴图换成我们的；
    # 但游戏的角色材质多半用“虚拟贴图”取样器，运行时从 png 建的普通贴图塞进去会被悄悄忽略（画面还是原来的贴图）。
    # 所以包里放两份贴图：T_<Name>（普通）和 T_<Name>_VT（虚拟贴图），游戏里 BuddyCharTexture 选。
    if textures:
        arg_tex_format = next((a.split("=", 1)[1] for a in sys.argv[3:] if a.startswith("--tex-format=")), "bc7")
        for suffix, vt in (("", False), ("_VT", True)):
            dst = f"{dest}/T_{name}{suffix}"
            if eal.does_asset_exist(dst):
                eal.delete_asset(dst)
            dup = eal.duplicate_asset(textures[0], dst)
            if not dup:
                print(f"贴图 {dst}：复制失败")
                continue
            # 照能正常显示的 2B 外观 Mod 的贴图设置：角色贴图组、带 mip、走流式加载（大数据在 .ubulk）。
            # 压缩格式默认 BC7（--tex-format=default 用引擎默认的 DXT1；2B 是 DXT5）
            setp(dup, "srgb", True)
            setp(dup, "virtual_texture_streaming", vt)
            setp(dup, "never_stream", False)
            setp(dup, "lod_group", unreal.TextureGroup.TEXTUREGROUP_CHARACTER)
            setp(dup, "mip_gen_settings", unreal.TextureMipGenSettings.TMGS_FROM_TEXTURE_GROUP)
            if arg_tex_format != "default":
                setp(dup, "compression_settings", unreal.TextureCompressionSettings.TC_BC7)
            try:
                dup.post_edit_change()
            except Exception:  # noqa: BLE001
                pass
            eal.save_asset(dup.get_path_name(), only_if_is_dirty=False)
            try:
                got_vt = dup.get_editor_property("virtual_texture_streaming")
            except Exception:  # noqa: BLE001
                got_vt = "读不到"
            print(f"贴图 {dst}：虚拟贴图={got_vt}")
    mat = tools.create_asset(f"M_{name}", dest, unreal.Material, unreal.MaterialFactoryNew())
    tint = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, -600, 120)
    tint.set_editor_property("parameter_name", "Tint")
    tint.set_editor_property("default_value", unreal.LinearColor(1, 1, 1, 1))
    mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -250, 0)
    if textures:
        tex = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -600, -100)
        tex.set_editor_property("parameter_name", "BaseColorTex")
        tex.set_editor_property("texture", unreal.load_asset(textures[0]))
        mel.connect_material_expressions(tex, "RGB", mul, "A")
    else:
        vc = mel.create_material_expression(mat, unreal.MaterialExpressionVertexColor, -600, -100)
        mel.connect_material_expressions(vc, "", mul, "A")
    mel.connect_material_expressions(tint, "", mul, "B")
    mel.connect_material_property(mul, "", unreal.MaterialProperty.MP_BASE_COLOR)
    rough = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -400, 250)
    rough.set_editor_property("parameter_name", "Roughness")
    rough.set_editor_property("default_value", 0.75)
    mel.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    spec = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -400, 350)
    spec.set_editor_property("parameter_name", "Specular")
    spec.set_editor_property("default_value", 0.3)
    mel.connect_material_property(spec, "", unreal.MaterialProperty.MP_SPECULAR)
    mat.set_editor_property("used_with_skeletal_mesh", True)
    mel.recompile_material(mat)
    eal.save_loaded_asset(mat)

    # 排查用的两个材质（游戏里 BuddyMaterial 写名字就能切过去）：
    #   M_<Name>_UV：把贴图坐标直接当颜色（红绿渐变 = 坐标在；一个颜色 = 坐标丢了）
    #   M_<Name>_Unlit：不受光照、只显示贴图（看贴图本身对不对）
    dbg = tools.create_asset(f"M_{name}_UV", dest, unreal.Material, unreal.MaterialFactoryNew())
    tc = mel.create_material_expression(dbg, unreal.MaterialExpressionTextureCoordinate, -600, 0)
    frac = mel.create_material_expression(dbg, unreal.MaterialExpressionFrac, -400, 0)
    mel.connect_material_expressions(tc, "", frac, "")
    mel.connect_material_property(frac, "", unreal.MaterialProperty.MP_BASE_COLOR)
    dbg.set_editor_property("used_with_skeletal_mesh", True)
    mel.recompile_material(dbg)
    eal.save_loaded_asset(dbg)
    if textures:
        ul = tools.create_asset(f"M_{name}_Unlit", dest, unreal.Material, unreal.MaterialFactoryNew())
        ul.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
        ut = mel.create_material_expression(ul, unreal.MaterialExpressionTextureSampleParameter2D, -600, 0)
        ut.set_editor_property("parameter_name", "BaseColorTex")
        ut.set_editor_property("texture", unreal.load_asset(textures[0]))
        mel.connect_material_property(ut, "RGB", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
        ul.set_editor_property("used_with_skeletal_mesh", True)
        mel.recompile_material(ul)
        eal.save_loaded_asset(ul)
    use = mat

    # ---- 替身母材质（dummying）：实机，游戏不认我们烹的着色器，运行时改材质参数也不生效。
    # 做法：在本工程里按游戏母材质的同一路径建一个空壳（只要参数名对得上），以它为父建固定材质实例 MI_<Name>，
    # 把我们的贴图写进去。打包只打 /Game/ZeroPal/<Name>，空壳不进包；游戏加载时 MI_<Name> 接到游戏真正的母材质上，
    # 着色器用游戏现成的，贴图是烹好写死的。
    #   --dummy-parent=/Game/.../MI_Xxx.MI_Xxx   我们的材质实例的父（游戏里的材质或材质实例的完整路径）
    #   --dummy-base=/Game/.../M_Master.M_Master 父是材质实例时，它自己的母材质（也做成空壳）
    #   --tex-param=Albedo                       底色贴图参数名（默认 Albedo）
    #   --no-vt                                  底色不用虚拟贴图版（默认用 T_<Name>_VT，游戏角色材质要求虚拟贴图）
    #   --normal-param=Normal --mix-param=Mix    法线、混合图参数名；包里放平法线 T_<Name>_N 和纯色 T_<Name>_Mix
    #   --mix=0.6,1,0                            混合图的颜色（默认 0.6,1,0：实机比 1,1,0 略好；粗糙度 0.7 会有偏黄高光）
    #   不写 --dummy-parent 时默认女匪身体材质 + MAI_Character；--no-dummy 不做替身
    # 实机：女匪身体材质的链是 MI_Monster_FemaleThug_Body → /AkashaEffects/MaterialLibrary/Template/Character/MAI_Character
    #   → /AkashaEffects/MaterialLibrary/Material/MA_Character，参数 Albedo / Normal / Mix
    def arg(key, default=None):
        for a in sys.argv[3:]:
            if a.startswith(key + "="):
                return a.split("=", 1)[1]
        return default

    def split_path(p):
        pkg = p.split(".")[0]
        return pkg.rsplit("/", 1)[0], pkg.rsplit("/", 1)[1]

    # 默认用女匪身体材质当父（实机：干净、有光照；2B 用的主角衣服材质偏暗偏蓝），--no-dummy 关掉替身
    DEFAULT_PARENT = "/Game/PBZContent/Characters/Monster/FemaleThug/Material/MI_Monster_FemaleThug_Body.MI_Monster_FemaleThug_Body"
    DEFAULT_BASE = "/AkashaEffects/MaterialLibrary/Template/Character/MAI_Character.MAI_Character"
    dparent = None if "--no-dummy" in sys.argv[3:] else arg("--dummy-parent", DEFAULT_PARENT)
    if dparent and textures:
        tex_param = arg("--tex-param", "Albedo")
        # 游戏角色材质的底色取样器是虚拟贴图：给普通贴图模型会整个看不见，默认用 T_<Name>_VT；--no-vt 关掉
        vt = "--no-vt" not in sys.argv[3:]
        our_tex = unreal.load_asset(f"{dest}/T_{name}{'_VT' if vt else ''}")

        normal_param = arg("--normal-param", "Normal")
        mix_param = arg("--mix-param", "Mix")
        mix_val = [float(x) for x in arg("--mix", "0.6,1,0").split(",")][:3]   # 实机：0.6,1,0 比 1,1,0 略好

        def solid_png(path, rgb):
            """写一张 4×4 纯色 png（不依赖第三方库）"""
            import struct
            import zlib
            raw = b"".join(b"\x00" + bytes(rgb) * 4 for _ in range(4))
            def chunk(tag, data):
                c = struct.pack(">I", len(data)) + tag + data
                return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
            png += chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
            with open(path, "wb") as f:
                f.write(png)

        def solid_tex(tname, rgb, normal=False):
            import os
            import tempfile
            fp = os.path.join(tempfile.gettempdir(), f"{tname}.png")
            solid_png(fp, rgb)
            task = unreal.AssetImportTask()
            task.filename = fp
            task.destination_path = dest
            task.destination_name = tname
            task.automated = True
            task.replace_existing = True
            task.save = True
            # 用老的贴图工厂：命令行模式下 Interchange 会去调内容浏览器，触发断言崩溃
            task.factory = unreal.TextureFactory()
            tools.import_asset_tasks([task])
            tx = unreal.load_asset(f"{dest}/{tname}")
            if tx:
                setp(tx, "srgb", False)
                setp(tx, "compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP if normal
                     else unreal.TextureCompressionSettings.TC_MASKS)
                setp(tx, "mip_gen_settings", unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS)
                eal.save_loaded_asset(tx)
            print(f"贴图 {dest}/{tname}：纯色 {rgb}{'（法线）' if normal else ''}{'' if tx else '，导入失败'}")
            return tx

        flat_tex = solid_tex(f"T_{name}_N", (128, 128, 255), normal=True)
        mix_tex = solid_tex(f"T_{name}_Mix", tuple(int(max(0, min(1, v)) * 255) for v in mix_val))

        def dummy_material(path):
            d, n = split_path(path)
            if eal.does_asset_exist(f"{d}/{n}"):
                return unreal.load_asset(f"{d}/{n}")
            m = tools.create_asset(n, d, unreal.Material, unreal.MaterialFactoryNew())
            s = mel.create_material_expression(m, unreal.MaterialExpressionTextureSampleParameter2D, -600, 0)
            s.set_editor_property("parameter_name", tex_param)
            s.set_editor_property("texture", our_tex)
            if vt:
                setp(s, "sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_VIRTUAL_COLOR)
            mel.connect_material_property(s, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
            if flat_tex:
                nn = mel.create_material_expression(m, unreal.MaterialExpressionTextureSampleParameter2D, -600, 250)
                nn.set_editor_property("parameter_name", normal_param)
                nn.set_editor_property("texture", flat_tex)
                setp(nn, "sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
                mel.connect_material_property(nn, "RGB", unreal.MaterialProperty.MP_NORMAL)
            if mix_tex:
                mx = mel.create_material_expression(m, unreal.MaterialExpressionTextureSampleParameter2D, -600, 500)
                mx.set_editor_property("parameter_name", mix_param)
                mx.set_editor_property("texture", mix_tex)
                setp(mx, "sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_MASKS)
                mel.connect_material_property(mx, "G", unreal.MaterialProperty.MP_ROUGHNESS)
            m.set_editor_property("used_with_skeletal_mesh", True)
            mel.recompile_material(m)
            eal.save_loaded_asset(m)
            print(f"替身母材质：{d}/{n}（参数 {tex_param} {normal_param} {mix_param}{'，底色虚拟贴图' if vt else ''}）")
            return m

        def dummy_instance(path, parent):
            d, n = split_path(path)
            if eal.does_asset_exist(f"{d}/{n}"):
                return unreal.load_asset(f"{d}/{n}")
            mi = tools.create_asset(n, d, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
            mel.set_material_instance_parent(mi, parent)
            eal.save_loaded_asset(mi)
            print(f"替身材质实例：{d}/{n}")
            return mi

        dbase = arg("--dummy-base", DEFAULT_BASE if dparent == DEFAULT_PARENT else None)
        if dbase:
            parent = dummy_instance(dparent, dummy_material(dbase))
        else:
            parent = dummy_material(dparent)
        mi_path = f"{dest}/MI_{name}"
        if eal.does_asset_exist(mi_path):
            eal.delete_asset(mi_path)
        ours = tools.create_asset(f"MI_{name}", dest, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(ours, parent)
        # --albedo-game=/Game/.../T_Xxx.T_Xxx：底色改用游戏自己的一张贴图（排查用：看是不是我们烹的贴图游戏读不了）。
        # 本工程里在同一路径放一张替身贴图，打包时不进包，游戏里接到真正那张。
        # --albedo-png=D:/x/uv_test.png：底色用一张直接从 png 新导入的贴图（不经 FBX 复制，排查用）
        ap = arg("--albedo-png")
        if ap:
            task = unreal.AssetImportTask()
            task.filename = ap
            task.destination_path = dest
            task.destination_name = f"T_{name}_Png"
            task.automated = True
            task.replace_existing = True
            task.save = True
            task.factory = unreal.TextureFactory()
            tools.import_asset_tasks([task])
            pt = unreal.load_asset(f"{dest}/T_{name}_Png")
            if pt:
                setp(pt, "lod_group", unreal.TextureGroup.TEXTUREGROUP_CHARACTER)
                eal.save_asset(pt.get_path_name(), only_if_is_dirty=False)
                our_tex = pt
            print(f"贴图 {dest}/T_{name}_Png：从 {ap} 新导入{'' if pt else '，失败'}")
        ag = arg("--albedo-game")
        if ag:
            gd, gn = split_path(ag)
            if not eal.does_asset_exist(f"{gd}/{gn}"):
                eal.duplicate_asset(f"{dest}/T_{name}", f"{gd}/{gn}")
            our_tex = unreal.load_asset(f"{gd}/{gn}")
            print(f"替身贴图：{gd}/{gn}（底色改用游戏自己的贴图）")
        ok = mel.set_material_instance_texture_parameter_value(ours, tex_param, our_tex)
        okn = flat_tex is not None and mel.set_material_instance_texture_parameter_value(ours, normal_param, flat_tex)
        okm = mix_tex is not None and mel.set_material_instance_texture_parameter_value(ours, mix_param, mix_tex)
        # 实机：游戏角色材质（AkashaEffects 的 MA_Character）用“材质图层”，底色/法线/混合图挂在图层 0 上
        # （ParameterInfo 的 Association = LayerParameter，Index = 0）。只写全局参数游戏根本不读。
        # 照能正常显示的 2B 外观 Mod：全局一份、图层 0 一份，两种都写。--layer-index=N 改图层号。
        layer_idx = int(arg("--layer-index", "0"))
        try:
            vals = list(ours.get_editor_property("texture_parameter_values"))
            have = {(str(v.get_editor_property("parameter_info").get_editor_property("name")),
                     str(v.get_editor_property("parameter_info").get_editor_property("association"))) for v in vals}
            for pname, ptex in ((tex_param, our_tex), (normal_param, flat_tex), (mix_param, mix_tex)):
                if ptex is None:
                    continue
                info = unreal.MaterialParameterInfo()
                info.set_editor_property("name", pname)
                info.set_editor_property("association", unreal.MaterialParameterAssociation.LAYER_PARAMETER)
                info.set_editor_property("index", layer_idx)
                if (pname, str(info.get_editor_property("association"))) in have:
                    continue
                v = unreal.TextureParameterValue()
                v.set_editor_property("parameter_info", info)
                v.set_editor_property("parameter_value", ptex)
                vals.append(v)
            ours.set_editor_property("texture_parameter_values", vals)
            # --vec="Color=1,1,1;Tint=1,1,1"：颜色参数（全局 + 图层），比如把母材质默认的暖色倍数改成白色
            #（实机：主角衣服材质 Cloth_03_b 带 Color=(1,0.52,0.18)，模型围裙偏橙、裙子偏紫）
            vec_arg = arg("--vec", "Albedo_Controls=0.7,1.1,1.5,0")   # 实机：R 饱和度、G 亮度、B 对比度；这组裙子不发紫、围裙不太橙（--vec=none 关掉）
            if vec_arg.lower() == "none":
                vec_arg = ""
            if vec_arg:
                vv = list(ours.get_editor_property("vector_parameter_values"))
                for item in vec_arg.split(";"):
                    if "=" not in item:
                        continue
                    vn, vs = item.split("=", 1)
                    vn = vn.replace("_", " ").replace("%20", " ")   # 命令行里不能有空格：Albedo_Controls → Albedo Controls
                    c = [float(x) for x in vs.split(",")] + [1.0]
                    for assoc, idx in ((unreal.MaterialParameterAssociation.GLOBAL_PARAMETER, -1),
                                       (unreal.MaterialParameterAssociation.LAYER_PARAMETER, layer_idx)):
                        info = unreal.MaterialParameterInfo()
                        info.set_editor_property("name", vn.strip())
                        info.set_editor_property("association", assoc)
                        info.set_editor_property("index", idx)
                        v = unreal.VectorParameterValue()
                        v.set_editor_property("parameter_info", info)
                        v.set_editor_property("parameter_value", unreal.LinearColor(c[0], c[1], c[2], c[3]))
                        vv.append(v)
                ours.set_editor_property("vector_parameter_values", vv)
                print(f"材质参数：颜色 {vec_arg}（全局 + 图层 {layer_idx}）")
            print(f"材质实例 {mi_path}：图层 {layer_idx} 也写了 {tex_param} {normal_param} {mix_param}")
        except Exception as e:  # noqa: BLE001
            print(f"材质实例 {mi_path}：写图层参数失败 {e}")
        eal.save_asset(ours.get_path_name(), only_if_is_dirty=False)
        try:
            for v in ours.get_editor_property("texture_parameter_values"):
                pi = v.get_editor_property("parameter_info")
                pv = v.get_editor_property("parameter_value")
                print(f"材质参数：{pi.get_editor_property('name')} {pi.get_editor_property('association')} "
                      f"{pi.get_editor_property('index')} = {pv.get_name() if pv else '空'}")
        except Exception:  # noqa: BLE001
            pass
        # 这个函数在 5.7 里设成功也可能返回 False，以读回为准
        try:
            got = {str(v.get_editor_property("parameter_info").get_editor_property("name")):
                   v.get_editor_property("parameter_value") for v in ours.get_editor_property("texture_parameter_values")}
            ok, okn, okm = tex_param in got, normal_param in got, mix_param in got
        except Exception:  # noqa: BLE001
            pass
        print(f"材质实例 {mi_path}：父 {dparent}，{tex_param} = {our_tex.get_name() if our_tex else '没有贴图'}（{'成功' if ok else '失败'}），"
              f"{normal_param} = 平（{'成功' if okn else '失败'}），{mix_param} = {mix_val}（{'成功' if okm else '失败'}）")
        use = ours
else:
    # 材质槽全部换成引擎默认材质（游戏里一定有）
    use = unreal.load_asset("/Engine/EngineMaterials/WorldGridMaterial")

# ---- 受光材质版（docs/建模指南.md；做法照已在本作实机成功的 Karin 换装 MOD）：
# --lit-dir=<rig_humanoid.py 的输出文件夹>：读 <Name>_lit.json，每个材质槽一个材质实例 MI_<Name>_<槽名>，
# 接各自的游戏母材质（Skin 接主角皮肤材质，其余接女匪身体材质；--slot-parent-<槽名>=路径 改），
# 只写图层 0 的 Albedo / Normal / Mix（ARM）/ SCMT_Map（皮肤），贴图全是虚拟贴图（游戏角色材质的取样器是虚拟贴图，
# 普通贴图会整件发白）；全局参数只写雨水湿润四项 = 0（Karin：写全局贴图参数会整件发白）。
LIT_DIR = next((a.split("=", 1)[1] for a in sys.argv[3:] if a.startswith("--lit-dir=")), None)
SLOT_MIS = {}
LIT_PARENTS = {
    "skin": "/Game/PBZContent/Characters/Hero/Hun_Young/Material/V02/MI_Hero_Hun_Young_Skin.MI_Hero_Hun_Young_Skin",
    "*": "/Game/PBZContent/Characters/Monster/FemaleThug/Material/MI_Monster_FemaleThug_Body.MI_Monster_FemaleThug_Body",
}
LIT_DRY = (("Wetness Min", 0.0), ("Wetness Max", 0.0),
           ("RainDrops | StaticDrops Intensity", 0.0), ("RainDrops | DrippingDrop Intensity", 0.0))
# 皮肤：残留的主角皮肤细节图（SCMT_Map、微法线）换中性，实机纯色 1 最干净
LIT_SKIN_SCALARS = (("SkinMicroNormalIntensity", 0.0),)
# v3 实测：主角皮肤材质对部分 UV 区域有隐藏取样，v3 的手臂、手、大腿落进去就发青（换 UV 或换母材质都不青）。
# 所以露出的身体皮肤单独一个槽 SkinBody，接女匪身体材质（不受影响），肤色调到和脸接近：1.15,0.9,0.95 最接近
LIT_ALBEDO = {"skin": "1.3,0.85,1,0", "skinbody": "1.15,0.9,0.95,0"}


def lit_arg(key, default=None):
    for a in sys.argv[3:]:
        if a.lower().startswith(key.lower() + "="):
            return a.split("=", 1)[1]
    return default


def lit_import_tex(png, tname, kind):
    """kind：bc（sRGB 颜色）/ n（法线）/ mask（线性 ARM、SCMT）。都设成虚拟贴图"""
    task = unreal.AssetImportTask()
    task.filename = png
    task.destination_path = dest
    task.destination_name = tname
    task.automated = True
    task.replace_existing = True
    task.save = True
    task.factory = unreal.TextureFactory()   # 命令行里 Interchange 会崩
    tools.import_asset_tasks([task])
    tx = unreal.load_asset(f"{dest}/{tname}")
    if not tx:
        print(f"受光贴图 {tname}：导入失败 {png}")
        return None
    TCS = unreal.TextureCompressionSettings
    setp(tx, "srgb", kind == "bc")
    setp(tx, "compression_settings", {"bc": TCS.TC_DEFAULT, "n": TCS.TC_NORMALMAP}.get(kind, TCS.TC_MASKS))
    setp(tx, "lod_group", unreal.TextureGroup.TEXTUREGROUP_CHARACTER if kind == "bc"
         else unreal.TextureGroup.TEXTUREGROUP_CHARACTER_NORMAL_MAP if kind == "n"
         else unreal.TextureGroup.TEXTUREGROUP_CHARACTER_SPECULAR)
    setp(tx, "compression_no_alpha", kind != "n")
    setp(tx, "virtual_texture_streaming", True)
    setp(tx, "never_stream", False)
    try:
        tx.post_edit_change()
    except Exception:  # noqa: BLE001
        pass
    eal.save_asset(tx.get_path_name(), only_if_is_dirty=False)
    print(f"受光贴图 {tname}：{kind}，虚拟贴图={tx.get_editor_property('virtual_texture_streaming')}")
    return tx


def lit_parent(path):
    """本工程里按游戏路径放一个替身材质实例（父是一个空壳材质），打包只打 /Game/ZeroPal/<Name>，
    替身不进包，游戏加载时接到真正的材质"""
    d, n = path.split(".")[0].rsplit("/", 1)
    if eal.does_asset_exist(f"{d}/{n}"):
        return unreal.load_asset(f"{d}/{n}")
    shell_path = "/AkashaEffects/MaterialLibrary/Template/Character/MAI_Character"
    shell = unreal.load_asset(shell_path) if eal.does_asset_exist(shell_path) else None
    if shell is None:
        sd, sn = shell_path.rsplit("/", 1)
        shell = tools.create_asset(sn, sd, unreal.Material, unreal.MaterialFactoryNew())
        shell.set_editor_property("used_with_skeletal_mesh", True)
        eal.save_loaded_asset(shell)
    mi = tools.create_asset(n, d, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, shell)
    eal.save_loaded_asset(mi)
    print(f"替身材质实例：{d}/{n}")
    return mi


def lit_info(pname, layer):
    info = unreal.MaterialParameterInfo()
    info.set_editor_property("name", pname)
    if layer:
        info.set_editor_property("association", unreal.MaterialParameterAssociation.LAYER_PARAMETER)
        info.set_editor_property("index", 0)
    else:
        info.set_editor_property("association", unreal.MaterialParameterAssociation.GLOBAL_PARAMETER)
        info.set_editor_property("index", -1)
    return info


def lit_slot_mi(slot, files, texcache):
    import os
    low = slot.lower()
    parent_path = lit_arg(f"--slot-parent-{slot}", LIT_PARENTS.get(low, LIT_PARENTS["*"]))
    parent = lit_parent(parent_path)
    mi_name = f"MI_{name}_{slot}"
    if eal.does_asset_exist(f"{dest}/{mi_name}"):
        eal.delete_asset(f"{dest}/{mi_name}")
    mi = tools.create_asset(mi_name, dest, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, parent)

    def tex(key, kind):
        f = files.get(key)
        if not f:
            return None
        if f not in texcache:
            stem = os.path.splitext(f)[0].replace(f"{name}_lit", "")   # Velissea_lit0_BC → 0_BC
            texcache[f] = lit_import_tex(os.path.join(LIT_DIR, f), f"T_{name}_L{stem}", kind)
        return texcache[f]

    tp = [("Albedo", tex("bc", "bc")), ("Normal", tex("n", "n")), ("Mix", tex("arm", "mask"))]
    if low == "skin":
        if "scmt" not in texcache:
            # --scmt=r,g,b（0～1）：皮肤 SCMT_Map 的纯色，通道含义还没查清。实测（第三轮）：1,1,1 脸灰白没血色；
            # 0,0,0 奶黄；0.5 有淡腮红；1,0,0 腮红最清楚、灰绿最少（G、B 像在压次表面）。默认 1,0,0
            sc = [float(x) for x in lit_arg("--scmt", "1,0,0").strip("\"'").split(",")][:3]
            texcache["scmt"] = lit_import_tex(lit_solid_png("SCMT", tuple(int(max(0, min(1, v)) * 255) for v in sc)),
                                              f"T_{name}_SCMT", "mask")
        tp.append(("SCMT_Map", texcache["scmt"]))
        # 皮肤微法线：主角皮肤材质的 SkinNormal_MICRO 是按主角 UV 平铺的细纹（实机：脸和手臂上有横向细条纹），换平法线
        if "flatn" not in texcache:
            texcache["flatn"] = lit_import_tex(lit_solid_png("FlatN", (128, 128, 255)), f"T_{name}_FlatN", "n")
        tp.append(("SkinNormal_MICRO", texcache["flatn"]))
    tvals = []
    for pname, t in tp:
        if t is None:
            continue
        v = unreal.TextureParameterValue()
        v.set_editor_property("parameter_info", lit_info(pname, True))
        v.set_editor_property("parameter_value", t)
        tvals.append(v)
    mi.set_editor_property("texture_parameter_values", tvals)
    svals = []
    for pname, x in list(LIT_DRY) + (list(LIT_SKIN_SCALARS) if low == "skin" else []):
        v = unreal.ScalarParameterValue()
        v.set_editor_property("parameter_info", lit_info(pname, pname not in dict(LIT_DRY)))
        v.set_editor_property("parameter_value", x)
        svals.append(v)
    mi.set_editor_property("scalar_parameter_values", svals)
    # 颜色：Albedo Controls（R 饱和度、G 亮度、B 对比度），图层 0。默认 1,1,1（不改）；--slot-albedo-<槽名>=1,0.9,1 调
    # 皮肤默认 1.3,0.85,1（实测四档里灰绿最少；等皮肤颜色图本身画足血色再看要不要回到 1,1,1）
    ac = lit_arg(f"--slot-albedo-{slot}", lit_arg("--slot-albedo", LIT_ALBEDO.get(low, "1,1,1,0"))).strip("\"'")
    c = [float(x) for x in ac.split(",")] + [0.0, 0.0]
    v = unreal.VectorParameterValue()
    v.set_editor_property("parameter_info", lit_info("Albedo Controls", True))
    v.set_editor_property("parameter_value", unreal.LinearColor(c[0], c[1], c[2], c[3]))
    mi.set_editor_property("vector_parameter_values", [v])
    eal.save_asset(mi.get_path_name(), only_if_is_dirty=False)
    print(f"受光材质实例 {mi_name}：父 {parent_path}，图层 0：" + " ".join(p for p, t in tp if t) +
          "，数值：" + " ".join(f"{p}={x}" for p, x in list(LIT_DRY) + (list(LIT_SKIN_SCALARS) if low == "skin" else [])) +
          f"，Albedo Controls={ac}")
    return mi


def lit_solid_png(tag, rgb):
    import os
    import struct
    import tempfile
    import zlib
    path = os.path.join(tempfile.gettempdir(), f"{name}_{tag}.png")
    raw = b"".join(b"\x00" + bytes(rgb) * 4 for _ in range(4))

    def chunk(t, data):
        c = struct.pack(">I", len(data)) + t + data
        return c + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return path


if LIT_DIR:
    import json
    import os
    meta_path = os.path.join(LIT_DIR, f"{name}_lit.json")
    try:
        with open(meta_path, encoding="utf-8") as f:
            lit_meta = json.load(f)
    except Exception as e:  # noqa: BLE001
        print(f"受光材质：读不了 {meta_path}：{e}")
        lit_meta = {"slots": {}}
    cache = {}
    for slot_name, files in lit_meta.get("slots", {}).items():
        SLOT_MIS[slot_name.lower()] = lit_slot_mi(slot_name, files, cache)

# 注意：get_editor_property 拿到的是拷贝，改完要按下标放回去，不然材质槽还是 FBX 自带的那个
# （实机：整只一个颜色，多半就是这个原因）
mats = mesh.get_editor_property("materials")
for i in range(len(mats)):
    slot = mats[i]
    sname = str(slot.get_editor_property("material_slot_name"))
    # FBX 导入后槽名可能带后缀（Skin_001、Skin.001）：按前缀认
    lit = SLOT_MIS.get(sname.lower()) or next((m for k, m in SLOT_MIS.items() if sname.lower().startswith(k)), None)
    if SLOT_MIS and lit is None:
        print(f"受光材质：槽 {sname} 认不出，用 {use.get_name() if use else '默认'}")
    slot.set_editor_property("material_interface", lit or use)
    mats[i] = slot
mesh.set_editor_property("materials", mats)
# 改材质槽不会把包标成“已修改”，save_loaded_asset 会悄悄跳过（实机：之前所有包的槽其实都还是 FBX 自带材质）
eal.save_asset(mesh.get_path_name(), only_if_is_dirty=False)
got = [str(s.get_editor_property("material_slot_name")) + "=" + (str(s.get_editor_property("material_interface").get_path_name()) if s.get_editor_property("material_interface") else "空")
       for s in mesh.get_editor_property("materials")]
print(f"材质槽：{len(got)} 个 → " + "，".join(got))
eal.save_directory(dest)

print(f"OK {dest}/SK_{name} 动作 {len(anims)} 段 贴图 {len(textures)} 张")
print(f'BuddyAsset = "{dest}/SK_{name}.SK_{name}",')
print("BuddyAnims = { " + ", ".join(f'{k} = "{v}.{v.rsplit("/", 1)[-1]}"' for k, v in sorted(anims.items())) + " },")
