"""The first page: a tile for every device found."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .common import hbox, muted_text
from .widgets import (
    DeviceTile,
)


class TileRow(QScrollArea):
    """The row of device tiles; with more than fit, the wheel moves it sideways."""

    def wheelEvent(self, e):
        bar = self.horizontalScrollBar()
        if bar.maximum() > 0:
            bar.setValue(bar.value() - (e.angleDelta().y() or e.angleDelta().x()))
            e.accept()
        else:
            super().wheelEvent(e)


class HomeScreen(QWidget):
    """Every device that was found, side by side; pick one to set it up."""

    def __init__(self, open_device, rescan):
        super().__init__()
        self.open_device = open_device
        self.mouse = DeviceTile("mouse", "Mouse", width=344)
        self.headset = DeviceTile("headset", "Headset", width=344)
        self.touchpad = DeviceTile("touchpad", "Touchpad", width=344)
        self.row = QHBoxLayout()
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(28)
        inner = QWidget()
        inner.setLayout(self.row)
        self.scroll = TileRow()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.scroll.setWidget(inner)
        self.scroll.setFixedHeight(566)
        self.empty = muted_text("")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        again = QPushButton("Look for devices again")
        again.setObjectName("ghost")
        again.clicked.connect(rescan)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 20, 40, 24)
        lay.addStretch(1)
        lay.addWidget(self.scroll)
        lay.addWidget(self.empty)
        lay.addStretch(1)
        lay.addWidget(hbox("stretch", again, "stretch"))

    def set_tiles(self, tiles, note=""):
        """tiles: [(tile, screen index)], in the order to show them."""
        while self.row.count():
            item = self.row.takeAt(0)
            if item.widget():
                item.widget().setParent(None)
        self.row.addStretch(1)
        for tile, index in tiles:
            tile.setFixedWidth(344 if len(tiles) <= 3 else 286)  # four fit side by side; more scroll
            try:
                tile.clicked.disconnect()
            except TypeError:
                pass
            tile.clicked.connect(lambda _c=False, i=index: self.open_device(i))
            self.row.addWidget(tile)
            tile.show()
        self.row.addStretch(1)
        self.empty.setText(note)
        self.empty.setVisible(bool(note))
