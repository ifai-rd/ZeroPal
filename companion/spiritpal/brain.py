"""陪伴“大脑”：管对话、记忆、游戏事件吐槽、找攻略。"""
from __future__ import annotations

import copy
import json
import logging
import queue
import random
import re
import threading
import time
from collections import deque

from . import self_tune
from pathlib import Path

from .feats import Feats
from .persona_kit import fill, personalize
from .llm import LLM, Chunk
from . import offline_lines
from .address_rule import AddressRule
from .lines import (POOL_DESC, POOL_SIZE, allowed_numbers, bad_numbers, event_facts, is_repeat, themes_of, wrong_mood,
                    numbers_in, pool_key)

log = logging.getLogger("spiritpal.brain")

# 过场动画、暂停时一个字都不说（游戏那边算好的：mod 自己的精灵也会藏起来）。只有玩家刚问了她才回答
CUTSCENE_REASONS = {"cinematic", "viewtarget", "player_hidden", "paused", "input_locked"}
# 必须马上开口的事件：台词池空了就念写好的，不等模型现想
INSTANT_KINDS = {"map_changed", "player_respawned"}
# 算“打过架”的事件：找话题能不能聊“刚才打得怎么样”、算不算发呆都看它
FIGHT_EVENTS = {"combat_start", "combat_end", "big_hit", "low_hp", "critical_hp", "need_heal", "player_died",
                "boss_appeared", "boss_gone", "healed"}


def _cutscene(s: dict | None) -> bool:
    # npcTalk：游戏里的人物正在说话（不在过场里的对话也算），一样闭嘴
    return bool(s) and bool(s.get("cutscene") or s.get("npcTalk") or s.get("hiddenReason") in CUTSCENE_REASONS)

EMOTE_TAGS = {
    "开心": "happy", "得意": "smug", "惊讶": "surprised", "生气": "angry",
    "难过": "sad", "平静": "neutral", "激动": "excited",
}
TAG_RE = re.compile(r"^\s*[【\[]\s*(" + "|".join(EMOTE_TAGS) + r")\s*[】\]]\s*")
SENT_END = re.compile(r"([。！？!?…~～]+|\n)")

GUIDE_WORDS = re.compile(r"攻略|怎么打|怎么过|打不过|打不赢|卡关|怎么破|怎么拿|在哪|哪里|怎么走|配装|加点|弱点|机制|打法|推荐|技巧|收集|位置|去哪"
                         r"|阶段|招式|弹反|格挡|闪避|红光|蓝光|黑光|结局|支线|任务|怎么升级|升级|材料|boss|首领|怎么解|怎么开"
                         r"|错过|漏了|没拿|宝箱|好东西|隐藏|存档|怎么存|有什么用|怎么用", re.I)
# 问的是眼前的状态（Boss 还剩多少血、我死了几次）：游戏数据里就有，按聊天答，不去翻攻略
STATUS_RE = re.compile(r"还剩多少|剩多少血|几成血|多少血了|残血了吗|死了几次|死几次|怎么死的|玩了多久|打了多久|打了几次"
                       r"|帮我记|记一下|记住|提醒我")   # 让她记事、提醒：也不是问攻略
# 像 Boss 名的称号（血煞魔君、XX老祖……）：游戏、攻略、记录里都没有的就是她编的
TITLE_NAME_RE = re.compile(r"[一-鿿]{1,4}(?:魔君|魔尊|魔王|妖王|尊者|老祖|天尊|鬼王|邪皇|魔头|教主)")
# 自创的情绪标签、方括号旁白之类，念出来很怪
STRAY_TAG_RE = re.compile(r"【[^】]{1,8}】|\[[^\]]{1,8}\]")
NOTE_RE = re.compile(r"\W*(?:系统提示|系统消息|系统指令|system)\s*[:：]", re.I)
# 模型用系统、客服的口气说话（实机 NPU：“当前检测到你正在……”“因网络异常，请稍后重试”）：整句不念
SYSTEM_TALK_RE = re.compile(r"^\W*(?:当前|系统)?(?:已)?检测到(?:你|您|玩家|用户)|^\W*(?:当前|目前|暂时)?无法(?:提供|回答|处理|执行|确定)|推测你(?:可能)?(?:是)?在(?:询问|问)|网络异常|请稍[后候]再?[重再]?试"
                            r"|暂未记录|作为(?:一个|一名)?(?:AI|人工智能|语言模型)", re.I)
# 玩家这句话里有值得长期记的事（让她记、改称呼、说自己的喜好和情况），才给模型“记住”这个工具：
# 实机 4B 模型问什么都只调“记住”、不回答，还把编的事写进记忆
MEMO_RE = re.compile(r"记住|记一下|记着|记下|帮我记|别忘|叫我|喊我|称呼我|我的?(?:名字|生日|昵称|外号)|约定|说好了"
                     r"|我(?:平时|一直|其实|就|也|最|很|特别|超|超级|比较|不|不太)*(?:喜欢|爱|讨厌|害怕|怕|习惯|擅长)|我(?:是|叫|住在?|家|养)")
MEMO_ASK_RE = re.compile(r"(?:吗|呢|么|什么|谁|哪里|多少|几)\W*$|[?？]\s*$")


# “根据提供的资料，……”：开头这半句不念，后面有内容照说
REF_LEAD_RE = re.compile(r"^\W*(?:但是?|不过)?根据[^，,。]{0,8}(?:资料|信息|数据|上下文)[，,]\s*")
MEMO_ORDER_RE = re.compile(r"(?:(?:你|帮我|给我|要|请|好好|一定)*(?:记住|记一下|记着|记下)(?:了|来)?|别忘了?|帮我记)[，,：:\s]*")
MEMO_COMMON = re.compile(r"玩家|旅行者|仆人|大侠|喜欢|讨厌|记住|记得|以后|总是|经常|[我你他她它的了是在和有用很最]|[^\w]")


def memo_fact(text: str, fact: str) -> str:
    """要写进长期记忆的话。模型想记的和玩家这句对不上（小模型会照抄以前的记忆）就不要它的；
    玩家明说“记住……”时，对不上或者模型没记，就直接记玩家的原话。返回 "" = 不记。"""
    said, want = MEMO_COMMON.sub(" ", text), MEMO_COMMON.sub(" ", fact)
    if fact.strip() and any(want[i:i + 2] in said for i in range(len(want) - 1) if " " not in want[i:i + 2]):
        return fact.strip()
    if MEMO_ORDER_RE.search(text) and not MEMO_ASK_RE.search(text):
        own = MEMO_ORDER_RE.sub("", text, count=1).strip(" ，,。.！!~～")
        if len(re.sub(r"\W", "", own)) >= 2:
            return f"玩家说过：{own}"
    return ""


def worth_memo(text: str) -> bool:
    if re.search(r"记住|记一下|记下|帮我记|别忘", text):
        return True
    return bool(MEMO_RE.search(text)) and not MEMO_ASK_RE.search(text)


# 一句“完整的话”至少这么多字；“哎哟喂？”这种短感叹不算数
FULL_SENTENCE_CHARS = 6
ACTION_RE = re.compile(r"（[^（）0-9]{1,24}）|\([^()0-9]{1,24}\)|\*[^*]{1,24}\*")
MAX_SENTENCES = {"nofound": 2, "chat": 2, "guide": 3, "event": 1, "look_fight": 1, "look": 2}   # 攻略实测四五句要说十几秒，太长
NOFOUND_OK = re.compile(r"没(?:查|找|搜|翻)到|查不到|找不到|不知道|不清楚|没写|没记|没有记载|没资料|没有资料|没这|B ?站|搜|攻略站|论坛|问问")
NOFOUND_ADVICE = re.compile(r"不过|但是|但|一般|通常|记得|要看|可以先|试试|建议|技巧|躲|闪|格挡|弹反|出刀")
EVENT_TEMPERATURE = 0.9   # 实机试过：0.9 比默认的 0.8 少重复，又不至于胡说
THINK_RE = re.compile(r"<think>.*?(</think>|$)", re.S)


def _bare(text: str) -> str:
    """去掉情绪标签，只留要念的字。"""
    return STRAY_TAG_RE.sub("", TAG_RE.sub("", text or "")).strip()


def _too_short(text: str) -> bool:
    """事件台词只剩两三个字、还没有句末标点（实机出现过只念“挑战”）：当成没说完，重来。
    “稳住！”这种打架时的短喊有感叹号，照样放行。"""
    t = (text or "").strip()
    return len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", t)) < 4 and not re.search(r"[。！？!?~～…]$", t)


def _hp_words(r: float) -> str:
    """Boss 剩的血用话说，不给数字（小模型会把 0.08 说成“八层血”“残 8%”）。"""
    return "只剩一丝血" if r < 0.15 else "还剩不到一半血" if r < 0.5 else "还剩一大半血"


def _duration(minutes) -> str:
    m = int(minutes)
    if m < 60:
        return f"{m} 分钟"
    h, rest = divmod(m, 60)
    cn = "零一两三四五六七八九十"
    hs = cn[h] if h <= 10 else str(h)
    return f"{hs}个" + ("" if rest < 15 else ("半" if rest < 45 else "多")) + "小时"

# 先应一声：问了她要想一会儿（看图、翻攻略、上网搜），1.5 秒内还没开口就先说一句，证明收到了。
# 人设里 [acks] look / guide / think 可以改；{me} = 自称，{call} = 对玩家的称呼
ACKS = {
    "look": ("让{me}瞅瞅。", "等等，{me}看一眼。", "我瞧瞧……"),
    "guide": ("等{me}翻翻攻略本。", "我查查啊。", "这个我得翻翻本子。"),
    "think": ("嗯……我想想。", "等一下哦。", "让{me}想想。"),
}
ACK_DELAY = {"look": 1.5, "guide": 2.0, "think": 2.5}   # 只有真想得慢才应一声（每问都垫一句，占了四成的话）
# 问路：还认不出在哪片区域时不准编路线（实测把陆家村的攻略套到别的地方，编出“红光的稻草人”）
WHERE_RE = re.compile(r"往哪|去哪|怎么走|走哪|下一步|接下来(?:去|干|做)|路线|哪条路|迷路|找不到路|出口在|走错|走反|绕路|走过头")
# “下一步”也可能是在问 Boss 下一招（“这个 Boss 下一步会出什么招”）：这种不算问路
# 接着上一个 Boss 追问：“那二阶段呢”“三阶段”“大招呢”“然后呢”
# 玩家明说“上网查 / 去网上搜”：一定联网搜（实机：说了“你去网上查一下呗”，她回“只能翻手上那点资料”）
WEB_ASK_RE = re.compile(r"上网|网上|联网|在线|百度|必应|bing|搜一下|搜一搜|搜搜|搜索|搜", re.I)
# 去掉“上网查一下呗”这类话后还剩下什么：剩不下实在内容，就是接着上一句问的
WEB_FILLER_RE = re.compile(r"上网|网上|联网|在线|百度|必应|bing|搜索|搜一下|搜一搜|搜搜|搜|查一下|查一查|查查|查|找一下|找找|找|翻翻|翻|"
                           r"帮我|帮忙|给我|替我|你去|去|再|一下|看看|看|呗|吧|呀|啊|嘛|好不好|行不行|可以吗|攻略|资料|快点|快", re.I)
FOLLOWUP_RE = re.compile(r"阶段|二阶|三阶|大招|连招|那招|这招|然后呢|还有呢|那.{0,6}呢")
NOT_ROUTE_RE = re.compile(r"招|怎么打|怎么躲|怎么挡|boss|首领|它|他", re.I)
# 问的是“正在打的这个”（没点名）。死了以后问“这个 Boss 怎么打”，她拿区域名去搜，
# 讲成了同一片区域的另一个 Boss。没点名时要么用最近在打的那个，要么问一句，不能随便挑一段。
BOSS_REF_RE = re.compile(r"boss|首领|这个|这只|这家伙|这货|它|他|她|这关|怎么过|怎么打|打不过|打不赢", re.I)
BOSS_WORD_RE = re.compile(r"boss|首领|它|他|这只|这家伙|这货", re.I)
RECENT_BOSS_SECONDS = 600     # 血条没了（死了、跑了）以后，多久内还算“正在打的那个”
NOBAR_SCAN_SECONDS = 2        # 血条认不出的 Boss 跟前：每隔几秒让 mod 扫一次附近，看它还剩多少血、还在不在
NOBAR_WIN_RATIO = 0.35        # 最后一次看到它时血量低于这个比例、接着连续两次扫不到（玩家还活着）：算打赢了
NEAR_BOSS_SECONDS = 180       # mod 没报血条时，靠位置认出 Boss 以后多久内，死了还算死在它手里
BOSS_ASK_SECONDS = 90         # 问了“哪个 Boss”以后，多久内玩家报的名字算回答
BOSS_SPOT_RADIUS = 8000       # 离记下的 Boss 位置多近（厘米，80 米）算“站在它跟前”（实机：场地边上离钩子人 61 米）
SCAN_WAIT_SECONDS = 1.2       # 问攻略时等 mod 扫附近敌人最多多久
BOSS_HP_RATIO = 8             # 附近的敌人血量是玩家的几倍以上算 Boss（实机：精英 Boss 钩子人 18720，玩家 850）
CONVO_GAP = 180               # 多久没说话算新的一段对话（称呼只在一段对话的第一句挑）
CJK_RE = re.compile(r"[一-鿿]")

# 问“我现在在哪”：直接按游戏给的地图回答，不去查攻略（实机：被当成攻略联网搜，搜索站全 429，4 秒后只回了“我得翻翻本子”）
HERE_RE = re.compile(r"(?:我|咱|咱们|我们)(?:现在|这会儿|目前)?(?:是)?在哪(?!\S{0,2}(?:能|可以|才能|才|买|拿|找|升|存|打|刷|学|换))|这是哪|这是什么地方|这什么地方|这里是哪|这儿是哪|到哪了|在什么地方")
# 问“前面是什么 / 前面有什么”：按游戏状态答（区域 + 附近扫到的 Boss），不去查攻略（她总说“幻影庄园”，是联网搜到的随便一篇）
AHEAD_RE = re.compile(r"(?:前面|前方|前头|那边)(?:的)?(?:是|有|那个|这个)?(?:个)?(?:什么|啥|谁|哪)")
# “我前面有什么 boss 呀”“前面应该有 boss”：问的是附近有没有 Boss，不是问打法
NEAR_BOSS_Q_RE = re.compile(r"(?:前面|前方|前头|附近|旁边|周围|这里|这儿|那边)[^，。？！,.?!]{0,8}(?:boss|首领)|(?:boss|首领)[^，。？！,.?!]{0,4}在(?:前面|附近|旁边|这里|这儿)", re.I)
NEAR_BOSS_LINES = ("前面是{boss}。想听打法，就问{me}怎么打。", "你前面那个是{boss}。要打的话，先问{me}一声怎么打。")
HERE_UNKNOWN = (
    "这块地方{me}还认不出来。{call}把地图打开，跟我说一声“你看看”，下次就认得了。",
    "{me}一时叫不出这地方的名字，打开地图说声“你看看”给我瞧瞧？",
)
WHERE_LINES = (
    "{me}还认不出这是哪片地方，路可不敢乱指，{call}先打开地图看看吧。",
    "这块地界{me}还没认全，乱指路要坑你的，先看看地图？",
    "说实话我也不知道往哪走……{call}瞄一眼地图，跟着任务标记走最稳。",
    "这儿{me}还不熟，路线可不敢瞎说，打开地图看看任务点在哪吧。",
)

# 看一眼：玩家要先说怪和接下来会发生什么，别描述风景
LOOK_ORDER = (
    "【看画面】玩家给你看了一张游戏截图（附在这句话里）。按这个顺序挑最要紧的说，没有的就跳过：\n"
    "1. 怪：几个、是不是 Boss、Boss 血条大概还剩多少（只按画面说“剩一半左右”这种，不说具体数字）；\n"
    "2. 危险：敌人在蓄力或身上亮红光蓝光、地上有红圈、有远程怪、身后有人；\n"
    "3. 玩家自己：血量、杀气条，该不该喝药；\n"
    "4. 预判接下来会发生什么、该怎么应对。下面【攻略】里写了的可以用；攻略里没有的，只按画面说“看着要冲过来了，准备闪”这种，不准编招式名。\n"
    "只说图里真的有的东西，看不清就直说。不要描述风景。{limit}"
)
LOOK_EXTRA = ("【看画面】玩家给你看了一张游戏截图（附在这句话里）。只说你在图里真的看到的东西：血量、敌人、地形、菜单上的字等。"
              "看不清或不确定就直说看不清，别编图里没有的内容。和玩家的问题有关的先说。")

NO_GUIDE_EXTRA = (
    "【没查到资料】玩家问的是游戏攻略，但攻略本里没有相关内容。"
    "这次只做两件事：用你的风格俏皮地说一句“没查到”，再建议他去 B 站或攻略站搜搜。说完就停。\n"
)
WHERE_EXTRA = (
    "【玩家问往哪走】攻略是按区域写的，你不知道他现在进行到哪一步：别把资料里的东西挨个往外搬，"
    "更不准编资料里没有的地标（箱子、门、入口、亮光之类）。资料里有能对上他现在位置的明确路线才说一句；"
    "对不上或拿不准，就直说这段你没把握，让他看看右上角的任务提示。"
    "他已经打过的 Boss（{beaten}，以及他在聊天里说过打完了的）不要再叫他去找、去打。\n"
)
GUIDE_EXTRA = (
    "【攻略资料，只能用下面的内容回答，资料里没写的一律说不确定，不准自己补充】\n{ref}\n"
    "先给结论，再说一两个关键技巧，最多四句。\n"
)
# 问打法先点到为止：动作游戏的玩家多数想自己过，整段攻略念出来坏体验。说“细说”再展开
GUIDE_BRIEF = "【这次点到为止，优先于上面的句数】只说一句最关键的（三十字以内），再补半句：要细说就说“细说”。\n"
GUIDE_DETAIL = "【玩家要你细说，优先于上面的句数】把资料里的打法按阶段、按招式讲清楚，最多五句。\n"
SPOILER_NOTE = "【玩家不想被剧透】资料里涉及剧情走向、结局、人物身份、后面关卡的内容一律不说，只讲怎么打、怎么走。\n"
SPOIL_OFF_RE = re.compile(r"别剧透|不要剧透|防剧透|不想被剧透|不想看剧透|别透露剧情|剧透关")
SPOIL_ON_RE = re.compile(r"可以剧透|随便剧透|剧透也没事|不怕剧透|剧透开")
DETAIL_RE = re.compile(r"细说|详细说|详细点|详细讲|说细点|讲细点|展开讲|展开说|具体点|说具体|具体说说|全说|都说")
BRIEF_RE = re.compile(r"简单说|点到为止|说重点|别说太细|别讲太多|说短点|别说那么多")
# 问的就是剧情（“这个人是谁”“真结局是什么”）：防剧透开着也照答
STORY_Q_RE = re.compile(r"剧情|结局|是谁|身份|真相|后来|背景|故事")
# 她问“要不要听打法”，玩家答要 / 不要
TIP_YES_RE = re.compile(r"要|好|行|讲|说|嗯|可以|来|听|快|当然|是")
# 玩家主动跟她打赌（“我们赌一把”“赌我能不能打过”）：记下赌局，死了、打过了都会提（实测：只当闲聊，之后再也不提）
BET_RE = re.compile(r"赌|打个赌|打赌")
# 问打法的那句：模型常常只吐槽不问（实测 4B 模型两句都是吐槽），没问出口就由程序补一句
TIP_ASKED_RE = re.compile(r"打法|怎么打|要不要|要听|听不听|教你|支招|讲讲")
TIP_OFFER_LINES = ["【平静】要不要听听{boss}怎么打？", "【平静】{call}，{boss}的打法要不要听？"]
TIP_NO_RE = re.compile(r"不要|不用|不听|别|算了|自己|不需要|免了")
# 认错了 Boss，玩家当场纠正：“不是这个，是彭猛”“认错了，这是花千笑”
CORRECT_RE = re.compile(r"不是(?:这个|这只|它|他|这家伙|那个)|认错|搞错|弄错|不对[，,\s]*(?:是|这是)")
# 认 Boss 的依据，说给玩家听（让他知道她为什么这么说，认错了好纠正）
BOSS_WHY_WORDS = {"血条": "Boss 血条上写着它的名字", "附近": "他身边有个血特别厚的家伙",
                  "位置": "他以前在这附近碰到过它", "刚才": "他刚才就在打它", "排除法": "这片地方就剩它没打过"}

TOOLS = [
    {"type": "function", "function": {
        "name": "search_guide",
        "description": "查《影之刃零》的攻略资料：Boss打法、地图路线、收集品位置、配装、机制等。玩家问游戏相关的具体问题时调用。"
                       "玩家说“这关”“这个Boss”“这里”时，用【游戏实时状态】里的 Boss 名或地名当关键词。",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "搜索关键词，中文，例如“魔渊 打法”"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "remember",
        "description": "记住关于玩家的一件长期有用的小事（称呼、喜好、约定等），以后聊天会用到。",
        "parameters": {"type": "object", "properties": {
            "fact": {"type": "string", "description": "要记住的事，一句话"}},
            "required": ["fact"]}}},
]

# 事件 → (优先级, 基础触发概率, 冷却秒数)
EVENT_RULES = {
    "player_died": (10, 0.95, 20),
    "boss_appeared": (9, 0.9, 60),
    "boss_gone": (8, 0.9, 30),
    "player_respawned": (3, 0.35, 60),
    "big_hit": (6, 0.45, 25),
    "low_hp": (8, 0.8, 40),
    "critical_hp": (9, 1.0, 25),
    "need_heal": (9, 1.0, 20),
    "healed": (3, 0.45, 60),
    "fell": (7, 0.85, 45),
    "stuck": (5, 0.8, 150),
    "wander": (6, 0.9, 420),
    "low_stamina": (6, 0.6, 60),
    "recovered": (2, 0.25, 90),
    "map_changed": (5, 1.0, 60),
    "idle_long": (4, 1.0, 10),     # 75 秒、3 分钟、6 分钟各来一次（mod 发），玩家自己会注意到，一定说
    "combat_start": (1, 0.15, 90),
    "combat_end": (2, 0.3, 60),
    "session_start": (10, 1.0, 0),
    "session_end": (10, 1.0, 0),
    "long_session": (6, 1.0, 0),
    "title_earned": (9, 1.0, 0),
    "poke": (10, 1.0, 0),          # 按“现在说一句”键
    "ambient": (1, 1.0, 0),        # 太久没说话，主动找个话题（不是游戏发的，brain 自己发）
    "story_done": (8, 1.0, 30),    # 看完一段剧情过场（brain 自己按过场时长判断）
    "item_got": (7, 1.0, 20),      # 拿到关键道具（等 mod 能认出来再发）
    "elite_down": (8, 1.0, 30),    # 打倒精英怪（等 mod 能认出来再发）
}
# “有事才说”模式（默认）：只在这些时刻主动开口，不定时找话、不发呆搭话、不对每一刀都评论（太吵，说的还不相关）
MOMENT_EVENTS = {"boss_appeared", "boss_gone", "player_died", "story_done", "item_got", "elite_down", "map_changed",
                 "title_earned", "session_start", "session_end", "long_session", "critical_hp", "need_heal", "poke"}
# 按键说话时附上的画面：只当参考
TALK_SHOT_NOTE = ("\n（附图是玩家说这句话时的游戏画面，只当参考：问题跟画面有关就照着画面答，"
                  "比如问“这是什么”“这个怎么打”；问题跟画面无关就别提画面，也不要描述画面。）")
# 过场至少这么长才算“看完一段剧情”（短的镜头切换、开门动画不算）
STORY_MIN_SECONDS = 12
# 台词记录里写的事件名（给剪视频的人看）
EVENT_NAMES = {
    "player_died": "死亡", "boss_appeared": "遇到Boss", "boss_gone": "Boss血条消失", "player_respawned": "复活",
    "big_hit": "挨了重击", "low_hp": "残血", "critical_hp": "血快空", "need_heal": "催喝药", "healed": "喝药",
    "fell": "摔落", "stuck": "撞墙", "wander": "迷路", "low_stamina": "体力见底", "recovered": "回血",
    "map_changed": "换地图", "idle_long": "发呆", "combat_start": "开打", "combat_end": "打完",
    "session_start": "打招呼", "session_end": "今日小结", "long_session": "休息提醒", "title_earned": "封称号",
    "poke": "快捷键", "user": "聊天", "look": "看一眼", "ambient": "找话题",
    "story_done": "看完剧情", "item_got": "拿到道具", "elite_down": "打倒精英",
}

# 人设文件里没写的事件用这里的默认提示（{call} 换成对玩家的称呼）
DEFAULT_EVENTS = {
    "ambient": "你们有一会儿没说话了，你主动找个话题说一句。这次的话题：{topic}。可以参考【游戏实时状态】和【Boss 挑战档案】。"
               "只聊刚发生的事、档案里有的事，或者跟他闲聊；别编游戏设定（不要说“听说……”），别重复刚才说过的，也别说“我好久没说话了”。",
    "poke": "{call}按了快捷键，要你现在马上说一句。现在没发生什么特别的事，别编刚发生了什么；"
            "就看【游戏实时状态】（血量、在不在打架、在打哪个 Boss）和【Boss 挑战档案】，挑一点吐槽或者夸一句。",
    "item_got": "{call}刚拿到了关键道具「{item}」。说一句跟这个道具有关的话：名字里看得出什么就说什么，"
                "不知道它有什么用就别编用途和来历。",
    "elite_down": "{call}刚打倒了一个厉害的敌人「{name}」。针对这一仗说一句：夸他、或者损一句他打得狼狈，别扯别的。",
    "title_earned": "你刚给{call}封了个江湖称号「{title}」，因为{why}。用你的风格郑重其事地宣布，一两句话，要好笑。",
}


# 紧急提醒：不等 AI 想，直接念人设里写好的短句（[quick_lines]），零延迟
URGENT_EVENTS = {"critical_hp", "need_heal", "low_hp", "low_stamina"}
# 设置页“提醒与吐槽”的八类开关 → 对应的事件。关掉的写进 [banter] off，事件照常记账，只是不说
BANTER_GROUPS = {
    "danger": ("危险提醒", "血快没了喊你快跑、快喝药；体力见底提醒",
               ["low_hp", "critical_hp", "need_heal", "low_stamina"]),
    "potion": ("喝药点评", "喝药时机好就夸，满血还喝就吐槽浪费", ["healed"]),
    "clumsy": ("摔跤、迷路", "掉下高台、对着墙跑、原地打转时损你两句，迷路时问要不要查路",
               ["fell", "stuck", "wander"]),
    "boss": ("死亡与 Boss", "死了、被打懵、遇到和打过 Boss 时说话；第一次遇到 Boss 会跟你打赌第几次能过",
             ["player_died", "big_hit", "boss_appeared", "boss_gone", "player_respawned"]),
    "titles": ("江湖称号", "摔死三次封你“轻功大师”、满血喝药封“药罐子”……拿到新称号时当场宣布", ["title_earned"]),
    "idle": ("发呆闲聊", "站着不动一会儿就找话题聊", ["idle_long"]),
    "rest": ("休息提醒", "连续玩太久提醒起来活动", ["long_session"]),
    "recap": ("今日小结", "退出游戏时总结这次玩了多久、死了几次", ["session_end"]),
}
# 在同一个 Boss 手里死到这几次时，自动查一下打法、递一句关键技巧
AUTO_TIP_DEATHS = (3, 6, 10)


def roast_rule(level: float) -> str:
    """毒舌程度 0~1 → 给 AI 的一句话说明"""
    if level < 0.25:
        return "【吐槽力度】温柔模式：以鼓励和陪伴为主，几乎不损人，玩家失误时先安慰。\n"
    if level < 0.55:
        return "【吐槽力度】适中：轻轻调侃一下就收，多夸少损。\n"
    if level < 0.8:
        return ""
    return "【吐槽力度】毒舌模式：吐槽更狠更夸张、梗更多，但只损操作不损人，玩家连死很多次时仍要转为打气。\n"


class Memory:
    def __init__(self, path: Path):
        self.path = path
        self.data = {"facts": [], "total_deaths": 0, "bosses": {}, "sessions": 0, "boss_log": {}}
        try:
            self.data.update(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass

    def save(self):
        try:
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError as e:
            log.warning("保存记忆失败：%s", e)

    def remember(self, fact: str):
        fact = fact.strip()[:80]
        if fact and fact not in self.data["facts"]:
            self.data["facts"] = (self.data["facts"] + [fact])[-30:]
            self.save()


class Brain:
    def __init__(self, cfg: dict, persona, llm: LLM, guides, link, speaker, app_dir: Path, ui=None):
        self.cfg, self.persona, self.llm, self.guides = cfg, persona, llm, guides
        self.link, self.speaker, self.ui = link, speaker, ui
        self.history: deque = deque(maxlen=2 * int(cfg["llm"].get("max_history_turns", 12)))
        self.app_dir = app_dir
        self.memory = Memory(app_dir / f"memory_{persona.key}.json")
        self.banter_on = bool(cfg["banter"].get("enabled", True))
        self.chattiness = float(cfg["banter"].get("chattiness", 0.8))
        self.min_gap = float(cfg["banter"].get("min_gap_seconds", 12))
        self.roast = float(cfg["banter"].get("roast", 0.7))
        self.quick_urgent = bool(cfg["banter"].get("quick_urgent", True))
        self.auto_tips = bool(cfg["banter"].get("auto_tips", True))
        self.off = set(cfg["banter"].get("off", []) or [])
        self._urgent_last = 0.0
        self.on_recap = None      # 退出小结说完后回调（画战报图）
        self.last_recap = ""
        self._jobs: queue.PriorityQueue = queue.PriorityQueue()
        self._counter = 0
        self._cancel = 0
        self._cancel_why = ""
        self._last_spoke = 0.0
        self._last_event: dict[str, float] = {}
        self._user_last = time.time()
        self.session = {"start": time.time(), "deaths": 0, "beaten": [], "met": []}
        self._recent_boss_seen = None   # (名字, 时间)：最近一次在打的 Boss，血条没了也记着
        self._boss_ask = None           # (代号, 时间)：刚问过玩家“在打哪个 Boss”
        self.recent: deque = deque(maxlen=30)      # 最近说过的事件台词，防撞车
        self.pool: dict[str, list[str]] = {}       # 空闲时备好的台词，键见 lines.POOL_DESC
        self.line_pool = bool(cfg["banter"].get("line_pool", True))
        self._pool_next = 0.0
        self._pool_fail: dict[str, float] = {}
        self.llm_on = bool(cfg["llm"].get("enabled", True))   # False = 省显卡模式：不用大模型，念写好的台词
        self._cur_kind = ""
        self._last_ambient = time.time()
        self._topic_used: dict[str, float] = {}
        self._theme_used: dict[str, float] = {}    # 说过的主题（lines.THEMES）→ 时间
        self._ambient_streak = 0                   # 连着几句找话题都没人理（没事件、玩家没说话）
        self._events: deque = deque(maxlen=40)     # 最近的游戏事件 (时间, 类型)，找话题时告诉模型
        self._last_fight = 0.0
        self._half_seen: set = set()   # 哪些 Boss 已经在半血时自动看过一眼
        self._pause_until = 0.0      # 她自己调的“暂停说话”：这之前不主动说话（要紧提醒和回答照常）
        self.on_setting = None       # 她调了设置：界面那边存盘、同步右键菜单和设置页。(名字, 值, 临时分钟) -> 出错说明或 None
        self.settings_now = None     # 界面那边给的当前设置值（给她看）
        self._last_user_text = ""
        self._ended = False                        # 退出小结说过了：不再找话题
        self._apply_director(cfg["banter"])
        self._asked_at = 0.0         # 玩家上次主动跟她说话（过场里只有这时才能开口回答）
        # 过场里说话的总闸：已经在说的掐掉，想好了的不念（事件在排队、模型在想的时候进了过场也一样）
        if hasattr(speaker, "hush"):
            speaker.hush = self.must_hush
        threading.Thread(target=self._worker, daemon=True, name="brain").start()

    # ------------------------------------------------------------ 角色
    def _p(self, text: str) -> str:
        """人设里写死的名字、称呼换成设置页里现在的（改称呼不用重写整段人设）。"""
        return personalize(text or "", self.persona.base_names, self.persona.names)

    def reload(self, cfg: dict, persona) -> None:
        """设置页保存后热更新：换角色、改性格、改称呼、改提醒开关，下一句话就生效，不用重启。"""
        if persona.key != self.persona.key:
            old = self.memory.data
            self.memory = Memory(self.app_dir / f"memory_{persona.key}.json")
            # 死了几次、Boss 档案是玩家自己的事，换个角色也该知道；“记住的事”属于各自的角色，不带过去
            for k in ("total_deaths", "bosses", "boss_log"):
                if not self.memory.data.get(k) and old.get(k):
                    self.memory.data[k] = copy.deepcopy(old[k])
            self.memory.save()
            self.history.clear()
        self.cfg, self.persona = cfg, persona
        b = cfg["banter"]
        self.banter_on = bool(b.get("enabled", True))
        self.chattiness = float(b.get("chattiness", 0.8))
        self.min_gap = float(b.get("min_gap_seconds", 12))
        self.roast = float(b.get("roast", 0.7))
        self.quick_urgent = bool(b.get("quick_urgent", True))
        self.auto_tips = bool(b.get("auto_tips", True))
        self.off = set(b.get("off", []) or [])
        self.line_pool = bool(b.get("line_pool", True))
        self.llm_on = bool(cfg["llm"].get("enabled", True))
        self._apply_director(b)
        self.pool.clear()  # 换了角色或性格，旧的备用台词味道不对了

    def greeting_text(self) -> str:
        n = self.persona.names
        g = self.persona.get("greeting", default={}) or {}
        return fill(g.get("text", "") or "", n["name"], n["call"], n["me"],
                    total_deaths=self.memory.data.get("total_deaths", 0)).strip()

    # ------------------------------------------------------------ 外部调用
    def _drop_chatter(self):
        """玩家一开口：排队的闲话、正在想的闲话都不要了（玩家刚开口，她先冒一句不相干的，4 秒后才回）。"""
        kept = []
        try:
            while True:
                job = self._jobs.get_nowait()
                if job[2][0] in ("user", "look"):
                    kept.append(job)
        except queue.Empty:
            pass
        for job in kept:
            self._jobs.put(job)
        if self._cur_kind and not getattr(self, "_answering", False):
            self._cancel_why = "玩家开口，丢掉闲话"
            self._cancel += 1          # 正在想 / 正在说的是闲话或事件吐槽：作废
            self.speaker.stop()

    def user_said(self, text: str, emotion: str | None = None, look: bool = False):
        if not look and not re.search(r"\w", text or ""):
            # 识别结果只有“。”“。。”（没收到声音、误碰说话键、漏音）：不算说话，不进称呼规则、不打断她
            # （实机：空识别被当成“没叫主人”，连着两次就罢工）
            log.info("没听清（识别结果只有标点“%s”），不算说话", (text or "").strip())
            return
        self._prev_user_at = getattr(self, "_talk_at", 0.0)   # 上一句什么时候说的：判断是不是接着聊
        self._talk_at = time.time()
        self._user_last = self._asked_at = time.time()
        # 这一句的截图：松开说话键那一刻截的优先；打字、一直听的就现在截。看一眼（look）自己会截
        shot = None
        if not look:
            shot = self.__dict__.pop("_key_shot", None) or self._talk_shot_now()
        self.__dict__.pop("_key_shot", None)
        self._ambient_streak = 0
        self._drop_chatter()
        payload = f"{text}\n（语音里听得出玩家的语气：{emotion}）" if emotion else text
        self._push(0, ("look", payload) if look else ("user", (payload, shot)))

    def look(self, text: str = ""):
        """按“看一眼”键：截图让她看看现在的画面。"""
        self.user_said(text or "你看看我现在这个画面，说说你的看法。", look=True)

    def moments(self) -> bool:
        """“有事才说”模式：默认开；导演模式（拍视频要她多说）或 [banter] mode = "chatty" 时是原来的话多模式。"""
        mode = str(((getattr(self, "cfg", None) or {}).get("banter") or {}).get("mode", "moments") or "moments")
        return mode != "chatty" and not getattr(self, "director", False)

    def _apply_director(self, b: dict):
        """导演模式（拍视频用）：话最多、间隔最短、所有提醒都开，每句话带时间记进“台词记录”，剪辑时好找。"""
        self.director = bool(b.get("director", False))
        until = float(b.get("director_until", 0) or 0)
        if self.director and until <= time.time():
            # 导演模式开了超过 6 小时（或者是老版本开的、没有期限）：当它已经关了。录完视频忘了关，她就一直 15 秒一句
            log.info("导演模式已经过期（录视频时开的），按平时的说话频率来；要再开去设置页打开")
            self.director = False
        self.quiet_seconds = 15.0 if self.director else float(b.get("quiet_seconds", 35) or 0)
        self.line_log = self.director or bool(b.get("line_log", False))
        if self.director:
            self.chattiness = 1.0
            self.min_gap = min(self.min_gap, 6.0)
            self.off = set()
            self.banter_on = True

    def _log_line(self, text: str):
        if not self.line_log or not text:
            return
        try:
            d = self.app_dir / "台词记录"
            d.mkdir(exist_ok=True)
            with open(d / time.strftime("%Y-%m-%d.txt"), "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')}\t{EVENT_NAMES.get(self._cur_kind, self._cur_kind or '聊天')}\t{_bare(text)}\n")
        except OSError as e:
            log.warning("写台词记录失败：%s", e)

    # 多用游戏里的事，少聊和游戏无关的（实测“晚饭”8 分钟说了 3 次）；10 分钟内同一个话题不重复
    AMBIENT_TOPICS = (
        "点评他刚才打得怎么样", "吐槽一下眼前这个地方", "翻翻 Boss 挑战档案，挑一个说说", "给他打打气",
        "问他最喜欢用哪把武器、哪招", "自夸一下自己", "讲个和江湖有关的冷笑话",
        "聊聊他今天死了几次（没死就夸他）", "提醒一个通用的小技巧（别贪刀、留着药、看准前摇）",
        "猜猜前面会遇到什么", "回忆一下他今天最狼狈的一下", "问他今天打算打到哪儿",
    )
    # 这两个话题要真打过架才能聊，不然模型会编“刚才那一拳打得真帅”
    FIGHT_TOPICS = ("点评他刚才打得怎么样", "回忆一下他今天最狼狈的一下")
    # 在打架 / 打 Boss 时冷场：不闲聊，只喊战斗里的话
    COMBAT_TOPICS = (
        "给他喊一句战斗打气，短一点", "提醒他看准敌人出招再动手，短一点", "提醒他血量和药，短一点（血多就别提药）",
        "嘲讽一下眼前的敌人，短一点",
    )

    def _busy_fighting(self, now: float) -> bool:
        """低血、在打架、10 秒内挨过打：这时候说“你站这儿发呆”就不对（实玩 18:51 同一秒四句，最后一句是发呆）。"""
        if any(now - t < 10 and k in FIGHT_EVENTS for t, k in self._events):
            return True
        s = self.link.state() if getattr(self, "link", None) else {}
        hp, mx = s.get("hp"), s.get("hpMax")
        if s.get("combat") or s.get("boss"):
            return True
        return bool(hp is not None and mx and mx > 0 and hp / mx < 0.3)

    def in_cutscene(self) -> bool:
        link = getattr(self, "link", None)
        if not link:
            return False
        conn = getattr(link, "connected", None)
        if callable(conn) and conn() is False:
            return False  # 游戏关了，state.json 停在最后一刻（可能正好是暂停）：不能因此一直闭嘴，退出小结还要说
        return _cutscene(link.state())

    def must_hush(self) -> bool:
        """现在一个字都不能说：在过场动画里，而且不是在回答玩家刚问的话（30 秒内问过就照常回答）。"""
        return self.in_cutscene() and time.time() - getattr(self, "_asked_at", 0.0) > 30

    def _maybe_ambient(self) -> bool:
        """太久没说话（在游戏里、不在说话、不在打 Boss），主动找个话题。录视频时最怕她一直不吭声。"""
        if not (self.banter_on and self.quiet_seconds > 0) or self.speaker.busy or self.paused():
            return False
        conn = getattr(self.link, "connected", None) if self.link else None
        if callable(conn) and conn() is False:
            return False   # 游戏关了 / 崩了：别对着空气找话（实测崩溃后又说了 7 句）
        now = time.time()
        if self.moments():
            return self._moment_ambient(now)
        # 连着 3 句没人理就把间隔翻倍（15 → 30 → 60，最多 90 秒）；有事件或玩家说话就恢复。实玩一小时找话题 99 句，太吵
        # 话多少也管间隔：0.8 是原样，调到 0.3 间隔翻倍，0 是 2.6 倍（只降话多少，间隔还是 37 秒一句）
        quiet = self.quiet_seconds * min(3.0, max(0.6, 1 + 2 * (0.8 - self.chattiness)))
        quiet *= 2 ** max(0, self._ambient_streak - 2)
        # 导演模式（录视频）最多停 45 秒：回放里 90 秒不说话太长
        quiet = min(quiet, max(45 if self.director else 90, self.quiet_seconds))
        if now - max(self._last_spoke, self._user_last, self._last_ambient) < quiet:
            return False
        s = self.link.state() if self.link else {}
        if not s or not s.get("inGame") or s.get("dead") or _cutscene(s) or self._ended:
            return False  # _ended：退出小结已经说了，别再找话
        if (s.get("idleSeconds") or 0) > 200:
            return False  # 站了三分多钟，多半人不在，别对着空气说
        fighting = bool(s.get("boss") or s.get("combat"))
        if fighting:
            self._last_fight = now
        if s.get("boss") and now - self._last_spoke < quiet * 2:
            return False  # 打 Boss 时让人专心，间隔放宽一倍
        self._last_ambient = now
        self._cur_kind = "ambient"
        if fighting:
            topic = random.choice(self.COMBAT_TOPICS) + "。正在打架，不要聊和战斗无关的事"
        else:
            calm = now - self._last_fight > 180
            pool = [t for t in self.AMBIENT_TOPICS if not (calm and t in self.FIGHT_TOPICS)]
            fresh = [t for t in pool if now - self._topic_used.get(t, -1e9) > 600]
            topic = random.choice(fresh or pool)
            self._topic_used[topic] = now
        self._ambient_streak += 1
        self._react({"type": "ambient", "topic": topic, "fighting": fighting, **self._ambient_ctx(now)})
        return True

    # 有事才说模式下，1 分钟没说话时找的话题：只聊眼前和今天真发生的事，不讲冷笑话、不自夸、不问喜好（不咸不淡的别说）
    MOMENT_TOPICS = ("翻翻 Boss 挑战档案，挑一个说说", "聊聊他今天死了几次（没死就夸他）", "猜猜前面会遇到什么",
                     "点评他刚才打得怎么样")
    MOMENT_LOOK_TOPIC = "看着附图里现在的游戏画面，挑画面里一个具体的东西（地方、敌人、道具、人物、字）说一句，只说看得到的，不编"
    # 打架时：只打气或提醒战斗里的事
    MOMENT_COMBAT_TOPICS = ("给他喊一句战斗打气，短一点", "提醒他看准敌人出招再动手，短一点",
                            "提醒他血量和药，短一点（血多就别提药）")

    def _moment_gap(self) -> float:
        """有事才说模式下多久主动找一句。跟着“找话间隔”和“话多少”走：默认（35 秒、0.8）是 60 秒；
        玩家让她多说、她把间隔调到 15、话多少调到 0.95，以前这里有 60 秒的下限压着，调了没用，还是一分钟一句。
        现在 15 秒 / 0.95 大约 18 秒一句；最短 10 秒。"""
        base = float(self.cfg.get("banter", {}).get("moments_quiet_seconds", 60) or 60)
        scale = min(3.0, max(0.6, 1 + 2 * (0.8 - self.chattiness)))
        return max(10.0, base * (self.quiet_seconds / 35.0) * scale)

    def _moment_ambient(self, now: float) -> bool:
        """有事才说模式的大定时器：至少 1 分钟没人说话才主动找一句，打架时 2 分钟，而且只说跟眼前有关的。
        她自己调的“找话间隔”比 1 分钟长就按她调的；连着没人理就再拉长（最多 4 分钟）。"""
        quiet = self._moment_gap()
        quiet = min(240.0, quiet * 2 ** max(0, self._ambient_streak - 2))
        s = self.link.state() if self.link else {}
        fighting = bool(s.get("boss") or s.get("combat"))
        if fighting:
            quiet *= 2
        if now - max(self._last_spoke, self._user_last, self._last_ambient) < quiet:
            return False
        if not s or not s.get("inGame") or s.get("dead") or _cutscene(s) or self._ended:
            return False
        if (s.get("idleSeconds") or 0) > 200:
            return False
        self._last_ambient = now
        self._cur_kind = "ambient"
        img = None
        if fighting:
            self._last_fight = now
            topic = random.choice(self.MOMENT_COMBAT_TOPICS) + "。正在打架，只说跟这场战斗有关的话或者给他加油，别的不说"
        else:
            if self._story_can_see():
                from .vision import grab_screen
                img, _why = grab_screen(int((self.cfg.get("vision", {}) or {}).get("max_side", 1024)))
            if img:
                topic = self.MOMENT_LOOK_TOPIC
            else:
                calm = now - self._last_fight > 180
                pool = [t for t in self.MOMENT_TOPICS if not (calm and t in self.FIGHT_TOPICS)]
                fresh = [t for t in pool if now - self._topic_used.get(t, -1e9) > 600]
                topic = random.choice(fresh or pool)
                self._topic_used[topic] = now
        self._ambient_streak += 1
        ev = {"type": "ambient", "topic": topic, "fighting": fighting, **self._ambient_ctx(now)}
        if img:
            ev["_img"] = img
        self._react(ev)
        return True

    def _is_moment(self, kind: str, ev: dict) -> bool:
        if kind not in MOMENT_EVENTS:
            return False
        if kind == "boss_gone":
            return bool(ev.get("likelyDefeated"))  # 打赢了才说；跑出范围、血条闪没不说
        if kind == "map_changed":
            seen = self.__dict__.setdefault("_maps_seen", set())
            m = ev.get("map") or ""
            if m in seen:
                return False  # 这局来过的地方，来回跑不用每次都说
            seen.add(m)
        return True

    def _watch_story(self) -> None:
        """看完一段剧情过场后说一句跟剧情有关的话。过场里每 5 秒截一张图（只留最后两张），结束后让模型看着最后的画面说。
        截图只在本机，不上传。没开看图或模型看不了图：不说（宁可不说，也不说跟剧情无关的胡话）。"""
        now = time.time()
        d = self.__dict__
        s = self.link.state() if getattr(self, "link", None) else {}
        cut = self.in_cutscene() and s.get("hiddenReason") != "paused"   # 按 ESC 暂停不是剧情
        if cut:
            if not d.get("_story_t0"):
                d["_story_t0"], d["_story_imgs"], d["_story_shot"] = now, [], 0.0
            d["_story_last"] = now
            if now - d["_story_t0"] > 2 and now - d["_story_shot"] > 5 and self._story_can_see():
                d["_story_shot"] = now
                from .vision import grab_screen
                img, _why = grab_screen(int((self.cfg.get("vision", {}) or {}).get("max_side", 1024)))
                if img:
                    d["_story_imgs"] = (d["_story_imgs"] + [img])[-2:]
            return
        t0 = d.get("_story_t0")
        if not t0 or now - d.get("_story_last", now) < 2:
            return  # 过场中间闪一下回到游戏画面（2 秒内）不算结束
        dur = d["_story_last"] - t0
        imgs = d.get("_story_imgs") or []
        d["_story_t0"], d["_story_imgs"] = None, []
        if dur >= STORY_MIN_SECONDS:
            self.game_event({"type": "story_done", "seconds": int(dur), "_img": imgs[-1] if imgs else None})

    def _talk_shot_now(self) -> str | None:
        """截一张当前画面，回答这一句时当参考（问它东西时让它看得到我现在的画面）。
        [vision] on_talk = false 可关；看不了图的模型不截。"""
        if not (self.cfg.get("vision", {}) or {}).get("on_talk", True) or not self._story_can_see():
            return None
        try:
            from .vision import grab_screen
            img, _why = grab_screen(int((self.cfg.get("vision", {}) or {}).get("max_side", 1024)))
            return img
        except Exception as e:  # noqa: BLE001
            log.debug("说话时截图失败：%s", e)
            return None

    def talk_key_up(self) -> None:
        """松开说话键那一刻截图（说完话时的画面才是要问的；比识别完再截快）。跟着这一句走，用完就扔。"""
        self._key_shot = self._talk_shot_now()

    def _story_can_see(self) -> bool:
        vc = self.cfg.get("vision", {}) or {}
        if not (self.llm_on and vc.get("enabled", True) and vc.get("story", True)):
            return False
        try:
            return bool(self.llm.can_see())
        except Exception:  # noqa: BLE001
            return False

    def _react_story(self, ev: dict, cancel_id: int) -> None:
        img = ev.get("_img")
        if not img or not self.llm_on:
            log.info("看完一段剧情（%s 秒），没截到画面，不说：免得说跟剧情无关的话", ev.get("seconds"))
            return
        call = self.persona.names["call"]
        desc = (f"[游戏事件，不是玩家说的话] {call}刚看完一段大约 {ev.get('seconds')} 秒的剧情过场，图是过场快结束时的画面。"
                "只根据画面里看得到的人物、场景、字幕，说一句感想或吐槽（三十字以内）。"
                "画面里没有的人名、情节、来历一律不编；看不清就只说画面里看得到的东西。")
        msgs = [{"role": "system", "content": self._system()}, *list(self.history)[-2:],
                {"role": "user", "content": desc + self._style_rules()}]
        msgs = self.llm.with_image(msgs, img, self.llm.provider)
        try:
            answer = self._speak_stream(self.llm.stream(msgs, None, max_tokens=120), cancel_id, "event")
        except Exception as e:  # noqa: BLE001
            log.warning("看完剧情想说一句，大模型没响应：%s", e)
            return
        if answer:
            self.history.append({"role": "assistant", "content": "（看完剧情）" + answer})
            self._remember_line(answer)

    def _ambient_ctx(self, now: float) -> dict:
        """找话题 / 快捷键时给模型的“最近发生了什么”，以及最近聊过的主题（别再说）。"""
        calm = now - self._last_fight > 180
        evs = [EVENT_NAMES.get(k, k) for t, k in self._events if now - t < 300 and k not in ("idle_long", "ambient")]
        recent = "、".join(dict.fromkeys(evs)) if evs else "无"
        themes = [th for th, t in self._theme_used.items() if now - t < 600]
        s = self.link.state() if getattr(self, "link", None) else {}
        hp = s.get("hp") / s["hpMax"] if s.get("hp") is not None and s.get("hpMax") else None
        mem = self.memory.data
        names = sorted(set((mem.get("bosses") or {}).keys()) | set((mem.get("boss_log") or {}).keys()) | {s.get("boss") or ""})
        return {"_calm": calm, "_recent": recent, "_themes": themes, "_hp": hp, "_boss": s.get("boss") or "",
                "_boss_names": [n for n in names if n], "_minutes": int(s.get("sessionMinutes") or 0),
                "_deaths": int(s.get("deaths") or self.session.get("deaths", 0) or 0),
                "_total_deaths": int(mem.get("total_deaths", 0) or 0)}

    def say_now(self):
        """按“现在说一句”键：不管冷却和话痨程度，马上看一眼游戏状态说一句（拍视频补镜头用）。"""
        self.interrupt()
        self._push(0, ("event", {"type": "poke"}))

    def _nobar_ratio(self):
        """血条认不出的 Boss：最近一次扫到它时的血量比例（6 秒内的才算数）。"""
        w = self.__dict__.get("_nobar") or {}
        if w.get("ratio") is not None and time.time() - w.get("seen_t", 0) < 6:
            return w["ratio"]
        return None

    def _watch_nobar_boss(self):
        """站在记下的 Boss 位置跟前、mod 却没报血条（实机：追命）：每隔几秒让 mod 扫一次附近，
        记下它还剩多少血（死了能说“差一点”）；残血后连续两次扫不到、人还活着，就当打赢了，补一个 boss_gone，
        Boss 档案和打赌照常结算。只在 Boss 跟前扫，不是每帧（性能红线）。"""
        link = getattr(self, "link", None)
        if not link:
            return
        s = link.state() or {}
        now = time.time()
        w = self.__dict__.setdefault("_nobar", {})
        if w.get("rid"):
            nb = s.get("nearby") or {}
            if nb.get("id") == w["rid"]:
                w["rid"] = None
                self._nobar_result(w, nb.get("list") or [], s, now)
            elif now - w.get("sent", 0) < 5:
                return
            else:
                w["rid"] = None
        if not s.get("inGame") or s.get("boss") or s.get("dead") or self.in_cutscene() or getattr(self, "_answering", False):
            return
        try:
            boss = self._boss_by_spot(s)
        except Exception as e:  # noqa: BLE001
            log.debug("按位置认 Boss 出错：%s", e)
            boss = ""
        if not boss:
            w.pop("boss", None)
            return
        if w.get("boss") != boss:
            self.__dict__["_nobar"] = w = {"boss": boss, "ratio": None, "seen_t": 0, "miss": 0}
        if now - w.get("sent", 0) < NOBAR_SCAN_SECONDS:
            return
        w["rid"], w["sent"] = f"nb{now:.3f}", now
        link.send("scan_nearby", w["rid"], str(BOSS_SPOT_RADIUS * 2))

    def _nobar_result(self, w: dict, lst: list, s: dict, now: float):
        boss = w.get("boss")
        if not boss:
            return
        hit = None
        for e in lst:
            name = str(e.get("name") or "")
            if boss in (name, self.boss_cn(name)):
                hit = e
                break
        if hit:
            try:
                w["ratio"] = float(hit.get("hp")) / float(hit.get("max"))
            except (TypeError, ValueError, ZeroDivisionError):
                w["ratio"] = None
            w["seen_t"], w["miss"] = now, 0
            return
        r = w.get("ratio")
        if r is None or r >= NOBAR_WIN_RATIO or s.get("dead") or now - w.get("seen_t", 0) > 20:
            return
        w["miss"] = w.get("miss", 0) + 1
        if w["miss"] >= 2:
            log.info("Boss %s 残血后不见了，人还活着：算打赢了（mod 没报血条，靠扫附近判断的）", boss)
            self.__dict__["_nobar"] = {}
            self.game_event({"type": "boss_gone", "boss": boss, "likelyDefeated": True, "_nobar": True})

    def _boss_here(self) -> str:
        """mod 没报 Boss 血条（实机：追命整场一条 boss_appeared 都没有），但人站在记下的 Boss 位置跟前，
        或者三分钟内刚靠位置 / 扫附近认出过它：就当是在打它。只认还没打过的。"""
        link = getattr(self, "link", None)
        s = (link.state() if link else {}) or {}
        if s.get("boss"):
            return ""   # 血条在：mod 自己会报，不用猜
        try:
            name = self._boss_by_spot(s)
        except Exception as e:  # noqa: BLE001
            log.debug("按位置认 Boss 出错：%s", e)
            name = ""
        now = time.time()
        if name:
            self._near_boss = (name, now)
            return name
        near = getattr(self, "_near_boss", None)
        if near and now - near[1] < NEAR_BOSS_SECONDS and near[0] not in set(self._beaten_names().split("、")):
            return near[0]
        return ""

    def game_event(self, ev: dict):
        kind = ev.get("type", "")
        now = time.time()
        near_boss = ""
        if not ev.get("boss") and kind in ("player_died", "combat_end"):
            near_boss = self._boss_here()
            if near_boss and kind == "player_died":
                ev["boss"] = near_boss   # 记进这个 Boss 的档案：死 3 次才会问要不要听打法
                ev["_nobar"] = True
                r = self._nobar_ratio()
                if r is not None:
                    ev.setdefault("bossHpRatio", r)
                log.info("死在 Boss 跟前，算死在 %s 手里（mod 没报血条，靠位置认的）", near_boss)
        if ev.get("boss"):
            ev["boss"] = self.boss_cn(ev["boss"]) or ev["boss"]   # 认得的内部代号换成中文名，档案和台词都用中文
            if kind == "boss_gone" and ev.get("likelyDefeated"):
                if (getattr(self, "_recent_boss_seen", None) or ("", 0))[0] == ev["boss"]:
                    self._recent_boss_seen = None
            elif kind in ("boss_appeared", "player_died", "low_hp", "big_hit", "boss_gone"):
                self._recent_boss_seen = (ev["boss"], now)
            if kind == "boss_appeared":
                self._remember_spot(ev["boss"])
        self._events.append((now, kind))
        if kind in FIGHT_EVENTS:
            self._last_fight = now
        if kind == "idle_long" and self._busy_fighting(now):
            log.debug("事件 idle_long 不说：低血 / 刚挨打 / 在打架，不算发呆")
            return
        if kind == "player_died":
            w = self.__dict__.get("_nobar")
            if w:
                w["ratio"], w["miss"] = None, 0   # 人死了 Boss 会回满血：上次的残血不算数
        if kind in ("player_died",):
            self.memory.data["total_deaths"] = self.memory.data.get("total_deaths", 0) + 1
            self.session["deaths"] += 1
            # 每次怎么死的照实记下：问她“我上次怎么死的”时只能照这个说（没有 Boss 她编出“血煞魔君”）
            self.session.setdefault("death_log", []).append(
                {"t": time.strftime("%H:%M"), "boss": ev.get("boss"), "cause": ev.get("cause"),
                 "boss_left": ev.get("bossHpRatio")})
            self.memory.save()
        if kind == "boss_gone" and ev.get("likelyDefeated"):
            b = self.memory.data.setdefault("bosses", {})
            b[ev.get("boss", "?")] = b.get(ev.get("boss", "?"), 0) + 1
            self.memory.save()
        self._boss_log(kind, ev)
        for t in Feats(self.memory.data).observe(kind, ev):
            self.memory.save()
            log.info("新称号：%s（%s）", t["name"], t["why"])
            if self.banter_on and "title_earned" not in self.off:
                self._push(1, ("event", {"type": "title_earned", "title": t["name"], "why": t["why"]}))
        if kind == "session_start":
            last = self.memory.data.get("last_seen")
            ev.setdefault("days_away", int((time.time() - last) / 86400) if last else -1)
            self.memory.data["last_seen"] = time.time()
            prev = self.memory.data.get("last_session")
            if prev and not self.session.get("deaths") and not self.session.get("met"):
                ev.setdefault("_last_session", prev)
            self.memory.save()
        if kind in ("player_died", "boss_gone", "map_changed", "session_end"):
            self._save_last_session()
        offer = getattr(self, "_tip_offer", None)
        if offer and kind in ("player_respawned", "combat_start", "combat_end", "idle_long", "big_hit") and now - offer[1] < 12:
            log.debug("事件 %s 不说：刚问完要不要听打法，等他回答", kind)
            return
        if kind == "combat_end" and near_boss:
            # 没血条的 Boss 战，挨打间隙就会报“打完”（实机 2～30 秒一次）：Boss 还没倒，不能说“活着出来了”“赌赢了”
            log.debug("事件 combat_end 不说：在 Boss %s 跟前打打停停，不算打完", near_boss)
            return
        if self.in_cutscene():
            # 过 CG 一个字都不要说。开场白、退出小结、“现在说一句”也不例外
            log.debug("事件 %s 不说：在过场动画或暂停", kind)
            return
        if kind == "boss_appeared":
            self.__dict__.setdefault("_half_seen", set()).discard(ev.get("boss"))
            if self.auto_look(f"Boss {ev.get('boss') or ''}出场了，看看画面，预判它会怎么打、该注意什么。"):
                return
        if self.moments() and not self._is_moment(kind, ev) and getattr(self, "chattiness", 0.8) < 0.9:
            # 话多少调到 0.9 以上（玩家让她多说）：小事也能说，照样受冷却和最短间隔管着
            log.debug("事件 %s 不说：有事才说模式，这不算大事", kind)
            return
        rule = EVENT_RULES.get(kind)
        if not rule or not self.banter_on:
            log.debug("事件 %s 不说：%s", kind, "没有规则" if not rule else "主动吐槽关了")
            return
        if kind in self.off:
            log.debug("事件 %s 不说：设置里关了", kind)
            return
        if kind == "healed" and ev.get("wasted"):
            rule = (6, 0.9, rule[2])  # 满血还喝药，必须吐槽
        if kind in URGENT_EVENTS and self._quick_line(ev):
            return
        prio, prob, cooldown = rule
        if self.moments():
            prob = 1.0  # 有事才说：剩下的都是大事，不再随机抽（话多少调低后 Boss 出场都常常不说）
        now = time.time()
        if now - self._last_event.get(kind, 0) < cooldown:
            log.debug("事件 %s 不说：冷却中", kind)
            return
        # 换地图、复活：回放里刚打完招呼就换地图，被“离上一句太近 / 正在说话”整个丢了。这两个只看冷却，排队等着说
        if kind not in ("session_start", "poke") and kind not in INSTANT_KINDS:
            if now - self._last_spoke < self.min_gap * (1.4 - self.chattiness) and prio < 9:
                log.debug("事件 %s 不说：离上一句太近", kind)
                return
            # 概率 1 的事件（站着不动这类玩家自己会注意到的）一定说
            if prob < 1.0 and not ev.get("_tip_due") and random.random() > prob * (0.35 + 0.9 * self.chattiness):
                log.debug("事件 %s 不说：随机没抽中（话痨程度 %.0f%%）", kind, 100 * self.chattiness)
                return
            if self.speaker.busy and prio < 9:
                log.debug("事件 %s 不说：正在说话", kind)
                return
        if prio < 9 and self.answering_user():
            log.debug("事件 %s 不说：正在回答玩家的问题", kind)
            return
        if prio < 9 and self.paused():
            log.debug("事件 %s 不说：她答应了先安静一会", kind)
            return
        self._last_event[kind] = now
        self._push(10 - prio, ("event", ev))

    def _say_plain(self, line: str, remember: bool = True):
        """不经过大模型，直接念一句（开场白固定模式、大模型没开时）。remember=False：不记进聊天记录（嘟囔一句称呼）。"""
        m = TAG_RE.match(line)
        emote = EMOTE_TAGS[m.group(1)] if m else "happy"
        line = line[m.end():] if m else line
        self.speaker.say(line, emote)
        self._last_spoke = time.time()
        if remember:
            self.history.append({"role": "assistant", "content": line})
        self._log_line(line)

    def address(self) -> AddressRule | None:
        """称呼规则（性格勾了“女王性格”才有）：换了角色、勾掉/勾上标签、改了规则就重建，同一个角色保留罢工状态。"""
        data = self.persona.get("address_rule", default=None)
        cur = getattr(self, "_address_rule", None)
        key = (self.persona.key, repr(data), repr(self.persona.get("traits", default=None)))
        if cur is None or getattr(self, "_address_key", None) != key:
            cur = AddressRule.from_persona(self.persona)
            self._address_rule, self._address_key = cur, key
        return cur

    def on_strike(self) -> bool:
        a = self.address()
        return bool(a and a.on_strike)

    def _quick_line(self, ev: dict) -> bool:
        """残血、该喝药这种事，等 AI 想好一两秒就晚了：直接念人设里写好的短句。"""
        kind = ev.get("type", "")
        if not self.quick_urgent:
            return False
        if kind == "low_hp" and not ev.get("combat") and not ev.get("boss"):
            return False  # 不在打架时残血不急，交给 AI 慢慢说
        lines = self.persona.get("quick_lines", kind, default=None) or []
        if not lines:
            return False
        now = time.time()
        if now - self._last_event.get(kind, 0) < EVENT_RULES[kind][2] or now - self._urgent_last < 6:
            return True  # 刚喊过，别连着喊
        self._last_event[kind] = self._urgent_last = now
        line = self._p(random.choice(lines))
        m = TAG_RE.match(line)
        emote = EMOTE_TAGS[m.group(1)] if m else "excited"
        line = line[m.end():] if m else line
        if self.answering_user() or (self.speaker.busy and getattr(self, "_answer_playing", False)):
            # 正在回答玩家，或回答已经想完、还在念排队的句子（真模型 0.1 秒就吐完）：插到最前面喊，回答接着说完
            self.speaker.say_urgent(line, emote)
            self._log_line(line)
            self._last_spoke = now
            return True
        if self.speaker.busy:
            self.interrupt()  # 正在闲聊就打断，先喊救命
        self.speaker.say(line, emote)
        self._cur_kind = kind
        self._log_line(line)
        self._last_spoke = now
        self.history.append({"role": "assistant", "content": line})
        return True

    # ------------------------------------------------------------ Boss 挑战档案
    def _boss_log(self, kind: str, ev: dict):
        """每个 Boss 记：挑战几次、死几次、最好一次把它打到剩多少血、第几次打过。吐槽时带上，问她也答得出来。"""
        boss = ev.get("boss")
        if not boss or kind not in ("boss_appeared", "player_died", "boss_gone"):
            return
        log_ = self.memory.data.setdefault("boss_log", {})
        rec = log_.setdefault(boss, {"attempts": 0, "deaths": 0, "best": None, "beaten_at": None, "first": time.strftime("%Y-%m-%d")})
        now = time.time()
        if kind == "boss_appeared":
            if now - rec.get("_last_seen", 0) > 20:  # 血条闪一下不算新挑战
                rec["attempts"] += 1
            if rec["attempts"] == 1 and not rec.get("bet"):
                rec["bet"] = random.randint(3, 7)  # 第一次见面就打个赌：猜他第几次能过
            rec["_last_seen"] = now
            if boss not in self.session["met"]:
                self.session["met"].append(boss)
        elif kind == "player_died":
            rec["deaths"] += 1
            if ev.get("_nobar"):
                rec["attempts"] = max(rec["attempts"], rec["deaths"])   # 没血条：没有“出场”事件，每死一次算挑战了一次
            r = ev.get("bossHpRatio")
            if isinstance(r, (int, float)):
                ev["_newBest"] = rec["best"] is None or r < rec["best"] - 0.02
                ev["_prevBest"] = rec["best"]
                rec["best"] = r if rec["best"] is None else min(rec["best"], r)
            # 死到第 3 / 6 / 10 次该问要不要听打法。按“到了哪一档还没问过”算，不按正好等于：
            # 那一次被冷却、随机或正在说话挡掉了，下一次死照样问（以前错过第 3 次就要等到第 6 次）
            tier = sum(1 for n in AUTO_TIP_DEATHS if rec["deaths"] >= n)
            if tier > rec.get("tip_tier", 0) and not rec.get("beaten_at"):
                ev["_tip_due"] = tier
        elif kind == "boss_gone" and ev.get("likelyDefeated") and not rec.get("beaten_at"):
            if ev.get("_nobar"):
                rec["attempts"] = max(rec["attempts"], rec["deaths"] + 1)
            rec["beaten_at"] = max(1, rec["attempts"])
            self.session["beaten"].append(boss)
            ev["_falls"] = sum(1 for d in self.session.get("death_log", []) if d.get("boss") == boss and d.get("cause") == "fall")
        ev["_rec"] = {k: v for k, v in rec.items() if not k.startswith("_")}
        self.memory.save()

    def _ask_tip(self, ev: dict, said: str) -> str:
        """死到该问打法的次数：模型没问出口就补一句固定的问话。问出口了才记“这一档问过了”。"""
        boss = ev["boss"]
        extra = ""
        if not TIP_ASKED_RE.search(said or ""):
            short = boss.split()[-1] if " " in boss else boss   # “组织猎杀者 追命”念“追命”
            lines = (self.persona.get("offline_lines", "tip_offer", default=None) or TIP_OFFER_LINES)
            line = self._p(random.choice(lines)).replace("{boss}", short).replace("{call}", self.persona.names["call"])
            self._say_plain(line)
            extra = _bare(line)
            log.info("模型没问要不要听打法，补问：%s", extra)
        self._tip_offer = (boss, time.time())
        lg = self.memory.data.get("boss_log", {}).get(boss)
        if lg is not None:
            lg["tip_tier"] = ev["_tip_due"]
            self.memory.save()
        return extra

    def _chat_bet(self, text: str) -> str:
        """玩家在 Boss 跟前说“赌一把”：真的记下赌局（赌他第几次能过），以后死了、打过了都会提。
        以前只有血条出来时才开局，血条认不出来的 Boss（追命）根本不开，玩家说了也只是闲聊。"""
        if not BET_RE.search(text):
            return ""
        boss = ""
        for f in (self._current_boss, self._boss_here):
            try:
                boss = f()
            except Exception as e:  # noqa: BLE001
                log.debug("打赌认 Boss 出错：%s", e)
            if boss:
                break
        boss = self.boss_cn(boss) or boss
        if not boss or boss == "Boss":
            return ""
        log_ = self.memory.data.setdefault("boss_log", {})
        rec = log_.setdefault(boss, {"attempts": 0, "deaths": 0, "best": None, "beaten_at": None, "first": time.strftime("%Y-%m-%d")})
        call = self.persona.names["call"]
        if rec.get("beaten_at"):
            return f"【打赌】{call}想打赌，但 {boss} 他早就打过了（第 {rec['beaten_at']} 次打过的）。告诉他这个，别赌已经打过的。"
        now_try = max(rec.get("attempts") or 0, (rec.get("deaths") or 0) + 1)
        if not rec.get("bet"):
            rec["bet"] = now_try + random.randint(1, 4)   # 赌他还得再死几次：比现在这次往后 1～4 次
            rec["bet_by"] = "chat"
            self.memory.save()
            log.info("跟玩家打赌：%s，赌他第 %s 次才能打过（现在是第 %s 次）", boss, rec["bet"], now_try)
            return (f"【打赌】{call}要跟你打赌能不能打过 {boss}。你接下这个赌：你赌他第 {rec['bet']} 次才能打过"
                    f"（现在是第 {now_try} 次挑战，之前死在它手里 {rec.get('deaths') or 0} 次）。"
                    f"一定要把“第 {rec['bet']} 次”这个数字说出来，再用你的风格说说赌注。两句以内。")
        return (f"【打赌】你们已经赌过 {boss}：你赌他第 {rec['bet']} 次才能打过，现在是第 {now_try} 次挑战。"
                f"提醒他这个赌局还算数，别重新开一个。两句以内。")

    @staticmethod
    def boss_note(kind: str, ev: dict) -> str:
        rec = ev.get("_rec")
        if not rec:
            return ""
        if kind == "boss_appeared":
            if rec["attempts"] <= 1:
                bet = f"。跟玩家打个赌：你赌他第 {rec['bet']} 次才能打过，把这个数字说出来" if rec.get("bet") else ""
                return f"（第一次挑战这个 Boss{bet}）"
            s = f"（这是第 {rec['attempts']} 次挑战它，之前死在它手里 {rec['deaths']} 次"
            if rec.get("best") is not None:
                s += f"，最好一次把它打到{_hp_words(rec['best'])}"  # 不给百分比：回放里“残 8%”就是从这儿来的
            return s + ("；其实早就打过了，这是重打）" if rec.get("beaten_at") else "）")
        if kind == "player_died":
            s = f"（在这个 Boss {ev.get('boss') or ''}手里第 {rec['deaths']} 次死"
            if rec.get("bet") and not rec.get("beaten_at"):
                b = rec["bet"]
                s += (f"。你们打过赌，你赌他第 {b} 次才能打过；他已经死了 {rec['deaths']} 次，不管什么时候过你都赢定了，得意地提一句赌局"
                      if rec["deaths"] + 1 >= b else
                      f"。你们打过赌，你赌他第 {b} 次才能打过；他要是第 {b} 次之前就过了算你输。提一句赌局")
            if ev.get("_newBest") and ev.get("_prevBest") is not None:
                s += "，但这次把 Boss 打得比以前哪次都残，有进步，可以夸一句"
            return s + "）"
        if kind == "boss_gone" and rec.get("beaten_at"):
            falls = ev.get("_falls", 0)
            s = (f"（一共挑战了 {rec['beaten_at']} 次、死了 {rec['deaths']} 次才打过，不是一次就过的" if rec["deaths"]
                 else "（第一次挑战就打过了，一条命都没丢")
            if rec.get("bet"):
                b, a = rec["bet"], rec["beaten_at"]
                s += (f"。你当初赌他第 {b} 次才能过，结果第 {a} 次就过了：你赌输了，愿赌服输夸他一句" if a < b else
                      f"。你当初赌他第 {b} 次能过，结果正好第 {a} 次：你赌赢了，得意一下" if a == b else
                      f"。你当初赌他第 {b} 次能过，结果拖到第 {a} 次：你赌赢了还多赢了，损他一句")
            if falls:
                s += f"。其中 {falls} 次是自己从高处摔死的，不是被它打死的"
            if rec.get("best") is not None and rec["deaths"]:
                s += f"。没打过之前最好一次把它打到{_hp_words(rec['best'])}"
            return s + "。用一句话给这场仗做个小复盘）"
        return ""

    def session_summary(self) -> dict:
        s = self.session
        return {"minutes": int((time.time() - s["start"]) / 60), "deaths": s["deaths"],
                "beaten": "、".join(s["beaten"]) or "没有", "met": "、".join(s["met"]) or "没有"}

    def interrupt(self, why: str = ""):
        import traceback
        self._cancel_why = why or " ← ".join(f"{f.name}" for f in traceback.extract_stack(limit=5)[:-1][::-1])
        self._cancel += 1
        self.speaker.stop()
        # 清掉还没处理的事件吐槽
        try:
            while True:
                self._jobs.get_nowait()
        except queue.Empty:
            pass

    def set_banter(self, on: bool):
        self.banter_on = on

    # ------------------------------------------------------------ 内部
    def _push(self, prio: int, job):
        self._counter += 1
        self._jobs.put((prio, self._counter, job))

    def _worker(self):
        while True:
            try:
                _, _, (kind, payload) = self._jobs.get(timeout=3)
            except queue.Empty:
                try:
                    self._watch_story()
                    self._check_boss_half()
                    self._watch_nobar_boss()
                    if self._maybe_ambient():
                        continue
                    self._fill_pool()
                except Exception as e:  # noqa: BLE001
                    log.debug("备台词失败：%s", e)
                continue
            self._cur_kind = payload.get("type", "") if kind == "event" else ""
            self._answering = kind in ("user", "look")
            self._answer_playing = self._answering   # 回答想完后还在念时也算“在回答”，直到下一件事开始
            try:
                if kind == "user":
                    text, shot = payload if isinstance(payload, tuple) else (payload, None)
                    self._reply(text, shot=shot)
                elif kind == "look":
                    self._reply(payload, look=True)
                elif kind == "autolook":
                    self._reply(payload, look=True, auto=True)
                else:
                    self._react(payload)
            except Exception as e:
                import httpx
                from .llm import LLMDown, LowVRAM
                if isinstance(e, (LowVRAM, LLMDown, httpx.ConnectError)):
                    if kind == "user":   # 玩家问的不能一声不吭
                        line = ("显卡这会儿太忙啦，{me}缓一下，你过几秒再问我~" if isinstance(e, LowVRAM)
                                else "{me}的脑子还没开机（大模型连不上），等我一会儿再问~")
                        self.speaker.say(self._p(line).replace("{me}", self.persona.names["me"]), "neutral")
                    log.warning("这次没想出话：%s", e)
                    continue
                log.exception("处理失败")
                if self.ui:
                    self.ui.status(f"出错了：{e}")
            finally:
                self._answering = False

    def _game_context(self) -> str:
        s = self.link.state() if self.link else {}
        if not s or not s.get("inGame"):
            return "（游戏没在运行，或者玩家还在主菜单。）"
        bits = []
        cn = self.map_cn(s.get("map"))
        if cn:
            bits.append(f"当前地图：{cn}")
        if s.get("hp") is not None and s.get("hpMax"):
            bits.append(f"玩家血量：{s['hp']:.0f}/{s['hpMax']:.0f}（{100 * s['hp'] / max(1, s['hpMax']):.0f}%）")
        if s.get("dead"):
            bits.append("玩家现在是死亡状态")
        if s.get("boss"):
            bh = ""
            if s.get("bossHp") is not None and s.get("bossHpMax"):
                bh = f"，Boss 剩余血量 {100 * s['bossHp'] / max(1, s['bossHpMax']):.0f}%"
            bits.append(f"正在打 Boss：{self.boss_cn(s['boss']) or '（名字没认出来，别猜是谁）'}{bh}")
        elif s.get("combat"):
            bits.append("正在战斗")
        bits.append(f"本次游戏已玩 {s.get('sessionMinutes', 0)} 分钟，本次死亡 {s.get('deaths', 0)} 次")
        return "；".join(bits) + "。"

    def _system(self, extra: str = "") -> str:
        p = self.persona
        mem = self.memory.data
        facts = "；".join(mem.get("facts", [])[-12:]) or "暂无"
        bosses = "、".join(f"{k}×{v}" for k, v in list(mem.get("bosses", {}).items())[-10:]) or "暂无"
        blog = mem.get("boss_log", {}) or {}
        boss_lines = "；".join(
            f"{k}：挑战 {r.get('attempts', 0)} 次、死 {r.get('deaths', 0)} 次"
            + (f"、最好打到{_hp_words(r['best'])}" if r.get("best") is not None else "")
            + (f"、第 {r['beaten_at']} 次打过" if r.get("beaten_at") else "、还没打过")
            for k, r in list(blog.items())[-8:]) or "暂无"
        map_hint = ""   # 地图只给中文名（见游戏实时状态），代号不给：实测她会念“Xigu 之地”
        return (
            f"{self._p(p.system_prompt)}\n\n"
            f"【说话规则】你说的话会被直接念出来并显示成游戏字幕：只用口语中文，不要表情符号、不要 markdown、不要括号动作描写。"
            f"平时一到两句、四十字以内；讲攻略时也控制在一百二十字以内，挑最关键的说。"
            f"示范——玩家：我又死了。你：【得意】又躺了？这回死得挺有创意啊。"
            f"玩家：今天好累。你：【平静】那就慢慢打，{self.persona.names['me']}陪着你。\n"
            f"每次回答开头加一个情绪标签，只能是【开心】【得意】【惊讶】【生气】【难过】【平静】【激动】之一。"
            f"数字（第几次、几分钟、百分之几）只能照抄给你的资料，资料里没有的数字一个都不要说，也不要说“时辰”。"
            f"口头禅偶尔用一次就够，别每句开头都用。\n"
            f"不知道的游戏细节不要编，可以调用 search_guide 去查，查不到就老实说。\n"
            f"【游戏实时状态】{self._game_context()}\n{map_hint}"
            f"【长期记忆】玩家累计死亡 {mem.get('total_deaths', 0)} 次；打过的 Boss：{bosses}；关于玩家：{facts}\n"
            f"【Boss 挑战档案】{boss_lines}\n"
            f"【这局的死亡记录】{self._death_lines()}\n"
            f"玩家问怎么死的、谁打死的：只照【这局的死亡记录】说；记录里没写是谁打的，就说你没看清，"
            f"不准编 Boss、敌人或招式的名字。\n"
            f"【你给玩家封的江湖称号】{'、'.join(Feats(mem).title_names()[-8:]) or '还没有'}\n"
            f"{roast_rule(self.roast)}"
            f"{self._nickname_note()}"
            f"{extra}"
        )

    def _nickname_note(self) -> str:
        nick = str(self.persona.get("player_nickname", default="") or "").strip()
        return f"玩家给自己起的昵称是“{nick}”：你心情好的时候（他听话、打得好）偶尔这么叫他，平时不用。\n" if nick else ""

    def _death_lines(self) -> str:
        log_ = self.session.get("death_log") or []
        if not log_:
            return "这局还没死过" if not self.session.get("deaths") else "死过，但没记下是怎么死的"
        rows = []
        for i, d in enumerate(log_[-5:], max(1, len(log_) - 4)):
            if d.get("boss"):
                why = f"死在 Boss {d['boss']} 手里"
            elif d.get("cause") == "fall":
                why = "从高处摔死"
            else:
                why = "没记下是被什么打死的（不是 Boss）"
            rows.append(f"第 {i} 次（{d['t']}）：{why}")
        return "；".join(rows)

    # ------------------------------------------------------------ 她自己调设置
    def paused(self) -> bool:
        return time.time() < getattr(self, "_pause_until", 0.0)

    def _tune_now(self) -> dict:
        cur = {"话多少": self.chattiness, "找话间隔": int(self.quiet_seconds), "嘴毒": self.roast,
               "暂停说话": max(0, int((getattr(self, "_pause_until", 0) - time.time()) / 60)) if self.paused() else 0}
        if self.settings_now:
            try:
                cur.update(self.settings_now())
            except Exception:  # noqa: BLE001
                pass
        return cur

    def _confirm_setting(self, said: str) -> list:
        """她答应了改说话方式（“这就收一收”）却没打标记：小模型常这样。再问她一次，只要标记。"""
        msgs = [{"role": "system", "content": self_tune.describe(self._tune_now())},
                {"role": "user", "content": f"玩家说：「{self._last_user_text}」\n你回答：「{said}」\n"
                                            "玩家要是对你说话的方式提了要求（要你安静、少说、说慢点、字幕挡住了……），或者你答应了要改，就要真的做到。"
                                            "现在只输出对应的设置标记，不用说别的话；玩家其实没这个意思，就只输出【设置 无】。"}]
        try:
            out = "".join(c.text or "" for c in self.llm.stream(msgs, None, max_tokens=60, temperature=0.2))
        except TypeError:
            out = "".join(c.text or "" for c in self.llm.stream(msgs, None))
        except Exception as e:  # noqa: BLE001
            log.warning("确认设置失败：%s", e)
            return []
        changes = self_tune.extract(out)[1]
        log.info("她答应了却没打标记，再确认一次：%s → %s", said[:30], changes or "不调")
        return changes

    def _fix_direction(self, changes: list) -> list:
        """玩家要少说，她却把话多少调高了（或要多说却调低）：方向反了就按玩家的意思改一截。"""
        less = self_tune.LESS_RE.search(self._last_user_text) and not self_tune.MORE_RE.search(self._last_user_text)
        more = self_tune.MORE_RE.search(self._last_user_text) and not less
        out = []
        for n, v, m in changes:
            if n == "话多少" and less and v >= self.chattiness - 0.01:
                v2 = round(max(0.0, self.chattiness * 0.5), 2)
                log.info("玩家要少说，她却把话多少调成 %s：改成 %s", v, v2)
                v = v2
            elif n == "话多少" and more and v <= self.chattiness + 0.01:
                v = round(min(1.0, self.chattiness + 0.3), 2)
            elif n == "找话间隔" and less and self.quiet_seconds > 0 and v <= self.quiet_seconds:
                v = int(min(600, max(2 * self.quiet_seconds, self.quiet_seconds + 30)))
            out.append((n, v, m))
        return out

    def _pair_interval(self, changes: list) -> list:
        """只调了话多少：找话间隔跟着变，让玩家听得出来。
        0.45 → 0.3 只让间隔从 62 秒变成 71 秒，“少说两句”几乎没感觉。现在调低至少翻倍，调高减半。"""
        names = {n for n, _, _ in changes}
        if "话多少" not in names or "找话间隔" in names or self.quiet_seconds <= 0:
            return changes
        new = next(v for n, v, _ in changes if n == "话多少")
        mins = next(m for n, _, m in changes if n == "话多少")
        q = int(self.quiet_seconds)
        if new < self.chattiness - 0.01:
            q2 = min(600, max(2 * q, q + 30))
        elif new > self.chattiness + 0.01:
            q2 = max(15, q // 2)
        else:
            return changes
        return changes + [("找话间隔", q2, mins)]

    def _apply_setting(self, name: str, value, minutes):
        old = self._tune_now().get(name)
        if name == "暂停说话":
            self._pause_until = time.time() + 60 * value if value else 0.0
        elif name == "话多少":
            self.chattiness = float(value)
        elif name == "找话间隔":
            self.quiet_seconds = float(value)
        elif name == "嘴毒":
            self.roast = float(value)
        err = None
        if self.on_setting and name != "暂停说话":
            try:
                err = self.on_setting(name, value, minutes)
            except Exception as e:  # noqa: BLE001
                err = str(e)
        if err:
            log.warning("她想调设置没调成：%s=%s（%s）", name, value, err)
            self.speaker.say("哎，这个没调成……你在右键菜单里改一下吧。", "sad")
            return
        log.info("她自己调了设置：%s %s → %s%s（玩家：%s）", name, old, value,
                 f"，{minutes} 分钟后恢复" if minutes else "", self._last_user_text[:40])
        if minutes and name in ("话多少", "找话间隔", "嘴毒"):
            def back(n=name, v=old):
                if v is not None:
                    self._apply_setting(n, v, None)
            t = threading.Timer(60 * minutes, back)
            t.daemon = True
            t.start()

    def _trim_for_image(self, msgs: list) -> list:
        """带截图时只留最近两轮对话：图 + 一长串旧聊天，小模型容易偷懒照抄自己的旧回答（实测）。"""
        last = msgs[-1] if msgs else {}
        has_img = bool(last.get("images")) or isinstance(last.get("content"), list)
        self._trimmed_img = has_img
        if not has_img:
            return msgs
        head = [m for m in msgs[:1] if m.get("role") == "system"]
        mid = msgs[len(head):-1]
        # 以前看着截图说的话（“天赋图”“血条剩一半”）：标上“那是旧画面”，免得她当成这张图里的。
        # 不整条删：现在每句都带截图，删了聊天就没上下文了（实测 history 被清成 0 条）
        old = set(getattr(self, "_img_answers", []))
        n = 0
        for i, m in enumerate(mid):
            if m.get("role") == "assistant" and m.get("content") in old:
                mid[i] = {**m, "content": "（这是看着之前那张截图说的，现在画面已经变了）" + m["content"]}
                n += 1
        if n:
            log.info("带截图回答：%d 条以前看图说的话标成旧画面", n)
        if len(mid) > 4:
            log.info("带截图回答：聊天记录只留最近 2 轮（原来 %d 条）", len(mid))
            mid = mid[-4:]
        return head + mid + [last]

    def _is_repeat(self, sent: str) -> bool:
        """这句和她最近 6 次回答里的某句几乎一样。"""
        core = re.sub(r"[^\w]", "", sent)
        if len(core) < 8:
            return False
        recent = [m["content"] for m in list(self.history)[-12:] if m.get("role") == "assistant" and isinstance(m.get("content"), str)]
        for old in recent:
            for o in SENT_END.split(old):
                oc = re.sub(r"[^\w]", "", o)
                if len(oc) >= 8 and (core == oc or (len(core) >= 12 and (core in oc or oc in core))):
                    return True
        return False

    def _say_limited(self, sent: str, emote, state: dict) -> bool:
        """送一句去说，按句数上限截断。返回 False 表示已到上限，后面的不要了。"""
        sent = self_tune.TAG_RE.sub("", sent)
        sent = ACTION_RE.sub("", sent)   # “（压低声音凑近）”这种动作描写不念
        # 模型自己编的旁白（实机：NPU 上念出“【系统提示：检测到玩家……”）：【】里的都不念，可能跨好几句
        if state.get("in_note"):
            if "】" not in sent:
                return True
            sent, state["in_note"] = sent.split("】", 1)[1], False
        sent = STRAY_TAG_RE.sub("", re.sub(r"【[^】]*】", "", sent))
        if "【" in sent:
            sent, state["in_note"] = sent.split("【", 1)[0], True
        sent = sent.strip()
        if not state.get("said") and sent[-1:] in ("。", "：", ":") and re.sub(r"[^\w]", "", sent) in EMOTE_TAGS:
            return True   # 情绪标签没加括号（“开心。今天……”）：不念
        sent = REF_LEAD_RE.sub("", sent)
        if NOTE_RE.match(sent) or SYSTEM_TALK_RE.search(sent):
            log.info("模型编的系统提示，不念：%s", sent)
            self._note_skipped = getattr(self, "_note_skipped", 0) + 1
            return True
        if not re.sub(r"[^\w]", "", sent):
            return True   # 只剩标点（比如一个引号）：念不出声，实机 卡了 55 秒还换了备用声音
        npu = getattr(self.llm, "provider", "") == "npu"   # NPU 时不拦：重复的、编了名字的照样说
        if not npu and state.get("dedupe") and getattr(self, "_dedupe_on", True) and self._is_repeat(sent):
            log.info("这句以前说过，不再说：%s", sent)
            self._dup_skipped = getattr(self, "_dup_skipped", 0) + 1
            return True
        fake = [] if npu else [n for n in TITLE_NAME_RE.findall(sent) if not self._known_name(n)]
        if fake:
            log.info("编了不存在的名字 %s，这句不念：%s", "、".join(fake), sent)
            return True
        keep = state.get("keep") or []
        bare = re.sub(r"[^\w]", "", sent)
        if bare and any(re.sub(r"[^\w]", "", k) in bare or bare in re.sub(r"[^\w]", "", k) for k in keep):
            # 人设规定的固定开场（女王服软后的“哼，早这么乖不就好了。”）：不受查不到攻略的过滤，也不算句数
            state["keep"], state["kept"] = [], 1
            self.speaker.say(sent, emote)
            state["said"].append(sent)
            return True
        if not npu and state.get("nofound") and len(state["said"]) > state.get("kept", 0) and NOFOUND_ADVICE.search(sent) and not re.search(r"B ?站|搜|攻略站", sent):
            return False  # 查不到还接着给打法：实测“没查到……不过一般要看准前摇再出刀”，前后矛盾
        if not npu and state.get("nofound") and not NOFOUND_OK.search(sent):
            # 回放第 5 轮：第一句就编“把魂弹扔进怪肚子里就行”。查不到时只放行“没查到 / 去搜搜”这类话
            log.info("查不到攻略时说了别的，丢掉：%s", sent)
            return True
        if state["count"] >= state["limit"] or len(state["said"]) >= state["limit"] + state.get("slack", 2):
            return False  # 短句不算整句，但总句数也得有个头（实测讲攻略能说到六句）
        self._answer_started = True
        self.speaker.say(sent, emote)
        state["said"].append(sent)
        if len(re.sub(r"[^\w]", "", sent)) >= FULL_SENTENCE_CHARS:
            state["count"] += 1
        return state["count"] < state["limit"]

    def _speak_stream(self, chunks, cancel_id: int, mode: str = "chat", keep: list | None = None) -> str:
        """边生成边按句子送去说，超过句数上限就截断。返回实际说出的文本。keep：一定放行的固定台词。"""
        state = {"count": 0, "limit": self.__dict__.pop("_limit_once", None) or MAX_SENTENCES.get(mode, 2), "said": [], "slack": 0 if mode == "nofound" else 2,
                 "nofound": mode == "nofound", "dedupe": mode in ("chat", "guide", "look", "look_fight"),
                 "keep": list(keep or [])}
        buf, full, emote, first = "", "", None, True
        in_think = False
        for c in chunks:
            if cancel_id != self._cancel:
                log.debug("回答没说完就停了：被打断（%s）。已生成：%s", self._cancel_why, full[-40:])
                return full
            t = c.text
            if not t:
                continue
            # 过滤推理模型的 <think> 段
            if "<think>" in t:
                in_think = True
                t = t.split("<think>", 1)[0]
            if in_think:
                if "</think>" in c.text:
                    in_think = False
                    t = c.text.split("</think>", 1)[1]
                else:
                    continue
            buf += t
            full += t
            if first:
                m = TAG_RE.match(buf)
                if m:
                    emote = EMOTE_TAGS[m.group(1)]
                    buf = buf[m.end():]
                    first = False
                elif len(buf) > 6 or not buf.lstrip().startswith(("【", "[")):
                    first = False
            if first:
                continue
            stop = False
            while True:
                m = SENT_END.search(buf)
                if not m or (m.end() == len(buf) and buf[-1] in "…~～"):
                    break   # “……”“~~”可能还没吐完：等下一段，免得单念一个“…”
                sent, buf = buf[: m.end()], buf[m.end():]
                if sent.strip():
                    if not self._say_limited(sent, emote, state):
                        stop = True
                        break
                    emote = None
            if not stop and len(buf) > 60:  # 太长没有标点，强行切
                stop = not self._say_limited(buf, emote, state)
                emote, buf = None, ""
            if stop:
                log.debug("回答到句数上限（%s 模式，上限 %d 整句，已念 %d 整句 + 短句共 %d 句：%s），后面不念：%s", mode, state["limit"],
                          state["count"], len(state["said"]), " / ".join(state["said"])[:60], buf[:40])
                buf = ""
                break
        if buf.strip() and cancel_id == self._cancel and state["count"] < state["limit"]:
            m = TAG_RE.match(buf)
            if m:
                emote, buf = EMOTE_TAGS[m.group(1)], buf[m.end():]
            self._say_limited(buf, emote, state)
        if state.get("nofound") and len(state["said"]) <= state.get("kept", 0) and cancel_id == self._cancel:
            self._say_limited(f"攻略本里没写这个，{self.persona.names['call']}去 B 站或攻略站搜搜看吧。", emote, state)
        self._last_spoke = time.time()
        said = "".join(state["said"]).strip()
        if cancel_id == self._cancel and mode == "chat":   # 只认回答玩家闲聊时的设置标记
            changes = self_tune.extract(full)[1]
            if not changes and (self_tune.PROMISE_RE.search(said) or self_tune.USER_ASK_RE.search(self._last_user_text)):
                changes = self._confirm_setting(said)   # 嘴上答应了却没打标记 / 玩家像是提了要求：让她再确认一次该调什么
            group = lambda n: "频率" if n in ("话多少", "找话间隔") else n   # 这两项算一件事
            if len({group(n) for n, _, _ in changes}) > 1 and not re.search(r"也|还有|顺便|另外|再把|同时|和", self._last_user_text):
                # 一句话只调一件事（“好吵啊”她连语速也调慢了）。玩家明说了两件事才调两项
                log.info("一句话调了好几项，只留第一件：%s", changes)
                first = group(changes[0][0])
                changes = [c for c in changes if group(c[0]) == first]
            changes = self._fix_direction(changes)
            changes = self._pair_interval(changes)
            for name, value, minutes in changes:
                self._apply_setting(name, value, minutes)
        self._log_line(said)
        return said

    def _screenshot(self, forced: bool) -> str | None:
        """需要的话截一张图。forced=按了“看一眼”键；否则只在玩家说“你看/这是什么”之类的话时截。"""
        vc = self.cfg.get("vision", {}) or {}
        if not vc.get("enabled", True):
            return None
        if not self.llm.can_see():
            if forced:
                self.speaker.say(f"我现在用的脑子看不见画面……换个能看图的模型吧，比如 qwen3.5。", "sad")
            return None
        from .vision import grab_screen

        img, why = grab_screen(int(vc.get("max_side", 1024)))
        if img is None:
            log.info("没截到图：%s", why)
            if forced:
                self.speaker.say("我这边看到的是一片黑……把游戏改成无边框窗口试试？", "sad")
            return None
        return img

    def ack_lines(self) -> dict:
        custom = self.persona.get("acks", default={}) or {}
        n = self.persona.names
        return {k: [self._p(x).replace("{me}", n["me"]).replace("{call}", n["call"]) for x in (custom.get(k) or v)]
                for k, v in ACKS.items()}

    def _start_ack(self, kind: str, cancel_id: int):
        """过一会儿还没开口就先应一声。返回的 token 交给 _say_limited 判断“已经开口了”。"""
        token = object()
        self._ack_token, self._answer_started = token, False
        if not (self.cfg.get("banter", {}) or {}).get("acks", True):
            return

        def fire():
            if self._ack_token is token and not self._answer_started and cancel_id == self._cancel:
                self._answer_started = True
                self.speaker.say(random.choice(self.ack_lines()[kind]), "neutral")

        t = threading.Timer(ACK_DELAY.get(kind, 1.5), fire)
        t.daemon = True
        t.start()

    def answering_user(self) -> bool:
        """正在回答玩家，或者玩家的问题还在排队。"""
        if getattr(self, "_answering", False):
            return True
        try:
            return any(job[2][0] in ("user", "look") for job in list(self._jobs.queue))
        except Exception:  # noqa: BLE001
            return False

    def _reply(self, text: str, look: bool = False, auto: bool = False, shot=None):
        self._answering = not auto
        self.__dict__.pop("_boss_why", None)
        try:
            return self._reply_inner(text, look, auto, shot)
        finally:
            self._answering = False
            self._ack_token = None
            self.__dict__.pop("_detail_once", None)
            self.__dict__.pop("_limit_once", None)

    def _reply_inner(self, text: str, look: bool = False, auto: bool = False, shot=None):
        from .vision import LOOK_WORDS

        cancel_id = self._cancel
        # 称呼规则（比如女王要叫“主人”）：只是性格，不是门槛（怎么叫都被规则挡住）。
        # 一段对话的第一句没叫：先嘟囔一句写好的“你叫我什么？”，然后照常回答；接着聊的、回答她提问的不挑
        rule = None if (look or auto) else self.address()   # “看一眼”和自动搭话都不算玩家开口说话
        rule_note = rule.on_user(text, followup=self._is_followup()) if rule else ""
        if rule and rule.state == AddressRule.WARNED and self_tune.LESS_RE.search(text):
            rule.state = AddressRule.NORMAL   # 让她安静的话：不先嘟囔“你叫我什么”，直接照办
        if rule and rule.state == AddressRule.WARNED:
            self._say_plain(rule.warn_line(), remember=False)
        if not (look or auto):
            if self._pref_command(text):
                return
            offer = self.__dict__.pop("_tip_offer", None)
            short = re.sub(r"[^\w]", "", (self.address().strip_call(text) if self.address() else text))
            if offer and time.time() - offer[1] < 90 and len(short) <= 6:
                if TIP_NO_RE.search(short):
                    self._answer_started = True
                    self._say_plain(self._p("行，你自己来，{me}看着。").replace("{me}", self.persona.names["me"]))
                    return
                if TIP_YES_RE.match(short):
                    text = f"{self.boss_cn(offer[0]) or offer[0]}怎么打"
                    log.info("玩家要听打法：%s", text)
            elif offer and time.time() - offer[1] < 90:
                self._tip_offer = offer   # 说了别的：这次先不算回答，留着
            if WEB_ASK_RE.search(text) and not look:
                self._force_web_once = True
                core = re.sub(r"[^\w]", "", WEB_FILLER_RE.sub("", text))
                prev = getattr(self, "_last_guide_ask", None)
                if len(core) <= 3 and prev and time.time() - prev[1] < CONVO_GAP:
                    # “你去网上查一下呗”：没说查什么，就是接着上一句问的（“破军在哪”）
                    log.info("玩家要上网查，接着上一句：%s", prev[0][:30])
                    text = prev[0]
            last_q = getattr(self, "_last_guide_q", None)
            if (last_q and time.time() - last_q[1] < CONVO_GAP and DETAIL_RE.search(text)
                    and len(re.sub(r"[^\w]", "", text)) <= 10 and not GUIDE_WORDS.search(text)):
                # “细说”“详细点”：把刚才那个攻略问题再答一遍，这次讲细
                log.info("玩家要细说：%s", last_q[0])
                self._detail_once = True
                text = last_q[0]
        if self.llm_on and not auto:
            vc0 = self.cfg.get("vision", {}) or {}
            seeing = look or (vc0.get("auto_on_words", True) and LOOK_WORDS.search(text))
            self._start_ack("look" if seeing else ("guide" if GUIDE_WORDS.search(text) and not HERE_RE.search(text)
                                                   and not AHEAD_RE.search(text) else "think"), cancel_id)
        if not self.llm_on:
            if self.ui:
                self.ui.user_text(text)
            self._say_plain(self._p(offline_lines.CHAT_REPLY[0].format(me=self.persona.names["me"])))
            return
        if self.ui:
            self.ui.status("思考中…")
            if not auto:
                self.ui.user_text(text)
        msgs = [{"role": "system", "content": self._system()}, *self.history,
                {"role": "user", "content": text}]
        vc = self.cfg.get("vision", {}) or {}
        img = None
        fight_look = False
        if look or (vc.get("auto_on_words", True) and LOOK_WORDS.search(text)):
            if self.ui:
                self.ui.status("看一眼…")
            img = self._screenshot(forced=look)
            if look and not img:
                # 按了“看一眼”却没看到：已经说明原因了，不再让模型对着空气描述画面
                if self.ui:
                    self.ui.status("")
                return
            if img:
                fight_look, brief = self._look_brief()
                msgs[0]["content"] = self._system(brief)
                msgs = self.llm.with_image(msgs, img, self.llm.provider)
        memo_ok, told = worth_memo(text), None
        tools = [t for t in TOOLS if memo_ok or t["function"]["name"] != "remember"] if self.llm.tools_supported else None
        mode = "chat"
        bet_note = "" if img else self._chat_bet(text)
        if bet_note:
            tools = None
            msgs[0]["content"] = self._system(bet_note)
        # 听起来像在问攻略：不指望模型自己去查（实测 4 个本地模型 24 次里 0 次主动调用），程序先查
        ahead = bool(AHEAD_RE.search(text)) and not img and not GUIDE_WORDS.search(re.sub(r"哪里|在哪|什么", "", text))
        near_q = bool(NEAR_BOSS_Q_RE.search(text)) and not img and not GUIDE_WORDS.search(
            re.sub(r"哪里|在哪|什么|boss|首领", "", text, flags=re.I))
        ahead = ahead or near_q
        here = (bool(HERE_RE.search(text)) or ahead) and not img and not WHERE_RE.search(text)
        if here:
            region = self.map_cn(((self.link.state() if self.link else {}) or {}).get("map"))
            boss = ""
            if ahead:
                code = self._identify_boss(region)
                boss = self.boss_cn(code) or ("一个认不出名字的大家伙" if code else "")
                if code and self.boss_cn(code):
                    # 认出来了：程序直接报名字（实机：认出了追命，小模型照着截图说“哪有什么 boss”）
                    self._answer_started = True
                    self._last_guide_boss = (boss, time.time())
                    n = self.persona.names
                    self._say_plain(self._pick_fresh(NEAR_BOSS_LINES, "near").format(boss=boss, me=n["me"], call=n["call"]))
                    return
            if not region and not boss:
                self._answer_started = True
                self._say_plain(self._pick_fresh(HERE_UNKNOWN, "here").format(me=self.persona.names["me"],
                                                                              call=self.persona.names["call"]))
                return
            tools = None
            facts = []
            if region:
                facts.append(f"他现在在“{region}”")
            if ahead:
                facts.append(f"附近有 Boss：{boss}" if boss else "附近没扫到 Boss")
            msgs[0]["content"] = self._system(
                f"【玩家问{'前面是什么' if ahead else '自己在哪'}】游戏告诉你的（准确）：{'；'.join(facts)}。"
                f"只按这些说，一两句；别编地名、剧情、地标和路线，不知道的就说不知道、让他打开地图说声“你看看”。")
        route_q = bool(WHERE_RE.search(text)) and not NOT_ROUTE_RE.search(text)
        if route_q and not img and not self._region_known():
            self._answer_started = True
            self._say_plain(self._pick_fresh(WHERE_LINES, "where").format(me=self.persona.names["me"],
                                                                          call=self.persona.names["call"]))
            return
        # 只因为提到 Boss 就当问攻略不行：“你先别说了，我打 Boss”是要她安静
        asks_quiet = self_tune.USER_ASK_RE.search(text) and not GUIDE_WORDS.search(re.sub(r"boss|首领", "", text, flags=re.I))
        # 刚问过“在打哪个 Boss”，这句报了名字（“彭猛”）：算问攻略，顺便记住游戏里这个代号叫什么
        answered = None if img else (self._boss_answer(text) or self._boss_correction(text))
        status_q = bool(STATUS_RE.search(text)) and not answered
        force_web = bool(self.__dict__.pop("_force_web_once", False))
        if (GUIDE_WORDS.search(text) or answered or force_web) and not img and not asks_quiet and not here and not status_q and not bet_note:
            mode = "guide"
            self._last_guide_ask = (text, time.time())
            tools = None
            from .guides import GuideFinder
            # 问的是哪个 Boss：问题里点名的，或者正在打的（“这关怎么过”）。资料里得真提到它才算查到，
            # 不然小模型会把别的 Boss 的打法、通用机制套上去（实测编出“红点连击三下破防”）
            names = {answered} if answered else self._bosses_in(text)
            last = getattr(self, "_last_guide_boss", None)
            if (not names and last and time.time() - last[1] < CONVO_GAP and FOLLOWUP_RE.search(text)
                    and not BOSS_WORD_RE.search(text)):
                # 接着刚才那个 Boss 问（“那二阶段呢”“它大招怎么躲”之外没点名）：还是问那个 Boss，不拿区域名去搜别的
                names = {last[0]}
                text_q = f"{last[0]} {text}"
            else:
                text_q = None
            q = f"{answered} 打法 {text}" if answered else (text_q or text)
            if not answered and len(names) == 1:
                named = next(iter(names))
                full = next((b["name"] for b in self._guide_bosses() if named == b["name"] or named in b["aliases"]), "")
                if full:
                    self._remember_named(full)
                    if full not in q:
                        q = f"{full} {q}"
            region = self.map_cn(((self.link.state() if self.link else {}) or {}).get("map"))
            # 问的是具体的事（“真结局怎么打”“这个药怎么升级”）又没提 Boss：不去认 Boss，
            # 不然站在 Boss 旁边问真结局，会被当成问这个 Boss
            about_boss = BOSS_WORD_RE.search(text) or not GuideFinder.specific(text)
            if not names and BOSS_REF_RE.search(text) and about_boss:
                code = self._identify_boss(region)
                cn = self.boss_cn(code)
                if cn:
                    names, q = {cn}, f"{cn} {text}"
                elif code or BOSS_WORD_RE.search(text):
                    # 在打 Boss 但叫不出名字，或者问“这个 Boss”却不知道是哪个：问一句。
                    # 不拿区域名去搜，那样会把同一片区域别的 Boss 的打法讲出来
                    self._answer_started = True
                    self._ask_which_boss(code, region)
                    return
            added = ""
            if region and region not in q and not self._bosses_in(text):   # 玩家点名问哪个 Boss 就别加区域名：会把同区域别的 Boss 排到前面
                q = f"{region} {q}"   # 先找这片区域的攻略（02 悲泣溪谷、03 陆家村……按区域分的文件）
                added = region        # 程序自己加的：判断“查到了没有”时不算（实机：撞上区域名就当查到了）
            # 问得含糊（“前面是哪里”）又没对上 Boss：只查攻略本，不联网——网上搜出来的是随便一篇攻略
            ref, confident = self._lookup_scored(q, web=bool(names) or GuideFinder.specific(text) or force_web,
                                                 ignore=(added,), force_web=force_web)
            if confident and names and not any(n in ref for n in names):
                log.info("查到的资料没提到 %s，按没查到处理", "、".join(names))
                confident = False
            if ref and confident and len(names) == 1:
                self._last_guide_boss = (next(iter(names)), time.time())
            if ref and confident:
                self._last_guide_q = (text, time.time())
                told = (set(names), ref)
                # 认出来是哪个 Boss 就明说（实机：日志里认出了追命，她却说“前面的 Boss 还没出来呢”）
                who = (f"【玩家问的 Boss】是“{'、'.join(sorted(names))}”（游戏里认出来的，准确）。他问是谁就先报这个名字。\n"
                       if names else "")
                bw = self.__dict__.pop("_boss_why", None)
                if who and bw and bw[0] in BOSS_WHY_WORDS and bw[0] != "血条":
                    # 不是血条上读到的：先用半句说出凭什么认定是它，认错了玩家好纠正
                    who += f"你是这样认出它的：{BOSS_WHY_WORDS[bw[0]]}。开口先用半句话带出这个依据，再报名字。\n"
                prefs = self._prefs()
                detail = self.__dict__.pop("_detail_once", False) or bool(DETAIL_RE.search(text))
                brief = prefs.get("brief", True) and not detail and not route_q
                how = GUIDE_DETAIL if detail else (GUIDE_BRIEF if brief else "")
                spoil = SPOILER_NOTE if prefs.get("no_spoilers") and not STORY_Q_RE.search(text) else ""
                self._limit_once = 5 if detail else (2 if brief else None)
                msgs[0]["content"] = self._system(who + GUIDE_EXTRA.format(ref=ref) + how + spoil
                                                  + (WHERE_EXTRA.format(beaten=self._beaten_names()) if route_q else ""))
            else:
                # 查不到就不让模型说任何具体内容（实测会编出不存在的招式和宝箱位置）
                msgs[0]["content"] = self._system(NO_GUIDE_EXTRA)
                self._offer_search(q, names)
                mode = "nofound"   # 只准说一句“没查到”：实测第二句就开始给泛泛的打法，前后矛盾
        answer = ""
        calls = []

        if img:
            tools = None
            mode = "look_fight" if fight_look else "look"   # 打架时只说一句，先说最要紧的
        else:
            # 这一句自己的截图，只当参考：说什么、调不调设置还按文字判断（问攻略、让她安静照常）
            if shot and mode in ("chat", "guide"):
                msgs[-1] = {**msgs[-1], "content": msgs[-1]["content"] + TALK_SHOT_NOTE}
                msgs = self.llm.with_image(msgs, shot, self.llm.provider)

        if mode == "chat":
            msgs[0]["content"] += "\n" + self_tune.describe(self._tune_now())
        if rule_note:
            # 放在系统提示末尾小模型容易忽略，玩家这句话前面再贴一遍
            msgs[0]["content"] += "\n【这一句的特别要求，优先于上面的规则】" + rule_note
            last = msgs[-1]
            if isinstance(last.get("content"), str):
                msgs[-1] = {**last, "content": f"[回答前必须遵守：{rule_note}]\n玩家说：{last['content']}"}
        self._last_user_text = text
        msgs = self._trim_for_image(msgs)   # 也记下这次带没带图（_trimmed_img）

        def gen(m=None):
            for c in self.llm.stream(m or msgs, tools):
                if c.tool_calls:
                    calls.extend(c.tool_calls)
                yield c

        self._dup_skipped = self._note_skipped = 0
        # 玩家自己把问题又问了一遍：答案一样很正常，不查重
        prev_q = [re.sub(r"[^\w]", "", m["content"]) for m in self.history if m.get("role") == "user" and isinstance(m.get("content"), str)]
        self._dedupe_on = re.sub(r"[^\w]", "", text) not in prev_q
        answer = self._speak_stream(gen(), cancel_id, mode, keep=rule.keep_lines if rule else None)
        if not answer and self._dup_skipped and cancel_id == self._cancel:
            # 整段都是照抄以前的回答（实测：同一句“这破天赋图本喵才懒得看”说了三次）：提醒她一次重新说
            log.info("回答和之前说过的重复，让她重新说一次")
            retry = msgs[:-1] + [{**msgs[-1], "content": (msgs[-1]["content"] if isinstance(msgs[-1]["content"], str) else text)
                                  + "\n（别重复你前面说过的话，针对这句新问题回答。）"}]
            self._dedupe_on = False   # 重说的这次不再拦：宁可像，也别不吭声
            answer = self._speak_stream(gen(retry), cancel_id, mode, keep=rule.keep_lines if rule else None)
        elif not answer and not calls and self._note_skipped and cancel_id == self._cancel:
            log.info("整段都是系统腔，让她换成自己的口气重新说一次")
            retry = msgs[:-1] + [{**msgs[-1], "content": (msgs[-1]["content"] if isinstance(msgs[-1]["content"], str) else text)
                                  + "\n（用你自己的性格和口气直接回答，不知道就随口带过。）"}]
            answer = self._speak_stream(self.llm.stream(retry, None), cancel_id, mode, keep=rule.keep_lines if rule else None)
        if memo_ok and not any(c["name"] == "remember" for c in calls) and cancel_id == self._cancel:
            fact = memo_fact(rule.strip_call(text) if rule else text, "")   # 玩家明说“记住”，模型却没记：记原话
            if fact:
                self.memory.remember(fact)
        if img and answer:
            self._learn_map(answer)
        line = self._guide_missed(told, answer) if told and cancel_id == self._cancel else ""
        if line:
            # 查到了打法她却没讲（实机：“想挑战魔渊？这种级别的蝼蚁……”就没下文了）：把攻略本里最要紧的两句念出来
            log.info("回答里没有攻略本的内容，补上：%s", line)
            self.speaker.say(line, "neutral")
            answer = (answer + line).strip()
        if calls and cancel_id == self._cancel:
            results, searched = [], False
            for c in calls:
                args = c.get("arguments") or {}
                if c["name"] == "search_guide":
                    q = str(args.get("query") or text)
                    searched = True
                    # 走到这里的多半是闲聊（问攻略的上面已经查过了）：没提到具体的 Boss 或地方，就只翻攻略本，不联网。
                    # 实机：“讲个笑话”搜回来 4 条同名电影，她照着念，还多等 20 秒
                    ref, sure = self._lookup_scored(q, web=bool(self._bosses_in(text)) or any(r in text for r in self.REGIONS))
                    if not (ref and sure):
                        log.info("闲聊里模型想查“%s”，没有对得上的资料，照常聊", q)
                        continue
                    if not answer and not getattr(self, "_answer_started", False):   # 已经应过一声就别再应（每问都先说两句垫话）
                        self._answer_started = True
                        self.speaker.say("等我翻翻攻略本！", "excited")
                    results.append(f"[攻略查询：{q}]\n" + ref)
                elif c["name"] == "remember":
                    fact = memo_fact(rule.strip_call(text) if rule else text, str(args.get("fact", ""))) if memo_ok else ""
                    if fact:
                        self.memory.remember(fact)
                    else:
                        log.info("玩家没说要记的事，模型想记的不写：%s", args.get("fact", ""))
            if results and cancel_id == self._cancel:
                # 把查到的资料当作补充信息喂回去（兼容所有模型/接口，不依赖 tool 消息格式）
                msgs2 = msgs + [
                    {"role": "assistant", "content": answer or "等我翻翻攻略本！"},
                    {"role": "user", "content": "[系统补充的攻略资料，不是玩家说的话]\n" + "\n\n".join(results)
                        + f"\n\n请根据资料回答玩家刚才的问题：{text}\n资料里没有的就说不确定，别编。"},
                ]
                answer2 = self._speak_stream(self.llm.stream(msgs2, None, max_tokens=500), cancel_id, "guide")
                answer = (answer + " " + answer2).strip()
            elif (not answer or (searched and len(answer) < 12)) and cancel_id == self._cancel:
                # 只调了工具、没说话：不带工具再问一次，让她正常回答
                log.info("只调用了工具没回答，再问一次")
                answer = (answer + self._speak_stream(self.llm.stream(msgs, None), cancel_id, mode,
                                                      keep=rule.keep_lines if rule else None)).strip()
                if not answer and memo_ok and cancel_id == self._cancel:
                    self.speaker.say("好，记住啦！", "happy")
                    answer = "好，记住啦！"
        if self.ui:
            self.ui.status("")
        self.history.append({"role": "user", "content": text})
        self.history.append({"role": "assistant", "content": answer})
        if getattr(self, "_trimmed_img", False) and answer:
            # 看着截图说的话：下次带新截图时不给她看，免得把旧画面当成眼前的（只用当次截图）
            self.__dict__.setdefault("_img_answers", []).append(answer)
            self._img_answers = self._img_answers[-20:]

    @staticmethod
    def _guide_missed(told, answer: str) -> str:
        """问某个 Boss 怎么打、攻略本里也有，但回答里几乎没有攻略的内容：返回该补念的两句，不用补就返回空。"""
        names, ref = told
        m = re.match(r"【本地攻略·(?P<head>[^】]*打法[^】]*)】\s*(?P<body>[^\n]+)", ref)
        if not (names and m and any(p in m["head"] for n in names for p in n.split())):
            return ""
        grams = lambda s: {s[i:i + 2] for i in range(len(s) - 1) if CJK_RE.match(s[i]) and CJK_RE.match(s[i + 1])}  # noqa: E731
        body = m["body"]
        if len(grams(body) & (grams(answer) - grams(m["head"]))) >= 3:
            return ""
        sents = [s for s in re.findall(r"[^。！]+[。！]?", body) if not re.search(r"必打|隐藏 ?Boss|难度", s)]
        return "".join(sents[:2])

    def _pick_fresh(self, lines, key: str) -> str:
        """从几句里挑一句，不和上一次一样（回放：问路 5 次回答一字不差，听着机械）。"""
        last = self.__dict__.setdefault("_last_pick", {})
        choices = [x for x in lines if x != last.get(key)] or list(lines)
        last[key] = random.choice(choices)
        return last[key]

    # ------------------------------------------------------------ 地图中文名
    REGIONS = ("悲泣溪谷", "血色森林", "陆家村", "庞镇", "梅谷湖")

    def map_cn(self, code) -> str:
        """内部地图代号 → 中文区域名：角色自己的 [map_names] > 自动记住的 > guides/maps.toml。"""
        if not code:
            return ""
        own = (self.persona.get("map_names", default={}) or {}).get(code)
        if own:
            return own
        learned = (self.memory.data.get("map_names") or {}).get(code)
        if learned:
            return learned
        if not hasattr(self, "_maps_file"):
            self._maps_file = {}
            try:
                from .config import APP_DIR, load_toml
                f = APP_DIR / "guides" / "maps.toml"
                if f.exists():
                    self._maps_file = load_toml(f)
            except Exception as e:  # noqa: BLE001
                log.debug("读地图名表失败：%s", e)
        return self._maps_file.get(code, "")

    def _learn_map(self, said: str):
        """看一眼时她从游戏地图上读出了区域名：当前地图还没对上中文名的话，记住它。
        只在恰好提到一个已知区域、而且说的是“地图上 / 现在在”时才记，免得把聊天里随口提的地名当真。"""
        s = (self.link.state() if self.link else {}) or {}
        code = s.get("map")
        if not code or self.map_cn(code):
            return
        hits = {r for r in self.REGIONS if r in said}
        if len(hits) == 1 and re.search(r"地图|现在(?:是)?在|这里是|这儿是|位于|所在", said):
            name = hits.pop()
            self.memory.data.setdefault("map_names", {})[code] = name
            self.memory.save()
            log.info("从地图上认出了区域：%s = %s（记住了）", code, name)

    def _beaten_names(self) -> str:
        mem = self.memory.data
        names = list((mem.get("bosses") or {}).keys())
        names += [k for k, r in (mem.get("boss_log") or {}).items() if r.get("beaten_at")]
        names += self.session.get("beaten", [])
        return "、".join(dict.fromkeys(n for n in names if n and n != "?")) or "档案里还没有"

    def _region_known(self) -> bool:
        s = (self.link.state() if self.link else {}) or {}
        return bool(self.map_cn(s.get("map")))

    def _look_brief(self) -> tuple[bool, str]:
        """看一眼时给模型的说明：先说什么、游戏现在的状态、正在打的 Boss 的攻略。返回 (是否在打架, 说明)。"""
        s = (self.link.state() if self.link else {}) or {}
        boss = s.get("boss") or ""
        fighting = bool(boss or s.get("combat"))
        boss_name = self.boss_cn(boss)
        limit = ("\n正在打架：只说一句，三十字以内，先说最要紧的。" if fighting
                 else "\n没在打架：最多两句。")
        bits = [LOOK_ORDER.format(limit=limit)]
        state = []
        cn = self.map_cn(s.get("map"))
        if cn:
            state.append(f"所在区域：{cn}")
        if boss:
            bh = ""
            if s.get("bossHp") is not None and s.get("bossHpMax"):
                bh = f"，Boss 血量{_hp_words(s['bossHp'] / max(1, s['bossHpMax']))}"
            state.append(f"正在打 Boss：{boss_name or '（名字没认出来，别猜是谁）'}{bh}")
        elif s.get("combat"):
            state.append("正在和小怪打")
        if s.get("hp") is not None and s.get("hpMax"):
            state.append(f"玩家血量{_hp_words(s['hp'] / max(1, s['hpMax']))}")
        state.append(f"这次死了 {s.get('deaths', 0)} 次")
        bits.append("【游戏状态】" + "；".join(state) + "。")
        if boss_name:
            ref, ok = self._lookup_scored(f"{boss_name} 打法")
            if ref and ok and boss_name in ref:
                bits.append("【攻略，只能用这里写的招式】\n" + ref[:900])
        return fighting, "\n".join(bits)

    def auto_look(self, why: str):
        """Boss 出场、Boss 掉到半血时自动看一眼说一句预判（设置里打开才会用，看图要占显卡几秒）。"""
        vc = (getattr(self, "cfg", None) or {}).get("vision", {}) or {}
        if not (vc.get("auto_boss", False) and vc.get("enabled", True) and self.llm_on and self.banter_on):
            return False
        if self.in_cutscene():
            return False
        self._push(1, ("autolook", why))
        return True

    def _check_boss_half(self):
        s = (self.link.state() if self.link else {}) or {}
        boss = s.get("boss")
        if not boss or not s.get("bossHpMax") or s.get("bossHp") is None:
            return
        seen = self.__dict__.setdefault("_half_seen", set())
        if s["bossHp"] / max(1, s["bossHpMax"]) <= 0.5 and boss not in seen:
            seen.add(boss)
            self.auto_look(f"{boss}掉到半血了，看看画面，预判它接下来会干什么、该怎么应对。")

    def _known_name(self, name: str) -> bool:
        """这个名字在 Boss 档案、正在打的 Boss、攻略库里出现过吗。"""
        mem = self.memory.data
        known = set((mem.get("bosses") or {}).keys()) | set((mem.get("boss_log") or {}).keys())
        cur = (self.link.state() or {}).get("boss") if self.link else None
        if cur:
            known.add(cur)
        if any(name in k or k in name for k in known if k):
            return True
        if not hasattr(self, "_guide_text"):
            gd = Path(__file__).resolve().parents[1] / "guides"
            self._guide_text = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in gd.glob("*.md")) if gd.is_dir() else ""
        return name in self._guide_text

    def _bosses_in(self, text: str) -> set[str]:
        """玩家这句话里点名的 Boss：档案里的、正在打的、攻略本里写了的（别名也算，比如“斧老大”）。"""
        mem = self.memory.data
        known = set((mem.get("bosses") or {}).keys()) | set((mem.get("boss_log") or {}).keys())
        cur = self.boss_cn(self._current_boss())
        if cur:
            known.add(cur)
        found = {b for b in known if b and len(b) >= 2 and b in text}
        for b in self._guide_bosses():
            hit = next((a for a in b["aliases"] if a in text), None)
            if hit:
                found.add(hit)
        if not found and re.search(r"打|boss|首领", text, re.I):
            found = self._match_bosses(text)   # 名字听错了（“追杀者”）也认得
        return found

    def _guide_bosses(self) -> list[dict]:
        """攻略本里写了的 Boss：从“# Boss 斧老大 彭猛（斧师 彭猛）打法”这种标题里读出名字和别名。"""
        if getattr(self, "_guide_boss_cache", None) is not None:
            return self._guide_boss_cache
        out = []
        folder = getattr(getattr(self.guides, "local", None), "folder", None)
        gd = Path(folder) if folder else Path(__file__).resolve().parents[1] / "guides"
        for f in sorted(gd.glob("*.md")) if gd.is_dir() else []:
            for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                m = re.match(r"^#{1,6}\s*Boss\s+(.+)", line)
                if not m:
                    continue
                head = re.split(r"\s+打法", m.group(1))[0].strip()
                main = head.split("（")[0].strip()
                words = re.split(r"[\s（）()/、与]+", head)
                aliases = [w for w in words if len(w) >= 2 and CJK_RE.search(w) and w not in ("面具", "隐藏", "位置")]
                if main and CJK_RE.search(main):
                    out.append({"name": main, "aliases": aliases, "source": f.stem})
        self._guide_boss_cache = out
        return out

    def boss_cn(self, code) -> str:
        """游戏给的 Boss 名字 → 中文名。mod 读到的多半是内部代号（英文），攻略本里是中文，对不上就查不到、还会认错。
        本来就是中文的直接用；代号按 角色自己的 [boss_names] > 自动记住的 > guides/bosses.toml 换；都没有返回空。"""
        if not code:
            return ""
        code = str(code)
        if CJK_RE.search(code):
            return code
        own = (self.persona.get("boss_names", default={}) or {}).get(code)
        if own:
            return own
        learned = (self.memory.data.get("boss_names") or {}).get(code)
        if learned:
            return learned
        if not hasattr(self, "_bosses_file"):
            self._bosses_file = {}
            try:
                from .config import APP_DIR, load_toml
                f = APP_DIR / "guides" / "bosses.toml"
                if f.exists():
                    self._bosses_file = load_toml(f)
            except Exception as e:  # noqa: BLE001
                log.debug("读 Boss 名字表失败：%s", e)
        return str(self._bosses_file.get(code, "") or "")

    def _current_boss(self) -> str:
        """正在打的 Boss：血条在就用血条的；血条没了（刚死、刚跑开）就用十分钟内最后打的、还没打过的那个。"""
        cur = (self.link.state() or {}).get("boss") if self.link else None
        if cur:
            return cur
        seen = getattr(self, "_recent_boss_seen", None)
        if seen and time.time() - seen[1] < RECENT_BOSS_SECONDS:
            return seen[0]
        return ""

    def _identify_boss(self, region: str = "") -> str:
        """玩家问“这个 Boss 怎么打”却没点名：按准度依次试，拿不准就返回空（然后问玩家，不随便挑）。
        1 血条  2 扫附近的敌人（没开打也行）  3 记下的 Boss 位置  4 十分钟内刚打过的  5 这片区域只剩一个没打过的"""
        s = (self.link.state() if self.link else {}) or {}
        tries = (("血条", lambda: s.get("boss") or ""),
                 ("附近", self._boss_nearby),
                 ("位置", lambda: self._boss_by_spot(s)),
                 ("刚才", self._current_boss),
                 ("排除法", lambda: self._only_left(region)))
        unknown = ""   # 附近扫到一个叫不出名字的：先看看这里有没有记下的 Boss，都没有才算它（实机：把拿盾的小兵当成了 Boss）
        for why, f in tries + (("附近", lambda: unknown),):
            try:
                name = f()
            except Exception as e:  # noqa: BLE001
                log.debug("认 Boss（%s）出错：%s", why, e)
                name = ""
            if name and why == "附近" and not unknown and not self.boss_cn(name):
                unknown, name = name, ""
            if name and unknown and why in ("刚才", "排除法"):
                name = unknown   # 眼前就有一个不认识的：别拿刚才打的、剩下的那个顶替
                why = "附近"
            if name:
                log.info("认 Boss：%s（靠%s）", name, why)
                if why in ("附近", "位置"):
                    self._near_boss = (name, time.time())
                self._boss_why = (why, name)
                return name
        return ""

    def _boss_nearby(self) -> str:
        """让 mod 扫一次附近活着的敌人，挑最近的那个像 Boss 的：攻略本里认得的名字、名字带 Boss、或者血量比周围的高一大截。"""
        if not self.link or not (self.link.state() or {}).get("inGame"):
            return ""
        rid = f"{time.time():.3f}"
        self.link.send("scan_nearby", rid)
        end = time.time() + getattr(self, "_scan_wait", SCAN_WAIT_SECONDS)
        lst = None
        while time.time() < end:
            nb = (self.link.state() or {}).get("nearby") or {}
            if nb.get("id") == rid:
                lst = nb.get("list") or []
                break
            time.sleep(0.05)
        if not lst:
            return ""
        maxes = sorted(float(e.get("max") or 0) for e in lst)
        median = maxes[len(maxes) // 2] if maxes else 0
        me = float((self.link.state() or {}).get("hpMax") or 0)
        guide_names = {a for b in self._guide_bosses() for a in [b["name"], *b["aliases"]]}
        for e in sorted(lst, key=lambda e: e.get("d") or 0):
            name = str(e.get("name") or "")
            cn = self.boss_cn(name)
            mx = float(e.get("max") or 0)
            if (cn and (cn in guide_names or self._known_name(cn))) \
                    or re.search(r"boss", f"{name} {e.get('cls') or ''}", re.I) \
                    or (me > 0 and mx >= me * BOSS_HP_RATIO) \
                    or (len(lst) >= 3 and median > 0 and mx >= median * 4):
                self._last_scan_code = name
                return name
        return ""

    def _remember_spot(self, boss: str):
        """Boss 血条出来时，记下“这张图的这个位置是它”，下次走近、没开打也认得。"""
        link = getattr(self, "link", None)
        s = (link.state() if link else {}) or {}
        pos, m = s.get("pos"), s.get("map")
        if not (pos and m and boss) or boss == "Boss":
            return
        try:
            xyz = [round(float(pos[k])) for k in ("X", "Y", "Z")]
        except (KeyError, TypeError, ValueError):
            return
        spots = self.memory.data.setdefault("boss_spots", {}).setdefault(m, {})
        if spots.get(boss) != xyz:
            spots[boss] = xyz
            self.memory.save()

    def _spots(self, m: str) -> dict:
        """这张图上知道位置的 Boss：guides/boss_spots.toml（实测填的）+ 自己记下的。"""
        if not hasattr(self, "_spots_file"):
            self._spots_file = {}
            try:
                from .config import APP_DIR, load_toml
                f = APP_DIR / "guides" / "boss_spots.toml"
                if f.exists():
                    self._spots_file = load_toml(f)
            except Exception as e:  # noqa: BLE001
                log.debug("读 Boss 位置表失败：%s", e)
        out = dict(self._spots_file.get(m, {}) or {})
        out.update((self.memory.data.get("boss_spots") or {}).get(m, {}) or {})
        return out

    def _boss_by_spot(self, s: dict) -> str:
        pos, m = s.get("pos"), s.get("map")
        if not (pos and m):
            return ""
        try:
            x, y, z = (float(pos[k]) for k in ("X", "Y", "Z"))
        except (KeyError, TypeError, ValueError):
            return ""
        beaten = set(self._beaten_names().split("、"))
        best, bd = "", BOSS_SPOT_RADIUS
        for name, p in self._spots(m).items():
            if self.boss_cn(name) in beaten or name in beaten:
                continue
            try:
                d = ((x - p[0]) ** 2 + (y - p[1]) ** 2 + (z - p[2]) ** 2) ** 0.5
            except (TypeError, IndexError):
                continue
            if d < bd:
                best, bd = name, d
        return best

    def _only_left(self, region: str) -> str:
        """这片区域攻略本里的 Boss，去掉打过的只剩一个：就是它。"""
        if not region:
            return ""
        beaten = set(self._beaten_names().split("、"))
        left = [b["name"] for b in self._guide_bosses() if region in b["source"]
                and not any(a in beaten for a in b["aliases"] + [b["name"]])]
        return left[0] if len(left) == 1 else ""

    def _is_followup(self) -> bool:
        """这句是不是接着刚才的对话说的：三分钟内说过话，或者她刚问了一句话（“在打哪个 Boss？”）还在等回答。"""
        now = time.time()
        if now - getattr(self, "_prev_user_at", 0.0) < CONVO_GAP:
            return True
        ask = getattr(self, "_boss_ask", None)
        if ask and now - ask[1] < BOSS_ASK_SECONDS:
            return True
        last = next((m.get("content") for m in reversed(self.history) if m.get("role") == "assistant"), "")
        return bool(isinstance(last, str) and re.search(r"[？?]\s*$", last) and now - self._last_spoke < 90)

    def _match_bosses(self, text: str, fuzzy: bool = True) -> set[str]:
        """这句话里说的是攻略本里的哪个 Boss（返回攻略本里的名字）。先按名字、别名找；找不到再容错：
        语音识别常把名字听错（实机：“组织猎杀者 追命”说成、识别成“追杀者”），有两个字连着对上、
        而且只对得上一个 Boss，就算是它。"""
        t = re.sub(r"[^\w]", "", text or "")
        hits = {b["name"] for b in self._guide_bosses() if any(a in t for a in b["aliases"])}
        if hits or not fuzzy:
            return hits
        t = re.sub(r"boss|首领|怎么打|怎么过|打法|攻略|主人|女王|大人|陛下|本小姐|这个|那个|我在|在打|是|的|了|吗|呢|呀|啊", "", t, flags=re.I)
        grams = {t[i:i + 2] for i in range(len(t) - 1)}
        if not grams:
            return set()
        owners: dict[str, set] = {}
        for b in self._guide_bosses():
            for a in b["aliases"]:
                if len(a) >= 3:
                    for i in range(len(a) - 1):
                        owners.setdefault(a[i:i + 2], set()).add(b["name"])
        found = set()
        for g in grams:
            o = owners.get(g)
            if o and len(o) == 1:
                found |= o
        return found if len(found) == 1 else set()

    def _remember_named(self, name: str):
        """玩家说了在打哪个 Boss：记成“最近在打的”，再问就不用重说；扫到过认不出的代号就顺便记住代号 → 中文名。"""
        self._recent_boss_seen = (name, time.time())
        code = getattr(self, "_last_scan_code", "")
        if code and not CJK_RE.search(code) and code != "Boss" and not self.boss_cn(code):
            self.memory.data.setdefault("boss_names", {})[code] = name
            self.memory.save()
            log.info("记住了 Boss 名字：%s = %s", code, name)

    def _ask_which_boss(self, code: str, region: str):
        """不知道是哪个 Boss：问一句，顺便报出这片区域还没打过的几个，玩家说名字就行。"""
        self._boss_ask = (code or "", time.time())
        beaten = set(self._beaten_names().split("、"))
        cands = [b["name"] for b in self._guide_bosses() if region and region in b["source"]
                 and not any(a in beaten for a in b["aliases"] + [b["name"]])][:4]
        me, call = self.persona.names["me"], self.persona.names["call"]
        if cands:
            line = f"{call}在打哪个 Boss 呀？{region}这边有{'、'.join(cands)}，说个名字{me}马上翻攻略本。"
        else:
            line = f"{call}在打哪个 Boss 呀？说个名字，{me}去翻攻略本。"
        log.info("问攻略：不知道是哪个 Boss（游戏给的名字：%s），先问玩家", code or "无")
        self._say_plain(line)

    def _boss_answer(self, text: str) -> str:
        """刚问过“哪个 Boss”，玩家报了名字：返回攻略本里的名字，并记住游戏代号 → 中文名（下次直接认得）。"""
        ask = getattr(self, "_boss_ask", None)
        if not ask or time.time() - ask[1] > BOSS_ASK_SECONDS:
            return ""
        hits = self._match_bosses(text)
        if len(hits) != 1:
            return ""
        name = hits.pop()
        self._boss_ask = None
        if ask[0]:
            self._last_scan_code = ask[0]
        self._remember_named(name)
        return name

    def _boss_correction(self, text: str) -> str:
        """认错了，玩家纠正“不是这个，是彭猛”：改按他说的那个查，扫到的代号也改记成这个名字。"""
        if not CORRECT_RE.search(text):
            return ""
        hits = self._match_bosses(text)
        if len(hits) != 1:
            return ""
        name = hits.pop()
        code = getattr(self, "_last_scan_code", "")
        if code and not CJK_RE.search(code) and code != "Boss":
            old = self.memory.data.setdefault("boss_names", {}).get(code)
            self.memory.data["boss_names"][code] = name
            self.memory.save()
            log.info("玩家纠正 Boss：%s 不是 %s，是 %s", code, old or "（没记过）", name)
        self._recent_boss_seen = (name, time.time())
        self._last_guide_boss = (name, time.time())
        return name

    def clear_chat(self):
        """设置页“清空聊天记录”：忘掉聊过的话、让她记住的事、上次玩到哪。游戏记录和学会的名字留着。"""
        from .chat_reset import clear_memory_data
        self.history.clear()
        self.recent.clear()
        for k in ("_img_answers", "_last_guide_q", "_last_guide_ask", "_last_guide_boss", "_tip_offer", "_boss_ask", "_last_user_text"):
            self.__dict__.pop(k, None)
        clear_memory_data(self.memory.data)
        self.memory.save()
        log.info("聊天记录清空了（游戏记录和学会的名字还在）")

    def clear_records(self):
        """设置页“清空游戏记录”：死亡次数、Boss 档案、称号归零。聊天内容和学会的名字留着。"""
        from .chat_reset import clear_records_data
        clear_records_data(self.memory.data)
        self.memory.save()
        log.info("游戏记录清空了（死亡次数、Boss 档案、称号）")

    def _save_last_session(self):
        """记下这局玩到哪、卡在哪个 Boss（下次开游戏时提一句，像老朋友一样接上）。"""
        link = getattr(self, "link", None)
        st = (link.state() if link else {}) or {}
        stuck = ""
        blog = self.memory.data.get("boss_log", {}) or {}
        for b in reversed(self.session.get("met", [])):
            r = blog.get(b) or {}
            if r.get("deaths") and not r.get("beaten_at"):
                stuck = b
                break
        self.memory.data["last_session"] = {
            "date": time.strftime("%Y-%m-%d"), "map": self.map_cn(st.get("map")) or "",
            "stuck": stuck, "beaten": list(self.session.get("beaten", []))[-3:]}
        self.memory.save()

    def _last_session_note(self, prev: dict) -> str:
        bits = []
        if prev.get("map"):
            bits.append(f"上次他玩到了{prev['map']}")
        stuck = prev.get("stuck")
        if stuck:
            r = (self.memory.data.get("boss_log", {}) or {}).get(stuck) or {}
            if not r.get("beaten_at"):
                s = f"卡在 {self.boss_cn(stuck) or stuck}，在它手里死了 {r.get('deaths', 0)} 次"
                if r.get("best") is not None:
                    s += f"，最好一次把它打到{_hp_words(r['best'])}"
                bits.append(s)
        elif prev.get("beaten"):
            bits.append("上次打过了 " + "、".join(self.boss_cn(b) or b for b in prev["beaten"]))
        if not bits:
            return ""
        return "（" + "；".join(bits) + "。开场可以顺口提一句，接着上次的话头）"

    def _prefs(self) -> dict:
        """玩家的攻略偏好（记在记忆里，重启也在）：no_spoilers 防剧透；brief 问打法先点到为止（默认开）。"""
        return self.memory.data.setdefault("prefs", {})

    def _pref_command(self, text: str) -> bool:
        """“别剧透”“可以剧透”“简单说”“以后都细说”：改偏好。整句只是在改偏好就应一声、不再往下答，返回 True。"""
        flags = {}
        if SPOIL_OFF_RE.search(text):
            flags["no_spoilers"] = True
        elif SPOIL_ON_RE.search(text):
            flags["no_spoilers"] = False
        if BRIEF_RE.search(text):
            flags["brief"] = True
        elif DETAIL_RE.search(text) and re.search(r"以后|一直|每次|都要|默认", text):
            flags["brief"] = False
        if not flags:
            return False
        p = self._prefs()
        p.update(flags)
        self.memory.save()
        log.info("攻略偏好改了：%s", flags)
        rest = text
        for r in (SPOIL_OFF_RE, SPOIL_ON_RE, BRIEF_RE, DETAIL_RE):
            rest = r.sub("", rest)
        rule = self.address()
        if rule:
            rest = rule.strip_call(rest)
        rest = re.sub(r"[^\w]|以后|之后|一直|每次|默认|都要|都|要|给我|帮我|请|你|我|就|吧|啊|呀|呢|了|好|行|嗯|哦|不要|别|也", "", rest)
        if len(rest) > 2:
            return False   # 还问了别的（“别剧透，追命怎么打”）：偏好记下，接着答
        me = self.persona.names["me"]
        if "no_spoilers" in flags:
            line = (f"好，{me}嘴严着呢，剧情和结局不往外说，你问到了才讲。" if flags["no_spoilers"]
                    else "行，那以后剧情什么的我照直说啦。")
        elif flags.get("brief"):
            line = "好，以后先挑最要紧的说一句，要细的你就说“细说”。"
        else:
            line = "好，以后攻略都给你讲细一点。"
        self._answer_started = True
        self._say_plain(self._p(line))
        return True

    def _offer_search(self, query: str, names) -> None:
        """攻略本和网上都没查到：在托盘弹一个“去 B 站搜”的入口，点一下就打开搜索页（逗逗 AI 的做法，比嘴上说“去搜搜”有用）。"""
        from urllib.parse import quote
        rule = self.address()
        q = rule.strip_call(query) if rule else query
        q = " ".join(sorted(names)) + " 打法" if names else re.sub(r"[？?。！!，,\s]+", " ", q).strip()
        q = f"影之刃零 {q}"
        url = "https://search.bilibili.com/all?keyword=" + quote(q)
        self.last_search = (q, url)
        if self.ui and hasattr(self.ui, "offer_link"):
            self.ui.offer_link(f"B 站搜：{q}", url)

    def _lookup(self, query: str) -> str:
        return self._lookup_scored(query)[0]

    def _lookup_scored(self, query: str, web: bool | None = None, ignore: tuple = (),
                       force_web: bool = False) -> tuple[str, bool]:
        """返回 (资料, 是否可信)。web=False：只查本地攻略本，不联网（问得太含糊时）。
        ignore：程序自己加进搜索词的区域名；force_web：玩家明说“上网查”。"""
        rule = self.address()
        if rule:
            query = rule.strip_call(query)   # 搜索词里不要“主人，”这种称呼
        if self.ui:
            self.ui.status(f"查攻略：{query}")
        try:
            if not self.guides:
                return "", False
            if hasattr(self.guides, "lookup_scored"):
                if ignore or force_web:
                    try:
                        return self.guides.lookup_scored(query, web=web, ignore=tuple(ignore), force_web=force_web)
                    except TypeError:
                        pass
                if web is not None:
                    try:
                        return self.guides.lookup_scored(query, web=web)
                    except TypeError:
                        pass
                return self.guides.lookup_scored(query)
            ref = self.guides.lookup(query)
            return ref, bool(ref)
        except Exception as e:
            log.warning("查攻略失败：%s", e)
            return "", False

    def _react(self, ev: dict):
        cancel_id = self._cancel
        kind = ev.get("type")
        if self.in_cutscene():
            log.debug("事件 %s 不说：排队时进了过场动画", kind)
            return
        if kind not in ("ambient", "idle_long"):
            self._ambient_streak = 0
        if kind in ("poke", "idle_long"):
            ev = {**ev, **self._ambient_ctx(time.time())}
        if kind == "session_end":
            self._ended = True
        elif kind == "session_start":
            self._ended = False
        if kind == "story_done":
            self._react_story(ev, cancel_id)
            return
        prompts = self.persona.get("events", default={}) or {}
        tmpl = self._p(prompts.get(kind) or DEFAULT_EVENTS.get(kind, ""))
        greet = self.greeting_text() if kind == "session_start" else ""
        mode = (self.persona.get("greeting", "mode", default="ai") or "ai")
        if greet and (mode == "fixed" or not tmpl or not self.llm_on):
            self._say_plain(greet)
            return
        if not self.llm_on:
            self._say_offline(kind, ev)
            return
        if not tmpl:
            return
        cn = ""
        if kind == "map_changed":
            cn = self.map_cn(ev.get("map"))
            if cn:
                ev = {**ev, "map": cn}
            else:  # 不知道中文名：别念 PBZ_Xigu_WP 这种代号，也别编地名
                tmpl = f"{self.persona.names['call']}来到了新地方。不知道这里叫什么：不要说地图代号，也不要编地名。"
        try:
            desc = tmpl.format(**{k: ("" if v is None else ("是" if v is True else "否" if v is False else v)) for k, v in ev.items()},
                               total_deaths=self.memory.data.get("total_deaths", 0))
        except (KeyError, IndexError, ValueError):
            desc = tmpl
        if kind == "player_died" and ev.get("boss") and ev.get("bossHpRatio") is not None:
            rr = ev["bossHpRatio"]   # 不给比例数字：实测 0.08 被说成“连打八层血”
            left = ("只剩一丝血，差一点点就赢了" if rr < 0.15 else "还剩不到一半血" if rr < 0.5 else "还剩一大半血")
            desc += f"（死在 Boss {ev['boss']} 手里，Boss {left}）"
        if kind == "player_died" and ev.get("cause") == "fall":
            desc += "（是从高处摔死的，不是被打死的）"
        desc += self.boss_note(kind, ev)
        if kind == "session_start" and ev.get("days_away", -1) >= 2:
            desc += f"（距离{self.persona.names['call']}上次来玩已经 {ev['days_away']} 天了，可以抱怨一下他这么久不来）"
        elif kind == "session_start" and ev.get("days_away", -1) < 0:
            desc += "（这是你们第一次见面，先简单介绍一下自己）"
        if kind == "session_start" and ev.get("_last_session"):
            desc += self._last_session_note(ev["_last_session"])
        if kind == "long_session" and ev.get("minutes"):
            desc += f"（也就是大约{_duration(ev['minutes'])}）"
        facts = event_facts(kind, ev)
        if facts:
            desc += facts
        if "_hp" in ev:  # 找话题 / 快捷键 / 发呆：把现在的状态说死，别编“残血”“Boss 快没血”
            st = "血量未知" if ev["_hp"] is None else f"血量 {round(ev['_hp'] * 100)}%" + (
                "（满血）" if ev["_hp"] >= 0.95 else "（残血）" if ev["_hp"] < 0.3 else "")
            desc += (f"（他现在的状态：{st}；" + (f"正在打 Boss {ev['_boss']}" if ev["_boss"] else "现在没有 Boss")
                     + f"；这局才玩了 {_duration(ev['_minutes']) if ev['_minutes'] else '不到一分钟'}，死了 {ev['_deaths']} 次）")
        if kind in ("ambient", "poke") and "_recent" in ev:
            desc += f"（最近五分钟发生的事：{ev['_recent']}。只能说这些和【游戏实时状态】里有的，不准编以前或刚才的经历"
            if ev.get("_calm"):
                desc += "；最近三分钟没打过架，别说“刚才打得…”"
            if ev.get("_themes"):
                desc += "；这些刚聊过，别再提：" + "、".join(ev["_themes"])
            desc += "）"
        if greet:
            desc += f"（参考开场白，可以照着这个味道改说法：{greet}）"
        extra = ""
        rec = ev.get("_rec") or {}
        strike = self.on_strike()
        # 备好的台词：零延迟，打架时一闪而过的事最需要
        key = pool_key(kind, ev)
        if kind == "map_changed" and cn:
            key = None  # 知道中文地名：现想一句带地名的
        if strike:
            key = None  # 罢工中：备好的台词是正常语气，不用；现想一句阴阳怪气的
        if key and not greet and not ev.get("_tip_due"):
            line = self._take_pool(key)
            if line:
                self._speak_stream(iter([Chunk(line)]), cancel_id, "event")
                self._remember_line(line)
                return
            if kind in INSTANT_KINDS:
                # 台词池还没备好：换地图、复活这种马上就该开口的，先念写好的（回放里现想要 10 秒）
                self._say_offline(kind, ev)
                return
        strike_note = ("\n【你在罢工，优先于上面的规则】" + self.address().event_note() + "\n") if strike else ""
        if not strike and (kind == "player_died" and self.auto_tips and ev.get("boss")
                and ev.get("_tip_due") and not rec.get("beaten_at")):
            ref, ok = self._lookup_scored(f"{ev['boss']} 打法 技巧")
            if not ok:
                log.info("在 %s 手里死了 %s 次，想问要不要听打法，但攻略里没查到它", ev["boss"], rec.get("deaths"))
            if ok:
                # 先问再讲：不想听攻略的人被硬塞会烦。他说“要”再讲
                self._tip_offer = (ev["boss"], time.time())
                extra = (f"\n{self.persona.names['call']}在这个 Boss 手里死了好几次了：先用一句话安慰或调侃，"
                         "再问他一句要不要听听打法。只问，别讲打法，也别编招式。\n")
        msgs = [{"role": "system", "content": self._system(extra + strike_note)},
                *list(self.history)[-4:],
                {"role": "user", "content": (f"[你在罢工，必须遵守：{self.address().event_note()}]\n" if strike else "") +
                 f"[游戏事件，不是玩家说的话] {desc}\n" +
                 ("用你的风格说两三句（八十字以内）。" if extra else "用你的风格说一句（二十五字以内）。") +
                 self._style_rules()}]
        if ev.get("_img"):
            msgs = self.llm.with_image(msgs, ev["_img"], self.llm.provider)
        try:
            if extra:
                try:
                    answer = self._speak_stream(self.llm.stream(msgs, None, max_tokens=260), cancel_id, "guide")
                except Exception as e:  # noqa: BLE001
                    log.warning("大模型没响应（%s），改念写好的台词再问打法", e)
                    self._say_offline(kind, ev)
                    answer = ""
                if cancel_id == self._cancel:
                    answer = (answer or "") + self._ask_tip(ev, answer)
            else:
                ok = allowed_numbers({k: v for k, v in ev.items() if k not in ("bossHpRatio", "_img")}, rec, self.memory.data.get("total_deaths", 0), self.session.get("deaths", 0),
                                     numbers_in(desc), desc)
                mood_ev = ev if "_deaths" in ev else {**ev, "_deaths": self.session.get("deaths", 0)}
                line = self._gen_line(msgs, ok, mood=(kind, mood_ev))
                if cancel_id != self._cancel:
                    return
                if not line and not greet:
                    # 两次都没过质检：不沉默，念一句写好的（实玩反馈“站着不动她一句话都没有”）
                    self._say_offline(kind, ev)
                    return
                answer = self._speak_stream(iter([Chunk(line)]), cancel_id, "event") if line else ""
        except Exception as e:  # noqa: BLE001
            if not greet:
                log.warning("大模型没响应（%s），改念写好的台词", e)
                self._say_offline(kind, ev)
                return
            log.warning("大模型没响应，开场白改念固定那句")
            answer = None
        if greet and not answer:
            self._say_plain(greet)
            return
        if kind == "session_end":
            self.last_recap = STRAY_TAG_RE.sub("", TAG_RE.sub("", answer or "")).strip()
            if self.on_recap:
                try:
                    self.on_recap(self.last_recap)
                except Exception as e:  # noqa: BLE001
                    log.warning("画战报图失败：%s", e)
        if answer:
            self.history.append({"role": "assistant", "content": answer})
            self._remember_line(answer)

    # ------------------------------------------------------------ 台词质检和备用台词
    def _style_rules(self) -> str:
        """不要老用同一个开头：口头禅和最近几句的开头都列出来。"""
        heads = []
        cp = (self.persona.get("catchphrase", default="") or "").strip()
        if cp:
            heads.append(cp[:6])
        # 人设里写的口头禅（“口头禅偶尔用：“A”“B””）：实测事件台词一半都拿它开头，事件里干脆不让开头用
        for ln in (self.persona.system_prompt or "").splitlines():
            if "口头禅" in ln:
                heads += [q[:6] for q in re.findall(r"[“\"]([^”\"]{2,12})[”\"]", self._p(ln)) if q[:6] not in heads]
        for r in list(self.recent)[-4:]:
            c = _bare(r)[:4]
            if len(c) >= 2 and c not in heads:
                heads.append(c)
        # 回放第 4 轮：“大和尚站桩发呆”——称呼跑偏了
        call = f"称呼他只用“{self.persona.names['call']}”或“你”。"
        return (("开头不要用：" + "、".join(f"“{h}”" for h in heads) + "。") if heads else "") + call

    def _remember_line(self, text: str):
        t = _bare(text)
        if t:
            self.recent.append(t)
            for th in themes_of(t):
                self._theme_used[th] = time.time()

    def _gen_line(self, msgs: list[dict], ok: set[int], tries: int = 2, exact_only: bool = False,
                  extra_recent: list[str] | None = None, mood: tuple | None = None) -> str:
        """先整句想好，过了质检再说：乱报数字、和最近说过的撞车就重来一次，还不行就不说。"""
        for i in range(tries):
            text = "".join(c.text for c in self.llm.stream(msgs, None, max_tokens=120, temperature=EVENT_TEMPERATURE))
            text = THINK_RE.sub("", text).strip()
            if not text:
                return ""
            if getattr(self.llm, "provider", "") == "npu":
                # 大模型跑在 NPU（Qwen3 4B）时质检老拦，回什么就说什么，不拦也不重来
                return text
            plain = _bare(text)
            bad = bad_numbers(plain, ok)
            recent = list(self.recent) + list(extra_recent or [])
            why = f"说了资料里没有的数字 {bad[0]}" if bad else (wrong_mood(*mood, plain) if mood else "") or is_repeat(plain, recent)
            if not why and _too_short(plain):
                why = "太短了，像没说完"   # 实机 站着不动时她只说了“挑战”两个字
            if why.startswith("开头") and exact_only:
                why = ""
            if not why:
                return text
            log.info("台词没过质检（%s）：%s", why, text)
            msgs = msgs + [{"role": "assistant", "content": text},
                           {"role": "user", "content": f"这句不行：{why}。换个说法重说一句，不要带数字。"}]
        return ""

    def _say_offline(self, kind: str, ev: dict):
        """省显卡模式 / 大模型没响应：念写好的台词（人设里的 [offline_lines] 优先）。"""
        line = offline_lines.pick(kind, ev, self.persona.names, recent=list(self.recent),
                                  persona_lines=self.persona.get("offline_lines", default={}) or {},
                                  duration=_duration(ev["minutes"]) if ev.get("minutes") else "")
        if not line:
            return
        line = self._p(line)
        self._say_plain(line)
        self._remember_line(line)
        if kind == "session_end":
            self.last_recap = _bare(line)
            if self.on_recap:
                try:
                    self.on_recap(self.last_recap)
                except Exception as e:  # noqa: BLE001
                    log.warning("画战报图失败：%s", e)

    def _take_pool(self, key: str) -> str:
        lines = self.pool.get(key) or []
        while lines:
            line = lines.pop(0)
            if not is_repeat(_bare(line), list(self.recent)):
                return line
        return ""

    def _fill_pool(self):
        """空闲时（没事件、没在说话）先替打架时一闪而过的事备好台词，到时候零延迟。"""
        now = time.time()
        if not (self.line_pool and self.banter_on and self.llm_on) or self.speaker.busy or now - self._last_spoke < 5:
            return
        if now < self._pool_next:
            return
        s = self.link.state() if self.link else {}
        if not s or not s.get("inGame") or s.get("combat") or s.get("boss"):
            return  # 打架时不备：显卡留给游戏
        need = [k for k in POOL_DESC if k.split(":")[0] not in self.off and len(self.pool.get(k, [])) < POOL_SIZE
                and now >= self._pool_fail.get(k, 0)]
        if not need:
            return
        key = min(need, key=lambda k: len(self.pool.get(k, [])))
        n = self.persona.names
        desc = POOL_DESC[key].format(call=n["call"])
        msgs = [{"role": "system", "content": self._system()},
                {"role": "user", "content": f"[游戏事件，不是玩家说的话] {desc}\n用你的风格说一句（二十五字以内），"
                                            f"不要带任何数字，也不要提 Boss 名字和地名。" + self._style_rules()}]
        # 实测：打游戏时一直在备台词，3 分钟 30 次，大半因为开头撞了被扔掉。现在：每 20 秒最多备一句；
        # 开头撞了不算失败（念之前还会再查一次）；一格失败了 5 分钟内不再试
        self._pool_next = now + 20
        line = self._gen_line(msgs, {0, 1}, tries=1, exact_only=True,
                              extra_recent=[_bare(x) for x in self.pool.get(key, [])], mood=(key.split(":")[0], {}))
        if line:
            self.pool.setdefault(key, []).append(line)
        else:
            self._pool_fail[key] = now + 300
