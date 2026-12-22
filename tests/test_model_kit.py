"""model_kit：不用 Blender/虚幻引擎，检查、拆块、预览、导入模型。

用 trimesh 拼一个“小人”（头、身子、两只手、两条腿，带一张贴图）当测试模型，
检查自动猜的关节、拆出来的块、拆块后的 .glb 再导入时每块的关节位置都对。"""
import json
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))

import trimesh  # noqa: E402
from PIL import Image  # noqa: E402

from spiritpal import model_kit, skins  # noqa: E402


def _box(center, size):
    m = trimesh.creation.box(extents=size)
    m.apply_translation(center)
    return m


def make_doll(path: Path, textured: bool = True):
    """glTF 坐标（Y 朝上、脸朝 +Z、它的左手在 +X），身高 1 米、A 字站姿。"""
    parts = [
        _box([0, 0.85, 0], [0.24, 0.26, 0.22]),        # 头
        _box([0, 0.72, 0.0], [0.08, 0.06, 0.06]),      # 脖子（比头和身子都细）
        _box([0, 0.55, 0], [0.30, 0.30, 0.18]),        # 身子
        _box([0.0, 0.62, 0.10], [0.20, 0.10, 0.04]),   # 胸口往前凸一点（脖子才是“缩进去”的地方）
        _box([0.24, 0.52, 0], [0.07, 0.30, 0.07]),     # 左手（离身子有空隙）
        _box([-0.24, 0.52, 0], [0.07, 0.30, 0.07]),    # 右手
        _box([0.08, 0.2, 0], [0.09, 0.40, 0.09]),      # 左腿
        _box([-0.08, 0.2, 0], [0.09, 0.40, 0.09]),     # 右腿
    ]
    m = trimesh.util.concatenate(parts)
    m.apply_translation([0, -m.bounds[0][1], 0])
    if textured:
        v = m.vertices
        uv = np.stack([(v[:, 0] - v[:, 0].min()) / np.ptp(v[:, 0]), (v[:, 1] - v[:, 1].min()) / np.ptp(v[:, 1])], 1)
        img = Image.fromarray(np.tile(np.linspace(40, 220, 64, dtype=np.uint8)[:, None, None], (1, 64, 3)))
        m.visual = trimesh.visual.TextureVisuals(uv=uv, material=trimesh.visual.material.PBRMaterial(baseColorTexture=img))
    path.write_bytes(trimesh.Scene([m]).export(file_type="glb"))
    return path


def _spm_sections(path: Path):
    d = path.read_bytes()
    assert d[:4] == b"SPM2"
    n = struct.unpack("<I", d[4:8])[0]
    p, out = 8, []
    for _ in range(n):
        nv, nt, ln = struct.unpack("<IIH", d[p:p + 10])
        p += 10 + ln
        rl = d[p]
        role = d[p + 1:p + 1 + rl].decode()
        p += 1 + rl
        piv = struct.unpack("<fff", d[p:p + 12])
        p += 12 + nv * 32 + nt * 12
        out.append((role, piv, nt))
    return out


def test_check_and_guess_joints():
    with tempfile.TemporaryDirectory() as td:
        src = make_doll(Path(td) / "doll.glb")
        r = model_kit.check(src)
        assert r["ok"] and r["tris"] > 0 and r["size_cm"][2] == 42.0
        assert r["textures"], "带贴图的模型要认出贴图"
        j = model_kit.guess_joints(model_kit.Model(src), "humanoid")
        p = j["parts"]
        assert set(p) == {"head", "arm_l", "arm_r", "leg_l", "leg_r"}
        H = 42.0
        neck = p["head"]["a"][2]
        assert 0.62 * H <= neck <= 0.8 * H, neck            # 脖子在头和身子之间（真实 0.72）
        assert p["arm_l"]["a"][1] < 0 < p["arm_r"]["a"][1]   # 游戏里 -Y 是左边
        assert p["arm_l"]["b"][2] < p["arm_l"]["a"][2]       # 手往下垂
        assert p["leg_l"]["a"][1] < 0 < p["leg_r"]["a"][1]
        assert p["leg_l"]["b"][2] == 0.0
        model_kit.validate_joints(j)


def test_split_then_import_keeps_parts_and_pivots():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        src = make_doll(td / "doll.glb")
        st = model_kit.split(src, td / "split.glb")
        assert set(st["parts"]) == {"head", "arm_l", "arm_r", "leg_l", "leg_r"}, st["parts"]
        total = st["body_tris"] + sum(st["parts"].values())
        assert total == model_kit.Model(src).tris        # 一个三角形都不丢、不重复
        # 拆好的模型和原来一样大、一样朝向
        a = model_kit.check(src)["size_cm"]
        b = model_kit.check(td / "split.glb")["size_cm"]
        assert np.allclose(a, b, atol=0.05)
        # 导入：每块认成对应部件，关节在拆块时定的位置（.spm 里相对模型中心存）
        r = model_kit.import_model(td / "split.glb", name="doll", skins_dir=td / "skins")
        assert r["id"] == "doll"
        assert sorted(r["parts"]) == sorted(st["parts"])
        secs = {role: piv for role, piv, _ in _spm_sections(td / "skins" / "doll.spm")}
        center_z = 21.0
        for role in ("head", "arm_l", "leg_r"):
            want = st["joints"]["parts"][role]["a"]
            got = secs[role]
            assert abs(got[2] + center_z - want[2]) < 0.3, (role, got, want)
            assert abs(got[1] - want[1]) < 0.3, (role, got, want)
        assert (td / "skins" / "doll.skin").exists()
        assert "hd doll.spm" in (td / "skins" / "doll.skin").read_text(encoding="utf-8")
        # 几块共用一张贴图：只存一份
        assert len(list((td / "skins").glob("doll_?.png"))) == 1


def test_custom_joints_file_and_errors():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        src = make_doll(td / "doll.glb", textured=False)
        j = {"height_cm": 84.0,   # 按 84 厘米写的关节，拆的时候换算到 42
             "body": {"a": [0, 0, 34], "b": [0, 0, 60], "r": 10},
             "parts": {"head": {"a": [0, 0, 60], "b": [0, 0, 78], "r": 10},
                       "hair": {"a": [0, 0, 300], "b": [0, 0, 320], "r": 2}}}   # 离模型很远
        (td / "j.json").write_text(json.dumps(j), encoding="utf-8")
        st = model_kit.split(src, td / "s.glb", model_kit.load_joints(td / "j.json"))
        assert st["parts"].get("head", 0) > 0
        assert "hair" not in st["parts"]          # 那里没有三角形：命令行会提示“一个都没分到”
        bad = dict(j, parts={"tentacle": {"a": [0, 0, 0], "b": [0, 0, 1]}})
        try:
            model_kit.validate_joints(bad)
            raise AssertionError("不认识的部件名要报错")
        except model_kit.KitError as e:
            assert "不认识" in str(e)
        many = dict(j, parts={k: {"a": [0, 0, 0], "b": [0, 0, 1]} for k in model_kit.ROLES[:7]})
        try:
            model_kit.validate_joints(many)
            raise AssertionError("部件太多要报错")
        except model_kit.KitError as e:
            assert "最多" in str(e)


def test_preview_and_cli():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        src = make_doll(td / "doll.glb")
        out = model_kit.render_views(src, td / "p.png", size=160)
        im = Image.open(out)
        assert im.size[0] == 160 * 4
        arr = np.asarray(im.convert("RGB"))
        assert (arr.std(axis=(0, 1)) > 5).all()     # 画出了东西，不是一张纯色图
        model_kit.split(src, td / "s.glb")
        model_kit.render_views(td / "s.glb", td / "parts.png", parts=True, size=120)
        assert model_kit.main(["check", str(src)]) == 0
        assert model_kit.main(["joints", str(src), str(td / "j.json")]) == 0
        assert model_kit.main(["split", str(src), str(td / "s2.glb"), "--joints", str(td / "j.json")]) == 0
        assert model_kit.main(["import", str(td / "s2.glb"), "--name", "doll2", "--out-dir", str(td / "sk")]) == 0
        assert (td / "sk" / "doll2.spm").exists()
        assert model_kit.main(["check", str(td / "nope.fbx")]) == 1    # 给人看的错误，不是一大串报错


def test_real_buddies_if_present():
    """仓库里自带的两只（人形 Aurelia、圆身子 yolumo）：自动猜的关节能把头、手、腿都分出来。"""
    for rel in ("assets/models/aurelia/Aurelia.glb", "assets/models/yolumo/yolumo.glb"):
        p = ROOT / rel
        if not p.exists():
            continue
        with tempfile.TemporaryDirectory() as td:
            st = model_kit.split(p, Path(td) / "s.glb")
            for role in ("head", "arm_l", "arm_r", "leg_l", "leg_r"):
                assert st["parts"].get(role, 0) > 100, (rel, st["parts"])
            assert st["body_tris"] > 1000, rel


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
