"""清空聊天记录（设置页加个按钮）。

清掉的：她和你聊过的话（这次开着时的对话上下文）、你让她“记住”的事、“上次玩到哪”。
留着的：游戏记录（死了几次、Boss 挑战档案、称号）、她学会的 Boss 名字和地名、你的攻略偏好（防剧透等）。

清空游戏记录（称号这些也要能清）：死亡次数、Boss 挑战档案、称号、玩过几局。
聊天内容、学会的名字和地名、攻略偏好不动。两个按钮各管各的。

设置页可能和陪伴程序是两个进程：这里先把记忆文件改掉，再留一个标记文件；
陪伴程序开着的话两秒内看到标记，把自己内存里的那份也清掉（不然它下次保存会把旧的写回去）。"""
from __future__ import annotations

import json
from pathlib import Path

FLAG = "clear_chat.flag"
CHAT_KEYS = ("facts", "last_session")
RECORDS_FLAG = "clear_records.flag"
# 游戏记录：死亡数、Boss 遇到/击败（bosses、boss_log）、称号（feats 计数、titles）、玩过几局
RECORD_KEYS = ("total_deaths", "bosses", "boss_log", "feats", "titles", "sessions")


def clear_memory_data(data: dict) -> None:
    data["facts"] = []
    data.pop("last_session", None)


def clear_records_data(data: dict) -> None:
    data["total_deaths"] = 0
    data["bosses"] = {}
    data["boss_log"] = {}
    data["sessions"] = 0
    data.pop("feats", None)
    data.pop("titles", None)


def _rewrite(app_dir: Path, keys, clear, flag: str) -> int:
    n = 0
    for f in sorted(Path(app_dir).glob("memory_*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not any(data.get(k) for k in keys):
            continue
        clear(data)
        f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        n += 1
    (Path(app_dir) / flag).write_text("1", encoding="utf-8")
    return n


def clear_files(app_dir: Path) -> int:
    """清掉所有角色记忆文件里的聊天内容，并留标记给正在运行的陪伴程序。返回改了几个文件。"""
    return _rewrite(app_dir, CHAT_KEYS, clear_memory_data, FLAG)


def clear_record_files(app_dir: Path) -> int:
    """清掉所有角色记忆文件里的游戏记录（死亡数、Boss 档案、称号），并留标记。返回改了几个文件。"""
    return _rewrite(app_dir, RECORD_KEYS, clear_records_data, RECORDS_FLAG)


def take_flag(app_dir: Path, name: str = FLAG) -> bool:
    """陪伴程序轮询：有清空请求就返回 True 并删掉标记。"""
    f = Path(app_dir) / name
    if not f.exists():
        return False
    try:
        f.unlink()
    except OSError:
        pass
    return True
