"""About page: author, app info and credits."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from .. import __version__
from ..registry import CATEGORIES, CATEGORY_COLORS
from ..utils import resource_path
from .icons import icon, pixmap
from .theme import MUTED, SUCCESS
from .widgets import FlowLayout

AUTHOR = "Guilherme de Medeiros"
ROLE = "Criador do MyTools"
LINKEDIN = "https://www.linkedin.com/in/guilhermedemedeiros/"
LINKEDIN_BLUE = "#0a66c2"

CREDITS = [
    ("PySide6 / Qt", "interface"), ("PyMuPDF", "PDF"), ("pikepdf", "reparo de PDF"), ("Pillow", "imagens"),
    ("rembg + ONNX Runtime", "remover fundo"), ("pdf2docx", "PDF → Word"), ("openpyxl", "Excel"),
    ("FFmpeg", "vídeo e áudio"), ("LibreOffice", "Office → PDF"), ("Lucide", "ícones"),
]


def round_avatar(path, size: int) -> QPixmap:
    """Circular photo with a gradient ring."""
    dpr = 2.0
    px = round(size * dpr)
    out = QPixmap(px, px)
    out.fill(Qt.transparent)
    src = QPixmap(str(path))
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    ring = 5 * dpr
    grad = QLinearGradient(0, 0, px, px)
    grad.setColorAt(0, QColor("#ef4444"))
    grad.setColorAt(0.5, QColor("#a855f7"))
    grad.setColorAt(1, QColor("#3b82f6"))
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawEllipse(QRectF(0, 0, px, px))
    p.setBrush(QColor("#141519"))
    p.drawEllipse(QRectF(ring, ring, px - 2 * ring, px - 2 * ring))
    inner = QRectF(ring * 1.8, ring * 1.8, px - 3.6 * ring, px - 3.6 * ring)
    clip = QPainterPath()
    clip.addEllipse(inner)
    p.setClipPath(clip)
    if not src.isNull():
        scaled = src.scaled(inner.size().toSize(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        p.drawPixmap(int(inner.x() + (inner.width() - scaled.width()) / 2),
                     int(inner.y() + (inner.height() - scaled.height()) / 2), scaled)
    else:
        p.fillRect(inner, QColor("#2c2e36"))
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


def _card() -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("Panel")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(26, 22, 26, 22)
    lay.setSpacing(12)
    return card, lay


def _heading(text: str, icon_name: str) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    ic = QLabel()
    ic.setPixmap(pixmap(icon_name, MUTED, 15))
    lbl = QLabel(text)
    lbl.setObjectName("PanelTitle")
    lay.addWidget(ic)
    lay.addWidget(lbl)
    lay.addStretch()
    return w


class AboutPage(QWidget):
    def __init__(self, tool_count: int):
        super().__init__()
        self.setObjectName("Page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("Grid")
        center = QHBoxLayout(body)
        center.setContentsMargins(32, 30, 32, 30)
        col_w = QWidget()
        col_w.setMaximumWidth(720)
        col = QVBoxLayout(col_w)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(18)
        center.addStretch()
        center.addWidget(col_w, 10)
        center.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)

        title = QLabel("Sobre")
        title.setObjectName("PageTitle")
        col.addWidget(title)

        # ---- author
        card, lay = _card()
        lay.setContentsMargins(28, 30, 28, 30)
        row = QHBoxLayout()
        row.setSpacing(26)
        avatar = QLabel()
        avatar.setPixmap(round_avatar(resource_path("assets", "avatar.jpg"), 140))
        avatar.setFixedSize(140, 140)
        row.addWidget(avatar, 0, Qt.AlignVCenter)
        info = QVBoxLayout()
        info.setSpacing(6)
        info.addStretch()
        name = QLabel(AUTHOR)
        name.setStyleSheet("font-size: 21pt; font-weight: 800;")
        role = QLabel(ROLE)
        role.setObjectName("Muted")
        role.setStyleSheet("font-size: 11pt;")
        info.addWidget(name)
        info.addWidget(role)
        info.addSpacing(12)
        link = QPushButton("  Conectar no LinkedIn  ")
        link.setIcon(icon("linkedin-in", "#ffffff", 18))
        link.setIconSize(QSize(18, 18))
        link.setCursor(Qt.PointingHandCursor)
        link.setToolTip(LINKEDIN)
        link.setStyleSheet(
            f"QPushButton {{ background: {LINKEDIN_BLUE}; color: white; border: none; border-radius: 10px;"
            f" padding: 10px 16px; font-weight: 700; font-size: 10.5pt; }}"
            f"QPushButton:hover {{ background: #0b74db; }}")
        link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(LINKEDIN)))
        btn_row = QHBoxLayout()
        btn_row.addWidget(link)
        btn_row.addStretch()
        info.addLayout(btn_row)
        info.addStretch()
        row.addLayout(info, 1)
        lay.addLayout(row)
        col.addWidget(card)

        # ---- app
        card, lay = _card()
        lay.addWidget(_heading("SOBRE O MYTOOLS", "package"))
        text = QLabel("Um canivete suíço para PDF, imagens e mídia. Tudo roda no seu computador: "
                      "nenhum arquivo é enviado para a internet.")
        text.setWordWrap(True)
        text.setStyleSheet("font-size: 10.5pt; line-height: 140%;")
        lay.addWidget(text)
        stats = QGridLayout()
        stats.setHorizontalSpacing(12)
        stats.setVerticalSpacing(12)
        tiles = [(str(tool_count), "ferramentas", "#ececf1"), (str(len(CATEGORIES)), "categorias", "#ececf1"),
                 ("100%", "offline", SUCCESS), (f"v{__version__}", "versão", "#ececf1")]
        for i, (value, label, color) in enumerate(tiles):
            stats.addWidget(self._stat(value, label, color), 0, i)
        lay.addLayout(stats)
        dots = QHBoxLayout()
        dots.setSpacing(16)
        for cat, label in CATEGORIES.items():
            d = QLabel(f'<span style="color:{CATEGORY_COLORS[cat]}">●</span>&nbsp; {label}')
            d.setTextFormat(Qt.RichText)
            d.setObjectName("Muted")
            dots.addWidget(d)
        dots.addStretch()
        lay.addLayout(dots)
        col.addWidget(card)

        # ---- credits
        card, lay = _card()
        lay.addWidget(_heading("FEITO COM", "code-xml"))
        holder = QWidget()
        flow = FlowLayout(holder, spacing=8)
        flow.setContentsMargins(0, 0, 0, 0)
        for lib, what in CREDITS:
            chip = QLabel(f"<b>{lib}</b> <span style='color:{MUTED}'>· {what}</span>")
            chip.setTextFormat(Qt.RichText)
            chip.setStyleSheet("background: #24262d; border: 1px solid #383b45; border-radius: 9px; padding: 6px 10px;")
            flow.addWidget(chip)
        lay.addWidget(holder)
        thanks = QLabel(f'Feito com <span style="color:#ef4444">♥</span> no Brasil')
        thanks.setTextFormat(Qt.RichText)
        thanks.setObjectName("Muted")
        lay.addWidget(thanks)
        col.addWidget(card)
        col.addStretch()

    @staticmethod
    def _stat(value: str, label: str, color: str) -> QFrame:
        f = QFrame()
        f.setStyleSheet("QFrame { background: #24262d; border: 1px solid #2f323a; border-radius: 12px; }"
                        "QLabel { border: none; background: transparent; }")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(2)
        v = QLabel(value)
        v.setStyleSheet(f"font-size: 17pt; font-weight: 800; color: {color};")
        lbl = QLabel(label)
        lbl.setObjectName("Muted")
        lay.addWidget(v)
        lay.addWidget(lbl)
        return f
