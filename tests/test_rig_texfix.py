"""贴图修补只对量过的模型生效：薇莉瑟等新模型的贴图不能被奥瑞莉的修补盖掉（外裙提花被抹掉一条）。"""
import ast
import pathlib

SRC = pathlib.Path(__file__).resolve().parents[1] / "tools" / "ue_buddy" / "rig_humanoid.py"


def _fixes_by_model():
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "TEXTURE_FIXES_BY_MODEL" for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("没找到 TEXTURE_FIXES_BY_MODEL")


def test_only_aurelia_patched():
    fixes = _fixes_by_model()
    assert set(fixes) == {"aurelia"}
    assert (pathlib.Path(SRC).parents[2] / "assets" / "buddies" / "aurelia" / "Aurelia.glb").exists()


def test_texture_fixes_looked_up_by_name():
    src = SRC.read_text(encoding="utf-8")
    assert 'TEXTURE_FIXES = TEXTURE_FIXES_BY_MODEL.get(NAME.lower(), [])' in src
