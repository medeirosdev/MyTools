"""Live preview: runs the tool on reduced copies of the inputs and shows the result."""

from __future__ import annotations

import shutil
import tempfile
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QMovie, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from ..registry import IMAGE_EXTS, Cancelled, Tool, ToolError, run_tool
from ..utils import human_size
from .icons import icon, pixmap
from .theme import DANGER, FAINT, MUTED

MAX_SIDE = 1600         # images are scaled down to this for the preview
MAX_PDF_PAGES = 30      # long PDFs are cut to their first pages
MAX_INPUTS = 40
MAX_VIEWS = 80
DISPLAY_SIDE = 1600
TEXT_EXTS = {".txt", ".md", ".csv"}


@dataclass
class View:
    kind: str  # image | pdf | movie | text | info
    path: Path
    page: int = 0
    label: str = ""
    note: str = ""


# ------------------------------------------------------------------ worker

def _prepare(tool: Tool, inputs: list[Path], opts: dict, work: Path, cancel: threading.Event):
    """Reduced copies of large inputs, and pixel options scaled to match."""
    from PIL import Image

    notes = []
    if len(inputs) > MAX_INPUTS:
        inputs = inputs[:MAX_INPUTS]
        notes.append(f"primeiros {MAX_INPUTS} arquivos")

    sides = []
    for p in inputs:
        if p.suffix.lower() in IMAGE_EXTS:
            try:
                with Image.open(p) as im:
                    sides.append(max(im.size))
            except Exception:  # noqa: BLE001 - the tool will report it
                pass
    factor = MAX_SIDE / max(sides) if sides and max(sides) > MAX_SIDE else 1.0

    prepared = []
    for i, p in enumerate(inputs):
        if cancel.is_set():
            raise Cancelled()
        ext = p.suffix.lower()
        dst = work / "in" / f"{i:03d}" / p.name
        if ext in IMAGE_EXTS and factor < 1:
            from ..core.image import _format_for, open_image, save_image

            try:
                im = open_image(p)
                im = im.resize((max(1, round(im.width * factor)), max(1, round(im.height * factor))), Image.LANCZOS)
                dst.parent.mkdir(parents=True)
                save_image(im, dst, _format_for(p, "keep")[0], quality=92)
                prepared.append(dst)
                continue
            except Exception:  # noqa: BLE001
                pass
        elif ext == ".pdf":
            import pymupdf

            try:
                with pymupdf.open(p) as doc:
                    if not doc.needs_pass and doc.page_count > MAX_PDF_PAGES:
                        doc.select(list(range(MAX_PDF_PAGES)))
                        dst.parent.mkdir(parents=True)
                        doc.save(dst)
                        prepared.append(dst)
                        if f"primeiras {MAX_PDF_PAGES} páginas" not in notes:
                            notes.append(f"primeiras {MAX_PDF_PAGES} páginas")
                        continue
            except Exception:  # noqa: BLE001
                pass
        prepared.append(p)  # small enough: use the original as is

    opts = dict(opts)
    if factor < 1:
        for o in tool.options:
            value = opts.get(o.name)
            if o.is_px and value:
                scaled = max(1, round(value * factor))
                opts[o.name] = max(scaled, int(o.min or 0))
        notes.append(f"imagens reduzidas a {factor * 100:.0f}%")
    return prepared, opts, notes, factor


class PreviewWorker(QThread):
    ready = Signal(int, list, list, list, bool)  # generation, outputs, notes, logs, exact
    failed = Signal(int, str)

    def __init__(self, generation: int, tool: Tool, inputs: list[Path], opts: dict):
        super().__init__()
        self.generation, self.tool, self.inputs, self.opts = generation, tool, inputs, opts
        self.cancel = threading.Event()
        self.work = Path(tempfile.mkdtemp(prefix="mytools-preview-"))

    def run(self):
        logs: list[str] = []
        try:
            inputs, opts, notes, factor = _prepare(self.tool, self.inputs, self.opts, self.work, self.cancel)
            outs = run_tool(self.tool, inputs, self.work / "out", opts, on_log=logs.append, cancel_event=self.cancel)
            exact = factor == 1 and not notes
            self.ready.emit(self.generation, [str(p) for p in outs], notes, logs, exact)
        except Cancelled:
            pass
        except ToolError as e:
            self.failed.emit(self.generation, str(e))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(self.generation, f"Não foi possível gerar a prévia: {e}")


# ------------------------------------------------------------------ rendering

def _qimage_from_pil(im) -> QImage:
    im = im.convert("RGBA")
    return QImage(im.tobytes("raw", "RGBA"), im.width, im.height, im.width * 4, QImage.Format_RGBA8888).copy()


def load_image(path: Path) -> tuple[QPixmap, bool, tuple[int, int]]:
    """(pixmap for display, has transparency, real size)."""
    from PIL import Image, ImageOps

    with Image.open(path) as im:
        size = im.size
        im = ImageOps.exif_transpose(im)
        alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
        im.thumbnail((DISPLAY_SIDE, DISPLAY_SIDE))
        return QPixmap.fromImage(_qimage_from_pil(im)), alpha, size


@lru_cache(maxsize=64)
def render_pdf_page(path: str, page: int, mtime: float) -> QPixmap:
    import pymupdf

    with pymupdf.open(path) as doc:
        p = doc[page]
        zoom = DISPLAY_SIDE / max(p.rect.width, p.rect.height)
        pix = p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(img)


def build_views(paths: list[Path]) -> list[View]:
    import pymupdf
    from PIL import Image

    views: list[View] = []
    for p in paths:
        ext = p.suffix.lower()
        if ext == ".pdf":
            try:
                with pymupdf.open(p) as doc:
                    if doc.needs_pass:
                        views.append(View("info", p, label=p.name, note="PDF protegido por senha: a prévia não pode "
                                                                         "ser exibida, mas o arquivo será gerado."))
                        continue
                    n = doc.page_count
            except Exception:  # noqa: BLE001
                views.append(View("info", p, label=p.name, note="Não foi possível abrir este PDF."))
                continue
            views += [View("pdf", p, i, f"{p.name}  ·  página {i + 1} de {n}") for i in range(n)]
        elif ext in IMAGE_EXTS:
            animated = False
            if ext in (".gif", ".webp", ".png"):
                try:
                    with Image.open(p) as im:
                        animated = getattr(im, "n_frames", 1) > 1
                except Exception:  # noqa: BLE001
                    pass
            views.append(View("movie" if animated and ext in (".gif", ".webp") else "image", p, label=p.name))
        elif ext in TEXT_EXTS:
            views.append(View("text", p, label=p.name))
        else:
            views.append(View("info", p, label=p.name, note=f"Prévia não disponível para arquivos {ext}.\n"
                                                             "O arquivo será gerado ao executar."))
        if len(views) >= MAX_VIEWS:
            break
    return views


class Canvas(QWidget):
    """Draws a pixmap scaled to fit, over a checkerboard when it has transparency."""

    def __init__(self):
        super().__init__()
        self.pm: QPixmap | None = None
        self.checker = False
        self.setMinimumHeight(180)

    def set_pixmap(self, pm: QPixmap | None, checker: bool = False):
        self.pm, self.checker = pm, checker
        self.update()

    def paintEvent(self, e):
        if not self.pm or self.pm.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        area = self.rect().adjusted(14, 10, -14, -10)
        size = QSize(self.pm.width(), self.pm.height()).scaled(area.size(), Qt.KeepAspectRatio)
        target = QRectF(area.x() + (area.width() - size.width()) / 2,
                        area.y() + (area.height() - size.height()) / 2, size.width(), size.height())
        if self.checker:
            p.save()
            p.setClipRect(target)
            tile = 10
            light, dark = QColor("#3a3d46"), QColor("#2b2d34")
            y = int(target.top())
            row = 0
            while y < target.bottom():
                x = int(target.left())
                col = row % 2
                while x < target.right():
                    p.fillRect(x, y, tile, tile, light if col % 2 == 0 else dark)
                    x += tile
                    col += 1
                y += tile
                row += 1
            p.restore()
        p.drawPixmap(target, self.pm, QRectF(self.pm.rect()))
        p.setPen(QPen(QColor(255, 255, 255, 28), 1))
        p.drawRect(target.adjusted(-0.5, -0.5, 0.5, 0.5))
        p.end()


# ------------------------------------------------------------------ panel

class PreviewPanel(QFrame):
    """Shows the tool's result for the current files and options, updated as they change."""

    def __init__(self, tool: Tool):
        super().__init__()
        self.setObjectName("Panel")
        self.tool = tool
        self.generation = 0
        self.worker: PreviewWorker | None = None
        self.pending: tuple[list[Path], dict] | None = None
        self.result_dir: Path | None = None
        self.inputs: list[Path] = []
        self.result_views: list[View] = []
        self.original_views: list[View] = []
        self.index = 0
        self.movie: QMovie | None = None
        self.mode = "result"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(pixmap("eye", MUTED, 15))
        title = QLabel("PRÉVIA")
        title.setObjectName("PanelTitle")
        self.state = QLabel("")
        self.state.setObjectName("Muted")
        head.addWidget(ic)
        head.addWidget(title)
        head.addSpacing(6)
        head.addWidget(self.state)
        head.addStretch()
        self.seg = QButtonGroup(self)
        for key, text in (("result", "Resultado"), ("original", "Original")):
            b = QPushButton(text)
            b.setObjectName("Segment")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("key", key)
            b.setChecked(key == "result")
            self.seg.addButton(b)
            head.addWidget(b)
        self.seg.buttonClicked.connect(self._mode_changed)
        lay.addLayout(head)

        self.stack = QStackedWidget()
        self.canvas = Canvas()
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setObjectName("PreviewText")
        self.msg = QWidget()
        ml = QVBoxLayout(self.msg)
        ml.addStretch()
        self.msg_icon = QLabel()
        self.msg_icon.setAlignment(Qt.AlignCenter)
        self.msg_text = QLabel()
        self.msg_text.setAlignment(Qt.AlignCenter)
        self.msg_text.setWordWrap(True)
        self.msg_text.setObjectName("Muted")
        ml.addWidget(self.msg_icon)
        ml.addWidget(self.msg_text)
        ml.addStretch()
        for w in (self.canvas, self.text, self.msg):
            self.stack.addWidget(w)
        lay.addWidget(self.stack, 1)

        foot = QHBoxLayout()
        foot.setSpacing(6)
        self.prev_btn = QPushButton()
        self.prev_btn.setObjectName("IconButton")
        self.prev_btn.setIcon(icon("chevron-left", "#d9dae0", 16))
        self.prev_btn.clicked.connect(lambda: self._step(-1))
        self.next_btn = QPushButton()
        self.next_btn.setObjectName("IconButton")
        self.next_btn.setIcon(icon("chevron-right", "#d9dae0", 16))
        self.next_btn.clicked.connect(lambda: self._step(1))
        self.nav = QLabel("")
        self.nav.setObjectName("Muted")
        self.info = QLabel("")
        self.info.setObjectName("Muted")
        self.info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        foot.addWidget(self.prev_btn)
        foot.addWidget(self.next_btn)
        foot.addWidget(self.nav, 1)
        foot.addWidget(self.info, 1)
        lay.addLayout(foot)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._start)
        self._message("image", "A prévia aparece aqui.")

    # ---------------------------------------------------------- requests

    def request(self, paths: list[Path], opts: dict):
        self.pending = (list(paths), dict(opts))
        self.state.setText("Atualizando…")
        self.timer.start(450)

    def _start(self):
        if not self.pending:
            return
        if self.worker and self.worker.isRunning():
            self.worker.cancel.set()  # restarts from _worker_done
            return
        paths, opts = self.pending
        self.pending = None
        self.generation += 1
        self.inputs = paths
        self.worker = PreviewWorker(self.generation, self.tool, paths, opts)
        self.worker.ready.connect(self._on_ready)
        self.worker.failed.connect(self._on_failed)
        self.worker.finished.connect(self._worker_done)
        self.worker.start()

    def _worker_done(self):
        w = self.sender()
        if isinstance(w, PreviewWorker) and w.work != self.result_dir:
            shutil.rmtree(w.work, ignore_errors=True)
        if self.pending:
            self.timer.start(0)

    def _on_ready(self, generation: int, outputs: list, notes: list, logs: list, exact: bool):
        if generation != self.generation or self.pending:
            return
        self._stop_movie()  # release files of the previous preview before deleting them
        old = self.result_dir
        self.result_dir = self.worker.work if self.worker else None
        if old and old != self.result_dir:
            shutil.rmtree(old, ignore_errors=True)
        self.state.setText("")
        self.result_views = build_views([Path(p) for p in outputs])
        self.original_views = build_views(self.inputs)
        if self.index >= len(self._views()):
            self.index = 0
        parts = []
        if logs:
            parts.append(logs[-1])
        elif exact and len(outputs) == 1:
            out = Path(outputs[0])
            parts.append(f"Resultado: {human_size(out.stat().st_size)}")
        if notes:
            parts.append("prévia com " + ", ".join(notes))
        self.info.setText("  ·  ".join(parts))
        self.info.setToolTip("\n".join(logs + notes))
        self._show()

    def _on_failed(self, generation: int, message: str):
        if generation != self.generation or self.pending:
            return
        self.state.setText("")
        self.info.setText("")
        self.result_views = []
        self._message("circle-alert", message, DANGER)

    # ---------------------------------------------------------- display

    def _views(self) -> list[View]:
        return self.original_views if self.mode == "original" else self.result_views

    def _mode_changed(self, btn):
        self.mode = btn.property("key")
        self.index = min(self.index, max(0, len(self._views()) - 1))
        self._show()

    def _step(self, delta: int):
        views = self._views()
        if views:
            self.index = (self.index + delta) % len(views)
            self._show()

    def _message(self, icon_name: str, text: str, color: str = FAINT):
        self._stop_movie()
        self.msg_icon.setPixmap(pixmap(icon_name, color, 30, 1.6))
        self.msg_text.setText(text)
        self.stack.setCurrentWidget(self.msg)
        self.nav.setText("")
        self.prev_btn.setVisible(False)
        self.next_btn.setVisible(False)

    def _stop_movie(self):
        if self.movie:
            self.movie.stop()
            self.movie.deleteLater()
            self.movie = None

    def _show(self):
        views = self._views()
        if not views:
            if self.mode == "result" and not self.state.text():
                self._message("image-off", "A ferramenta não gerou nenhum arquivo para mostrar.")
            return
        self._stop_movie()
        v = views[self.index]
        many = len(views) > 1
        self.prev_btn.setVisible(many)
        self.next_btn.setVisible(many)
        label = v.label or v.path.name
        self.nav.setText(f"{self.index + 1}/{len(views)}  ·  {label}" if many else label)
        try:
            if v.kind == "image":
                pm, alpha, size = load_image(v.path)
                self.canvas.set_pixmap(pm, alpha)
                self.stack.setCurrentWidget(self.canvas)
                self.nav.setText(self.nav.text() + f"  ·  {size[0]}×{size[1]} px")
            elif v.kind == "pdf":
                self.canvas.set_pixmap(render_pdf_page(str(v.path), v.page, v.path.stat().st_mtime), False)
                self.stack.setCurrentWidget(self.canvas)
            elif v.kind == "movie":
                self.movie = QMovie(str(v.path))
                self.movie.frameChanged.connect(lambda _=0: self.canvas.set_pixmap(self.movie.currentPixmap(), True))
                self.movie.start()
                self.stack.setCurrentWidget(self.canvas)
            elif v.kind == "text":
                self.text.setPlainText(v.path.read_text(encoding="utf-8", errors="replace")[:30000])
                self.stack.setCurrentWidget(self.text)
            else:
                self._message("file", v.note or "Prévia não disponível.")
                self.nav.setText(label)
        except Exception as e:  # noqa: BLE001
            self._message("circle-alert", f"Não foi possível mostrar {v.path.name}: {e}", DANGER)

    def shutdown(self):
        self.timer.stop()
        self.pending = None
        self._stop_movie()
        if self.worker and self.worker.isRunning():
            self.worker.cancel.set()
            self.worker.wait(5000)
        if self.worker:
            shutil.rmtree(self.worker.work, ignore_errors=True)
        if self.result_dir:
            shutil.rmtree(self.result_dir, ignore_errors=True)
            self.result_dir = None
