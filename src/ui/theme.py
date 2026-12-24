"""Colours, type, icons and the stylesheet."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..utils.config import asset_path

BG, RAIL, PANEL, RAISED = "#0C1416", "#081012", "#122022", "#1B2D30"
LINE, LINE_STRONG = "#20353A", "#37545A"
TEXT, MUTED = "#EFE9DC", "#95A9A6"
CORAL, CORAL_HOT, CORAL_DEEP = "#FF7A52", "#FF916F", "#E8623B"
MINT, AMBER, ROSE = "#62D2A6", "#F0C05A", "#FF6F82"
INK = "#1B0B05"             # text on coral

DISPLAY, BODY = "Saira Condensed", "Figtree"

_PATHS = {
    "play": '<path d="M7 4.5v15l12.5-7.5z" fill="{c}" stroke="none"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1.5" fill="{c}" stroke="none"/>',
    "home": '<path d="M4 11l8-7 8 7v9h-5.5v-6h-5v6H4z"/>',
    "settings": '<path d="M4 7h9M19 7h1M4 17h1M11 17h9"/><circle cx="16" cy="7" r="2.6"/><circle cx="8" cy="17" r="2.6"/>',
    "mods": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9"/>',
    "history": '<path d="M4 19h16M5 15l4-5 4 3 6-8"/>',
    "saves": '<path d="M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6"/>',
    "system": '<rect x="6" y="6" width="12" height="12" rx="1.5"/><path d="M9.5 3v3M14.5 3v3M9.5 18v3M14.5 18v3M3 9.5h3M3 14.5h3M18 9.5h3M18 14.5h3"/>',
    "folder": '<path d="M3.5 6h6l2 2.5h9V19h-17z"/>',
    "up": '<path d="M6 14.5l6-6 6 6"/>',
    "down": '<path d="M6 9.5l6 6 6-6"/>',
    "trash": '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 12.5h9l1-12.5"/>',
}


def icon_pixmap(name: str, color: str = TEXT, size: int = 20, ratio: float = 2.0) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{_PATHS[name].format(c=color)}</svg>')
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(pm.rect()))
    painter.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(name: str, color: str = TEXT, active: str | None = None) -> QIcon:
    ic = QIcon(icon_pixmap(name, color))
    if active:
        ic.addPixmap(icon_pixmap(name, active), QIcon.Normal, QIcon.On)
    return ic


def load_fonts() -> None:
    for f in asset_path("fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(f))


def display_font(px: int, weight: QFont.Weight = QFont.Bold) -> QFont:
    f = QFont(DISPLAY)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


_UP, _DOWN = (asset_path("icons", f"chevron-{d}.svg").as_posix() for d in ("up", "down"))

STYLE = f"""
* {{ font-family: "{BODY}", "Noto Sans", sans-serif; font-size: 14px; color: {TEXT}; }}
QMainWindow, QDialog, QMessageBox {{ background: {BG}; }}
QScrollArea, #page, #scrollBody {{ background: transparent; border: none; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE_STRONG}; padding: 5px 8px; }}

#rail {{ background: {RAIL}; border-right: 1px solid {LINE}; }}
#wordmark {{ font-family: "{DISPLAY}"; font-weight: 700; font-size: 25px; }}
#nav {{ text-align: left; padding: 10px 12px; border: 1px solid transparent; border-radius: 7px;
        background: transparent; color: {MUTED}; font-weight: 500; }}
#nav:hover {{ background: {PANEL}; color: {TEXT}; }}
#nav:checked {{ background: {RAISED}; color: {TEXT}; font-weight: 600; }}
#nav:focus {{ border-color: {LINE_STRONG}; }}

#title {{ font-family: "{DISPLAY}"; font-weight: 700; font-size: 34px; }}
#section {{ font-family: "{DISPLAY}"; font-weight: 600; font-size: 21px; }}
#figure {{ font-family: "{DISPLAY}"; font-weight: 600; font-size: 28px; }}
#rowTitle {{ font-weight: 600; }}
#muted {{ color: {MUTED}; }}
#small {{ color: {MUTED}; font-size: 13px; }}
#mono {{ font-family: "JetBrains Mono", "Hack", "DejaVu Sans Mono", monospace; font-size: 12px; color: {MUTED}; }}

#panel {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 10px; }}
#failure {{ background: #2A171B; border: 1px solid #6B2F3A; border-radius: 10px; }}
#notice {{ background: {RAISED}; border: 1px solid {LINE_STRONG}; border-radius: 10px; }}
#rule {{ background: {LINE}; border: none; }}

QPushButton {{ background: {RAISED}; border: 1px solid {LINE_STRONG}; border-radius: 7px;
               padding: 8px 15px; font-weight: 600; }}
QPushButton:hover {{ background: #233A3E; }}
QPushButton:pressed {{ background: {PANEL}; }}
QPushButton:focus {{ border-color: {TEXT}; }}
QPushButton:disabled {{ color: #5F7472; border-color: {LINE}; background: {PANEL}; }}
QPushButton#quiet {{ background: transparent; border-color: transparent; color: {MUTED}; }}
QPushButton#quiet:hover {{ background: {RAISED}; color: {TEXT}; }}
QPushButton#quiet:focus {{ border-color: {LINE_STRONG}; }}
QPushButton#iconOnly {{ padding: 6px; min-width: 20px; background: transparent; border-color: transparent; }}
QPushButton#iconOnly:hover {{ background: {RAISED}; }}
QPushButton#iconOnly:focus {{ border-color: {LINE_STRONG}; }}

QLineEdit, QComboBox, QSpinBox {{ background: {BG}; border: 1px solid {LINE_STRONG}; border-radius: 7px;
    padding: 7px 10px; selection-background-color: {CORAL}; selection-color: {INK}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {CORAL}; }}
QComboBox {{ padding-right: 28px; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{ image: url("{_DOWN}"); width: 12px; height: 12px; }}
QSpinBox {{ padding-right: 28px; min-width: 74px; }}
QSpinBox::up-button, QSpinBox::down-button {{ subcontrol-origin: border; width: 26px; border: none; background: transparent; }}
QSpinBox::up-button {{ subcontrol-position: top right; margin-top: 3px; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; margin-bottom: 3px; }}
QSpinBox::up-arrow {{ image: url("{_UP}"); width: 10px; height: 10px; }}
QSpinBox::down-arrow {{ image: url("{_DOWN}"); width: 10px; height: 10px; }}
QSpinBox:disabled, QComboBox:disabled {{ color: #5F7472; border-color: {LINE}; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {LINE_STRONG}; outline: none; padding: 4px;
    selection-background-color: {LINE_STRONG}; selection-color: {TEXT}; }}
QPlainTextEdit {{ background: {RAIL}; border: 1px solid {LINE}; border-radius: 8px; padding: 8px;
    font-family: "JetBrains Mono", "Hack", "DejaVu Sans Mono", monospace; font-size: 12px; color: {MUTED}; }}
QProgressBar {{ background: {LINE}; border: none; border-radius: 2px; }}
QProgressBar::chunk {{ background: {CORAL}; border-radius: 2px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {LINE_STRONG}; border-radius: 3px; min-height: 36px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {LINE_STRONG}; border-radius: 3px; min-width: 36px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: none; border: none; width: 0; height: 0; }}
"""
