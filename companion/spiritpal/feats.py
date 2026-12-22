"""江湖称号：按玩家的糗事和高光自动封号，她会当场宣布，还会记在战报里。

只用游戏事件记账，不读额外的游戏数据（不增加 mod 每帧的引擎调用）。
称号存在角色的记忆文件里（memory_<角色>.json 的 feats / titles），换角色时跟着死亡数一起带过去。
"""
from __future__ import annotations

import time

# (编号, 称号, 计数器, 门槛, 原因)。计数器在 observe() 里按事件累加
TITLES = [
    ("fall_death", "轻功大师", "fall_deaths", 3, "从高处摔死了 {n} 次"),
    ("freefall", "自由落体爱好者", "falls", 10, "从高处掉下去 {n} 次还活着"),
    ("potion", "药罐子", "wasted_heals", 3, "满血还喝药 {n} 次"),
    ("wall", "撞墙侠", "stuck", 5, "对着墙跑了 {n} 回"),
    ("lost", "路痴", "wander", 3, "原地绕圈迷路 {n} 回"),
    ("edge", "命悬一线", "clutch_heals", 3, "血不到一成时喝药救回来 {n} 次"),
    ("deaths50", "死去活来", "total_deaths", 50, "累计死了 {n} 次"),
    ("deaths200", "阎王殿常客", "total_deaths", 200, "累计死了 {n} 次"),
    ("grind", "十年磨一剑", "grind_wins", 1, "在一个 Boss 手里死了十次以上，最后还是打过了"),
    ("clean", "一命通关", "first_try_wins", 1, "第一次挑战就打过了 Boss"),
]


class Feats:
    def __init__(self, memory_data: dict):
        self.mem = memory_data

    @property
    def counters(self) -> dict:
        return self.mem.setdefault("feats", {})

    @property
    def titles(self) -> list[dict]:
        return self.mem.setdefault("titles", [])

    def title_names(self) -> list[str]:
        return [t["name"] for t in self.titles]

    def _bump(self, key: str, n: int = 1):
        self.counters[key] = self.counters.get(key, 0) + n

    def observe(self, kind: str, ev: dict) -> list[dict]:
        """吃一个游戏事件，返回这次新拿到的称号（一般是空列表）。"""
        rec = ev.get("_rec") or {}
        if kind == "player_died" and ev.get("cause") == "fall":
            self._bump("fall_deaths")
        elif kind == "fell":
            self._bump("falls")
        elif kind == "healed":
            if ev.get("wasted"):
                self._bump("wasted_heals")
            try:
                if ev.get("wasLow") and float(ev.get("from", 100)) <= 10:
                    self._bump("clutch_heals")
            except (TypeError, ValueError):
                pass
        elif kind == "stuck":
            self._bump("stuck")
        elif kind == "wander":
            self._bump("wander")
        elif kind == "boss_gone" and ev.get("likelyDefeated") and rec.get("beaten_at"):
            if rec.get("deaths", 0) >= 10:
                self._bump("grind_wins")
            if rec.get("beaten_at") == 1 and rec.get("deaths", 0) == 0:
                self._bump("first_try_wins")
        self.counters["total_deaths"] = int(self.mem.get("total_deaths", 0))
        return self._check(ev)

    def _check(self, ev: dict) -> list[dict]:
        have = {t["id"] for t in self.titles}
        new = []
        for tid, name, key, need, why in TITLES:
            n = self.counters.get(key, 0)
            if tid not in have and n >= need:
                t = {"id": tid, "name": name, "why": why.format(n=n), "date": time.strftime("%Y-%m-%d")}
                self.titles.append(t)
                new.append(t)
        # 在同一个 Boss 手里死满 10 次：专属称号“XX 的老熟人”
        rec, boss = ev.get("_rec") or {}, ev.get("boss")
        if boss and rec.get("deaths", 0) >= 10 and not rec.get("beaten_at"):
            tid = f"regular:{boss}"
            if tid not in have:
                t = {"id": tid, "name": f"{boss}的老熟人", "why": f"在 {boss} 手里死了 {rec['deaths']} 次",
                     "date": time.strftime("%Y-%m-%d")}
                self.titles.append(t)
                new.append(t)
        return new
