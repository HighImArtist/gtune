"""The G502 HERO as GTune shows it, in two views: straight from above and from the left side. Shapes
are drawn by hand here, with Logitech's product photos as the reference for proportions; no photo and
no logo is shipped. Each view is a list of moulded parts painted back to front with the same light,
shade and grain, cached per size, with the lit zones and the selected button drawn on top."""

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient, QTransform

from .paint import Canvas, PixmapCache, add_grain, lin, rgba

SEAM = QPen(QColor("#050506"), 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def poly(points, k, dx=0.0, dy=0.0):
    """Straight-edged outline through `points` (reference pixels) scaled by `k`."""
    path = QPainterPath()
    path.moveTo(points[0][0] * k + dx, points[0][1] * k + dy)
    for x, y in points[1:]:
        path.lineTo(x * k + dx, y * k + dy)
    path.closeSubpath()
    return path


def smooth(points, k, dx=0.0, dy=0.0, closed=True):
    """Rounded outline through `points`: a Catmull-Rom spline as cubic segments."""
    pts = [(x * k + dx, y * k + dy) for x, y in points]
    n = len(pts)
    path = QPainterPath()
    path.moveTo(*pts[0])
    for i in range(n if closed else n - 1):
        p0 = pts[(i - 1) % n] if closed or i > 0 else pts[0]
        p1, p2 = pts[i % n], pts[(i + 1) % n]
        p3 = pts[(i + 2) % n] if closed or i + 2 < n else pts[-1]
        path.cubicTo(
            p1[0] + (p2[0] - p0[0]) / 6,
            p1[1] + (p2[1] - p0[1]) / 6,
            p2[0] - (p3[0] - p1[0]) / 6,
            p2[1] - (p3[1] - p1[1]) / 6,
            p2[0],
            p2[1],
        )
    if closed:
        path.closeSubpath()
    return path


def rounded(x, y, w, h, r, k, dx=0.0, dy=0.0):
    path = QPainterPath()
    path.addRoundedRect(QRectF(x * k + dx, y * k + dy, w * k, h * k), r * k, r * k)
    return path


def panel(c, path, fill, light=(30, 1.5), shade=(120, 3.0), seam=True, toward=(0.8, 0.9)):
    """One moulded part: its tone, light on the edge facing `toward`'s opposite, shade on the other."""
    p = c.p
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(fill)
    p.drawPath(path)
    if shade:
        c.inner(path, rgba("#000000", shade[0]), shade[1], -shade[1] * toward[0], -shade[1] * toward[1] * 1.2)
    if light:
        c.inner(path, rgba("#ffffff", light[0]), light[1], light[1] * toward[0], light[1] * toward[1])
    if seam:
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(SEAM)
        p.drawPath(path)


def grip(c, clip, bounds, step=7.4, fade=None):
    """Rows of small moulded triangles inside `clip`."""
    p = c.p
    p.save()
    p.setClipPath(clip)
    p.setPen(Qt.PenStyle.NoPen)
    y, row = bounds.top(), 0
    while y < bounds.bottom():
        x = bounds.left() + (step / 2 if row % 2 else 0)
        while x < bounds.right():
            f = fade(x, y) if fade else 1.0
            if f > 0.03:
                tri = QPainterPath()
                tri.moveTo(x, y + step * 0.62)
                tri.lineTo(x + step * 0.5, y)
                tri.lineTo(x + step, y + step * 0.62)
                tri.closeSubpath()
                p.fillPath(tri, rgba("#000000", int(110 * f)))
                p.fillPath(tri.translated(0.6, 0.7), rgba("#ffffff", int(14 * f)))
            x += step
        y += step * 0.74
        row += 1
    p.restore()


def text_path(text, size, at, angle=0.0):
    path = QPainterPath()
    font = QFont("Barlow Semi Condensed")
    font.setPixelSize(100)  # pixel sizes are whole numbers: draw big, scale down
    font.setWeight(QFont.Weight.DemiBold)
    path.addText(0, 0, font, text)
    t = QTransform()
    t.translate(at[0], at[1])
    t.rotate(angle)
    t.scale(size / 100, size / 100)
    t.translate(-path.boundingRect().center().x(), -path.boundingRect().center().y())
    return t.map(path)


def glow(p, at, radius, color, alpha, clip=None):
    g = QRadialGradient(at, radius)
    g.setColorAt(0, rgba(color, alpha))
    g.setColorAt(1, rgba(color, 0))
    p.save()
    if clip is not None:
        p.setClipPath(clip)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(at, radius, radius)
    p.restore()


def finish(c, whole, size, key_at, key_r):
    """Legends are on; now the key light, grain and the lit rim that every view shares."""
    key = QPainterPath()
    key.addEllipse(QPointF(*key_at), *key_r)
    c.soft(key, rgba("#ffffff", 50), 55, clip=whole, mode=QPainter.CompositionMode.CompositionMode_Screen)
    add_grain(c, whole, size)
    c.inner(whole, rgba("#ffffff", 84), 1.1, 1.3, 1.5)


def select(p, shape, accent):
    acc = QColor(accent)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for width, alpha in ((9, 34), (5, 70)):
        p.setPen(
            QPen(rgba(acc, alpha), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
        p.drawPath(shape)
    p.setPen(QPen(acc, 1.5))
    p.setBrush(rgba(acc, 58))
    p.drawPath(shape)


def arrow(at, direction, size=9.0):
    """Small triangle at `at` pointing left (-1) or right (+1)."""
    path = QPainterPath()
    path.moveTo(at[0] + direction * size, at[1])
    path.lineTo(at[0] - direction * size * 0.35, at[1] - size * 0.85)
    path.lineTo(at[0] - direction * size * 0.35, at[1] + size * 0.85)
    path.closeSubpath()
    return path


def lit(p, bars, logo, colors, logo_clip=None, logo_at=None):
    """The DPI window's bars (zone 0) and the mark on the palm (zone 1)."""
    c = colors.get(0)
    for bar in bars:
        if c is not None:
            glow(p, bar.boundingRect().center(), 13, c, 120)
            p.setBrush(QColor(c).lighter(135))
        else:
            p.setBrush(QColor("#23252a"))
        p.setPen(QPen(QColor("#050506"), 0.6))
        p.drawPath(bar)
    c = colors.get(1)
    if logo is None:
        return
    at = logo_at or logo.boundingRect().center()
    p.setPen(Qt.PenStyle.NoPen)
    if c is not None:
        glow(p, at, 54, c, 60, logo_clip)
        glow(p, at, 30, c, 90, logo_clip)
        p.setBrush(QColor(c).lighter(125))
    else:
        p.setBrush(QColor("#17181b"))
        p.setPen(QPen(rgba("#ffffff", 26), 0.7))
    p.save()
    if logo_clip is not None:
        p.setClipPath(logo_clip)
    p.drawPath(logo)
    p.restore()


# ----------------------------------------------------------------------------- from above

TOP_SIZE = (340, 612)
_TK, _TX, _TY = 0.66, 10.0, 8.0


def _t(points):
    return poly(points, _TK, _TX, _TY)


def _ts(points, closed=True):
    return smooth(points, _TK, _TX, _TY, closed)


TOP = {
    "body": _ts(
        [
            (132, 134),
            (96, 190),
            (62, 262),
            (54, 335),
            (38, 400),
            (12, 470),
            (4, 560),
            (8, 650),
            (40, 705),
            (100, 748),
            (130, 810),
            (190, 872),
            (260, 897),
            (330, 890),
            (400, 855),
            (455, 770),
            (478, 680),
            (482, 560),
            (476, 420),
            (458, 270),
            (428, 142),
            (372, 92),
            (305, 55),
            (300, 104),
            (240, 104),
            (238, 66),
            (182, 98),
        ]
    ),
    "wing": _ts([(56, 400), (12, 470), (4, 560), (8, 650), (40, 705), (100, 748), (108, 640), (100, 540), (72, 498)]),
    "channel": _t([(240, 100), (302, 100), (322, 150), (322, 456), (238, 462), (238, 150)]),
    "left_click": _t([(238, 66), (182, 98), (132, 134), (124, 200), (120, 346), (137, 506), (238, 460)]),
    "right_click": _ts(
        [
            (305, 55),
            (372, 92),
            (428, 142),
            (446, 210),
            (460, 290),
            (470, 360),
            (476, 430),
            (472, 482),
            (400, 468),
            (322, 453),
            (322, 300),
            (322, 150),
        ]
    ),
    "g8": _t([(126, 139), (106, 152), (60, 262), (118, 270)]),
    "g7": _t([(60, 269), (118, 277), (121, 346), (64, 297)]),
    "led_panel": _t([(62, 300), (120, 350), (137, 506), (98, 523), (60, 342)]),
    "g5": _t([(50, 346), (62, 343), (96, 509), (76, 513), (46, 422)]),
    "g4": _t([(76, 519), (98, 515), (106, 628), (86, 637), (70, 566)]),
    "well": rounded(250, 188, 60, 156, 12, _TK, _TX, _TY),
    "wheel": rounded(258, 198, 44, 134, 10, _TK, _TX, _TY),
    "mode_btn": rounded(258, 360, 44, 42, 6, _TK, _TX, _TY),
    "g9": rounded(262, 420, 40, 50, 6, _TK, _TX, _TY),
    "band": _t(
        [
            (98, 523),
            (137, 506),
            (238, 460),
            (322, 453),
            (472, 482),
            (476, 503),
            (330, 472),
            (246, 487),
            (152, 537),
            (104, 562),
        ]
    ),
    "palm": _ts(
        [
            (104, 562),
            (152, 537),
            (246, 487),
            (330, 472),
            (476, 503),
            (482, 560),
            (478, 680),
            (455, 770),
            (400, 855),
            (330, 890),
            (260, 897),
            (190, 872),
            (130, 810),
            (100, 748),
            (106, 640),
        ]
    ),
}
TOP_LEDS = [
    _t([(84, 438), (97, 430), (100, 446), (88, 454)]),
    _t([(90, 472), (103, 464), (106, 480), (94, 488)]),
    _t([(96, 505), (109, 497), (112, 513), (100, 521)]),
]
TOP_LOGO_AT = (196 * _TK + _TX, 622 * _TK + _TY)
TOP_TILT = {10: (214 * _TK + _TX, 265 * _TK + _TY), 9: (346 * _TK + _TX, 265 * _TK + _TY)}
TOP_PARTS = {0: "left_click", 1: "right_click", 2: "wheel", 3: "g4", 4: "g5", 6: "g7", 7: "g8", 8: "g9"}


def _top_body(k):
    c = Canvas(TOP_SIZE, k)
    p = c.p
    T = TOP
    whole = (
        T["body"].united(T["wing"]).united(T["palm"]).united(T["right_click"]).united(T["left_click"]).united(T["g8"])
    )
    c.soft(whole, rgba("#000000", 150), 16, 9, 14)
    c.soft(whole, rgba("#000000", 190), 4, 2, 3)

    # Cable and its strain relief at the nose.
    cable = rounded(262, 0, 16, 70, 3, _TK, _TX, _TY)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(
        lin(
            cable.boundingRect().left(),
            0,
            cable.boundingRect().right(),
            0,
            (0, "#0d0d0f"),
            (0.4, "#34363a"),
            (1, "#0a0a0b"),
        )
    )
    p.drawPath(cable)
    p.save()
    p.setClipPath(cable)
    p.setPen(QPen(rgba("#000000", 150), 1.0))
    r = cable.boundingRect()
    y = r.top()
    while y < r.bottom():
        p.drawLine(QPointF(r.left() - 1, y + 5), QPointF(r.right() + 1, y - 2))
        p.drawLine(QPointF(r.left() - 1, y - 2), QPointF(r.right() + 1, y + 5))
        y += 3
    p.restore()
    panel(
        c,
        rounded(255, 40, 30, 66, 4, _TK, _TX, _TY),
        lin(178, 0, 198, 0, (0, "#141517"), (0.45, "#3a3c41"), (1, "#0e0e10")),
        light=(20, 1.2),
    )

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(lin(20, 60, 320, 600, (0, "#1c1d21"), (0.5, "#121316"), (1, "#09090a")))
    p.drawPath(whole)
    c.inner(whole, rgba("#000000", 170), 7, -5, -6)

    panel(
        c,
        T["wing"],
        lin(12, 280, 90, 500, (0, "#2c2e33"), (0.5, "#1e1f23"), (1, "#111214")),
        light=(30, 2.0),
        shade=(120, 6),
    )
    wb = T["wing"].boundingRect()
    grip(c, T["wing"], wb, fade=lambda x, y: max(0.0, min(1.0, (y - wb.top() - 30) / 50)))
    panel(
        c,
        T["channel"],
        lin(168, 0, 224, 0, (0, "#060607"), (0.5, "#17181b"), (1, "#060607")),
        light=(26, 1.0),
        shade=(90, 3),
    )
    panel(
        c,
        T["right_click"],
        lin(212, 44, 330, 320, (0, "#42454b"), (0.5, "#2c2e33"), (1, "#18191c")),
        light=(34, 1.5),
        shade=(140, 10),
    )
    panel(
        c,
        T["left_click"],
        lin(90, 50, 170, 340, (0, "#4a4d54"), (0.45, "#33353b"), (1, "#222327")),
        light=(40, 1.7),
        shade=(110, 7),
    )
    c.soft(T["left_click"], rgba("#ffffff", 20), 20, -22, -70, clip=T["left_click"])
    for name in ("g8", "g7"):
        r = T[name].boundingRect()
        panel(
            c,
            T[name],
            lin(
                r.left(),
                r.top(),
                r.right(),
                r.top() + r.height() * 0.3,
                (0, "#565961"),
                (0.45, "#3a3c43"),
                (0.5, "#141518"),
                (1, "#0b0b0d"),
            ),
            light=(60, 1.0),
            shade=(100, 2),
        )
    panel(
        c,
        T["led_panel"],
        lin(50, 200, 100, 350, (0, "#0a0a0c"), (0.5, "#1b1c20"), (1, "#08080a")),
        light=(40, 1.0),
        shade=(90, 2.5),
    )
    for name in ("g5", "g4"):
        r = T[name].boundingRect()
        panel(
            c,
            T[name],
            lin(r.left(), 0, r.right(), 0, (0, "#4a4c53"), (0.6, "#26282c"), (1, "#141517")),
            light=(70, 0.9),
            shade=(100, 2),
        )

    # Wheel in its well: a ribbed metal barrel.
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#050506"))
    p.drawPath(T["well"])
    r = T["wheel"].boundingRect()
    p.setBrush(
        lin(
            0,
            r.top(),
            0,
            r.bottom(),
            (0, "#17181a"),
            (0.25, "#55585e"),
            (0.45, "#9a9da3"),
            (0.6, "#5c5f64"),
            (0.85, "#232427"),
            (1, "#0e0e0f"),
        )
    )
    p.drawPath(T["wheel"])
    p.save()
    p.setClipPath(T["wheel"])
    y = r.top() + 2
    i = 0
    while y < r.bottom():
        t = (y - r.top()) / r.height()
        p.setPen(QPen(rgba("#000000", 170) if i % 2 else rgba("#ffffff", int(30 + 80 * math.sin(t * math.pi))), 1.4))
        p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        y += 2.4
        i += 1
    p.restore()
    c.inner(T["wheel"], rgba("#000000", 190), 4, 3, 0)
    c.inner(T["wheel"], rgba("#000000", 190), 4, -3, 0)
    p.setPen(SEAM)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(T["wheel"])
    for name in ("mode_btn", "g9"):
        r = T[name].boundingRect()
        panel(
            c, T[name], lin(0, r.top(), 0, r.bottom(), (0, "#4a4c53"), (1, "#1e1f23")), light=(50, 1.1), shade=(110, 2)
        )

    panel(
        c,
        T["band"],
        lin(70, 300, 320, 380, (0, "#0c0c0e"), (0.5, "#1d1e22"), (1, "#070708")),
        light=(50, 1.0),
        shade=(80, 2),
    )
    panel(
        c,
        T["palm"],
        lin(110, 330, 300, 600, (0, "#3a3c42"), (0.45, "#26282c"), (1, "#101113")),
        light=(34, 2.0),
        shade=(150, 13),
    )
    glow(p, QPointF(150, 390), 120, "#ffffff", 22, T["palm"])
    # The glossy spine that sweeps across the back of the palm.
    spine = _ts([(108, 700), (180, 722), (250, 736), (282, 780), (292, 893)], closed=False)
    p.save()
    p.setClipPath(T["palm"])
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(rgba("#000000", 200), 5.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPath(spine)
    p.setPen(QPen(rgba("#ffffff", 70), 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPath(spine.translated(-1.4, -1.4))
    p.restore()

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(rgba("#aeb2ba", 160))
    for text, at in (("G8", (100, 243)), ("G7", (104, 302)), ("G9", (282, 446))):
        p.drawPath(text_path(text, 8.5, (at[0] * _TK + _TX, at[1] * _TK + _TY)))
    p.setBrush(rgba("#9da1a9", 150))
    for index, direction in ((10, -1), (9, 1)):
        p.drawPath(arrow(TOP_TILT[index], direction, 5.5))
    ring = QPainterPath()
    ring.addEllipse(QPointF(280 * _TK + _TX, 381 * _TK + _TY), 5.5, 5.5)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(rgba("#aeb2ba", 150), 1.2))
    p.drawPath(ring)
    finish(c, whole, TOP_SIZE, (130, 190), (120, 170))
    return c.end()


_TOP_CACHE = PixmapCache(_top_body)


def _draw(painter, origin, scale, size, cache):
    device = painter.device()
    dpr = device.devicePixelRatioF() if device is not None else 1.0
    pm = cache.get(scale * dpr)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.translate(origin)
    painter.drawPixmap(QRectF(0, 0, size[0] * scale, size[1] * scale), pm, QRectF(pm.rect()))
    painter.scale(scale, scale)


def draw_top(painter, origin, scale, highlight=None, zone_colors=None, accent="#00b8fc"):
    painter.save()
    _draw(painter, origin, scale, TOP_SIZE, _TOP_CACHE)
    lit(painter, TOP_LEDS, text_path("G", 62, TOP_LOGO_AT), zone_colors or {}, TOP["palm"], QPointF(*TOP_LOGO_AT))
    if highlight in TOP_TILT:
        shape = arrow(TOP_TILT[highlight], -1 if highlight == 10 else 1, 10)
        painter.setPen(
            QPen(rgba(accent, 90), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
        painter.setBrush(QColor(accent))
        painter.drawPath(shape)
    elif highlight in TOP_PARTS:
        select(painter, TOP[TOP_PARTS[highlight]], accent)
    painter.restore()


# ----------------------------------------------------------------------------- from the left side

SIDE_SIZE = (584, 252)
_SK, _SX, _SY = 0.62, 12.0, 34.0


def _s(points):
    return poly(points, _SK, _SX, _SY)


def _ss(points, closed=True):
    return smooth(points, _SK, _SX, _SY, closed)


SIDE = {
    "body": _ss(
        [
            (66, 190),
            (110, 160),
            (200, 112),
            (300, 66),
            (380, 26),
            (450, 8),
            (540, 0),
            (620, 8),
            (700, 42),
            (790, 104),
            (850, 170),
            (888, 214),
            (878, 226),
            (820, 216),
            (776, 232),
            (740, 262),
            (690, 296),
            (600, 314),
            (500, 310),
            (400, 292),
            (300, 264),
            (200, 240),
            (150, 226),
            (100, 206),
        ]
    ),
    "front": _s(
        [
            (100, 186),
            (150, 150),
            (300, 100),
            (312, 188),
            (320, 200),
            (330, 272),
            (300, 264),
            (200, 240),
            (150, 226),
            (100, 206),
            (66, 190),
        ]
    ),
    "left_click": _s([(66, 190), (110, 160), (200, 112), (300, 66), (306, 84), (300, 100), (150, 150), (100, 186)]),
    "top_shell": _ss(
        [
            (446, 10),
            (540, 0),
            (620, 8),
            (700, 42),
            (790, 104),
            (850, 170),
            (888, 214),
            (878, 226),
            (820, 216),
            (780, 176),
            (720, 132),
            (668, 128),
            (660, 100),
            (580, 84),
            (548, 36),
        ]
    ),
    "g8": _s([(150, 144), (298, 98), (302, 120), (162, 158)]),
    "g7": _s([(304, 90), (440, 50), (448, 96), (306, 128)]),
    "led_panel": _s([(400, 112), (546, 36), (578, 84), (540, 108)]),
    "g5": _s([(372, 122), (528, 112), (524, 160), (388, 166)]),
    "g4": _s([(538, 112), (660, 100), (668, 128), (546, 152)]),
    "g6": _s([(312, 188), (396, 180), (466, 262), (440, 270), (320, 200)]),
    "rest": _ss(
        [
            (396, 180),
            (524, 164),
            (546, 156),
            (668, 131),
            (722, 150),
            (776, 232),
            (740, 262),
            (690, 296),
            (600, 312),
            (500, 306),
            (466, 262),
            (430, 220),
        ]
    ),
}
SIDE_LEDS = [
    _s([(462, 96), (480, 84), (484, 90), (466, 102)]),
    _s([(492, 86), (510, 74), (514, 80), (496, 92)]),
    _s([(522, 76), (540, 64), (544, 70), (526, 82)]),
]
SIDE_WHEEL = (272 * _SK + _SX, 54 * _SK + _SY, 46 * _SK)
SIDE_LOGO_AT = (640 * _SK + _SX, 30 * _SK + _SY)
SIDE_PARTS = {0: "left_click", 3: "g4", 4: "g5", 5: "g6", 6: "g7", 7: "g8"}


def _side_wheel():
    x, y, r = SIDE_WHEEL
    path = QPainterPath()
    path.addEllipse(QPointF(x, y), r, r)
    return path


def _side_body(k):
    c = Canvas(SIDE_SIZE, k)
    p = c.p
    S = SIDE
    whole = S["body"]
    wheel = _side_wheel()
    # Shadow on the desk under the whole length.
    c.soft(whole, rgba("#000000", 170), 13, 6, 13)
    c.soft(whole, rgba("#000000", 200), 4, 1, 4)

    # Cable and strain relief out of the nose.
    p.setPen(
        QPen(
            lin(0, 0, 110, 0, (0, "#111214"), (0.5, "#2c2e33"), (1, "#34363a")),
            5.2,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.FlatCap,
        )
    )
    p.drawLine(QPointF(0, 236 * _SK + _SY), QPointF(70 * _SK + _SX, 232 * _SK + _SY))
    panel(
        c,
        rounded(48, 218, 104, 28, 5, _SK, _SX, _SY),
        lin(0, 168, 0, 188, (0, "#3a3c41"), (1, "#111214")),
        light=(24, 1.1),
        toward=(0.2, 1.0),
    )

    # Wheel standing proud of the top, between the two main buttons.
    x, y, r = SIDE_WHEEL
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(lin(x - r, y - r, x + r, y + r, (0, "#5a5d62"), (0.35, "#2c2e32"), (1, "#0c0c0d")))
    p.drawPath(wheel)
    hub = QPainterPath()
    hub.addEllipse(QPointF(x, y), r * 0.62, r * 0.62)
    p.setBrush(lin(x - r, y - r, x + r, y + r, (0, "#9a9da3"), (0.5, "#55585e"), (1, "#1c1d20")))
    p.drawPath(hub)
    p.setPen(QPen(rgba("#000000", 170), 1.3))
    for i in range(48):
        a = math.radians(i * 7.5)
        p.drawLine(
            QPointF(x + (r - 5) * math.cos(a), y + (r - 5) * math.sin(a)),
            QPointF(x + r * math.cos(a), y + r * math.sin(a)),
        )
    p.setPen(SEAM)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(wheel)

    panel(
        c,
        whole,
        lin(0, 34, 0, 230, (0, "#34363b"), (0.4, "#1f2023"), (1, "#0b0b0d")),
        light=(34, 1.6),
        shade=(150, 9),
        toward=(0.2, 1.0),
    )
    panel(
        c,
        S["front"],
        lin(60, 120, 200, 200, (0, "#232428"), (0.5, "#17181b"), (1, "#0c0c0e")),
        light=(26, 1.2),
        shade=(120, 6),
        toward=(0.2, 1.0),
    )
    panel(
        c,
        S["left_click"],
        lin(60, 60, 190, 150, (0, "#33353a"), (0.5, "#4a4d54"), (1, "#2a2c30")),
        light=(44, 1.4),
        shade=(110, 4),
        toward=(0.2, 1.0),
    )
    panel(
        c,
        S["top_shell"],
        lin(0, 34, 0, 180, (0, "#44464d"), (0.5, "#2a2c30"), (1, "#141517")),
        light=(40, 1.8),
        shade=(140, 9),
        toward=(0.2, 1.0),
    )
    glow(p, QPointF(410, 70), 90, "#ffffff", 20, S["top_shell"])

    panel(
        c,
        S["rest"],
        lin(0, 130, 0, 232, (0, "#2a2c31"), (0.5, "#1b1c1f"), (1, "#0d0d0f")),
        light=(30, 1.6),
        shade=(130, 7),
        toward=(0.2, 1.0),
    )
    rb = S["rest"].boundingRect()
    grip(
        c,
        S["rest"],
        rb,
        step=6.6,
        fade=lambda gx, gy: (
            max(0.0, min(1.0, 1.25 - (gx - rb.left()) / (rb.width() * 0.8)))
            * max(0.0, min(1.0, (gy - rb.top() - 8) / 22))
        ),
    )
    for name in ("g8", "g7"):
        r2 = S[name].boundingRect()
        panel(
            c,
            S[name],
            lin(0, r2.top(), 0, r2.bottom(), (0, "#6a6d75"), (0.3, "#44474e"), (0.36, "#17181b"), (1, "#0b0b0d")),
            light=(60, 1.0),
            shade=(100, 2),
            toward=(0.2, 1.0),
        )
    panel(
        c,
        S["led_panel"],
        lin(250, 60, 370, 100, (0, "#101114"), (0.5, "#25272b"), (1, "#0a0a0c")),
        light=(50, 1.0),
        shade=(90, 2.5),
        toward=(0.2, 1.0),
    )
    for name in ("g5", "g4"):
        r2 = S[name].boundingRect()
        panel(
            c,
            S[name],
            lin(0, r2.top(), 0, r2.bottom(), (0, "#55585f"), (0.25, "#34363b"), (1, "#1a1b1e")),
            light=(70, 1.2),
            shade=(120, 3),
            toward=(0.2, 1.0),
        )
    r2 = S["g6"].boundingRect()
    panel(
        c,
        S["g6"],
        lin(0, r2.top(), 0, r2.bottom(), (0, "#5a5d64"), (0.2, "#303236"), (1, "#151619")),
        light=(70, 1.2),
        shade=(120, 3),
        toward=(0.2, 1.0),
    )

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(rgba("#aeb2ba", 165))
    for text, at, angle in (
        ("G5", (455, 142), -3),
        ("G4", (602, 127), -5),
        ("G8", (232, 130), -17),
        ("G7", (378, 92), -16),
    ):
        p.drawPath(text_path(text, 9.5, (at[0] * _SK + _SX, at[1] * _SK + _SY), angle))
    aim = QPainterPath()
    aim.addEllipse(QPointF(396 * _SK + _SX, 226 * _SK + _SY), 5, 5)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(rgba("#aeb2ba", 160), 1.2))
    p.drawPath(aim)
    finish(c, whole, SIDE_SIZE, (250, 70), (220, 70))
    return c.end()


_SIDE_CACHE = PixmapCache(_side_body)


def draw_side(painter, origin, scale, highlight=None, zone_colors=None, accent="#00b8fc"):
    painter.save()
    _draw(painter, origin, scale, SIDE_SIZE, _SIDE_CACHE)
    # From the side the palm mark is seen edge-on, as a glint on the crown.
    colors = zone_colors or {}
    lit(painter, SIDE_LEDS, None, colors)
    c = colors.get(1)
    if c is not None:
        glow(painter, QPointF(*SIDE_LOGO_AT), 34, c, 120, SIDE["top_shell"])
        painter.setPen(QPen(QColor(c).lighter(125), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(
            QPointF(SIDE_LOGO_AT[0] - 16, SIDE_LOGO_AT[1] - 3), QPointF(SIDE_LOGO_AT[0] + 16, SIDE_LOGO_AT[1] + 5)
        )
    if highlight == 2:
        painter.save()
        painter.setClipPath(_side_wheel().subtracted(SIDE["body"]))
        select(painter, _side_wheel(), accent)
        painter.restore()
    elif highlight in SIDE_PARTS:
        select(painter, SIDE[SIDE_PARTS[highlight]], accent)
    painter.restore()


def _at(points, k, dx, dy):
    return {i: (x * k + dx, y * k + dy, side) for i, (x, y, side) in points.items()}


TOP_VIEW = {
    "name": "From above",
    "size": TOP_SIZE,
    "draw": draw_top,
    "anchors": _at(
        {
            7: (96, 215, "L"),
            6: (94, 300, "L"),
            0: (180, 300, "L"),
            4: (66, 430, "L"),
            3: (90, 575, "L"),
            10: (214, 265, "L"),
            1: (400, 260, "R"),
            9: (346, 265, "R"),
            2: (280, 250, "R"),
            8: (282, 452, "R"),
        },
        _TK,
        _TX,
        _TY,
    ),
    "zones": _at({0: (97, 480, "L"), 1: (196, 622, "R")}, _TK, _TX, _TY),
}
SIDE_VIEW = {
    "name": "Left side",
    "size": SIDE_SIZE,
    "draw": draw_side,
    "anchors": _at(
        {
            0: (130, 158, "T"),
            7: (232, 128, "T"),
            2: (272, 24, "T"),
            6: (378, 90, "T"),
            5: (390, 228, "B"),
            4: (455, 142, "B"),
            3: (602, 127, "B"),
        },
        _SK,
        _SX,
        _SY,
    ),
    "zones": _at({0: (503, 83, "T"), 1: (640, 30, "T")}, _SK, _SX, _SY),
}

# What the device view needs of each drawing: its size, where each button's callout starts (profile
# button index -> x, y, side its label sits on) and the same for each lighting zone.
VIEWS = (TOP_VIEW, SIDE_VIEW)
