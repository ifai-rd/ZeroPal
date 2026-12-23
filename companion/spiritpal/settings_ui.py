"""零伴 · 控制窗口（PySide6）：左上角运行、停止、重启陪伴程序，右边改设置。

风格取自《影之刃零》的“水墨 + 朋克”：墨黑底、骨白字、古铜金点缀和细线，标题用楷体。
- 游戏内精灵的外观、大小、位置、战斗行为：拖动即时写入 runtime/settings.txt，游戏 2 秒内生效
- 角色、声音、大模型、按键：点“保存”后写入本地覆盖文件，下一句话生效（按键、语音识别会自动重启陪伴程序）
- 运行、停止、看状态：都在 control.py

单独运行：python -m spiritpal.settings_ui     （或双击 settings.bat）
"""
from __future__ import annotations

import copy
import logging
import math
import re
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal, Property
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QGuiApplication, QIcon, QKeySequence, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QFileDialog,
                               QFrame, QGraphicsDropShadowEffect, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSlider, QStackedWidget,
                               QVBoxLayout, QWidget)

from .brain import BANTER_GROUPS
from .persona_kit import (CALL_PRESETS, GREETING_MODES, SELF_PRESETS, STARTERS, TRAITS, compose_prompt,
                          default_greeting, fill)
from .config import APP_DIR

log = logging.getLogger("spiritpal.settings")
from .tts import kokoro_voices
from .settings_store import GAME_DEFAULTS, PERSONA_DIR, SettingsStore, buddy_height_cm, buddy_scale_for_height
from . import buddies as buddylib
from . import control
from . import skins as skinlib
from .llm import REMOTE_PRESETS, is_remote

# ---------------------------------------------------------------- 配色
INK = "#0b0b0d"
PANEL = "#121215"
PANEL2 = "#17171b"
LINE = "#2a2930"
BONE = "#ebe4d2"
MUTED = "#8f8878"
DIM = "#5d584e"
# 主调：古铜金（大红色看着奇怪，换成《影之刃零》的墨黑 + 骨白 + 暗金）。变量名沿用 RED，免得到处改
RED = "#a8874a"
RED_HI = "#c9a764"
GOLD = "#c8a35a"
WINE = "#7a2a2c"   # 暗酒红：只给“恢复默认”这类会丢东西的按钮

HEAD_FONTS = ["STXingkai", "华文行楷", "KaiTi", "楷体", "STKaiti", "Noto Serif CJK SC", "Source Han Serif SC", "serif"]
BODY_FONTS = ["Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Source Han Sans SC", "sans-serif"]


def head_font(size: int, bold=False) -> QFont:
    f = QFont()
    f.setFamilies(HEAD_FONTS)
    f.setPointSize(size)
    f.setBold(bold)
    return f


def body_font(size: int = 10, bold=False) -> QFont:
    f = QFont()
    f.setFamilies(BODY_FONTS)
    f.setPointSize(size)
    f.setBold(bold)
    return f


QSS = f"""
* {{ color: {BONE}; font-family: "Microsoft YaHei UI","Microsoft YaHei","PingFang SC","Noto Sans CJK SC"; font-size: 10pt; }}
QWidget#root {{ background: transparent; }}
QLabel[role="hint"] {{ color: {MUTED}; font-size: 9pt; }}
QLabel[role="label"] {{ color: {BONE}; font-size: 10pt; }}
QLabel[role="value"] {{ color: {GOLD}; font-size: 9pt; font-family: "Consolas","JetBrains Mono",monospace; }}
QLabel[role="h1"] {{ font-family: "STXingkai","华文行楷","KaiTi","楷体","Noto Serif CJK SC","serif"; font-size: 30pt; color: {BONE}; }}
QLabel[role="h2"] {{ font-family: "KaiTi","楷体","STKaiti","Noto Serif CJK SC","serif"; font-size: 15pt; color: {BONE}; }}
QLabel[role="brand"] {{ font-family: "STXingkai","华文行楷","KaiTi","楷体","Noto Serif CJK SC","serif"; font-size: 20pt; color: {BONE}; }}
QLabel[role="seal"] {{ font-family: "KaiTi","楷体","Noto Serif CJK SC","serif"; font-size: 20pt; color: {INK}; background: {RED}; border-radius: 2px; }}
QLabel[role="en"] {{ color: {DIM}; font-size: 8pt; letter-spacing: 3px; }}
QLineEdit, QPlainTextEdit, QComboBox {{
    background: {PANEL2}; border: 1px solid {LINE}; border-radius: 2px; padding: 7px 10px;
    selection-background-color: {RED}; selection-color: {INK};
}}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border: 1px solid {RED}; }}
QPlainTextEdit {{ padding: 10px; line-height: 150%; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url(__ARROW__); width: 10px; height: 6px; margin-right: 10px; }}
QComboBox QAbstractItemView {{ background: {PANEL2}; border: 1px solid {LINE}; selection-background-color: {RED};
    outline: none; padding: 4px; }}
QComboBox QAbstractItemView::item:disabled {{ color: {DIM}; }}
QSlider::groove:horizontal {{ height: 2px; background: {LINE}; }}
QSlider::sub-page:horizontal {{ height: 2px; background: {RED}; }}
QSlider::handle:horizontal {{ width: 10px; height: 18px; margin: -8px 0; background: {BONE};
    border: 2px solid {RED}; border-radius: 1px; }}
QSlider::handle:horizontal:hover {{ background: white; border-color: {RED_HI}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 0; }}
QScrollBar::handle:vertical {{ background: {LINE}; min-height: 30px; border-radius: 2px; }}
QScrollBar::handle:vertical:hover {{ background: {DIM}; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 0 4px; }}
QScrollBar::handle:horizontal {{ background: {LINE}; min-width: 30px; border-radius: 2px; }}
QScrollBar::handle:horizontal:hover {{ background: {DIM}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QPushButton {{ background: transparent; border: 1px solid {LINE}; padding: 8px 18px; border-radius: 2px; }}
QPushButton:hover {{ border-color: {MUTED}; }}
QPushButton[kind="primary"] {{ background: {RED}; border: 1px solid {RED}; color: {INK}; font-weight: bold;
    padding: 9px 26px; letter-spacing: 2px; }}
QPushButton[kind="primary"]:hover {{ background: {RED_HI}; border-color: {RED_HI}; }}
QPushButton[kind="primary"]:disabled {{ background: {LINE}; border-color: {LINE}; color: {MUTED}; }}
QPushButton[kind="stop"] {{ background: rgba(122,42,44,0.35); border: 1px solid {WINE}; font-weight: bold; letter-spacing: 2px; }}
QPushButton[kind="stop"]:hover {{ background: {WINE}; }}
QPushButton[kind="stop"]:disabled {{ background: transparent; border-color: {LINE}; color: {DIM}; }}
QPushButton[kind="ghost"] {{ border: none; color: {MUTED}; padding: 8px 12px; }}
QPushButton[kind="ghost"]:hover {{ color: {BONE}; }}
QPushButton[kind="ghost"]:disabled {{ color: {LINE}; }}
QPushButton[kind="danger"] {{ border: 1px solid {WINE}; color: #b9867f; padding: 8px 14px; }}
QPushButton[kind="danger"]:hover {{ background: {WINE}; color: {BONE}; }}
QPushButton[kind="seg"] {{ border: 1px solid {LINE}; padding: 8px 16px; color: {MUTED}; background: {PANEL2}; }}
QPushButton[kind="seg"]:checked {{ border: 1px solid {RED}; color: {BONE}; background: rgba(168,135,74,0.18); }}
QPushButton[kind="seg"]:hover:!checked {{ color: {BONE}; }}
QPushButton[kind="seg"]:disabled {{ color: {DIM}; background: transparent; }}
QPushButton[kind="chip"] {{ border: 1px solid {LINE}; padding: 6px 14px; color: {MUTED}; background: {PANEL2};
    border-radius: 14px; }}
QPushButton[kind="chip"]:hover {{ border-color: {GOLD}; color: {GOLD}; }}
QLabel#hintpop {{ background: {PANEL2}; color: {BONE}; border: 1px solid {GOLD}; padding: 8px 12px; }}
QToolTip {{ background: {PANEL2}; color: {BONE}; border: 1px solid {LINE}; padding: 6px; }}
/* 弹出菜单（新建角色、导入模型）：不写的话 Windows 用白底，配上骨白字看不清 */
QMenu {{ background: {PANEL2}; color: {BONE}; border: 1px solid {LINE}; padding: 4px; }}
QMenu::item {{ padding: 7px 22px 7px 14px; background: transparent; color: {BONE}; }}
QMenu::item:selected {{ background: rgba(168,135,74,0.28); color: {BONE}; }}
QMenu::item:disabled {{ color: {DIM}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 4px 8px; }}
"""

# 一键配色：身体、翅膀、点缀、头发、灯光
PALETTES = {
    "萤火": dict(body=[1.00, 0.86, 0.62], wing=[0.55, 0.92, 1.00], accent=[0.85, 0.22, 0.28], hair=[0.10, 0.16, 0.26], light=[1.00, 0.84, 0.55]),
    "赤焰": dict(body=[1.00, 0.80, 0.70], wing=[1.00, 0.45, 0.25], accent=[0.75, 0.08, 0.10], hair=[0.18, 0.04, 0.04], light=[1.00, 0.50, 0.25]),
    "墨竹": dict(body=[0.92, 0.92, 0.86], wing=[0.55, 0.85, 0.60], accent=[0.12, 0.30, 0.20], hair=[0.04, 0.05, 0.05], light=[0.70, 1.00, 0.75]),
    "霜月": dict(body=[0.95, 0.96, 1.00], wing=[0.75, 0.82, 1.00], accent=[0.35, 0.42, 0.75], hair=[0.82, 0.86, 0.95], light=[0.70, 0.80, 1.00]),
    "金乌": dict(body=[1.00, 0.88, 0.60], wing=[1.00, 0.78, 0.30], accent=[0.55, 0.12, 0.10], hair=[0.30, 0.18, 0.06], light=[1.00, 0.78, 0.35]),
    "幽冥": dict(body=[0.80, 0.78, 0.92], wing=[0.62, 0.40, 0.95], accent=[0.30, 0.05, 0.35], hair=[0.06, 0.03, 0.10], light=[0.70, 0.45, 1.00]),
}



def qc(rgb) -> QColor:
    return QColor.fromRgbF(*(max(0.0, min(1.0, float(x))) for x in rgb[:3]))


def rgb_of(c: QColor) -> list[float]:
    return [round(c.redF(), 3), round(c.greenF(), 3), round(c.blueF(), 3)]


# ================================================================ 小部件
class Toggle(QAbstractButton):
    """拨动开关。"""

    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(46, 24)
        self._pos = 1.0 if checked else 0.0
        # 动画属性不能叫 pos：和 QWidget 自带的 pos（位置）撞名，PySide6 6.12 上一拨开关，整个开关会跳到这一行的左上角
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._go)

    def _go(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def get_pos(self): return self._pos

    def set_pos(self, v):
        self._pos = v
        self.update()

    knob = Property(float, get_pos, set_pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 4, self.width() - 2, self.height() - 8)
        on = QColor(RED)
        off = QColor(LINE)
        mix = QColor.fromRgbF(off.redF() + (on.redF() - off.redF()) * self._pos,
                              off.greenF() + (on.greenF() - off.greenF()) * self._pos,
                              off.blueF() + (on.blueF() - off.blueF()) * self._pos)
        p.setPen(Qt.NoPen)
        p.setBrush(mix)
        p.drawRoundedRect(r, 2, 2)
        x = 2 + (self.width() - 22) * self._pos
        p.setBrush(QColor(BONE))
        p.drawRect(QRectF(x, 2, 18, self.height() - 4))
        p.setBrush(QColor(RED) if self._pos > 0.5 else QColor(DIM))
        p.drawRect(QRectF(x + 8, 7, 2, self.height() - 14))


class Segmented(QWidget):
    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], value: str, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.group = QButtonGroup(self)
        self.btns = {}
        for key, label in options:
            b = QPushButton(label)
            b.setProperty("kind", "seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            self.group.addButton(b)
            lay.addWidget(b)
            self.btns[key] = b
        lay.addStretch(1)
        self.set_value(value)

    def set_value(self, key):
        if key in self.btns:
            self.btns[key].setChecked(True)

    def set_ready(self, key, ok: bool, why: str = ""):
        """没装好的那项点不了，后面写“没装”。"""
        b = self.btns[key]
        name = b.property("plain") or b.text()
        b.setProperty("plain", name)
        b.setText(name if ok else f"{name} · 没装")
        b.setEnabled(ok)
        b.setToolTip(tip(why) if why else "")

    def value(self):
        for k, b in self.btns.items():
            if b.isChecked():
                return k
        return None


class NoWheelSlider(QSlider):
    """滚轮不改值，交给外面的页面去滚（滚页面时鼠标划过滑块就把数值改了）。拖动和点按照常。"""
    def wheelEvent(self, e):
        e.ignore()


class NoWheelCombo(QComboBox):
    """下拉框同理：没展开时滚轮不换选项，只滚页面。"""
    def wheelEvent(self, e):
        e.ignore()


class LabeledSlider(QWidget):
    changed = Signal(float)

    def __init__(self, lo, hi, value, step=1.0, fmt="{:.0f}", parent=None):
        super().__init__(parent)
        self.lo, self.step, self.fmt = lo, step, fmt
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.s = NoWheelSlider(Qt.Horizontal)
        self.s.setRange(0, int(round((hi - lo) / step)))
        self.s.setCursor(Qt.PointingHandCursor)
        self.v = QLabel()
        self.v.setProperty("role", "value")
        self.v.setFixedWidth(54)
        self.v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(self.s, 1)
        lay.addWidget(self.v)
        self.s.valueChanged.connect(self._on)
        self.set_value(value)

    def _on(self, i):
        val = self.value()
        self.v.setText(self.fmt.format(val))
        self.changed.emit(val)

    def value(self):
        return self.lo + self.s.value() * self.step

    def set_value(self, val):
        self.s.setValue(int(round((float(val) - self.lo) / self.step)))
        self.v.setText(self.fmt.format(self.value()))


class Swatch(QAbstractButton):
    changed = Signal(list)

    def __init__(self, rgb, label, parent=None):
        super().__init__(parent)
        self.rgb = list(rgb)
        self.label = label
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(92, 86)
        self.clicked.connect(self._pick)

    def set_rgb(self, rgb):
        self.rgb = list(rgb)
        self.update()

    def _pick(self):
        c = QColorDialog.getColor(qc(self.rgb), self.window(), f"选择{self.label}颜色")
        if c.isValid():
            self.set_rgb(rgb_of(c))
            self.changed.emit(self.rgb)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hover = self.underMouse()
        box = QRectF(18, 4, 56, 48)
        # 墨点一样的色块：圆 + 一个小尖角
        path = QPainterPath()
        path.addEllipse(box)
        p.setPen(QPen(QColor(RED_HI if hover else LINE), 1.5))
        p.setBrush(qc(self.rgb))
        p.drawPath(path)
        p.setPen(QColor(BONE if hover else MUTED))
        p.setFont(body_font(9))
        p.drawText(QRectF(0, 58, self.width(), 22), Qt.AlignHCenter | Qt.AlignVCenter, self.label)

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


class KeyCapture(QPushButton):
    """点一下，然后按一个键。"""
    changed = Signal(str)

    NAMES = {Qt.Key_QuoteLeft: "`", Qt.Key_CapsLock: "caps_lock", Qt.Key_Tab: "tab", Qt.Key_Space: "space",
             Qt.Key_Alt: "alt_r", Qt.Key_Control: "ctrl_r", Qt.Key_Shift: "shift_r"}

    def __init__(self, value: str, parent=None):
        super().__init__(parent)
        self.value = value
        self.waiting = False
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(160)
        self.clicked.connect(self._arm)
        self._refresh()

    def _refresh(self):
        self.setText("请按一个键…" if self.waiting else (self.value or "未设置"))
        self.setStyleSheet(f"QPushButton {{ font-family: Consolas, monospace; font-size: 11pt; color: {GOLD if not self.waiting else RED_HI};"
                           f" border: 1px solid {RED if self.waiting else LINE}; background: {PANEL2}; }}")

    def _arm(self):
        self.waiting = True
        self._refresh()
        self.grabKeyboard()

    def keyPressEvent(self, e):
        if not self.waiting:
            return super().keyPressEvent(e)
        k = e.key()
        if k == Qt.Key_Escape:
            name = None
        elif k in self.NAMES:
            name = self.NAMES[k]
        elif Qt.Key_F1 <= k <= Qt.Key_F24:
            name = f"f{k - Qt.Key_F1 + 1}"
        elif e.text() and e.text().isprintable():
            name = e.text().lower()
        else:
            name = None
        self.releaseKeyboard()
        self.waiting = False
        if name:
            self.value = name
            self.changed.emit(name)
        self._refresh()


# ================================================================ 精灵预览
def app_version() -> str:
    """版本号只写在 mod 的 main.lua 里，这里读它。"""
    p = APP_DIR.parent / "game-mod" / "ue4ss" / "Mods" / "SpiritPal" / "Scripts" / "main.lua"
    try:
        m = re.search(r'VERSION = "([^"]+)"', p.read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        m = None
    return m.group(1) if m else "未知"


class FairyPreview(QWidget):
    """用当前颜色/大小/翅膀幅度画一只会扇翅膀的小精灵，跟游戏里的拼装外观一致。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 360)
        self.colors = copy.deepcopy(PALETTES["萤火"])
        self.scale = 1.0
        self.wing_amp = 1.0
        self.light = 900
        self.t0 = time.perf_counter()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.start(16)

    def set(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.update()

    def paintEvent(self, _):
        t = time.perf_counter() - self.t0
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        # 背景：墨色圆窗 + 朱砂细线
        cx, cy = w / 2, h / 2 - 6
        R = min(w, h) * 0.44
        bg = QRadialGradient(QPointF(cx, cy), R)
        bg.setColorAt(0, QColor(30, 28, 32))
        bg.setColorAt(1, QColor(12, 12, 14))
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawEllipse(QPointF(cx, cy), R, R)
        p.setPen(QPen(QColor(RED), 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(cx - R - 6, cy - R - 6, 2 * R + 12, 2 * R + 12), 200 * 16, 250 * 16)
        p.setPen(QPen(QColor(GOLD), 0.8))
        p.drawArc(QRectF(cx - R - 12, cy - R - 12, 2 * R + 24, 2 * R + 24), 30 * 16, 70 * 16)

        s = 2.6 * (0.55 + 0.45 * self.scale)
        bob = math.sin(t * 2 * math.pi * 0.55) * 6
        p.translate(cx, cy + bob)
        p.scale(s, s)

        # 灯光光晕
        lc = qc(self.colors["light"])
        glow_a = max(0.0, min(1.0, self.light / 1500)) * (0.75 + 0.25 * math.sin(t * math.pi))
        g = QRadialGradient(QPointF(0, 16), 60)
        c0 = QColor(lc)
        c0.setAlphaF(0.55 * glow_a)
        c1 = QColor(lc)
        c1.setAlphaF(0)
        g.setColorAt(0, c0)
        g.setColorAt(1, c1)
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(0, 16), 60, 60)

        # 翅膀（侧后方，半透明）
        flap = math.sin(t * 2 * math.pi * 4.2) * 34 * self.wing_amp
        wc = qc(self.colors["wing"])
        for side in (-1, 1):
            for upper in (True, False):
                p.save()
                p.translate(side * 7, -4 if upper else 6)
                ang = (-30 if upper else 20) * side + flap * side * (1 if upper else 0.75)
                p.rotate(ang)
                ww, wh = (30, 17) if upper else (20, 11)
                fill = QColor(wc)
                fill.setAlphaF(0.42)
                edge = QColor(wc).lighter(130)
                edge.setAlphaF(0.85)
                p.setPen(QPen(edge, 0.8))
                p.setBrush(fill)
                p.drawEllipse(QRectF(side * 2 if side > 0 else -ww - 2, -wh / 2, ww, wh))
                p.restore()

        body = qc(self.colors["body"])
        acc = qc(self.colors["accent"])
        hair = qc(self.colors["hair"])
        # 裙摆（圆锥）
        path = QPainterPath()
        path.moveTo(-3, 0)
        path.lineTo(3, 0)
        path.lineTo(10, 15)
        path.quadTo(0, 19, -10, 15)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(acc)
        p.drawPath(path)
        # 灯笼
        lamp = QRadialGradient(QPointF(0, 22), 5)
        lamp.setColorAt(0, QColor(255, 250, 225))
        lamp.setColorAt(1, lc)
        p.setBrush(lamp)
        p.drawEllipse(QPointF(0, 22), 4.2, 4.2)
        # 头
        head = QRadialGradient(QPointF(-3, -14), 14)
        head.setColorAt(0, body.lighter(115))
        head.setColorAt(1, body.darker(110))
        p.setBrush(head)
        p.drawEllipse(QPointF(0, -10), 10.5, 10.5)
        # 头发 + 发簪
        hp = QPainterPath()
        hp.moveTo(-11, -9)
        hp.cubicTo(-12, -24, 12, -24, 11, -9)
        hp.cubicTo(6, -15, -6, -15, -11, -9)
        p.setBrush(hair)
        p.drawPath(hp)
        p.setBrush(acc)
        p.drawEllipse(QPointF(7, -18), 2.2, 2.2)
        # 触角
        p.setPen(QPen(QColor(25, 22, 28), 0.9))
        p.drawLine(QPointF(-3, -19), QPointF(-6, -27))
        p.drawLine(QPointF(3, -19), QPointF(6, -27))
        p.setPen(Qt.NoPen)
        p.setBrush(wc.lighter(120))
        p.drawEllipse(QPointF(-6, -27.5), 1.4, 1.4)
        p.drawEllipse(QPointF(6, -27.5), 1.4, 1.4)
        # 眼睛（偶尔眨）
        blink = (t % 3.7) < 0.12
        p.setBrush(QColor(18, 16, 22))
        for ex in (-3.6, 3.6):
            if blink:
                p.drawRect(QRectF(ex - 1.4, -9.2, 2.8, 0.7))
            else:
                p.drawEllipse(QPointF(ex, -9), 1.3, 1.8)
        p.setBrush(QColor(255, 150, 150, 110))
        p.drawEllipse(QPointF(-6, -6), 1.8, 1.0)
        p.drawEllipse(QPointF(6, -6), 1.8, 1.0)


def np_pixmap(arr) -> QPixmap:
    from PySide6.QtGui import QImage
    import numpy as np

    arr = np.ascontiguousarray(arr)
    h, w, _ = arr.shape
    return QPixmap.fromImage(QImage(arr.data, w, h, 3 * w, QImage.Format_RGB888).copy())


class SkinTile(QAbstractButton):
    """形象选择格子：上面是 3D 预览，下面是名字。"""

    def __init__(self, sid: str, name: str, pix: QPixmap, parent=None):
        super().__init__(parent)
        self.sid, self.name, self.pix = sid, name, pix
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(112, 136)
        self.setToolTip(name)
        self.badge = ""     # 右上角小字，比如精细模型“没装”
        self.plus = False   # “导入”格子：画个大加号

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(RED if self.isChecked() else (MUTED if self.underMouse() else LINE)), 2 if self.isChecked() else 1))
        p.setBrush(QColor(26, 26, 31))
        if self.plus:
            p.setPen(QPen(QColor(MUTED if self.underMouse() else DIM), 1, Qt.DashLine))
        p.drawRect(r)
        if self.plus:
            p.setPen(QColor(MUTED))
            p.setFont(head_font(30))
            p.drawText(QRectF(6, 6, 100, 100), Qt.AlignCenter, "＋")
        elif self.pix and not self.pix.isNull():
            p.drawPixmap(QRectF(6, 6, 100, 100), self.pix, QRectF(self.pix.rect()))
        if self.badge:
            br = QRectF(r.right() - 42, r.top() + 6, 36, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(WINE))
            p.drawRect(br)
            p.setPen(QColor(BONE))
            f = p.font()
            f.setPixelSize(11)
            p.setFont(f)
            p.drawText(br, Qt.AlignCenter, self.badge)
        p.setPen(QColor(GOLD if self.isChecked() else "#d8d2c4"))
        f = p.font()
        f.setPixelSize(13)
        p.setFont(f)
        # 导入的模型名字可能是一长串文件名：放不下就截短加“…”，完整名字在悬停提示里
        p.drawText(QRectF(4, 108, 104, 24), Qt.AlignCenter, p.fontMetrics().elidedText(self.name, Qt.ElideMiddle, 104))

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


class CharacterTile(QAbstractButton):
    """“我的角色”卡片：形象缩略图 + 名字 + 一句性格。"""

    def __init__(self, key: str, name: str, sub: str, pix: QPixmap, parent=None):
        super().__init__(parent)
        self.key, self.name, self.sub, self.pix = key, name, sub, pix
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(176, 64)   # 一排小头像，把第一屏留给“她长这样”
        self.setToolTip(f"{name}：{sub}")

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on = self.isChecked()
        p.setPen(QPen(QColor(RED if on else LINE), 2 if on else 1, Qt.SolidLine if self.isCheckable() else Qt.DashLine))
        p.setBrush(QColor(168, 135, 74, 30) if on else QColor(26, 26, 31))
        p.drawRoundedRect(r, 6, 6)
        if self.pix and not self.pix.isNull():
            p.drawPixmap(QRectF(6, 6, 52, 52), self.pix, QRectF(self.pix.rect()))
        else:
            p.setPen(QColor(DIM))
            p.setFont(head_font(24))
            p.drawText(QRectF(6, 6, 52, 52), Qt.AlignCenter, "＋")
        p.setPen(QColor(GOLD if on else BONE))
        p.setFont(body_font(10, bold=on))
        p.drawText(QRectF(64, 8, 108, 24), Qt.AlignLeft | Qt.AlignVCenter, self.name)
        p.setPen(QColor(MUTED))
        p.setFont(body_font(8))
        sub = p.fontMetrics().elidedText(self.sub, Qt.ElideRight, 106)
        p.drawText(QRectF(64, 32, 108, 22), Qt.AlignLeft | Qt.AlignVCenter, sub)


# ================================================================ 布局小工具
class Card(QFrame):
    """带左上角朱砂折角的卡片。"""

    def __init__(self, title: str = "", en: str = "", parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(24, 20, 24, 22)
        self.lay.setSpacing(14)
        if title:
            row = QHBoxLayout()
            t = QLabel(title)
            t.setProperty("role", "h2")
            row.addWidget(t)
            if en:
                e = QLabel(en.upper())
                e.setProperty("role", "en")
                row.addWidget(e, 0, Qt.AlignBottom)
            row.addStretch(1)
            self.lay.addLayout(row)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(QColor(18, 18, 21, 235))
        p.drawRect(r)
        # 折角
        path = QPainterPath()
        path.moveTo(r.left(), r.top())
        path.lineTo(r.left() + 16, r.top())
        path.lineTo(r.left(), r.top() + 16)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(RED))
        p.drawPath(path)
        # 右下暗金短线
        p.setPen(QPen(QColor(GOLD), 1))
        p.drawLine(QPointF(r.right() - 28, r.bottom() - 6), QPointF(r.right() - 6, r.bottom() - 6))


def row(label: str, widget: QWidget, hint: str = "", inline: bool = False) -> QWidget:
    """一行设置：左边名字，右边控件。

    说明文字（hint）默认不铺在页面上：名字后面带个 ⓘ，鼠标移到名字上就显示（页面太乱、说明重复）。
    inline=True 时照旧显示在控件下面（只给带链接、要点的那种，比如“去申请 Key”）。
    """
    w = QWidget()
    lay = QGridLayout(w)
    lay.setContentsMargins(0, 2, 0, 2)
    lay.setHorizontalSpacing(18)
    lay.setVerticalSpacing(2)
    l = HintLabel(label, hint) if hint.strip() and not inline else QLabel(label)
    l.setProperty("role", "label")
    l.setFixedWidth(118)
    lay.addWidget(l, 0, 0, Qt.AlignLeft | Qt.AlignVCenter)
    if widget.sizePolicy().horizontalPolicy() == QSizePolicy.Fixed or isinstance(widget, (Toggle, KeyCapture)):
        lay.addWidget(widget, 0, 1, Qt.AlignLeft | Qt.AlignVCenter)
    else:
        lay.addWidget(widget, 0, 1)
    if hint and inline:
        h = QLabel(hint)
        h.setProperty("role", "hint")
        h.setWordWrap(True)
        lay.addWidget(h, 1, 1)
    lay.setColumnStretch(1, 1)
    return w


def tip(text: str) -> str:
    """悬停提示：包成富文本，Qt 才会自动折行（纯文本提示是一整长条）。"""
    import html
    return "<p>" + html.escape(text).replace("\n", "<br>") + "</p>"


class GetRow(QWidget):
    """一行“还没装”：左边写缺什么（下载时显示进度），右边是下载、选文件夹这类按钮。装好了整行藏起来。"""
    def __init__(self, *buttons):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.lb = QLabel("")
        self.lb.setWordWrap(True)
        self.lb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # 字再长也不把右边的按钮挤出去
        self.lb.setStyleSheet(f"color: {GOLD};")
        lay.addWidget(self.lb, 1)
        self.btns = []
        for label, fn in buttons:
            b = QPushButton(label)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, f=fn: f())
            lay.addWidget(b)
            self.btns.append(b)
        self.busy = False

    def show_problem(self, why: str):
        if not self.busy:
            self.lb.setText(why)
            self.setVisible(bool(why))

    def set_busy(self, on: bool):
        self.busy = on
        for b in self.btns:
            b.setEnabled(not on)


class HintLabel(QLabel):
    """带 ⓘ 的文字：鼠标移上去马上显示说明，点一下也显示。"""
    def __init__(self, text: str, hint: str):
        super().__init__(f"{text} <span style='color:{GOLD}'>ⓘ</span>")
        self.hint = tip(hint)
        self.setCursor(Qt.PointingHandCursor)

    def _pop(self):
        win = self.window()
        if hasattr(win, "show_hint"):
            win.show_hint(self, self.hint)

    def enterEvent(self, e):
        self._pop()
        super().enterEvent(e)

    def mousePressEvent(self, e):   # 不往上传，免得拖动窗口
        self._pop()

    def leaveEvent(self, e):
        win = self.window()
        if hasattr(win, "hide_hint"):
            win.hide_hint()
        super().leaveEvent(e)


class Page(QScrollArea):
    def __init__(self, title: str, en: str, desc: str):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(36, 26, 36, 30)
        self.lay.setSpacing(18)
        head = QHBoxLayout()
        t = QLabel(title)
        t.setProperty("role", "h1")
        head.addWidget(t)
        e = QLabel(en.upper())
        e.setProperty("role", "en")
        e.setStyleSheet(f"color: {RED}; letter-spacing: 6px; font-size: 9pt;")
        head.addWidget(e, 0, Qt.AlignBottom)
        head.addStretch(1)
        self.lay.addLayout(head)
        if desc:   # 页面说明不铺开（和导航、各行提示重复），停在标题上能看到
            t.setToolTip(tip(desc))
        self.setWidget(inner)

    def add(self, w):
        self.lay.addWidget(w)
        return w

    def finish(self):
        self.lay.addStretch(1)


# ================================================================ 侧边导航
class NavButton(QAbstractButton):
    def __init__(self, glyph: str, title: str, en: str, parent=None):
        super().__init__(parent)
        self.glyph, self.title, self.en = glyph, title, en
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(62)

    def sizeHint(self):
        return QSize(210, 62)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, hover = self.isChecked(), self.underMouse()
        if on:
            g = QLinearGradient(0, 0, self.width(), 0)
            g.setColorAt(0, QColor(168, 135, 74, 70))
            g.setColorAt(1, QColor(168, 135, 74, 0))
            p.fillRect(self.rect(), g)
            p.fillRect(QRectF(0, 10, 3, self.height() - 20), QColor(RED_HI))
        elif hover:
            p.fillRect(self.rect(), QColor(255, 255, 255, 8))
        # 圆形印章字
        cr = QRectF(22, 13, 36, 36)
        p.setPen(QPen(QColor(RED if on else DIM), 1.2))
        p.setBrush(QColor(RED) if on else Qt.NoBrush)
        p.drawEllipse(cr)
        p.setPen(QColor("white" if on else (BONE if hover else MUTED)))
        p.setFont(head_font(15))
        p.drawText(cr, Qt.AlignCenter, self.glyph)
        p.setPen(QColor(BONE if (on or hover) else MUTED))
        p.setFont(body_font(11, bold=on))
        p.drawText(QRectF(72, 12, 140, 22), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setPen(QColor(RED if on else DIM))
        f = body_font(7)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 2.5)
        p.setFont(f)
        p.drawText(QRectF(72, 33, 140, 16), Qt.AlignLeft | Qt.AlignVCenter, self.en.upper())

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


# ================================================================ 主窗口
class PowerPanel(QWidget):
    """左上角：她开没开、连上游戏没有，运行 / 停止 / 重启。"""
    changed = Signal(dict)

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 0, 24, 0)
        lay.setSpacing(6)
        self.head = QLabel("")
        lay.addWidget(self.head)
        self.note = QLabel("")
        self.note.setProperty("role", "hint")
        self.note.setWordWrap(True)
        self.note.setFixedHeight(36)   # 两行：状态换来换去时下面的按钮不跳
        self.note.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        lay.addWidget(self.note)
        self.btn = QPushButton("")
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.setFixedHeight(42)
        self.btn.clicked.connect(self._click)
        lay.addWidget(self.btn)
        small = QHBoxLayout()
        small.setSpacing(0)
        self.again = QPushButton("重启")
        self.again.clicked.connect(lambda: self.restart())
        self.logs = QPushButton("看日志")
        self.logs.clicked.connect(self._open_log)
        for b in (self.again, self.logs):
            b.setProperty("kind", "ghost")
            b.setCursor(Qt.PointingHandCursor)
            small.addWidget(b)
        lay.addLayout(small)
        self.doing = ""        # 正在做：run / restart / stop
        self.error = ""        # 上次没启动起来的原因
        self.proc = None
        self.old_pid = None
        self.last = {"state": "off", "text": "", "game": False}
        self._watching = False
        self.changed.connect(self._got)
        self._show()

    @property
    def running(self) -> bool:
        return self.last["state"] != "off"

    def watch(self):
        """开始盯着状态（在后台线程里问，不卡界面）。"""
        self._watching = True

        def loop():
            while self._watching:
                try:
                    self.changed.emit(control.status())
                except RuntimeError:   # 窗口已经没了
                    return
                except Exception:  # noqa: BLE001
                    log.exception("查状态出错")
                time.sleep(1)
        threading.Thread(target=loop, daemon=True, name="power-watch").start()

    def close_watch(self):
        self._watching = False

    def _got(self, s: dict):
        up = s["state"] != "off"
        if up and self.doing != "restart":
            self.error = ""
        if self.doing in ("run", "restart") and self.proc is not None:
            if up and s.get("pid") != self.old_pid:   # 新开的那个接上了
                self.doing = ""
            elif not up and self.proc.poll() is not None:
                self.doing, self.error = "", control.why_failed() or "没说原因，点“看日志”"
        self.last = s
        self._show()

    def _show(self):
        s, st, bad = self.last, self.last["state"], "#d0776f"
        if self.doing in ("run", "restart"):
            head, note, col = ("正在启动…" if self.doing == "run" else "正在重启…"), "", GOLD
        elif self.doing == "stop":
            head, note, col = "正在停止…", "", GOLD
        elif st == "off" and self.error:
            head, note, col = "没启动起来", self.error, bad
        elif st == "off":
            head, note, col = "没有运行", "点“运行”叫她出来", MUTED
        elif st == "starting":
            head, note, col = "正在启动…", s.get("text") or "约半分钟，第一次更久", GOLD
        elif st == "failed":
            head, note, col = "启动出错", "点“看日志”看原因", bad
        else:
            head, col = "运行中", "#7fb58a"
            note = "已连上游戏" if s.get("game") else "准备好了，打开游戏读档，她就会出现"
        self.head.setText(f"● {head}")
        self.head.setStyleSheet(f"color: {col}; font-size: 11pt; font-weight: bold;")
        self.note.setText(self.note.fontMetrics().elidedText(note, Qt.ElideRight, 350))
        self.note.setToolTip(tip(note) if len(note) > 30 else "")
        on = st != "off" or self.doing in ("run", "restart")
        self.btn.setText("■ 停止" if on else "▶ 运行")
        kind = "stop" if on else "primary"
        if self.btn.property("kind") != kind:
            self.btn.setProperty("kind", kind)
            self.btn.style().unpolish(self.btn)
            self.btn.style().polish(self.btn)
        self.btn.setEnabled(not self.doing)
        self.again.setEnabled(st != "off" and not self.doing)

    def _click(self):
        if self.running:
            self.stop()
        else:
            self.run()

    def run(self):
        if not self.running:
            self._start("run")

    def restart(self):
        self._start("restart" if self.running else "run")

    def _start(self, how: str):
        if self.doing:
            return
        self.doing, self.error, self.proc, self.old_pid = how, "", None, self.last.get("pid")
        self._show()

        def work():
            try:
                if how == "restart":
                    control.stop()
                self.proc = control.run(restart=how == "restart")
            except Exception as e:  # noqa: BLE001
                log.exception("启动陪伴程序失败")
                self.error, self.doing = str(e), ""
        threading.Thread(target=work, daemon=True).start()

    def stop(self):
        if self.doing:
            return
        self.doing, self.error = "stop", ""
        self._show()

        def work():
            try:
                if not control.stop():
                    log.error("陪伴程序没停下来")
            finally:
                self.doing = ""
        threading.Thread(target=work, daemon=True).start()

    def _open_log(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        p = control.RUN_LOG if self.error and control.RUN_LOG.exists() else APP_DIR / "spiritpal.log"
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p if p.exists() else APP_DIR)))


class SettingsWindow(QWidget):
    import_finished = Signal()

    def __init__(self, on_restart=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_AlwaysShowToolTips)
        self.hint_pop = None
        self.setWindowTitle("零伴 ZeroPal")
        self.setWindowIcon(QIcon(str(APP_DIR / "zeropal.ico")))
        self._fit_to_screen()
        self.on_restart = on_restart
        self._drag = None
        self.store = SettingsStore()
        self.pkey = self.store.persona_key()
        self.pdata, self.plocal = self.store.load_persona_data(self.pkey)
        self.game = self.store.load_game()
        self.restart_needed = False
        self._game_timer = QTimer(self)
        self._game_timer.setSingleShot(True)
        self._game_timer.timeout.connect(self._write_game)
        self._build()
        self._load_into_ui()

    def _restart_her(self) -> bool:
        """改了要重启才生效的设置：她开着就重启，返回 True；没开就不用管。"""
        again = self.on_restart or (self.power.restart if self.power.running else None)
        if again:
            QTimer.singleShot(300, again)
        return bool(again)

    def _fit_to_screen(self):
        # 电视这类大屏常开 300% 缩放（4K 只剩 1280×720 可用），固定 1180×780 会被裁掉底部；
        # 内容页本身能滚动，所以窗口按可用区域收小，不按固定尺寸
        want_w, want_h, min_w, min_h = 1180, 780, 1000, 660
        scr = self.screen() or QGuiApplication.primaryScreen()
        if scr is None:
            self.resize(want_w, want_h)
            self.setMinimumSize(min_w, min_h)
            return
        avail = scr.availableGeometry()
        w = min(want_w, avail.width())
        h = min(want_h, avail.height())
        self.setMinimumSize(min(min_w, w), min(min_h, h))
        self.resize(w, h)
        self.move(avail.x() + (avail.width() - w) // 2, avail.y() + (avail.height() - h) // 2)

    # ---------------------------------------------------------- 外框
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(INK))
        p.drawRect(r)
        # 左侧导航底色
        p.setBrush(QColor(PANEL))
        p.drawRect(QRectF(r.left(), r.top(), 236, r.height()))
        # 大号水印“影”
        p.setPen(QColor(255, 255, 255, 13))
        p.setFont(head_font(300))
        p.drawText(QRectF(r.right() - 520, r.bottom() - 470, 520, 480), Qt.AlignCenter, "影")
        # 顶部朱砂笔触
        brush = QPainterPath()
        brush.moveTo(r.left() + 236, r.top() + 2)
        brush.cubicTo(r.left() + 420, r.top() - 2, r.left() + 640, r.top() + 6, r.left() + 760, r.top() + 2)
        brush.lineTo(r.left() + 236, r.top() + 2)
        p.setPen(QPen(QColor(RED), 3))
        p.drawPath(brush)
        # 外框
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 70:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None

    def show_hint(self, w, text: str):
        """在控件下面显示一小块说明（窗口里的一层，不另开窗口）；下面放不下就放上面。"""
        if self.hint_pop is None:
            p = self.hint_pop = QLabel(self)
            p.setObjectName("hintpop")
            p.setWordWrap(True)
            p.setTextFormat(Qt.RichText)
            p.setAttribute(Qt.WA_TransparentForMouseEvents)
        p = self.hint_pop
        p.setText(text)
        p.setFixedWidth(min(380, self.width() - 40))
        p.setMinimumHeight(0)
        p.setMaximumHeight(16777215)
        p.ensurePolished()
        p.setFixedHeight(p.heightForWidth(p.width()) + 4)
        at = w.mapTo(self, w.rect().bottomLeft())
        y = at.y() + 6
        if y + p.height() > self.height() - 16:
            y = w.mapTo(self, w.rect().topLeft()).y() - p.height() - 6
        p.move(max(16, min(at.x(), self.width() - p.width() - 16)), max(16, y))
        p.show()
        p.raise_()

    def hide_hint(self):
        if self.hint_pop is not None:
            self.hint_pop.hide()

    def _build(self):
        import tempfile
        arrow = Path(tempfile.gettempdir()) / "spiritpal_arrow.svg"
        arrow.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="6"><path d="M0 0 L10 0 L5 6 Z" fill="{MUTED}"/></svg>', encoding="utf-8")
        self.setStyleSheet(QSS.replace("__ARROW__", arrow.as_posix()))
        outer = QHBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(0)

        # 左侧
        side = QWidget()
        side.setFixedWidth(236)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 26, 0, 18)
        sl.setSpacing(2)
        brand = QHBoxLayout()
        brand.setContentsMargins(24, 0, 0, 0)
        seal = QLabel("零")
        seal.setFixedSize(44, 44)
        seal.setAlignment(Qt.AlignCenter)
        seal.setProperty("role", "seal")
        brand.addWidget(seal)
        bt = QVBoxLayout()
        bt.setSpacing(0)
        n = QLabel("零 伴")
        n.setProperty("role", "brand")
        bt.addWidget(n)
        sub = QLabel("ZEROPAL")
        sub.setProperty("role", "en")
        bt.addWidget(sub)
        brand.addLayout(bt)
        brand.addStretch(1)
        sl.addLayout(brand)
        sl.addSpacing(16)
        self.power = PowerPanel()
        sl.addWidget(self.power)
        sl.addSpacing(12)

        self.stack = QStackedWidget()
        self.nav = QButtonGroup(self)
        pages = [
            ("魂", "角色", "形象 · 性格 · 声音", self._page_persona),
            ("智", "灵智", "Mind", self._page_mind),
            ("战", "战斗与跟随", "Combat", self._page_combat),
            ("键", "按键", "Keys", self._page_keys),
            ("卷", "关于", "About", self._page_about),
        ]
        for i, (g, t, en, fn) in enumerate(pages):
            b = NavButton(g, t, en)
            self.nav.addButton(b, i)
            sl.addWidget(b)
            self.stack.addWidget(fn())
        self.nav.idClicked.connect(self.stack.setCurrentIndex)
        self.nav.button(0).setChecked(True)
        sl.addStretch(1)
        outer.addWidget(side)

        # 右侧
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(0, 10, 12, 0)
        top.addStretch(1)
        for txt, fn in (("—", self.showMinimized), ("✕", self.close)):
            b = QPushButton(txt)
            b.setProperty("kind", "ghost")
            b.setFixedSize(40, 30)
            b.clicked.connect(fn)
            top.addWidget(b)
        right.addLayout(top)
        right.addWidget(self.stack, 1)

        bar = QFrame()
        bar.setStyleSheet(f"QFrame {{ border-top: 1px solid {LINE}; background: rgba(18,18,21,0.9); }}"
                          f" QLabel {{ border: none; background: transparent; }}")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(36, 14, 24, 14)
        self.status = QLabel("")
        self.status.setProperty("role", "hint")
        self.status.setWordWrap(True)   # 长一点的提示换行，别被右边的按钮切掉
        bl.addWidget(self.status, 1)
        reset = QPushButton("恢复默认")
        reset.setProperty("kind", "danger")
        reset.clicked.connect(self._reset)
        bl.addWidget(reset)
        self.save_btn = QPushButton("保存")
        self.save_btn.setProperty("kind", "primary")
        self.save_btn.setCursor(Qt.PointingHandCursor)
        self.save_btn.clicked.connect(self._save)
        bl.addWidget(self.save_btn)
        right.addWidget(bar)
        rw = QWidget()
        rw.setLayout(right)
        outer.addWidget(rw, 1)
        self._set_status("长相、大小拖动后游戏里马上变；其他改完点保存，下一句话就生效")

    def _clear_chat(self):
        from .chat_reset import clear_files
        # 每行都短一点、自己断好行：实机 Windows 上一整行太长，右边被截掉了
        if not self._confirm_clear("清空聊天记录", "确定清空吗？清了找不回来。\n\n"
                                   "会忘掉：聊过的话、让她记住的事、上次玩到哪\n"
                                   "不会清：死亡次数、Boss 档案、称号、攻略偏好"):
            return
        try:
            clear_files(APP_DIR)
        except OSError as e:
            self._set_status(f"清空失败：{e}", warn=True)
            return
        self._set_status("聊天记录清空了")

    def _clear_records(self):
        from .chat_reset import clear_record_files
        if not self._confirm_clear("清空游戏记录", "确定清空吗？清了找不回来。\n\n"
                                   "会归零：死亡次数、Boss 档案、江湖称号\n"
                                   "不会清：聊天记录、学会的名字、攻略偏好"):
            return
        try:
            clear_record_files(APP_DIR)
        except OSError as e:
            self._set_status(f"清空失败：{e}", warn=True)
            return
        self._set_status("游戏记录清空了：死亡次数、Boss 档案、称号都从零开始")

    def _confirm_clear(self, title: str, text: str, yes_text: str = "清空") -> bool:
        """清空、删除前的深色确认框。点确认按钮返回 True。"""
        from PySide6.QtWidgets import QMessageBox

        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setText(text)
        yes = box.addButton(yes_text, QMessageBox.YesRole)
        no = box.addButton("取消", QMessageBox.NoRole)
        box.setDefaultButton(no)
        # 跟设置页一样的深色（系统白底弹窗配浅色字看不清）
        box.setStyleSheet(
            f"QMessageBox {{ background: {PANEL}; }}"
            f"QLabel {{ color: {BONE}; background: transparent; font-size: 10.5pt; padding: 6px 12px 6px 4px; }}"
            f"QPushButton {{ color: {BONE}; background: transparent; border: 1px solid {LINE}; padding: 7px 22px; min-width: 64px; }}"
            f"QPushButton:hover {{ border-color: {MUTED}; }}"
            f"QPushButton:default {{ border-color: {GOLD}; }}")
        yes.setStyleSheet(f"color: {BONE}; background: {WINE}; border: 1px solid {WINE}; padding: 7px 22px;")
        box.exec()
        return box.clickedButton() is yes

    def _set_status(self, text, warn=False):
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {RED_HI if warn else MUTED};")

    def _dirty(self):
        self.restart_needed = True
        self._set_status("● 有改动没保存：名字、性格、声音点“保存”后她下一句话就用上", warn=True)

    # ---------------------------------------------------------- 角色（长相 + 名字 + 开场白 + 性格 + 声音）
    def _page_persona(self):
        pg = Page("角色", "Character", "长相、名字、性格、声音都在这一页；点上面的头像整体换一个角色。")
        self.first_run = False   # 第一次打开：底栏保存按钮旁提示一句（不占第一屏）

        self.persona_row = QHBoxLayout()
        self.persona_row.setSpacing(8)
        self.persona_row.setContentsMargins(0, 0, 0, 0)
        rw = QWidget()
        rw.setLayout(self.persona_row)
        sa = QScrollArea()
        sa.setWidget(rw)
        sa.setWidgetResizable(True)
        sa.setFixedHeight(78)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        pg.add(sa)

        # ---- 左：她长这样（固定预览）  右：① 名字与称呼 ② 开场白
        hero = QHBoxLayout()
        hero.setSpacing(18)
        pc = Card("她长这样", "preview")
        pc.setFixedWidth(372)
        # 名字和“听她打招呼”放一行；预览定高。默认窗口大小下，形象、气泡、按钮都在第一屏（PC 实机截图反馈）
        th = QHBoxLayout()
        self.tag_lbl = QLabel("")
        self.tag_lbl.setStyleSheet(f"color: {GOLD}; font-size: 13pt; letter-spacing: 3px;")
        th.addWidget(self.tag_lbl)
        th.addStretch(1)
        self.btn_hello = QPushButton("▶ 听她打招呼")
        self.btn_hello.setCursor(Qt.PointingHandCursor)
        self.btn_hello.clicked.connect(lambda: self._try_voice(self.bubble_lbl.text()))
        th.addWidget(self.btn_hello)
        pc.lay.addLayout(th)
        self.preview = FairyPreview()
        self.preview.setMinimumSize(200, 200)
        self.skin_preview = QLabel()
        self.skin_preview.setAlignment(Qt.AlignCenter)
        self.skin_preview.setMinimumSize(200, 200)
        self.preview_stack = QStackedWidget()
        self.preview_stack.addWidget(self.preview)
        self.preview_stack.addWidget(self.skin_preview)
        self.preview_stack.setFixedHeight(218)
        pc.lay.addWidget(self.preview_stack)
        self.bubble_lbl = QLabel("")
        self.bubble_lbl.setWordWrap(True)
        self.bubble_lbl.setAlignment(Qt.AlignCenter)
        self.bubble_lbl.setMinimumHeight(56)
        self.bubble_lbl.setStyleSheet(f"background: rgba(235,228,210,0.08); border: 1px solid {LINE}; border-radius: 12px;"
                                      f" padding: 10px 14px; color: {BONE}; font-size: 11pt;")
        pc.lay.addWidget(self.bubble_lbl)
        pc.lay.addStretch(1)
        hero.addWidget(pc, 0)

        right = QVBoxLayout()
        right.setSpacing(18)
        c2 = Card("① 名字与称呼", "identity")
        self.f_name = QLineEdit()
        self.f_name.setMaxLength(12)
        self.f_name.textEdited.connect(lambda _: (self._dirty(), self._queue_game(), self._refresh_live()))
        c2.lay.addWidget(row("她叫", self.f_name, "聊天、战报和右下角头像上用这个名字"))
        self.f_call = NoWheelCombo()
        self.f_call.setEditable(True)
        self.f_call.addItems(CALL_PRESETS)
        self.f_call.currentTextChanged.connect(lambda _: (self._dirty_if_user(), self._refresh_live()))
        c2.lay.addWidget(row("她叫你", self.f_call, "可以直接打字，比如“阿杰”“老大”"))
        self.f_me = NoWheelCombo()
        self.f_me.setEditable(True)
        self.f_me.addItems(SELF_PRESETS)
        self.f_me.currentTextChanged.connect(lambda _: (self._dirty_if_user(), self._refresh_live()))
        c2.lay.addWidget(row("她自称", self.f_me))
        av = QHBoxLayout()
        av.setContentsMargins(0, 0, 0, 0)
        self.f_avatar = QLineEdit()
        self.f_avatar.setReadOnly(True)
        av.addWidget(self.f_avatar, 1)
        pick = QPushButton("换图…")
        pick.setCursor(Qt.PointingHandCursor)
        pick.clicked.connect(self._pick_avatar)
        av.addWidget(pick)
        avw = QWidget()
        avw.setLayout(av)
        c2.lay.addWidget(row("桌面头像", avw, "屏幕右下角那张会眨眼的图。支持 SVG / PNG（透明背景最好）。只用你有权使用的图片"))
        right.addWidget(c2)

        c3 = Card("② 开场白", "greeting")
        self.seg_greet = Segmented(list(GREETING_MODES), "ai")
        self.seg_greet.changed.connect(lambda _: (self._dirty_if_user(), self._refresh_live()))
        c3.lay.addWidget(row("进游戏时", self.seg_greet, "现编：结合你累计死了几次、Boss 档案说一句新的，下面这句当参考；大模型没开时就念下面这句"))
        self.f_greet = QLineEdit()
        self.f_greet.setMaxLength(60)
        self.f_greet.textEdited.connect(lambda _: (self._dirty(), self._refresh_live()))
        c3.lay.addWidget(row("这句", self.f_greet, "{call} 会换成她对你的称呼，{name} 换成她的名字"))
        right.addWidget(c3)
        right.addStretch(1)
        rw2 = QWidget()
        rw2.setLayout(right)
        hero.addWidget(rw2, 1)
        hw = QWidget()
        hw.setLayout(hero)
        pg.add(hw)

        # ---- ③ 形象：精细模型 / 简单模型分两栏（两种模型和各自的设置别混在一起）
        kc = Card("③ 形象", "look")
        self.look_card = kc
        self.persona_page = pg
        n_simple = len(skinlib.list_skins(self._mod_dir()))
        tabs = QHBoxLayout()
        self.seg_kind = Segmented([("fine", f"精细模型 · {len(buddylib.FINE_BUDDIES)}"), ("simple", f"简单模型 · {n_simple}")], "fine")
        self.seg_kind.changed.connect(self._show_kind)
        tabs.addWidget(self.seg_kind)
        q = HintLabel("两种模型有什么不同", ("精细模型：真骨骼的 3D 角色，会眨眼、说话张嘴、飞起来裙摆头发会飘。要把模型包放进游戏的 ~mods 文件夹。\n"
                         "简单模型：小球小方块拼的小精灵，或者你自己导入的 3D 模型。不用装别的，选了就能用。"))
        tabs.addWidget(q)
        tabs.addStretch(1)
        self.lbl_kind_now = QLabel("")
        self.lbl_kind_now.setProperty("role", "hint")
        tabs.addWidget(self.lbl_kind_now)
        kc.lay.addLayout(tabs)
        self.look_stack = QStackedWidget()
        kc.lay.addWidget(self.look_stack)

        # 精细模型：成品缩略图 + 身高、亮度（对比度、饱和度收在“更多调色”里）
        fine = QWidget()
        fl = QVBoxLayout(fine)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(12)
        self.buddy_row = QHBoxLayout()
        self.buddy_row.setSpacing(10)
        self.buddy_tiles = {}
        fl.addLayout(self.buddy_row)
        self.s_buddy_height = LabeledSlider(30, 120, 37, 1, "{:.0f} 厘米")
        self.s_buddy_height.changed.connect(self._buddy_height_changed)
        self.s_buddy_height.s.sliderReleased.connect(self._buddy_height_commit)
        # 身高 ≈ 43 厘米 × 大小(Scale) × BuddyScale，这里按厘米显示、改的是 BuddyScale。改它游戏里要重建模型，所以松手才发
        fl.addWidget(row("身高", self.s_buddy_height, "最高 1.2 米。变大后会自动离远一点、放低一点，跑步时让到侧后方。松手后游戏里约 2 秒生效"))
        self.s_buddy_bright = LabeledSlider(0.4, 1.2, 1.0, 0.05, "{:.2f}")
        self.s_buddy_bright.changed.connect(lambda v: self._game_set("BuddyBrightness", round(v, 2)))
        fl.addWidget(row("亮度", self.s_buddy_bright, "1.00 = 默认。觉得太亮就往左拉，游戏里马上生效"))
        self.btn_more_color = QPushButton("▸ 更多调色")
        self.btn_more_color.setProperty("kind", "ghost")
        self.btn_more_color.setCursor(Qt.PointingHandCursor)
        self.btn_more_color.setStyleSheet("text-align: left; padding: 2px 0;")
        self.btn_more_color.clicked.connect(self._toggle_more_color)
        fl.addWidget(self.btn_more_color)
        self.more_color = QWidget()
        ml = QVBoxLayout(self.more_color)
        ml.setContentsMargins(0, 0, 0, 0)
        self.s_buddy_contrast = LabeledSlider(0.7, 1.5, 1.0, 0.05, "{:.2f}")
        self.s_buddy_contrast.changed.connect(lambda v: self._game_set("BuddyContrast", round(v, 2)))
        ml.addWidget(row("对比度", self.s_buddy_contrast, "往右更浓、明暗更分明（中间调会略暗一点）"))
        self.s_buddy_sat = LabeledSlider(0.5, 1.0, 0.7, 0.1, "{:.1f}")
        self.s_buddy_sat.changed.connect(lambda v: self._game_set("BuddySaturation", round(v, 2)))
        ml.addWidget(row("饱和度", self.s_buddy_sat, "0.7 = 默认的淡莫兰迪色；往右更鲜艳，往左更灰。按档切换"))
        self.more_color.setVisible(False)
        fl.addWidget(self.more_color)
        self.look_stack.addWidget(fine)

        # 简单模型：形象格子（最后一格是“导入”）+ 大小、灯光两个设置
        simple = QWidget()
        sl_ = QVBoxLayout(simple)
        sl_.setContentsMargins(0, 0, 0, 0)
        sl_.setSpacing(12)
        self.skin_row = QHBoxLayout()
        self.skin_row.setSpacing(10)
        self.skin_group = QButtonGroup(self)
        self.skin_group.setExclusive(True)
        self.skin_tiles = {}
        sw_ = QWidget()
        sw_.setLayout(self.skin_row)
        sa2 = QScrollArea()
        sa2.setWidget(sw_)
        sa2.setWidgetResizable(True)
        sa2.setFixedHeight(156)
        sa2.setFrameShape(QFrame.NoFrame)
        sa2.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sl_.addWidget(sa2)
        self.s_scale = LabeledSlider(0.5, 2.0, 1.0, 0.05, "{:.2f}×")
        self.s_scale.changed.connect(lambda v: (self.preview.set(scale=v), self._game_set("Scale", round(v, 2)), self._buddy_height_show()))
        sl_.addWidget(row("大小", self.s_scale, "1.00 = 默认，大约巴掌大"))
        self.s_light = LabeledSlider(0, 3000, 900, 50)
        self.s_light.changed.connect(lambda v: (self.preview.set(light=v), self._game_set("LightIntensity", int(v))))
        sl_.addWidget(row("灯光亮度", self.s_light, "身上那盏小灯。0 = 不发光，打 Boss 嫌晃眼就调暗"))
        self.look_stack.addWidget(simple)
        pg.add(kc)

        # ---- ④ 性格
        c4 = Card("④ 性格", "personality")
        tr = QHBoxLayout()
        tr.setSpacing(8)
        self.trait_btns = {}
        for t in TRAITS:
            b = QPushButton(t)
            b.setProperty("kind", "seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(TRAITS[t].format(call="你", me="她"))
            b.clicked.connect(self._traits_changed)
            tr.addWidget(b)
            self.trait_btns[t] = b
        tr.addStretch(1)
        tw = QWidget()
        tw.setLayout(tr)
        c4.lay.addWidget(row("点几个标签", tw, "可以多选，两三个最像样。鼠标停在标签上能看到具体是什么样"))
        self.f_catch = QLineEdit()
        self.f_catch.setMaxLength(30)
        self.f_catch.setPlaceholderText("比如：听好了，我只说一遍")
        self.f_catch.textEdited.connect(lambda _: self._traits_changed())
        c4.lay.addWidget(row("口头禅", self.f_catch, "她偶尔会说，不会每句都带"))
        self.custom_note = QPushButton("")
        self.custom_note.setProperty("kind", "ghost")
        self.custom_note.setCursor(Qt.PointingHandCursor)
        self.custom_note.setStyleSheet(f"color: {GOLD}; text-align: left; padding: 2px 0;")
        self.custom_note.clicked.connect(self._back_to_traits)
        c4.lay.addWidget(self.custom_note)
        self.btn_adv = QPushButton("▸ 高级：直接编辑完整人设")
        self.btn_adv.setProperty("kind", "ghost")
        self.btn_adv.setCursor(Qt.PointingHandCursor)
        self.btn_adv.setStyleSheet("text-align: left; padding: 2px 0;")
        self.btn_adv.clicked.connect(self._toggle_adv)
        c4.lay.addWidget(self.btn_adv)
        self.adv_box = QWidget()
        al = QVBoxLayout(self.adv_box)
        al.setContentsMargins(0, 0, 0, 0)
        self.f_prompt = QPlainTextEdit()
        self.f_prompt.setMinimumHeight(240)
        self.f_prompt.textChanged.connect(self._prompt_edited)
        self.f_prompt.setToolTip(tip("这段话直接告诉 AI 她是谁。手改以后，上面的标签就不再自动改写它。"
                                     "写具体的小习惯比写形容词管用，比如“随身带一本黑历史小本本，专记你的死亡次数”。"))
        al.addWidget(self.f_prompt)
        self.adv_box.setVisible(False)
        c4.lay.addWidget(self.adv_box)
        pg.add(c4)

        # ---- ⑤ 声音
        pg.add(self._voice_card())

        pg.finish()
        return pg

    def _dirty_if_user(self):
        if not getattr(self, "_loading", False):
            self._dirty()

    # ---- 角色卡的实时联动
    def _names(self):
        return (self.f_name.text().strip() or "小精灵", self.f_call.currentText().strip() or "大侠",
                self.f_me.currentText().strip() or "我")

    def _refresh_live(self):
        name, call, me = self._names()
        self.tag_lbl.setText(name)
        text = self.f_greet.text().strip() or default_greeting(name, call, me)
        self.bubble_lbl.setText(fill(text, name, call, me, total_deaths=0))
        if not getattr(self, "_custom_prompt", False) and not getattr(self, "_loading", False):
            self._regen_prompt()

    def _checked_traits(self):
        return [t for t, b in self.trait_btns.items() if b.isChecked()]

    def _regen_prompt(self):
        name, call, me = self._names()
        self._setting_prompt = True
        self.f_prompt.setPlainText(compose_prompt(name, call, me, self._checked_traits(), self.f_catch.text()))
        self._setting_prompt = False

    def _traits_changed(self):
        if getattr(self, "_loading", False):
            return
        self._dirty()
        if getattr(self, "_custom_prompt", False):
            # 手写人设时点标签：问一句太打断，改成直接切回“按标签生成”，旧文字留在撤销里
            self._custom_prompt = False
            self._update_custom_note()
        self._regen_prompt()

    def _prompt_edited(self):
        if getattr(self, "_loading", False) or getattr(self, "_setting_prompt", False):
            return
        self._dirty()
        if not self._custom_prompt:
            self._custom_prompt = True
            self._update_custom_note()

    def _update_custom_note(self):
        on = bool(getattr(self, "_custom_prompt", False))
        self.custom_note.setVisible(on)
        self.custom_note.setText("✎ 现在用的是手写的完整人设，标签只作参考。点这里改回“按标签生成”（手写的会被替换）" if on else "")
        for b in self.trait_btns.values():
            b.setStyleSheet("color: #5d584e;" if on else "")

    def _back_to_traits(self):
        self._custom_prompt = False
        self._update_custom_note()
        self._regen_prompt()
        self._dirty()

    def _toggle_adv(self):
        on = not self.adv_box.isVisible()
        self.adv_box.setVisible(on)
        self.btn_adv.setText(("▾ " if on else "▸ ") + "高级：直接编辑完整人设")

    def _rebuild_persona_chips(self):
        while self.persona_row.count():
            it = self.persona_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for key, name in self.store.list_personas():
            pd, pl = self.store.load_persona_data(key)
            sid = ((pd.get("look") or {}).get("skin") or "ayin")
            buddy = buddylib.find((pd.get("look") or {}).get("buddy") or "")
            if buddy and buddy.thumb.exists():     # 用精细模型的角色，小图也用精细模型的
                pix = QPixmap(str(buddy.thumb)).scaled(100, 100, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            else:
                pix = self._skin_pix(sid, 100)
            traits = "、".join((pd.get("traits") or [])[:3]) or "自定义性格"
            b = CharacterTile(key, name, traits, pix)
            b.setChecked(key == self.pkey)
            b.clicked.connect(lambda _=False, k=key: self._switch_persona(k))
            if self.store.can_delete_persona(key):     # 自建角色：右键可以删
                b.setContextMenuPolicy(Qt.CustomContextMenu)
                b.customContextMenuRequested.connect(lambda pos, k=key, t=b: self._persona_tile_menu(k, t, pos))
            self.persona_row.addWidget(b)
        add = CharacterTile("+", "＋ 新建角色", "从一个起点开始", QPixmap())
        add.setCheckable(False)
        add.clicked.connect(self._new_persona_menu)
        self.persona_row.addWidget(add)
        # 新建的角色删不掉。选中自建角色时，新建旁边出一个“删除这个角色”
        if self.store.can_delete_persona(self.pkey):
            rm = QPushButton("删除这个角色")
            rm.setProperty("kind", "danger")
            rm.setCursor(Qt.PointingHandCursor)
            rm.setToolTip("删掉现在选中的自建角色（自带的奥瑞莉、奶蛙、猫主子删不了）")
            rm.clicked.connect(lambda: self._delete_persona(self.pkey))
            self.persona_row.addWidget(rm, 0, Qt.AlignVCenter)
        self.persona_row.addStretch(1)

    def _skin_pix(self, sid, size):
        cache = self.__dict__.setdefault("_pix_cache", {})
        if (sid, size) not in cache:
            try:
                sk = skinlib.load(sid, self._mod_dir())
                cache[(sid, size)] = np_pixmap(skinlib.render(sk, size, 30, bg=(26 / 255, 26 / 255, 31 / 255))) if sk else QPixmap()
            except Exception:  # noqa: BLE001
                cache[(sid, size)] = QPixmap()
        return cache[(sid, size)]

    def _persona_tile_menu(self, key, tile, pos):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        m.addAction("删除这个角色").triggered.connect(lambda: self._delete_persona(key))
        m.exec(tile.mapToGlobal(pos))

    def _delete_persona(self, key):
        if not self.store.can_delete_persona(key):
            return
        name = dict(self.store.list_personas()).get(key, key)
        if not self._confirm_clear("删除角色", f"确定删除“{name}”吗？\n\n"
                                   "她的名字、性格、声音设置和聊天记录会一起删掉。\n"
                                   "真删错了，可以到陪伴程序文件夹的\n"
                                   "deleted_personas 里把她挪回 personas。", yes_text="删除"):
            return
        self._collect_persona()       # 别的角色上没保存的改动留着
        if key == self.pkey:
            # 先切到默认角色（默认角色不在了就切到列表第一个）再删，别让切换时把正在删的角色又存回去
            to = self.store.fallback_persona(key)
            self.pkey = to
            self.store.set("persona.name", to)
            self.pdata, self.plocal = self.store.load_persona_data(to)
            sid = (self.pdata.get("look") or {}).get("skin")
            if sid:
                self.game["Skin"] = sid
        try:
            self.store.delete_persona(key)
        except (OSError, ValueError) as e:
            self._set_status(f"删除失败：{e}", warn=True)
            self._rebuild_persona_chips()
            return
        self._load_into_ui()
        self._dirty()
        self._queue_game()
        now = dict(self.store.list_personas()).get(self.pkey, self.pkey)
        self._set_status(f"“{name}”删掉了，现在是“{now}”；点“保存”确认", warn=True)

    def _new_persona_menu(self):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        m.addAction("复制当前角色").triggered.connect(lambda: self._new_persona(None))
        m.addSeparator()
        for k in STARTERS:
            m.addAction(f"从“{k}”开始").triggered.connect(lambda _=False, s=k: self._new_persona(s))
        m.exec(self.cursor().pos())

    def _switch_persona(self, key):
        self._collect_persona()
        self.store.save_persona_local(self.pkey, self.plocal)
        self.pkey = key
        self.store.set("persona.name", key)
        self.pdata, self.plocal = self.store.load_persona_data(key)
        sid = (self.pdata.get("look") or {}).get("skin")
        if sid:
            self.game["Skin"] = sid
        self._load_into_ui()
        self._dirty()
        self._queue_game()

    def _new_persona(self, starter=None):
        self._collect_persona()
        self.store.save_persona_local(self.pkey, self.plocal)
        key = self.store.create_persona(self.pkey, "新角色")
        self._switch_persona(key)
        self._loading = True
        self.f_greet.setText("")      # 开场白从默认那句开始，别沿用上个角色的
        self._loading = False
        if starter:
            st = STARTERS[starter]
            self._loading = True
            for t, b in self.trait_btns.items():
                b.setChecked(t in st["traits"])
            self.f_me.setCurrentText(st.get("self_call", "我"))
            self._loading = False
            self._custom_prompt = False
            self._update_custom_note()
            self._regen_prompt()
        self.f_name.setFocus()
        self.f_name.selectAll()
        self._set_status("新角色建好了：先在“③ 长相”挑个样子或导入 3D 模型，再回上面起名字", warn=True)
        QTimer.singleShot(120, lambda: self.persona_page.ensureWidgetVisible(self.look_card, 0, 40))

    def _pick_avatar(self):
        fn, _ = QFileDialog.getOpenFileName(self, "选择立绘", str(PERSONA_DIR / self.pkey), "图片 (*.svg *.png)")
        if not fn:
            return
        src = Path(fn)
        dst = PERSONA_DIR / self.pkey / src.name
        if src.resolve() != dst.resolve():
            dst.write_bytes(src.read_bytes())
        self.f_avatar.setText(dst.name)
        self._dirty()

    # ---------------------------------------------------------- 形象（皮肤）
    def _mod_dir(self):
        rd = self.store.runtime_dir()
        return rd.parent if rd else None

    def _reload_skins(self, select: str | None = None):
        while self.skin_row.count():
            it = self.skin_row.takeAt(0)
            if it.widget():
                self.skin_group.removeButton(it.widget())
                it.widget().deleteLater()
        self.skin_tiles = {}
        for sid, name, _ in skinlib.list_skins(self._mod_dir()):
            sk = skinlib.load(sid, self._mod_dir())
            pix = np_pixmap(skinlib.render(sk, 200, 30, bg=(26 / 255, 26 / 255, 31 / 255))) if sk else QPixmap()
            t = SkinTile(sid, name, pix)
            t.clicked.connect(lambda _=False, k=sid: self._choose_skin(k))
            self.skin_group.addButton(t)
            self.skin_row.addWidget(t)
            self.skin_tiles[sid] = t
        self.skin_row.addWidget(self._import_tile())
        self.skin_row.addStretch(1)
        self.seg_kind.btns["simple"].setText(f"简单模型 · {len(self.skin_tiles)}")
        cur = select or self.game.get("Skin", "ayin")
        if cur not in self.skin_tiles:
            cur = "ayin"
        if cur in self.skin_tiles:
            self.skin_tiles[cur].setChecked(True)
        self._refresh_look()

    def _import_tile(self):
        """简单模型最后一格：导入自己的 3D 模型。点开是个小菜单（朝向、打开文件夹），说明放在悬停提示里。"""
        from PySide6.QtWidgets import QMenu

        t = SkinTile("", "导入模型", QPixmap())
        t.setCheckable(False)
        t.plus = True
        t.setToolTip(tip("想把自家猫狗带进游戏：拍一张全身照，用图片转 3D 的网站生成 .glb，再点这里导入。"
                         "支持 .glb / .gltf / .vrm / .obj / .stl / .ply，形状和贴图都会带进游戏；"
                         "转出来侧着或背对你，就换个朝向再导一次。请只用你有权使用的图片和模型。"))
        m = QMenu(t)
        for deg, label in ((0, "导入（正面朝前，一般选这个）"), (90, "导入（转 90°）"), (180, "导入（转 180°）"), (270, "导入（转 270°）")):
            m.addAction(label, lambda d=deg: self._import_model(yaw=d))
        m.addSeparator()
        m.addAction("打开形象文件夹", self._open_skin_dir)
        t.clicked.connect(lambda: m.exec(t.mapToGlobal(t.rect().bottomLeft())))
        return t

    def _reload_buddies(self):
        """精细模型成品：缩略图格子，标出游戏里装没装模型包。"""
        while self.buddy_row.count():
            it = self.buddy_row.takeAt(0)
            if it.widget():
                self.skin_group.removeButton(it.widget())
                it.widget().deleteLater()
        self.buddy_tiles = {}
        have = buddylib.installed(self._mod_dir())
        for buddy in buddylib.FINE_BUDDIES:
            pix = QPixmap(str(buddy.thumb)) if buddy.thumb.exists() else QPixmap()
            t = SkinTile(buddy.asset, buddy.name, pix)
            ok = buddylib.is_installed(buddy, have)
            t.badge = "" if ok is not False else "没装"
            hint = buddy.sub
            if ok is False:
                hint += "\n\n游戏里还没装它的模型包：把 zzz_ZeroPal_%s_P 的 .pak/.utoc/.ucas 三个文件放进游戏的 ProjectPBZ\\Content\\Paks\\~mods 文件夹。没装时游戏里会先用简单模型顶着。" % buddy.asset
            t.setToolTip(tip(hint))
            t.clicked.connect(lambda _=False, k=buddy.asset: self._choose_fine(k))
            self.skin_group.addButton(t)
            self.buddy_row.addWidget(t)
            self.buddy_tiles[buddy.asset] = t
        self.buddy_row.addStretch(1)

    def _current_buddy(self) -> str:
        """现在用的精细模型（成品清单里的名字），用简单模型时返回空。"""
        p = buddylib.find(buddylib.current_asset(self.game, self._mod_dir()))
        return p.asset if p else ""

    def _refresh_look(self):
        """按现在用的模型：选中对应格子、切到对应那一栏、换左边预览。"""
        buddy = self._current_buddy()
        sid = self.game.get("Skin", "ayin")
        if buddy and buddy in self.buddy_tiles:
            self.buddy_tiles[buddy].setChecked(True)
        elif sid in self.skin_tiles:
            self.skin_tiles[sid].setChecked(True)
        kind = "fine" if buddy else "simple"
        self.seg_kind.set_value(kind)
        self._show_kind(kind)
        name = buddylib.find(buddy).name if buddy else (self.skin_tiles[sid].name if sid in self.skin_tiles else sid)
        self.lbl_kind_now.setText(f"游戏里现在用：{name}（{'精细' if buddy else '简单'}模型）")
        self._show_skin_preview(sid, buddy)

    def _show_kind(self, kind):
        self.look_stack.setCurrentIndex(0 if kind == "fine" else 1)

    def _toggle_more_color(self):
        on = not self.more_color.isVisible()
        self.more_color.setVisible(on)
        self.btn_more_color.setText(("▾" if on else "▸") + " 更多调色")

    def _show_skin_preview(self, sid, buddy: str = ""):
        if buddy:
            p = buddylib.find(buddy)
            if p and p.thumb.exists():
                self.skin_preview.setPixmap(QPixmap(str(p.thumb)).scaled(216, 216, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self.preview_stack.setCurrentIndex(1)
                return
        if sid == "ayin":
            self.preview_stack.setCurrentIndex(0)
            return
        sk = skinlib.load(sid, self._mod_dir())
        if not sk:
            self.preview_stack.setCurrentIndex(0)
            return
        self.skin_preview.setPixmap(np_pixmap(skinlib.render(sk, 216, 30, bg=(18 / 255, 18 / 255, 21 / 255))))
        self.preview_stack.setCurrentIndex(1)

    def _choose_skin(self, sid):
        """选简单模型：同时关掉精细模型（BuddyAsset 写 none，不然游戏里还是精细模型）。"""
        self.game["BuddyAsset"] = "none"
        self._game_set("Skin", sid)
        look = self.plocal.setdefault("look", {})   # 形象跟着角色走，切换角色时一起换
        look["skin"] = sid
        look["buddy"] = ""
        self._save_look()
        self._dirty_if_user()
        self._refresh_look()
        name = self.skin_tiles[sid].name if sid in self.skin_tiles else sid
        self._set_status(f"形象换成「{name}」，游戏里 2 秒内生效")

    def _save_look(self):
        """形象是点了就进游戏的，所以马上记进角色；别的没保存的改动不动。"""
        if getattr(self, "_loading", False):
            return
        _, saved = self.store.load_persona_data(self.pkey)
        saved["look"] = copy.deepcopy(self.plocal.get("look", {}))
        try:
            self.store.save_persona_local(self.pkey, saved)
        except OSError as e:
            self._set_status(f"形象没记住：{e}", warn=True)

    def _choose_fine(self, asset):
        self._game_set("BuddyAsset", asset)
        self.plocal.setdefault("look", {})["buddy"] = asset
        self._save_look()
        self._dirty_if_user()
        self._refresh_look()
        t = self.buddy_tiles.get(asset)
        p = buddylib.find(asset)
        if t is not None and getattr(t, "badge", ""):
            self._set_status(f"选了「{p.name}」，但游戏里还没装它的模型包（鼠标停在格子上看怎么装）", warn=True)
        else:
            self._set_status(f"形象换成「{p.name}」，游戏里约 2 秒生效")

    def _open_skin_dir(self):
        import os
        import subprocess

        md = self._mod_dir()
        d = (md / "runtime" / "skins") if md else None
        if not d:
            self._set_status("还没找到游戏目录，先在“关于”页确认游戏路径", warn=True)
            return
        d.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(d))  # noqa: S606
        else:
            subprocess.Popen(["xdg-open", str(d)])  # noqa: S603,S607

    def _import_model(self, path: str | None = None, yaw: float = 0.0):
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "选择 3D 模型", str(Path.home()),
                                                  "3D 模型 (*.glb *.gltf *.vrm *.obj *.stl *.ply *.fbx)")
        if not path:
            return
        md = self._mod_dir()
        if not md:
            self._set_status("还没找到游戏目录，导入的形象放不进游戏。先在“关于”页确认游戏路径", warn=True)
            return
        yaw = float(yaw)
        budget = skinlib.DEFAULT_VOXEL_BUDGET
        self._set_status("正在把模型转成小方块……（大模型可能要十几秒）")
        if not getattr(self, "_import_hooked", False):
            self.import_finished.connect(self._import_done)
            self._import_hooked = True

        def work():
            try:
                sk = skinlib.voxelize(Path(path), budget=budget, yaw_deg=yaw, name=Path(path).stem)
                d = md / "runtime" / "skins"
                d.mkdir(parents=True, exist_ok=True)
                sid = sk.id = skinlib.file_id(Path(path).stem)   # 文件名只用英文（游戏里中文路径可能打不开），中文名照样显示
                if sid in skinlib.BUILTIN:   # 别盖掉自带形象
                    sid = sk.id = sid + "_imported"
                # 同时存一份高清版（原模型的三角形和贴图），游戏里能画就用高清的，画不了再用小方块
                hd_note = ""
                try:
                    st = skinlib.export_hd(Path(path), d, sid, yaw_deg=yaw)
                    sk.hd = st["spm"]
                    hd_note = f"，高清版 {st['tris']} 个三角形"
                except skinlib.ImportErrorCN as e:
                    hd_note = f"（高清版没做成：{e}）"
                except Exception as e:  # noqa: BLE001
                    hd_note = f"（高清版没做成：{e}）"
                (d / f"{sid}.skin").write_text(skinlib.dumps(sk, f"由 {Path(path).name} 转换（零伴设置页）"), encoding="utf-8")
                res = ("ok", sid, f"导入好了：{sk.voxel_count} 个小方块、{len(sk.colors)} 种颜色{hd_note}，已经换上，游戏里 2 秒内生效")
            except skinlib.ImportErrorCN as e:
                res = ("err", None, str(e))
            except Exception as e:  # noqa: BLE001
                res = ("err", None, f"转换失败：{e}")
            self._import_result = res
            self.import_finished.emit()   # 跨线程信号，回到界面线程处理

        threading.Thread(target=work, daemon=True).start()

    def _import_done(self):
        kind, sid, msg = getattr(self, "_import_result", ("err", None, "未知错误"))
        if kind == "ok":
            self._reload_skins(select=sid)
            self._choose_skin(sid)
            self._set_status(msg)
        else:
            self._set_status(msg, warn=True)

    # ---------------------------------------------------------- 声音
    def _voice_card(self):
        c = Card("⑤ 声音", "voice")
        self.seg_tts = Segmented([("kokoro", "Kokoro 本地"), ("gptsovits", "GPT-SoVITS（推荐）"), ("sapi", "Windows 语音"), ("none", "静音")], "kokoro")
        self.seg_tts.changed.connect(self._engine_picked)
        c.lay.addWidget(row("引擎", self.seg_tts, "GPT-SoVITS：声音最像真人，自带一男一女两个声音，要另外装好 GPT-SoVITS。Kokoro：装完就能用，CPU 就能跑。"))
        self.get_kokoro = GetRow(("下载", lambda: self._get("kokoro", self.get_kokoro)))
        self.get_gsv = GetRow(("下载安装", self._install_gsv), ("已经装过，选文件夹", self._pick_gsv_dir))
        for g in (self.get_kokoro, self.get_gsv):
            g.hide()
            c.lay.addWidget(g)
        self.cb_kokoro = NoWheelCombo()
        self.cb_kokoro.setEditable(False)  # 只能选列表里有的，手填不存在的音色会卡住
        self.cb_kokoro.addItems(kokoro_voices())
        self.cb_kokoro.currentTextChanged.connect(lambda _: self._dirty_if_user())
        self.row_kokoro = row("Kokoro 音色", self.cb_kokoro, "zf 开头是女声，zm 开头是男声。编号不连续，只能从列表里挑")
        c.lay.addWidget(self.row_kokoro)
        # 声音包：GPT-SoVITS 声音（my_voices/gsv 里的 voices.json），每个角色各挑一个
        gw = QWidget()
        gl = QHBoxLayout(gw)
        gl.setContentsMargins(0, 0, 0, 0)
        self.cb_gsv = NoWheelCombo()
        self.cb_gsv.setEditable(False)
        self.cb_gsv.currentIndexChanged.connect(lambda _: (self._dirty_if_user(), self._gsv_vis()))
        gl.addWidget(self.cb_gsv, 1)
        b_gdir = QPushButton("打开文件夹")
        b_gdir.setCursor(Qt.PointingHandCursor)
        b_gdir.clicked.connect(self._open_gsv_dir)
        gl.addWidget(b_gdir)
        self.b_gzip = QPushButton("导入声音包…")
        self.b_gzip.setCursor(Qt.PointingHandCursor)
        self.b_gzip.clicked.connect(self._import_voices)
        gl.addWidget(self.b_gzip)
        b_gref = QPushButton("刷新")
        b_gref.setCursor(Qt.PointingHandCursor)
        b_gref.clicked.connect(lambda: self._fill_gsv(self.cb_gsv.currentData() or ""))
        gl.addWidget(b_gref)
        self.row_gsv = row("声音", gw, "选“我自己录的声音”就用下面的录音；选声音包里的声音就不用录音。"
                                       "自己的声音包点“导入声音包…”选 zip，或放进 my_voices\\gsv 文件夹（每个包一份 voices.json）再点“刷新”")
        c.lay.addWidget(self.row_gsv)
        # 自己录的声音：拍了室友做成角色，再让他录 10 秒，角色就用他的声音说话（要先装好并启动 GPT-SoVITS）
        self.clone_audio = ""
        cw = QWidget()
        cl = QVBoxLayout(cw)
        cl.setContentsMargins(0, 0, 0, 0)
        r1 = QHBoxLayout()
        self.lb_clone = QLabel("还没有录音")
        r1.addWidget(self.lb_clone, 1)
        self.btn_rec = QPushButton("🎙 录 10 秒")
        self.btn_rec.clicked.connect(self._clone_record)
        r1.addWidget(self.btn_rec)
        b_pick = QPushButton("选 wav 文件…")
        b_pick.clicked.connect(self._clone_pick)
        r1.addWidget(b_pick)
        cl.addLayout(r1)
        r2 = QHBoxLayout()
        self.f_clone_text = QLineEdit()
        self.f_clone_text.setPlaceholderText("录音里说的话（一字不差）")
        self.f_clone_text.textChanged.connect(lambda _: self._dirty_if_user())
        r2.addWidget(self.f_clone_text, 1)
        self.btn_asr = QPushButton("自动听写")
        self.btn_asr.clicked.connect(self._clone_transcribe)
        r2.addWidget(self.btn_asr)
        cl.addLayout(r2)
        self.cb_consent = QCheckBox("这是我本人的声音，或录音的人知道并同意用在这里")
        self.cb_consent.toggled.connect(lambda _: self._dirty_if_user())
        cl.addWidget(self.cb_consent)
        self.row_clone = row("我的录音", cw, "照着念一句（比如“又躺了？起来，我给你打气！”），5~10 秒最好。"
                                          "录音只存在这台电脑的 my_voices 文件夹，不上传。要先装好 GPT-SoVITS")
        c.lay.addWidget(self.row_clone)
        self.s_speed = LabeledSlider(0.7, 1.5, 1.1, 0.02, "{:.2f}×")
        self.s_speed.changed.connect(lambda _: self._dirty_if_user())
        c.lay.addWidget(row("语速", self.s_speed))
        self.s_pitch = LabeledSlider(-4, 6, 0, 0.5, "{:+.1f}")
        self.s_pitch.changed.connect(lambda _: self._dirty_if_user())
        c.lay.addWidget(row("音调", self.s_pitch, "往右声音更尖、更像卡通角色（2~4 比较可爱，太高像花栗鼠）。只对 Kokoro 有效，不占显卡"))
        self.s_vol = LabeledSlider(0.2, 1.5, 1.0, 0.05, "{:.0%}")
        self.s_vol.changed.connect(lambda _: self._dirty_if_user())
        c.lay.addWidget(row("音量", self.s_vol))
        tr = QHBoxLayout()
        self.f_try = QLineEdit()
        tr.addWidget(self.f_try, 1)
        self.btn_try = QPushButton("▶ 试听")
        self.btn_try.setCursor(Qt.PointingHandCursor)
        self.btn_try.clicked.connect(lambda: self._try_voice(self.f_try.text()))
        tr.addWidget(self.btn_try)
        tw = QWidget()
        tw.setLayout(tr)
        c.lay.addWidget(row("试听", tw, "第一次试听要加载语音模型，等几秒。语音合成在 CPU 上跑，不抢游戏显卡"))
        return c

    def _engine_picked(self, eng):
        if eng == "gptsovits" and not self.cb_gsv.currentData() and not self.clone_audio and self.gsv_usable:
            self.cb_gsv.setCurrentIndex(self.cb_gsv.findData(self.gsv_usable[0]))   # 没录过音：直接选第一个能用的声音
        self._dirty()
        self._voice_vis()

    # ---------------------------------------------------------- 装好了没
    def _check_ready(self):
        """在后台看哪些引擎、哪些大模型装好了，再更新页面（检查要一两秒，不能卡住窗口）。"""
        cfg_t, cfg_l = copy.deepcopy(self.store.get("tts", {}) or {}), copy.deepcopy(self.store.get("llm", {}) or {})

        def work():
            from . import readiness
            try:
                r = {"tts": readiness.tts_problems(cfg_t), "brain": readiness.brain_problems(cfg_l)}
            except Exception as e:  # noqa: BLE001  检查本身出错时不拦着玩家
                r = {"error": str(e)}
            try:
                QTimer.singleShot(0, self, lambda: self._ready_done(r))
            except RuntimeError:
                pass   # 设置页已经关了

        threading.Thread(target=work, daemon=True).start()

    def _ready_done(self, r: dict):
        if "error" in r:
            self._set_status(f"没查出来哪些装好了：{r['error']}", warn=True)
            return
        self.ready = r
        for key, why in r["tts"].items():
            self.seg_tts.set_ready(key, not why, why)
        self.get_kokoro.show_problem(f"Kokoro：{r['tts']['kokoro']}" if r["tts"]["kokoro"] else "")
        self.get_gsv.show_problem(f"GPT-SoVITS：{r['tts']['gptsovits']}" if r["tts"]["gptsovits"] else "")
        b = r["brain"]
        self.seg_where.set_ready("local", not b["local"], b["local"])
        self.seg_where.set_ready("npu", not b["npu"], b["npu"])
        self.get_ollama.show_problem("还没装 Ollama（本机大模型要用它），装好后点“重新检查”" if "Ollama" in b["local"] else "")
        self.get_npu.show_problem("" if not b["npu"] or b["npu"].startswith("这台电脑没有") else f"英特尔 NPU：{b['npu']}（只有 Core Ultra 处理器能用）")
        self._fill_models(b["models"])
        self._mind_vis()

    def _run_get(self, line, job, done_text: str):
        """在后台下载安装，进度写在那一行里；完了重新检查。"""
        if line.busy:
            return
        line.set_busy(True)
        line.show()
        line.lb.setText("准备中…")

        def say(t):
            QTimer.singleShot(0, self, lambda: line.lb.setText(f"{t}（别关这个窗口）"))

        def work():
            err = ""
            try:
                job(say)
            except Exception as e:  # noqa: BLE001
                err = str(e) or e.__class__.__name__

            def done():
                line.set_busy(False)
                line.lb.setText(f"没装成：{err}" if err else done_text)
                self._set_status(f"没装成：{err}" if err else done_text, warn=bool(err))
                if not err:
                    self._fill_gsv(self.cb_gsv.currentData() or "")
                    self._check_ready()
            QTimer.singleShot(0, self, done)

        threading.Thread(target=work, daemon=True).start()

    def closeEvent(self, e):
        # 关窗口不会停掉她；但窗口里正在下载的东西会断
        if any(g.busy for g in self.findChildren(GetRow)) and not self._confirm_clear(
                "正在下载", "还在下载安装，关掉窗口会中断。\n下次再点会接着来。\n\n确定要关吗？", "关掉"):
            e.ignore()
            return
        self.power.close_watch()
        super().closeEvent(e)

    def reopen(self):
        """关掉（✕）后又打开：重新读一遍设置，别还是上次关掉时的样子。"""
        from .settings_store import SettingsStore

        self.store = SettingsStore(self.store.app_dir)
        self.pkey = self.store.persona_key()
        self.pdata, self.plocal = self.store.load_persona_data(self.pkey)
        self.game = self.store.load_game()
        self.restart_needed = False
        self._set_status("")
        self._load_into_ui()

    def _get(self, what, line):
        from . import readiness

        if what == "kokoro":
            self._run_get(line, readiness.install_kokoro, "Kokoro 装好了，可以选了")

    def _install_gsv(self):
        from . import readiness

        d = QFileDialog.getExistingDirectory(self, "装到哪个文件夹？（路径里别有中文，要留 25 GB）", APP_DIR.anchor)
        if d:
            if not d.isascii():
                self._set_status("这个文件夹路径里有中文，GPT-SoVITS 会启动不了，换一个", warn=True)
                return
            self._run_get(self.get_gsv, lambda say: self._gsv_dir_found(readiness.install_gsv(Path(d), say)), "GPT-SoVITS 装好了，可以选了")

    def _gsv_dir_found(self, d: str):
        self.store.set("tts.gptsovits.dir", d)
        self.store.save_app()

    def _pick_gsv_dir(self):
        from . import readiness

        d = QFileDialog.getExistingDirectory(self, "选 GPT-SoVITS 文件夹（里面有 api_v2.py 和 runtime）")
        if not d:
            return
        found = d if readiness.is_gsv_dir(d) else readiness.find_gsv_dir({}, [Path(d)])
        if not found:
            self._set_status("这个文件夹里没有 GPT-SoVITS 整合包（要有 api_v2.py 和 runtime 文件夹）", warn=True)
            return
        self._gsv_dir_found(found)
        self._set_status(f"找到了：{found}")
        self._check_ready()

    def _import_voices(self):
        from . import readiness
        from .gsv_voices import voices_folder

        f, _ = QFileDialog.getOpenFileName(self, "选声音包", "", "声音包 (*.zip)")
        if not f:
            return
        try:
            readiness.import_voice_zip(Path(f), voices_folder(self._gsv_cfg()))
        except Exception as e:  # noqa: BLE001
            self._set_status(f"声音包没放进去：{e}", warn=True)
            return
        self._fill_gsv(self.cb_gsv.currentData() or "")
        self._set_status("声音包放好了，可以选了")

    def _pull_model(self):
        from . import readiness
        from .llm import LLM

        name = (self.cb_pull.currentData() or self.cb_pull.currentText()).strip()
        if not name:
            return
        cfg = {**(self.store.get("llm", {}) or {}), "provider": "ollama", "model": name}

        def job(say):
            say("正在连接 Ollama…")
            llm = LLM(cfg)
            if not llm.ensure_server():
                raise RuntimeError("Ollama 没启动起来，先手动打开 Ollama 再试")
            readiness.pull_ollama(llm.base, name, say)
        self._run_get(self.get_model, job, f"{name} 下载好了，可以选了")

    def _fill_models(self, names):
        """下拉框只列下载好的；现在用的那个没下载也列出来，标明白、不能选。"""
        from .readiness import RECOMMENDED_MODELS, has_model

        cur = self._model_name()
        was, self._loading = getattr(self, "_loading", False), True
        self.cb_model.clear()
        for n in names:
            self.cb_model.addItem(n, n)
        if cur and not has_model(names, cur):
            self.cb_model.addItem(f"{cur}（没下载）", cur)
            self.cb_model.model().item(self.cb_model.count() - 1).setEnabled(False)
        i = self.cb_model.findData(cur)
        self.cb_model.setCurrentIndex(i if i >= 0 else max(0, self.cb_model.findData(f"{cur}:latest")))
        self.cb_pull.clear()
        for n, why in RECOMMENDED_MODELS:
            if not has_model(names, n):
                self.cb_pull.addItem(f"{n}（{why}）", n)
        self._loading = was
        self.get_model.show_problem("想用别的模型，先在这里下载" if names else "还没下载模型，先下一个")

    def _model_name(self) -> str:
        return (self.cb_model.currentData() or self.cb_model.currentText()).strip()

    def _blocker(self) -> str:
        """保存前检查：新选的声音或大模型用不了就不存，告诉玩家缺什么。没改过的不拦。"""
        st, r = self.store, getattr(self, "ready", None) or {}
        eng, old_voice = self.seg_tts.value(), self.pdata.get("voice", {}) or {}
        gsv = self.cb_gsv.currentData() or ""
        if eng != st.get("tts.engine", "kokoro") and r.get("tts", {}).get(eng):
            return f"声音引擎还没装好：{r['tts'][eng]}"
        if eng == "gptsovits" and (eng != st.get("tts.engine") or gsv != (old_voice.get("gsv_voice") or "")):
            if gsv and gsv not in self.gsv_usable:
                return "选的声音缺文件，用不了，换一个"
            if not gsv:
                from .voice_clone import check

                why = check(self._voice_cfg()[1]) if self.clone_audio else "还没有录音。录一段，或者在“声音”里选一个自带的"
                if why:
                    return why
        if self.t_nogpu.isChecked():
            return ""
        where, prov = self.seg_where.value(), str(st.get("llm.provider", "ollama") or "ollama")
        was = "remote" if is_remote(prov) else ("npu" if prov == "npu" else "local")
        if where == "remote":
            from .llm import resolve

            c = resolve(self._remote_cfg())
            if was != "remote" and self._svc_key() != "custom" and not c["api_key"]:
                return "先填 API Key，再换成远程 AI 接口"
            return ""
        b = r.get("brain", {})
        if where != was and b.get(where):
            return f"大模型还没装好：{b[where]}"
        if where == "local" and "brain" in r and (where != was or self._model_name() != st.get("llm.model")):
            from .readiness import has_model

            if b["models"] and not has_model(b["models"], self._model_name()):
                return f"模型 {self._model_name()} 还没下载，先点“下载”或换一个"
        return ""

    def _voice_vis(self):
        eng = self.seg_tts.value()
        self.row_kokoro.setVisible(eng == "kokoro")
        self.row_gsv.setVisible(eng == "gptsovits")
        self._gsv_vis()

    def _gsv_vis(self):
        """选了声音包里的声音时，录音那一行用不上，藏起来。"""
        if hasattr(self, "row_clone"):
            self.row_clone.setVisible(self.seg_tts.value() == "gptsovits" and not (self.cb_gsv.currentData() or ""))

    def _gsv_cfg(self) -> dict:
        return (self.store.get("tts", {}) or {}).get("gptsovits", {}) or {}

    def _fill_gsv(self, current: str = ""):
        """下拉框：第一项“我自己录的声音”（原来的用法），后面是声音包里的声音。"""
        from .gsv_voices import all_voices

        voices = all_voices(self._gsv_cfg())
        self.cb_gsv.blockSignals(True)
        self.cb_gsv.clear()
        self.cb_gsv.addItem("我自己录的声音（用下面的录音）", "")
        for v in voices:
            label = v["name"] if v["name"] == v["id"] else f"{v['name']}（{v['id']}）"
            self.cb_gsv.addItem(label + (f" ⚠ {v['problem']}" if v["problem"] else ""), v["id"])
            if v["problem"]:   # 用不了的列出来，但不能选
                self.cb_gsv.model().item(self.cb_gsv.count() - 1).setEnabled(False)
        if current and self.cb_gsv.findData(current) < 0:   # 声音包被挪走了也先留着，免得保存时悄悄清掉
            self.cb_gsv.addItem(f"{current}（找不到了）", current)
        self.cb_gsv.setCurrentIndex(max(self.cb_gsv.findData(current or ""), 0))
        self.cb_gsv.blockSignals(False)
        self.gsv_usable = [v["id"] for v in voices if not v["problem"]]
        self._gsv_vis()

    def _open_gsv_dir(self):
        import os
        import subprocess

        from .gsv_voices import voices_folder

        d = voices_folder(self._gsv_cfg())
        d.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(d))  # noqa: S606
        else:
            subprocess.Popen(["xdg-open", str(d)])  # noqa: S603,S607

    def _clone_dest(self) -> Path:
        return APP_DIR / "my_voices" / f"{self.pkey}.wav"

    def _clone_set(self, path: Path, secs: float):
        self.clone_audio = str(path)
        self.lb_clone.setText(f"{path.name}（{secs:.1f} 秒）")
        self._dirty_if_user()

    def _clone_pick(self):
        fn, _ = QFileDialog.getOpenFileName(self, "选择录音", str(Path.home()), "录音 (*.wav)")
        if not fn:
            return
        from .voice_clone import make_reference, read_wav
        try:
            a, sr = read_wav(Path(fn))
            path, secs = make_reference(a, sr, self._clone_dest())
        except Exception as e:  # noqa: BLE001
            self._set_status(f"这段录音用不了：{e}", warn=True)
            return
        self._clone_set(path, secs)
        self._clone_transcribe()

    def _clone_record(self):
        self.btn_rec.setEnabled(False)
        self.btn_rec.setText("● 录音中…")
        self._set_status("请对着麦克风念一句话，10 秒后自动停")

        def work():
            msg, res = "", None
            try:
                import sounddevice as sd
                from .voice_clone import make_reference
                sr = 32000
                a = sd.rec(int(10 * sr), samplerate=sr, channels=1, dtype="float32")
                sd.wait()
                res = make_reference(a[:, 0], sr, self._clone_dest())
            except Exception as e:  # noqa: BLE001
                msg = f"录音失败：{e}"
            QTimer.singleShot(0, self, lambda: self._clone_recorded(res, msg))

        threading.Thread(target=work, daemon=True).start()

    def _clone_recorded(self, res, msg):
        self.btn_rec.setEnabled(True)
        self.btn_rec.setText("🎙 录 10 秒")
        if msg or not res:
            self._set_status(msg or "录音失败", warn=True)
            return
        self._clone_set(*res)
        self._clone_transcribe()

    def _clone_transcribe(self):
        """用语音识别把录音转成文字，填进“录音里说的话”。"""
        if not self.clone_audio:
            return
        self.btn_asr.setEnabled(False)
        self.btn_asr.setText("听写中…")
        cfg = copy.deepcopy(self.store.get("stt", {}) or {})
        path = self.clone_audio

        def work():
            text, msg = "", ""
            try:
                import numpy as np
                from .stt import build_stt
                from .voice_clone import read_wav
                a, sr = read_wav(Path(path))
                n = int(len(a) * 16000 / sr)
                a16 = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
                text = (build_stt(cfg).transcribe(a16) or "").strip()
            except Exception as e:  # noqa: BLE001
                msg = f"自动听写失败（可以手动填）：{e}"
            QTimer.singleShot(0, self, lambda: self._clone_heard(text, msg))

        threading.Thread(target=work, daemon=True).start()

    def _clone_heard(self, text, msg):
        self.btn_asr.setEnabled(True)
        self.btn_asr.setText("自动听写")
        if text:
            self.f_clone_text.setText(text)
            self._set_status("听写好了，看一眼文字对不对，再勾上“已同意”，点试听")
        elif msg:
            self._set_status(msg, warn=True)

    def _voice_cfg(self):
        voice = dict(self.pdata.get("voice", {}) or {})
        voice.update(kokoro_voice=self.cb_kokoro.currentText(),
                     speed=round(self.s_speed.value(), 2), pitch=round(self.s_pitch.value(), 1),
                     clone_audio=self.clone_audio, clone_text=self.f_clone_text.text().strip(),
                     clone_consent=self.cb_consent.isChecked(), gsv_voice=self.cb_gsv.currentData() or "")
        tts = copy.deepcopy(self.store.get("tts", {}))
        tts["engine"] = self.seg_tts.value()
        tts["volume"] = round(self.s_vol.value(), 2)
        return tts, voice

    def _try_voice(self, text=""):
        tts_cfg, voice = self._voice_cfg()
        text = (text or "").strip() or "你好呀"
        if getattr(self, "_trying", False):
            return
        self._trying = True
        self.btn_try.setEnabled(False)
        self.btn_hello.setEnabled(False)
        self.btn_try.setText("加载中…")
        if getattr(self, "_tts", None) is None:
            self._set_status("第一次试听要加载语音模型，大约 10～30 秒")

        def work():
            msg = None
            try:
                import numpy as np
                import sounddevice as sd
                from .tts import build_tts, clean_for_speech

                key = (tts_cfg["engine"], voice.get("kokoro_voice"), voice.get("speed"), voice.get("pitch"),
                       voice.get("clone_audio"), voice.get("clone_text"), voice.get("clone_consent"), voice.get("gsv_voice"))
                if getattr(self, "_tts_key", None) != key:
                    self._tts = build_tts(tts_cfg, voice)
                    self._tts_key = key
                if getattr(self._tts, "fallback_from", ""):
                    msg = "选的语音没启动成功，现在放的是备用语音。请重新双击 setup.bat 装一遍依赖"
                audio, sr = self._tts.synth(clean_for_speech(text))
                if audio is not None and len(audio):
                    sd.play(np.asarray(audio, dtype=np.float32) * float(tts_cfg.get("volume", 1.0)), sr)
                    sd.wait()
            except Exception as e:  # noqa: BLE001
                msg = f"试听失败：{e}"
            QTimer.singleShot(0, self, lambda: self._try_done(msg))

        threading.Thread(target=work, daemon=True).start()

    def _try_done(self, msg):
        self._trying = False
        self.btn_hello.setEnabled(True)
        self.btn_try.setEnabled(True)
        self.btn_try.setText("▶ 试听")
        if msg:
            self._set_status(msg, warn=True)
        elif self.restart_needed:
            self._dirty()
        else:
            self._set_status("")

    # ---------------------------------------------------------- 灵智
    def _page_mind(self):
        pg = Page("灵智", "Mind", "她用哪个大模型思考（本机或远程接口），以及有多爱说话。")
        c = Card("大模型", "model")
        self.seg_where = Segmented([("local", "本机（Ollama）"), ("npu", "英特尔 NPU"), ("remote", "远程 AI 接口")], "local")
        self.seg_where.changed.connect(lambda _: (self._dirty(), self._mind_vis()))
        c.lay.addWidget(row("用哪里的模型", self.seg_where,
                            "本机：不联网、不花钱，但要占显卡。英特尔 NPU：本机跑、一点显存都不占（腾出约 4GB），但开口比本机慢 5~10 秒、偶尔会编攻略，只建议显存实在不够时用，要先准备模型。"
                            "远程：不占显卡、电脑配置低也能用，要联网，按用量付费（陪聊一晚通常几分钱）。"))
        self.lbl_npu_llm = QLabel("Qwen3 4B，跑在 Core Ultra 处理器的 NPU 上。第一次启动要编译一两分钟，之后几秒就好；看不了截图。")
        self.lbl_npu_llm.setWordWrap(True)
        self.lbl_npu_llm.setProperty("role", "hint")
        self.row_npu_llm = row("NPU 模型", self.lbl_npu_llm)
        c.lay.addWidget(self.row_npu_llm)

        mr = QHBoxLayout()
        self.cb_model = NoWheelCombo()
        self.cb_model.setMinimumWidth(260)
        self.cb_model.currentTextChanged.connect(lambda _: self._dirty_if_user())
        mr.addWidget(self.cb_model, 1)
        ref = QPushButton("刷新列表")
        ref.clicked.connect(lambda: self._load_models(loud=True))
        mr.addWidget(ref)
        mw = QWidget()
        mw.setLayout(mr)
        self.get_ollama = GetRow(("去下载", self._open_ollama), ("重新检查", self._check_ready))
        self.get_npu = GetRow(("下载安装", lambda: self._npu_prepare("llm")))
        self.cb_pull = NoWheelCombo()
        self.cb_pull.setMinimumWidth(240)
        self.get_model = GetRow(("下载", self._pull_model))
        self.get_model.layout().insertWidget(1, self.cb_pull)
        for g in (self.get_ollama, self.get_npu):
            g.hide()
            c.lay.addWidget(g)
        self.row_local = row("模型", mw, "只列已经下载好的。12GB 显卡边玩边聊：qwen3.5:4b 最稳；开了 DLSS 可以用 qwen3.5:9b，人设效果更好。")
        c.lay.addWidget(self.row_local)
        self.row_pull = row("再下一个", self.get_model)
        c.lay.addWidget(self.row_pull)

        # ---- 远程
        self.cb_svc = NoWheelCombo()
        for k, p in REMOTE_PRESETS.items():
            self.cb_svc.addItem(p["label"], k)
        self.cb_svc.currentIndexChanged.connect(lambda _: self._svc_changed())
        self.row_svc = row("服务商", self.cb_svc, "DeepSeek 便宜、中文好；“其他”可以填硅基流动、OpenRouter、Kimi、智谱等任何 OpenAI 兼容接口")
        c.lay.addWidget(self.row_svc)
        self.f_url = QLineEdit()
        self.f_url.textEdited.connect(lambda _: self._dirty())
        self.row_url = row("接口地址", self.f_url, "留空 = 用服务商默认地址；选“其他”时填服务商文档里的 base_url（一般以 /v1 结尾）")
        c.lay.addWidget(self.row_url)
        kr = QHBoxLayout()
        self.f_key = QLineEdit()
        self.f_key.setEchoMode(QLineEdit.Password)
        self.f_key.setPlaceholderText("sk-…")
        self.f_key.textEdited.connect(lambda _: self._dirty())
        kr.addWidget(self.f_key, 1)
        self.btn_eye = QPushButton("显示")
        self.btn_eye.clicked.connect(self._toggle_key)
        kr.addWidget(self.btn_eye)
        kw = QWidget()
        kw.setLayout(kr)
        self.row_key = row("API Key", kw, " ", inline=True)
        self.lbl_keyurl = [l for l in self.row_key.findChildren(QLabel) if l.property("role") == "hint"][0]
        self.lbl_keyurl.setOpenExternalLinks(True)
        c.lay.addWidget(self.row_key)
        rr = QHBoxLayout()
        self.cb_rmodel = NoWheelCombo()
        self.cb_rmodel.setEditable(True)
        self.cb_rmodel.setMinimumWidth(260)
        self.cb_rmodel.currentTextChanged.connect(lambda _: self._dirty_if_user())
        rr.addWidget(self.cb_rmodel, 1)
        rref = QPushButton("刷新列表")
        rref.clicked.connect(lambda: self._load_remote_models(loud=True))
        rr.addWidget(rref)
        self.btn_test = QPushButton("测试连接")
        self.btn_test.clicked.connect(self._test_remote)
        rr.addWidget(self.btn_test)
        rw = QWidget()
        rw.setLayout(rr)
        self.row_rmodel = row("模型", rw, "注意：用远程接口时，你说的话、游戏状态和“看一眼”的截图会发给这家服务商；API Key 只存在你电脑上的 config.local.toml 里。")
        c.lay.addWidget(self.row_rmodel)
        self.t_nogpu = Toggle(False)
        self.t_nogpu.toggled.connect(lambda on: (self._dirty_if_user(), self._mind_vis()))
        c.lay.addWidget(row("省显卡模式", self.t_nogpu, "打开后完全不用大模型（本机和远程都不用）：死了、喝药、遇到 Boss 时念写好的台词，零延迟、不占显卡；代价是不能聊天、不会查攻略"))
        pg.add(c)
        pg.add(self._card_npu())

        c2 = Card("性子", "temper")
        self.t_banter = Toggle(True)
        self.t_banter.toggled.connect(lambda _: self._dirty_if_user())
        c2.lay.addWidget(row("主动吐槽", self.t_banter, "关掉后只有你跟她说话时她才开口"))
        self.s_chat = LabeledSlider(0, 1, 1.0, 0.05, "{:.0%}")
        self.s_chat.changed.connect(lambda _: self._dirty_if_user())
        c2.lay.addWidget(row("话痨程度", self.s_chat, "越高越爱接话：挨打、死亡、遇到 Boss 都会说两句"))
        self.s_gap = LabeledSlider(5, 120, 12, 1, "{:.0f} 秒")
        self.s_gap.changed.connect(lambda _: self._dirty_if_user())
        c2.lay.addWidget(row("最短间隔", self.s_gap, "两次主动发言之间至少隔多久"))
        self.s_quiet = LabeledSlider(0, 120, 20, 5, "{:.0f} 秒")
        self.s_quiet.changed.connect(lambda _: self._dirty_if_user())
        c2.lay.addWidget(row("冷场多久找话题", self.s_quiet, "在游戏里这么久没人说话，她就主动找个话题（0 = 不主动找）。导演模式下固定 15 秒"))
        self.s_roast = LabeledSlider(0, 1, 0.7, 0.05, "{:.0%}")
        self.s_roast.changed.connect(lambda _: self._dirty_if_user())
        c2.lay.addWidget(row("毒舌程度", self.s_roast, "低 = 温柔陪伴、多鼓励；高 = 嘴毒梗多（只损操作不损人）"))
        self.t_urgent = Toggle(True)
        self.t_urgent.toggled.connect(lambda _: self._dirty_if_user())
        c2.lay.addWidget(row("急事秒喊", self.t_urgent, "血快空、该喝药、体力见底时直接喊写好的短句，不等 AI 想（关掉就交给 AI 现编，慢一两秒）"))
        pg.add(c2)

        c5 = Card("小功能", "extras")
        self.t_tips = Toggle(True)
        self.t_tips.toggled.connect(lambda _: self._dirty_if_user())
        c5.lay.addWidget(row("卡关递攻略", self.t_tips, "在同一个 Boss 手里死到第 3、6、10 次，自动查打法告诉你一个关键技巧"))
        self.t_web = Toggle(True)
        self.t_web.toggled.connect(lambda _: self._dirty_if_user())
        c5.lay.addWidget(row("联网查攻略", self.t_web, "只把搜索关键词发给搜索引擎"))
        self.t_card = Toggle(True)
        self.t_card.toggled.connect(lambda _: self._dirty_if_user())
        c5.lay.addWidget(row("战报图", self.t_card, "退出游戏时自动存一张战报图（图片\\零伴战报），能直接发动态；托盘菜单也能手动生成"))
        self.t_director = Toggle(False)
        self.t_director.toggled.connect(lambda _: self._dirty_if_user())
        c5.lay.addWidget(row("导演模式", self.t_director, "拍视频用：话最多、间隔最短、所有提醒全开；每句话带时间记进“台词记录”文件夹，剪辑时按时间找镜头。开 6 小时后自动关"))
        pg.add(c5)

        # 桌面头像：和右键头像、托盘菜单是同一套开关（语速那个和“角色 → 声音”里的语速重复，不再放这里，右键头像还能调）
        c6 = Card("桌面头像", "overlay")
        self.cb_overlay = NoWheelCombo()
        for label, val in (("小圆头像（右下角，不挡画面）", "round"), ("完整立绘", "full"), ("不显示", "off")):
            self.cb_overlay.addItem(label, val)
        self.cb_overlay.currentIndexChanged.connect(lambda _: self._dirty_if_user())
        c6.lay.addWidget(row("样式", self.cb_overlay, "游戏用“无边框窗口”时盖在画面上；过场动画时自动藏起来。改了要点左边的“重启”。头像图片在“角色”页换"))
        self.t_qsub = Toggle(True)
        self.t_qsub.toggled.connect(lambda _: self._dirty_if_user())
        c6.lay.addWidget(row("头像字幕", self.t_qsub, "右下角头像上方的字。右键头像也能开关"))
        self.t_qvoice = Toggle(True)
        self.t_qvoice.toggled.connect(lambda _: self._dirty_if_user())
        c6.lay.addWidget(row("说话声音", self.t_qvoice, "关了也照样出字。右键头像也能开关"))
        pg.add(c6)

        c3 = Card("提醒与吐槽", "remind")
        self.t_events = {}
        for key, (label, hint, _events) in BANTER_GROUPS.items():
            t = Toggle(True)
            t.toggled.connect(lambda _: self._dirty_if_user())
            self.t_events[key] = t
            c3.lay.addWidget(row(label, t, hint))
        pg.add(c3)

        c4 = Card("记录", "memory")
        clr = QPushButton("清空聊天记录")
        clr.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        clr.clicked.connect(self._clear_chat)
        c4.lay.addWidget(row("聊天记录", clr, "忘掉聊过的话、你让她记住的事、上次玩到哪。游戏记录（死亡次数、Boss 档案、称号）和攻略偏好留着。马上生效，不用重启"))
        # 称号这些也要能清，和清空聊天记录一样
        clr2 = QPushButton("清空游戏记录")
        clr2.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        clr2.clicked.connect(self._clear_records)
        c4.lay.addWidget(row("游戏记录", clr2, "死亡次数、Boss 挑战档案、江湖称号全部归零，重新开始攒。聊天记录、她学会的 Boss 名字和地名、攻略偏好留着。马上生效，不用重启"))
        pg.add(c4)
        pg.finish()
        return pg

    # ---------------------------------------------------------- 英特尔 NPU 加速
    def _card_npu(self):
        c = Card("NPU 加速", "npu")
        # 只有英特尔 Core Ultra 处理器有 NPU，大多数人用不上：默认收起，开着的时候自动展开
        self.btn_npu_more = QPushButton("▸ 展开（只有英特尔 Core Ultra 处理器的电脑用得上）")
        self.btn_npu_more.setProperty("kind", "ghost")
        self.btn_npu_more.setCursor(Qt.PointingHandCursor)
        self.btn_npu_more.setStyleSheet("text-align: left; padding: 2px 0;")
        self.btn_npu_more.clicked.connect(lambda: self._npu_expand(not self.npu_body.isVisible()))
        c.lay.addWidget(self.btn_npu_more)
        self.npu_body = QWidget()
        nb = QVBoxLayout(self.npu_body)
        nb.setContentsMargins(0, 0, 0, 0)
        nb.setSpacing(14)
        self.lbl_npu = QLabel("正在检测 NPU…")
        self.lbl_npu.setWordWrap(True)
        self.lbl_npu.setProperty("role", "hint")
        nb.addWidget(row("这台电脑", self.lbl_npu))
        self.t_npu_stt = Toggle(False)
        self.t_npu_stt.toggled.connect(lambda _: self._dirty_if_user())
        nb.addWidget(row("语音识别用 NPU", self.t_npu_stt, "听你说话的 SenseVoice 改在 NPU 上跑，照样听得出情绪。保存后陪伴程序会自动重启"))
        self.t_npu_guides = Toggle(False)
        self.t_npu_guides.toggled.connect(lambda _: self._dirty_if_user())
        nb.addWidget(row("攻略语义搜索", self.t_npu_guides, "按“意思”找攻略：换个说法问也能找到对的那段。有 NPU 跑 NPU，没有跑 CPU。保存后陪伴程序会自动重启"))
        br = QHBoxLayout()
        self.btn_npu_prep = QPushButton("准备模型")
        self.btn_npu_prep.clicked.connect(lambda: self._npu_prepare())
        br.addWidget(self.btn_npu_prep)
        br.addStretch(1)
        bw = QWidget()
        bw.setLayout(br)
        nb.addWidget(row("模型", bw, "下载或转换上面打开的几项（大模型选了“英特尔 NPU”也一起）要用的模型，几分钟到半小时。"
                                          "没装的 NPU 组件会自动装上，准备好的开关会自动打开。用不了时这些开关自动不起作用，照常用原来的方式"))
        self.npu_body.setVisible(False)
        c.lay.addWidget(self.npu_body)
        return c

    def _npu_expand(self, on: bool):
        self.npu_body.setVisible(on)
        self.btn_npu_more.setText("▾ 收起" if on else "▸ 展开（只有英特尔 Core Ultra 处理器的电脑用得上）")

    def _npu_refresh(self):
        def work():
            try:
                from .npu import summary

                msg = summary(self.store.get("npu", {}) or {})
            except Exception as e:  # noqa: BLE001
                msg = f"检测失败：{e}"
            try:
                QTimer.singleShot(0, self, lambda: self.lbl_npu.setText(msg))
            except RuntimeError:
                pass   # 设置页已经关了

        threading.Thread(target=work, daemon=True).start()

    def _open_ollama(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from .readiness import OLLAMA_URL

        QDesktopServices.openUrl(QUrl(OLLAMA_URL))

    def _npu_prepare(self, only: str = ""):
        """在后台跑 python -m spiritpal --npu-setup，把进度一行行显示在状态栏。"""
        which = [k for k, t in (("stt", self.t_npu_stt), ("guides", self.t_npu_guides)) if t.isChecked()]
        if self.seg_where.value() == "npu":
            which.append("llm")
        if only:
            which = [only]
            self.get_npu.set_busy(True)
            self.get_npu.lb.setText("正在准备 NPU 模型，进度看窗口底部（别关这个窗口）")
        arg = ",".join(which) or "tts,stt,guides"   # 一个都没开：把三项都准备好并打开（大模型要选了才准备）
        self.btn_npu_prep.setEnabled(False)
        self.btn_npu_prep.setText("准备中…")

        def work():
            import subprocess

            ok = False
            made = []   # 每个模型：True 新做的，False 本来就有
            try:
                from .npu import utf8_env

                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                proc = subprocess.Popen([sys.executable, "-m", "spiritpal", "--npu-setup", arg], cwd=str(self.store.app_dir),
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                        errors="replace", creationflags=flags, env=utf8_env())
                for line in proc.stdout:
                    line = line.strip()
                    if line:
                        log.info("准备 NPU 模型：%s", line)
                        if line.startswith("[✓]"):
                            made.append("不用重新下载" not in line)
                        QTimer.singleShot(0, self, lambda t=line: self._set_status(t[:120], warn=t.startswith("[✗]")))
                ok = proc.wait() == 0
            except Exception as e:  # noqa: BLE001
                QTimer.singleShot(0, self, lambda: self._set_status(f"准备模型失败：{e}", warn=True))

            def done():
                self.btn_npu_prep.setEnabled(True)
                self.btn_npu_prep.setText("准备模型")
                self.get_npu.set_busy(False)
                self._check_ready()
                changed = self._npu_sync_switches()
                if changed and self._restart_her():
                    self._set_status("NPU 准备好了 ✓  开关已打开，正在重启陪伴程序换上…")
                elif changed:
                    self._set_status("NPU 准备好了 ✓  开关已打开，点左边“运行”就用上")
                elif ok:
                    self._set_status("NPU 模型已经有了，不用重新下载 ✓" if made and not any(made) else "NPU 准备好了 ✓")
                self._npu_refresh()
            QTimer.singleShot(0, self, done)

        threading.Thread(target=work, daemon=True).start()

    def _npu_sync_switches(self) -> bool:
        """准备模型的后台命令会把开关写进 config.local.toml；这里同步到设置页，免得之后点“保存”又写回关着。
        返回有没有开关变了（变了要重启陪伴程序才换上）。"""
        try:
            from .settings_store import SettingsStore

            fresh = SettingsStore(self.store.app_dir)
        except Exception:  # noqa: BLE001
            return False
        changed = False
        for path, tog, on in (("stt.device", self.t_npu_stt, "npu"),
                              ("guides.semantic", self.t_npu_guides, True)):
            val = fresh.get(path)
            if val is None:
                continue
            if self.store.get(path) != val:
                changed = True
                self.store.set(path, val)
            tog.setChecked(val == on)
        return changed

    def _load_models(self, loud=False):
        """重新看哪些装好了（模型列表也在里面）。"""
        if loud:
            self._set_status("正在检查…")
            QTimer.singleShot(4000, self, lambda: self.status.text() == "正在检查…" and self._set_status(""))
        self._check_ready()

    # ---- 远程 AI 接口
    def _svc_key(self) -> str:
        return self.cb_svc.currentData() or "deepseek"

    def _mind_vis(self):
        remote = self.seg_where.value() == "remote"
        on_npu = self.seg_where.value() == "npu"
        off = hasattr(self, "t_nogpu") and self.t_nogpu.isChecked()   # 省显卡模式：模型设置都用不上
        for w in (self.seg_where, self.row_local, self.row_svc, self.row_url, self.row_key, self.row_rmodel):
            w.setEnabled(not off)
        self.row_local.setVisible(not remote and not on_npu)
        self.row_npu_llm.setVisible(on_npu)
        self.row_pull.setVisible(not remote and not on_npu and "Ollama" not in (getattr(self, "ready", None) or {}).get("brain", {}).get("local", ""))
        if on_npu and hasattr(self, "npu_body") and not getattr(self, "_loading", False):
            self._npu_expand(True)
        for w in (self.row_svc, self.row_url, self.row_key, self.row_rmodel):
            w.setVisible(remote)
        if remote:
            p = REMOTE_PRESETS[self._svc_key()]
            self.f_url.setPlaceholderText(p["base_url"] or "https://…/v1")
            env = p["key_env"]
            link = f"<a href='{p['key_url']}' style='color:{GOLD}'>去申请 Key</a>　" if p["key_url"] else ""
            self.lbl_keyurl.setText(f"{link}也可以不填这里，改设系统环境变量 {env}")

    def _svc_changed(self):
        if getattr(self, "_loading", False):
            return
        p = REMOTE_PRESETS[self._svc_key()]
        self._loading = True
        self.f_url.clear()   # 换服务商：地址回到默认
        self.cb_rmodel.clear()
        self.cb_rmodel.addItems(p["models"] or [""])
        self.cb_rmodel.setCurrentText(p["model"])
        self._loading = False
        self._mind_vis()
        self._dirty()

    def _toggle_key(self):
        show = self.f_key.echoMode() == QLineEdit.Password
        self.f_key.setEchoMode(QLineEdit.Normal if show else QLineEdit.Password)
        self.btn_eye.setText("隐藏" if show else "显示")

    def _remote_cfg(self) -> dict:
        cfg = dict(self.store.get("llm", {}) or {})
        cfg.update(provider=self._svc_key(), remote_base_url=self.f_url.text().strip(),
                   remote_model=self.cb_rmodel.currentText().strip(), api_key=self.f_key.text().strip())
        return cfg

    def _load_remote_models(self, loud=False):
        from .llm import resolve

        r = resolve(self._remote_cfg())
        cur = self.cb_rmodel.currentText()

        def work():
            names, err = [], None
            try:
                import httpx
                h = {"Authorization": f"Bearer {r['api_key']}"} if r["api_key"] else {}
                resp = httpx.get(f"{r['base']}/models", headers=h, timeout=8)
                resp.raise_for_status()
                names = sorted(m.get("id", "") for m in resp.json().get("data", []) if m.get("id"))
            except Exception as e:  # noqa: BLE001
                err = e.__class__.__name__
            QTimer.singleShot(0, self, lambda: self._remote_models_done(names, cur, loud, err))

        threading.Thread(target=work, daemon=True).start()

    def _remote_models_done(self, names, cur, loud, err):
        if names:
            self._loading = True
            self.cb_rmodel.clear()
            self.cb_rmodel.addItems(names)
            self.cb_rmodel.setCurrentText(cur)
            self._loading = False
        if loud:
            if names:
                self._set_status(f"拿到 {len(names)} 个模型")
            else:
                self._set_status(f"模型列表没拿到（{err or '服务商没提供列表'}），可以直接手动输入模型名", warn=True)

    def _test_remote(self):
        from .llm import LLM

        cfg = self._remote_cfg()
        self.btn_test.setEnabled(False)
        self.btn_test.setText("测试中…")

        def work():
            llm = LLM(cfg)
            msg = llm.check()
            if not msg:
                try:
                    reply = llm.complete([{"role": "user", "content": "用一句话打个招呼"}], max_tokens=30).strip()
                    msg = f"连上了 ✓ {llm.describe()}：{reply[:30]}"
                except Exception as e:  # noqa: BLE001
                    msg = f"连上了，但对话失败：{e}"
            QTimer.singleShot(0, self, lambda: self._test_done(msg))

        threading.Thread(target=work, daemon=True).start()

    def _test_done(self, msg):
        self.btn_test.setEnabled(True)
        self.btn_test.setText("测试连接")
        self._set_status(msg, warn="✓" not in msg)

    # ---------------------------------------------------------- 战斗与跟随
    def _page_combat(self):
        pg = Page("战斗与跟随", "Combat", "她平时飞在哪里、打架时怎么躲开你的视线。改动实时同步到游戏里。")
        c = Card("跟随", "follow")
        self.seg_mode = Segmented([("shoulder_right", "右肩"), ("shoulder_left", "左肩"), ("above", "头顶")], "shoulder_right")
        self.seg_mode.changed.connect(lambda k: self._game_set("Mode", k))
        c.lay.addWidget(row("位置", self.seg_mode, ""))
        self.s_side = LabeledSlider(30, 220, 110, 5, "{:.0f} cm")
        self.s_side.changed.connect(lambda v: self._game_set("SideOffset", int(v)))
        c.lay.addWidget(row("离你多远", self.s_side))
        self.s_height = LabeledSlider(20, 180, 60, 5, "{:.0f} cm")
        self.s_height.changed.connect(lambda v: self._game_set("HeightOffset", int(v)))
        c.lay.addWidget(row("飞多高", self.s_height))
        self.seg_idle = Segmented([("float", "飘在身边"), ("perch", "落在肩上"), ("orbit", "绕着你飞")], "float")
        self.seg_idle.changed.connect(lambda k: self._game_set("IdleStyle", k))
        c.lay.addWidget(row("你站着不动时", self.seg_idle, "飘在身边（默认）：停在你身侧偏后的地方轻轻浮动。落在肩上：站 7 秒后落到你肩上歇着，一动就起飞（人形角色会和主角穿模）。"))
        pg.add(c)

        c2 = Card("战斗中", "in combat")
        self.seg_combat = Segmented([("hide", "飞走"), ("dodge", "躲到一边")], "hide")
        self.seg_combat.changed.connect(lambda k: self._game_set("CombatMode", k))
        c2.lay.addWidget(row("战斗时", self.seg_combat, "飞走（默认）：一开打就飞开藏好，打完几秒再飞回来，不挡画面，话照说（右下角小圆头像）。躲到一边：飞到右上方、灯光变暗，还在画面里。"))
        self.seg_boss = Segmented([("hide", "躲进角落"), ("follow", "照常跟着")], "hide")
        self.seg_boss.changed.connect(lambda k: self._game_set("BossBehavior", k))
        c2.lay.addWidget(row("打 Boss 时", self.seg_boss, "躲进角落：游戏里的她先藏起来，只留桌面右下角的小圆头像说话，不挡 Boss。"))
        pg.add(c2)

        c3 = Card("头顶字幕", "subtitle")
        self.t_bubble = Toggle(True)
        self.t_bubble.toggled.connect(lambda v: self._game_set("ShowBubble", v))
        c3.lay.addWidget(row("说话气泡", self.t_bubble))
        self.s_font = LabeledSlider(14, 32, 20, 1, "{:.0f} 号")
        self.s_font.changed.connect(lambda v: self._game_set("BubbleFontSize", int(v)))
        c3.lay.addWidget(row("字号", self.s_font, "4K 屏建议 24 号以上"))
        pg.add(c3)
        pg.finish()
        return pg

    # ---------------------------------------------------------- 按键
    def _page_keys(self):
        pg = Page("按键", "Keys", "点一下按钮，再按你想用的键。")
        c = Card("说话", "talk")
        self.k_ptt = KeyCapture("`")
        self.k_ptt.changed.connect(lambda _: self._dirty())
        c.lay.addWidget(row("按住说话", self.k_ptt, "默认是 Esc 下面的 ` 键。鼠标侧键填 mouse_x1 / mouse_x2"))
        c.lay.addWidget(row("其他", QLabel("让她闭嘴、看一眼屏幕、吐槽开关、字幕和声音开关：右键右下角头像或托盘图标"), ""))
        pg.add(c)
        c2 = Card("游戏内", "in game")
        for k, d in (("F10", "显示 / 隐藏精灵"), ("Ctrl + Shift + F10", "写诊断日志")):
            v = QLabel(d)
            v.setProperty("role", "hint")
            kl = QLabel(k)
            kl.setStyleSheet(f"color: {GOLD}; font-family: Consolas, monospace;")
            w = QWidget()
            hl = QHBoxLayout(w)
            hl.setContentsMargins(0, 0, 0, 0)
            kl.setFixedWidth(170)
            hl.addWidget(kl)
            hl.addWidget(v, 1)
            c2.lay.addWidget(w)
        pg.add(c2)
        pg.finish()
        return pg

    # ---------------------------------------------------------- 关于
    def _page_about(self):
        pg = Page("关于", "About", "零伴 ZeroPal：给《影之刃零》做的 AI 飞行陪伴精灵。")
        c = Card("说明", "notes")
        rd = self.store.runtime_dir()
        lines = [
            ("版本", f"ZeroPal v{app_version()}"),
            ("角色文件夹", str(PERSONA_DIR)),
            ("程序设置", str(APP_DIR / "config.local.toml")),
            ("游戏实时设置", str(rd / "settings.txt") if rd else "没找到游戏目录（在 config.local.toml 的 [game] 里填 game_dir）"),
        ]
        for k, v in lines:
            l = QLabel(f"<span style='color:{MUTED}'>{k}</span><br><span style='color:{BONE}; font-family:Consolas'>{v}</span>")
            l.setTextInteractionFlags(Qt.TextSelectableByMouse)
            l.setWordWrap(True)
            c.lay.addWidget(l)
        note = QLabel("所有设置只保存“改过的部分”，原始文件不动；点底部“恢复默认”或删掉上面这些文件，就回到出厂设置。\n"
                      "自定义角色请只使用你有权使用的形象和声音。")
        note.setProperty("role", "hint")
        note.setWordWrap(True)
        c.lay.addWidget(note)
        pg.add(c)
        pg.finish()
        return pg

    # ---------------------------------------------------------- 数据 ↔ 界面
    def _load_into_ui(self):
        self._loading = True
        st, pd = self.store, self.pdata
        self._rebuild_persona_chips()
        self.f_name.setText(pd.get("name", ""))
        self.f_call.setCurrentText(pd.get("player_call", "大侠"))
        self.f_me.setCurrentText(pd.get("self_call", "") or "我")
        # 试听例句跟着角色走：用她自己的称呼和自称
        self.f_try.setText(f"{pd.get('player_call', '大侠')}，又躺下了？起来，{pd.get('self_call', '') or '我'}看着你打。")
        g = pd.get("greeting", {}) or {}
        self.seg_greet.set_value(g.get("mode", "ai"))
        self.f_greet.setText(g.get("text", ""))
        traits = pd.get("traits", []) or []
        for t, b in self.trait_btns.items():
            b.setChecked(t in traits)
        self.f_catch.setText(pd.get("catchphrase", ""))
        self.f_prompt.setPlainText((pd.get("system_prompt", "") or "").strip())
        # 原文件自带、或者手改过的人设 = 手写；按标签生成的会记 prompt_from_traits = true
        self._custom_prompt = not pd.get("prompt_from_traits", False)
        self._update_custom_note()
        look = pd.get("look", {}) or {}
        sid = look.get("skin")
        if sid:
            self.game["Skin"] = sid
        if "buddy" in look:   # 角色记着用哪个精细模型（"" = 用简单模型）；没记过就不动，照游戏现在的
            self.game["BuddyAsset"] = look["buddy"] or "none"
        self.f_avatar.setText((pd.get("avatar", {}) or {}).get("file", "avatar.svg"))
        cols = pd.get("colors", {}) or {}
        base = PALETTES["萤火"]
        for k in ("body", "wing", "accent"):
            self.preview.colors[k] = list(cols.get(k, base[k]))
        for k, gk in (("hair", "HairColor"), ("light", "LightColor")):
            self.preview.colors[k] = list(self.game.get(gk, GAME_DEFAULTS[gk]))
        g = self.game
        self.s_scale.set_value(g["Scale"])
        self.s_light.set_value(g["LightIntensity"])
        self.s_buddy_bright.set_value(g["BuddyBrightness"])
        self.s_buddy_contrast.set_value(g["BuddyContrast"])
        self.s_buddy_sat.set_value(g["BuddySaturation"])
        self.s_buddy_height.set_value(buddy_height_cm(g.get("BuddyScale", 1.0), g["Scale"]))
        self.preview.set(scale=g["Scale"], wing_amp=g["WingAmplitude"], light=g["LightIntensity"])
        self.seg_mode.set_value(g["Mode"])
        self.s_side.set_value(g["SideOffset"])
        self.s_height.set_value(g["HeightOffset"])
        self.seg_combat.set_value(g["CombatMode"])
        self.seg_boss.set_value(g.get("BossBehavior", "hide"))
        self.seg_idle.set_value(g.get("IdleStyle", "float"))
        self._reload_buddies()
        self._reload_skins()
        self.first_run = not (self.store.app_dir / "config.local.toml").exists()
        if self.first_run:
            self.status.setText("第一次来？先看看默认角色，不满意随时改；不想折腾直接点“保存”")
            self.status.setStyleSheet(f"color: {GOLD};")
        self.t_bubble.setChecked(bool(g["ShowBubble"]))
        self.s_font.set_value(g["BubbleFontSize"])

        voice = pd.get("voice", {}) or {}
        self.seg_tts.set_value(st.get("tts.engine", "kokoro"))
        self.cb_kokoro.setCurrentText(voice.get("kokoro_voice", "zf_001"))
        self.s_speed.set_value(voice.get("speed", 1.1))
        self.s_pitch.set_value(voice.get("pitch", 0))
        self.clone_audio = voice.get("clone_audio", "") or ""
        self.lb_clone.setText(Path(self.clone_audio).name if self.clone_audio else "还没有录音")
        self.f_clone_text.setText(voice.get("clone_text", "") or "")
        self.cb_consent.setChecked(bool(voice.get("clone_consent", False)))
        self._fill_gsv(voice.get("gsv_voice", "") or "")
        self.s_vol.set_value(st.get("tts.volume", 1.0))
        self._voice_vis()

        self.cb_model.clear()
        self.cb_model.addItem(st.get("llm.model", "qwen3.5:4b"), st.get("llm.model", "qwen3.5:4b"))
        prov = str(st.get("llm.provider", "ollama") or "ollama")
        if not is_remote(prov) and prov != "npu":
            self._local_provider = prov   # 切回本机时还原（ollama 或本机 openai 兼容服务）
        self.seg_where.set_value("remote" if is_remote(prov) else ("npu" if prov == "npu" else "local"))
        svc = prov if prov in REMOTE_PRESETS else "deepseek"
        self.cb_svc.setCurrentIndex(max(0, self.cb_svc.findData(svc)))
        p = REMOTE_PRESETS[svc]
        self.f_url.setText(st.get("llm.remote_base_url", "") or "")
        self.f_key.setText(st.get("llm.api_key", "") or "")
        self.cb_rmodel.clear()
        self.cb_rmodel.addItems(p["models"] or [""])
        self.cb_rmodel.setCurrentText(st.get("llm.remote_model", "") or p["model"])
        self._mind_vis()
        self.t_banter.setChecked(bool(st.get("banter.enabled", True)))
        self.s_chat.set_value(st.get("banter.chattiness", 1.0))
        self.s_gap.set_value(st.get("banter.min_gap_seconds", 12))
        self.s_quiet.set_value(st.get("banter.quiet_seconds", 20))
        self.s_roast.set_value(st.get("banter.roast", 0.7))
        self.t_urgent.setChecked(bool(st.get("banter.quick_urgent", True)))
        off = set(st.get("banter.off", []) or [])
        for key, t in self.t_events.items():
            t.setChecked(not (set(BANTER_GROUPS[key][2]) & off))
        self.t_tips.setChecked(bool(st.get("banter.auto_tips", True)))
        self.t_card.setChecked(bool(st.get("banter.report_card", True)))
        self.t_nogpu.setChecked(not bool(st.get("llm.enabled", True)))
        self.t_director.setChecked(bool(st.get("banter.director", False)))
        self.t_web.setChecked(bool(st.get("guides.web_search", True)))
        self.t_npu_stt.setChecked(st.get("stt.device", "cpu") == "npu")
        self.t_npu_guides.setChecked(bool(st.get("guides.semantic", False)))
        self._npu_expand(self.t_npu_stt.isChecked() or self.t_npu_guides.isChecked() or prov == "npu")
        self._npu_refresh()
        ov = "off" if not st.get("overlay.enabled", True) else (st.get("overlay.style", "round") or "round")
        self.cb_overlay.setCurrentIndex(max(0, self.cb_overlay.findData(ov)))

        hk = st.get("hotkeys", {}) or {}
        self.k_ptt.value = hk.get("push_to_talk", "`")
        self.k_ptt._refresh()
        from .quick import quick_values
        q = quick_values(st.cfg)
        self.t_qsub.setChecked(q["subtitles"])
        self.t_qvoice.setChecked(q["voice"])
        self._loading = False
        self._refresh_live()
        self._load_models()

    def _collect_persona(self):
        pl = self.plocal
        name = self.f_name.text().strip()
        if name:
            pl["name"] = name
        pl["player_call"] = self.f_call.currentText().strip() or "大侠"
        pl["self_call"] = self.f_me.currentText().strip() or "我"
        # 角色自己写的标签（设置页没有的，比如奶蛙的“老江湖”）：人设还是手写的就留着，别一保存就丢
        picked = self._checked_traits()
        old = (self.pdata.get("traits") or []) if self._custom_prompt else []
        kept = [t for t in old if t in picked or t not in self.trait_btns]
        pl["traits"] = kept + [t for t in picked if t not in kept]
        pl["catchphrase"] = self.f_catch.text().strip()
        pl["greeting"] = {"mode": self.seg_greet.value(), "text": self.f_greet.text().strip()}
        pl["prompt_from_traits"] = not self._custom_prompt
        prompt = self.f_prompt.toPlainText().strip()
        if prompt and prompt != (self.pdata.get("system_prompt", "") or "").strip():
            pl["system_prompt"] = prompt
        if self.f_avatar.text():
            pl.setdefault("avatar", {})["file"] = self.f_avatar.text()
        _, voice = self._voice_cfg()
        pl.setdefault("voice", {}).update({k: voice[k] for k in ("kokoro_voice", "speed", "pitch",
                                                                   "clone_audio", "clone_text", "clone_consent",
                                                                   "gsv_voice")})

    def _collect_app(self):
        st = self.store
        st.set("persona.name", self.pkey)
        st.set("llm.model", self._model_name())
        if self.seg_where.value() == "remote":
            st.set("llm.provider", self._svc_key())
        elif self.seg_where.value() == "npu":
            st.set("llm.provider", "npu")
        else:
            st.set("llm.provider", getattr(self, "_local_provider", "ollama"))
        st.set("llm.remote_base_url", self.f_url.text().strip())
        st.set("llm.remote_model", self.cb_rmodel.currentText().strip())
        st.set("llm.api_key", self.f_key.text().strip())
        st.set("tts.engine", self.seg_tts.value())
        st.set("tts.volume", round(self.s_vol.value(), 2))
        st.set("banter.enabled", self.t_banter.isChecked())
        st.set("banter.chattiness", round(self.s_chat.value(), 2))
        st.set("banter.min_gap_seconds", int(self.s_gap.value()))
        st.set("banter.quiet_seconds", int(self.s_quiet.value()))
        st.set("banter.roast", round(self.s_roast.value(), 2))
        st.set("banter.quick_urgent", self.t_urgent.isChecked())
        st.set("banter.off", sorted(e for key, t in self.t_events.items() if not t.isChecked() for e in BANTER_GROUPS[key][2]))
        st.set("banter.auto_tips", self.t_tips.isChecked())
        st.set("banter.report_card", self.t_card.isChecked())
        st.set("llm.enabled", not self.t_nogpu.isChecked())
        st.set("banter.director", self.t_director.isChecked())
        if self.t_director.isChecked() and not st.get("banter.director_until", 0) > time.time():
            # 导演模式只管 6 小时：录完视频忘了关，第二天她就会一直话痨（实测：6 分钟说了 33 句）
            st.set("banter.director_until", int(time.time() + 6 * 3600))
        st.set("guides.web_search", self.t_web.isChecked())
        # NPU 开关：关掉时只把 npu 改回 cpu，原来手动设的 cuda 之类不动
        if st.get("tts.kokoro.device") == "npu":   # NPU 念台词试过后删了（音质太差），旧设置改回 CPU
            st.set("tts.kokoro.device", "cpu")
        for path, t in (("stt.device", self.t_npu_stt),):
            if t.isChecked():
                st.set(path, "npu")
            elif st.get(path, "cpu") == "npu":
                st.set(path, "cpu")
        st.set("guides.semantic", self.t_npu_guides.isChecked())
        ov = self.cb_overlay.currentData()
        st.set("overlay.enabled", ov != "off")
        if ov != "off":
            st.set("overlay.style", ov)
            # 换样式时头像大小跟着换成合适的默认值
            if ov == "round" and int(st.get("overlay.size", 84) or 84) > 140:
                st.set("overlay.size", 84)
            elif ov == "full" and int(st.get("overlay.size", 220) or 220) < 160:
                st.set("overlay.size", 220)
        st.set("quick.subtitles", self.t_qsub.isChecked())
        st.set("quick.voice", self.t_qvoice.isChecked())
        st.set("hotkeys.push_to_talk", self.k_ptt.value)

    # ---------------------------------------------------------- 游戏实时设置
    def _buddy_height_show(self):
        # “大小”改了，模型身高跟着变：只更新显示，不回写 BuddyScale
        sl = getattr(self, "s_buddy_height", None)
        if sl is None:
            return
        sl.s.blockSignals(True)
        sl.set_value(buddy_height_cm(self.game.get("BuddyScale", 1.0), self.game.get("Scale", 1.0)))
        sl.s.blockSignals(False)

    def _buddy_height_changed(self, cm):
        if self.s_buddy_height.s.isSliderDown():
            return   # 拖动中不发，松手再发（每改一次游戏里都要重建模型）
        self._buddy_height_commit()

    def _buddy_height_commit(self):
        cm = self.s_buddy_height.value()
        scale = float(self.game.get("Scale", GAME_DEFAULTS["Scale"]) or 1.0)
        self._game_set("BuddyScale", round(buddy_scale_for_height(cm, scale), 3))

    def _game_set(self, key, value):
        if getattr(self, "_loading", False):
            return
        self.game[key] = value
        self._queue_game()

    def _queue_game(self):
        if not getattr(self, "_loading", False):
            self._game_timer.start(250)

    def _write_game(self):
        cols = dict(self.pdata.get("colors", {}) or {})
        cols.update(self.plocal.get("colors", {}) or {})
        try:
            p = self.store.save_game(self.game, cols, self.f_name.text().strip() or None)
        except OSError as e:
            self._set_status(f"写入游戏设置失败：{e}", warn=True)
            return
        if p:
            if not self.restart_needed:
                self._set_status(f"已同步到游戏 · {time.strftime('%H:%M:%S')}")
        else:
            self._set_status("没找到游戏目录，游戏内设置没法同步（在 config.local.toml 的 [game] 里填 game_dir）", warn=True)

    # ---------------------------------------------------------- 保存 / 恢复
    def _save(self):
        hk_before = copy.deepcopy(self.store.get("hotkeys", {}) or {})
        stt_before = copy.deepcopy(self.store.get("stt", {}) or {})
        sem_before = bool(self.store.get("guides.semantic", False))
        why = self._blocker()
        if why:
            self._set_status(f"还没保存：{why}", warn=True)
            return
        try:
            self._collect_persona()
            self._collect_app()
            self.store.save_persona_local(self.pkey, self.plocal)
            self.store.save_app()
            self._write_game()
        except Exception as e:  # noqa: BLE001
            self._set_status(f"保存失败：{e}", warn=True)
            return
        self.restart_needed = False
        self._pix_cache = {}
        self._rebuild_persona_chips()
        need_restart = ((self.store.get("hotkeys", {}) or {}) != hk_before or (self.store.get("stt", {}) or {}) != stt_before
                        or bool(self.store.get("guides.semantic", False)) != sem_before)
        if need_restart and self._restart_her():
            self._set_status("已保存 ✓  这项要重启才生效，正在重启陪伴程序…")
        elif need_restart:
            self._set_status("已保存 ✓  点左边“运行”就用上")
        else:
            self._set_status("已保存 ✓  换声音、换大模型要准备一会儿，好了会在头像旁边提示，这之前先用原来的")

    def _reset(self):
        self.store.reset_persona(self.pkey)
        self.pdata, self.plocal = self.store.load_persona_data(self.pkey)
        self.game = dict(GAME_DEFAULTS)
        self._load_into_ui()
        self._write_game()
        self._dirty()
        self._set_status("已恢复默认外观和角色设置；点“保存”确认", warn=True)


SINGLE_NAME = "SpiritPalSettings"   # 控制窗口只开一个（实测：游戏里连点两下开了两个，显存本来就紧，游戏崩了）


def _wake_existing(name: str = SINGLE_NAME) -> bool:
    """已经有一个设置页开着：叫它跳到最前面，返回 True。"""
    from PySide6.QtNetwork import QLocalSocket

    s = QLocalSocket()
    s.connectToServer(name)
    if not s.waitForConnected(300):
        return False
    s.write(b"show")
    s.waitForBytesWritten(300)
    s.disconnectFromServer()
    return True


def _serve_single(w, name: str = SINGLE_NAME):
    from PySide6.QtNetwork import QLocalServer

    srv = QLocalServer(w)
    if not srv.listen(name):
        QLocalServer.removeServer(name)   # 上次没正常退出留下的
        srv.listen(name)

    def come_up():
        c = srv.nextPendingConnection()
        if c:
            c.close()
        if not w.isVisible() and hasattr(w, "reopen"):
            w.reopen()
        w.showNormal()
        w.raise_()
        w.activateWindow()
    srv.newConnection.connect(come_up)
    w._single_srv = srv


def main():
    if sys.platform == "win32":   # 任务栏上用自己的图标，不和别的 Python 程序混在一起
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ifai-rd.ZeroPal")
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("零伴")
    if _wake_existing():   # 已经开着一个，叫它到前面就行
        sys.exit(0)
    w = SettingsWindow()
    _serve_single(w)
    w.power.watch()
    w.show()
    w.raise_()
    w.activateWindow()
    if "--screenshot" in sys.argv:
        idx = sys.argv.index("--screenshot")
        out = sys.argv[idx + 1]
        page = int(sys.argv[idx + 2]) if len(sys.argv) > idx + 2 else 0
        w.nav.button(page).setChecked(True)
        w.stack.setCurrentIndex(page)

        def shot():
            img = w.grab()
            img.save(out)
            app.quit()
        QTimer.singleShot(900, shot)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
