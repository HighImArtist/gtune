"""The PRO X Wireless as GTune shows it: the left ear cup seen from the side, the angle that shows
everything you touch on it (mute, volume, power, the charging port, the microphone). Shapes, materials
and light are painted here; no photo and no logo is shipped. The finished headset is cached per size;
the charging cable, its light and the power light are drawn on every repaint."""

import math
import random

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QConicalGradient, QFont, QPainter, QPainterPath, QPen, QRadialGradient

from .paint import Canvas, PixmapCache, add_grain, lin, rgba

SIZE = (330, 540)

CUP = QPointF(203, 320)  # centre of the ear cup and of its metal disc
CUP_R, CUP_DROP = 90, 108  # the cup is a circle on top and a deeper bowl below
DISC_R = 60
YOKE_R = 101
PORT = QPointF(203, 426.5)  # USB-C charging port, bottom of the cup
POWER = QPointF(236, 419)
MIC_AT, MIC_BALL = QPointF(134, 400), QPointF(40, 487)

# Where a callout for each control starts: name -> x, y.
CONTROLS = {"mute": (289, 351), "volume": (276, 391), "power": (236, 419), "charge": (203, 427), "mic": (86, 444)}


def _cup_path(grow=0.0):
    r, drop = CUP_R + grow, CUP_DROP + grow
    path = QPainterPath()
    path.moveTo(CUP.x() - r, CUP.y())
    path.arcTo(QRectF(CUP.x() - r, CUP.y() - r, 2 * r, 2 * r), 180, -180)
    path.arcTo(QRectF(CUP.x() - r, CUP.y() - drop, 2 * r, 2 * drop), 0, -180)
    path.closeSubpath()
    return path


def _rr(x, y, w, h, r):
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), r, r)
    return path


def _yoke():
    """The metal fork: a stem down from the slider, then an arc round the cup to a pivot on each side."""
    outer, inner = YOKE_R + 5, YOKE_R - 5
    path = QPainterPath()
    path.moveTo(CUP.x() - outer, CUP.y() + 8)
    path.arcTo(QRectF(CUP.x() - outer, CUP.y() - outer, 2 * outer, 2 * outer), 184, -188)
    path.lineTo(CUP.x() + inner, CUP.y() + 8)
    path.arcTo(QRectF(CUP.x() - inner, CUP.y() - inner, 2 * inner, 2 * inner), -4, 188)
    path.closeSubpath()
    stem = QPainterPath()
    stem.moveTo(184, 198)
    stem.lineTo(222, 198)
    stem.cubicTo(222, 212, 232, 218, 246, 226)
    stem.lineTo(160, 226)
    stem.cubicTo(174, 218, 184, 212, 184, 198)
    stem.closeSubpath()
    return path.united(stem)


def _boom():
    path = QPainterPath()
    path.moveTo(MIC_AT)
    path.cubicTo(112, 420, 78, 452, 50, 478)
    return path


def _body(k):
    c = Canvas(SIZE, k)
    p = c.p
    none = Qt.PenStyle.NoPen
    seam = QPen(QColor("#050506"), 1.1)

    band = _rr(156, 12, 94, 142, 12)
    block = _rr(152, 138, 102, 62, 5)
    cup = _cup_path()
    pad = _cup_path(7).translated(5, 3)
    yoke = _yoke()
    whole = band.united(block).united(yoke).united(pad).united(cup)

    c.soft(whole, rgba("#000000", 150), 18, 10, 16)
    c.soft(whole, rgba("#000000", 170), 5, 3, 4)

    # Headband seen edge-on: padded leatherette, a stitched seam down each side.
    p.setPen(none)
    p.setBrush(
        lin(156, 0, 250, 0, (0, "#0e0e10"), (0.16, "#2a2c30"), (0.5, "#3b3d43"), (0.84, "#26282c"), (1, "#0b0b0d"))
    )
    p.drawPath(band)
    c.inner(band, rgba("#000000", 150), 7, -3, -8)
    c.inner(band, rgba("#ffffff", 34), 2, 1.5, 2.4)
    p.save()
    p.setClipPath(band)
    rnd = random.Random(7)
    for _ in range(260):  # leather grain: short dark creases
        x, y = 158 + rnd.random() * 90, 14 + rnd.random() * 138
        a = rnd.random() * math.pi
        length = 2 + rnd.random() * 4
        p.setPen(QPen(rgba("#000000", 46), 0.7))
        p.drawLine(QPointF(x, y), QPointF(x + math.cos(a) * length, y + math.sin(a) * length))
    for x in (166.5, 239.5):
        p.setPen(QPen(rgba("#000000", 120), 2.2))
        p.drawLine(QPointF(x, 16), QPointF(x, 150))
        p.setPen(QPen(rgba("#8d9198", 150), 1.0, Qt.PenStyle.CustomDashLine, Qt.PenCapStyle.RoundCap))
        pen = p.pen()
        pen.setDashPattern([2.6, 2.2])
        p.setPen(pen)
        p.drawLine(QPointF(x, 20), QPointF(x, 148))
    p.restore()
    p.setPen(seam)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(band)

    # Slider housing the band ends in.
    p.setPen(none)
    p.setBrush(lin(152, 138, 254, 200, (0, "#3e4046"), (0.45, "#27292d"), (1, "#151618")))
    p.drawPath(block)
    c.inner(block, rgba("#000000", 130), 4, -3, -4)
    c.inner(block, rgba("#ffffff", 44), 1.3, 1.2, 1.4)
    p.setPen(QPen(rgba("#000000", 170), 1))
    p.drawLine(QPointF(203, 141), QPointF(203, 198))
    p.setPen(QPen(rgba("#ffffff", 20), 0.8))
    p.drawLine(QPointF(204.1, 141), QPointF(204.1, 198))
    p.setPen(seam)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(block)

    # Ear pad showing round the back of the cup, then the cup itself.
    p.setPen(none)
    p.setBrush(lin(110, 220, 300, 440, (0, "#2a2b2f"), (1, "#0c0c0e")))
    p.drawPath(pad)
    c.inner(pad, rgba("#000000", 150), 5, -3, -4)
    p.setPen(seam)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(pad)

    dome = QRadialGradient(QPointF(170, 270), 190)
    dome.setColorAt(0, QColor("#3c3e44"))
    dome.setColorAt(0.5, QColor("#232428"))
    dome.setColorAt(1, QColor("#0c0c0e"))
    p.setPen(none)
    p.setBrush(dome)
    p.drawPath(cup)
    c.inner(cup, rgba("#000000", 170), 12, -8, -11)
    c.inner(cup, rgba("#ffffff", 46), 1.6, 1.4, 1.6)
    p.setPen(seam)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(cup)
    p.setPen(QPen(rgba("#000000", 150), 0.9))  # the cup's two-part shell
    p.drawLine(QPointF(CUP.x(), CUP.y() - CUP_R + 1), QPointF(CUP.x(), CUP.y() - DISC_R - 5))
    p.drawLine(QPointF(CUP.x(), CUP.y() + DISC_R + 5), QPointF(CUP.x(), CUP.y() + CUP_DROP - 1))

    # Fork over the cup, with its pivots.
    c.soft(yoke, rgba("#000000", 150), 5, 3, 5, clip=cup.united(pad))
    p.setPen(none)
    p.setBrush(lin(96, 215, 310, 330, (0, "#4a4d54"), (0.3, "#2c2e33"), (0.6, "#3a3c42"), (1, "#141517")))
    p.drawPath(yoke)
    c.inner(yoke, rgba("#000000", 150), 2.4, -1.6, -2)
    c.inner(yoke, rgba("#ffffff", 80), 0.9, 0.9, 1.1)
    p.setPen(seam)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(yoke)
    for x in (CUP.x() - YOKE_R, CUP.x() + YOKE_R):
        pivot = _rr(x - 8, CUP.y() - 12, 16, 26, 3)
        p.setPen(none)
        p.setBrush(lin(x - 8, 0, x + 8, 0, (0, "#3c3e44"), (1, "#18191c")))
        p.drawPath(pivot)
        c.inner(pivot, rgba("#ffffff", 60), 0.9, 0.9, 1.1)
        p.setPen(seam)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(pivot)
        p.setPen(none)
        p.setBrush(QColor("#0a0a0b"))
        p.drawEllipse(QPointF(x, CUP.y() + 1), 3.2, 3.2)

    # Spun-metal disc: light and dark sweep round the centre, a bright chamfer at the rim.
    c.soft(_ring(DISC_R + 3), rgba("#000000", 190), 3, 1, 2, clip=cup)
    spin = QConicalGradient(CUP, 38)
    for at, tone in (
        (0, "#9a9ea6"),
        (0.07, "#555860"),
        (0.2, "#2a2c31"),
        (0.3, "#4a4d54"),
        (0.42, "#8b8f97"),
        (0.5, "#bfc3ca"),
        (0.57, "#6a6d75"),
        (0.7, "#2e3035"),
        (0.8, "#484b52"),
        (0.92, "#7d8189"),
        (1, "#9a9ea6"),
    ):
        spin.setColorAt(at, QColor(tone))
    p.setPen(none)
    p.setBrush(spin)
    p.drawEllipse(CUP, DISC_R, DISC_R)
    p.save()
    p.setClipPath(_ring(DISC_R))
    p.setBrush(Qt.BrushStyle.NoBrush)
    r = 3.0
    while r < DISC_R:  # the lathe's fine grooves
        p.setPen(QPen(rgba("#000000", 30) if int(r * 2) % 2 else rgba("#ffffff", 16), 0.5))
        p.drawEllipse(CUP, r, r)
        r += 1.1
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(
        QPen(
            lin(
                CUP.x() - DISC_R,
                CUP.y() - DISC_R,
                CUP.x() + DISC_R,
                CUP.y() + DISC_R,
                (0, "#f1f3f6"),
                (0.5, "#70747c"),
                (1, "#25272b"),
            ),
            2.2,
        )
    )
    p.drawEllipse(CUP, DISC_R - 1.1, DISC_R - 1.1)
    p.setPen(QPen(QColor("#050506"), 1))
    p.drawEllipse(CUP, DISC_R + 0.6, DISC_R + 0.6)
    mark = QPainterPath()
    font = QFont("Barlow Semi Condensed")
    font.setPixelSize(40)
    font.setWeight(QFont.Weight.DemiBold)
    mark.addText(0, 0, font, "G")
    mark.translate(CUP - mark.boundingRect().center())
    c.soft(mark, rgba("#000000", 160), 1.2, 0.8, 1.2)
    p.setPen(none)
    p.setBrush(QColor("#eef0f3"))
    p.drawPath(mark)

    # Controls on the rear edge and underneath.
    mute = _rr(283, 342, 9, 18, 2.5)
    p.setBrush(lin(283, 0, 292, 0, (0, "#3a3c42"), (1, "#141517")))
    p.drawPath(mute)
    p.setPen(QPen(QColor("#050506"), 0.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(mute)
    p.setPen(QPen(rgba("#ffffff", 50), 0.8))
    for y in (347, 351, 355):
        p.drawLine(QPointF(285.5, y), QPointF(289.5, y))
    wheel = QPainterPath()  # volume wheel: a ribbed arc let into the edge
    wheel.moveTo(283, 372)
    wheel.cubicTo(282, 386, 276, 400, 266, 411)
    wheel.lineTo(259, 406)
    wheel.cubicTo(268, 396, 274, 384, 275, 371)
    wheel.closeSubpath()
    p.setPen(QPen(QColor("#050506"), 0.9))
    p.setBrush(lin(259, 371, 283, 411, (0, "#44474d"), (1, "#101113")))
    p.drawPath(wheel)
    p.save()
    p.setClipPath(wheel)
    p.setPen(QPen(rgba("#000000", 170), 0.9))
    for i in range(14):
        a = math.radians(4 + i * 4.2)
        x, y = CUP.x() + 84 * math.cos(a) * 1.0, CUP.y() + 60 + 62 * math.sin(a) * 0.8
        p.drawLine(QPointF(x - 9, y - 4), QPointF(x + 9, y + 4))
    p.restore()
    switch = _rr(POWER.x() - 9, POWER.y() - 4, 18, 8, 4)
    p.setPen(QPen(QColor("#050506"), 0.9))
    p.setBrush(QColor("#0b0b0c"))
    p.drawPath(switch)
    p.setPen(none)
    p.setBrush(lin(0, POWER.y() - 3, 0, POWER.y() + 3, (0, "#5a5d64"), (1, "#26282c")))
    p.drawRoundedRect(QRectF(POWER.x() - 1, POWER.y() - 3, 9, 6), 3, 3)
    port = _rr(PORT.x() - 8, PORT.y() - 2.6, 16, 5.2, 2.6)
    p.setPen(QPen(rgba("#ffffff", 40), 0.8))
    p.setBrush(QColor("#030304"))
    p.drawPath(port)

    # Microphone: socket, flexible boom, foam ball.
    socket = QPainterPath()
    socket.addRoundedRect(QRectF(-11, -6.5, 22, 13), 3, 3)
    p.save()
    p.translate(MIC_AT.x() - 5, MIC_AT.y() + 5)
    p.rotate(-45)
    p.setPen(QPen(QColor("#050506"), 0.9))
    p.setBrush(lin(0, -6.5, 0, 6.5, (0, "#44474d"), (1, "#131416")))
    p.drawPath(socket)
    p.restore()
    boom = _boom()
    for pen in (
        QPen(QColor("#050506"), 6.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap),
        QPen(QColor("#2a2c30"), 4.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap),
        QPen(rgba("#ffffff", 46), 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap),
    ):
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(boom.translated(-0.9, -0.9) if pen.widthF() < 2 else boom)
    p.setPen(QPen(rgba("#000000", 150), 0.9))
    for i in range(1, 30):  # gooseneck segments
        at = boom.pointAtPercent(i / 30)
        a = math.radians(-boom.angleAtPercent(i / 30) + 90)
        p.drawLine(
            QPointF(at.x() - 2.6 * math.cos(a), at.y() - 2.6 * math.sin(a)),
            QPointF(at.x() + 2.6 * math.cos(a), at.y() + 2.6 * math.sin(a)),
        )
    foam = QRadialGradient(QPointF(MIC_BALL.x() - 5, MIC_BALL.y() - 6), 26)
    foam.setColorAt(0, QColor("#34363b"))
    foam.setColorAt(1, QColor("#0b0b0d"))
    ball = QPainterPath()
    ball.addEllipse(MIC_BALL, 17, 17)
    c.soft(ball, rgba("#000000", 150), 5, 3, 5)
    p.setPen(none)
    p.setBrush(foam)
    p.drawPath(ball)
    p.save()
    p.setClipPath(ball)
    for _ in range(420):  # open-cell foam
        a, d = rnd.random() * math.tau, math.sqrt(rnd.random()) * 17
        p.setBrush(rgba("#000000", 90) if rnd.random() < 0.6 else rgba("#ffffff", 22))
        p.drawEllipse(QPointF(MIC_BALL.x() + d * math.cos(a), MIC_BALL.y() + d * math.sin(a)), 0.8, 0.8)
    p.restore()

    add_grain(c, whole, SIZE)
    return c.end()


def _ring(r):
    path = QPainterPath()
    path.addEllipse(CUP, r, r)
    return path


_CACHE = PixmapCache(_body)


def draw(painter, origin, scale, charging=False, powered=True, phase=0.0, accent="#00b8fc"):
    """Paint the headset with its top-left at `origin`. While `charging`, a cable sits in the port and
    light runs up it; `phase` (0..1, looping) moves that light. `powered` lights the power lamp."""
    device = painter.device()
    dpr = device.devicePixelRatioF() if device is not None else 1.0
    pm = _CACHE.get(scale * dpr)
    p = painter
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.translate(origin)
    p.drawPixmap(QRectF(0, 0, SIZE[0] * scale, SIZE[1] * scale), pm, QRectF(pm.rect()))
    p.scale(scale, scale)
    acc = QColor(accent)
    if powered:
        lamp = QPointF(POWER.x() - 5, POWER.y())
        glow = QRadialGradient(lamp, 9)
        glow.setColorAt(0, rgba(acc, 150))
        glow.setColorAt(1, rgba(acc, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(lamp, 9, 9)
        p.setBrush(acc.lighter(140))
        p.drawEllipse(lamp, 2.2, 2.2)
    if charging:
        x, top, bottom = PORT.x(), PORT.y() + 2, SIZE[1]
        fade = lin(0, top, 0, bottom, (0, "#4a4d54"), (0.7, "#34363b"), (1, "#151619"))
        p.setPen(QPen(fade, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        p.drawLine(QPointF(x, top + 22), QPointF(x, bottom))
        plug = QPainterPath()
        plug.addRoundedRect(QRectF(x - 8, top, 16, 24), 3, 3)
        p.setPen(QPen(QColor("#050506"), 0.9))
        p.setBrush(lin(x - 8, 0, x + 8, 0, (0, "#191a1d"), (0.4, "#4a4d54"), (1, "#141517")))
        p.drawPath(plug)
        # Light travelling up the cable into the headset.
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(3):
            t = (phase + i / 3) % 1.0
            y = bottom - 6 - t * (bottom - top - 34)
            strength = math.sin(t * math.pi)
            glow = QRadialGradient(QPointF(x, y), 8)
            glow.setColorAt(0, rgba(acc, int(230 * strength)))
            glow.setColorAt(0.3, rgba(acc, int(120 * strength)))
            glow.setColorAt(1, rgba(acc, 0))
            p.setBrush(glow)
            p.drawEllipse(QPointF(x, y), 8, 8)
        pulse = 0.55 + 0.45 * math.sin(phase * math.tau)
        glow = QRadialGradient(PORT, 20)
        glow.setColorAt(0, rgba(acc, int(150 * pulse)))
        glow.setColorAt(1, rgba(acc, 0))
        p.setBrush(glow)
        p.drawEllipse(PORT, 20, 20)
    p.restore()
