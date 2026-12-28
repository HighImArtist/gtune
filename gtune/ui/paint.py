"""Painting helpers shared by the device pictures: soft-edged fills, inner light and shade, grain."""

import math
import random

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QGraphicsBlurEffect, QGraphicsPixmapItem, QGraphicsScene


def parse(d):
    """Path from a compact 'M x y L x y C x1 y1 x2 y2 x y Z' string."""
    path = QPainterPath()
    i, n = 0, len(d)
    while i < n:
        cmd = d[i]
        j = i + 1
        while j < n and d[j] not in "MLCZ":
            j += 1
        v = [float(t) for t in d[i + 1 : j].split()]
        if cmd == "M":
            path.moveTo(v[0], v[1])
        elif cmd == "L":
            for k in range(0, len(v), 2):
                path.lineTo(v[k], v[k + 1])
        elif cmd == "C":
            for k in range(0, len(v), 6):
                path.cubicTo(*v[k : k + 6])
        else:
            path.closeSubpath()
        i = j
    return path


def blur(img, radius):
    """Gaussian blur of a QImage."""
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(QPixmap.fromImage(img))
    effect = QGraphicsBlurEffect()
    effect.setBlurRadius(radius)
    effect.setBlurHints(QGraphicsBlurEffect.BlurHint.QualityHint)
    item.setGraphicsEffect(effect)
    scene.addItem(item)
    out = QImage(img.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    scene.render(p, QRectF(out.rect()), QRectF(img.rect()))
    p.end()
    return out


class Canvas:
    """A painter in drawing units over an image of `k` pixels per unit, with soft-edged helpers."""

    def __init__(self, size, k):
        self.k = k
        self.image = QImage(math.ceil(size[0] * k), math.ceil(size[1] * k), QImage.Format.Format_ARGB32_Premultiplied)
        self.image.fill(Qt.GlobalColor.transparent)
        self.p = QPainter(self.image)
        self.p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.p.scale(k, k)

    def end(self):
        self.p.end()
        return self.image

    def _layer(self, bounds, pad):
        r = bounds.adjusted(-pad, -pad, pad, pad)
        img = QImage(
            max(1, math.ceil(r.width() * self.k)),
            max(1, math.ceil(r.height() * self.k)),
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        img.fill(Qt.GlobalColor.transparent)
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.scale(self.k, self.k)
        q.translate(-r.left(), -r.top())
        return img, q, r

    def _stamp(self, img, r, clip=None, opacity=1.0, mode=None):
        p = self.p
        p.save()
        if clip is not None:
            p.setClipPath(clip, Qt.ClipOperation.IntersectClip)
        if mode is not None:
            p.setCompositionMode(mode)
        p.setOpacity(opacity)
        p.translate(r.left(), r.top())
        p.scale(1 / self.k, 1 / self.k)
        p.drawImage(0, 0, img)
        p.restore()

    def soft(self, path, color, radius, dx=0.0, dy=0.0, clip=None, pen=None, opacity=1.0, mode=None):
        """`path` filled (or stroked with `pen`) and blurred by `radius` units."""
        shape = path.translated(dx, dy)
        img, q, r = self._layer(shape.boundingRect(), radius * 2.5 + (pen.widthF() if pen else 0))
        if pen is None:
            q.fillPath(shape, QColor(color))
        else:
            q.strokePath(shape, pen)
        q.end()
        self._stamp(blur(img, radius * self.k), r, clip, opacity, mode)

    def inner(self, path, color, radius, dx, dy, opacity=1.0):
        """Shade just inside the edge of `path` that faces away from (dx, dy): an inner shadow or an
        inner light, depending on the colour."""
        img, q, r = self._layer(path.boundingRect(), radius * 2.5 + abs(dx) + abs(dy))
        q.fillRect(r, QColor(color))
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        q.fillPath(path.translated(dx, dy), QColor(0, 0, 0))
        q.end()
        self._stamp(blur(img, radius * self.k), r, path, opacity)


def lin(x0, y0, x1, y1, *stops):
    g = QLinearGradient(x0, y0, x1, y1)
    for at, color in stops:
        g.setColorAt(at, QColor(color))
    return g


def rgba(color, alpha):
    c = QColor(color)
    c.setAlpha(alpha)
    return c


_GRAIN = None


def grain():
    """Fine noise, so flat plastic reads as a moulded surface and gradients do not band."""
    global _GRAIN
    if _GRAIN is None:
        rnd = random.Random(502)
        img = QImage(96, 96, QImage.Format.Format_ARGB32)
        for y in range(96):
            for x in range(96):
                v = rnd.random()
                img.setPixelColor(
                    x, y, QColor(255, 255, 255, int(15 * v)) if v > 0.5 else QColor(0, 0, 0, int(34 * (0.5 - v)))
                )
        _GRAIN = img
    return _GRAIN


def add_grain(c, clip, size):
    """Lay the grain over everything inside `clip`."""
    p = c.p
    p.save()
    p.setClipPath(clip)
    p.scale(1 / c.k, 1 / c.k)
    p.fillRect(QRectF(0, 0, size[0] * c.k, size[1] * c.k), QBrush(grain()))
    p.restore()


class PixmapCache:
    """Finished pictures by pixels-per-unit, so a device is painted once per size."""

    def __init__(self, render):
        self.render = render
        self.items = {}

    def get(self, k, *key):
        key = (round(k, 3),) + key
        if key not in self.items:
            if len(self.items) > 6:
                self.items.clear()
            self.items[key] = QPixmap.fromImage(self.render(*key))
        return self.items[key]
