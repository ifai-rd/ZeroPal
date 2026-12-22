"""桌面悬浮立绘 + 字幕 + 托盘菜单（PySide6）。
窗口置顶、透明、鼠标穿透，游戏用“无边框窗口”模式时会显示在游戏画面上。"""
from __future__ import annotations

import math
import random
import re
import time
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget


def _variant(svg: str, show: set[str], hide: set[str]) -> bytes:
    def repl(m):
        gid = m.group(1)
        rest = re.sub(r'\s*style="display:none"', "", m.group(2))
        if gid in hide:
            return f'<g id="{gid}" style="display:none"{rest}>'
        return f'<g id="{gid}"{rest}>'

    ids = show | hide
    pattern = r'<g id="(' + "|".join(map(re.escape, ids)) + r')"([^>]*)>'
    return re.sub(pattern, repl, svg).encode("utf-8")


class UiBus(QObject):
    """工作线程 → 界面线程 的信号。"""
    sig_subtitle = Signal(str, float)
    sig_speaking = Signal(bool)
    sig_status = Signal(str)
    sig_notice = Signal(str)       # 头像旁边浮出来几秒的提示，比如“声音换好了”
    sig_listening = Signal(bool)
    sig_user = Signal(str)
    sig_level = Signal(float)
    sig_call = Signal(object)
    sig_link = Signal(str, str)   # 查不到攻略时给的搜索入口：(标题, 网址)

    def __init__(self):
        super().__init__()
        self.sig_call.connect(lambda fn: fn(), Qt.QueuedConnection)

    def call_soon(self, fn):
        """从任意线程把函数切到界面线程执行。"""
        self.sig_call.emit(fn)

    # 给其它模块用的普通方法（线程安全）
    def subtitle(self, text, secs): self.sig_subtitle.emit(text, float(secs))
    def speaking(self, on): self.sig_speaking.emit(bool(on))
    def status(self, text): self.sig_status.emit(text)
    def notice(self, text): self.sig_notice.emit(text)
    def listening(self, on): self.sig_listening.emit(bool(on))
    def user_text(self, text): self.sig_user.emit(text)
    def level(self, v): self.sig_level.emit(float(v))
    def offer_link(self, title, url): self.sig_link.emit(str(title), str(url))


class AvatarWindow(QWidget):
    def __init__(self, persona, cfg: dict, bus: UiBus, state_fn=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.cfg = cfg
        self.persona = persona
        # round：右下角小圆头像，说话时旁边冒字幕（默认，不挡画面）；full：老的大立绘
        self.style = cfg.get("style", "round")
        self.size_px = int(cfg.get("size", 84 if self.style == "round" else 220))
        self.idle_opacity = float(cfg.get("idle_opacity", 0.55))
        self.setWindowOpacity(float(cfg.get("opacity", 0.96)))
        av = persona.get("avatar", default={}) or {}
        # 圆头像只露脸：脸在立绘里的位置（横、竖都按宽度的比例），人设里 [avatar] face = [0.5, 0.45, 0.33] 可改
        self.face = [float(x) for x in (av.get("face") or [0.5, 0.45, 0.33])][:3]
        self.bubble_color = QColor(av.get("bubble_color", "#1b1b24"))
        self.text_color = QColor(av.get("text_color", "#fff3dc"))
        self.accent = QColor(av.get("accent_color", "#ffd36b"))
        self.load_avatar(persona.dir / av.get("file", "avatar.svg"))

        self.sub_text, self.sub_until = "", 0.0
        self.user_line, self.user_until = "", 0.0
        self.status_text = ""
        self.speaking = False
        self.listening = False
        self.mouth_level = 0.0
        self.blink_until, self.next_blink = 0.0, time.time() + 3
        self.t0 = time.time()
        self.hop = 0.0
        self.show_subtitles = True          # 头像字幕（快捷菜单可关）
        self.open_mic = False               # 一直听：头像外圈呼吸光
        self.toast_text, self.toast_until = "", 0.0

        if self.style == "round":
            self.resize(460, self.size_px + 190)  # 上面留给字幕气泡；窗口透明、点不到，大一点不碍事
        else:
            w = max(self.size_px + 160, 380)
            self.resize(w, int(self.size_px * 1.2) + 150)
        self.last_active = time.time()
        # 过场动画、暂停时整个藏起来：state_fn 返回游戏状态（state.json），半秒看一次
        self.state_fn = state_fn
        self.in_cutscene, self._cut_check = False, 0.0
        self._place()
        self.hit = None   # 圆头像上能右键的小窗口（见 attach_menu）

        bus.sig_subtitle.connect(self.on_subtitle)
        bus.sig_speaking.connect(self.on_speaking)
        bus.sig_status.connect(lambda s: setattr(self, "status_text", s))
        bus.sig_notice.connect(lambda s: self.toast(s, 5))
        bus.sig_listening.connect(self.on_listening)
        bus.sig_user.connect(self.on_user)
        bus.sig_level.connect(lambda v: setattr(self, "mouth_level", v))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.start(33)

    def load_avatar(self, path: Path):
        self.renderers = {}
        if path.suffix.lower() == ".svg" and path.exists():
            src = path.read_text(encoding="utf-8")
            for eyes in ("eyes_open", "eyes_closed"):
                for mouth in ("mouth_closed", "mouth_open", "mouth_smile"):
                    show = {eyes, mouth}
                    hide = {"eyes_open", "eyes_closed", "mouth_closed", "mouth_open", "mouth_smile"} - show
                    self.renderers[(eyes, mouth)] = QSvgRenderer(_variant(src, show, hide))
            self.pixmap = None
        else:
            self.pixmap = QPixmap(str(path)) if path.exists() else None

    def toast(self, text: str, secs: float = 1.2):
        """头像旁边浮出一句小提示，比如“头顶对话框：关”。"""
        self.toast_text, self.toast_until = text, time.time() + secs
        self.last_active = time.time()

    def circle_rect(self) -> QRectF:
        """圆头像在屏幕上的位置（只有 round 样式有）。"""
        R = self.size_px / 2
        cx, cy = self.width() - R * 1.5, self.height() - R * 1.5
        return QRectF(self.x() + cx - R, self.y() + cy - R, 2 * R, 2 * R)

    def attach_menu(self, on_menu):
        """让圆头像能右键：在它上面盖一个同样大小、几乎透明的小窗口接鼠标，
        大窗口（字幕气泡那片）照旧点穿，不挡游戏。"""
        if self.style != "round":
            return
        self.hit = AvatarHit(on_menu)
        self._sync_hit()

    def _sync_hit(self):
        if not self.hit:
            return
        r = self.circle_rect().toRect()
        if self.hit.geometry() != r:
            self.hit.setGeometry(r)
        want = self.isVisible() and not self.in_cutscene
        if self.hit.isVisible() != want:
            self.hit.setVisible(want)

    def setVisible(self, on):  # noqa: N802 - Qt 命名
        super().setVisible(on)
        if self.hit:
            self._sync_hit()

    def _place(self):
        scr = QApplication.primaryScreen().availableGeometry()
        mx, my = int(self.cfg.get("margin_x", 40)), int(self.cfg.get("margin_y", 120))
        a = self.cfg.get("anchor", "right_bottom")
        x = scr.right() - self.width() - mx if "right" in a else scr.left() + mx
        y = scr.bottom() - self.height() - my if "bottom" in a else scr.top() + my
        self.move(x, y)

    # ---------------------------------------------------------------- 事件
    def on_subtitle(self, text, secs):
        self.sub_text, self.sub_until = text, time.time() + secs
        self.last_active = time.time()
        self.hop = 1.0

    def on_speaking(self, on):
        self.speaking = on
        self.last_active = time.time()

    def on_listening(self, on):
        self.listening = on

    def on_user(self, text):
        self.user_line, self.user_until = text, time.time() + 6

    # ---------------------------------------------------------------- 绘制
    def _face(self, now: float, t: float) -> tuple[str, str]:
        if now > self.next_blink:
            self.blink_until = now + 0.12
            self.next_blink = now + random.uniform(2.5, 6)
        eyes = "eyes_closed" if now < self.blink_until else "eyes_open"
        if self.speaking:
            mouth = "mouth_open" if (self.mouth_level > 0.02 or (int(t * 8) % 2 == 0 and self.mouth_level == 0)) else "mouth_closed"
        else:
            mouth = "mouth_smile" if now < self.sub_until else "mouth_closed"
        return eyes, mouth

    def _draw_avatar(self, p: QPainter, target: QRectF, eyes: str, mouth: str):
        if self.renderers:
            r = self.renderers.get((eyes, mouth)) or next(iter(self.renderers.values()))
            r.render(p, target)
        elif self.pixmap:
            p.drawPixmap(target.toRect(), self.pixmap)

    def _bubble(self, p: QPainter, text: str, right: float, bottom: float, max_w: float):
        """字幕气泡：右下角对齐到 (right, bottom)，往左上长。"""
        p.setFont(QFont("Microsoft YaHei UI", 12, QFont.DemiBold))
        br = p.boundingRect(QRectF(0, 0, max_w - 28, 400), Qt.TextWordWrap, text)
        w, h = br.width() + 28, br.height() + 20
        bubble = QRectF(right - w, bottom - h, w, h)
        path = QPainterPath()
        path.addRoundedRect(bubble, 14, 14)
        bc = QColor(self.bubble_color)
        bc.setAlphaF(0.86)
        p.fillPath(path, bc)
        p.setPen(self.accent)
        p.drawPath(path)
        p.setPen(self.text_color)
        p.drawText(bubble.adjusted(14, 10, -14, -10), Qt.TextWordWrap, text)

    def _paint_round(self, p: QPainter, now: float, t: float):
        W, H, S = self.width(), self.height(), self.size_px
        R = S / 2
        active = (self.speaking or self.listening or self.open_mic or now < self.sub_until
                  or now - self.last_active < 6)
        p.setOpacity(1.0 if active else self.idle_opacity)
        bob = -math.sin((1 - self.hop) * math.pi) * 6 if self.hop > 0 else 0
        self.hop = max(0.0, self.hop - 0.06)
        cx, cy = W - R * 1.5, H - R * 1.5 + bob  # 留出外圈光晕的位置
        # 说话时外圈一闪一闪
        pulse = (0.5 + 0.5 * math.sin(t * 8)) if self.speaking else 0
        if self.speaking or self.listening:
            g = QRadialGradient(QPointF(cx, cy), R * 1.5)
            c = QColor(self.accent)
            c.setAlphaF(0.25 + 0.3 * pulse)
            g.setColorAt(0.6, c)
            c2 = QColor(self.accent)
            c2.setAlphaF(0)
            g.setColorAt(1, c2)
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(QPointF(cx, cy), R * 1.5, R * 1.5)
        elif self.open_mic:
            # 一直听：慢慢呼吸的外圈，告诉玩家她在听
            br = 0.5 + 0.5 * math.sin(t * 2.2)
            ring = QPen(QColor(120, 220, 255, int(90 + 120 * br)))
            ring.setWidthF(3 + 2 * br)
            p.setPen(ring)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), R + 4 + 3 * br, R + 4 + 3 * br)
        # 底色 + 只露脸的头像
        p.setPen(Qt.NoPen)
        bg = QColor(self.bubble_color)
        bg.setAlphaF(0.9)
        p.setBrush(bg)
        p.drawEllipse(QPointF(cx, cy), R, R)
        fx, fy, fr = self.face
        full_w = R / fr
        target = QRectF(cx - fx * full_w, cy - fy * full_w, full_w, full_w * 1.2)
        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, cy), R - 2, R - 2)
        p.save()
        p.setClipPath(clip)
        self._draw_avatar(p, target, *self._face(now, t))
        p.restore()
        pen = QPen(self.accent)
        pen.setWidthF(2.5 + 1.5 * pulse)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx, cy), R - 1, R - 1)
        p.setOpacity(1.0)
        # 头像上方：状态、玩家刚说的话、字幕
        bottom = cy - R - 8
        if self.toast_text and now < self.toast_until:
            p.setFont(QFont("Microsoft YaHei UI", 10, QFont.DemiBold))
            tw = p.fontMetrics().horizontalAdvance(self.toast_text) + 20
            box = QRectF(cx - R - 10 - tw, cy - 13, tw, 26)
            path = QPainterPath()
            path.addRoundedRect(box, 13, 13)
            bc = QColor(self.bubble_color)
            bc.setAlphaF(0.92)
            p.fillPath(path, bc)
            p.setPen(self.accent)
            p.drawPath(path)
            p.drawText(box, Qt.AlignCenter, self.toast_text)
        elif self.show_subtitles and self.sub_text and now < self.sub_until:
            self._bubble(p, self.sub_text, W - 4, bottom, W - 8)
        st = "● 正在听…" if self.listening else ""
        if self.user_line and now < self.user_until:
            st = "你：" + self.user_line[:24]
        if st and not (self.toast_text and now < self.toast_until):
            p.setFont(QFont("Microsoft YaHei UI", 10))
            p.setPen(self.accent if self.listening else QColor(200, 220, 255, 230))
            p.drawText(QRectF(0, cy - 10, W - S - 18, 20), Qt.AlignRight | Qt.AlignVCenter, st)

    def _cutscene_now(self, now: float) -> bool:
        if self.state_fn and now >= self._cut_check:
            self._cut_check = now + 0.5
            try:
                s = self.state_fn() or {}
                self.in_cutscene = bool(s.get("cutscene") or s.get("hiddenReason") in
                                        ("cinematic", "viewtarget", "player_hidden", "paused", "input_locked"))
            except Exception:  # noqa: BLE001
                self.in_cutscene = False
        return self.in_cutscene

    def paintEvent(self, _):
        now = time.time()
        self._sync_hit()
        if self._cutscene_now(now) and not (self.speaking or self.listening):
            return  # 窗口透明，什么都不画 = 藏起来；玩家按键跟她说话时照样显示
        if self.style == "round":
            t = now - self.t0
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            self._paint_round(p, now, t)
            p.end()
            return
        t = now - self.t0
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        W = self.width()
        S = self.size_px
        bob = math.sin(t * 2 * math.pi * 0.55) * 6
        if self.hop > 0:
            bob -= math.sin((1 - self.hop) * math.pi) * 12
            self.hop = max(0.0, self.hop - 0.06)
        ax = (W - S) / 2
        ay = 20 + bob

        # 光晕（说话/听的时候更亮）
        glow = 0.35 + 0.15 * math.sin(t * 2) + (0.25 if self.speaking else 0) + (0.2 if self.listening else 0)
        g = QRadialGradient(QPointF(W / 2, ay + S * 0.62), S * 0.75)
        c = QColor(self.accent)
        c.setAlphaF(min(0.6, glow * 0.5))
        g.setColorAt(0, c)
        c2 = QColor(self.accent)
        c2.setAlphaF(0)
        g.setColorAt(1, c2)
        p.setBrush(g)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(W / 2, ay + S * 0.62), S * 0.75, S * 0.75)

        # 眨眼
        if now > self.next_blink:
            self.blink_until = now + 0.12
            self.next_blink = now + random.uniform(2.5, 6)
        eyes = "eyes_closed" if now < self.blink_until else "eyes_open"
        if self.speaking:
            mouth = "mouth_open" if (self.mouth_level > 0.02 or (int(t * 8) % 2 == 0 and self.mouth_level == 0)) else "mouth_closed"
        else:
            mouth = "mouth_smile" if now < self.sub_until else "mouth_closed"
        target = QRectF(ax, ay, S, S * 1.2)
        if self.renderers:
            r = self.renderers.get((eyes, mouth)) or next(iter(self.renderers.values()))
            r.render(p, target)
        elif self.pixmap:
            p.drawPixmap(target.toRect(), self.pixmap)

        y = ay + S * 1.2 + 6
        # 状态（🎤 / 思考中）
        st = "● 正在听…" if self.listening else self.status_text
        if st:
            p.setFont(QFont("Microsoft YaHei UI", 10))
            p.setPen(self.accent)
            p.drawText(QRectF(0, y, W, 20), Qt.AlignHCenter, st)
            y += 22
        # 玩家刚说的话
        if self.user_line and now < self.user_until:
            p.setFont(QFont("Microsoft YaHei UI", 10))
            p.setPen(QColor(200, 220, 255, 220))
            p.drawText(QRectF(10, y, W - 20, 20), Qt.AlignHCenter | Qt.TextSingleLine, "你：" + self.user_line[:30])
            y += 22
        # 字幕气泡
        if self.show_subtitles and self.sub_text and now < self.sub_until:
            p.setFont(QFont("Microsoft YaHei UI", 12, QFont.DemiBold))
            box = QRectF(12, y, W - 24, 200)
            br = p.boundingRect(box.adjusted(14, 10, -14, -10), Qt.TextWordWrap | Qt.AlignHCenter, self.sub_text)
            bubble = QRectF(12, y, W - 24, br.height() + 22)
            path = QPainterPath()
            path.addRoundedRect(bubble, 14, 14)
            bc = QColor(self.bubble_color)
            bc.setAlphaF(0.86)
            p.fillPath(path, bc)
            p.setPen(self.accent)
            p.drawPath(path)
            p.setPen(self.text_color)
            p.drawText(bubble.adjusted(14, 10, -14, -10), Qt.TextWordWrap | Qt.AlignHCenter, self.sub_text)
        p.end()


class AvatarHit(QWidget):
    """盖在圆头像上的小窗口：右键（或左键）弹快捷菜单。
    画一层几乎看不见的底色，Windows 才会把鼠标交给它。"""

    def __init__(self, on_menu):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("右键：快捷开关")
        self.on_menu = on_menu

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 1))
        p.drawEllipse(QRectF(self.rect()))
        p.end()

    def mousePressEvent(self, e):
        if e.button() in (Qt.RightButton, Qt.LeftButton):
            self.on_menu(e.globalPosition().toPoint())


def build_quick_menu(menu: QMenu, values: dict, on_set, extra: dict | None = None) -> QMenu:
    """快捷开关菜单（右键头像和托盘共用）。values 是当前值，on_set(key, value) 改一项。"""
    from .quick import CHATTY_NAMES, SPEED_NAMES

    menu.clear()

    def check(label, key):
        a = QAction(label, menu)
        a.setCheckable(True)
        a.setChecked(bool(values.get(key)))
        a.triggered.connect(lambda on, k=key: on_set(k, bool(on)))
        menu.addAction(a)

    def choice(title, key, names):
        sub = menu.addMenu(f"{title}：{names.get(values.get(key), '')}")
        for k, n in names.items():
            a = QAction(n, sub)
            a.setCheckable(True)
            a.setChecked(values.get(key) == k)
            a.triggered.connect(lambda _=False, kk=k: on_set(key, kk))
            sub.addAction(a)

    check("头顶对话框（游戏里头上的字）", "bubble")
    check("头像字幕", "subtitles")
    check("说话声音（关了也照样出字）", "voice")
    choice("语速", "speed", SPEED_NAMES)
    choice("话多少", "chatty", CHATTY_NAMES)
    check("显示头像", "avatar")
    for label, fn in (extra or {}).items():
        if label.startswith("-"):
            menu.addSeparator()
            continue
        a = QAction(label, menu)
        a.triggered.connect(fn)
        menu.addAction(a)
    return menu


def make_tray(app, persona, actions: dict, on_show=None) -> QSystemTrayIcon:
    """on_show(menu)：每次打开菜单前重建（快捷开关要显示当前状态）。"""
    icon_path = persona.dir / (persona.get("avatar", "file", default="avatar.svg"))
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    if icon_path.suffix == ".svg" and icon_path.exists():
        r = QSvgRenderer(str(icon_path))
        pp = QPainter(pm)
        r.render(pp, QRectF(4, 0, 56, 64))
        pp.end()
    tray = QSystemTrayIcon(QIcon(pm), app)
    tray.setToolTip(f"零伴 ZeroPal · {persona.name}")
    menu = QMenu()
    for label, fn in actions.items():
        if label == "-":
            menu.addSeparator()
            continue
        a = QAction(label, menu)
        a.triggered.connect(fn)
        menu.addAction(a)
    if on_show:
        menu.aboutToShow.connect(lambda: on_show(menu))
    tray.setContextMenu(menu)
    tray._menu = menu  # 防止被回收
    tray.show()
    return tray
