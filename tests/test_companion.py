"""陪伴程序端到端测试：模拟 Ollama（流式 + 工具调用）、真实文件桥、假 TTS/播放器。"""
import json, sys, threading, time, tempfile, pathlib, http.server, socketserver
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
import numpy as np
from spiritpal.config import load_config, load_persona
from spiritpal.game_link import GameLink
from spiritpal.llm import LLM
from spiritpal.brain import Brain
from spiritpal.speaker import Speaker
from spiritpal.guides import GuideFinder, tokenize
from spiritpal.tts import NoTTS, clean_for_speech

REQUESTS = []
VISION = {"on": True}

class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        body = json.dumps({"models": [{"name": "qwen3.5:4b"}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        n = int(self.headers["Content-Length"]); req = json.loads(self.rfile.read(n))
        if self.path == "/api/show":
            caps = ["completion", "vision"] if VISION["on"] else ["completion", "tools"]
            body = json.dumps({"capabilities": caps}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
            return
        REQUESTS.append(req)
        last = req["messages"][-1]["content"]
        system = req["messages"][0]["content"]
        if req.get("tools") and "记住" in last:
            chunks = [{"message": {"content": "", "tool_calls": [{"function": {"name": "remember", "arguments": {"fact": "玩家喜欢用双刀"}}}]}, "done": True}]
        elif req["messages"][-1].get("images"):
            chunks = [{"message": {"content": "【惊讶】我看到你只剩三成血了！快喝药。"}, "done": True}]
        elif "【没查到资料】" in system:
            chunks = [{"message": {"content": "【难过】本萤的小本本上没记这个呢。去 B 站搜搜吧！影刹会幻影连招，在断魂崖枯树下有宝箱。"}, "done": True}]
        elif "【攻略资料" in system:
            chunks = [{"message": {"content": "【得意】"}}, {"message": {"content": "听好了大侠！魔渊二阶段会跳劈，"}}, {"message": {"content": "往他左边闪就行。"}, "done": True}]
        elif "游戏事件" in last:
            chunks = [{"message": {"content": "【得意】记下了记下了，第三次！"}, "done": True}]
        elif "话痨测试" in last:
            chunks = [{"message": {"content": "【叹气】哎哟喂？大侠你可算来了。本萤等得灯都快灭了。**今天**去哪儿？（叉腰）我还有好多话。再说一句。"}, "done": True}]
        else:
            chunks = [{"message": {"content": "<think></think>【开心】"}}, {"message": {"content": "哎哟喂，大侠你终于理我啦！"}}, {"message": {"content": "今天想去哪儿挨揍"}}, {"message": {"content": "？"}, "done": True}]
        self.send_response(200); self.send_header("Content-Type", "application/x-ndjson"); self.end_headers()
        for c in chunks:
            self.wfile.write((json.dumps(c, ensure_ascii=False) + "\n").encode()); self.wfile.flush(); time.sleep(0.01)

class FakePlayer:
    playing = False; on_level = None
    def stop(self): pass
    def play(self, a, r): return True

def main():
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Fake); port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    rt = pathlib.Path(tempfile.mkdtemp())
    (rt / "state.json").write_text(json.dumps({"inGame": True, "map": "PBZ_Test", "hp": 300, "hpMax": 1000, "deaths": 2, "sessionMinutes": 15}))
    (rt / "events.jsonl").write_text("")
    cfg = load_config(); cfg["llm"]["base_url"] = f"http://127.0.0.1:{port}"
    cfg["guides"]["web_search"] = False
    cfg["banter"]["chattiness"] = 1.0
    cfg["banter"]["mode"] = "chatty"   # 这里测的是话多模式下的事件和找话题
    persona = load_persona("ayin")
    gdir = pathlib.Path(tempfile.mkdtemp()); (gdir / "boss.md").write_text("# 魔渊 打法\n二阶段跳劈往左闪，破防后处决。\n# 阿花\n新娘阿花怕火。\n", encoding="utf-8")
    cfg["guides"]["local_dir"] = str(gdir)
    link = GameLink(rt)
    spoken = []
    class UI:
        def subtitle(self, t, s): spoken.append(t)
        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): pass
    llm = LLM(cfg["llm"]); assert llm.check() is None
    sp = Speaker(NoTTS(), FakePlayer(), link, UI())
    brain = Brain(cfg, persona, llm, GuideFinder(cfg["guides"], ROOT / "companion"), link, sp, pathlib.Path(tempfile.mkdtemp()), UI())
    brain.line_pool = False  # 备台词会在空闲时偷偷发请求，这里要数请求数，关掉（test_lines 单独测）

    def wait(n, timeout=15):
        t = time.time()
        while len(spoken) < n and time.time() - t < timeout: time.sleep(0.05)
        while sp.busy and time.time() - t < timeout: time.sleep(0.05)

    brain.user_said("阿萤你好")
    wait(2)
    print("闲聊:", spoken)
    assert spoken[0] == "哎哟喂，大侠你终于理我啦！" and spoken[1] == "今天想去哪儿挨揍？"
    sysmsg = REQUESTS[-1]["messages"][0]["content"]
    assert "30%" in sysmsg and "阿萤" in sysmsg and "PBZ_Test" not in sysmsg   # 不给地图代号：实测她会念出来
    assert REQUESTS[-1]["think"] is False and REQUESTS[-1]["tools"]

    spoken.clear()
    brain.user_said("魔渊二阶段怎么打")
    wait(2)
    print("攻略:", spoken)
    assert any("左边闪" in s for s in spoken)
    req = REQUESTS[-1]
    assert "二阶段跳劈往左闪" in req["messages"][0]["content"] and not req.get("tools")   # 程序先查，不靠模型调工具

    # 查不到：不准编，只说一两句承认没查到（模型硬编的第三句被截掉）
    spoken.clear()
    brain.user_said("影刹怎么打")
    wait(1)
    time.sleep(0.5)
    print("查不到:", spoken)
    assert "【没查到资料】" in REQUESTS[-1]["messages"][0]["content"]
    assert spoken == ["本萤的小本本上没记这个呢。", "去 B 站搜搜吧！"], spoken

    # 话太多：闲聊最多两句完整的话，短感叹不算；自创标签和括号动作不念
    spoken.clear()
    brain.user_said("话痨测试")
    wait(2)
    time.sleep(0.5)
    print("话痨:", spoken)
    assert len(spoken) == 3 and spoken[0] == "哎哟喂？", spoken
    assert not any("叹气" in s or "再说一句" in s for s in spoken), spoken

    spoken.clear()
    with open(rt / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"type": "player_died", "deaths": 3, "seq": 1}) + "\n")
    for ev in link.poll_events(): brain.game_event(ev)
    wait(1)
    print("死亡吐槽:", spoken)
    assert spoken == ["记下了记下了，第三次！"]
    assert "第 3 次死亡" in REQUESTS[-1]["messages"][-1]["content"]

    # 紧急提醒：残血该喝药 → 直接喊人设里写好的短句，不问 AI
    brain.min_gap = 0
    n_req = len(REQUESTS)
    spoken.clear()
    brain.game_event({"type": "need_heal", "ratio": 0.12, "seconds": 6, "combat": True})
    wait(1)
    print("催喝药:", spoken)
    quick = [l.split("】", 1)[-1] for l in persona.get("quick_lines", "need_heal")]
    assert len(spoken) == 1 and spoken[0] in quick, spoken
    assert len(REQUESTS) == n_req, "紧急提醒不该等 AI"
    # 不在打架时残血不急：交给 AI 说
    brain._urgent_last = 0
    spoken.clear()
    brain.game_event({"type": "low_hp", "ratio": 0.2, "percent": 20, "combat": False})
    wait(1)
    # 假模型对事件总回“第三次”：数字不对、又和上一句撞车 → 带着原因重来一次，重来的那句没问题就说
    assert len(REQUESTS) == n_req + 2 and "血量只剩" in REQUESTS[n_req]["messages"][-1]["content"], len(REQUESTS) - n_req
    assert "这句不行" in REQUESTS[-1]["messages"][-1]["content"], REQUESTS[-1]["messages"][-1]
    assert spoken == ["哎哟喂，大侠你终于理我啦！"], spoken

    # 走路吐槽：设置页关掉“摔跤、迷路”就不说；打开时摔下去会说
    from spiritpal.brain import BANTER_GROUPS
    brain.off = set(BANTER_GROUPS["clumsy"][2])
    n_req = len(REQUESTS)
    brain.game_event({"type": "fell", "meters": 20})
    time.sleep(0.3)
    assert len(REQUESTS) == n_req
    brain.off = set()
    brain.game_event({"type": "fell", "meters": 20})
    wait(1); time.sleep(0.3)
    assert "20 米" in REQUESTS[n_req]["messages"][-1]["content"]

    # 满血还喝药：一定吐槽（先等上一句说完）
    time.sleep(1.0)
    while sp.busy or not brain._jobs.empty(): time.sleep(0.05)
    brain._last_event.clear(); brain._last_spoke = 0
    n_req = len(REQUESTS)
    brain.game_event({"type": "healed", "from": 85, "to": 100, "wasLow": False, "wasted": True})
    t0 = time.time()
    while len(REQUESTS) == n_req and time.time() - t0 < 10: time.sleep(0.05)
    assert "八成血以上还喝药：是" in REQUESTS[n_req]["messages"][-1]["content"], (len(REQUESTS) - n_req, REQUESTS[n_req]["messages"][-1]["content"])
    assert "吐槽他浪费药" in REQUESTS[n_req]["messages"][-1]["content"]  # 程序先下结论，不让小模型自己读“是/否”
    while sp.busy or not brain._jobs.empty(): time.sleep(0.05)   # 等这句（假模型两次都报错数，改念写好的台词）说完
    time.sleep(0.3)
    # 血快空：秒喊
    brain._urgent_last = 0; brain._last_event.clear()
    spoken.clear(); n_req = len(REQUESTS)
    brain.game_event({"type": "critical_hp", "percent": 8, "combat": True})
    wait(1)
    assert len(spoken) == 1 and len(REQUESTS) == n_req, spoken

    # 毒舌程度进提示词
    brain.roast = 0.1
    assert "温柔模式" in brain._system()
    brain.roast = 0.95
    assert "毒舌模式" in brain._system()

    # 卡关递攻略：在同一个 Boss 手里死第 3 次，自动查打法
    brain._last_event.clear()
    brain.game_event({"type": "boss_appeared", "boss": "魔渊", "firstTime": True})
    wait(1)
    for i in range(3):
        brain._last_event.clear(); brain._last_spoke = 0
        spoken.clear()
        brain.game_event({"type": "player_died", "deaths": 4 + i, "boss": "魔渊", "bossHpRatio": 0.5})
        wait(1); time.sleep(0.3)
    print("卡关递攻略:", spoken)
    # 方案：先问要不要听，说“要”才讲
    assert "要不要听听打法" in REQUESTS[-1]["messages"][0]["content"]
    assert brain._tip_offer[0] == "魔渊"
    spoken.clear()
    brain.user_said("要")
    wait(1); time.sleep(0.3)
    print("说要以后:", spoken)
    assert "二阶段跳劈往左闪" in REQUESTS[-1]["messages"][0]["content"]

    inbox = (rt / "inbox.txt").read_text(encoding="utf-8").splitlines()
    print("发给游戏的指令:", inbox[:6], "...共", len(inbox))
    assert inbox[0].startswith("#epoch") and any(l.startswith("say\t记下了") for l in inbox)
    assert any(l == "emote\tsmug" for l in inbox) and any(l.startswith("talk\t1") for l in inbox)

    # inbox 轮转：游戏确认后清空
    ep = inbox[0].split("\t")[1]
    for i in range(70): link.send("ping")
    (rt / "ack.txt").write_text(f"{ep}\t{link._lines}")
    link.send("say", "新的一轮")
    new = (rt / "inbox.txt").read_text(encoding="utf-8").splitlines()
    assert new[0] != inbox[0] and new[1] == "say\t新的一轮", new[:2]

    # 看一眼：截图挂在最后一条用户消息上，交给能看图的模型
    import spiritpal.vision as vision
    vision.grab_screen = lambda max_side=1024: ("QUFBQQ==", "ok")
    spoken.clear()
    brain.user_said("你看我现在这个血量危险吗")
    wait(1)
    time.sleep(0.3)
    print("看一眼:", spoken)
    req = REQUESTS[-1]
    assert req["messages"][-1]["images"] == ["QUFBQQ=="] and "【看画面】" in req["messages"][0]["content"]
    assert not req.get("tools") and spoken and "三成血" in spoken[0]
    # 历史里只存文字，不存图片
    assert all("images" not in m for m in brain.history)
    # 模型看不了图：按“看一眼”键时老实说，不截图
    VISION["on"] = False
    llm._vision = None
    n0 = len(REQUESTS)
    spoken.clear()
    brain.look()
    wait(1)
    time.sleep(0.3)
    print("看不见:", spoken)
    assert any("看不见" in s for s in spoken) and len(spoken) == 1, spoken
    assert all(not r["messages"][-1].get("images") for r in REQUESTS[n0:])

    # 截图编码：缩小并压成 JPEG
    import base64
    arr = (np.random.default_rng(0).random((1440, 2560, 3)) * 255).astype(np.uint8)
    jpg = base64.b64decode(vision.encode_jpeg(arr, 1024))
    assert jpg[:2] == b"\xff\xd8" and len(jpg) < 2_000_000

    assert clean_for_speech("（叉腰）哼～大侠😀 **厉害**") == "哼大侠 厉害"
    print("PASS companion e2e")

main()
