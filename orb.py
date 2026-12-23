"""
CHASE as a small orb that floats above everything else.

Asleep it is a dim bead in the corner. "Hey Chase" makes it light up and grow,
with the words beside it in a bubble; when the conversation is over it shrinks
back. Neither window ever takes the keyboard away from what you are doing.

    click         wake it, send it back to sleep, or cut an answer short
    drag          move it; it remembers where
    double-click  open the large window
    right-click   everything else
"""
from __future__ import annotations

import math
import time

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF, QRadialGradient
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

from ui import C, _f, qcol

_BOX    = 132               # the window; the light around the orb needs the room
_ASLEEP = 17.0              # radius
_AWAKE  = 40.0
_LINGER = 5.0               # seconds the bubble stays once CHASE is asleep again

_FLOATING = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
             | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)


def _glass(col: QColor, alpha: float) -> QColor:
    c = QColor(col)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


class _Floating(QWidget):
    def __init__(self):
        super().__init__(None, _FLOATING)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


class Bubble(_Floating):
    """What was heard, what CHASE says, and the question when it needs a yes."""

    def __init__(self, win):
        super().__init__()
        self._win, self._showing = win, None
        self._small, self._large = QLabel(), QLabel()
        self._small.setFont(_f(8))
        self._large.setFont(_f(10))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 11, 16, 12)
        lay.setSpacing(4)
        for label in (self._small, self._large):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            lay.addWidget(label)

        self._buttons = QWidget()
        row = QHBoxLayout(self._buttons)
        row.setContentsMargins(0, 6, 0, 0)
        row.setSpacing(8)
        self._yes, self._no, self._more = QPushButton("Confirm"), QPushButton("Cancel"), QPushButton("Show details")
        for button, action in ((self._yes, lambda: win._on_confirm_answered(True)),
                               (self._no, lambda: win._on_confirm_answered(False)), (self._more, win.come_forward)):
            button.setFixedHeight(32)
            button.setFont(_f(8, True))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(action)
            row.addWidget(button)
        lay.addWidget(self._buttons)

    def show_text(self, small: str, colour: str, large: str, ask: bool, more: bool) -> None:
        now = (small, colour, large, ask, more, C.PRI)
        if now == self._showing:
            return
        self._showing = now
        if len(large) > 330:                    # the rest is in the large window
            large = large[:330].rsplit(" ", 1)[0] + "…"
        for label, text, col in ((self._small, small, colour), (self._large, large, C.WHITE)):
            label.setText(text)
            label.setStyleSheet(f"color: {col}; background: transparent;")
            label.setVisible(bool(text))
            wide = label.fontMetrics().horizontalAdvance(text) + 4
            label.setFixedWidth(min(300, wide) if not large else 300 if len(large) > 40 or ask or more
                                else min(300, max(120, self._large.fontMetrics().horizontalAdvance(large) + 4)))
        plain = (f"QPushButton {{ background: {C.PANEL2}; color: {C.TEXT}; border: 1px solid {C.BORDER_B};"
                 f" border-radius: 5px; padding: 0 12px; }} QPushButton:hover {{ color: {C.WHITE}; }}")
        self._yes.setStyleSheet(f"QPushButton {{ background: {C.ACC2}; color: {C.BG}; border: 1px solid {C.ACC2};"
                                f" border-radius: 5px; padding: 0 12px; }}"
                                f" QPushButton:hover {{ border-color: {C.WHITE}; }}")
        for button, on in ((self._yes, ask), (self._no, ask), (self._more, more and not ask)):
            button.setVisible(on)
            if button is not self._yes:
                button.setStyleSheet(plain)
        self._buttons.setVisible(ask or more)
        self.layout().activate()
        self.adjustSize()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(_glass(qcol(C.PANEL), 0.95))
        p.setPen(QPen(qcol(C.ACC2 if self._yes.isVisible() else C.BORDER_B), 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        p.end()


class Orb(_Floating):
    def __init__(self, win):
        super().__init__()
        self._win, self._hud = win, win.hud
        self._bubble = Bubble(win)
        self._r      = _ASLEEP
        self._state  = ""
        self._until  = 0.0                  # the bubble stays up until then
        self._press: QPoint | None = None
        self._moved  = False
        self.setFixedSize(_BOX, _BOX)
        self.setWindowTitle(win._assistant_name)
        self.setAccessibleName(f"{win._assistant_name}, the floating orb")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._to_saved_place()
        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self._tick)
        win.seen.connect(self._window_seen)

    # ── where it is ──────────────────────────────────────────────────────────

    def _to_saved_place(self) -> None:
        from memory.config_manager import load_api_keys
        try:
            x, y = map(int, load_api_keys()["orb_at"])
        except (KeyError, TypeError, ValueError):
            area = QApplication.primaryScreen().availableGeometry()
            x, y = area.right() - 56, area.bottom() - 56
        self._centre_on(QPoint(x, y))

    def _centre_on(self, at: QPoint) -> None:
        """Always reachable, also when a screen has since been unplugged."""
        screen = QApplication.screenAt(at) or QApplication.primaryScreen()
        area, m = screen.availableGeometry(), int(_AWAKE) + 8
        self.move(max(area.left() + m, min(area.right() - m, at.x())) - _BOX // 2,
                  max(area.top() + m, min(area.bottom() - m, at.y())) - _BOX // 2)

    def _centre(self) -> QPoint:
        return self.pos() + QPoint(_BOX // 2, _BOX // 2)

    def _place_bubble(self) -> None:
        at, b = self._centre(), self._bubble
        area  = (QApplication.screenAt(at) or QApplication.primaryScreen()).availableGeometry()
        gap   = int(_AWAKE) + 16
        x = at.x() - gap - b.width() if at.x() > area.center().x() else at.x() + gap
        y = max(area.top() + 8, min(area.bottom() - b.height() - 8, at.y() - b.height() // 2))
        b.move(x, y)

    # ── staying up to date ───────────────────────────────────────────────────

    def _window_seen(self, seen: bool) -> None:
        """The orb and the large window take turns."""
        if seen:
            self._tmr.stop()
            self._bubble.hide()
            self.hide()
        else:
            self._tmr.start(33)
            self.show()

    def _tick(self) -> None:
        hud, now = self._hud, time.monotonic()
        state = "MUTED" if hud.muted else hud.state
        lit   = state not in ("SLEEPING", "MUTED")
        new, was = state != self._state, self._state
        self._state = state
        if new and was == "SLEEPING" and state == "LISTENING":
            hud.set_words("you", "")            # called: the last exchange is over
            hud.set_words("step", "")
            self._win.unseen = False
        if lit or self._win.asked:
            self._until = max(self._until, now + _LINGER)
        self._until = max(self._until, hud._words_at + _LINGER if hud._words["ai"] else 0)

        if now < self._until or self._win.asked:
            self._fill_bubble()
            self._place_bubble()
            self._bubble.show()
        else:
            self._bubble.hide()

        target  = _AWAKE if lit or self._win.asked else _ASLEEP
        growing = abs(target - self._r) > 0.2
        self._r = self._r + (target - self._r) * 0.22 if growing else target
        # Asleep it is a still picture, so it costs nothing to leave on all day.
        pace = 33 if lit or growing or self._win.asked else 200
        if self._tmr.interval() != pace:
            self._tmr.setInterval(pace)
        if new or pace == 33:
            self.update()

    def _fill_bubble(self) -> None:
        words, (state, colour) = self._hud._words, self._hud._state_look()
        if self._win.asked:
            title, detail = self._win.asked
            self._bubble.show_text("Shall I go ahead?", C.ACC2, f"{title}\n{detail}".strip(), True, False)
        elif words["step"]:
            self._bubble.show_text(words["step"], C.ACC2, words["ai"], False, False)
        elif words["you"]:
            self._bubble.show_text(words["you"], C.TEXT_DIM, words["ai"], False, self._win.unseen)
        else:
            self._bubble.show_text("" if words["ai"] else state, colour.name(), words["ai"], False, self._win.unseen)

    # ── drawing ──────────────────────────────────────────────────────────────

    def paintEvent(self, _):
        hud, r = self._hud, self._r
        wake   = (r - _ASLEEP) / (_AWAKE - _ASLEEP)       # 0 asleep, 1 awake
        amp, t = (0.0 if hud.muted else hud._amp_disp), hud._core_phase
        main   = qcol(C.MUTED_C if hud.muted else C.PRI)
        accent = qcol(C.ACC2) if self._win.asked else hud._state_look()[1]
        c = QPointF(_BOX / 2, _BOX / 2)

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)

        if wake > 0.02:                                   # the light it throws
            reach = min(_BOX / 2, r * (1.42 + 0.2 * amp))
            halo  = QRadialGradient(c, reach)
            halo.setColorAt(r / reach * 0.9, _glass(main, (0.30 + 0.35 * amp) * wake))
            halo.setColorAt(1.0, _glass(main, 0.0))
            p.setBrush(QBrush(halo))
            p.drawEllipse(c, reach, reach)

        p.setBrush(_glass(qcol(C.BG), 0.93))              # dark glass
        p.drawEllipse(c, r, r)
        core = QRadialGradient(c, r * 0.96)
        hot  = (0.45 + 0.45 * wake) * (0.4 if hud.muted else 1.0)
        for at, a in ((0.0, hot + 0.3 * amp), (0.35, hot * 0.6), (0.75, hot * 0.14), (1.0, 0.0)):
            core.setColorAt(at, _glass(main, a))
        p.setBrush(QBrush(core))
        p.drawEllipse(c, r, r)

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_glass(main, 0.45 + 0.25 * wake), 1.2))
        p.drawEllipse(c, r - 0.6, r - 0.6)

        if wake > 0.3:
            # The voice: a line around the core that the sound bends.
            ring = QPolygonF()
            for i in range(73):
                a = math.radians(i * 5)
                bend = math.sin(a * 5 + t * 3.1) * math.sin(a * 3 - t * 2.3)
                d = r * (0.46 + 0.05 * amp + 0.20 * amp * bend)
                ring.append(QPointF(c.x() + d * math.cos(a), c.y() + d * math.sin(a)))
            p.setPen(QPen(_glass(qcol(C.WHITE), wake * (0.35 + 0.6 * min(1.0, amp * 2))), 1.6))
            p.drawPolyline(ring)
            # What it is doing: slow while it listens, fast while it thinks.
            rad = r * 0.78
            pen = QPen(_glass(accent, wake * 0.95), 2.4)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            for k in range(3):
                p.drawArc(QRectF(c.x() - rad, c.y() - rad, rad * 2, rad * 2),
                          int((-t * 40 + k * 120) * 16) % 5760, 78 * 16)
        elif hud.muted:
            d = r * 0.5
            p.setPen(QPen(qcol(C.TEXT), 2))
            p.drawLine(QPointF(c.x() - d, c.y() + d), QPointF(c.x() + d, c.y() - d))
        p.end()

    # ── the mouse ────────────────────────────────────────────────────────────

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press, self._moved = e.globalPosition().toPoint() - self._centre(), False

    def mouseMoveEvent(self, e):
        if self._press is None:
            return
        at = e.globalPosition().toPoint() - self._press
        if self._moved or (at - self._centre()).manhattanLength() > 6:
            self._moved = True
            self._centre_on(at)

    def mouseReleaseEvent(self, e):
        if self._press is None or e.button() != Qt.MouseButton.LeftButton:
            return
        self._press = None
        if self._moved:
            from memory.config_manager import _patch_config
            _patch_config(orb_at=[self._centre().x(), self._centre().y()])
        elif self._hud.state in ("SPEAKING", "THINKING"):
            self._win._do_interrupt()
        elif self._hud.muted:
            self._win._toggle_mute()
        elif self._win.on_wake_manual:
            self._win.on_wake_manual()

    def mouseDoubleClickEvent(self, e):
        self._press = None
        self._win.come_forward()

    def contextMenuEvent(self, e):
        menu = QMenu()
        menu.setFont(_f(9))
        menu.setStyleSheet(f"""
            QMenu {{ background: {C.PANEL}; color: {C.TEXT}; border: 1px solid {C.BORDER_B}; padding: 5px; }}
            QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 4px; }}
            QMenu::item:selected {{ background: {C.PANEL2}; color: {C.WHITE}; }}
        """)
        menu.addAction("Open the large window", self._win.come_forward)
        menu.addAction("Unmute" if self._hud.muted else "Mute", self._win._toggle_mute)
        menu.addSeparator()
        menu.addAction(f"Quit {self._win._assistant_name}", QApplication.quit)
        menu.exec(e.globalPos())
