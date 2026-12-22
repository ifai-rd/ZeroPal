"""快捷开关：右键右下角头像、托盘菜单和设置页共用同一套。

存在 config.local.toml 的 [quick] 里（话多少写进 [banter]），头顶对话框写进游戏的 settings.txt（ShowBubble），
游戏每 2 秒读一次，不用重启。这里不碰界面，方便测试。"""
from __future__ import annotations

SPEEDS = {"slow": 0.85, "normal": 1.0, "fast": 1.2}
SPEED_NAMES = {"slow": "慢", "normal": "正常", "fast": "快"}

# 话多少：多久没说话就找话（秒）、话痨程度
CHATTY = {
    "quiet": {"quiet_seconds": 90, "chattiness": 0.4},
    "normal": {"quiet_seconds": 35, "chattiness": 0.8},
    "chatty": {"quiet_seconds": 20, "chattiness": 1.0},
}
CHATTY_NAMES = {"quiet": "安静", "normal": "正常", "chatty": "话痨"}

QUICK_DEFAULTS = {"subtitles": True, "voice": True, "speed": "normal", "avatar": True}


def quick_values(cfg: dict) -> dict:
    q = dict(QUICK_DEFAULTS)
    q.update({k: v for k, v in (cfg.get("quick") or {}).items() if k in QUICK_DEFAULTS})
    if q["speed"] not in SPEEDS:
        q["speed"] = "normal"
    return q


def chatty_level(banter: dict) -> str:
    """从 [banter] 猜现在是哪一档（手动改过的数字按最接近的算）。"""
    qs = float((banter or {}).get("quiet_seconds", 35) or 0)
    if qs <= 0:
        return "quiet"
    return min(CHATTY, key=lambda k: abs(CHATTY[k]["quiet_seconds"] - qs))


def speed_mul(cfg: dict) -> float:
    return SPEEDS[quick_values(cfg)["speed"]]


def set_speed_mul(tts, mul: float):
    """在不重建语音引擎的情况下改语速。各引擎记语速的字段不一样。"""
    if tts is None:
        return
    if hasattr(tts, "speed"):
        if not hasattr(tts, "_base_speed"):
            tts._base_speed = float(tts.speed)
        tts.speed = tts._base_speed * mul
    if hasattr(tts, "length_scale"):
        if not hasattr(tts, "_base_length_scale"):
            tts._base_length_scale = float(tts.length_scale)
        tts.length_scale = tts._base_length_scale / mul
    sub = getattr(tts, "_kokoro", None)   # 宵宫在安静时段退回 Kokoro，也跟着变
    if sub is not None:
        set_speed_mul(sub, mul)


class QuickSettings:
    """读写快捷开关。make_store() 返回一个 SettingsStore（测试时可以换成假的）。
    每次读写都重新读一遍文件：设置页可能刚改过 config.local.toml，不能拿旧的覆盖回去。"""

    def __init__(self, make_store):
        self.make_store = make_store
        self.store = make_store()

    # ---- 读
    def values(self) -> dict:
        self.store = self.make_store()
        q = quick_values(self.store.cfg)
        q["chatty"] = chatty_level(self.store.cfg.get("banter") or {})
        try:
            q["bubble"] = bool(self.store.load_game().get("ShowBubble", True))
        except Exception:  # noqa: BLE001
            q["bubble"] = True
        return q

    # ---- 写（每次都马上存盘）
    def set(self, key: str, value) -> str:
        """改一项，返回给玩家看的一句提示，比如“头顶对话框：关”。"""
        self.store = self.make_store()
        if key == "bubble":
            vals = self.store.load_game()
            vals["ShowBubble"] = bool(value)
            self.store.save_game(vals)
            return f"头顶对话框：{'开' if value else '关'}"
        if key == "chatty":
            for k, v in CHATTY[value].items():
                self.store.set(f"banter.{k}", v)
            self.store.save_app()
            return f"话多少：{CHATTY_NAMES[value]}"
        if key not in QUICK_DEFAULTS:
            raise KeyError(key)
        if key == "speed" and value not in SPEEDS:
            raise ValueError(value)
        self.store.set(f"quick.{key}", value)
        self.store.save_app()
        if key == "speed":
            return f"语速：{SPEED_NAMES[value]}"
        name = {"subtitles": "头像字幕", "voice": "声音", "avatar": "头像"}[key]
        return f"{name}：{'开' if value else '关'}"

    def toggle(self, key: str) -> str:
        return self.set(key, not self.values()[key])

    # ---- 她自己调设置（self_tune）用：按 self_tune.SETTINGS 里的“存到哪”写
    def set_path(self, where: str, value) -> str:
        if where.startswith("quick."):
            return self.set(where[6:], value)
        if where == "game.ShowBubble":
            return self.set("bubble", value)
        if where.startswith("banter."):
            self.store = self.make_store()
            self.store.set(where, value)
            self.store.save_app()
            return f"{where[7:]}：{value}"
        raise KeyError(where)

    def tune_values(self) -> dict:
        """给她看的当前值（名字和 self_tune.SETTINGS 一致）。"""
        q = self.values()
        b = self.store.cfg.get("banter") or {}
        return {"语速": q["speed"], "声音": q["voice"], "头像字幕": q["subtitles"], "头顶字幕": q["bubble"],
                "话多少": b.get("chattiness"), "找话间隔": b.get("quiet_seconds"), "嘴毒": b.get("roast")}
