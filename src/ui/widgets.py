"""Shared building blocks."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import (Property, QEasingCurve, QObject, QPointF, QPropertyAnimation, QRectF, QRunnable, QSize,
                            Qt, QThreadPool, Signal)
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from . import theme

CONTENT_WIDTH = 860


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text: str, on_click: Callable, name: str = "", icon: str = "", tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if icon:
        b.setIcon(theme.icon(icon, theme.MUTED if name in ("quiet", "iconOnly") else theme.TEXT))
        b.setIconSize(QSize(18, 18))
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda _=False: on_click())
    return b


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


def confirm(parent: QWidget, title: str, text: str, action: str) -> bool:
    box = QMessageBox(QMessageBox.NoIcon, title, title, parent=parent)
    box.setInformativeText(text)
    yes = box.addButton(action, QMessageBox.AcceptRole)
    box.setDefaultButton(box.addButton("Cancel", QMessageBox.RejectRole))
    box.exec()
    return box.clickedButton() is yes


def notify(parent: QWidget, title: str, text: str) -> None:
    box = QMessageBox(QMessageBox.NoIcon, title, title, parent=parent)
    box.setInformativeText(text)
    box.addButton("OK", QMessageBox.AcceptRole)
    box.exec()


# -- background work ---------------------------------------------------------

class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Task(QRunnable):
    def __init__(self, fn: Callable):
        super().__init__()
        self.fn, self.signals = fn, _Signals()

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as e:  # noqa: BLE001  shown to the user by the caller
            self._emit(self.signals.failed, str(e) or type(e).__name__)
        else:
            self._emit(self.signals.done, result)

    @staticmethod
    def _emit(signal, value) -> None:
        try:
            signal.emit(value)
        except RuntimeError:
            pass                    # the window closed while this was running


_running: set[_Task] = set()


def run_async(fn: Callable, done: Callable | None = None, failed: Callable[[str], None] | None = None) -> None:
    """Run fn on a worker thread; deliver its result on the GUI thread."""
    task = _Task(fn)
    task.setAutoDelete(False)
    _running.add(task)
    for signal, handler in ((task.signals.done, done), (task.signals.failed, failed)):
        if handler:
            signal.connect(handler, Qt.QueuedConnection)
        signal.connect(lambda *_: _running.discard(task), Qt.QueuedConnection)
    QThreadPool.globalInstance().start(task)


# -- controls ----------------------------------------------------------------

class Switch(QAbstractButton):
    def __init__(self, checked: bool, name: str):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setAccessibleName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(44, 26)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"pos_", self)
        self._anim.setDuration(130)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._slide)

    def _slide(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def _get(self) -> float:
        return self._pos

    def _set(self, value: float) -> None:
        self._pos = value
        self.update()

    pos_ = Property(float, _get, _set)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(1 if self.isEnabled() else 0.4)
        on = self.isChecked()
        track = QRectF(2, 3, 40, 20)
        p.setPen(QPen(QColor(theme.TEXT if self.hasFocus() else theme.MINT if on else theme.LINE_STRONG), 1.4))
        p.setBrush(QColor(theme.MINT if on else theme.BG))
        p.drawRoundedRect(track, 10, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.RAIL if on else theme.MUTED))
        p.drawEllipse(QPointF(12 + 20 * self._pos, 13), 6.5, 6.5)


class PlayButton(QAbstractButton):
    """The one loud thing in the app."""

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self._glyph = "play"
        self.set_state("Play", "play")

    def set_state(self, text: str, glyph: str, enabled: bool = True) -> None:
        self._glyph = glyph
        self.setText(text)
        self.setAccessibleName(text)
        self.setEnabled(enabled)
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        from PySide6.QtGui import QFontMetrics
        return QSize(max(190, QFontMetrics(theme.display_font(26)).horizontalAdvance(self.text())
                         + (92 if self._glyph else 64)), 60)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        fill, ink = theme.CORAL, theme.INK
        if not self.isEnabled():
            fill, ink = theme.RAISED, theme.MUTED
        elif self._glyph == "stop":
            fill, ink = theme.TEXT, theme.BG
        elif self.isDown():
            fill = theme.CORAL_DEEP
        elif self.underMouse():
            fill = theme.CORAL_HOT
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(QPen(QColor(theme.TEXT), 2) if self.hasFocus() else Qt.NoPen)
        p.setBrush(QColor(fill))
        p.drawRoundedRect(r, 9, 9)
        f = theme.display_font(26)
        p.setFont(f)
        text_w = p.fontMetrics().horizontalAdvance(self.text())
        x = (self.width() - text_w - (34 if self._glyph else 0)) / 2
        if self._glyph:
            p.drawPixmap(QPointF(x, (self.height() - 24) / 2), theme.icon_pixmap(self._glyph, ink, 24))
            x += 34
        p.setPen(QColor(ink))
        p.drawText(QRectF(x, 0, text_w + 4, self.height()), Qt.AlignVCenter, self.text())

    def enterEvent(self, e) -> None:
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self.update()
        super().leaveEvent(e)


class _NoScroll:
    """A wheel over a closed control scrolls the page instead of changing the value."""

    def wheelEvent(self, e) -> None:
        e.ignore()


class Combo(_NoScroll, QComboBox):
    pass


class Spin(_NoScroll, QSpinBox):
    pass


# -- layout ------------------------------------------------------------------

class Page(QScrollArea):
    """A scrolling page with one title and a readable column."""

    def __init__(self, title: str = "", subtitle: str = ""):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.NoFocus)
        body = QWidget(objectName="scrollBody")
        outer = QHBoxLayout(body)
        outer.setContentsMargins(36, 30, 36, 36)
        column = QWidget(objectName="page")
        column.setMaximumWidth(CONTENT_WIDTH)
        column.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.body = QVBoxLayout(column)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(12)
        outer.addWidget(column, 100)
        outer.addStretch(1)
        self.setWidget(body)
        if title:
            self.body.addWidget(label(title, "title"))
        if subtitle:
            self.body.addWidget(label(subtitle, "muted", wrap=True))
            self.body.addSpacing(6)

    def section(self, title: str) -> None:
        self.body.addSpacing(14)
        self.body.addWidget(label(title, "section"))


class Rows(QFrame):
    """A panel of rows split by hairlines: words on the left, control on the right."""

    def __init__(self):
        super().__init__(objectName="panel")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(18, 4, 18, 4)
        self._layout.setSpacing(0)

    def add(self, title: str, detail: str = "", *controls: QWidget, stretch: bool = False) -> QWidget:
        if self._layout.count():
            line = QFrame(objectName="rule")
            line.setFixedHeight(1)
            self._layout.addWidget(line)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 12, 0, 12)
        h.setSpacing(8)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(label(title, "rowTitle", wrap=True))
        if detail:
            words.addWidget(label(detail, "small", wrap=True))
        h.addLayout(words, 1)
        h.addSpacing(16)
        for c in controls:
            h.addWidget(c, 1 if stretch else 0, Qt.AlignVCenter)
        self._layout.addWidget(row)
        return row

    def clear(self) -> None:
        clear_layout(self._layout)


class Chart(QWidget):
    """A single filled line. Hover-free: the axis labels carry the values."""

    def __init__(self, color: str = theme.MINT, height: int = 150, unit: str = ""):
        super().__init__()
        self._color, self._unit, self._values = color, unit, []
        self._top: float | None = None
        self.setMinimumHeight(height)

    def set_values(self, values: list[float], top: float | None = None) -> None:
        self._values, self._top = list(values), top
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        top = self._top or max(self._values, default=0) * 1.15 or 1
        area = QRectF(38, 8, self.width() - 40, self.height() - 16)
        font = self.font()
        font.setPixelSize(12)
        p.setFont(font)
        for frac in (0, 0.5, 1):
            y = area.bottom() - area.height() * frac
            p.setPen(QPen(QColor(theme.LINE), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(0, y - 8, 32, 16), Qt.AlignRight | Qt.AlignVCenter, f"{top * frac:.0f}{self._unit}")
        if len(self._values) < 2:
            return
        step = area.width() / (len(self._values) - 1)
        line = QPainterPath()
        for i, v in enumerate(self._values):
            pt = QPointF(area.left() + i * step, area.bottom() - area.height() * min(v / top, 1))
            line.lineTo(pt) if i else line.moveTo(pt)
        fill = QPainterPath(line)
        fill.lineTo(area.right(), area.bottom())
        fill.lineTo(area.left(), area.bottom())
        g = QLinearGradient(0, area.top(), 0, area.bottom())
        c = QColor(self._color)
        c.setAlpha(70)
        g.setColorAt(0, c)
        c.setAlpha(0)
        g.setColorAt(1, c)
        p.fillPath(fill, g)
        p.setPen(QPen(QColor(self._color), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(line)
