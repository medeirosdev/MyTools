"""Reusable GUI widgets: flow layout, file list, options form, crop dialog."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QHBoxLayout, QLabel, QLayout, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)

from ..registry import AUDIO_EXTS, IMAGE_EXTS, VIDEO_EXTS, Option
from ..utils import human_size
from .theme import ACCENT, MUTED, TEXT


class FlowLayout(QLayout):
    """Lays widgets out left to right, wrapping to new lines."""

    def __init__(self, parent=None, spacing: int = 14):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._layout(QRect(0, 0, width, 0), dry=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._layout(rect, dry=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _layout(self, rect, dry):
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line = area.x(), area.y(), 0
        sp = self._spacing
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            if x + hint.width() > area.right() + 1 and line > 0:
                x, y, line = area.x(), y + line + sp, 0
            if not dry:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + sp
            line = max(line, hint.height())
        return y + line - rect.y() + m.bottom()


THUMB = 44


def _thumbnail(path: Path) -> QPixmap | None:
    """Small preview: first page of a PDF or the image itself."""
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            import pymupdf

            with pymupdf.open(path) as doc:
                if doc.needs_pass or not doc.page_count:
                    return None
                page = doc[0]
                zoom = THUMB * 2 / max(page.rect.width, page.rect.height)
                pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        elif ext in IMAGE_EXTS:
            from PIL import Image, ImageOps

            with Image.open(path) as im:
                im.draft("RGB", (THUMB * 2, THUMB * 2))
                im = ImageOps.exif_transpose(im)
                im.thumbnail((THUMB * 2, THUMB * 2))
                im = im.convert("RGBA")
                img = QImage(im.tobytes("raw", "RGBA"), im.width, im.height, im.width * 4,
                             QImage.Format_RGBA8888).copy()
        else:
            return None
    except Exception:  # noqa: BLE001 - a preview is optional
        return None
    return _framed(QPixmap.fromImage(img))


def _framed(pm: QPixmap) -> QPixmap:
    """Center a preview on a rounded square tile."""
    dpr = 2.0
    out = QPixmap(THUMB * 2, THUMB * 2)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, out.width(), out.height()), 14, 14)
    p.setClipPath(path)
    p.fillRect(out.rect(), QColor("#2c2e36"))
    scaled = pm.scaled(out.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    p.drawPixmap((out.width() - scaled.width()) // 2, (out.height() - scaled.height()) // 2, scaled)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


def _type_icon(path: Path) -> QIcon:
    from .icons import pixmap

    ext = path.suffix.lower()
    name = ("file-text" if ext == ".pdf" else "image" if ext in IMAGE_EXTS else
            "film" if ext in VIDEO_EXTS else "music" if ext in AUDIO_EXTS else "file")
    tile = QPixmap(THUMB * 2, THUMB * 2)
    tile.fill(Qt.transparent)
    p = QPainter(tile)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#2c2e36"))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(0, 0, tile.width(), tile.height()), 14, 14)
    glyph = pixmap(name, MUTED, 22)
    p.drawPixmap(QRectF(tile.width() / 2 - 22, tile.height() / 2 - 22, 44, 44), glyph, QRectF(glyph.rect()))
    p.end()
    tile.setDevicePixelRatio(2.0)
    return QIcon(tile)


class FileList(QListWidget):
    """Drag-and-drop file list with previews; items can be reordered by dragging."""

    changed = Signal()
    browse = Signal()

    def __init__(self, extensions: list[str], multiple: bool, parent=None):
        super().__init__(parent)
        self.setObjectName("Files")
        self.extensions = [e.lower() for e in extensions]
        self.multiple = multiple
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setIconSize(QSize(THUMB, THUMB))
        self.setSpacing(1)
        self.setMinimumHeight(110)
        self.model().rowsMoved.connect(lambda *a: self.changed.emit())

        from .icons import icon

        self.drop_btn = QPushButton("  Selecionar arquivos", self.viewport())
        self.drop_btn.setObjectName("DropButton")
        self.drop_btn.setIcon(icon("plus", "#ffffff", 18))
        self.drop_btn.setCursor(Qt.PointingHandCursor)
        self.drop_btn.clicked.connect(self.browse.emit)
        self.changed.connect(self._refresh_empty)
        self._refresh_empty()

    def paths(self) -> list[Path]:
        return [Path(self.item(i).data(Qt.UserRole)) for i in range(self.count())]

    def add_paths(self, paths) -> int:
        existing = {str(p) for p in self.paths()}
        added = 0
        for p in self._expand(paths):
            if str(p) in existing:
                continue
            if not self.multiple:
                self.clear()
                existing.clear()
            size = human_size(p.stat().st_size) if p.exists() else ""
            item = QListWidgetItem(f"{p.name}\n{size}  ·  {p.parent}")
            item.setData(Qt.UserRole, str(p))
            item.setToolTip(str(p))
            thumb = _thumbnail(p)
            item.setIcon(QIcon(thumb) if thumb else _type_icon(p))
            self.addItem(item)
            existing.add(str(p))
            added += 1
            if not self.multiple:
                break
        self.changed.emit()
        return added

    def _expand(self, paths):
        for p in (Path(x).expanduser().resolve() for x in paths):
            if p.is_dir():
                yield from sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in self.extensions)
            elif p.is_file() and p.suffix.lower() in self.extensions:
                yield p

    def remove_selected(self):
        for item in self.selectedItems():
            self.takeItem(self.row(item))
        self.changed.emit()

    def clear_all(self):
        self.clear()
        self.changed.emit()

    def move_selected(self, delta: int):
        rows = sorted((self.row(i) for i in self.selectedItems()), reverse=delta > 0)
        for row in rows:
            new = row + delta
            if 0 <= new < self.count():
                item = self.takeItem(row)
                self.insertItem(new, item)
                item.setSelected(True)
        self.changed.emit()

    def _set_prop(self, name, value):
        if self.property(name) != value:
            self.setProperty(name, value)
            self.style().unpolish(self)
            self.style().polish(self)

    def _refresh_empty(self):
        empty = self.count() == 0
        self._set_prop("filled", not empty)
        self.drop_btn.setVisible(empty)
        self._place_button()
        self.viewport().update()

    def _place_button(self):
        vp = self.viewport().rect()
        self.drop_btn.adjustSize()
        self.drop_btn.move((vp.width() - self.drop_btn.width()) // 2, vp.height() // 2 + 26)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_button()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            self._set_prop("dragging", True)
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragLeaveEvent(self, e):
        self._set_prop("dragging", False)
        super().dragLeaveEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        self._set_prop("dragging", False)
        if e.mimeData().hasUrls():
            self.add_paths(u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile())
            e.acceptProposedAction()
        else:
            super().dropEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.count():
            return
        from .icons import pixmap

        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        vp = self.viewport().rect()
        cx, cy = vp.width() / 2, vp.height() / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#2c2e36"))
        p.drawEllipse(QPointF(cx, cy - 74), 34, 34)
        glyph = pixmap("upload", "#c9cad1", 30, 1.8)
        p.drawPixmap(QRectF(cx - 15, cy - 89, 30, 30), glyph, QRectF(glyph.rect()))
        f = p.font()
        f.setPointSizeF(12.5)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(TEXT))
        what = "os arquivos" if self.multiple else "o arquivo"
        p.drawText(QRectF(0, cy - 30, vp.width(), 24), Qt.AlignCenter, f"Arraste {what} aqui")
        f.setBold(False)
        f.setPointSizeF(9.5)
        p.setFont(f)
        p.setPen(QColor(MUTED))
        exts = " ".join(e.lstrip(".").upper() for e in self.extensions[:9])
        p.drawText(QRectF(0, cy - 6, vp.width(), 22), Qt.AlignCenter, exts)
        p.end()


class ColorField(QWidget):
    def __init__(self, value: str):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(value)
        self.btn = QPushButton()
        self.btn.setFixedSize(34, 30)
        self.btn.clicked.connect(self._pick)
        self.edit.textChanged.connect(self._sync)
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.btn)
        self._sync()

    def _sync(self):
        c = QColor(self.edit.text())
        if c.isValid():
            self.btn.setStyleSheet(f"background:{c.name()}; border-radius:6px;")

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.edit.text()), self, "Escolher cor")
        if c.isValid():
            self.edit.setText(c.name())

    def value(self):
        return self.edit.text()


class OptionsForm(QWidget):
    """Builds input widgets from a tool's option list."""

    changed = Signal()

    def __init__(self, options: list[Option], parent=None):
        super().__init__(parent)
        self.options = options
        self.form = QFormLayout(self)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.form.setRowWrapPolicy(QFormLayout.DontWrapRows)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.form.setVerticalSpacing(10)
        self.widgets: dict[str, QWidget] = {}
        for o in options:
            w = self._make(o)
            if o.help:
                w.setToolTip(o.help)
            self.widgets[o.name] = w
            if o.type == "bool":
                self.form.addRow(w)
            else:
                self.form.addRow(o.label, w)
        self._update_visibility()

    def _make(self, o: Option) -> QWidget:
        emit = lambda *a: (self._update_visibility(), self.changed.emit())  # noqa: E731
        if o.type == "bool":
            w = QCheckBox(o.label)
            w.setChecked(bool(o.default))
            w.toggled.connect(emit)
        elif o.type == "choice":
            w = QComboBox()
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(12)
            for value, label in o.choices or []:
                w.addItem(label, value)
            w.setCurrentIndex(max(0, w.findData(o.default)))
            w.currentIndexChanged.connect(emit)
        elif o.type == "int":
            w = QSpinBox()
            w.setButtonSymbols(QAbstractSpinBox.NoButtons)
            w.setRange(int(o.min if o.min is not None else -10**9), int(o.max if o.max is not None else 10**9))
            w.setValue(int(o.default or 0))
            w.valueChanged.connect(emit)
        elif o.type == "float":
            w = QDoubleSpinBox()
            w.setButtonSymbols(QAbstractSpinBox.NoButtons)
            w.setDecimals(1)
            w.setRange(o.min if o.min is not None else -1e9, o.max if o.max is not None else 1e9)
            w.setValue(float(o.default or 0))
            w.valueChanged.connect(emit)
        elif o.type == "color":
            w = ColorField(o.default or "#000000")
            w.edit.textChanged.connect(emit)
        else:
            w = QLineEdit(str(o.default or ""))
            if o.type == "password":
                w.setEchoMode(QLineEdit.Password)
            if o.help:
                w.setPlaceholderText(o.help)
            w.textChanged.connect(emit)
        return w

    def value(self, name: str):
        w = self.widgets[name]
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, QComboBox):
            return w.currentData()
        if isinstance(w, (QSpinBox, QDoubleSpinBox)):
            return w.value()
        if isinstance(w, ColorField):
            return w.value()
        return w.text()

    def set_value(self, name: str, value):
        w = self.widgets.get(name)
        if isinstance(w, (QSpinBox, QDoubleSpinBox)):
            w.setValue(value)
        elif isinstance(w, QComboBox):
            w.setCurrentIndex(max(0, w.findData(value)))
        elif isinstance(w, QCheckBox):
            w.setChecked(bool(value))
        elif isinstance(w, ColorField):
            w.edit.setText(str(value))
        elif isinstance(w, QLineEdit):
            w.setText(str(value))

    def values(self) -> dict:
        return {o.name: self.value(o.name) for o in self.options}

    def _update_visibility(self):
        for o in self.options:
            if o.show_if:
                dep, allowed = o.show_if
                self.form.setRowVisible(self.widgets[o.name], self.value(dep) in allowed)


# ---------------------------------------------------------------- crop

def load_preview(path: Path, max_side: int = 1600) -> tuple[QPixmap, float, tuple[int, int]]:
    """Load an image the same way the tools do (EXIF-rotated). Returns (pixmap, scale, full size)."""
    from ..core.image import open_image

    im = open_image(path).convert("RGBA")
    full = im.size
    scale = min(1.0, max_side / max(full))
    if scale < 1:
        im = im.resize((round(full[0] * scale), round(full[1] * scale)))
    data = im.tobytes("raw", "RGBA")
    qimg = QImage(data, im.width, im.height, im.width * 4, QImage.Format_RGBA8888).copy()
    return QPixmap.fromImage(qimg), scale, full


class CropView(QWidget):
    selectionChanged = Signal(QRect)

    def __init__(self, pixmap: QPixmap, aspect: float | None, parent=None):
        super().__init__(parent)
        self.pix = pixmap
        self.aspect = aspect
        self.sel = QRectF()
        self._origin: QPointF | None = None
        self.setMinimumSize(560, 400)
        self.setCursor(Qt.CrossCursor)

    def _target(self) -> tuple[QRectF, float]:
        size = self.pix.size().scaled(self.size(), Qt.KeepAspectRatio)
        x = (self.width() - size.width()) / 2
        y = (self.height() - size.height()) / 2
        return QRectF(x, y, size.width(), size.height()), size.width() / self.pix.width()

    def _to_pix(self, pos) -> QPointF:
        rect, s = self._target()
        x = min(max((pos.x() - rect.x()) / s, 0), self.pix.width())
        y = min(max((pos.y() - rect.y()) / s, 0), self.pix.height())
        return QPointF(x, y)

    def set_selection(self, rect: QRectF):
        self.sel = rect
        self.update()
        self.selectionChanged.emit(self.sel.toRect())

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._origin = self._to_pix(e.position())
            self.set_selection(QRectF(self._origin, self._origin))

    def mouseMoveEvent(self, e):
        if self._origin is None:
            return
        p = self._to_pix(e.position())
        dx, dy = p.x() - self._origin.x(), p.y() - self._origin.y()
        if self.aspect:
            if abs(dx) / self.aspect >= abs(dy):
                dy = (1 if dy >= 0 else -1) * abs(dx) / self.aspect
            else:
                dx = (1 if dx >= 0 else -1) * abs(dy) * self.aspect
            # keep inside the image while preserving the ratio
            max_x = self.pix.width() - self._origin.x() if dx >= 0 else self._origin.x()
            max_y = self.pix.height() - self._origin.y() if dy >= 0 else self._origin.y()
            k = min(1.0, max_x / abs(dx) if dx else 1.0, max_y / abs(dy) if dy else 1.0)
            dx, dy = dx * k, dy * k
        end = QPointF(self._origin.x() + dx, self._origin.y() + dy)
        self.set_selection(QRectF(self._origin, end).normalized())

    def mouseReleaseEvent(self, e):
        self._origin = None

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        rect, s = self._target()
        p.drawPixmap(rect.toRect(), self.pix)
        if self.sel.width() > 1 and self.sel.height() > 1:
            r = QRectF(rect.x() + self.sel.x() * s, rect.y() + self.sel.y() * s,
                       self.sel.width() * s, self.sel.height() * s)
            shade = QColor(0, 0, 0, 140)
            p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), r.top() - rect.top()), shade)
            p.fillRect(QRectF(rect.left(), r.bottom(), rect.width(), rect.bottom() - r.bottom()), shade)
            p.fillRect(QRectF(rect.left(), r.top(), r.left() - rect.left(), r.height()), shade)
            p.fillRect(QRectF(r.right(), r.top(), rect.right() - r.right(), r.height()), shade)
            p.setPen(QPen(QColor(ACCENT), 2))
            p.drawRect(r)
            p.setPen(QPen(QColor(255, 255, 255, 90), 1, Qt.DashLine))
            for i in (1, 2):
                p.drawLine(QPointF(r.left() + r.width() * i / 3, r.top()), QPointF(r.left() + r.width() * i / 3, r.bottom()))
                p.drawLine(QPointF(r.left(), r.top() + r.height() * i / 3), QPointF(r.right(), r.top() + r.height() * i / 3))
        p.end()


class CropDialog(QDialog):
    """Pick a crop rectangle on the image. ``result_box`` is in full-size pixels."""

    def __init__(self, path: Path, aspect: float | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Selecionar área: {path.name}")
        self.resize(980, 720)
        pix, self.scale, self.full = load_preview(path)
        self.view = CropView(pix, aspect)
        self.info = QLabel("Clique e arraste sobre a imagem para selecionar a área.")
        self.info.setObjectName("Muted")
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Usar esta área")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        row.addWidget(self.info, 1)
        row.addWidget(buttons)
        lay.addLayout(row)
        self.result_box: tuple[int, int, int, int] | None = None
        self.view.selectionChanged.connect(self._changed)

    def _changed(self, _):
        x, y, w, h = self.box()
        self.info.setText(f"X {x}   Y {y}   ·   {w} × {h} px   (imagem: {self.full[0]} × {self.full[1]})")

    def box(self) -> tuple[int, int, int, int]:
        r, s = self.view.sel, self.scale
        x, y = round(r.x() / s), round(r.y() / s)
        w = min(round(r.width() / s), self.full[0] - x)
        h = min(round(r.height() / s), self.full[1] - y)
        return x, y, w, h

    def accept(self):
        x, y, w, h = self.box()
        if w < 2 or h < 2:
            self.info.setText("Selecione uma área arrastando o mouse sobre a imagem.")
            return
        self.result_box = (x, y, w, h)
        super().accept()
