from __future__ import annotations

from typing import Dict, Tuple

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# Geometric 16x16 SVG icons rendered at 2x HiDPI
_SVG_ICONS: Dict[str, Tuple[str, bool]] = {
    # Exact geometric speaker cone + inner & outer sound wave arcs matching user's reference
    "speaker": (
        '<path d="M2.25 6.25H4.8L8.35 3.1V12.9L4.8 9.75H2.25V6.25Z"/>'
        '<path d="M10.55 5.4C11.45 6.45 11.45 9.55 10.55 10.6"/>'
        '<path d="M12.45 3.45C14.3 5.55 14.3 10.45 12.45 12.55"/>',
        False,
    ),
    "star_outline": (
        '<path d="M8 2.1L9.82 5.79L13.9 6.38L10.95 9.25L11.65 13.32L8 11.4L4.35 13.32L5.05 9.25L2.1 6.38L6.18 5.79L8 2.1Z"/>',
        False,
    ),
    "star_filled": (
        '<path d="M8 2.1L9.82 5.79L13.9 6.38L10.95 9.25L11.65 13.32L8 11.4L4.35 13.32L5.05 9.25L2.1 6.38L6.18 5.79L8 2.1Z"/>',
        True,
    ),
    "settings": (
        '<circle cx="8" cy="8" r="2.25"/>'
        '<path d="M8 2V3.3M8 12.7V14M2 8H3.3M12.7 8H14M3.76 3.76L4.68 4.68M11.32 11.32L12.24 12.24M12.24 3.76L11.32 4.68M4.68 11.32L3.76 12.24"/>',
        False,
    ),
    "pin_outline": (
        '<path d="M5.25 2.5H10.75L9.85 6.2L11.8 8.2V9.5H8.6V13.8L8 14.3L7.4 13.8V9.5H4.2V8.2L6.15 6.2L5.25 2.5Z"/>',
        False,
    ),
    "pin_filled": (
        '<path d="M5.25 2.5H10.75L9.85 6.2L11.8 8.2V9.5H8.6V13.8L8 14.3L7.4 13.8V9.5H4.2V8.2L6.15 6.2L5.25 2.5Z"/>',
        True,
    ),
    "copy": (
        '<rect x="5.5" y="5.5" width="7.75" height="7.75" rx="1.5"/>'
        '<path d="M3.75 10.5H3.5C2.8 10.5 2.25 9.95 2.25 9.25V3.5C2.25 2.8 2.8 2.25 3.5 2.25H9.25C9.95 2.25 10.5 2.8 10.5 3.5V3.75"/>',
        False,
    ),
    "close": (
        '<path d="M4.25 4.25L11.75 11.75M11.75 4.25L4.25 11.75"/>',
        False,
    ),
}

_CACHE: Dict[Tuple[str, str, int], QIcon] = {}


def get_icon(name: str, color: str = "#475569", size: int = 16) -> QIcon:
    key = (name, color, size)
    if key in _CACHE:
        return _CACHE[key]

    body, filled = _SVG_ICONS.get(name, _SVG_ICONS["speaker"])
    fill_attr = color if filled else "none"
    svg_xml = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 16 16" fill="{fill_attr}" stroke="{color}" stroke-width="1.6" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )

    dpr = 2
    px = size * dpr
    pix = QPixmap(px, px)
    pix.fill(Qt.GlobalColor.transparent)

    renderer = QSvgRenderer(QByteArray(svg_xml.encode("utf-8")))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p, QRectF(0, 0, px, px))
    p.end()

    pix.setDevicePixelRatio(float(dpr))
    ic = QIcon(pix)
    _CACHE[key] = ic
    return ic


def icon_sz_16() -> QSize:
    return QSize(16, 16)
