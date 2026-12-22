"""GPT-SoVITS 的声音，每个角色在设置页挑一个。一个声音 = 一段参考录音，外加可选的一对 .ckpt/.pth 权重
（没写权重就用 GPT-SoVITS 自带的底模，照参考录音的声音念）。

自带的两个在 companion/voices/，自己的声音包放在 companion/my_voices/gsv/ 下面，一个包一个文件夹，里面一份 voices.json：
    {"voices": [{"id": "myvoice", "name": "我的声音",
                 "gpt_weights": "GPT_weights/myvoice-e15.ckpt",
                 "sovits_weights": "SoVITS_weights/myvoice_e8_s576.pth",
                 "ref_audio": "ref_audios/myvoice.wav", "ref_text": "参考录音里说的话", "ref_lang": "zh"}]}
也可以直接写成列表 [{...}]，不带外面的 {"voices": ...}。
路径可以是相对 voices.json 的，也可以是绝对路径。声音包不进仓库（my_voices 被 gitignore）。
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("spiritpal.gsv_voices")

GSV_DIR = "my_voices/gsv"
BUILTIN_DIR = "voices"      # 自带的声音，只有参考录音，随项目一起发。来源见 voices/README.md


def voices_folder(cfg: dict | None = None) -> Path:
    from .config import APP_DIR

    p = Path((cfg or {}).get("voices_dir") or GSV_DIR)
    return p if p.is_absolute() else APP_DIR / p


def all_voices(cfg: dict | None = None) -> list[dict]:
    """自己放的声音包 + 自带的。id 相同时用自己放的。"""
    from .config import APP_DIR

    mine = load_voices(voices_folder(cfg))
    have = {v["id"] for v in mine}
    # 覆盖更新会留下旧版的声音文件夹，缺文件的不列出来
    builtin = [v for v in load_voices(APP_DIR / BUILTIN_DIR) if v["id"] not in have and not v["problem"]]
    for v in builtin:
        v["builtin"] = True
    return builtin + mine


def _abs(base: Path, p: str) -> str:
    if not p:
        return ""
    q = Path(p)
    return str(q if q.is_absolute() else (base / q).resolve())


def load_voices(folder: Path) -> list[dict]:
    """读文件夹里所有 voices.json（本层和下一层），返回声音列表；路径都换成绝对路径，
    每个声音带 problem 字段：空 = 能用，否则是不能用的原因（文件缺、参考文本没填）。id 重复时先读到的为准。"""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    files = sorted(folder.glob("voices.json")) + sorted(folder.glob("*/voices.json"))
    out, seen = [], set()
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            log.warning("声音包 %s 读不了：%s", f, e)
            continue
        items = data.get("voices", []) if isinstance(data, dict) else data   # 也认直接写成 [ {...} ] 的
        for v in items if isinstance(items, list) else []:
            if not isinstance(v, dict):
                continue
            vid = str(v.get("id") or "").strip()
            if not vid or vid in seen:
                continue
            seen.add(vid)
            d = {"id": vid, "name": str(v.get("name") or vid), "pack": f.parent.name,
                 "gpt_weights": _abs(f.parent, v.get("gpt_weights", "")),
                 "sovits_weights": _abs(f.parent, v.get("sovits_weights", "")),
                 "ref_audio": _abs(f.parent, v.get("ref_audio", "")),
                 "ref_text": str(v.get("ref_text") or "").strip(),
                 "ref_lang": str(v.get("ref_lang") or "zh"),
                 "speed": _speed(v.get("speed"))}   # 这个声音天生偏慢或偏快时用来找平，和角色的语速相乘
            d["problem"] = problem(d)
            out.append(d)
    return out


def _speed(x) -> float:
    try:
        return max(0.5, min(2.0, float(x or 1)))
    except (TypeError, ValueError):
        return 1.0


def problem(v: dict) -> str:
    need = [("ref_audio", "参考录音")]
    if v.get("gpt_weights") or v.get("sovits_weights"):   # 两个都不写 = 用底模
        need = [("gpt_weights", "GPT 权重（.ckpt）"), ("sovits_weights", "SoVITS 权重（.pth）")] + need
    for key, what in need:
        if not v.get(key):
            return f"没写{what}"
        if not Path(v[key]).is_file():
            return f"找不到{what}：{v[key]}"
    if not v.get("ref_text"):
        return "voices.json 里没填参考录音说的话（ref_text）"
    return ""


def find_voice(cfg: dict | None, vid: str) -> dict | None:
    for v in all_voices(cfg):
        if v["id"] == vid:
            return v
    return None
