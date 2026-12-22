"""称呼规则：有的角色要求玩家用固定的称呼叫她（比如女王要玩家叫“主人”）。

只有角色性格里勾了“女王性格”才开启；没勾的角色全部按默认处理（人设文件里写了 [address_rule] 也不管）。
勾了以后按人设里的 [address_rule] 来；没写这一段就用一份默认规则（叫主人/女王/陛下/女皇/主子都算）：

    [address_rule]
    required = ["主人", "女王"]   # 玩家说话里带这些词之一才算叫对（“女王大人”里有“女王”，也算）
    warn_lines = ["【生气】你叫我什么？"]       # 没叫时先嘟囔其中一句，然后照常回答
    strike = "你在罢工：……"                     # 罢工期间的语气指示
    recover = "他服软了：先说“哼，早这么乖不就好了。”……"   # 叫回来以后第一句的指示
    still_strike = "他叫了，但还在顶嘴：……"     # 叫了却在顶嘴时的指示（继续罢工）
    defiance = ["凭什么", "偏不"]               # 带这些词算顶嘴
    sound_alike = { "主人" = ["竹人"] }        # 语音识别常听错的写法，也算叫对

“无论如何唤醒它，都会有一些规则在挡住，非常不人性化”。所以现在的规矩是：
- 称呼只是性格，不是门槛：没叫就嘟囔一句“你叫我什么？”，**然后照常回答**，从不因为称呼不回答。
- 一段对话只管第一句：三分钟内接着说的、回答她提问的，都不再挑称呼（追问时谁会每句都喊“主人”）。
- 语音识别听错的称呼也算（“你王大人”“竹人”）。
- 只有明着顶嘴（“凭什么叫你主人”“偏不”）才罢工；罢工也只是语气冷、阴阳怪气，问的事照样答。叫一声并服软就恢复。
状态只在这次游戏里有效，重开程序就清零。
"""
from __future__ import annotations

import logging
import re

log = logging.getLogger("spiritpal.address")

# 不放“我不”“不叫”这种太短的：“主人，我不会打这个 Boss”是服软求教，不是顶嘴
# 也不放单个“滚”“就不”：“怎么翻滚”“我就不会打”都会被当成顶嘴。“闭嘴”“烦死了”是让她安静，不是不认她
DEFAULT_DEFIANCE = ["凭什么", "偏不", "就不叫", "我不叫", "我不服", "你算什么", "你算老几", "滚开", "你滚", "滚吧", "滚蛋",
                    "管得着", "少管", "别管我", "爱叫不叫", "才不叫"]

DEFAULT_WARN = ("玩家这句话没有叫你“{word}”，你已经嘟囔过“你叫我什么？”了。别再提称呼，"
                "照常认真回答他这句话（问攻略就给攻略）。")
DEFAULT_STRIKE = ("【你在闹脾气】玩家顶嘴，不肯叫你“{word}”：语气冷淡、阴阳怪气，但他问的事照样回答，"
                  "攻略和提醒照给（你护短，只是嘴上不饶人）。他叫一声“{word}”并服软，你就消气。")
DEFAULT_RECOVER = "玩家刚叫了你“{word}”，服软了：先阴阳一句“哼，早这么乖不就好了。”，再正常回答他。"
DEFAULT_STILL = "玩家虽然叫了你“{word}”，但还在顶嘴：继续冷着脸，嘴上不饶人，但他问的事照样回答。"

# 语音识别常把称呼听错（实机：“女王大人”识别成“你王大人”）。听错成这些也算叫对
DEFAULT_SOUND_ALIKE = {"主人": ["竹人", "煮人", "主仁", "祖人", "朱人"], "女王": ["你王", "吕王", "绿王", "女皇", "旅王"],
                       "陛下": ["必下", "闭下", "璧下"], "主子": ["珠子", "猪子"]}


# 设置页性格标签里的这一项（persona_kit.TRAITS 里同名）
QUEEN_TRAIT = "女王性格"

# 勾了“女王性格”但人设里没写 [address_rule] 时用的规则（和自带女王一样）
DEFAULT_QUEEN_RULE = {
    "required": ["主人", "女王", "陛下", "女皇", "主子"],
    "warn_lines": ["【生气】你叫我什么？", "【平静】嗯？你叫我什么？", "【生气】叫我什么？再说一遍。"],
}


def queen_on(persona) -> bool:
    """角色性格里勾了“女王性格”没有。"""
    try:
        traits = persona.get("traits", default=None) or []
    except Exception:  # noqa: BLE001
        return False
    if isinstance(traits, str):
        traits = [traits]
    return QUEEN_TRAIT in [str(t).strip() for t in traits]


class AddressRule:
    NORMAL, WARNED, STRIKE = "normal", "warned", "strike"

    def __init__(self, data: dict):
        req = data.get("required") or []
        if isinstance(req, str):
            req = [req]
        self.required = [str(w) for w in req if str(w).strip()]
        self.strike_after = max(1, int(data.get("strike_after", 2)))
        self.word = self.required[0] if self.required else ""   # 日志和默认指示里写的称呼
        self.warn_tmpl = data.get("warn") or DEFAULT_WARN
        self.strike_tmpl = data.get("strike") or DEFAULT_STRIKE
        self.recover_tmpl = data.get("recover") or DEFAULT_RECOVER
        self.still_tmpl = data.get("still_strike") or DEFAULT_STILL
        dfy = data.get("defiance")
        self.defiance = [str(w) for w in (dfy if isinstance(dfy, list) else DEFAULT_DEFIANCE)]
        wl = data.get("warn_lines") or ["你叫我什么？"]
        self.warn_lines = [str(x) for x in (wl if isinstance(wl, list) else [wl]) if str(x).strip()]
        alike = dict(DEFAULT_SOUND_ALIKE)
        alike.update({str(k): [str(x) for x in (v if isinstance(v, list) else [v])]
                      for k, v in (data.get("sound_alike") or {}).items()})
        self.sound_alike = {w: alike.get(w, []) for w in self.required}
        self.misses = 0
        self.keep_lines: list[str] = []   # 这一句回答里必须放行的固定台词（服软后的开场白）
        self.state = self.NORMAL

    @classmethod
    def from_persona(cls, persona) -> "AddressRule | None":
        """没勾“女王性格”就没有称呼规则；勾了就用人设里的 [address_rule]，没写用默认的。"""
        if not queen_on(persona):
            return None
        try:
            data = persona.get("address_rule", default=None)
        except Exception:  # noqa: BLE001
            data = None
        if not isinstance(data, dict) or not data.get("required"):
            data = DEFAULT_QUEEN_RULE
        return cls(data)

    @property
    def on_strike(self) -> bool:
        return self.state == self.STRIKE

    def _fmt(self, tmpl: str) -> str:
        try:
            return tmpl.format(word=self.word)
        except (KeyError, IndexError, ValueError):
            return tmpl

    def called_right(self, text: str) -> bool:
        """说话里真的在叫“主人”才算。“我都没喊你主人”“凭什么叫你主人”“才不叫主人”“你不是我主人”不算（实机误判）。"""
        t = self._canon(text)
        for w in self.required:
            ew = re.escape(w)
            neg = re.compile(r"(没|不|别|凭什么|休想|甭|算什么|才不)(让我|要我|想让我)?(有|要|想|会|用)?(喊|叫|称呼|称|当|认|是)?(过)?(你)?(我的|我)?(做|为|作)?" + ew)
            for m in re.finditer(ew, t):
                if not neg.search(t[:m.end()][-(len(w) + 10):]):
                    return True
        return False

    def _canon(self, text: str) -> str:
        """去空格，把听错的称呼换回正确写法（“你王大人”→“女王大人”）。"""
        t = re.sub(r"\s+", "", text or "")
        for w, alts in self.sound_alike.items():
            for a in alts:
                t = t.replace(a, w)
        return t

    def strip_call(self, text: str) -> str:
        """去掉句首的称呼（“主人，”“女王大人，”），查攻略时用（实机：搜索词成了“影之刃零 主人，这怎么打”）。"""
        if not self.required:
            return text
        words = "|".join(re.escape(w) for w in sorted(self.required, key=len, reverse=True))
        pat = re.compile(r"^\s*(?:(?:" + words + r")(?:大人|陛下|殿下)?[\s，,。.!！~、：:]*)+")
        out = pat.sub("", self._canon(text) if self.called_right(text) else (text or "")).strip()
        return out or text

    def defiant(self, text: str) -> bool:
        t = re.sub(r"\s+", "", text or "")
        return any(w in t for w in self.defiance)

    def on_user(self, text: str, followup: bool = False) -> str:
        """玩家说了一句话：更新状态，返回这一句回答时要加给她的指示（没有就是空字符串）。
        followup：这句是接着刚才的对话说的（三分钟内说过话、或在回答她的提问）——不再挑称呼。
        返回后看 self.state：WARNED 表示这句要先嘟囔一句 warn_line()，然后照常回答。"""
        self.keep_lines = []
        if not self.required:
            return ""
        if self.called_right(text):
            if self.state == self.STRIKE:
                if self.defiant(text):
                    log.info("称呼规则：叫了%s但在顶嘴，继续闹脾气", self.word)
                    return self._fmt(self.still_tmpl)
                log.info("称呼规则：叫了%s，服软，消气", self.word)
                self.state, self.misses = self.NORMAL, 0
                note = self._fmt(self.recover_tmpl)
                # 指示里用引号写好的开场白（“哼，早这么乖不就好了。”）：查不到攻略时也要放行（实机被过滤掉了）
                self.keep_lines = [q for q in re.findall(r"“([^”]{4,})”", note) if q not in self.required]
                return note
            self.state, self.misses = self.NORMAL, 0
            return ""
        if self.defiant(text):
            if self.state != self.STRIKE:
                log.info("称呼规则：顶嘴（%s），闹脾气", text[:20])
            self.state = self.STRIKE
            return self._fmt(self.strike_tmpl)
        if self.state == self.STRIKE:
            return self._fmt(self.strike_tmpl)
        if followup:
            # 同一段对话里接着说、回答她的问题：不挑称呼（实机：她问“打哪个 Boss”，你答“追杀者”，被一句“叫我什么”挡回来）
            self.state = self.NORMAL
            return ""
        self.misses += 1
        self.state = self.WARNED
        log.info("称呼规则：没叫%s，嘟囔一句再照常回答", self.word)
        return self._fmt(self.warn_tmpl)

    def warn_line(self) -> str:
        """第一次没叫时直接念的一句（不交给大模型：实测 deepseek-flash 会无视提醒照样回答）。"""
        import random

        return random.choice(self.warn_lines) if self.warn_lines else "你叫我什么？"

    def event_note(self) -> str:
        """罢工期间对游戏事件开口时的指示。"""
        return self._fmt(self.strike_tmpl) if self.on_strike else ""
