"""事件台词的质检：数字不许乱报、不许和最近说过的撞车、布尔字段由程序先下结论。

实机实测发现 4B 小模型的三个毛病：
1. 乱报数字：真实死 3 次，她说“第七次”；站着发呆，她说“第九次死亡记录”。
2. 读不懂“是/否”字段：残血及时喝药，她吐槽“浪费”。
3. 同一个事件两次输出一字不差，几乎每句都用同一个口头禅开头。
这里的函数都是纯计算，方便单独测试。
"""
from __future__ import annotations

import re

CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
CN_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000}
NUM = r"[0-9零〇一二两三四五六七八九十百千万]+(?:\.[0-9]+)?"
# 只抓“像在报数”的地方：第 N、N 次 / 回 / 米 / 分钟……；“一起”“一下子”“万一”这种不算
COUNT_RE = re.compile(rf"第\s*({NUM})|({NUM})\s*(?:次|回|米|分钟|分|小时|个小时|天|%|％|成|条|层|秒|个|只|下|刀|瓶|级|年|的血|血|点血|滴血|口血|圈|遍|趟|招|拳|剑|步|瓶药)")


def cn2int(s: str) -> int | None:
    s = s.strip()
    if not s:
        return None
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", s):
        return int(float(s))
    total, section, num = 0, 0, 0
    for ch in s:
        if ch in CN_DIGITS:
            num = CN_DIGITS[ch]
        elif ch in CN_UNITS:
            unit = CN_UNITS[ch]
            if unit == 10000:
                total += (section + num) * unit
                section, num = 0, 0
            else:
                section += (num or 1) * unit
                num = 0
        else:
            return None
    return total + section + num


def numbers_in(text: str) -> list[int]:
    out = []
    for m in COUNT_RE.finditer(text):
        v = cn2int(m.group(1) or m.group(2) or "")
        if v is not None:
            out.append(v)
    return out


def allowed_numbers(*sources) -> set[int]:
    """从事件数据、记忆里收集“允许说出口”的数字。0、1 总是允许（“一下”“一口药”“第一次”）。"""
    ok = {0, 1}

    def add(v):
        if isinstance(v, bool):
            return
        if isinstance(v, (int, float)):
            ok.add(int(round(v)))
            ok.add(int(v))
            # 比例（0.08 这种）不再换成百分数放行：回放里“残 8%”就是这么漏出来的，血量一律用话说
        elif isinstance(v, str):
            for m in re.finditer(r"[0-9]+(?:\.[0-9]+)?", v):
                ok.add(int(float(m.group())))
        elif isinstance(v, dict):
            for x in v.values():
                add(x)
        elif isinstance(v, (list, tuple, set)):
            for x in v:
                add(x)

    for s in sources:
        add(s)
    return ok


# “八分血”“三成血”“两层血”：我们从不把血量比例给模型，这种说法一定是编的（实测 bossHpRatio 0.08 → “八分血”）
HP_FRACTION_RE = re.compile(rf"({NUM})\s*(?:分|成|层)\s*(?:的)?血")


def bad_numbers(text: str, ok: set[int]) -> list[int]:
    bad = [n for n in numbers_in(text) if n not in ok]
    for m in HP_FRACTION_RE.finditer(text):
        v = cn2int(m.group(1))
        if v is not None and v not in bad:
            bad.append(v)
    return bad


# 死了还说“再赢一次”：意思反了。我们自己给的“差一点点就赢了”这类说法放行
WIN_RE = re.compile(r"赢|胜利|打过了|过关")
NEAR_WIN_RE = re.compile(r"差(?:一)?点(?:点|儿)?(?:就)?(?:赢|打过|过关)")


# 实玩 1 小时（找话题 99 句）：同几个主题翻来覆去说。按关键词归成主题，10 分钟内同一主题只说一次
THEMES = {
    "死亡次数": r"零死亡|没死过|一次没死|一次都没死|不死|死了几次|死亡次数",
    "Boss 档案": r"档案",
    "打法技巧": r"贪刀|前摇|留着药|药留着|省着药|看准",
    "自夸": r"说书人|本萤可是|本喵可是|江湖第一|天下第一",
}
_THEME_RES = {k: re.compile(v) for k, v in THEMES.items()}
# 实玩：没打架也说“刚才那一拳打得真帅”“上次你被怪物追得满地图乱飞”
FAKE_RECENT_RE = re.compile(r"(?:刚才|刚刚|方才|上次|上回)[^，。！？,.!?]{0,8}(?:打|拳|刀|剑|招|躲|闪|砍|追|怪|通关|赢|杀)")
# 夹英文（“咱们可是 undefeated 的无敌传说”）。游戏里常说的几个词放行
ENGLISH_RE = re.compile(r"[A-Za-z]{3,}")
ENGLISH_OK = {"boss", "buff", "debuff", "npc", "combo", "bgm", "cos"}


# 回放第 3 轮：满血说“看你这残血模样”、Boss 不在了还说“Boss 血条快见底”
LOW_HP_RE = re.compile(r"残血|血见底|快见底|渣血|一丝血|没血了|血不多|血快空|空血|丝血")
CLAUSE_RE = re.compile(r"[，。！？,.!?；;…]+")


# 回放第 4、5 轮：开场说“恭喜零伤通关”；玩了 6 分钟说“这半小时”；玩了 9 分钟说“六刻钟”
OPENING_FAKE_RE = re.compile(r"通关|恭喜|零伤|打赢|打过了")
HOURS_RE = re.compile(r"半(?:个)?小时|[一两二三几]+(?:个)?(?:多)?(?:小时|钟头)|一整天|[一两二三四五六七八九十几]+刻钟?|一炷香|一个时辰|半个时辰")


def _phrase_minutes(p: str) -> float:
    """“半小时 / 两个多小时 / 六刻钟 / 一炷香 / 一个时辰”大约是几分钟。"""
    if "时辰" in p:
        return 60 if "半" in p else 120
    if "炷香" in p:
        return 30
    if "刻" in p:
        return 15 * (cn2int(re.sub(r"刻钟?", "", p).replace("几", "三")) or 1)
    if p.startswith("半"):
        return 30
    if "天" in p:
        return 600
    return 60 * (cn2int(re.match(r"[一两二三几]+", p).group().replace("几", "三")) or 1)


# 回放第 6 轮：零死亡时说“死而复生？”“这才三分钟就躺了？”
FAKE_DEATH_RE = re.compile(r"躺了|又躺|躺下|死而复生|复活|又死|死了|挂了|阵亡|倒地|才死")
# 说死了几次：“躺了仨次”“死了 3 回”“3 次都倒在…”（回放：只死了 1 次，她说“躺了仨次”）
_N = r"([0-9]+|[零一二两俩仨三四五六七八九十百]+)"
DEATH_COUNT_RE = re.compile(r"(?:躺|死|挂|倒|跪|扑街|阵亡)[了过]?(?:整整|足足|好|都)?\s*" + _N + r"\s*[次回遍下]"
                            r"|第\s*" + _N + r"\s*[次回](?:躺|死|挂|倒|扑街|阵亡)"
                            r"|" + _N + r"\s*[次回](?:了)?(?:都)?(?:躺|死|挂|倒在|扑街|阵亡)")


def death_counts(text: str) -> list[int]:
    out = []
    for m in DEATH_COUNT_RE.finditer(text):
        g = next(x for x in m.groups() if x)
        n = cn2int(g.replace("俩", "两").replace("仨", "三"))
        if n is not None:
            out.append(n)
    return out


def themes_of(text: str) -> list[str]:
    return [k for k, r in _THEME_RES.items() if r.search(text or "")]


def english_words(text: str) -> list[str]:
    return [w for w in ENGLISH_RE.findall(text or "") if w.lower() not in ENGLISH_OK]


def wrong_mood(kind: str, ev: dict, text: str) -> str:
    """台词和事实对不上就返回原因：死了说赢、没打架编“刚才打得帅”、主题刚聊过、夹英文。"""
    died = kind in ("player_died", "player_respawned") or (kind == "boss_gone" and ev.get("playerDead"))
    if died and WIN_RE.search(NEAR_WIN_RE.sub("", text)):
        return "他刚死了，没打赢，别说“赢”"
    if ev.get("_calm") and FAKE_RECENT_RE.search(text):
        return "最近根本没打架，别编刚才或以前发生的事"
    used = set(ev.get("_themes") or [])
    for th in themes_of(text):
        if th in used:
            return f"“{th}”这个话题刚聊过，换个别的"
    if kind == "session_start" and OPENING_FAKE_RE.search(text):
        return "刚进游戏，什么都还没打，别说通关、恭喜"
    mins = ev.get("_minutes")
    if mins is not None:
        m = HOURS_RE.search(text)
        if m and mins < _phrase_minutes(m.group()) * 0.8:
            return f"这局才玩了 {mins} 分钟，别说“{m.group()}”"
    if ev.get("_deaths") == 0 and kind not in ("player_died", "player_respawned") and FAKE_DEATH_RE.search(text):
        return "这局他一次都没死过，别说躺了、复活"
    if ev.get("_deaths") is not None:
        ok = {int(ev["_deaths"]), int(ev.get("_total_deaths") or -1), int(ev.get("deaths") or -1)}
        wrong = [n for n in death_counts(text) if n not in ok]
        if wrong:
            return f"这局死了 {ev['_deaths']} 次，别说成 {wrong[0]} 次"
    if kind == "ambient" and "听说" in text:
        return "别用“听说”编传闻，只说眼前的事"
    hp, boss, names = ev.get("_hp"), ev.get("_boss") or "", ev.get("_boss_names") or []
    for cl in CLAUSE_RE.split(text):
        if not LOW_HP_RE.search(cl):
            continue
        named = [b for b in names if b and b in cl] or (["Boss"] if "boss" in cl.lower() else [])
        if named and not boss:
            return "现在没有 Boss 在场，别说 Boss 快没血了"
        if hp is not None and hp >= 0.6 and not named:
            return f"他现在血量 {round(hp * 100)}%，不是残血"
    eng = english_words(text)
    if eng:
        return f"夹了英文“{eng[0]}”，全用中文说"
    return ""


def _core(text: str) -> str:
    return re.sub(r"[\W_]+", "", re.sub(r"^\s*[【\[][^】\]]{1,4}[】\]]", "", text or ""))


def is_repeat(text: str, recent: list[str]) -> str:
    """和最近说过的撞车就返回原因，否则返回空字符串。"""
    c = _core(text)
    if not c:
        return "空的"
    for r in recent[-20:]:
        if _core(r) == c:
            return "和之前说过的一字不差"
    head = c[:3]
    if len(head) == 3 and any(_core(r)[:3] == head for r in recent[-5:]):
        return f"开头“{head}”最近刚用过"
    return ""


def event_facts(kind: str, ev: dict) -> str:
    """把小模型容易读反的“是/否”字段，先由程序下结论，写成一句不容商量的话。"""
    if kind == "healed":
        if ev.get("wasted"):
            return "【结论】他血本来就是满的（八成以上）还喝药：吐槽他浪费药。"
        if ev.get("wasLow"):
            return "【结论】他是残血时喝的药，喝得很及时：夸他一句。千万别说浪费。"
        return "【结论】他中途补了一口血：随口点评一句，别说浪费，也别夸成救命。"
    if kind == "boss_gone":
        if ev.get("playerDead"):
            return "【结论】他死了，Boss 没打过。别说打赢了。"
        if ev.get("likelyDefeated"):
            return "【结论】Boss 被他打败了：祝贺他。"
        return "【结论】Boss 的血条不见了，不确定打没打过：别说打赢了，也别说输了。"
    if kind == "boss_appeared":
        return "【结论】这是第一次遇到这个 Boss。" if ev.get("firstTime") else ""
    if kind == "session_end":
        beaten = ev.get("beaten")
        if beaten and beaten != "没有":
            return f"【结论】今天他打败了 {beaten}，这是好事：小结里一定要夸这一点，别说成没打过或者黑历史。"
        return "【结论】今天一个 Boss 都没打败。"
    if kind == "idle_long":
        stage = int(ev.get("stage") or 1)
        if stage == 1:
            return "【结论】他只是站着没动，没有死。别提死亡次数。随便找个话题跟他聊。"
        if stage == 2:
            return ("【结论】他已经站了一分钟没动，没有死。催他干正事：比如去找下一个存档点、去打还没打过的 Boss，"
                    "或者问他要不要你帮忙查攻略。别编具体地点。")
        return "【结论】他三分钟没动了，多半离开电脑了。说一句等他回来的话，或者劝他歇会儿、喝口水。"
    if kind == "combat_end":
        return ("【结论】这一阵打斗停了，他活着，没死。别说他死了。这不代表打赢了 Boss："
                "没收到“Boss 被打败”的事件，不准说打赢了 Boss、通关了，也不准说打赌的输赢。")
    if kind == "session_start" and not ev.get("total_deaths_known", True):
        return ""
    return ""


# 空闲时先备好的台词（零延迟）：这些事件发生得快、画面一闪而过，等 AI 想好就晚了。
# 键 → 给 AI 的通用描述（不带任何具体数字，所以备好的台词什么时候念都对）
POOL_DESC = {
    "big_hit": "{call}刚被敌人一下打掉一大截血。",
    "fell": "{call}刚从高处掉下去了（没摔死）。",
    "stuck": "{call}推着往前走，人却卡在原地，八成在对着墙跑。",
    "combat_end": "一阵打斗刚停下，{call}还活着（不代表打赢了 Boss，别说打赢、通关、赌赢赌输）。",
    "player_respawned": "{call}刚复活，准备再上。",
    "map_changed": "{call}刚到了一个新地方，不知道这里叫什么。",
    "healed:wasted": "{call}血本来是满的还喝药。吐槽他浪费药。",
    "healed:timely": "{call}残血时喝了药，喝得很及时。夸他一句，别说浪费。",
}
POOL_SIZE = 3


def pool_key(kind: str, ev: dict) -> str | None:
    if kind == "healed":
        if ev.get("wasted"):
            return "healed:wasted"
        if ev.get("wasLow"):
            return "healed:timely"
        return None
    if kind == "big_hit" and ev.get("boss"):
        return None  # Boss 战里被打懵，带上 Boss 名字更有戏，现想
    return kind if kind in POOL_DESC else None
