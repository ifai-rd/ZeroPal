"""rig_humanoid.py 是 Blender 脚本，CI 里没有 Blender：只检查语法和骨骼配置是否自洽。"""
import ast
import pathlib
import py_compile

SRC = pathlib.Path(__file__).resolve().parents[1] / "tools" / "ue_buddy" / "rig_humanoid.py"


def _const(name):
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise KeyError(name)


def test_compiles():
    py_compile.compile(str(SRC), doraise=True)


def test_joints_have_parents():
    joints, parent = _const("JOINTS"), _const("PARENT")
    for name, (head, tail) in joints.items():
        assert name.split(".")[0] in parent, name
        assert head != tail, name
        if name.endswith(".L"):
            assert head[0] > 0, "左边的关节应在 +X：" + name


def test_chain_joints_connect():
    joints = _const("JOINTS")
    for a, b in [("pelvis", "spine"), ("spine", "chest"), ("chest", "neck"), ("neck", "head"),
                 ("upperarm.L", "forearm.L"), ("forearm.L", "hand.L"), ("thigh.L", "shin.L"), ("shin.L", "foot.L")]:
        assert joints[a][1] == joints[b][0], (a, b)


if __name__ == "__main__":
    test_compiles()
    test_joints_have_parents()
    test_chain_joints_connect()
    print("ok")
