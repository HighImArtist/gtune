"""Pictures for devices GTune has no drawing of: a plain mouse from above (with places for its
buttons, so the assignment callouts still point somewhere sensible), a keyboard and a small unit for
anything else. Same light, shade and grain as the G502 and headset drawings; no model is imitated."""

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainterPath, QPen

from .g502 import _draw, finish, glow, lit, panel, rounded, select, smooth
from .paint import Canvas, PixmapCache, lin, rgba

# ----------------------------------------------------------------------------- mouse

MOUSE_SIZE = (300, 520)
M = {
    "body": smooth(
        [
            (150, 14),
            (212, 26),
            (254, 80),
            (270, 180),
            (268, 300),
            (252, 410),
            (212, 484),
            (150, 508),
            (88, 484),
            (48, 410),
            (32, 300),
            (30, 180),
            (46, 80),
            (88, 26),
        ],
        1.0,
    ),
    "left": smooth([(144, 16), (144, 120), (144, 236), (92, 248), (36, 232), (30, 180), (46, 80), (88, 28)], 1.0),
    "right": smooth([(156, 16), (212, 28), (254, 80), (270, 180), (264, 232), (208, 248), (156, 236), (156, 120)], 1.0),
    "wheel": rounded(137, 92, 26, 76, 9, 1.0),
    "top1": rounded(136, 184, 28, 26, 5, 1.0),
    "top2": rounded(136, 216, 28, 26, 5, 1.0),
    "side_front": smooth([(24, 196), (36, 194), (40, 250), (30, 254)], 1.0),
    "side_back": smooth([(26, 262), (40, 258), (48, 320), (36, 326)], 1.0),
    "right_front": smooth([(276, 196), (264, 194), (260, 250), (270, 254)], 1.0),
    "right_back": smooth([(274, 262), (260, 258), (252, 320), (264, 326)], 1.0),
    "palm": smooth(
        [
            (36, 240),
            (92, 256),
            (150, 244),
            (208, 256),
            (264, 240),
            (268, 300),
            (252, 410),
            (212, 484),
            (150, 508),
            (88, 484),
            (48, 410),
            (32, 300),
        ],
        1.0,
    ),
}
MOUSE_LED = [rounded(144, 250, 12, 5, 2, 1.0)]
MOUSE_LOGO_AT = (150, 372)
MOUSE_MARK = QPainterPath()  # a plain lit ring where a logo would be: no brand is drawn
MOUSE_MARK.addEllipse(QPointF(*MOUSE_LOGO_AT), 17, 17)
_hole = QPainterPath()
_hole.addEllipse(QPointF(*MOUSE_LOGO_AT), 11, 11)
MOUSE_MARK = MOUSE_MARK.subtracted(_hole)
# Where each place sits and on which side its label goes.
MOUSE_SLOTS = {
    "left": (92, 130, "L"),
    "right": (208, 130, "R"),
    "wheel": (150, 130, "R"),
    "side_front": (32, 224, "L"),
    "side_back": (37, 292, "L"),
    "top1": (150, 197, "R"),
    "top2": (150, 229, "R"),
    "right_front": (268, 224, "R"),
    "right_back": (263, 292, "R"),
    "extra1": (40, 350, "L"),
    "extra2": (48, 400, "L"),
    "extra3": (260, 350, "R"),
    "extra4": (252, 400, "R"),
    "extra5": (70, 450, "L"),
    "extra6": (230, 450, "R"),
    "extra7": (110, 486, "L"),
}
SPARE_SLOTS = (
    "top1",
    "top2",
    "right_front",
    "right_back",
    "extra1",
    "extra2",
    "extra3",
    "extra4",
    "extra5",
    "extra6",
    "extra7",
)
FACTORY_SLOTS = {
    1: ("left",),
    2: ("right",),
    3: ("wheel",),
    4: ("side_back", "right_back"),
    5: ("side_front", "right_front"),
}


def _mouse_body(k):
    c = Canvas(MOUSE_SIZE, k)
    p = c.p
    whole = M["body"]
    for name in ("side_front", "side_back", "right_front", "right_back"):
        whole = whole.united(M[name])
    c.soft(whole, rgba("#000000", 150), 16, 8, 13)
    c.soft(whole, rgba("#000000", 190), 4, 2, 3)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(lin(20, 20, 280, 500, (0, "#1c1d21"), (0.5, "#121316"), (1, "#09090a")))
    p.drawPath(whole)
    for name in ("side_front", "side_back", "right_front", "right_back"):
        r = M[name].boundingRect()
        panel(
            c, M[name], lin(r.left(), 0, r.right(), 0, (0, "#4a4c53"), (1, "#1c1d20")), light=(60, 1.0), shade=(100, 2)
        )
    panel(
        c,
        M["right"],
        lin(160, 20, 270, 240, (0, "#42454b"), (0.5, "#2c2e33"), (1, "#18191c")),
        light=(34, 1.5),
        shade=(140, 9),
    )
    panel(
        c,
        M["left"],
        lin(30, 20, 150, 240, (0, "#4a4d54"), (0.45, "#33353b"), (1, "#222327")),
        light=(40, 1.7),
        shade=(110, 7),
    )
    channel = rounded(144, 16, 12, 232, 4, 1.0)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#060607"))
    p.drawPath(channel)
    well = rounded(132, 86, 36, 88, 10, 1.0)
    p.drawPath(well)
    r = M["wheel"].boundingRect()
    p.setBrush(
        lin(
            0,
            r.top(),
            0,
            r.bottom(),
            (0, "#141516"),
            (0.3, "#3c3e43"),
            (0.5, "#6c6f75"),
            (0.7, "#3a3c40"),
            (1, "#0e0e0f"),
        )
    )
    p.drawPath(M["wheel"])
    p.save()
    p.setClipPath(M["wheel"])
    y = r.top() + 2
    while y < r.bottom():
        p.setPen(QPen(rgba("#000000", 150), 1.2))
        p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        y += 3.4
    p.restore()
    c.inner(M["wheel"], rgba("#000000", 180), 4, 3, 0)
    c.inner(M["wheel"], rgba("#000000", 180), 4, -3, 0)
    for name in ("top1", "top2"):
        r = M[name].boundingRect()
        panel(
            c, M[name], lin(0, r.top(), 0, r.bottom(), (0, "#44464d"), (1, "#1c1d20")), light=(50, 1.0), shade=(100, 2)
        )
    panel(
        c,
        M["palm"],
        lin(60, 240, 240, 500, (0, "#3a3c42"), (0.45, "#26282c"), (1, "#101113")),
        light=(34, 2.0),
        shade=(150, 13),
    )
    glow(p, QPointF(120, 300), 110, "#ffffff", 20, M["palm"])
    finish(c, whole, MOUSE_SIZE, (110, 150), (110, 150))
    return c.end()


_MOUSE_CACHE = PixmapCache(_mouse_body)


def draw_mouse(painter, origin, scale, highlight=None, zone_colors=None, accent="#00b8fc", slots=None):
    """`slots` maps a button index to its place on the drawing; `highlight` is a button index."""
    painter.save()
    _draw(painter, origin, scale, MOUSE_SIZE, _MOUSE_CACHE)
    lit(painter, MOUSE_LED, MOUSE_MARK, zone_colors or {}, M["palm"], QPointF(*MOUSE_LOGO_AT))
    slot = (slots or {}).get(highlight)
    if slot in M:
        select(painter, M[slot], accent)
    elif slot in MOUSE_SLOTS:
        x, y, _side = MOUSE_SLOTS[slot]
        ring = QPainterPath()
        ring.addEllipse(QPointF(x, y), 9, 9)
        select(painter, ring, accent)
    painter.restore()


def mouse_views(factory_buttons):
    """The view list a DeviceView wants, for a mouse known only by what its buttons do out of the box:
    `factory_buttons[i]` is the mouse button number (1 left ... 5 forward) button i sends, or None."""
    free = list(SPARE_SLOTS)
    slots = {}
    for index, button in enumerate(factory_buttons):
        for name in FACTORY_SLOTS.get(button, ()):
            if name not in slots.values():
                slots[index] = name
                break
    for index in range(len(factory_buttons)):
        if index not in slots:
            for name in free:
                if name not in slots.values():
                    slots[index] = name
                    break
    return (
        {
            "name": "From above",
            "size": MOUSE_SIZE,
            "draw": lambda p, o, s, highlight=None, zone_colors=None, accent="#00b8fc": draw_mouse(
                p, o, s, highlight, zone_colors, accent, slots
            ),
            "anchors": {i: MOUSE_SLOTS[name] for i, name in slots.items()},
            "zones": {0: (150, 252, "L"), 1: (150, 372, "R")},
        },
    )


# ----------------------------------------------------------------------------- keyboard

KEYBOARD_SIZE = (560, 230)


def _keyboard_body(k):
    c = Canvas(KEYBOARD_SIZE, k)
    p = c.p
    slab = rounded(8, 20, 544, 190, 14, 1.0)
    c.soft(slab, rgba("#000000", 160), 16, 6, 12)
    panel(
        c, slab, lin(0, 20, 0, 210, (0, "#3a3c42"), (0.5, "#24262a"), (1, "#121316")), light=(40, 1.6), shade=(140, 8)
    )
    rows = ((14, 1.0), (14, 1.0), (14, 1.0), (13, 1.0), (12, 1.0), (9, 1.0))
    y = 36
    for row, (count, _w) in enumerate(rows):
        x, key_h = 24.0, 23.0
        widths = [512 / count] * count
        if row == 5:
            widths = [44, 44, 44, 204, 44, 44, 44, 44]
        for w in widths:
            key = rounded(x + 1.5, y, w - 3, key_h, 4, 1.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#08080a"))
            p.drawPath(key.translated(0, 2))
            p.setBrush(lin(0, y, 0, y + key_h, (0, "#3d3f46"), (1, "#25262b")))
            p.drawPath(key)
            c.inner(key, rgba("#ffffff", 26), 1.0, 0.6, 0.9)
            x += w
        y += key_h + 5
    finish(c, slab, KEYBOARD_SIZE, (190, 70), (220, 60))
    return c.end()


_KEYBOARD_CACHE = PixmapCache(_keyboard_body)


def draw_keyboard(painter, origin, scale, lit_color=None, accent="#00b8fc"):
    painter.save()
    _draw(painter, origin, scale, KEYBOARD_SIZE, _KEYBOARD_CACHE)
    if lit_color is not None:
        glow(painter, QPointF(280, 120), 250, lit_color, 34, rounded(8, 20, 544, 190, 14, 1.0))
    painter.restore()


# ----------------------------------------------------------------------------- anything else

UNIT_SIZE = (260, 260)


def _unit_body(k):
    c = Canvas(UNIT_SIZE, k)
    body = rounded(40, 50, 180, 160, 34, 1.0)
    c.soft(body, rgba("#000000", 160), 16, 6, 12)
    panel(
        c,
        body,
        lin(40, 50, 220, 210, (0, "#44464d"), (0.5, "#2a2c30"), (1, "#141517")),
        light=(44, 1.8),
        shade=(140, 10),
    )
    ring = QPainterPath()
    ring.addEllipse(QPointF(130, 130), 38, 38)
    panel(c, ring, lin(92, 92, 168, 168, (0, "#17181b"), (1, "#2c2e33")), light=(30, 1.2), shade=(120, 4))
    finish(c, body, UNIT_SIZE, (100, 100), (80, 70))
    return c.end()


_UNIT_CACHE = PixmapCache(_unit_body)


def draw_unit(painter, origin, scale, accent="#00b8fc", powered=True):
    painter.save()
    _draw(painter, origin, scale, UNIT_SIZE, _UNIT_CACHE)
    lamp = QPainterPath()
    lamp.addEllipse(QPointF(130, 130), 5, 5)
    if powered:
        glow(painter, QPointF(130, 130), 22, accent, 120)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(accent) if powered else QColor("#23252a"))
    painter.drawPath(lamp)
    painter.restore()


def size_for(kind):
    return {"mouse": MOUSE_SIZE, "trackball": MOUSE_SIZE, "keyboard": KEYBOARD_SIZE}.get(kind, UNIT_SIZE)


def draw(painter, kind, rect, accent="#00b8fc", zone_colors=None):
    """Draw the picture for `kind` centred in `rect` (a QRectF), as large as fits."""
    w, h = size_for(kind)
    s = min(rect.width() / w, rect.height() / h)
    origin = QPointF(rect.center().x() - w * s / 2, rect.center().y() - h * s / 2)
    if kind in ("mouse", "trackball"):
        draw_mouse(painter, origin, s, zone_colors=zone_colors, accent=accent)
    elif kind == "keyboard":
        colors = [c for c in (zone_colors or {}).values() if c is not None]
        draw_keyboard(painter, origin, s, colors[0] if colors else None, accent)
    else:
        draw_unit(painter, origin, s, accent)
    return QRectF(origin.x(), origin.y(), w * s, h * s)
