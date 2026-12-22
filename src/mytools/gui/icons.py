"""Lucide line icons (ISC license, see assets/icons/LICENSE-lucide.txt), tinted at runtime."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..utils import resource_path


@lru_cache(maxsize=None)
def _svg(name: str) -> str:
    path = resource_path("assets", "icons", f"{name}.svg")
    if not path.exists():
        path = resource_path("assets", "icons", "file.svg")
    return path.read_text(encoding="utf-8")


def _dpr() -> float:
    screen = QGuiApplication.primaryScreen()
    return max(2.0, screen.devicePixelRatio() if screen else 1.0)


@lru_cache(maxsize=None)
def pixmap(name: str, color: str, size: int, stroke: float = 2.0) -> QPixmap:
    data = _svg(name).replace('stroke="currentColor"', f'stroke="{color}"')
    data = data.replace('stroke-width="2"', f'stroke-width="{stroke}"')
    renderer = QSvgRenderer(QByteArray(data.encode("utf-8")))
    dpr = _dpr()
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    renderer.render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, color: str = "#d9dae0", size: int = 18, disabled: str = "#5d6069") -> QIcon:
    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size), QIcon.Normal)
    ic.addPixmap(pixmap(name, color, size), QIcon.Active)
    ic.addPixmap(pixmap(name, disabled, size), QIcon.Disabled)
    return ic


def rgba(color: str, alpha: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha:.2f})"
