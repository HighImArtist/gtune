"""Authored vector art: line icons on a 24-unit grid and the touchpad illustration. The mouse and the headset
are painted in g502.py and prox.py."""

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

# ----------------------------------------------------------------------------- icons


def _icon_path(name):
    p = QPainterPath()
    if name == "assign":  # pointer over a target
        p.moveTo(6, 4)
        p.lineTo(6, 18)
        p.lineTo(10, 14.5)
        p.lineTo(13, 20)
        p.lineTo(15.5, 19)
        p.lineTo(12.5, 13)
        p.lineTo(17.5, 13)
        p.closeSubpath()
    elif name == "sensitivity":  # gauge
        p.moveTo(4.5, 16.5)
        p.arcTo(QRectF(3, 5, 18, 18), 200, -220)
        p.moveTo(12, 14)
        p.lineTo(16.5, 9)
        p.addEllipse(QPointF(12, 14), 1.6, 1.6)
    elif name == "lighting":
        p.addEllipse(QPointF(12, 12), 4, 4)
        for i in range(8):
            a = math.radians(i * 45)
            p.moveTo(12 + 6.5 * math.cos(a), 12 + 6.5 * math.sin(a))
            p.lineTo(12 + 9 * math.cos(a), 12 + 9 * math.sin(a))
    elif name == "equalizer":
        for x, knob in ((6, 14), (12, 8), (18, 16)):
            p.moveTo(x, 4)
            p.lineTo(x, knob - 2.2)
            p.moveTo(x, knob + 2.2)
            p.lineTo(x, 20)
            p.addEllipse(QPointF(x, knob), 2.2, 2.2)
    elif name == "headset":
        p.moveTo(4, 15)
        p.lineTo(4, 12)
        p.arcTo(QRectF(4, 3.5, 16, 17), 180, -180)
        p.lineTo(20, 15)
        p.addRoundedRect(QRectF(3, 13, 4.5, 7), 1.6, 1.6)
        p.addRoundedRect(QRectF(16.5, 13, 4.5, 7), 1.6, 1.6)
    elif name == "mouse":
        p.addRoundedRect(QRectF(6.5, 3, 11, 18), 5.5, 5.5)
        p.moveTo(12, 3)
        p.lineTo(12, 9.5)
        p.moveTo(6.5, 9.5)
        p.lineTo(17.5, 9.5)
    elif name == "touchpad":
        p.addRoundedRect(QRectF(3, 5, 18, 14), 2.5, 2.5)
        p.moveTo(3, 15)
        p.lineTo(21, 15)
        p.moveTo(12, 15)
        p.lineTo(12, 19)
    elif name == "tune":  # headset hardware settings: two sliders
        p.moveTo(4, 8)
        p.lineTo(20, 8)
        p.moveTo(4, 16)
        p.lineTo(20, 16)
        p.addEllipse(QPointF(9, 8), 2.2, 2.2)
        p.addEllipse(QPointF(15, 16), 2.2, 2.2)
    elif name == "game":
        p.moveTo(7, 7.5)
        p.lineTo(17, 7.5)
        p.cubicTo(20.5, 7.5, 22, 15, 21, 17.5)
        p.cubicTo(20, 19.5, 17.5, 18.5, 15.5, 15.5)
        p.lineTo(8.5, 15.5)
        p.cubicTo(6.5, 18.5, 4, 19.5, 3, 17.5)
        p.cubicTo(2, 15, 3.5, 7.5, 7, 7.5)
        p.moveTo(6.5, 11.5)
        p.lineTo(9.5, 11.5)
        p.moveTo(8, 10)
        p.lineTo(8, 13)
        p.addEllipse(QPointF(15.5, 10.5), 0.9, 0.9)
        p.addEllipse(QPointF(17.5, 12.5), 0.9, 0.9)
    elif name == "mic":
        p.addRoundedRect(QRectF(9, 3, 6, 11), 3, 3)
        p.moveTo(5.5, 11)
        p.arcTo(QRectF(5.5, 4.5, 13, 13), 180, 180)
        p.moveTo(12, 17.5)
        p.lineTo(12, 21)
        p.moveTo(8.5, 21)
        p.lineTo(15.5, 21)
    elif name == "more":
        for x in (6, 12, 18):
            p.addEllipse(QPointF(x, 12), 1.3, 1.3)
    elif name == "chevron":
        p.moveTo(7, 10)
        p.lineTo(12, 15)
        p.lineTo(17, 10)
    elif name == "chev_left":
        p.moveTo(14, 6)
        p.lineTo(8, 12)
        p.lineTo(14, 18)
    elif name == "chev_right":
        p.moveTo(10, 6)
        p.lineTo(16, 12)
        p.lineTo(10, 18)
    elif name == "back":
        p.moveTo(19, 12)
        p.lineTo(5, 12)
        p.moveTo(11, 6)
        p.lineTo(5, 12)
        p.lineTo(11, 18)
    elif name == "record":
        p.addEllipse(QPointF(12, 12), 7.5, 7.5)
        p.addEllipse(QPointF(12, 12), 3, 3)
    return p


def draw_icon(painter, name, rect, color, width=1.7):
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(rect.x(), rect.y())
    s = min(rect.width(), rect.height()) / 24
    painter.scale(s, s)
    pen = QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(_icon_path(name))
    painter.restore()


def icon(name, color, size=20):
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    draw_icon(p, name, QRectF(0, 0, size, size), color)
    p.end()
    return QIcon(pm)


# ----------------------------------------------------------------------------- touchpad

EDGE = "#4b4e55"
SEAM = "#0b0c0d"
PART_EDGE = "#565960"


TOUCHPAD_SIZE = (360, 250)


def draw_touchpad(painter, origin, scale, accent="#00b8fc", right_click="areas", scroll="twofinger", fingers=True):
    """The pad from above. right_click: "areas" (bottom-right corner) or "clickfinger" (two fingers);
    scroll: "twofinger" or "edge"; fingers=False draws the bare pad (home tile)."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(origin)
    painter.scale(scale, scale)
    body = QPainterPath()
    body.addRoundedRect(QRectF(4, 4, 352, 242), 22, 22)
    g = QLinearGradient(0, 4, 0, 246)
    g.setColorAt(0, QColor("#33353a"))
    g.setColorAt(1, QColor("#18191c"))
    painter.setPen(QPen(QColor(EDGE), 1.4))
    painter.setBrush(g)
    painter.drawPath(body)
    surface = QRectF(18, 18, 324, 214)
    sg = QLinearGradient(0, 18, 0, 232)
    sg.setColorAt(0, QColor("#24262a"))
    sg.setColorAt(1, QColor("#1c1d20"))
    painter.setPen(QPen(QColor(SEAM), 1.2))
    painter.setBrush(sg)
    painter.drawRoundedRect(surface, 14, 14)
    if fingers:
        soft = QColor(accent)
        soft.setAlpha(46)
        line = QPen(QColor(accent), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        if right_click == "areas":
            painter.setPen(QPen(QColor(PART_EDGE), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(18, 182), QPointF(342, 182))
            painter.drawLine(QPointF(180, 182), QPointF(180, 232))
            clip = QPainterPath()
            clip.addRoundedRect(surface, 14, 14)
            painter.save()
            painter.setClipPath(clip)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(soft)
            painter.drawRect(QRectF(180, 182, 162, 50))
            painter.restore()
        else:
            painter.setPen(line)
            painter.setBrush(soft)
            for x in (250, 280):
                painter.drawEllipse(QPointF(x, 196), 11, 11)
        if scroll == "edge":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(soft)
            painter.drawRoundedRect(QRectF(314, 26, 20, 148), 8, 8)
            painter.setPen(line)
            for tip, d in ((44, 1), (156, -1)):  # d points from the tip back along the shaft
                painter.drawLine(QPointF(324, tip), QPointF(324, tip + 16 * d))
                painter.drawLine(QPointF(318, tip + 6 * d), QPointF(324, tip))
                painter.drawLine(QPointF(330, tip + 6 * d), QPointF(324, tip))
        else:
            painter.setPen(line)
            painter.setBrush(soft)
            for x in (136, 166):
                painter.drawEllipse(QPointF(x, 104), 11, 11)
                painter.drawLine(QPointF(x, 80), QPointF(x, 66))
                painter.drawLine(QPointF(x - 5, 71), QPointF(x, 66))
                painter.drawLine(QPointF(x + 5, 71), QPointF(x, 66))
                painter.drawLine(QPointF(x, 128), QPointF(x, 142))
                painter.drawLine(QPointF(x - 5, 137), QPointF(x, 142))
                painter.drawLine(QPointF(x + 5, 137), QPointF(x, 142))
    painter.restore()
