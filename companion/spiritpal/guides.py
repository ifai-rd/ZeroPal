"""找攻略：先查本地攻略库（guides/ 文件夹），不够再联网搜（可关）。

本地库：把 .md/.txt 攻略丢进 guides/，按段落切块，用中文二元组 BM25 检索，不需要额外模型。
语义搜索（可选，设置页打开）：小向量模型按“意思”找，有英特尔 NPU 就跑在 NPU 上。
联网：用 ddgs（DuckDuckGo 等）搜索，抓前几个网页正文交给本地大模型总结。
"""
from __future__ import annotations

import logging
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("spiritpal.guides")


def tokenize(text: str) -> list[str]:
    text = text.lower()
    toks: list[str] = []
    for m in re.finditer(r"[a-z0-9]+|[一-鿿]+", text):
        s = m.group()
        if s[0] < "一":
            toks.append(s)
        else:
            toks.extend(s)                                   # 单字
            toks.extend(s[i:i + 2] for i in range(len(s) - 1))  # 二元组
    return toks


@dataclass
class Passage:
    source: str
    title: str
    text: str


class LocalGuides:
    def __init__(self, folder: Path):
        self.folder = folder
        self.passages: list[Passage] = []
        self._tf: list[Counter] = []
        self._df: Counter = Counter()
        self._avg = 1.0
        self.reload()

    def reload(self):
        self.passages, self._tf, self._df = [], [], Counter()
        if not self.folder.exists():
            return
        for p in sorted(self.folder.rglob("*")):
            if p.suffix.lower() not in (".md", ".txt") or p.name.lower() == "readme.md":
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            self.passages.extend(self._chunk(p.stem, text))
        for ps in self.passages:
            tf = Counter(tokenize(ps.title + " " + ps.text))
            self._tf.append(tf)
            self._df.update(tf.keys())
        self._avg = sum(sum(t.values()) for t in self._tf) / max(1, len(self._tf))
        log.info("本地攻略库：%d 段（%s）", len(self.passages), self.folder)

    @staticmethod
    def _chunk(source: str, text: str, size: int = 420) -> list[Passage]:
        out: list[Passage] = []
        title = source
        buf = ""
        for line in text.splitlines():
            h = re.match(r"^\s*#{1,6}\s*(.+)", line)
            if h:
                if buf.strip():
                    out.append(Passage(source, title, buf.strip()))
                title, buf = h.group(1).strip(), ""
                continue
            buf += line + "\n"
            if len(buf) > size:
                out.append(Passage(source, title, buf.strip()))
                buf = ""
        if buf.strip():
            out.append(Passage(source, title, buf.strip()))
        return out

    def search(self, query: str, k: int = 3) -> list[tuple[float, Passage]]:
        if not self.passages:
            return []
        q = tokenize(query)
        n = len(self.passages)
        scores = []
        for i, tf in enumerate(self._tf):
            dl = sum(tf.values())
            s = 0.0
            for t in set(q):
                f = tf.get(t, 0)
                if not f:
                    continue
                idf = math.log(1 + (n - self._df[t] + 0.5) / (self._df[t] + 0.5))
                s += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * dl / self._avg))
            if s > 0:
                scores.append((s, self.passages[i]))
        scores.sort(key=lambda x: -x[0])
        return scores[:k]


class SemanticGuides:
    """攻略语义搜索：用小向量模型（Qwen3-Embedding 0.6B，有 NPU 跑 NPU，没有跑 CPU）把问题和每段攻略都变成向量，
    比“意思”像不像。玩家换个说法问（“那个会分身的女的怎么打”）也能找到对的那段，关键词检索做不到。

    每段攻略的向量第一次算好存进缓存文件，攻略没变就不重算；只在后台线程里建，建好之前照常用关键词检索。"""

    INSTRUCT = "Instruct: 给定玩家关于动作游戏《影之刃零》的提问，找出能回答它的攻略段落\nQuery: "

    def __init__(self, local: "LocalGuides", model_dir: Path, cache: Path, device: str = "NPU"):
        self.local = local
        self.model_dir = model_dir
        self.cache = cache
        self.device = device
        self.pipe = None
        self.vecs = None          # [段数, 维度]，已归一化
        self.passages: list[Passage] = []
        self.ready = False
        import threading

        self.lock = threading.Lock()
        threading.Thread(target=self._build, daemon=True, name="guides-embed").start()

    def _load(self):
        from . import npu  # noqa: F401  先导入：它会关掉 OpenVINO 的使用统计
        import openvino_genai as og

        P = og.TextEmbeddingPipeline
        cfg = P.Config(max_length=512, pad_to_max_length=self.device.startswith("NPU"), normalize=True,
                       pooling_type=P.PoolingType.LAST_TOKEN, padding_side="left", batch_size=1,
                       query_instruction=self.INSTRUCT)
        return P(str(self.model_dir), self.device, cfg, **npu.compile_props())

    def _texts(self) -> list[str]:
        return [f"{p.title}\n{p.text}" for p in self.passages]

    def _build(self):
        import hashlib

        import numpy as np

        try:
            self.passages = list(self.local.passages)   # 记下建索引时的那批段落（攻略库重读后下标会变）
            texts = self._texts()
            key = hashlib.sha1(("\x00".join(texts) + str(self.model_dir)).encode("utf-8")).hexdigest()
            vecs = None
            if self.cache.exists():
                try:
                    d = np.load(self.cache)
                    if str(d["key"]) == key:
                        vecs = d["vecs"]
                except Exception:  # noqa: BLE001
                    vecs = None
            self.pipe = self._load()
            if vecs is None:
                log.info("攻略语义索引：第一次计算 %d 段（%s）…", len(texts), self.device)
                vecs = np.asarray([self.pipe.embed_documents([t])[0] for t in texts], dtype=np.float32)
                self.cache.parent.mkdir(parents=True, exist_ok=True)
                np.savez(self.cache, key=key, vecs=vecs)
            self.vecs = vecs
            self.ready = True
            log.info("攻略语义搜索准备好了（%d 段，%s）", len(texts), self.device)
        except Exception as e:  # noqa: BLE001
            log.warning("攻略语义搜索用不了（%s），只用关键词检索", e)

    def search(self, query: str, k: int = 3) -> list[tuple[float, Passage]]:
        if not self.ready or self.vecs is None or not len(self.vecs):
            return []
        import numpy as np

        try:
            with self.lock:
                q = np.asarray(self.pipe.embed_query(query), dtype=np.float32)
        except Exception as e:  # noqa: BLE001
            log.warning("语义搜索出错：%s", e)
            return []
        sims = self.vecs @ q / (np.linalg.norm(q) or 1.0)
        top = np.argsort(-sims)[:k]
        return [(float(sims[i]), self.passages[i]) for i in top]


BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")


def _plain(html: str) -> str:
    import html as _h

    return re.sub(r"\s+", " ", _h.unescape(re.sub(r"(?s)<[^>]+>", "", html or ""))).strip()


def _bing_real_url(href: str) -> str:
    """必应有时把结果链接包成 bing.com/ck/a?...&u=a1<base64>，解出真实地址。"""
    import base64
    import html as _h
    from urllib.parse import parse_qs, urlparse

    href = _h.unescape(href)
    if "bing.com/ck/a" not in href:
        return href
    u = (parse_qs(urlparse(href).query).get("u") or [""])[0]
    if u.startswith("a1"):
        u = u[2:]
    try:
        return base64.urlsafe_b64decode(u + "=" * (-len(u) % 4)).decode("utf-8", "ignore") or href
    except Exception:  # noqa: BLE001
        return href


def parse_bing(html: str) -> list[dict]:
    """从必应结果页里取出 标题 / 链接 / 摘要。"""
    out = []
    for block in re.split(r'<li[^>]*class="b_algo[^"]*"', html or "")[1:]:
        block = block.split("</li>", 1)[0] if "</li>" in block else block
        m = re.search(r'(?s)<h2[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block)
        if not m:
            continue
        p = re.search(r'(?s)<div[^>]*class="b_caption[^"]*"[^>]*>.*?<p[^>]*>(.*?)</p>', block) or \
            re.search(r"(?s)<p[^>]*>(.*?)</p>", block)
        title = _plain(m.group(2))
        url = _bing_real_url(m.group(1))
        if title and url.startswith("http"):
            out.append({"title": title, "url": url, "snippet": _plain(p.group(1)) if p else ""})
    return out


def parse_baidu(html: str) -> list[dict]:
    """从百度结果页取出 标题 / 真实链接（mu 属性）/ 摘要；跳过百度自家的推荐、热榜。"""
    out = []
    for block in re.split(r'<div[^>]*class="result[^"]*c-container', html or "")[1:]:
        m = re.search(r' mu="(https?://[^"]+)"', block)
        t = re.search(r"(?s)<h3[^>]*>(.*?)</h3>", block)
        if not m or not t:
            continue
        url = m.group(1)
        if re.search(r"baidu\.com", url.split("/")[2]):
            continue
        body = _plain(re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", "", block))
        out.append({"title": _plain(t.group(1)), "url": url, "snippet": body[:300]})
    return out


class WebGuides:
    def __init__(self, results: int = 4, prefix: str = "影之刃零", backend: str = "bing,auto"):
        self.results = results
        self.prefix = prefix
        self.backend = backend or "auto"
        import httpx

        self.http = httpx.Client(timeout=2.5, follow_redirects=True,
                                 headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SpiritPal/1.0"})

    # 搜索失败（国内网络常见：超时或返回无关结果）后，这么多秒内直接跳过，不让玩家干等
    BACKOFF_SECONDS = 600
    TIMEOUT_SECONDS = 4
    # 整个联网查询最多等这么久（游戏电脑上几个搜索站连不上，一个个超时，玩家等了 29 秒）
    BUDGET_SECONDS = 4.0

    def search(self, query: str, force: bool = False) -> list[dict]:
        """force：玩家明说“上网查”，不管刚才是不是失败过都再试一次。"""
        import time as _t

        left = getattr(self, "_down_until", 0) - _t.time()
        if left > 0 and not force:
            log.info("联网搜攻略刚失败过，%d 秒内先不联网：%s", left, query[:30])
            return []
        # 放到后台线程跑，超过预算就不等了（搜索库自己的超时不可靠，多个后端会挨个试）
        import threading

        box: list = []
        th = threading.Thread(target=lambda: box.append(self._search(query)), daemon=True, name="web-search")
        th.start()
        th.join(self.BUDGET_SECONDS)
        hits = box[0] if box else []
        # 搜偏了（实机：搜回电影《影》的百科）：整页没提到这个游戏的不要，免得她照着无关内容说
        off = [h for h in hits if not self._about_game(h)]
        if off:
            log.info("搜到的不是这个游戏，不用：%s", "；".join(h["title"][:20] for h in off))
            hits = [h for h in hits if h not in off]
            if not hits:   # 网是通的，只是这一句没搜对：不算连不上，下一句照样能联网
                return []
        if not box:
            log.info("联网搜攻略超过 %.0f 秒，不等了", self.BUDGET_SECONDS)
        if not hits:
            self._down_until = _t.time() + self.BACKOFF_SECONDS
            log.info("联网搜攻略没搜到（%s），%d 分钟内先不联网", query[:30], self.BACKOFF_SECONDS // 60)
        else:
            self._down_until = 0
            log.info("联网搜到 %d 条：%s", len(hits), "；".join(h["title"][:20] for h in hits))
        return hits

    # 玩家原话里的口头语：搜索引擎对长句很敏感（实机：整句“你刚帮我去翻破军在哪…”搜不到，“破军 在哪”就能搜到）
    SPOKEN_RE = re.compile(r"你刚才|你刚|刚才|帮我|帮忙|给我|替我|你去|你|去翻|翻翻|翻出来|翻|找找|找一下|查一下|查查|搜一下|搜搜|"
                           r"上网|网上|联网|现在|了没了|了没|没了|出来|快点|快|告诉我|一下|呗|吧|呀|啊|嘛|呢|吗|了|我")

    def _about_game(self, hit: dict) -> bool:
        page = re.sub(r"\s+", "", " ".join(str(hit.get(k) or "") for k in ("title", "snippet", "text")))
        return self.prefix in page or bool(re.search(r"影之刃|影刃零|phantomblade", page, re.I))

    @classmethod
    def clean_query(cls, query: str) -> str:
        q = re.sub(r"[，。！？、,.!?；;：:\s]+", " ", cls.SPOKEN_RE.sub(" ", query or ""))
        # “破军在哪”要拆成“破军 在哪”：百度对连着写的整句会搜偏
        q = re.sub(r"(在哪里|在哪儿|在哪|怎么打|怎么过|怎么获得|怎么拿|怎么得|哪里|打法|攻略|位置)", r" \1 ", q)
        return re.sub(r"\s+", " ", q).strip() or (query or "").strip()

    def _search(self, query: str) -> list[dict]:
        query = self.clean_query(query)
        q = query if self.prefix in query else f"{self.prefix} {query}"
        hits: list[dict] = []
        backends = [b.strip() for b in self.backend.split(",") if b.strip()]
        # 实机：cn.bing.com 对“影之刃零 破军 在哪”这类三个词以上的搜索只回“影”的百科，百度结果准，先用百度
        hits = self._baidu(q)
        if not hits and "bing" in backends:
            # 实机：ddgs 9.x 已经没有 bing 引擎了，写 bing 会被忽略，去连 DuckDuckGo、Brave，
            # 国内网络下都要超时十几秒。cn.bing.com 在游戏电脑上只要 0.2 秒：自己请求结果页来解析
            hits = self._bing(q)
            backends = [b for b in backends if b != "bing"]
        if not hits and backends:
            hits = self._ddgs(q, ",".join(backends))
        out = []
        import time as _t
        end = _t.time() + self.BUDGET_SECONDS * 0.6
        for h in hits:
            item = dict(h)
            item["text"] = self._fetch(item["url"]) if item["url"] and _t.time() < end else ""
            out.append(item)
        return out

    def _baidu(self, q: str) -> list[dict]:
        try:
            r = self.http.get("https://www.baidu.com/s", params={"wd": q},
                              headers={"User-Agent": BROWSER_UA, "Accept-Language": "zh-CN,zh;q=0.9",
                                       "Accept": "text/html,application/xhtml+xml"},
                              timeout=self.TIMEOUT_SECONDS)
            hits = parse_baidu(r.text)[: self.results] if r.status_code == 200 else []
        except Exception as e:  # noqa: BLE001
            log.warning("百度搜索失败：%s", e)
            return []
        if not hits:
            log.info("百度没返回结果（可能要验证）")
        return hits

    BING_URL = "https://cn.bing.com/search"

    def _bing(self, q: str) -> list[dict]:
        try:
            r = self.http.get(self.BING_URL, params={"q": q, "ensearch": "0", "FORM": "QBLH"},
                              headers={"User-Agent": BROWSER_UA, "Accept-Language": "zh-CN,zh;q=0.9"},
                              timeout=self.TIMEOUT_SECONDS)
            if r.status_code != 200:
                log.warning("必应搜索返回 %s", r.status_code)
                return []
            hits = parse_bing(r.text)[: self.results]
        except Exception as e:  # noqa: BLE001
            log.warning("必应搜索失败：%s", e)
            return []
        if not hits:
            log.info("必应没返回结果（可能页面改版或要验证）")
        return hits

    def _ddgs(self, q: str, backend: str) -> list[dict]:
        try:
            from ddgs import DDGS
        except ImportError:
            try:
                from duckduckgo_search import DDGS  # 旧包名
            except ImportError:
                log.warning("没装 ddgs，无法联网搜攻略（pip install ddgs）")
                return []
        try:
            try:
                hits = list(DDGS(timeout=self.TIMEOUT_SECONDS).text(q, region="cn-zh", max_results=self.results, backend=backend))
            except TypeError:  # 旧版没有 timeout/backend 参数
                hits = list(DDGS().text(q, region="cn-zh", max_results=self.results))
        except Exception as e:
            log.warning("联网搜索失败：%s", e)
            return []
        return [{"title": h.get("title", ""), "url": h.get("href", ""), "snippet": h.get("body", "")} for h in hits]

    def _fetch(self, url: str, limit: int = 1800) -> str:
        try:
            r = self.http.get(url)
            if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
                return ""
            html = r.text
        except Exception:
            return ""
        try:
            import trafilatura

            text = trafilatura.extract(html, include_comments=False) or ""
        except Exception:
            text = re.sub(r"(?is)<(script|style|nav|footer|header)[^>]*>.*?</\1>", " ", html)
            text = re.sub(r"(?s)<[^>]+>", " ", text)
            text = re.sub(r"\s+", " ", text)
        return text[:limit]


class GuideFinder:
    def __init__(self, cfg: dict, app_dir: Path):
        folder = Path(cfg.get("local_dir", "guides"))
        if not folder.is_absolute():
            folder = app_dir / folder
        self.local = LocalGuides(folder)
        self.semantic = self._semantic(cfg) if cfg.get("semantic", False) else None
        self.web = WebGuides(int(cfg.get("web_results", 4)), cfg.get("query_prefix", "影之刃零"),
                             cfg.get("search_backend", "bing,auto")) \
            if cfg.get("web_search", True) else None

    def _semantic(self, cfg: dict) -> "SemanticGuides | None":
        """设置页“攻略语义搜索”打开时用。模型没准备好、没装 OpenVINO，就只用关键词检索。"""
        from . import npu

        if not self.local.passages:
            return None
        if not npu.ready(npu.EMBED_DIR):
            log.warning("攻略语义搜索还没准备模型（双击 npu.bat，或设置页点“准备模型”），先只用关键词检索")
            return None
        if not npu.devices():
            log.warning("没装 OpenVINO，攻略语义搜索用不了（双击 npu.bat 安装）")
            return None
        device = "NPU" if npu.has_npu() else "CPU"
        return SemanticGuides(self.local, npu.model_path(npu.EMBED_DIR), npu.CACHE_DIR / "guides_vectors.npz", device)

    # 只算参考：分数太低的段落不给模型看
    LOCAL_CONFIDENT = 8.0
    # 语义相似度（余弦，-1~1）到这个数，就算“找到了”：Qwen3-Embedding 上相关的段落一般 0.6 以上，不相干的 0.3~0.5
    SEMANTIC_CONFIDENT = 0.6
    # 问法里的套话，去掉后剩下的才是“问的是什么”
    GENERIC = re.compile(r"怎么打|怎么过|怎么办|怎么样|怎么|如何|攻略|打法|在哪里|在哪|哪里|有没有|是什么|什么|请问|阿萤|本萤|大侠|一下|呢|吗|啊|呀|吧|的|了|我|你|要|能|会|该|去|打"
                         r"|前面|前方|后面|这里|那里|这边|那边|这儿|那儿|现在|这个|那个|主人|女王|大人|陛下|本小姐|boss|首领|是|有|这|那")

    @classmethod
    def specific(cls, query: str) -> bool:
        """问的东西够不够具体，值不值得联网搜。“前面是哪里”“这个怎么打”去掉套话就什么都不剩，
        搜出来的是网上随便一篇攻略（实机：问“前面是什么”她总说“幻影庄园”，就是网页里撞上的）。"""
        core = cls.GENERIC.sub(" ", (query or "").lower())
        return any(len(t) >= 2 for t in re.findall(r"[a-z0-9]+|[一-鿿]+", core))

    @classmethod
    def _mentions(cls, query: str, p: "Passage", ignore: tuple = ()) -> bool:
        """最相关的那段攻略，是否真的提到了玩家问的东西（不是只撞上了“怎么打”这种套话）。
        ignore：程序自己加进搜索词的东西（比如当前区域名），不算玩家问的
        （实机：问“破军在哪”，搜索词前加了“悲泣溪谷”，撞上悲泣溪谷那篇就当查到了，没去联网）。"""
        for w in ignore:
            if w:
                query = query.replace(w, " ")
        core = cls.GENERIC.sub(" ", query.lower())
        toks = [t for t in tokenize(core) if len(t) >= 2]
        if not toks:
            return False   # 只剩套话（“前面是哪里”）：撞上哪段都不算查到
        hay = (p.title + p.text).lower()
        return any(t in hay for t in toks)

    def lookup(self, query: str) -> str:
        """返回给大模型看的资料文本（可能为空）。"""
        return self.lookup_scored(query)[0]

    def lookup_scored(self, query: str, web: bool | None = None, ignore: tuple = (),
                      force_web: bool = False) -> tuple[str, bool]:
        """返回 (资料文本, 是否可信)。不可信时调用方应让模型承认没查到，而不是硬答。
        web：本地查不到时联不联网；不填就看问得够不够具体（specific）。
        ignore：程序自己加进去的词（区域名），判断“查到了没有”时不算，联网时也不带上。
        force_web：玩家明说“上网查”：本地查到了也再联网搜一次。"""
        ignore = tuple(w for w in ignore if w)
        if web is None:
            web = self.specific(query)
        web = web or force_web
        parts = []
        hits = self.local.search(query, k=3)
        local = [(sc, p) for sc, p in hits if sc >= hits[0][0] * 0.5] if hits else []
        # 第二、三段只在也提到了问的东西时才给：实测小模型会把不相干的段落混进回答
        local = local[:1] + [(sc, p) for sc, p in local[1:] if self._mentions(query, p, ignore)]
        for score, p in local:
            parts.append(f"【本地攻略·{p.title}】\n{p.text[:600]}")
        confident = bool(local) and self._mentions(query, local[0][1], ignore)
        sem = [(sc, p) for sc, p in (self.semantic.search(query, k=3) if self.semantic and self.specific(query) else []) if sc >= self.SEMANTIC_CONFIDENT]
        if sem:
            seen = {id(p) for _, p in local}
            extra = [(sc, p) for sc, p in sem if id(p) not in seen]
            # 关键词没找准：意思最像的那段排第一；找准了：再补一段意思像的
            local = (extra[:1] + local[:1]) if not confident else (local[:2] + extra[:1])
            confident = True
            parts = [f"【本地攻略·{p.title}】\n{p.text[:600]}" for _, p in local]
        if self.web and web and (force_web or not confident):
            wq = query
            for w in ignore:
                wq = wq.replace(w, " ")
            wq = re.sub(r"\s+", " ", wq).strip() or query
            for h in (self.web.search(wq, force=True) if force_web else self.web.search(wq)):
                body = h["text"] or h["snippet"]
                if body:
                    parts.append(f"【网页·{h['title']}】\n{body[:1200]}")
                    confident = True
        return "\n\n".join(parts)[:5000], confident
