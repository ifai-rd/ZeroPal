"""每个模型自己的分档贴图、不受光亮度（config 的 BuddyLooks），切模型时自动换，别的模型不受影响。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_uebuddy_poses import new_lua  # noqa: E402


def test_look_applies_only_to_its_buddy():
    L = new_lua()
    L.execute(r'''
    CFG2 = { BuddyAsset = "Velissea", BuddyUnlitSatSet = "", BuddyUnlitBrightness = 0.7, BuddySaturation = 0.8, BuddyBrightness = 1,
             BuddyLooks = { Velissea = { BuddyUnlitSatSet = "VelisseaS", BuddyUnlitSatLevels = "50,60,70,80,100", BuddyUnlitBrightness = 0.75 } } }
    V = P.lookCfg(CFG2)
    CFG2.BuddyAsset = "Yolumo"
    Y = P.lookCfg(CFG2)
    ''')
    assert L.eval("V.BuddyUnlitSatSet") == "VelisseaS" and L.eval("V.BuddyUnlitBrightness") == 0.75
    assert L.eval("V.BuddySaturation") == 0.8 and L.eval("V.BuddyBrightness") == 1, "滑条还是全局的"
    assert L.eval("P.unlitTextureName(V)") == "VelisseaS80"
    assert L.eval("Y.BuddyUnlitSatSet") == "" and L.eval("Y.BuddyUnlitBrightness") == 0.7, "别的模型不受影响"
    L.execute('CFG2.BuddyAsset = "/Game/ZeroPal/Velissea/SK_Velissea.SK_Velissea"')
    assert L.eval("P.lookCfg(CFG2).BuddyUnlitSatSet") == "VelisseaS", "写完整路径也认得"


if __name__ == "__main__":
    test_look_applies_only_to_its_buddy()
    print("ok")


def test_velissea_lit_colors_default_and_user_override():
    """薇莉瑟受光版各槽颜色默认用实机选的 B 组；settings.txt 里自己写了就用自己的；别的模型不受影响"""
    L = new_lua()
    L.execute('P = require("uebuddy"); C = require("config")')
    v = L.eval('P.lookCfg({ BuddyAsset = "/Game/Buddies/SK_Velissea", BuddyMatVectors = "", BuddyLooks = C.BuddyLooks }).BuddyMatVectors')
    assert v and "Albedo_Controls@Skin=1.45,0.68,1.05,0" in v and "@SkinBody=" in v
    u = L.eval('P.lookCfg({ BuddyAsset = "/Game/Buddies/SK_Velissea", BuddyMatVectors = "Albedo_Controls@Hair=1,1,1,0", BuddyLooks = C.BuddyLooks }).BuddyMatVectors')
    assert u == "Albedo_Controls@Hair=1,1,1,0"
    o = L.eval('P.lookCfg({ BuddyAsset = "/Game/Buddies/SK_Aurelia", BuddyMatVectors = "", BuddyLooks = C.BuddyLooks }).BuddyMatVectors')
    assert o == ""
