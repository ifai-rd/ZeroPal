"""Yolumo 和奥瑞莉按模型用不受光材质，不跟着 settings.txt 里给薇莉瑟写的全局 HumanMaterial=keep 发灰。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_uebuddy_poses import new_lua  # noqa: E402


def test_material_per_buddy():
    L = new_lua()
    L.execute(r'''
    local base = require("config")
    CFG3 = { BuddyAsset = "Yolumo", HumanMaterial = "keep", BuddyMaterial = "auto", BuddyLooks = base.BuddyLooks }
    Y = P.lookCfg(CFG3)
    CFG3.BuddyAsset = "/Game/ZeroPal/Aurelia/SK_Aurelia.SK_Aurelia"
    A = P.lookCfg(CFG3)
    CFG3.BuddyAsset = "Velissea"
    V = P.lookCfg(CFG3)
    CFG3.BuddyAsset = "Other"
    S = P.lookCfg(CFG3)
    ''')
    assert L.eval("Y.HumanMaterial") == "unlit" and L.eval("Y.BuddyMaterial") == "auto"
    assert L.eval("A.HumanMaterial") == "unlit"
    assert L.eval("V.HumanMaterial") == "keep", "薇莉瑟照旧听 settings.txt"
    assert L.eval("S.HumanMaterial") == "keep", "别的模型照旧听 settings.txt"


if __name__ == "__main__":
    test_material_per_buddy()
    print("ok")
