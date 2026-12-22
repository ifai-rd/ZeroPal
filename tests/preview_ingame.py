"""按 body.lua 的部件定义做一个粗略 3D 预览（UE 坐标：X 前 Y 右 Z 上；Roll 正值让 +Y 侧向下）。"""
import re, sys, pathlib, numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from lupa import lua54
ROOT = pathlib.Path(__file__).resolve().parents[1]
L = lua54.LuaRuntime()
L.execute(f'package.path=[[{(ROOT/"game-mod/ue4ss/Mods/SpiritPal/Scripts").as_posix()}/?.lua;]]..package.path; _G.FName=function(s) return s end')
B = L.eval('(require("body"))')
cfg = L.eval('(require("config"))')
colors = {"body": (1, .86, .62), "wing": (.55, .92, 1), "accent": (.85, .22, .28), "dark": (.05, .05, .08), "white": (1, .97, .8), "hair": (.10, .16, .26)}
fig = plt.figure(figsize=(8, 4.5), facecolor="#2a2a33")
def roll_m(deg):
    r = np.radians(deg); c, s = np.cos(r), np.sin(r)
    return np.array([[1, 0, 0], [0, c, s], [0, -s, c]])  # +roll: +Y→-Z
for idx, (azim, title) in enumerate([(0, "正面"), (35, "斜侧")]):
    ax = fig.add_subplot(1, 2, idx + 1, projection="3d"); ax.set_facecolor("#2a2a33")
    for part in B.PARTS.values():
        loc = np.array(list(part.loc.values())); sc = np.array(list(part.scale.values())) * 50; roll = list(part.rot.values())[2]
        if part.wing: roll += part.wing * 20 * (1 if part.upper else .75)
        u, v = np.mgrid[0:2*np.pi:24j, 0:np.pi:14j]
        if part.mesh == "sphere":
            pts = np.stack([np.cos(u)*np.sin(v), np.sin(u)*np.sin(v), np.cos(v)])
        elif part.mesh == "cone":
            h = np.linspace(0, 1, 14)[None, :].repeat(24, 0); pts = np.stack([np.cos(u)*(1-h), np.sin(u)*(1-h), h*2-1])
        else:
            h = np.linspace(-1, 1, 14)[None, :].repeat(24, 0); pts = np.stack([np.cos(u), np.sin(u), h])
        pts = pts.reshape(3, -1) * sc[:, None]
        pts = roll_m(roll) @ pts + loc[:, None]
        X, Y, Z = [p.reshape(24, 14) for p in pts]
        ax.plot_surface(X, Y, Z, color=colors[part.color], alpha=.45 if part.wing else 1, linewidth=0, shade=True)
    ax.view_init(elev=8, azim=azim); ax.set_box_aspect((1, 1, 1))
    for a in (ax.set_xlim, ax.set_ylim): a(-22, 22)
    ax.set_zlim(-24, 26); ax.axis("off"); ax.set_title(title, color="w", fontname="Noto Sans CJK JP")
plt.tight_layout(); out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/ingame.png"; plt.savefig(out, dpi=110, facecolor=fig.get_facecolor()); print(out)
