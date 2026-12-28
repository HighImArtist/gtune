"""Custom widgets: device stage with callouts and a view pager, device tile, DPI track, EQ graph, tabs, rail."""

import math

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from . import art, g502, generic_art, prox
from . import theme as T


def tint(alpha):
    c = QColor(T.ACCENT)
    c.setAlpha(alpha)
    return c


def spotlight(p, center, radius, strength=1.0):
    """The soft pool of light a device sits in."""
    g = QRadialGradient(center, radius)
    for stop, alpha in ((0, 255), (0.45, 130), (1, 0)):
        c = QColor(T.SPOT)
        c.setAlpha(int(alpha * strength))
        g.setColorAt(stop, c)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(center, radius, radius)


class Stage(QWidget):
    """The open area beside the panel, lit from the middle so the device sits in a pool of light."""

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        spotlight(p, QPointF(self.width() / 2, self.height() / 2 - 10), max(self.width(), self.height()) * 0.6)


class RailButton(QAbstractButton):
    """Icon-only section button; the caption is its tooltip and accessible name."""

    def __init__(self, icon_name, caption, parent=None):
        super().__init__(parent)
        self.icon_name = icon_name
        self.setText(caption)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip(caption)
        self.setAccessibleName(caption)

    def sizeHint(self):
        return QSize(64, 58)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on, hover = self.isChecked(), self.underMouse()
        r = QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        if on or hover:
            p.setBrush(tint(26) if on else QColor(T.RAISED))
            p.drawRect(r)
        if on:
            p.setBrush(QColor(T.ACCENT))
            p.drawRect(QRectF(0, 0, 3, r.height()))
        if self.hasFocus():
            p.setPen(QPen(tint(120), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r.adjusted(5.5, 3.5, -3.5, -3.5))
        color = T.ACCENT if on else (T.INK if hover else T.MUTED)
        art.draw_icon(p, self.icon_name, QRectF(r.center().x() - 13, r.center().y() - 13, 26, 26), color)


class IconButton(QToolButton):
    """Round outline button with one line icon."""

    def __init__(self, icon_name, tip, parent=None):
        super().__init__(parent)
        self.setObjectName("iconbtn")
        self.setIcon(art.icon(icon_name, T.INK, 20))
        self.setIconSize(QSize(20, 20))
        self.setFixedSize(36, 36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tip)
        self.setAccessibleName(tip)


class Segmented(QWidget):
    """One choice out of a few: a joined button row, or (style="tab") underlined text tabs."""

    changed = pyqtSignal(object)

    def __init__(self, options, parent=None, style="seg"):
        """options: list of (value, label)."""
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0 if style == "seg" else 20)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.values = []
        for i, (value, label) in enumerate(options):
            b = QPushButton(label)
            b.setObjectName(style)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setProperty("first", i == 0)
            b.setProperty("last", i == len(options) - 1)
            if style == "tab":
                b.setFont(T.font(9.5, T.QFont.Weight.DemiBold, display=True, caps=True, spacing=8))
            self.group.addButton(b, i)
            lay.addWidget(b)
            self.values.append(value)
        if style == "tab":
            lay.addStretch(1)
        self.group.idClicked.connect(lambda i: self.changed.emit(self.values[i]))

    def set_value(self, value):
        if value in self.values:
            self.group.button(self.values.index(value)).setChecked(True)
        else:
            self.group.setExclusive(False)
            for b in self.group.buttons():
                b.setChecked(False)
            self.group.setExclusive(True)

    def value(self):
        i = self.group.checkedId()
        return self.values[i] if i >= 0 else None

    def set_enabled_value(self, value, enabled):
        self.group.button(self.values.index(value)).setEnabled(enabled)


class ProfilePicker(QPushButton):
    """The profile name in the top bar; click it for the list. Mirrors the bits of QComboBox the app uses."""

    currentIndexChanged = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("profile")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(T.font(12, T.QFont.Weight.DemiBold, display=True, caps=True, spacing=8))
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # chevron after the name
        self.setIcon(art.icon("chevron", T.BODY, 18))
        self.setIconSize(QSize(18, 18))
        self.setAccessibleName("Profile")
        self._items, self._index = [], -1
        self._menu = QMenu(self)
        self._menu.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.setMenu(self._menu)

    def clear(self):
        self._items, self._index = [], -1
        self._menu.clear()
        self.setText("")

    def addItem(self, text):
        index = len(self._items)
        self._items.append(text)
        self._menu.addAction(text).triggered.connect(lambda _c=False, k=index: self.setCurrentIndex(k))
        if self._index < 0:
            self.setCurrentIndex(0)

    def currentIndex(self):
        return self._index

    def setCurrentIndex(self, index):
        if not 0 <= index < len(self._items):
            return
        changed = index != self._index
        self._index = index
        self.setText(self._items[index])
        if changed:
            self.currentIndexChanged.emit(index)


# ----------------------------------------------------------------------------- device view


class DeviceView(QWidget):
    """The mouse on its stage with a labelled callout per button (assign mode) or per lighting zone
    (light mode). A device with more than one view gets a pager under it to flip between them."""

    selected = pyqtSignal(int)

    LABEL_W, LABEL_H, GAP, PAGER_H = 196, 46, 8, 62

    def __init__(self, mode="assign", views=None, parent=None):
        super().__init__(parent)
        self.mode = mode
        self.views = views or g502.VIEWS  # the drawings of this device and where its buttons are
        self.items = []  # [(name, action)] in button order
        self.current = 0
        self.view = 0
        self.zone_colors = {}
        self.zone_names = {0: "DPI indicator", 1: "Logo"}
        self._hits = []
        self.hover = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(620, 470)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.prev_btn = IconButton("chev_left", "Previous view (Page Up)", self)
        self.next_btn = IconButton("chev_right", "Next view (Page Down)", self)
        self.prev_btn.clicked.connect(lambda: self.set_view(self.view - 1))
        self.next_btn.clicked.connect(lambda: self.set_view(self.view + 1))
        self.pager_h = self.PAGER_H if len(self.views) > 1 else 0
        self.prev_btn.setVisible(bool(self.pager_h))
        self.next_btn.setVisible(bool(self.pager_h))

    # -- state
    def set_items(self, items):
        self.items = items
        self.update()

    def set_current(self, index):
        self.current = index
        self._reveal(index)
        self.update()

    def set_view(self, index):
        """Show another side of the mouse; the selection moves to a button that side shows."""
        self.view = index % len(self.views)
        self.hover = None
        spots = self._spots()
        if spots and self.current not in spots:
            self.current = next(iter(spots))
            self.selected.emit(self.current)
        self.update()

    def _spots(self, view=None):
        """index -> (x, y, side) for what the given (default: current) view shows."""
        v = self.views[self.view if view is None else view]
        if self.mode == "assign":
            return {i: a for i, a in v["anchors"].items() if i < len(self.items)}
        return v["zones"]

    def _reveal(self, index):
        if index in self._spots():
            return
        for k in range(len(self.views)):
            if index in self._spots(k):
                self.view = k
                return

    # -- layout
    def resizeEvent(self, _e):
        cx, y = self.width() / 2, self.height() - self.pager_h + 14
        self.prev_btn.move(int(cx - 124), int(y))
        self.next_btn.move(int(cx + 88), int(y))

    def _side_labels(self):
        """Width of a label beside the mouse and its gap to the drawing; both tighten on a narrow stage."""
        w = self.width()
        return max(150, min(self.LABEL_W, (w - 360) / 2)), (44 if w >= 760 else 28)

    def _geometry(self):
        dw, dh = self.views[self.view]["size"]
        w, h = self.width(), self.height() - self.pager_h
        sides = {s[2] for s in self._spots().values()}
        pad_x = sum(self._side_labels()) + 12 if sides & {"L", "R"} else 36
        pad_y = self.LABEL_H + 40 if sides & {"T", "B"} else 14
        scale = max(0.5, min((h - 2 * pad_y) / dh, (w - 2 * pad_x) / dw, 1.5))
        return QPointF((w - dw * scale) / 2, (h - dh * scale) / 2), scale, (dw * scale, dh * scale)

    def _callouts(self, origin, scale, size):
        """Return [(index, anchor QPointF, label QRectF, side)] with labels de-overlapped per side."""
        spots = self._spots()
        (W, gap), H = self._side_labels(), self.LABEL_H
        out = []

        def anchor(s):
            return QPointF(origin.x() + s[0] * scale, origin.y() + s[1] * scale)

        for side in ("L", "R"):
            group = sorted(((i, s) for i, s in spots.items() if s[2] == side), key=lambda e: e[1][1])
            if not group:
                continue
            top, bottom = origin.y(), origin.y() + size[1]
            ys = [origin.y() + s[1] * scale - H / 2 for _i, s in group]
            for k in range(1, len(ys)):
                ys[k] = max(ys[k], ys[k - 1] + H + self.GAP)
            overflow = ys[-1] + H - bottom
            if overflow > 0:
                ys = [y - overflow for y in ys]
                for k in range(len(ys) - 2, -1, -1):
                    ys[k] = min(ys[k], ys[k + 1] - H - self.GAP)
            ys = [max(top - 10, y) for y in ys]
            lx = origin.x() - gap - W if side == "L" else origin.x() + size[0] + gap
            for (i, s), ly in zip(group, ys):
                out.append((i, anchor(s), QRectF(lx, ly, W, H), side))

        for side in ("T", "B"):
            group = sorted(((i, s) for i, s in spots.items() if s[2] == side), key=lambda e: e[1][0])
            if not group:
                continue
            ax = [origin.x() + s[0] * scale for _i, s in group]
            W = min(self.LABEL_W, (self.width() - 24 - (len(group) - 1) * self.GAP) / len(group))

            def row(right_limit=None):
                xs = [a - W / 2 for a in ax]
                for k in range(1, len(xs)):
                    xs[k] = max(xs[k], xs[k - 1] + W + self.GAP)
                shift = sum(ax) / len(ax) - (xs[0] + xs[-1] + W) / 2
                limit = self.width() - 12 if right_limit is None else right_limit
                shift = min(shift, limit - (xs[-1] + W))
                shift = max(shift, 12 - xs[0])
                return [x + shift for x in xs]

            xs = row()
            ly = origin.y() - 36 - H if side == "T" else origin.y() + size[1] + 36
            # A view may let its top labels drop into free space beside the body, for shorter leaders.
            hint = self.views[self.view].get("top_labels") if side == "T" and self.mode == "assign" else None
            if hint:
                limit = origin.x() + hint[1] * scale
                low = row(limit)
                if low[-1] + W <= limit + 1:
                    xs, ly = low, origin.y() + hint[0] * scale - H
            for (i, s), lx in zip(group, xs):
                out.append((i, anchor(s), QRectF(lx, ly, W, H), side))
        return out

    # -- painting
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        origin, scale, size = self._geometry()
        view = self.views[self.view]
        if self.mode == "assign":
            view["draw"](p, origin, scale, highlight=self.current, zone_colors=self.zone_colors, accent=T.ACCENT)
        else:
            view["draw"](p, origin, scale, zone_colors=self.zone_colors, accent=T.ACCENT)
        self._hits = []
        name_font = T.font(8.5, T.QFont.Weight.DemiBold, display=True, caps=True, spacing=6)
        action_font = T.font(10.5, T.QFont.Weight.Medium)
        for i, anchor, rect, side in self._callouts(origin, scale, size):
            sel = i == self.current
            hov = i == self.hover
            p.setPen(QPen(QColor(T.ACCENT) if sel else QColor("#5d6068"), 1.3 if sel else 1))
            path = QPainterPath(anchor)
            if side in ("L", "R"):
                edge = rect.right() if side == "L" else rect.left()
                path.lineTo(QPointF(edge + (16 if side == "L" else -16), rect.center().y()))
                path.lineTo(QPointF(edge, rect.center().y()))
            else:
                edge = rect.bottom() if side == "T" else rect.top()
                x = min(max(anchor.x(), rect.left() + 20), rect.right() - 20)
                path.lineTo(QPointF(x, edge + (16 if side == "T" else -16)))
                path.lineTo(QPointF(x, edge))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setPen(QPen(QColor(T.CANVAS), 2))
            p.setBrush(QColor(T.ACCENT) if sel else QColor(T.INK))
            p.drawEllipse(anchor, 5 if sel else 4, 5 if sel else 4)

            p.setPen(QPen(QColor(T.ACCENT) if sel else QColor("#5d6068" if hov else T.HAIRLINE_STRONG), 1.2))
            fill = QColor(T.RAISED if (sel or hov) else T.DEEP)
            fill.setAlpha(245 if (sel or hov) else 225)
            p.setBrush(fill)
            p.drawRoundedRect(rect, 3, 3)
            if sel:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(T.ACCENT))
                p.drawRect(QRectF(rect.left(), rect.top(), 3, rect.height()))
            if self.mode == "assign":
                name, action = self.items[i]
            else:
                name, action = self.zone_names[i], self.zone_colors.get(i, None)
                action = action.name().upper() if isinstance(action, QColor) else "Off"
            inner = rect.adjusted(13, 6, -10, -6)
            p.setFont(name_font)
            p.setPen(QColor(T.ACCENT if sel else T.MUTED))
            fm = QFontMetrics(name_font)
            p.drawText(
                inner,
                Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                fm.elidedText(name, Qt.TextElideMode.ElideRight, int(inner.width())),
            )
            p.setFont(action_font)
            p.setPen(QColor(T.INK))
            fm = QFontMetrics(action_font)
            p.drawText(
                inner,
                Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft,
                fm.elidedText(action, Qt.TextElideMode.ElideRight, int(inner.width())),
            )
            self._hits.append((i, rect.adjusted(-4, -4, 4, 4), anchor))

        if self.pager_h:  # which view this is, one dot per view
            cx, y = self.width() / 2, self.height() - self.pager_h + 14
            p.setFont(T.font(9, T.QFont.Weight.DemiBold, display=True, caps=True, spacing=10))
            p.setPen(QColor(T.BODY))
            p.drawText(QRectF(cx - 84, y, 168, 22), Qt.AlignmentFlag.AlignCenter, view["name"])
            count = len(self.views)
            p.setPen(Qt.PenStyle.NoPen)
            for k in range(count):
                p.setBrush(QColor(T.ACCENT) if k == self.view else QColor(T.HAIRLINE_STRONG))
                p.drawEllipse(QPointF(cx + (k - (count - 1) / 2) * 14, y + 30), 3.2, 3.2)
        if self.hasFocus():
            p.setPen(QPen(tint(150), 1, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 3, 3)

    # -- input
    def _hit(self, pos):
        for i, rect, anchor in self._hits:
            if rect.contains(pos) or math.hypot(pos.x() - anchor.x(), pos.y() - anchor.y()) < 14:
                return i
        return None

    def mouseMoveEvent(self, e):
        h = self._hit(e.position())
        if h != self.hover:
            self.hover = h
            self.setCursor(Qt.CursorShape.PointingHandCursor if h is not None else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _e):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        h = self._hit(e.position())
        if h is not None:
            self.current = h
            self.selected.emit(h)
            self.update()

    def keyPressEvent(self, e):
        key = e.key()
        if self.pager_h and key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self.set_view(self.view + (1 if key == Qt.Key.Key_PageDown else -1))
            return
        order = []  # every button any view shows, view by view
        for k in range(len(self.views)):
            order += [i for i in self._spots(k) if i not in order]
        if not order or key not in (Qt.Key.Key_Down, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Left):
            return super().keyPressEvent(e)
        at = order.index(self.current) if self.current in order else 0
        step = 1 if key in (Qt.Key.Key_Down, Qt.Key.Key_Right) else -1
        self.current = order[(at + step) % len(order)]
        self._reveal(self.current)
        self.selected.emit(self.current)
        self.update()


class DeviceTile(QAbstractButton):
    """A device on the home screen: its picture in a pool of light, its name and one status line."""

    def __init__(self, kind, name, parent=None, width=420):
        super().__init__(parent)
        self.kind = kind
        self.sub, self.sub_color = "", T.MUTED
        self.zone_colors = {}
        self.charging = self.powered = False  # headset: cable in, switched on
        self.setText(name)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(width, 540)

    def set_sub(self, text, color=None):
        self.sub, self.sub_color = text, color or T.MUTED
        self.setAccessibleDescription(text)
        self.update()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        active = self.underMouse() or self.hasFocus()
        spotlight(p, QPointF(w / 2, 232), w / 2 - 2, 1.0 if active else 0.6)
        if self.kind.startswith("art:"):  # a device GTune has no drawing of
            generic_art.draw(
                p, self.kind[4:], QRectF(40, 40, w - 80, 380), accent=T.ACCENT, zone_colors=self.zone_colors
            )
        elif self.kind == "mouse":
            dw, dh = g502.TOP_SIZE
            s = 384 / dh
            g502.draw_top(p, QPointF(w / 2 - dw * s / 2, 38), s, zone_colors=self.zone_colors, accent=T.ACCENT)
        elif self.kind == "touchpad":
            dw, dh = art.TOUCHPAD_SIZE
            s = min(1.0, (w - 40) / dw)
            art.draw_touchpad(p, QPointF(w / 2 - dw * s / 2, 232 - dh * s / 2), s, accent=T.ACCENT, fingers=False)
        else:
            s = 386 / prox.SIZE[1]
            prox.draw(
                p,
                QPointF(w / 2 - prox.CUP.x() * s, 36),
                s,
                charging=self.charging,
                powered=self.powered,
                phase=0.3,
                accent=T.ACCENT,
            )
        p.setFont(T.font(15, T.QFont.Weight.DemiBold, display=True, caps=True, spacing=14))
        p.setPen(QColor(T.INK))
        p.drawText(QRectF(0, 444, w, 30), Qt.AlignmentFlag.AlignCenter, self.text())
        p.setFont(T.font(10.5))
        p.setPen(QColor(self.sub_color))
        p.drawText(QRectF(0, 476, w, 24), Qt.AlignmentFlag.AlignCenter, self.sub)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.ACCENT) if active else QColor(T.HAIRLINE_STRONG))
        bar = 64 if active else 28
        p.drawRect(QRectF(w / 2 - bar / 2, 516, bar, 2))


# ----------------------------------------------------------------------------- DPI track


class DpiTrack(QWidget):
    """Log-scale DPI rail with a draggable marker per enabled stage."""

    changed = pyqtSignal(int, int)  # slot, dpi
    picked = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lo, self.hi, self.step = 100, 25600, 50
        self.stages = [0] * 5
        self.default_slot = 0
        self.shift_slot = 0
        self.active = 0
        self.drag = None
        self.setMinimumHeight(132)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("DPI stages")

    def set_state(self, stages, default_slot, shift_slot, lo, hi, step):
        self.stages, self.default_slot, self.shift_slot = list(stages), default_slot, shift_slot
        self.lo, self.hi, self.step = lo, hi, step
        if not self.stages[self.active]:
            self.active = next((i for i, v in enumerate(self.stages) if v), 0)
        self.update()

    def _x(self, dpi):
        left, right = 40, self.width() - 40
        t = (math.log(dpi) - math.log(self.lo)) / (math.log(self.hi) - math.log(self.lo))
        return left + t * (right - left)

    def _dpi(self, x):
        left, right = 40, self.width() - 40
        t = min(1, max(0, (x - left) / (right - left)))
        dpi = math.exp(math.log(self.lo) + t * (math.log(self.hi) - math.log(self.lo)))
        return int(round(dpi / self.step) * self.step)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        y = 70
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.STRONG))
        p.drawRoundedRect(QRectF(40, y - 2, self.width() - 80, 4), 2, 2)
        enabled = [v for v in self.stages if v]
        if enabled:
            p.setBrush(QColor(T.ACCENT))
            p.drawRoundedRect(QRectF(40, y - 2, self._x(max(enabled)) - 40, 4), 2, 2)
        p.setFont(T.font(9, T.QFont.Weight.Medium))
        for tick in (100, 200, 400, 800, 1600, 3200, 6400, 12800, 25600):
            if self.lo <= tick <= self.hi:
                x = self._x(tick)
                p.setPen(QPen(QColor(T.HAIRLINE_STRONG), 1))
                p.drawLine(QPointF(x, y + 10), QPointF(x, y + 16))
                p.setPen(QColor(T.MUTED))
                p.drawText(QRectF(x - 30, y + 18, 60, 18), Qt.AlignmentFlag.AlignHCenter, f"{tick:,}".replace(",", " "))
        label_font = T.font(11, T.QFont.Weight.DemiBold, display=True)
        for slot, dpi in enumerate(self.stages):
            if not dpi:
                continue
            x = self._x(dpi)
            color = QColor(T.SNIPER) if slot == self.shift_slot else QColor(T.ACCENT)
            if slot == self.active:
                p.setPen(Qt.PenStyle.NoPen)
                halo = QColor(color)
                halo.setAlpha(60)
                p.setBrush(halo)
                p.drawEllipse(QPointF(x, y), 17, 17)
            p.setPen(QPen(QColor(T.INK), 2.5) if slot == self.default_slot else QPen(QColor(T.CANVAS), 2))
            p.setBrush(color)
            p.drawEllipse(QPointF(x, y), 11, 11)
            p.setPen(QColor(T.ON_ACCENT))
            p.setFont(T.font(9, T.QFont.Weight.Bold, display=True))
            p.drawText(QRectF(x - 11, y - 11, 22, 22), Qt.AlignmentFlag.AlignCenter, str(slot + 1))
            p.setFont(label_font)
            p.setPen(QColor(T.INK if slot == self.active else T.BODY))
            p.drawText(QRectF(x - 50, y - 46, 100, 22), Qt.AlignmentFlag.AlignHCenter, f"{dpi}")
        if self.hasFocus():
            p.setPen(QPen(QColor(T.ACCENT), 1, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 8, 8)

    def _nearest(self, x):
        best, dist = None, 20
        for slot, dpi in enumerate(self.stages):
            if dpi and abs(self._x(dpi) - x) < dist:
                best, dist = slot, abs(self._x(dpi) - x)
        return best

    def mousePressEvent(self, e):
        slot = self._nearest(e.position().x())
        if slot is not None:
            self.drag = slot
            self.active = slot
            self.picked.emit(slot)
            self.update()

    def mouseMoveEvent(self, e):
        if self.drag is None:
            slot = self._nearest(e.position().x())
            self.setCursor(Qt.CursorShape.SizeHorCursor if slot is not None else Qt.CursorShape.ArrowCursor)
            return
        self.stages[self.drag] = self._dpi(e.position().x())
        self.update()

    def mouseReleaseEvent(self, _e):
        if self.drag is not None:
            self.changed.emit(self.drag, self.stages[self.drag])
        self.drag = None

    def keyPressEvent(self, e):
        enabled = [i for i, v in enumerate(self.stages) if v]
        if not enabled:
            return
        if e.key() == Qt.Key.Key_Tab and enabled:
            return super().keyPressEvent(e)
        if e.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            k = enabled.index(self.active) if self.active in enabled else 0
            self.active = enabled[(k + (1 if e.key() == Qt.Key.Key_Down else -1)) % len(enabled)]
            self.picked.emit(self.active)
        elif e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            delta = self.step * (10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1)
            v = self.stages[self.active] + (delta if e.key() == Qt.Key.Key_Right else -delta)
            self.stages[self.active] = max(self.lo, min(self.hi, v))
            self.changed.emit(self.active, self.stages[self.active])
        else:
            return super().keyPressEvent(e)
        self.update()


# ----------------------------------------------------------------------------- EQ graph


class EqGraph(QWidget):
    """Response curve with one draggable node per band (`step` dB per notch)."""

    changed = pyqtSignal(list)

    def __init__(self, bands, response, parent=None):
        super().__init__(parent)
        self.bands = bands
        self.response = response
        self.gains = [0.0] * len(bands)
        self.active = None
        self.drag = None
        self.range = 12.0
        self.step = 0.5  # dB per notch; the headset's own equalizer takes whole dB
        self.setMinimumHeight(300)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Equalizer bands")

    def set_gains(self, gains):
        self.gains = [float(g) for g in gains]
        self.update()

    def _plot(self):
        return QRectF(56, 18, self.width() - 80, self.height() - 52)

    def _fx(self, f, r):
        lo, hi = math.log10(20), math.log10(20000)
        return r.left() + (math.log10(f) - lo) / (hi - lo) * r.width()

    def _gy(self, g, r):
        return r.center().y() - g / (self.range + 2) * (r.height() / 2)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._plot()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.PANEL))
        p.drawRoundedRect(r.adjusted(-8, -8, 8, 8), 10, 10)
        p.setFont(T.font(9, T.QFont.Weight.Medium))
        for db in (-12, -6, 0, 6, 12):
            y = self._gy(db, r)
            p.setPen(QPen(QColor(T.HAIRLINE_STRONG if db == 0 else T.HAIRLINE), 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(QColor(T.MUTED))
            p.drawText(
                QRectF(0, y - 9, r.left() - 14, 18),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{db:+d}" if db else "0 dB",
            )
        for f in self.bands:
            x = self._fx(f, r)
            p.setPen(QPen(QColor(T.HAIRLINE), 1))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setPen(QColor(T.MUTED))
            p.drawText(
                QRectF(x - 30, r.bottom() + 12, 60, 18),
                Qt.AlignmentFlag.AlignHCenter,
                f"{f // 1000}k" if f >= 1000 else str(f),
            )

        curve = QPainterPath()
        steps = max(2, int(r.width() / 3))
        for k in range(steps + 1):
            x = r.left() + r.width() * k / steps
            lo, hi = math.log10(20), math.log10(20000)
            f = 10 ** (lo + (hi - lo) * k / steps)
            y = self._gy(max(-self.range - 2, min(self.range + 2, self.response(f))), r)
            curve.moveTo(x, y) if k == 0 else curve.lineTo(x, y)
        fill = QPainterPath(curve)
        zero = self._gy(0, r)
        fill.lineTo(r.right(), zero)
        fill.lineTo(r.left(), zero)
        fill.closeSubpath()
        grad = QLinearGradient(0, r.top(), 0, r.bottom())
        top = QColor(T.ACCENT)
        top.setAlpha(70)
        mid = QColor(T.ACCENT)
        mid.setAlpha(8)
        grad.setColorAt(0, top)
        grad.setColorAt(0.5, mid)
        grad.setColorAt(1, top)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawPath(fill)
        p.setPen(QPen(QColor(T.ACCENT), 2.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(curve)

        for i, (f, g) in enumerate(zip(self.bands, self.gains)):
            pt = QPointF(self._fx(f, r), self._gy(g, r))
            on = i == self.active
            if on:
                halo = QColor(T.ACCENT)
                halo.setAlpha(60)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(halo)
                p.drawEllipse(pt, 15, 15)
                p.setPen(QColor(T.INK))
                p.setFont(T.font(10, T.QFont.Weight.DemiBold, display=True))
                p.drawText(
                    QRectF(pt.x() - 40, pt.y() - 38, 80, 18),
                    Qt.AlignmentFlag.AlignHCenter,
                    f"{g:+.1f} dB" if g else "0 dB",
                )
            p.setPen(QPen(QColor(T.CANVAS), 2))
            p.setBrush(QColor(T.INK if on else T.ACCENT))
            p.drawEllipse(pt, 7, 7)
        if self.hasFocus():
            p.setPen(QPen(QColor(T.ACCENT), 1, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 8, 8)

    def _node_at(self, pos):
        r = self._plot()
        best, dist = None, 26
        for i, f in enumerate(self.bands):
            d = abs(self._fx(f, r) - pos.x())
            if d < dist:
                best, dist = i, d
        return best

    def _gain_at(self, y):
        r = self._plot()
        g = (r.center().y() - y) / (r.height() / 2) * (self.range + 2)
        return max(-self.range, min(self.range, round(g / self.step) * self.step))

    def mousePressEvent(self, e):
        i = self._node_at(e.position())
        if i is not None:
            self.drag = self.active = i
            self.gains[i] = self._gain_at(e.position().y())
            self.changed.emit(list(self.gains))
            self.update()

    def mouseMoveEvent(self, e):
        if self.drag is None:
            self.setCursor(
                Qt.CursorShape.SizeVerCursor if self._node_at(e.position()) is not None else Qt.CursorShape.ArrowCursor
            )
            return
        g = self._gain_at(e.position().y())
        if g != self.gains[self.drag]:
            self.gains[self.drag] = g
            self.changed.emit(list(self.gains))
            self.update()

    def mouseReleaseEvent(self, _e):
        self.drag = None

    def mouseDoubleClickEvent(self, e):
        i = self._node_at(e.position())
        if i is not None:
            self.gains[i] = 0.0
            self.changed.emit(list(self.gains))
            self.update()

    def keyPressEvent(self, e):
        n = len(self.bands)
        if self.active is None:
            self.active = 0
        if e.key() == Qt.Key.Key_Left:
            self.active = (self.active - 1) % n
        elif e.key() == Qt.Key.Key_Right:
            self.active = (self.active + 1) % n
        elif e.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            step = self.step if e.key() == Qt.Key.Key_Up else -self.step
            self.gains[self.active] = max(-self.range, min(self.range, self.gains[self.active] + step))
            self.changed.emit(list(self.gains))
        else:
            return super().keyPressEvent(e)
        self.update()


# ----------------------------------------------------------------------------- mic level meter


class LevelMeter(QWidget):
    """Live input level (dBFS) read from a PipeWire node through pw-record, with a gate marker."""

    FLOOR = -80.0

    def __init__(self, parent=None):
        super().__init__(parent)
        from PyQt6.QtCore import QProcess

        self.proc = QProcess(self)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.level = self.FLOOR
        self.peak = self.FLOOR
        self.gate_db = None
        self.target = None
        self.setFixedHeight(54)
        self.setAccessibleName("Microphone level")

    def start(self, target):
        if self.target == target and self.proc.state() != self.proc.ProcessState.NotRunning:
            return
        self.stop()
        self.target = target
        self.proc.start(
            "pw-record", ["--target", target, "--rate", "16000", "--channels", "1", "--format", "s16", "--raw", "-"]
        )

    def stop(self):
        if self.proc.state() != self.proc.ProcessState.NotRunning:
            self.proc.terminate()
            self.proc.waitForFinished(500)
        self.target = None
        self.level = self.peak = self.FLOOR
        self.update()

    def _read(self):
        import array

        data = bytes(self.proc.readAllStandardOutput())
        if len(data) < 64:
            return
        samples = array.array("h", data[: len(data) // 2 * 2])
        rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768
        db = 20 * math.log10(rms) if rms > 0 else self.FLOOR
        self.level = max(db, self.level - 2.5)
        self.peak = max(db, self.peak - 0.6)
        self.update()

    def _x(self, db, r):
        t = (max(self.FLOOR, min(0.0, db)) - self.FLOOR) / -self.FLOOR
        return r.left() + t * r.width()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0, 8, self.width(), 14)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.STRONG))
        p.drawRoundedRect(r, 7, 7)
        if self.target:
            grad = QLinearGradient(r.left(), 0, r.right(), 0)
            grad.setColorAt(0, QColor(T.ACCENT))
            grad.setColorAt(0.8, QColor(T.SUCCESS))
            grad.setColorAt(0.95, QColor(T.SNIPER))
            grad.setColorAt(1, QColor(T.DANGER))
            p.setBrush(grad)
            fill = QRectF(r.left(), r.top(), self._x(self.level, r) - r.left(), r.height())
            if fill.width() > 1:
                p.drawRoundedRect(fill, 7, 7)
            p.setBrush(QColor(T.INK))
            p.drawRect(QRectF(self._x(self.peak, r) - 1, r.top(), 2, r.height()))
        if self.gate_db is not None:
            x = self._x(self.gate_db, r)
            p.setPen(QPen(QColor(T.SNIPER), 2))
            p.drawLine(QPointF(x, r.top() - 6), QPointF(x, r.bottom() + 6))
        p.setFont(T.font(8.5, T.QFont.Weight.Medium))
        p.setPen(QColor(T.MUTED))
        for db in (-80, -60, -40, -20, 0):
            x = self._x(db, r)
            align = (
                Qt.AlignmentFlag.AlignLeft
                if db == -80
                else (Qt.AlignmentFlag.AlignRight if db == 0 else Qt.AlignmentFlag.AlignHCenter)
            )
            box = QRectF(x - (0 if db == -80 else 60 if db == 0 else 30), r.bottom() + 8, 60, 16)
            p.drawText(box, align, f"{db} dB" if db else "0 dB")


# ----------------------------------------------------------------------------- battery gauge


def bolt_path(rect):
    """Lightning bolt filling `rect` (authored, not a glyph)."""
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    p = QPainterPath()
    pts = [(0.58, 0.0), (0.12, 0.56), (0.46, 0.56), (0.36, 1.0), (0.88, 0.40), (0.52, 0.40), (0.66, 0.0)]
    p.moveTo(x + pts[0][0] * w, y + pts[0][1] * h)
    for px, py in pts[1:]:
        p.lineTo(x + px * w, y + py * h)
    p.closeSubpath()
    return p


class BatteryGauge(QWidget):
    """Battery outline with a fill for the level; cyan with a bolt while charging."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.level = None
        self.charging = False
        self.setFixedSize(64, 30)

    def set_state(self, level, charging):
        self.level, self.charging = level, charging
        self.setAccessibleName(
            "Headset battery" + (f" {level}%" if level is not None else "") + (" charging" if charging else "")
        )
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(1, 3, self.width() - 9, self.height() - 6)
        p.setPen(QPen(QColor(T.HAIRLINE_STRONG if self.level is None else T.BODY), 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(body, 5, 5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.BODY if self.level is not None else T.HAIRLINE_STRONG))
        p.drawRoundedRect(QRectF(body.right() + 2, body.center().y() - 5, 4, 10), 1.5, 1.5)
        if self.level is None:
            return
        if self.charging:
            color = QColor(T.ACCENT)
        elif self.level <= 15:
            color = QColor(T.DANGER)
        elif self.level <= 30:
            color = QColor(T.SNIPER)
        else:
            color = QColor(T.SUCCESS)
        inner = body.adjusted(3.5, 3.5, -3.5, -3.5)
        fill = QRectF(inner.left(), inner.top(), max(2.0, inner.width() * self.level / 100), inner.height())
        p.setBrush(color)
        p.drawRoundedRect(fill, 2.5, 2.5)
        if self.charging:
            b = QRectF(body.center().x() - 7, body.top() + 2, 14, body.height() - 4)
            p.setPen(
                QPen(QColor(T.CANVAS), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            )
            p.setBrush(QColor(T.INK))
            p.drawPath(bolt_path(b))
