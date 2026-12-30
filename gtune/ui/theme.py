"""Palette, type and the Qt stylesheet. One dark world in the manner of G HUB: neutral near-black floor,
flat charcoal panels, square corners, a single cyan for selection and the primary action."""

import os

from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPalette

CANVAS = "#111214"
DEEP = "#0a0a0b"
PANEL = "#17181a"
RAISED = "#202124"
STRONG = "#2c2d31"
HAIRLINE = "#26272b"
HAIRLINE_STRONG = "#3a3b40"
INK = "#f4f5f6"
BODY = "#b9bcc2"
MUTED = "#8a8d94"
ACCENT = "#00b8fc"
ACCENT_HOVER = "#4dd0ff"
ACCENT_PRESS = "#0096cf"
ON_ACCENT = "#00141c"
SPOT = "#2c2e33"
SNIPER = "#ffad33"
SUCCESS = "#35d07f"
DANGER = "#ff5a52"

DISPLAY = "Barlow Semi Condensed"
TEXT = "Barlow"

FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "fonts")


def load_fonts():
    for name in sorted(os.listdir(FONT_DIR)):
        if name.endswith(".ttf"):
            QFontDatabase.addApplicationFont(os.path.join(FONT_DIR, name))


def font(size, weight=QFont.Weight.Normal, display=False, caps=False, spacing=0.0):
    f = QFont(DISPLAY if display else TEXT)
    f.setPointSizeF(size)
    f.setWeight(weight)
    if caps:
        f.setCapitalization(QFont.Capitalization.AllUppercase)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 100 + spacing)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def palette():
    p = QPalette()
    roles = {
        QPalette.ColorRole.Window: CANVAS,
        QPalette.ColorRole.WindowText: INK,
        QPalette.ColorRole.Base: PANEL,
        QPalette.ColorRole.AlternateBase: RAISED,
        QPalette.ColorRole.Text: INK,
        QPalette.ColorRole.Button: RAISED,
        QPalette.ColorRole.ButtonText: INK,
        QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: ON_ACCENT,
        QPalette.ColorRole.ToolTipBase: RAISED,
        QPalette.ColorRole.ToolTipText: INK,
        QPalette.ColorRole.PlaceholderText: MUTED,
        QPalette.ColorRole.Mid: MUTED,
        QPalette.ColorRole.Dark: DEEP,
        QPalette.ColorRole.Light: STRONG,
        QPalette.ColorRole.Link: ACCENT,
    }
    for role, hexcolor in roles.items():
        p.setColor(role, QColor(hexcolor))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor("#5a5f67"))
    return p


QSS = f"""
* {{ font-family: "{TEXT}"; font-size: 10.5pt; color: {INK}; outline: none; }}
QMainWindow, QWidget#canvas {{ background: {CANVAS}; }}
QToolTip {{ background: {RAISED}; color: {INK}; border: 1px solid {HAIRLINE_STRONG}; padding: 6px 8px; }}

QWidget#topbar {{ background: {DEEP}; border-bottom: 1px solid {HAIRLINE}; }}
QWidget#rail {{ background: {DEEP}; border-right: 1px solid {HAIRLINE}; }}
QWidget#panel {{ background: {PANEL}; }}
QWidget#footer {{ background: {DEEP}; border-top: 1px solid {HAIRLINE}; }}

QLabel#label {{ font-family: "{DISPLAY}"; font-weight: 600; font-size: 9pt; color: {MUTED};
 }}
QLabel#title {{ font-family: "{DISPLAY}"; font-weight: 500; font-size: 17pt; }}
QLabel#body {{ color: {BODY}; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#warn {{ color: {SNIPER}; }}
QLabel#value {{ font-family: "{DISPLAY}"; font-weight: 600; font-size: 13pt; }}
QLabel#hero {{ font-family: "{DISPLAY}"; font-weight: 500; font-size: 44pt; }}
QLabel#state {{ font-family: "{DISPLAY}"; font-weight: 600; font-size: 12pt; }}

QPushButton {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2a2c30, stop:1 #1c1d20);
              border: 1px solid {HAIRLINE_STRONG}; border-top-color: #4c4e55; border-radius: 4px;
              padding: 8px 16px; color: {INK}; font-family: "{DISPLAY}"; font-weight: 600; font-size: 10.5pt; }}
QPushButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #34363b, stop:1 #24252a);
                    border-color: #5d6068; }}
QPushButton:pressed {{ background: #17181a; border-color: {HAIRLINE_STRONG}; }}
QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: #5a5f67; border-color: {HAIRLINE}; background: {PANEL}; }}
QPushButton#primary {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3dccff, stop:1 #00a6e6);
                      color: {ON_ACCENT}; border: 1px solid #00a6e6; border-top-color: #7fdcff; font-weight: 600;
                      padding: 8px 22px; border-radius: 4px; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #6fd9ff, stop:1 #1fb6f2); }}
QPushButton#primary:pressed {{ background: {ACCENT_PRESS}; }}
QPushButton#primary:disabled {{ background: {RAISED}; color: #5a5f67; border-color: {HAIRLINE}; }}
QPushButton#ghost {{ background: transparent; border: 1px solid transparent; color: {BODY}; font-family: "{TEXT}";
                    font-weight: 400; }}
QPushButton#ghost:hover {{ color: {INK}; background: {RAISED}; }}
QPushButton#ghost:focus {{ border-color: {ACCENT}; }}

QPushButton#seg {{ background: {PANEL}; border: 1px solid {HAIRLINE_STRONG}; border-radius: 0;
                  padding: 7px 14px; color: {BODY}; font-family: "{DISPLAY}"; font-weight: 600; }}
QPushButton#seg:hover {{ color: {INK}; background: {RAISED}; }}
QPushButton#seg:checked {{ background: {ACCENT}; color: {ON_ACCENT}; border-color: {ACCENT}; }}
QPushButton#seg:focus {{ border-color: {ACCENT}; }}
QPushButton#seg[first="true"] {{ border-top-left-radius: 3px; border-bottom-left-radius: 3px; }}
QPushButton#seg[last="true"] {{ border-top-right-radius: 3px; border-bottom-right-radius: 3px; }}

QPushButton#command {{ font-family: "{TEXT}"; font-weight: 400; text-align: left; background: transparent; border: none; border-left: 2px solid transparent;
                      border-radius: 0; padding: 10px 12px; color: {BODY}; }}
QPushButton#command:hover {{ background: {RAISED}; color: {INK}; border-color: transparent; }}
QPushButton#command:focus {{ background: {RAISED}; }}
QPushButton#command:checked {{ background: rgba(0,184,252,0.13); color: {INK}; border-left: 2px solid {ACCENT}; }}

QPushButton#tab {{ background: transparent; border: none; border-bottom: 2px solid transparent; border-radius: 0;
                  padding: 8px 1px 7px 1px; color: {MUTED}; font-family: "{DISPLAY}"; font-weight: 600; font-size: 9.5pt; }}
QPushButton#tab:hover {{ color: {INK}; border-color: transparent; }}
QPushButton#tab:focus {{ color: {INK}; border-bottom-color: {HAIRLINE_STRONG}; }}
QPushButton#tab:checked {{ color: {INK}; border-bottom-color: {ACCENT}; }}
QPushButton#tab:disabled {{ color: #5a5f67; }}

QToolButton#iconbtn {{ background: transparent; border: 1px solid {HAIRLINE_STRONG}; border-radius: 18px; padding: 7px; }}
QToolButton#iconbtn:hover {{ background: {RAISED}; border-color: #5a5d64; }}
QToolButton#iconbtn:pressed {{ background: {STRONG}; }}
QToolButton#iconbtn:focus {{ border-color: {ACCENT}; }}
QToolButton#iconbtn::menu-indicator {{ image: none; }}

QPushButton#profile {{ background: transparent; border: 1px solid transparent; border-radius: 3px; padding: 8px 14px;
                      color: {INK}; font-family: "{DISPLAY}"; font-weight: 600; font-size: 12pt; }}
QPushButton#profile:hover {{ background: {RAISED}; border-color: {HAIRLINE_STRONG}; }}
QPushButton#profile:focus {{ border-color: {ACCENT}; }}
QPushButton#profile::menu-indicator {{ image: none; }}

QPushButton#chip {{ background: transparent; border: 1px solid {HAIRLINE_STRONG}; border-radius: 3px;
                   padding: 5px 12px; color: {BODY}; font-weight: 500; }}
QPushButton#chip:hover {{ color: {INK}; }}
QPushButton#chip:checked {{ background: rgba(0,184,252,0.16); border-color: {ACCENT}; color: {INK}; }}

QPushButton#swatch {{ border: 2px solid {PANEL}; border-radius: 15px; padding: 0; min-width: 26px; min-height: 26px; }}
QPushButton#swatch:checked {{ border: 2px solid {INK}; }}
QPushButton#swatch:focus {{ border: 2px solid {ACCENT}; }}

QLineEdit, QSpinBox, QComboBox {{ background: {RAISED}; border: 1px solid {HAIRLINE_STRONG}; border-radius: 3px;
                                 padding: 6px 10px; selection-background-color: {ACCENT}; selection-color: {ON_ACCENT}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QLineEdit:disabled, QSpinBox:disabled {{ color: #5a5f67; background: {PANEL}; border-color: {HAIRLINE}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {HAIRLINE_STRONG}; selection-background-color: {STRONG};
                               selection-color: {INK}; padding: 4px; }}

QSlider::groove:horizontal {{ height: 4px; background: {STRONG}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {INK}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QSlider::handle:horizontal:focus {{ background: {ACCENT_HOVER}; }}
QSlider::groove:horizontal:disabled {{ background: {HAIRLINE}; }}
QSlider::sub-page:horizontal:disabled {{ background: {HAIRLINE_STRONG}; }}
QSlider::handle:horizontal:disabled {{ background: #4a4f56; }}

QCheckBox {{ spacing: 10px; color: {BODY}; }}
QCheckBox::indicator {{ width: 36px; height: 20px; image: url(@SWITCH_OFF@); }}
QCheckBox::indicator:checked {{ image: url(@SWITCH_ON@); }}
QCheckBox::indicator:disabled {{ image: url(@SWITCH_DISABLED@); }}
QCheckBox:focus {{ color: {INK}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {STRONG}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #474c53; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {STRONG}; border-radius: 3px; min-width: 40px; }}
QScrollBar::handle:horizontal:hover {{ background: #474c53; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}

QMenu {{ background: {RAISED}; border: 1px solid {HAIRLINE_STRONG}; padding: 6px; }}
QMenu::item {{ padding: 8px 18px; border-radius: 4px; color: {BODY}; }}
QMenu::item:selected {{ background: {STRONG}; color: {INK}; }}
QMenu::separator {{ height: 1px; background: {HAIRLINE}; margin: 6px 4px; }}

QMessageBox, QDialog, QColorDialog, QFileDialog {{ background: {PANEL}; }}
QStatusBar {{ background: {DEEP}; color: {MUTED}; }}
QStatusBar::item {{ border: none; }}
"""


def _write_if_changed(path, data):
    try:
        with open(path, "rb") as f:
            if f.read() == data:
                return
    except OSError:
        pass
    with open(path, "wb") as f:
        f.write(data)


def switch_images():
    """Render the toggle-switch images Qt stylesheets need, return the finished stylesheet."""
    from PyQt6.QtCore import QBuffer, QRectF, Qt
    from PyQt6.QtGui import QImage, QPainter

    cache = os.path.join(os.path.expanduser("~/.cache"), "gtune")
    os.makedirs(cache, mode=0o700, exist_ok=True)
    paths = {}
    for key, track, knob, right in (
        ("ON", ACCENT, ON_ACCENT, True),
        ("OFF", STRONG, BODY, False),
        ("DISABLED", RAISED, "#4a4f56", False),
    ):
        img = QImage(72, 40, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(track))
        p.drawRoundedRect(QRectF(0, 0, 72, 40), 20, 20)
        p.setBrush(QColor(knob))
        p.drawEllipse(QRectF(36 if right else 4, 4, 32, 32))
        p.end()
        path = os.path.join(cache, f"switch-{key.lower()}.png")
        png = QBuffer()
        png.open(QBuffer.OpenModeFlag.WriteOnly)
        img.save(png, "PNG")
        _write_if_changed(path, png.data().data())
        paths[key] = path
    qss = QSS
    for key, path in paths.items():
        qss = qss.replace(f"@SWITCH_{key}@", path)
    return qss
