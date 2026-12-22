"""“看一眼”：截一张屏幕图交给本地大模型看（图片只在你电脑里，不上传）。

需要能看图的模型：qwen3.5 系列本身就能看图（Ollama 里显示 vision）。
游戏用“全屏独占”时有些电脑截出来是黑的，改成“无边框窗口”就行。
"""
from __future__ import annotations

import base64
import io
import logging
import re

log = logging.getLogger("spiritpal.vision")

# 玩家这么说的时候，顺手截一张图给她看
LOOK_WORDS = re.compile(r"你看|看看|看一下|看下|瞧瞧|瞅瞅|看这|看我|看那|这是什么|这是啥|这什么|屏幕|画面|这个怎么|这里怎么|这个东西|这个字")


def grab_screen(max_side: int = 1024) -> tuple[str | None, str]:
    """返回 (JPEG 的 base64, 说明)。失败返回 (None, 原因)。"""
    try:
        import mss
        import numpy as np
    except ImportError:
        return None, "缺少截图组件 mss，请重新运行 setup.bat"
    try:
        with mss.mss() as sct:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            shot = sct.grab(mon)
            arr = np.asarray(shot)[:, :, :3][:, :, ::-1]  # BGRA → RGB
    except Exception as e:  # noqa: BLE001
        return None, f"截图失败：{e}"
    if arr.size == 0 or float(arr.mean()) < 3 and float(arr.std()) < 2:
        return None, "截到的画面是全黑的：游戏可能是“全屏独占”模式，改成“无边框窗口”就能看到了"
    return encode_jpeg(arr, max_side), "ok"


def encode_jpeg(arr, max_side: int = 1024, quality: int = 80) -> str:
    """缩小到最长边 max_side 再压成 JPEG（图越小，大模型看得越快、越省显存）。"""
    import numpy as np

    h, w = arr.shape[:2]
    k = max(1, int(np.ceil(max(h, w) / max_side)))
    small = arr[::k, ::k]
    try:
        from PIL import Image

        buf = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(small)).save(buf, "JPEG", quality=quality)
        return base64.b64encode(buf.getvalue()).decode()
    except ImportError:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        from PySide6.QtGui import QImage

        a = np.ascontiguousarray(small)
        img = QImage(a.data, a.shape[1], a.shape[0], 3 * a.shape[1], QImage.Format_RGB888)
        ba = QByteArray()
        b = QBuffer(ba)
        b.open(QIODevice.WriteOnly)
        img.save(b, "JPG", quality)
        return base64.b64encode(bytes(ba)).decode()
