"""边合成边播（CPU 版声音整句合成完才念，开口慢）：
GPT-SoVITS 流式返回 WAV 头 + 裸 PCM，第一块到了就开始播；打断时停止接收。"""
import http.server
import io
import pathlib
import struct
import sys
import threading
import time
import wave

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "companion"))
from spiritpal import tts as ttsmod  # noqa: E402
from spiritpal.audio import StreamAudio  # noqa: E402

RATE = 32000


def wav_header(rate):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"")
    return b.getvalue()[:44]


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.end_headers()
        self.wfile.write(wav_header(RATE))
        self.wfile.flush()
        pcm = (np.sin(np.arange(RATE // 10) / 5) * 8000).astype(np.int16).tobytes()
        for _ in range(5):      # 5 块，每块 0.1 秒音频，隔 0.15 秒发一块（模拟边合成边发）
            time.sleep(0.15)
            try:
                self.wfile.write(pcm)
                self.wfile.flush()
            except OSError:
                return


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    t = ttsmod.GptSovitsTTS.__new__(ttsmod.GptSovitsTTS)
    import httpx
    t.client = httpx.Client(timeout=10)
    t.cfg = {"url": f"http://127.0.0.1:{port}/tts"}
    t.url, t.quiet, t.ref, t.prompt, t.speed = t.cfg["url"], "", "r.wav", "p", 1.0
    t.proc, t._kokoro = None, None
    t._alive = lambda: True
    assert t.streams
    t0 = time.time()
    sa = t.synth_stream("你好呀")
    first = time.time() - t0
    assert isinstance(sa, StreamAudio) and sa.rate == RATE, sa
    assert first < 0.5, f"拿到 WAV 头就该返回，不等整句：{first:.2f}s"
    assert sa.wait_done(5) and len(sa) == 5 * (RATE // 10), len(sa)
    assert sa.read(0, 100) is not None and sa.read(len(sa), 10) is None

    sa2 = t.synth_stream("打断我")   # 播一半被打断：取消后不再收
    sa2.cancel()
    assert sa2.done
    srv.shutdown()

    print("PASS tts stream")


if __name__ == "__main__":
    main()


def test_speaker_streams():
    from spiritpal.speaker import Speaker
    played, subs = [], []

    class StreamTTS:
        split_long, streams = True, True

        def synth(self, text):
            return np.zeros(100, np.float32), 24000

        def synth_stream(self, text):
            sa = StreamAudio(24000)

            def feed():
                for _ in range(3):
                    time.sleep(0.05)
                    sa.append(np.zeros(240, np.float32))
                sa.finish()
            threading.Thread(target=feed, daemon=True).start()
            return sa

    class Player:
        playing, on_level = False, None
        def stop(self): pass
        def play(self, a, r):
            pos, t0 = 0, time.time()
            while True:
                c = a.read(pos, 100)
                if c is None:
                    break
                pos += len(c)
            played.append((pos, time.time() - t0))
            return True

    class Link:
        def __getattr__(self, n): return lambda *a, **k: None

    class UI:
        def subtitle(self, t, s): subs.append(t)
        def speaking(self, on): pass
    sp = Speaker(StreamTTS(), Player(), Link(), UI())
    sp.say("听好了，前面那个大家伙出招前会先抬手，看到就往右翻滚。")
    deadline = time.time() + 5
    while (sp.busy or len(played) < 1) and time.time() < deadline:
        time.sleep(0.05)
    assert len(played) == 1 and played[0][0] == 720, played   # 流式时整句一次请求，不切
    assert subs[0].startswith("听好了，前面"), subs
    print("PASS speaker streams")


if __name__ == "__main__":
    test_speaker_streams()
