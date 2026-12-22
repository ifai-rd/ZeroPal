"""省显卡模式：不用大模型，事件来了念写好的台词。

显卡小、或者显卡要留给游戏 / 别的程序时用。好处：零延迟、不占显卡、数字一定对（只用游戏给的数）。
代价：不能聊天，台词会重复（每类准备了几句，轮着念，最近说过的先不念）。
人设里可以写 [offline_lines] 覆盖或补充，键和这里一样；{call}{me}{name}{boss}{title}{deaths}{dur} 会被换掉。
"""
from __future__ import annotations

import random
import re

LINES: dict[str, list[str]] = {
    "session_start": [
        "【开心】{call}来啦？{me}等你好久了，今天也一起闯！",
        "【得意】{call}上线！{me}的小本本已经翻开了。",
        "【平静】准备好了吗{call}？{me}就在你肩膀边上。",
    ],
    "session_start:back": [
        "【生气】{call}你可算回来了！这么久不来，{me}都快落灰了。",
        "【难过】好久不见啊{call}，还以为你把{me}忘了。",
    ],
    "session_end": [
        "【平静】今天就到这儿？{call}辛苦了，下回接着打。",
        "【开心】收工！今天的表现{me}都记下了。",
    ],
    "story_done": [
        "【平静】这段剧情信息量好大，{me}得缓缓。",
        "【开心】看完啦？那咱们接着走。",
    ],
    "item_got": [
        "【惊讶】拿到好东西了！{call}收好，别弄丢了。",
        "【开心】这个看着就很要紧，{me}帮你记着。",
    ],
    "elite_down": [
        "【得意】这么难缠的家伙都倒了，{call}有两下子。",
        "【开心】打得漂亮！刚才那个可不好对付。",
    ],
    "player_died": [
        "【得意】又躺了？{me}都看到了。",
        "【难过】哎，没事，爬起来再来。",
        "【得意】这一下死得挺有创意。",
        "【平静】记仇本上又添一笔。",
        "【生气】刚才那下明明能躲的！",
    ],
    "player_died:boss": [
        "【得意】{boss}又赢了一局，{call}不服吧？",
        "【难过】差一点点！{boss}也快撑不住了。",
        "【平静】{boss}的套路你已经见过了，下次能躲。",
    ],
    "player_died:fall": [
        "【得意】不是被打死的，是自己摔死的……",
        "【惊讶】{call}，那是悬崖，不是近路！",
    ],
    "boss_appeared": [
        "【激动】是{boss}！{call}打起精神！",
        "【惊讶】{boss}来了，先看它出招再动手。",
        "【激动】大家伙来了！{me}给你加油！",
    ],
    "boss_gone:win": [
        "【激动】打赢了！{call}好样的！",
        "【开心】{boss}倒下了！{me}就知道你行！",
        "【得意】漂亮！这一场{me}要记进功劳簿。",
    ],
    "boss_gone:lose": [
        "【平静】先歇口气，{boss}跑不了。",
        "【难过】这次没打过，下次一定。",
    ],
    "boss_gone:unknown": [
        "【惊讶】咦，{boss}的血条不见了？",
    ],
    "player_respawned": [
        "【平静】复活了，这回稳着点。",
        "【开心】满血回来了，再上！",
    ],
    "big_hit": [
        "【惊讶】哇，这一下好痛！",
        "【激动】掉了好大一截血，小心！",
        "【生气】别站着挨打啊！",
    ],
    "healed:wasted": [
        "【生气】血是满的还喝药？浪费！",
        "【得意】这药喝得，跟喝水似的。",
    ],
    "healed:timely": [
        "【开心】喝得及时！命保住了。",
        "【得意】这口药喝得漂亮。",
    ],
    "healed": [
        "【平静】回了点血，稳住。",
    ],
    "fell": [
        "【惊讶】掉下去了！没事吧？",
        "【得意】这轻功有点东西……往下的那种。",
    ],
    "stuck": [
        "【得意】{call}，墙是推不动的。",
        "【惊讶】你在对着墙练什么功？",
    ],
    "wander": [
        "【平静】是不是迷路了？要不要{me}帮你查查路？",
        "【得意】这圈绕得，{me}都晕了。",
    ],
    "recovered": [
        "【开心】血回来了，继续！",
    ],
    "map_changed": [
        "【开心】换地方了，看看这里有什么。",
        "【惊讶】新地图！小心埋伏。",
    ],
    "idle_long": [
        "【平静】{call}？发呆呢？",
        "【开心】站着不动，是在看风景吗？",
        "【难过】好无聊啊，{call}陪{me}说说话嘛。",
    ],
    "idle_long:2": [
        "【平静】站了好一会儿了，{call}，该去下一个存档点了吧？",
        "【得意】再站下去 Boss 都要睡着了，走吧{call}。",
    ],
    "idle_long:3": [
        "【平静】{call}是不是离开电脑了？{me}在这儿等你。",
        "【开心】歇会儿也好，喝口水再回来。",
    ],
    "combat_start": [
        "【激动】来了来了，准备动手！",
    ],
    "combat_end": [
        "【开心】打完收工！",
        "【得意】这一架打得还行。",
    ],
    "long_session": [
        "【平静】已经玩了{dur}了，{call}起来走走、喝口水吧。",
        "【难过】{dur}了，眼睛歇一歇好不好？",
    ],
    "ambient": [
        "【开心】{call}，今天手感怎么样？",
        "【得意】{me}觉得你刚才那几下还挺帅的。",
        "【平静】慢慢来，{me}一直在边上看着呢。",
        "【开心】这地方景色还不错嘛。",
        "【得意】下一个 Boss 你打算死几次？",
    ],
    "poke": [
        "【得意】叫{me}干嘛？{me}一直看着呢。",
        "【开心】{call}加油，{me}在呢！",
        "【得意】要{me}点评？这操作，还行吧。",
    ],
    "title_earned": [
        "【得意】恭喜{call}获得称号：{title}！",
        "【激动】{me}宣布，从今天起你就是：{title}！",
    ],
}

CHAT_REPLY = [
    "【平静】现在是省显卡模式，{me}只能看着你打、不能聊天。想聊天就去设置里把大模型打开。",
]


def line_key(kind: str, ev: dict) -> str:
    if kind == "player_died":
        if ev.get("cause") == "fall":
            return "player_died:fall"
        if ev.get("boss"):
            return "player_died:boss"
    if kind == "boss_gone":
        if ev.get("playerDead"):
            return "boss_gone:lose"
        return "boss_gone:win" if ev.get("likelyDefeated") else "boss_gone:unknown"
    if kind == "healed":
        if ev.get("wasted"):
            return "healed:wasted"
        if ev.get("wasLow"):
            return "healed:timely"
    if kind == "idle_long" and int(ev.get("stage") or 1) >= 2:
        return f"idle_long:{min(3, int(ev['stage']))}"
    if kind == "session_start" and ev.get("days_away", -1) >= 2:
        return "session_start:back"
    return kind


class _Safe(dict):
    def __missing__(self, k):
        return ""


def pick(kind: str, ev: dict, names: dict, extra: dict | None = None, recent: list[str] | None = None,
         persona_lines: dict | None = None, duration: str = "") -> str:
    """挑一句。没有对应台词返回空字符串。recent 里最近说过的先不选。"""
    key = line_key(kind, ev)
    pool = list((persona_lines or {}).get(key) or []) or list(LINES.get(key) or [])
    if not pool and key != kind:
        pool = list((persona_lines or {}).get(kind) or []) or list(LINES.get(kind) or [])
    if not pool:
        return ""
    vals = _Safe(call=names.get("call", ""), me=names.get("me", ""), name=names.get("name", ""),
                 boss=ev.get("boss") or "这个 Boss", title=ev.get("title", ""), deaths=ev.get("deaths", ""),
                 dur=duration, **(extra or {}))
    out = []
    for x in pool:
        try:
            out.append(x.format_map(vals))
        except (ValueError, IndexError):
            out.append(x)
    recent = recent or []
    fresh = [x for x in out if _bare(x) not in recent] or out
    return random.choice(fresh)


def _bare(text: str) -> str:
    return re.sub(r"【[^】]{1,8}】", "", text).strip()
