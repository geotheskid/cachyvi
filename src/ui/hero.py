"""The home page artwork: a coast road at dusk, painted once per size."""

from __future__ import annotations

import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QLinearGradient, QPainter, QPainterPath, QPixmap, QPolygonF, QRadialGradient)
from PySide6.QtWidgets import QFrame, QSizePolicy

HORIZON = 0.60


def paint_scene(p: QPainter, w: float, h: float) -> None:
    rnd = random.Random(6)
    hz = h * HORIZON
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)

    sky = QLinearGradient(0, 0, 0, hz)
    for at, c in ((0, "#0D2A33"), (.45, "#1F5558"), (.78, "#C98A63"), (1, "#F6B071")):
        sky.setColorAt(at, QColor(c))
    p.fillRect(QRectF(0, 0, w, hz + 1), sky)

    sun = QPointF(w * .70, hz - h * .10)
    r = h * .15
    glow = QRadialGradient(sun, r * 4.2)
    glow.setColorAt(0, QColor(255, 196, 130, 150))
    glow.setColorAt(1, QColor(255, 160, 100, 0))
    p.fillRect(QRectF(0, 0, w, hz), glow)
    p.setBrush(QColor("#FFE0B0"))
    p.drawEllipse(sun, r, r)

    for _ in range(7):                                  # long flat clouds
        cw, y = w * rnd.uniform(.16, .4), hz * rnd.uniform(.25, .8)
        p.setBrush(QColor(255, 214, 178, rnd.randint(16, 42)))
        p.drawRoundedRect(QRectF(rnd.uniform(-.1, .95) * w, y, cw, h * .009), h * .005, h * .005)

    for color, low, high, lit in (("#3F6B69", .06, .17, 0), ("#1D4146", .04, .25, .34)):
        x = -10.0
        while x < w + 10:                               # skyline, far then near
            bw = h * rnd.uniform(.045, .10)
            bias = 1 - min(abs(x / w - .40) * 1.5, .7)
            bh = h * rnd.uniform(low, high) * bias + h * .02
            p.setBrush(QColor(color))
            p.drawRect(QRectF(x, hz - bh, bw, bh))
            if lit:
                p.setBrush(QColor(255, 214, 150, 170))
                for wy in range(int(hz - bh + 6), int(hz - 6), 8):
                    for wx in range(int(x + 5), int(x + bw - 5), 7):
                        if rnd.random() < lit * .5:
                            p.drawRect(QRectF(wx, wy, 2.4, 3))
            x += bw + h * rnd.uniform(0, .02)

    sea = QLinearGradient(0, hz, 0, h)
    for at, c in ((0, "#B97F5F"), (.10, "#2C6064"), (.5, "#123238"), (1, "#0A171A")):
        sea.setColorAt(at, QColor(c))
    p.fillRect(QRectF(0, hz, w, h - hz), sea)
    for i in range(26):                                 # sun on the water
        y = hz + (h - hz) * (i / 26) ** 1.35 * .62 + 2
        half = r * rnd.uniform(.25, 1.0) * (1 - i / 34)
        p.setBrush(QColor(255, 205, 150, max(0, 165 - i * 6)))
        p.drawRoundedRect(QRectF(sun.x() - half + rnd.uniform(-8, 8), y, half * 2, 2.2), 1, 1)

    road = QPolygonF([QPointF(w * .93, hz + 1), QPointF(w * .945, hz + 1), QPointF(w * 1.10, h), QPointF(w * .62, h)])
    p.setBrush(QColor("#0B1517"))
    p.drawPolygon(road)
    p.setBrush(QColor("#FF7A52"))
    for i in range(9):                                  # centre line, larger toward the viewer
        a, b = (i / 9) ** 1.9, ((i + .5) / 9) ** 1.9
        x0, x1 = (w * (.9375 - .0775 * t) for t in (a, b))
        y0, y1 = (hz + (h - hz) * t for t in (a, b))
        p.drawPolygon(QPolygonF([QPointF(x0 - 5 * a, y0), QPointF(x0 + 5 * a, y0),
                                 QPointF(x1 + 5 * b, y1), QPointF(x1 - 5 * b, y1)]))

    for x, size, lean in ((.885, .50, -.10), (.985, .70, -.16)):
        _palm(p, w * x, hz + h * (.09 if size < .6 else .20), h * size, lean, rnd)

    shade = QLinearGradient(0, h * .35, 0, h)           # keeps the title readable
    shade.setColorAt(0, QColor(10, 20, 22, 0))
    shade.setColorAt(1, QColor(10, 20, 22, 225))
    p.fillRect(QRectF(0, 0, w, h), shade)
    side = QLinearGradient(0, 0, w * .62, 0)
    side.setColorAt(0, QColor(10, 20, 22, 170))
    side.setColorAt(1, QColor(10, 20, 22, 0))
    p.fillRect(QRectF(0, 0, w, h), side)


def _palm(p: QPainter, x: float, base: float, size: float, lean: float, rnd: random.Random) -> None:
    p.setBrush(QColor("#0A1719"))
    top, t = QPointF(x + size * lean, base - size), size * .017
    trunk = QPainterPath(QPointF(x - t * 1.5, base))
    trunk.quadTo(QPointF(x - t + size * lean * .2, base - size * .5), top + QPointF(-t * .6, 0))
    trunk.lineTo(top + QPointF(t * .6, 0))
    trunk.quadTo(QPointF(x + t + size * lean * .2, base - size * .5), QPointF(x + t * 1.5, base))
    p.drawPath(trunk)
    for dx, dy in ((-.30, .10), (-.31, -.04), (-.20, -.14), (-.05, -.17), (.11, -.16), (.25, -.09), (.31, .03),
                   (.24, .14), (-.20, .18)):
        dx, dy = dx * size * rnd.uniform(.92, 1.1), dy * size
        end = top + QPointF(dx, dy + abs(dx) * .28)
        lift = QPointF(dx * .5, dy - size * .06)
        frond = QPainterPath(top)
        frond.quadTo(top + lift, end)
        frond.quadTo(top + lift + QPointF(0, size * .062), top)
        p.drawPath(frond)


class Hero(QFrame):
    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(240)
        self._cache: QPixmap | None = None

    def paintEvent(self, _event) -> None:
        ratio = self.devicePixelRatioF()
        size = self.size() * ratio
        if self._cache is None or self._cache.size() != size:
            self._cache = QPixmap(size)
            self._cache.setDevicePixelRatio(ratio)
            painter = QPainter(self._cache)
            paint_scene(painter, self.width(), self.height())
            painter.end()
        QPainter(self).drawPixmap(0, 0, self._cache)
