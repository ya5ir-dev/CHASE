"""
How the cockpit looks: its frame, its panels and the centrepiece of each mode.

Only drawing lives here; ui.py and orb.py decide what is shown and when. Every
function takes ui.C, the live palette, so a change of colour needs nothing more.
The layout is inspired by ITACHI (github.com/techgptoffical/ITACHI, MIT licence);
the drawings are CHASE's own.
"""
from __future__ import annotations

import math

from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen,
                         QPolygonF, QRadialGradient, QTransform)

from core.modes import MODES

_FLAT = Qt.PenCapStyle.FlatCap
_NONE = Qt.PenStyle.NoPen
_HOLLOW = Qt.BrushStyle.NoBrush


def glass(col, a: float) -> QColor:
    c = QColor(col)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def _pen(col, a: float, w: float) -> QPen:
    pen = QPen(glass(col, a), w)
    pen.setCapStyle(_FLAT)
    return pen


def cut(box: QRectF, c: float) -> QPolygonF:
    """A rectangle with its corners cut off."""
    l, t, r, b = box.left(), box.top(), box.right(), box.bottom()
    return QPolygonF([QPointF(*q) for q in ((l + c, t), (r - c, t), (r, t + c), (r, b - c),
                                            (r - c, b), (l + c, b), (l, b - c), (l, t + c))])


def _lamp(p: QPainter, C, x0: float, y0: float, x1: float, y1: float, w: float = 4, spill: float = 0) -> None:
    """A bar of light, and what it throws on the wall."""
    if spill:
        c = QPointF((x0 + x1) / 2, (y0 + y1) / 2)
        g = QRadialGradient(c, spill)
        g.setColorAt(0, glass(C.PRI, 0.42))
        g.setColorAt(0.45, glass(C.PRI, 0.12))
        g.setColorAt(1, glass(C.PRI, 0))
        p.setPen(_NONE)
        p.setBrush(QBrush(g))
        p.drawEllipse(c, spill, spill)
        p.setBrush(_HOLLOW)
    line = QLineF(x0, y0, x1, y1)
    for wide, a in ((w * 3.2, 0.16), (w * 1.8, 0.30)):
        p.setPen(_pen(C.PRI, a, wide))
        p.drawLine(line)
    p.setPen(_pen(_pale(C), 0.95, w))
    p.drawLine(line)


def _pale(C) -> QColor:
    """The accent, nearly white-hot."""
    a, b = QColor(C.PRI), QColor(C.WHITE)
    return QColor(*((x + 2 * y) // 3 for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


def plate(p: QPainter, C, box: QRectF, c: float = 12, title: bool = False) -> None:
    shape = cut(box, c)
    fill = QLinearGradient(box.topLeft(), box.bottomLeft())
    fill.setColorAt(0, glass(C.PRI_GHO, 0.92))
    fill.setColorAt(0.35, glass(C.PANEL, 0.92))
    fill.setColorAt(1, glass(C.DARK, 0.92))
    p.setPen(_NONE)
    p.setBrush(QBrush(fill))
    p.drawPolygon(shape)
    p.setBrush(_HOLLOW)
    for w, a in ((7, 0.06), (3.6, 0.13), (1.3, 0.62)):
        p.setPen(QPen(glass(C.PRI, a), w))
        p.drawPolygon(shape)
    pts = [shape.at(i) for i in range(8)]           # the cuts catch the light
    p.setPen(QPen(_pale(C), 1.8))
    p.drawLines([QLineF(pts[i], pts[(i + 1) % 8]) for i in (1, 3, 5, 7)])
    if title:
        x, y = box.left() + 16, box.top() + 36
        p.setPen(_pen(C.PRI, 0.22, 1))
        p.drawLine(QLineF(x, y, box.right() - 16, y))
        _lamp(p, C, x, y, x + 40, y, 2.2)


def frame(p: QPainter, C, w: int, h: int) -> None:
    """Everything behind the panels."""
    p.fillRect(0, 0, w, h, QColor(C.BG))
    p.setBrush(_HOLLOW)
    outer = QRectF(7, 7, w - 14, h - 14)
    for box, c, strokes in ((outer, 34, ((9, 0.07), (4, 0.18), (1.6, 0.80))),
                            (outer.adjusted(6, 6, -6, -6), 32, ((1, 0.28),))):
        for wide, a in strokes:
            p.setPen(QPen(glass(C.PRI, a), wide))
            p.drawPolygon(cut(box, c))
    _lamp(p, C, w / 2 - 95, h - 7, w / 2 + 95, h - 7, 5, 120)
    for m in (1, -1):
        X = lambda x: x if m == 1 else w - x
        _lamp(p, C, X(w * .11), h - 7, X(w * .11 + 110), h - 7, 4, 80)
        _lamp(p, C, X(w * .11 + 122), h - 7, X(w * .11 + 142), h - 7, 3)
        _lamp(p, C, X(64), 7, X(150), 7, 4, 80)
        _lamp(p, C, X(160), 7, X(180), 7, 3)
        for y in (.30, .62):
            _lamp(p, C, X(7), h * y, X(7), h * y + 34, 4)
        for k in range(3):                          # light through the lower corners
            d = 13 + k * 9
            _lamp(p, C, X(10), h - 34 - d, X(34 + d), h - 10, 2.6 - k * .7)


def clock(p: QPainter, C, font, w: int, h: int, name: str, time_: str, date: str) -> None:
    """The plate at the top: who this is, and what time it is."""
    half = 118
    cx = w / 2
    lip = QPolygonF([QPointF(cx - half - 22, 4), QPointF(cx + half + 22, 4),
                     QPointF(cx + half + 4, 21), QPointF(cx - half - 4, 21)])
    p.setPen(QPen(glass(C.PRI, 0.5), 1))
    p.setBrush(QColor(C.DARK))
    p.drawPolygon(lip)
    plate(p, C, QRectF(cx - half, 20, half * 2, h - 23), 13)
    mid = Qt.AlignmentFlag.AlignCenter
    f = font(11, True)
    f.setLetterSpacing(f.SpacingType.PercentageSpacing, 116)
    p.setFont(f)
    p.setPen(QColor(C.WHITE))
    name = p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, half * 2 - 60)
    p.drawText(QRectF(cx - half, 4, half * 2, 17), mid, name)
    side = p.fontMetrics().horizontalAdvance(name) / 2 + 12
    for m in (1, -1):
        if half - side > 14:
            _lamp(p, C, cx + m * side, 12.5, cx + m * half, 12.5, 2)
    p.setFont(font(27))
    p.setPen(QColor(C.WHITE))
    p.drawText(QRectF(cx - half, 22, half * 2, 34), mid, time_)
    p.setFont(font(12.5))
    p.setPen(QColor(C.TEXT))
    p.drawText(QRectF(cx - half, 54, half * 2, 18), mid, date)


# ── side panels ───────────────────────────────────────────────────────────────

def lean(box: QRectF, amount: float) -> QTransform:
    """Turns a panel towards the middle, like a screen in a cockpit: its right
    edge moves away, or with a negative amount its left one."""
    l, t, r, b = box.left(), box.top(), box.right(), box.bottom()
    right, left = max(0, amount), max(0, -amount)
    way = QTransform()
    QTransform.quadToQuad(QPolygonF([QPointF(l, t), QPointF(r, t), QPointF(r, b), QPointF(l, b)]),
                          QPolygonF([QPointF(l, t + left), QPointF(r, t + right), QPointF(r, b - right * .5),
                                     QPointF(l, b - left * .5)]), way)
    return way


def heading(p: QPainter, C, font, box: QRectF, text: str, note: str = "") -> None:
    row = QRectF(box.left() + 16, box.top() + 8, box.width() - 32, 24)
    p.setFont(font(12.5, True))
    p.setPen(QColor(C.WHITE))
    p.drawText(row, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
    p.setFont(font(12))
    p.setPen(QColor(C.TEXT_MED))
    p.drawText(row, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, note)


def loads(p: QPainter, C, font, box: QRectF, rows, foot) -> None:
    """rows: (name, 0..1 or below 0 when unknown, reading)."""
    plate(p, C, box, title=True)
    heading(p, C, font, box, "SYSTEM STATUS")
    x0, x1, y = box.left() + 16, box.right() - 16, box.top() + 44
    left, right = (Qt.AlignmentFlag.AlignVCenter | s for s in (Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignRight))
    for name, level, reading in rows:
        full = level > 0.92
        p.setFont(font(13))
        p.setPen(QColor(C.TEXT))
        p.drawText(QRectF(x0, y, x1 - x0, 18), left, name)
        p.setPen(QColor(C.ACC2 if full else C.WHITE))
        p.drawText(QRectF(x0, y, x1 - x0, 18), right, reading)
        step, n = 7.0, int((x1 - x0) // 7)
        on = round(max(0.0, level) * n)
        for i in range(n):
            tip = i >= on - 3
            col = glass(C.PRI, 0.13) if i >= on else QColor(C.ACC2) if full else _pale(C) if tip else glass(C.PRI, 0.9)
            p.fillRect(QRectF(x0 + i * step, y + 20, 5, 5.5), col)
        y += 33
    p.setPen(_pen(C.PRI, 0.22, 1))
    p.drawLine(QLineF(x0, y + 1, x1, y + 1))
    p.setFont(font(12))
    p.setPen(QColor(C.TEXT_MED))
    p.drawText(QRectF(x0, y + 4, x1 - x0, 18), left, foot[0])
    p.drawText(QRectF(x0, y + 4, x1 - x0, 18), right, foot[1])


def lines(p: QPainter, C, font, box: QRectF, rows) -> None:
    for i, (when, what) in enumerate(rows):
        row = QRectF(box.left() + 16, box.top() + 43 + i * 22, box.width() - 32, 20)
        p.setFont(font(13, True))
        p.setPen(QColor(C.PRI))
        p.drawText(row, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, when)
        if when:
            row.setLeft(row.left() + p.fontMetrics().horizontalAdvance(when) + 10)
        p.setFont(font(13))
        p.setPen(QColor(C.TEXT if when else C.TEXT_MED))
        p.drawText(row, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(what, Qt.TextElideMode.ElideRight, int(row.width())))


def cores(p: QPainter, C, font, box: QRectF, history) -> None:
    """One column for each processor thread; behind it, the seconds before."""
    n = len(history[0]) if history else 0
    plate(p, C, box, title=True)
    heading(p, C, font, box, "PROCESSOR CORES", f"{n} threads" if n else "")
    p.setFont(font(11.5))
    p.setPen(QColor(C.TEXT_DIM))
    p.drawText(QRectF(box.left() + 16, box.bottom() - 25, box.width() - 32, 18), Qt.AlignmentFlag.AlignLeft,
               "Height is load, depth is the last seconds")
    if not n:
        return
    room = QRectF(box.left() + 22, box.top() + 48, box.width() - 44, box.height() - 82)
    deep = 7
    cw = room.width() * 0.72 / n
    dx, dy = room.width() * 0.28 / deep, room.height() * 0.42 / deep
    tall = room.height() * 0.56
    at = lambda i, k, h=0.0: QPointF(room.left() + i * cw + k * dx, room.bottom() - k * dy - h)
    p.setPen(_pen(C.PRI, 0.20, 1))
    p.drawLines([QLineF(at(0, k), at(n, k)) for k in range(deep + 1)]
                + [QLineF(at(i, 0), at(i, deep)) for i in range(0, n + 1, max(1, n // 8))])
    p.setFont(font(10.5))
    for part in (0.5, 1.0):                         # the back wall: how high full load is
        p.setPen(_pen(C.PRI, 0.20, 1))
        p.drawLine(QLineF(at(0, deep, tall * part), at(n, deep, tall * part)))
        p.setPen(QColor(C.TEXT_DIM))
        p.drawText(at(0, deep, tall * part) + QPointF(-34, 4), f"{part:.0%}")
    for k in range(min(deep, len(history)) - 1, -1, -1):
        fade = 1 - 0.11 * k
        for i, load in enumerate(history[k]):
            h = 3 + tall * load / 100
            a, b, z = i + 0.14, i + 0.80, k + 0.62
            face = QPolygonF([at(a, k), at(b, k), at(b, k, h), at(a, k, h)])
            g = QLinearGradient(at(a, k, h), at(a, k))
            g.setColorAt(0, glass(C.PRI, 0.80 * fade))
            g.setColorAt(1, glass(C.PRI, 0.22 * fade))
            p.setPen(_NONE)
            p.setBrush(glass(C.PRI_DIM, 0.55 * fade))
            p.drawPolygon(QPolygonF([at(b, k), at(b, z), at(b, z, h), at(b, k, h)]))
            p.setBrush(QBrush(g))
            p.drawPolygon(face)
            p.setBrush(glass(_pale(C), 0.85 * fade))
            p.drawPolygon(QPolygonF([at(a, k, h), at(b, k, h), at(b, z, h), at(a, z, h)]))
    p.setBrush(_HOLLOW)


def voice(p: QPainter, C, font, box: QRectF, state: str, colour, hint: str, levels) -> None:
    """The moving part of the voice panel; its plate is drawn with the others."""
    x, y = box.left() + 40, box.top() + 68
    p.setBrush(_HOLLOW)
    for w, a in ((6, 0.16), (2, 0.95)):
        p.setPen(QPen(glass(colour, a), w))
        p.drawEllipse(QPointF(x, y), 20, 20)
    p.setPen(QPen(QColor(C.WHITE), 1.8))
    p.drawRoundedRect(QRectF(x - 3.5, y - 10, 7, 12), 3.5, 3.5)
    p.drawArc(QRectF(x - 7, y - 7, 14, 13), 180 * 16, 180 * 16)
    p.drawLine(QLineF(x, y + 6, x, y + 10))
    x0, n = x + 34, len(levels)
    step = (box.right() - 18 - x0) / max(1, n)
    p.setPen(QPen(glass(colour, 0.9), max(1.5, step * 0.5)))
    p.drawLines([QLineF(x0 + i * step, y - 1 - v * 17, x0 + i * step, y + 1 + v * 17) for i, v in enumerate(levels)])
    row = QRectF(box.left() + 16, box.top() + 96, box.width() - 32, 20)
    p.setFont(font(14, True))
    p.setPen(QColor(C.WHITE))
    p.drawText(row, Qt.AlignmentFlag.AlignLeft, state)
    p.setFont(font(12))
    p.setPen(QColor(C.TEXT_DIM))
    p.drawText(row.translated(0, 20), Qt.AlignmentFlag.AlignLeft,
               p.fontMetrics().elidedText(hint, Qt.TextElideMode.ElideRight, int(row.width())))


# ── the dock ──────────────────────────────────────────────────────────────────

def _icon(p: QPainter, name: str, x: float, y: float) -> None:
    line = lambda *q: p.drawLine(QLineF(*q))
    if name == "mic":
        p.drawRoundedRect(QRectF(x - 3, y - 8, 6, 10), 3, 3)
        p.drawArc(QRectF(x - 6, y - 5, 12, 11), 180 * 16, 180 * 16)
        line(x, y + 6, x, y + 9)
    elif name == "stop":
        p.drawRoundedRect(QRectF(x - 5.5, y - 5.5, 11, 11), 1.5, 1.5)
    elif name == "sliders":
        for dy, knob in ((-5, 3), (0, -3), (5, 1)):
            line(x - 8, y + dy, x + knob - 2, y + dy)
            line(x + knob + 2, y + dy, x + 8, y + dy)
            p.drawEllipse(QPointF(x + knob, y + dy), 2, 2)
    elif name == "gear":
        p.drawEllipse(QPointF(x, y), 5.5, 5.5)
        p.drawEllipse(QPointF(x, y), 1.8, 1.8)
        for i in range(8):
            a = math.tau * i / 8
            line(x + 6 * math.cos(a), y + 6 * math.sin(a), x + 8.5 * math.cos(a), y + 8.5 * math.sin(a))
    elif name == "orb":
        p.drawEllipse(QPointF(x, y), 3, 3)
        for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            p.drawPolyline(QPolygonF([QPointF(x + sx * 5, y + sy * 9), QPointF(x + sx * 5, y + sy * 5),
                                      QPointF(x + sx * 9, y + sy * 5)]))


def instrument(p: QPainter, C, font, box: QRectF, label: str, icon: str, lit: bool, hot: bool) -> None:
    c, r = QPointF(box.center().x(), box.top() + 22), 18.0
    own = QColor(MODES[icon]["colour"]) if icon in MODES else QColor(C.PRI)
    p.setPen(QPen(glass(own, 0.95 if lit or hot else 0.45), 1.6 if lit else 1.2))
    p.setBrush(glass(own, 0.24 if lit else 0.14 if hot else 0.05))
    p.drawEllipse(c, r, r)
    p.setBrush(_HOLLOW)
    if icon in MODES:
        emblem(p, icon, c, 14, 7.3, 0, False, own, own, QColor(C.WHITE), 1.0 if lit or hot else 0.6)
    else:
        p.setPen(QPen(QColor(C.WHITE if lit or hot else C.TEXT), 1.5))
        _icon(p, icon, c.x(), c.y())
    p.setFont(font(12, lit))
    p.setPen(QColor(C.WHITE if lit or hot else C.TEXT_MED))
    p.drawText(QRectF(box.left(), box.top() + 41, box.width(), 17), Qt.AlignmentFlag.AlignCenter, label)
    if lit:
        p.setPen(_pen(own, 0.95, 2))
        p.drawLine(QLineF(c.x() - 13, box.bottom() - 1.5, c.x() + 13, box.bottom() - 1.5))


# ── the centrepiece ───────────────────────────────────────────────────────────

def _spot(c: QPointF, d: float, a: float) -> QPointF:
    return QPointF(c.x() + d * math.cos(a), c.y() + d * math.sin(a))


def _arc(p: QPainter, c: QPointF, d: float, start: float, span: float, col, a: float, w: float,
         glow: bool = False) -> None:
    """Degrees, clockwise from the right."""
    box = QRectF(c.x() - d, c.y() - d, d * 2, d * 2)
    for wide, k in (((w * 3.4, 0.16), (w, 1.0)) if glow else ((w, 1.0),)):
        p.setPen(_pen(col, a * k, wide))
        p.drawArc(box, int(-start * 16) % 5760, int(-span * 16))


def _bloom(p: QPainter, c: QPointF, d: float, stops) -> None:
    g = QRadialGradient(c, d)
    for at, col, a in stops:
        g.setColorAt(at, glass(col, a))
    p.setPen(_NONE)
    p.setBrush(QBrush(g))
    p.drawEllipse(c, d, d)
    p.setBrush(_HOLLOW)


def emblem(p: QPainter, mode: str, c: QPointF, r: float, t: float, amp: float, busy: bool,
           main, accent, white, light: float = 1.0) -> None:
    """The heart of the dial, and all of the orb."""
    {"friday": _gyroscope, "ultron": _shard}.get(mode, _reactor)(p, c, r, t, amp, busy, main, accent, white, light)


def _reactor(p, c, r, t, amp, busy, main, accent, white, k) -> None:
    """Jarvis: ten coils around a white-hot core."""
    _bloom(p, c, r, ((0, main, (.55 + .3 * amp) * k), (.5, main, .20 * k), (1, main, 0)))
    n = 10
    p.setPen(_NONE)
    for i in range(n):
        a = math.tau * i / n + t * 0.06
        lit = .50 + .5 * amp + (.5 * max(0, math.cos(a - t * 1.6)) if busy else .10 * math.sin(t * 1.3 + i))
        p.setBrush(glass(accent if busy else main, lit * k))
        half = math.pi / n * 0.74
        p.drawPolygon(QPolygonF([_spot(c, r * .86, a - half), _spot(c, r * .90, a), _spot(c, r * .86, a + half),
                                 _spot(c, r * .60, a + half * .82), _spot(c, r * .60, a - half * .82)]))
    p.setBrush(_HOLLOW)
    _arc(p, c, r * .97, 0, 360, main, .75 * k, max(1, r * .02))
    _arc(p, c, r * .53, 0, 360, white, .75 * k, max(1, r * .022), True)
    for i in range(3):
        _arc(p, c, r * .45, -t * 30 + i * 120, 62, accent, .9 * k, max(1, r * .03))
    _bloom(p, c, r * (.40 + .12 * amp), ((0, white, k), (.42, white, .85 * k), (.62, main, .55 * k), (1, main, 0)))


def _gyroscope(p, c, r, t, amp, busy, main, accent, white, k) -> None:
    """Friday: three rings in orbit around a warm light."""
    _bloom(p, c, r * 1.0, ((0, main, (.50 + .3 * amp) * k), (.45, main, .16 * k), (1, main, 0)))
    turn = t * (0.55 if not busy else 0.8)
    for ring in range(3):
        size  = r * (.96 - .15 * ring)
        tilt  = 1.05 + .25 * math.sin(t * .23 + ring * 2)
        about = turn * (1, -1.25, .8)[ring] + ring * 2.1
        ca, sa, ct, st = math.cos(about), math.sin(about), math.cos(tilt), math.sin(tilt)

        def at(u):
            x, y = math.cos(u) * size, math.sin(u) * size
            return QPointF(c.x() + x * ca - y * ct * sa, c.y() + x * sa + y * ct * ca), y * st

        front, back = QPainterPath(), QPainterPath()
        for path, start in ((front, 0.0), (back, math.pi)):         # y > 0 is the near half
            path.moveTo(at(start)[0])
            for i in range(1, 25):
                path.lineTo(at(start + math.pi * i / 24)[0])
        col, w = accent if busy and ring == 1 else main, max(1.0, r * (.034 - .006 * ring))
        p.setPen(_pen(col, .30 * k, w * .8))
        p.drawPath(back)
        for wide, a in ((w * 3.2, .15), (w, .95)):
            p.setPen(_pen(col, a * k, wide))
            p.drawPath(front)
        bead, near = at(t * (1.7, -1.3, 2.1)[ring] + ring)
        _bloom(p, bead, r * .11, ((0, white, (1 if near > 0 else .45) * k), (.35, main, .6 * k), (1, main, 0)))
    _bloom(p, c, r * (.38 + .16 * amp), ((0, white, k), (.35, white, .75 * k), (.6, main, .5 * k), (1, main, 0)))


_G = (1 + 5 ** .5) / 2
_CORNERS = [(x, y, z) for a in (-1, 1) for b in (-_G, _G) for x, y, z in ((0, a, b), (a, b, 0), (b, 0, a))]
_EDGES = [(i, j) for i in range(12) for j in range(i)
          if abs(sum((a - b) ** 2 for a, b in zip(_CORNERS[i], _CORNERS[j])) - 4) < .01]


def _shard(p, c, r, t, amp, busy, main, accent, white, k) -> None:
    """Ultron: a crystal cage turning around something that is awake."""
    _bloom(p, c, r, ((0, main, (.60 + .3 * amp) * k), (.4, main, .22 * k), (1, main, 0)))
    for size, way, col, a, w in ((.94 + .05 * amp, 1, main, .95, .022), (.46 + .10 * amp, -1.7, accent if busy else white, .85, .018)):
        u, v = t * .42 * way, t * .27 * way + .5
        cu, su, cv, sv = math.cos(u), math.sin(u), math.cos(v), math.sin(v)
        spots = []
        for x, y, z in _CORNERS:
            x, z = x * cu - z * su, x * su + z * cu
            y, z = y * cv - z * sv, y * sv + z * cv
            far = 1 + z * .10
            spots.append((QPointF(c.x() + x * r * size * far / 2.1, c.y() + y * r * size * far / 2.1), z))
        near = [QLineF(spots[i][0], spots[j][0]) for i, j in _EDGES if spots[i][1] + spots[j][1] > 0]
        rear = [QLineF(spots[i][0], spots[j][0]) for i, j in _EDGES if spots[i][1] + spots[j][1] <= 0]
        w = max(1.0, r * w)
        p.setPen(_pen(col, a * .30 * k, w * .8))
        p.drawLines(rear)
        for wide, b in ((w * 3.4, .14), (w, 1)):
            p.setPen(_pen(col, a * b * k, wide))
            p.drawLines(near)
        if size > .6 and r > 60:
            p.setPen(_NONE)
            p.setBrush(glass(white, .95 * k))
            for spot, z in spots:
                if z > 0:
                    p.drawEllipse(spot, r * .020, r * .020)
            p.setBrush(_HOLLOW)
    _bloom(p, c, r * (.24 + .14 * amp), ((0, white, k), (.35, white, .8 * k), (.55, main, .7 * k), (1, main, 0)))


def dial(p: QPainter, mode: str, c: QPointF, r: float, t: float, amp: float, busy: bool, second: float,
         main, accent, white, k: float = 1.0) -> float:
    """The rings. Returns the radius left for the emblem. The outer scale counts
    the seconds; the ring around the emblem moves with the voice."""
    p.setBrush(_HOLLOW)
    thin = max(1.0, r * .0045)
    _bloom(p, c, r * .92, ((0, main, .20 * k), (.6, main, .07 * k), (1, main, 0)))
    lit = second / 60
    if mode == "ultron":
        for i in range(60):
            a, on = math.tau * i / 60 - math.pi / 2, i / 60 <= lit
            tall = .94 if i % 5 == 0 else .905
            p.setPen(_NONE)
            p.setBrush(glass(main, (.95 if on else .26) * k))
            p.drawPolygon(QPolygonF([_spot(c, r * .865, a - .030), _spot(c, r * tall, a + .012), _spot(c, r * .865, a + .030)]))
        p.setBrush(_HOLLOW)
        _arc(p, c, r * .85, 0, 360, main, .55 * k, thin)
        for ring, (d, n, way, depth) in enumerate(((.665, 11, 1, .165), (.54, 16, -1, .09))):
            s = way * math.tau / n
            for i in range(n):
                a = s * i + t * .11 * way * (1 + ring)
                out = depth * (1 + (.8 * amp * (.5 + .5 * math.sin(t * 6 + i * 2.3)) if ring else 0))
                claw = QPolygonF([_spot(c, r * d, a), _spot(c, r * (d + out * .62), a + .30 * s),
                                  _spot(c, r * (d + out), a + 1.30 * s), _spot(c, r * (d + out * .34), a + .74 * s)])
                p.setPen(_pen(main, .90 * k, thin * 1.2))
                p.setBrush(glass(accent if busy and ring else main, (.16 + .20 * (i % 3 == 0) + .3 * amp * ring) * k))
                p.drawPolygon(claw)
        p.setBrush(_HOLLOW)
        for i in range(4):
            _arc(p, c, r * .985, 45 + 90 * i - 13, 26, main, .95 * k, r * .012, True)
        return r * .50

    if mode == "friday":
        p.setPen(_NONE)
        for i in range(90):
            a, on = math.tau * i / 90 - math.pi / 2, i / 90 <= lit
            p.setBrush(glass(white if on else main, (.95 if on else .32) * k))
            size = r * (.0085 if i % 15 else .015)
            p.drawEllipse(_spot(c, r * .955, a), size, size)
        p.setBrush(_HOLLOW)
        for i, (d, w, a, speed, span) in enumerate(((.865, .036, .85, 7, 104), (.865, .036, .85, 7, 104),
                                                    (.775, .012, .95, -13, 150), (.775, .012, .55, -13, 60),
                                                    (.715, .022, .55, 19, 42), (.715, .022, .55, 19, 42))):
            _arc(p, c, r * d, t * speed + 180 * (i % 2) + 20, span, main, a * k, r * w, w > .02)
        petals = []
        for i in range(48):
            a = math.tau * i / 48
            out = .012 + (.03 + .13 * amp) * (.5 + .5 * math.sin(i * .79 + t * 2.6) * math.sin(i * .33 - t * 1.7))
            petals.append(QLineF(_spot(c, r * (.60 - out * .3), a), _spot(c, r * (.60 + out), a)))
        pen = _pen(accent if busy else main, (.55 + .4 * amp) * k, r * .016)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLines(petals)
        return r * .53

    # Jarvis
    ahead, past = [], []
    for i in range(120):
        a = math.tau * i / 120 - math.pi / 2
        (past if i / 120 <= lit else ahead).append(
            QLineF(_spot(c, r * (.855 if i % 10 == 0 else .872), a), _spot(c, r * .895, a)))
    for lines, a, col in ((ahead, .30, main), (past, .95, white)):
        p.setPen(_pen(col, a * k, thin * 1.4))
        p.drawLines(lines)
    _arc(p, c, r * .905, 0, 360, main, .75 * k, thin)
    _arc(p, c, r * .795, t * 5 - 90, 296, main, .95 * k, r * .013, True)
    for a in (t * 5 - 90, t * 5 + 206):
        e = math.radians(a)
        p.setPen(_pen(white, k, r * .02))
        p.drawLine(QLineF(_spot(c, r * .775, e), _spot(c, r * .815, e)))
    for d, w, a, speed, start, span in ((.735, .010, .75, -11, 0, 70), (.735, .010, .75, -11, 150, 52),
                                        (.690, .020, .45, -11, 200, 58), (.660, .010, .85, 16, 40, 88),
                                        (.660, .010, .85, 16, 230, 60), (.615, .024, .9, 9, 100, 76),
                                        (.615, .024, .9, 9, 290, 110)):
        _arc(p, c, r * d, t * speed + start, span, accent if busy and d == .615 else main, a * k, r * w, w > .02)
    rays, loud = [], amp
    for i in range(90):
        a = math.tau * i / 90
        out = .012 + .075 * loud * (.5 + .5 * math.sin(t * 3.1 + i * .9) * math.sin(t * 1.7 - i * .37))
        rays.append(QLineF(_spot(c, r * .535, a), _spot(c, r * (.535 + out), a)))
    p.setPen(_pen(main, .6 * k, thin * 1.5))
    p.drawLines(rays)
    side = r * .97
    p.setPen(_pen(white, .85 * k, max(1.4, r * .009)))
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = c.x() + sx * side, c.y() + sy * side
            p.drawLines([QLineF(x, y, x - sx * r * .13, y), QLineF(x, y, x, y - sy * r * .13)])
    return r * .50
