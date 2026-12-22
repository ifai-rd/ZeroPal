"""战报图：退出游戏时（或托盘菜单“生成战报图”）画一张能直接发朋友圈 / B 站动态的竖图。

内容全是本地记账的真实数字：这次玩了多久、死了几次、打过哪些 Boss、累计死亡、江湖称号，加上她那句小结。
图片只存在本机（默认 图片\\零伴战报），不上传。
"""
from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

log = logging.getLogger("spiritpal")

W, H = 1080, 1440
INK = (14, 14, 17)
PANEL = (24, 24, 29)
BONE = (235, 228, 210)
MUTED = (143, 136, 120)
RED = (196, 30, 42)
GOLD = (201, 164, 92)

FONT_CANDIDATES = [
    "C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]


def _font(size: int):
    from PIL import ImageFont
    for f in FONT_CANDIDATES:
        if os.path.exists(f):
            try:
                return ImageFont.truetype(f, size)
            except OSError:
                continue
    return ImageFont.load_default()


def default_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("USERPROFILE", Path.home())) / "Pictures"
    else:
        base = Path.home() / "Pictures"
    return base / "零伴战报"


NO_LINE_START = set("，。！？、；：”’）》」』…—,.!?;:)")


def _wrap(draw, text: str, font, width: int) -> list[str]:
    lines, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=font) > width:
            if ch in NO_LINE_START and cur:
                # 标点不放行首：把上一行最后一个字带下来（实测“。”和“”一起单独掉到第二行）
                lines.append(cur[:-1])
                cur = cur[-1] + ch
            else:
                lines.append(cur)
                cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def _emblem(size: int = 380):
    """战报右上角的固定大徽记：金色双圈 + 朱砂方印“零伴”。

    以前这里画的是角色配置里的形象图，换了精细模型 / 简单模型以后画出来对不上、看着怪，
    固定徽记。先按 3 倍大画再缩小，边缘更顺。
    """
    import math
    from PIL import Image, ImageDraw

    k = 3
    S = size * k
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = S / 2
    # 外圈：粗金圈 + 细金圈，中间一圈刻度
    r1, r2 = S * 0.48, S * 0.44
    d.ellipse([c - r1, c - r1, c + r1, c + r1], outline=GOLD, width=5 * k)
    d.ellipse([c - r2, c - r2, c + r2, c + r2], outline=GOLD, width=2 * k)
    for i in range(72):
        a = 2 * math.pi * i / 72
        ro, ri = S * 0.425, S * (0.40 if i % 6 == 0 else 0.412)
        d.line([c + ro * math.cos(a), c + ro * math.sin(a), c + ri * math.cos(a), c + ri * math.sin(a)],
               fill=GOLD if i % 6 == 0 else MUTED, width=(2 if i % 6 == 0 else 1) * k)
    # 朱砂方印：稍微歪一点，像盖上去的
    seal = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(seal)
    h = S * 0.27
    sd.rounded_rectangle([c - h, c - h, c + h, c + h], radius=int(S * 0.035), fill=RED)
    g = S * 0.02
    sd.rounded_rectangle([c - h + g, c - h + g, c + h - g, c + h - g], radius=int(S * 0.025),
                         outline=BONE, width=2 * k)
    f = _font(int(S * 0.2))
    for i, ch in enumerate("零伴"):
        cy = c + (i - 0.5) * S * 0.23
        sd.text((c, cy), ch, font=f, fill=BONE, anchor="mm")
    seal = seal.rotate(-6, resample=Image.BICUBIC, center=(c, c))
    im.alpha_composite(seal)
    # 下方小字
    d = ImageDraw.Draw(im)
    d.text((c, S * 0.855), "ZEROPAL", font=_font(int(S * 0.045)), fill=GOLD, anchor="mm")
    return im.resize((size, size), Image.LANCZOS)


def make_card(name: str, call: str, session: dict, memory: dict, line: str = "",
              out_dir: Path | None = None) -> Path:
    """画战报图并保存，返回文件路径。右上角是固定的“零伴”徽记，不再画角色形象。"""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (W, H), INK)
    d = ImageDraw.Draw(img)
    # 顶部朱砂笔触 + 大标题
    d.rectangle([0, 0, W, 10], fill=RED)
    d.text((72, 70), "零伴战报", font=_font(76), fill=BONE)
    d.text((76, 170), time.strftime("%Y.%m.%d") + f" · {name} 记录", font=_font(30), fill=MUTED)
    # 固定徽记（不随角色 / 模型变）
    em = _emblem(380)
    img.paste(em, (W - 72 - 380, 40), em)
    # 三个大数字
    y = 450
    stats = [(f"{session.get('minutes', 0)}", "分钟"), (f"{session.get('deaths', 0)}", "本次阵亡"),
             (f"{memory.get('total_deaths', 0)}", "累计阵亡")]
    cw = (W - 144) // 3
    for i, (num, lab) in enumerate(stats):
        x = 72 + i * cw
        d.rectangle([x, y, x + cw - 24, y + 200], fill=PANEL)
        d.rectangle([x, y, x + 6, y + 200], fill=RED if i == 1 else GOLD)
        d.text((x + 34, y + 26), num, font=_font(92), fill=BONE)
        d.text((x + 38, y + 146), lab, font=_font(30), fill=MUTED)
    # Boss
    y = 700
    d.text((72, y), "今日 Boss", font=_font(36), fill=GOLD)
    beaten = session.get("beaten") or "没有"
    met = session.get("met") or "没有"
    blog = memory.get("boss_log", {}) or {}
    rows = []
    for b in [x for x in str(met).split("、") if x and x != "没有"][:4]:
        r = blog.get(b, {})
        ok = r.get("beaten_at")
        rows.append(f"{'【已过】' if ok else '【未过】'}{b} · 挑战 {r.get('attempts', 0)} 次 · 死 {r.get('deaths', 0)} 次"
                    + (f" · 第 {ok} 次打过" if ok else ""))
    if not rows:
        rows = [f"打过：{beaten}"]
    for i, t in enumerate(rows):
        d.text((72, y + 60 + i * 52), t, font=_font(34), fill=BONE)
    # 称号
    y = y + 60 + len(rows) * 52 + 50
    titles = [t["name"] for t in (memory.get("titles") or [])][-6:]
    d.text((72, y), "江湖称号", font=_font(36), fill=GOLD)
    x = 72
    yy = y + 64
    for t in titles or ["暂无，多死几次就有了"]:
        f = _font(32)
        tw = int(d.textlength(t, font=f)) + 44
        if x + tw > W - 72:
            x, yy = 72, yy + 70
        d.rounded_rectangle([x, yy, x + tw, yy + 54], radius=27, outline=RED if titles else MUTED, width=3)
        d.text((x + 22, yy + 8), t, font=f, fill=BONE if titles else MUTED)
        x += tw + 16
    # 她的一句话
    y = max(yy + 110, 1060)
    d.rectangle([72, y, W - 72, y + 190], fill=PANEL)
    f = _font(36)
    said = (line or f"{call}今天辛苦了。").strip()
    for i, ln in enumerate(_wrap(d, f"「{said}」", f, W - 220)[:3]):
        d.text((110, y + 26 + i * 48), ln, font=f, fill=BONE)
    d.text((W - 72 - 420, H - 60), "零伴 ZeroPal · AI 陪伴精灵", font=_font(24), fill=MUTED)

    out = Path(out_dir) if out_dir else default_dir()
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"战报_{time.strftime('%Y%m%d_%H%M%S')}.png"
    img.save(path)
    log.info("战报图已保存：%s", path)
    return path
