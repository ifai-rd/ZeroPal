"""读取 config.toml 和角色配置，自动寻找游戏目录。"""
from __future__ import annotations

import logging
import os
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("spiritpal")

APP_DIR = Path(__file__).resolve().parents[1]

MOD_RUNTIME_REL = Path("platform/steam/ue4ss/Mods/SpiritPal/runtime")
MOD_RUNTIME_ALT = [
    Path("platform/wegame/ue4ss/Mods/SpiritPal/runtime"),
]


def _deep_merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_toml(path: Path) -> dict:
    # utf-8-sig：老版记事本保存会在开头加 BOM，tomllib 直接读会报“Invalid statement”
    return tomllib.loads(Path(path).read_bytes().decode("utf-8-sig"))


def ensure_hf_mirror(timeout: float = 3.0) -> str | None:
    """连不上 huggingface.co 时（国内网络常见）自动改用 hf-mirror.com 下载语音模型。
    必须在导入 huggingface_hub / kokoro 之前调用。玩家自己设了 HF_ENDPOINT 就不动。"""
    if os.environ.get("HF_ENDPOINT"):
        return os.environ["HF_ENDPOINT"]
    import urllib.request

    try:
        urllib.request.urlopen("https://huggingface.co/api/models/hexgrad/Kokoro-82M-v1.1-zh", timeout=timeout).close()
        return None
    except Exception:  # noqa: BLE001
        pass
    try:
        urllib.request.urlopen("https://hf-mirror.com/api/models/hexgrad/Kokoro-82M-v1.1-zh", timeout=timeout).close()
    except Exception:  # noqa: BLE001
        return None
    os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
    logging.getLogger(__name__).info("连不上 huggingface.co，语音模型改从 hf-mirror.com 下载")
    return os.environ["HF_ENDPOINT"]


def steam_libraries() -> list[Path]:
    """从注册表/常见位置找 Steam 库目录。"""
    roots: list[Path] = []
    if sys.platform == "win32":
        try:
            import winreg

            for hive, key in [
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
            ]:
                try:
                    with winreg.OpenKey(hive, key) as k:
                        for name in ("SteamPath", "InstallPath"):
                            try:
                                roots.append(Path(winreg.QueryValueEx(k, name)[0]))
                            except OSError:
                                pass
                except OSError:
                    pass
        except ImportError:
            pass
        for drive in "CDEFGH":
            roots += [Path(f"{drive}:/Program Files (x86)/Steam"), Path(f"{drive}:/Steam"), Path(f"{drive}:/SteamLibrary")]
    else:
        roots += [Path.home() / ".steam/steam", Path.home() / ".local/share/Steam"]
    libs: list[Path] = []
    for r in roots:
        vdf = r / "steamapps/libraryfolders.vdf"
        if vdf.exists():
            try:
                text = vdf.read_text(encoding="utf-8", errors="ignore")
                for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                    libs.append(Path(m.group(1).replace("\\\\", "\\")))
            except OSError:
                pass
        if (r / "steamapps").exists():
            libs.append(r)
    seen, out = set(), []
    for p in libs:
        key = str(p).lower()
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def find_game_dir() -> Path | None:
    for lib in steam_libraries():
        common = lib / "steamapps/common"
        if not common.exists():
            continue
        for name in ("PBZ", "Phantom Blade Zero", "PhantomBladeZero"):
            cand = common / name
            if (cand / "ProjectPBZ").exists():
                return cand
        # 兜底：任何含 ProjectPBZ 的目录
        try:
            for cand in common.iterdir():
                if (cand / "ProjectPBZ").exists():
                    return cand
        except OSError:
            pass
    return None


def resolve_runtime_dir(game_cfg: dict) -> Path | None:
    if game_cfg.get("runtime_dir"):
        return Path(game_cfg["runtime_dir"])
    gd = game_cfg.get("game_dir") or ""
    game = Path(gd) if gd else find_game_dir()
    if not game:
        return None
    for rel in [MOD_RUNTIME_REL, *MOD_RUNTIME_ALT]:
        if (game / rel).parent.exists():
            return game / rel
    return game / MOD_RUNTIME_REL


@dataclass
class Persona:
    key: str
    dir: Path
    name: str
    data: dict = field(default_factory=dict)

    @property
    def system_prompt(self) -> str:
        return self.data.get("system_prompt", "")

    @property
    def names(self) -> dict:
        """现在生效的名字 / 对玩家的称呼 / 自称（设置页改过的优先）。"""
        return {"name": self.data.get("name", self.key), "call": self.data.get("player_call", "大侠"),
                "me": self.data.get("self_call", "") or self.base_names.get("me", "") or "我"}

    @property
    def base_names(self) -> dict:
        """角色原文件里写的名字 / 称呼 / 自称：人设、事件提示里写死的这些词要换成现在的。"""
        return self.data.get("_base", {}) or {}

    def get(self, *keys, default=None):
        d = self.data
        for k in keys:
            if not isinstance(d, dict) or k not in d:
                return default
            d = d[k]
        return d


# 默认角色（预设有奥瑞莉、奶蛙和猫主子，阿萤这个角色删了；阿萤的小精灵形象还在简单模型里）
DEFAULT_PERSONA = "queen"


def persona_dirs() -> list[Path]:
    """角色文件夹在哪找：personas/，再加环境变量 SPIRITPAL_EXTRA_PERSONAS 里的目录（测试用的老角色阿萤放在 tests/fixtures）。"""
    extra = [Path(p) for p in os.environ.get("SPIRITPAL_EXTRA_PERSONAS", "").split(os.pathsep) if p]
    return [APP_DIR / "personas", *extra]


def load_persona(key: str) -> Persona:
    pdir = next((d / key for d in persona_dirs() if (d / key / "persona.toml").exists()), APP_DIR / "personas" / key)
    if not (pdir / "persona.toml").exists() and key != DEFAULT_PERSONA:
        # 老设置里还写着已经删掉的角色（比如 ayin）：换成默认角色，别让程序起不来
        log.warning("角色 %s 不存在了，改用默认角色 %s", key, DEFAULT_PERSONA)
        return load_persona(DEFAULT_PERSONA)
    if not (pdir / "persona.toml").exists():
        raise FileNotFoundError(f"找不到角色配置 {pdir / 'persona.toml'}")
    data = load_toml(pdir / "persona.toml")
    base = {"name": data.get("name", key), "call": data.get("player_call", "大侠"), "me": data.get("self_call", "")}
    # 设置页面改过的内容存在 persona.local.toml，覆盖在原文件之上（删掉它 = 恢复默认）
    local = pdir / "persona.local.toml"
    if local.exists():
        try:
            data = _deep_merge(data, load_toml(local))
        except Exception as e:  # noqa: BLE001
            log.warning("persona.local.toml 读取失败，已忽略：%s", e)
    data["_base"] = base
    return Persona(key=key, dir=pdir, name=data.get("name", key), data=data)


def load_config(path: Path | None = None) -> dict:
    path = path or (APP_DIR / "config.toml")
    cfg = load_toml(path)
    local = path.with_name("config.local.toml")
    if local.exists():
        cfg = _deep_merge(cfg, load_toml(local))
    return cfg
