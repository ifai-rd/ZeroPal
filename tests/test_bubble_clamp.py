"""游戏里的字幕气泡不出画（实玩反馈：精灵飞高了，气泡顶出屏幕）。"""
import pathlib
from lupa import lua54
ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts"


def test_clamp():
    L = lua54.LuaRuntime(unpack_returned_tuples=True)
    L.execute(f'package.path = [[{SCRIPTS.as_posix()}/?.lua;]] .. package.path')
    c = L.execute('return require("bubble").clampBubble')
    # 飞到屏幕顶上：头顶放不下气泡（高 120），翻到精灵下面
    assert c(960, 40, 300, 120, 1920, 1080) == (960, 230)
    # 贴左右边
    assert c(10, 500, 300, 120, 1920, 1080) == (162, 500)
    assert c(1910, 500, 300, 120, 1920, 1080) == (1758, 500)
    # 在中间不动
    assert c(900, 500, 300, 120, 1920, 1080) == (900, 500)
    # 还没量到大小/屏幕：照原样
    assert c(900, -50, None, None, None, None) == (900, -50)


if __name__ == "__main__":
    test_clamp()
    print("test_bubble_clamp OK")
