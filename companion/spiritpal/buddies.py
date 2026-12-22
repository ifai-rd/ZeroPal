"""精细模型（虚幻打包的模型）清单：设置页“形象 → 精细模型”里展示的成品。

两种模型：
- 简单模型：几个小方块、球拼的形象（阿萤、纸鹤……），或设置页导入的 3D 模型。文件是 .skin，见 skins.py。
- 精细模型：Blender 绑真骨骼、虚幻打包成 ~mods 三件套（zzz_ZeroPal_<名字>_P.pak/.utoc/.ucas），
  游戏里写 BuddyAsset=<名字> 就用它。动作更柔和，会眨眼、说话张嘴。

这里只列“成品”（在游戏里验收过的）。
新做好一只：在 FINE_BUDDIES 里加一行，缩略图放 buddy_thumbs/<id>.jpg（320×320）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

THUMB_DIR = Path(__file__).resolve().parent / "buddy_thumbs"


@dataclass(frozen=True)
class FineBuddy:
    asset: str        # 打包时的名字，写进 settings.txt 的 BuddyAsset
    name: str         # 设置页显示的名字
    sub: str          # 一句话介绍（鼠标停上去显示）

    @property
    def thumb(self) -> Path:
        return THUMB_DIR / f"{self.asset.lower()}.jpg"


FINE_BUDDIES: list[FineBuddy] = [
    FineBuddy("Aurelia", "奥瑞莉", "双马尾小女王，白金裙子。第一位人形角色"),
    FineBuddy("Velissea", "薇莉瑟", "酒红领结、深色裙子的少女，会说话张嘴、比划手势"),
    FineBuddy("Yolumo", "Yolumo", "圆滚滚的小黄怪，头顶小螺旋桨，会打瞌睡冒鼻涕泡"),
]

# 打包产物：<游戏>\ProjectPBZ\Content\Paks\~mods\zzz_ZeroPal_<名字>_P.pak。只认模型包本身，
# AureliaR53S80 这类分档贴图包名字不一样，不算
_PAK = re.compile(r"^zzz_ZeroPal_([A-Za-z0-9]+)", re.I)


def game_root(mod_dir: Path | None) -> Path | None:
    """从 mod 目录（…/ue4ss/Mods/SpiritPal）往上找游戏根目录（有 ProjectPBZ 的那层）。"""
    if not mod_dir:
        return None
    for p in [mod_dir, *mod_dir.parents]:
        if (p / "ProjectPBZ").is_dir():
            return p
        if p.name == "ProjectPBZ":
            return p.parent
    return None


def mods_dir(mod_dir: Path | None) -> Path | None:
    g = game_root(mod_dir)
    return (g / "ProjectPBZ" / "Content" / "Paks" / "~mods") if g else None


def installed(mod_dir: Path | None) -> set[str] | None:
    """~mods 里装了哪些精细模型（小写名字）。找不到游戏目录返回 None（不知道装没装）。"""
    d = mods_dir(mod_dir)
    if d is None:
        return None
    out = set()
    if d.is_dir():
        for f in d.iterdir():
            m = _PAK.match(f.name)
            if m and f.suffix.lower() == ".pak":
                out.add(m.group(1).lower())
    return out


def is_installed(buddy: FineBuddy, have: set[str] | None) -> bool | None:
    if have is None:
        return None
    return buddy.asset.lower() in have


_CFG_BUDDY = re.compile(r'^\s*BuddyAsset\s*=\s*"([^"]*)"', re.M)


def current_asset(game: dict, mod_dir: Path | None) -> str:
    """游戏现在用哪个精细模型：settings.txt 的 BuddyAsset 优先，没写就看 config.lua；"" 表示用简单模型。"""
    v = game.get("BuddyAsset")
    if v is None and mod_dir:
        try:
            m = _CFG_BUDDY.search((mod_dir / "Scripts" / "config.lua").read_text(encoding="utf-8", errors="ignore"))
            v = m.group(1) if m else ""
        except OSError:
            v = ""
    v = (v or "").strip()
    if v.lower() == "none":
        return ""
    # 完整路径 /Game/ZeroPal/Aurelia/SK_Aurelia.SK_Aurelia → Aurelia
    m = re.search(r"SK_([A-Za-z0-9_]+)$", v)
    return m.group(1) if m else v


def find(asset: str) -> FineBuddy | None:
    a = (asset or "").lower()
    for p in FINE_BUDDIES:
        if p.asset.lower() == a:
            return p
    return None
