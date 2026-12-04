"""The headset's live charge: the headset on its stage, a battery bar that moves while charging, and
the level over the last hours."""

import math
import time

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

from . import prox
from . import theme as T
from .widgets import bolt_path


def level_color(level, charging):
    if charging:
        return QColor(T.ACCENT)
    if level is None:
        return QColor(T.HAIRLINE_STRONG)
    if level <= 15:
        return QColor(T.DANGER)
    if level <= 30:
        return QColor(T.SNIPER)
    return QColor(T.SUCCESS)


class Animated(QWidget):
    """A widget with a looping `phase` (0..1) that only ticks while it is on screen and `moving`."""

    PERIOD = 2.4        # seconds per loop

    def __init__(self, parent=None):
        super().__init__(parent)
        self.phase = 0.0
        self.moving = False
        self._clock = QTimer(self)
        self._clock.setInterval(33)
        self._clock.timeout.connect(self._tick)

    def set_moving(self, on):
        self.moving = bool(on)
        self._sync()

    def _sync(self):
        if self.moving and self.isVisible():
            if not self._clock.isActive():
                self._clock.start()
        else:
            self._clock.stop()

    def _tick(self):
        self.phase = (time.monotonic() / self.PERIOD) % 1.0
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        self._sync()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._sync()


class HeadsetView(Animated):
    """The headset on the stage. On the cable, the plug is in and light runs up it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.charging = False
        self.powered = False
        self.setMinimumSize(300, 420)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_state(self, powered, charging):
        self.powered, self.charging = bool(powered), bool(charging)
        self.set_moving(self.charging)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        dw, dh = prox.SIZE
        s = max(0.5, min((h - 24) / dh, (w - 16) / dw, 1.35))
        # Centre on the ear cup rather than the box, which the microphone widens to the left.
        x = min(max(w / 2 - prox.CUP.x() * s, 4), w - dw * s)
        y = (h - dh * s) / 2
        prox.draw(p, QPointF(x, y), s, charging=self.charging, powered=self.powered, phase=self.phase, accent=T.ACCENT)


class ChargeBar(Animated):
    """A wide battery. The fill is the level; while charging a band of light sweeps along it and the
    next cell pulses."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.level = None
        self.charging = False
        self.full = False
        self.setMinimumSize(280, 44)
        self.setFixedHeight(44)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_state(self, level, charging, full=False):
        self.level, self.charging, self.full = level, bool(charging), bool(full)
        self.set_moving(self.charging and not self.full and level is not None)
        self.setAccessibleName("Headset battery" + (f" {level}%" if level is not None else " unknown")
                               + (" charging" if charging else ""))
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(1, 1, self.width() - 12, self.height() - 2)
        off = self.level is None
        p.setPen(QPen(QColor(T.HAIRLINE_STRONG if off else "#6b6f77"), 1.5))
        p.setBrush(QColor(T.DEEP))
        p.drawRoundedRect(body, 6, 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.HAIRLINE_STRONG if off else "#6b6f77"))
        p.drawRoundedRect(QRectF(body.right() + 3, body.center().y() - 8, 6, 16), 2, 2)
        inner = body.adjusted(4, 4, -4, -4)
        if off:
            return
        color = level_color(self.level, self.charging)
        width = max(4.0, inner.width() * self.level / 100)
        fill = QRectF(inner.left(), inner.top(), width, inner.height())
        clip = QPainterPath()
        clip.addRoundedRect(inner, 3, 3)
        p.save()
        p.setClipPath(clip)
        g = QLinearGradient(fill.topLeft(), fill.bottomLeft())
        g.setColorAt(0, color.lighter(118))
        g.setColorAt(1, color.darker(125))
        p.setBrush(g)
        p.drawRect(fill)
        if self.moving:
            # Light sweeping along the charge, then the cell that is filling next.
            x = fill.left() + (self.phase * 1.3 - 0.15) * fill.width()
            sweep = QLinearGradient(x - 46, 0, x + 46, 0)
            sweep.setColorAt(0, QColor(255, 255, 255, 0))
            sweep.setColorAt(0.5, QColor(255, 255, 255, 105))
            sweep.setColorAt(1, QColor(255, 255, 255, 0))
            p.setBrush(sweep)
            p.drawRect(fill)
            pulse = 0.5 + 0.5 * math.sin(self.phase * math.tau)
            ahead = QColor(color)
            ahead.setAlpha(int(30 + 80 * pulse))
            p.setBrush(ahead)
            p.drawRect(QRectF(fill.right(), inner.top(), inner.width() / 10, inner.height()))
        p.setBrush(QColor(T.DEEP))                    # ten cells
        for i in range(1, 10):
            p.drawRect(QRectF(inner.left() + inner.width() * i / 10 - 1, inner.top(), 2, inner.height()))
        p.restore()
        if self.charging:
            b = QRectF(body.center().x() - 9, body.top() + 7, 18, body.height() - 14)
            bolt = bolt_path(b)
            p.setPen(QPen(QColor(T.DEEP), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(QColor(T.INK))
            p.drawPath(bolt)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPath(bolt)


class ChargeChart(QWidget):
    """The level over the last hours: cyan where it was on the cable, grey on battery."""

    HOURS = 6

    def __init__(self, parent=None):
        super().__init__(parent)
        self.points = []            # [(t, level, charging)]
        self.now = time.time()
        self.setMinimumSize(280, 132)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Headset charge over the last hours")

    def sizeHint(self):
        return QSize(380, 132)

    def set_points(self, points, now=None):
        self.now = now or time.time()
        self.points = [pt for pt in points if self.now - pt[0] <= self.HOURS * 3600]
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        small = T.font(8.5, T.QFont.Weight.DemiBold, display=True, caps=True, spacing=6)
        plot = QRectF(34, 8, self.width() - 42, self.height() - 34)
        p.setFont(small)
        for value in (0, 50, 100):
            y = plot.bottom() - plot.height() * value / 100
            p.setPen(QPen(QColor(T.HAIRLINE), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(0, y - 8, 28, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(value))
        if len(self.points) < 2:
            p.setFont(T.font(10))
            p.setPen(QColor(T.MUTED))
            p.drawText(plot, Qt.AlignmentFlag.AlignCenter, "The level is drawn here as GTune follows it")
            return
        span = max(600.0, self.now - self.points[0][0])
        start = self.now - span                       # the right edge is always now

        def at(pt):
            return QPointF(plot.left() + plot.width() * (pt[0] - start) / span,
                           plot.bottom() - plot.height() * max(0.0, min(100.0, pt[1])) / 100)

        area = QPainterPath(QPointF(at(self.points[0]).x(), plot.bottom()))
        for pt in self.points:
            area.lineTo(at(pt))
        last = at(self.points[-1])
        area.lineTo(QPointF(last.x(), plot.bottom()))
        area.closeSubpath()
        shade = QLinearGradient(0, plot.top(), 0, plot.bottom())
        tone = QColor(T.ACCENT if self.points[-1][2] else T.BODY)
        tone.setAlpha(46)
        shade.setColorAt(0, tone)
        tone.setAlpha(0)
        shade.setColorAt(1, tone)
        p.fillPath(area, shade)
        for a, b in zip(self.points, self.points[1:]):
            gap = b[0] - a[0] > 15 * 60           # GTune was not running: join with a faint dotted line
            pen = QPen(QColor(T.ACCENT if b[2] else "#9a9ea6"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            if gap:
                pen = QPen(QColor(T.HAIRLINE_STRONG), 1.4, Qt.PenStyle.DotLine)
            p.setPen(pen)
            p.drawLine(at(a), at(b))
        p.setPen(QPen(QColor(T.CANVAS), 2))
        p.setBrush(QColor(T.ACCENT if self.points[-1][2] else T.INK))
        p.drawEllipse(last, 4.5, 4.5)
        p.setFont(small)
        p.setPen(QColor(T.MUTED))
        left = time.strftime("%H:%M", time.localtime(start))
        p.drawText(QRectF(plot.left(), plot.bottom() + 6, 80, 16), Qt.AlignmentFlag.AlignLeft, left)
        p.drawText(QRectF(plot.right() - 80, plot.bottom() + 6, 80, 16), Qt.AlignmentFlag.AlignRight, "now")
