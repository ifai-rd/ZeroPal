"""她自己调设置：玩家嫌吵、要她安静、说慢点、字幕挡住了……由大模型自己判断该调哪项、调多少，
不写死关键词。

本地小模型（qwen3.5:4b）实测几乎不主动调用工具，所以不用标准的工具调用，而是让她在回话最后附一个标记：
    【设置 话多少=0.3】  【设置 暂停说话=10】  【设置 语速=慢 分钟=30】
程序读到后照办，标记本身不念出来。能调什么、范围多大都在这里定死：模型只能动这几项，越界就截断。"""
from __future__ import annotations

import re

# 名字（给模型看的） → (说明, 类型, 范围或选项, 存到哪)
#   存到哪：banter.xxx / quick.xxx = config.local.toml；game.xxx = 游戏 settings.txt；runtime = 只在内存里
SETTINGS = {
    "话多少": ("0~1，越大越爱主动说话", "float", (0.0, 1.0), "banter.chattiness"),
    "找话间隔": ("多少秒没人说话就主动找话，0 = 不主动找话", "int", (0, 600), "banter.quiet_seconds"),
    "暂停说话": ("接下来几分钟不主动说话（要紧提醒和回答照常），0 = 恢复", "int", (0, 120), "runtime.pause"),
    "嘴毒": ("0~1，越大越爱损人", "float", (0.0, 1.0), "banter.roast"),
    "语速": ("慢 / 正常 / 快", "choice", {"慢": "slow", "正常": "normal", "快": "fast"}, "quick.speed"),
    "声音": ("开 / 关（关了只出字）", "bool", None, "quick.voice"),
    "头像字幕": ("开 / 关（右下角头像上方的字）", "bool", None, "quick.subtitles"),
    "头顶字幕": ("开 / 关（游戏里她头上的字）", "bool", None, "game.ShowBubble"),
}
ALIASES = {"说话频率": "话多少", "话痨": "话多少", "安静": "暂停说话", "毒舌": "嘴毒", "字幕": "头像字幕",
           "头顶对话框": "头顶字幕", "间隔": "找话间隔"}

TAG_RE = re.compile(r"[【\[]\s*设置[\s:：]+([^】\]]{1,80})[】\]]")
PAIR_RE = re.compile(r"([一-鿿A-Za-z]+)\s*[=＝:：]\s*([^\s,，;；=＝]+)")
# 她嘴上答应改说话方式的说法（只用来决定要不要再问她一次，调什么还是她自己定）
PROMISE_RE = re.compile(r"收一收|收着点|闭嘴|安静|少说|不说了|不吵|不打扰|不出声|闭麦|慢点|慢一点|快点说|说快|关掉|关了|不显示|多说点|多陪你|小声")
# 玩家的话像是在提说话方式的要求（她没打标记时，用来决定要不要再问她一次；调不调、调什么还是她自己定）
# “你先别说了，我打 Boss”她两次都当成“Boss 是谁”，什么都没调
USER_ASK_RE = re.compile(r"别说|先别|别吵|别出声|安静|闭嘴|少说|话太多|话多|好吵|太吵|吵死|烦死|慢点|慢一点|快点说|说快|字幕|挡住|挡着|多说|多聊|小声|大声")
# 玩家要她少说 / 多说：只用来保证方向别反（实测：第二次说“少说点”，她把 0.1 调回了 0.3）
LESS_RE = re.compile(r"少说|话多|话太多|好吵|太吵|吵死|烦|安静|闭嘴|别说|别吵|小声")
MORE_RE = re.compile(r"多说|多聊|话少|太安静|不说话|说点什么|陪我聊")
TRUE_WORDS = {"开", "打开", "开启", "是", "on", "true", "1", "要"}
FALSE_WORDS = {"关", "关掉", "关闭", "否", "off", "false", "0", "不要"}


def parse_value(name: str, raw: str):
    """把模型写的值转成合法值（越界截断）。不认识返回 None。"""
    desc, kind, rng, _ = SETTINGS[name]
    raw = raw.strip().rstrip("。.!！")
    if kind in ("float", "int"):
        m = re.search(r"-?\d+(?:\.\d+)?", raw)
        if not m:
            return None
        v = float(m.group())
        if kind == "float" and v > 1 and rng[1] <= 1:
            v /= 10 if v <= 10 else 100   # 模型写了“3”（十分制）或“30”（百分比）
        v = min(max(v, rng[0]), rng[1])
        return int(round(v)) if kind == "int" else round(v, 2)
    if kind == "choice":
        for k, v in rng.items():
            if k in raw or v == raw.lower():
                return v
        return None
    low = raw.lower()
    if low in TRUE_WORDS or raw in TRUE_WORDS:
        return True
    if low in FALSE_WORDS or raw in FALSE_WORDS:
        return False
    return None


def extract(text: str) -> tuple[str, list[tuple[str, object, int | None]]]:
    """从一句话里拿出设置标记。返回 (去掉标记后的话, [(名字, 值, 临时分钟数或 None)])。"""
    changes = []
    for m in TAG_RE.finditer(text):
        minutes = None
        pairs = PAIR_RE.findall(m.group(1))
        for k, v in pairs:
            if k in ("分钟", "时长", "minutes"):
                mm = re.search(r"\d+", v)
                minutes = min(240, int(mm.group())) if mm else None
        for k, v in pairs:
            name = ALIASES.get(k, k)
            if name not in SETTINGS:
                continue
            val = parse_value(name, v)
            if val is not None:
                changes.append((name, val, minutes if name != "暂停说话" else None))
    return TAG_RE.sub("", text).strip(), changes


def describe(current: dict) -> str:
    """给模型看的说明：能调什么、现在是多少、标记怎么写。"""
    rows = []
    for name, (desc, kind, rng, _) in SETTINGS.items():
        cur = current.get(name)
        if isinstance(cur, bool):
            cur = "开" if cur else "关"
        elif kind == "choice":
            cur = next((k for k, v in rng.items() if v == cur), cur)
        rows.append(f"{name}（{desc}）现在：{cur if cur is not None else '默认'}")
    return (
        "【你能自己调的设置】\n" + "；\n".join(rows) + "。\n"
        "玩家对你说话的方式有要求时（嫌你吵、话多、要你安静一会、说慢点、字幕挡住了、想让你多说点……），"
        "自己判断该调哪项、调多少，在回答的最后加一个标记，例如：【设置 暂停说话=10】【设置 话多少=0.3】【设置 语速=慢】；"
        "只想临时改的加上分钟，如【设置 头顶字幕=关 分钟=20】。标记不会念出来，嘴上用你自己的话答应他就行。"
        "例子——“你先别说了，我打 Boss”“我要打 Boss 了，你安静会儿”“先别吵”：【设置 暂停说话=10】；"
        "“少说两句”“话太多了”：把话多少调低一截（找话间隔程序会跟着拉长）；“说慢点”：【设置 语速=慢】。"
        "一句话一般只调一项，玩家明说了两件事才调两项。"
        "玩家没这个意思（比如问攻略、闲聊）就不要加标记，也别提这些设置。"
    )
