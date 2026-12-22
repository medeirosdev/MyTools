"""Main window."""

from __future__ import annotations

import sys
import threading
import traceback
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QProgressBar, QPushButton, QScrollArea,
    QSizePolicy, QSplitter, QStackedWidget, QVBoxLayout, QWidget,
)

from .. import APP_NAME, __version__
from ..registry import (
    CATEGORIES, CATEGORY_COLORS, CATEGORY_ICONS, FILE_TYPES, Cancelled, Tool, ToolError, load_all, run_tool,
)
from ..utils import missing_requirements, resource_path
from .about import AboutPage
from .icons import icon, pixmap
from .preview import PreviewPanel
from .theme import DANGER, FAINT, MUTED, SUCCESS, stylesheet
from .widgets import CropDialog, FileList, FlowLayout, OptionsForm


def icon_tile(name: str, category: str, size: int = 44, glyph: int = 22) -> QLabel:
    tile = QLabel()
    tile.setObjectName("IconTile")
    tile.setProperty("cat", category)
    tile.setFixedSize(size, size)
    tile.setAlignment(Qt.AlignCenter)
    tile.setPixmap(pixmap(name, CATEGORY_COLORS[category], glyph))
    tile.setStyleSheet(f"border-radius: {round(size * 0.28)}px;")
    return tile


def repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class Worker(QThread):
    progress = Signal(float, str)
    log = Signal(str)
    done = Signal(list)
    failed = Signal(str)

    def __init__(self, tool: Tool, inputs: list[Path], out_dir: Path | None, options: dict):
        super().__init__()
        self.tool, self.inputs, self.out_dir, self.options = tool, inputs, out_dir, options
        self.cancel_event = threading.Event()

    def run(self):
        try:
            results = run_tool(self.tool, self.inputs, self.out_dir, self.options,
                               on_progress=self.progress.emit, on_log=self.log.emit,
                               cancel_event=self.cancel_event)
            self.done.emit([str(p) for p in results])
        except Cancelled:
            self.failed.emit("Cancelado.")
        except ToolError as e:
            self.failed.emit(str(e))
        except Exception as e:  # noqa: BLE001
            self.log.emit(traceback.format_exc())
            self.failed.emit(f"Erro inesperado: {e}")


# ====================================================================== home

class ToolCard(QFrame):
    clicked = Signal(object)

    def __init__(self, tool: Tool):
        super().__init__()
        self.tool = tool
        self.setObjectName("ToolCard")
        self.setProperty("cat", tool.category)
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(250, 138)
        self.setToolTip(tool.description)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 14)
        lay.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(icon_tile(tool.icon, tool.category))
        title = QLabel(tool.name)
        title.setObjectName("CardTitle")
        title.setWordWrap(True)
        top.addWidget(title, 1)
        self.arrow = QLabel()
        self.arrow.setPixmap(pixmap("arrow-right", CATEGORY_COLORS[tool.category], 16))
        self.arrow.setFixedWidth(16)
        self.arrow.setVisible(False)
        top.addWidget(self.arrow, 0, Qt.AlignTop)
        desc = QLabel(tool.description)
        desc.setObjectName("CardDesc")
        desc.setWordWrap(True)
        desc.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay.addLayout(top)
        lay.addWidget(desc, 1)

    def enterEvent(self, e):
        self.arrow.setVisible(True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.arrow.setVisible(False)
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.tool)


class Section(QWidget):
    """A category heading followed by its cards."""

    def __init__(self, category: str, cards: list[ToolCard]):
        super().__init__()
        self.cards = cards
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 8)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(pixmap(CATEGORY_ICONS[category], CATEGORY_COLORS[category], 18))
        ic.setContentsMargins(0, 10, 0, 0)
        title = QLabel(CATEGORIES[category])
        title.setObjectName("SectionTitle")
        self.count = QLabel()
        self.count.setObjectName("SectionCount")
        head.addWidget(ic)
        head.addWidget(title)
        head.addWidget(self.count)
        head.addStretch()
        lay.addLayout(head)
        holder = QWidget()
        holder.setObjectName("Grid")
        self.flow = FlowLayout(holder, spacing=14)
        self.flow.setContentsMargins(0, 6, 0, 6)
        for c in cards:
            self.flow.addWidget(c)
        lay.addWidget(holder)

    def refresh(self) -> int:
        n = sum(not c.isHidden() for c in self.cards)
        self.count.setText(str(n))
        self.setVisible(n > 0)
        self.flow.invalidate()
        return n


class HomePage(QWidget):
    open_tool = Signal(object)

    def __init__(self, tools: dict[str, Tool]):
        super().__init__()
        self.setObjectName("Page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 26, 18, 0)
        lay.setSpacing(4)
        self.heading = QLabel()
        self.heading.setObjectName("PageTitle")
        self.sub = QLabel()
        self.sub.setObjectName("Muted")
        lay.addWidget(self.heading)
        lay.addWidget(self.sub)
        lay.addSpacing(6)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("Grid")
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, 14, 28)
        col.setSpacing(4)
        self.cards: list[ToolCard] = []
        self.sections: list[Section] = []
        for cat in CATEGORIES:
            cards = []
            for t in tools.values():
                if t.category == cat:
                    card = ToolCard(t)
                    card.clicked.connect(self.open_tool.emit)
                    cards.append(card)
            if cards:
                sec = Section(cat, cards)
                self.sections.append(sec)
                self.cards.extend(cards)
                col.addWidget(sec)
        self.empty = QLabel("Nenhuma ferramenta encontrada.")
        self.empty.setObjectName("Muted")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setContentsMargins(0, 60, 0, 0)
        col.addWidget(self.empty)
        col.addStretch()
        self.scroll.setWidget(body)
        lay.addWidget(self.scroll, 1)
        self.category, self.query = "all", ""
        self.refresh()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._fit_cards)

    def _fit_cards(self):
        """Stretch cards so each row fills the available width."""
        avail = self.scroll.viewport().width() - 14 - 2
        sp, min_w = 14, 245
        cols = max(1, (avail + sp) // (min_w + sp))
        width = max(min_w, (avail - sp * (cols - 1)) // cols)
        for card in self.cards:
            card.setFixedWidth(width)
        for s in self.sections:
            s.flow.invalidate()

    def filter(self, category: str | None = None, query: str | None = None):
        if category is not None:
            self.category = category
        if query is not None:
            self.query = query.strip().lower()
        self.refresh()

    def refresh(self):
        for card in self.cards:
            t = card.tool
            ok = self.category in ("all", t.category)
            if self.query:
                hay = f"{t.name} {t.description} {t.id} {CATEGORIES[t.category]}".lower()
                ok = ok and all(w in hay for w in self.query.split())
            card.setHidden(not ok)
        shown = sum(s.refresh() for s in self.sections)
        self.empty.setVisible(shown == 0)
        if self.query:
            self.heading.setText(f"Resultados para “{self.query}”")
        else:
            self.heading.setText("Todas as ferramentas" if self.category == "all" else CATEGORIES[self.category])
        self.sub.setText(f"{shown} ferramenta(s)  ·  tudo roda offline, seus arquivos não saem do computador")


# ====================================================================== tool page

class ToolPage(QWidget):
    back = Signal()

    def __init__(self, tool: Tool, settings: QSettings):
        super().__init__()
        self.setObjectName("Page")
        self.setProperty("cat", tool.category)
        self.tool = tool
        self.settings = settings
        self.worker: Worker | None = None
        self.results: list[str] = []
        self.logs: list[str] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 14, 32, 22)
        root.setSpacing(12)

        back = QPushButton("  Ferramentas")
        back.setObjectName("Ghost")
        back.setIcon(icon("arrow-left", MUTED, 16))
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(self._go_back)
        root.addWidget(back, 0, Qt.AlignLeft)

        head = QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(icon_tile(tool.icon, tool.category, 60, 30), 0, Qt.AlignTop)
        titles = QVBoxLayout()
        titles.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(10)
        title = QLabel(tool.name)
        title.setObjectName("ToolTitle")
        chip = QLabel(CATEGORIES[tool.category].upper())
        chip.setObjectName("Chip")
        chip.setProperty("cat", tool.category)
        row.addWidget(title)
        row.addWidget(chip, 0, Qt.AlignVCenter)
        row.addStretch()
        desc = QLabel(tool.description)
        desc.setObjectName("Muted")
        desc.setWordWrap(True)
        titles.addLayout(row)
        titles.addWidget(desc)
        head.addLayout(titles, 1)
        root.addLayout(head)

        missing = missing_requirements(tool)
        if missing:
            root.addWidget(self._notice(missing))

        body = QHBoxLayout()
        body.setSpacing(20)
        root.addLayout(body, 1)

        # ---- files column
        left = QVBoxLayout()
        left.setSpacing(10)
        self.files = FileList(tool.extensions, multiple=True)
        self.files.changed.connect(self._update_state)
        self.files.itemSelectionChanged.connect(self._update_state)
        self.files.browse.connect(self._add_files)
        self.preview = PreviewPanel(tool) if tool.can_preview else None
        if self.preview:
            self.split = QSplitter(Qt.Vertical)
            self.split.setChildrenCollapsible(False)
            self.split.addWidget(self.files)
            self.split.addWidget(self.preview)
            self.split.setStretchFactor(0, 1)
            self.split.setStretchFactor(1, 3)
            self.preview.hide()
            self.files.changed.connect(self._schedule_preview)
            left.addWidget(self.split, 1)
        else:
            left.addWidget(self.files, 1)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.add_btn = self._button("  Adicionar", "plus", self._add_files)
        self.remove_btn = self._button("  Remover", "trash-2", self.files.remove_selected)
        self.clear_btn = self._button("  Limpar", "x", self.files.clear_all)
        for b in (self.add_btn, self.remove_btn, self.clear_btn):
            bar.addWidget(b)
        bar.addStretch()
        self.count_lbl = QLabel()
        self.count_lbl.setObjectName("Muted")
        bar.addWidget(self.count_lbl)
        self.up_btn = self._button("", "chevron-up", lambda: self.files.move_selected(-1), "Mover para cima")
        self.down_btn = self._button("", "chevron-down", lambda: self.files.move_selected(1), "Mover para baixo")
        bar.addWidget(self.up_btn)
        bar.addWidget(self.down_btn)
        left.addLayout(bar)
        tip = QLabel("Arraste os itens para mudar a ordem: a ordem da lista é a ordem do resultado."
                     if tool.mode == "combine" else
                     "Pode adicionar vários arquivos ou uma pasta inteira: cada um é processado separadamente.")
        tip.setStyleSheet(f"color: {FAINT}; font-size: 9pt;")
        left.addWidget(tip)
        body.addLayout(left, 3)

        # ---- options column
        panel = QFrame()
        panel.setObjectName("Panel")
        panel.setMinimumWidth(370)
        panel.setMaximumWidth(470)
        right = QVBoxLayout(panel)
        right.setContentsMargins(20, 18, 20, 18)
        right.setSpacing(12)
        self.form = None
        if tool.options:
            right.addWidget(self._panel_title("OPÇÕES", "sliders-horizontal"))
            self.form = OptionsForm(tool.options)
            if self.preview:
                self.form.changed.connect(self._schedule_preview)
            right.addWidget(self.form)
        else:
            hint = QLabel("Esta ferramenta não tem opções: é só adicionar os arquivos e executar.")
            hint.setObjectName("Muted")
            hint.setWordWrap(True)
            right.addWidget(hint)
        if tool.hint == "crop":
            right.addWidget(self._button("  Selecionar área na imagem", "crop", self._pick_crop))

        right.addStretch(1)
        div = QFrame()
        div.setObjectName("Divider")
        right.addWidget(div)
        right.addWidget(self._panel_title("SALVAR EM", "folder-open"))
        self.same_dir = QCheckBox("Mesma pasta do arquivo original")
        self.same_dir.setChecked(settings.value("same_dir", True, type=bool))
        self.same_dir.toggled.connect(self._update_state)
        right.addWidget(self.same_dir)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.out_edit = QLineEdit(settings.value("out_dir", str(Path.home()), type=str))
        row.addWidget(self.out_edit, 1)
        row.addWidget(self._button("", "folder-open", self._choose_out, "Escolher pasta"))
        self.out_row = QWidget()
        self.out_row.setLayout(row)
        right.addWidget(self.out_row)

        self.run_btn = QPushButton(f"{tool.name}  ")
        self.run_btn.setObjectName("Primary")
        self.run_btn.setIcon(icon("arrow-right", "#ffffff", 18, disabled="#ffffff80"))
        self.run_btn.setIconSize(QSize(18, 18))
        self.run_btn.setLayoutDirection(Qt.RightToLeft)
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(self._run)
        right.addWidget(self.run_btn)

        self.progress_box = QWidget()
        pb = QVBoxLayout(self.progress_box)
        pb.setContentsMargins(0, 2, 0, 0)
        pb.setSpacing(8)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        prow = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        self.pct = QLabel("")
        self.pct.setObjectName("Muted")
        cancel = QPushButton("Cancelar")
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self._cancel)
        prow.addWidget(self.status, 1)
        prow.addWidget(self.pct)
        prow.addWidget(cancel)
        pb.addWidget(self.bar)
        pb.addLayout(prow)
        self.progress_box.hide()
        right.addWidget(self.progress_box)

        self.hint = QLabel("")
        self.hint.setObjectName("Muted")
        self.hint.setAlignment(Qt.AlignCenter)
        right.addWidget(self.hint)

        self.result_box = QFrame()
        self.result_box.setObjectName("ResultOk")
        rb = QVBoxLayout(self.result_box)
        rb.setContentsMargins(14, 12, 14, 12)
        rb.setSpacing(8)
        rhead = QHBoxLayout()
        self.result_icon = QLabel()
        self.result_title = QLabel()
        self.result_title.setObjectName("ResultTitle")
        rhead.addWidget(self.result_icon)
        rhead.addWidget(self.result_title, 1)
        rb.addLayout(rhead)
        self.result_text = QLabel()
        self.result_text.setObjectName("Muted")
        self.result_text.setWordWrap(True)
        self.result_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        rb.addWidget(self.result_text)
        self.results_list = QListWidget()
        self.results_list.setObjectName("Results")
        self.results_list.setMaximumHeight(120)
        self.results_list.setIconSize(QSize(16, 16))
        self.results_list.itemDoubleClicked.connect(
            lambda it: QDesktopServices.openUrl(QUrl.fromLocalFile(it.data(Qt.UserRole))))
        rb.addWidget(self.results_list)
        self.open_dir_btn = self._button("  Abrir pasta", "folder-open", self._open_dir)
        rb.addWidget(self.open_dir_btn, 0, Qt.AlignLeft)
        self.result_box.hide()
        right.addWidget(self.result_box)
        body.addWidget(panel, 2)

        QShortcut(QKeySequence("Ctrl+O"), self, self._add_files)
        QShortcut(QKeySequence("Ctrl+Return"), self, self._run)
        QShortcut(QKeySequence("Delete"), self.files, self.files.remove_selected)
        self._update_state()

    # ---------------------------------------------------------- helpers

    def _button(self, text, icon_name, slot, tip=""):
        b = QPushButton(text)
        b.setIcon(icon(icon_name, "#d9dae0", 16))
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(slot)
        if not text:
            b.setObjectName("IconButton")
        if tip:
            b.setToolTip(tip)
        return b

    def _panel_title(self, text, icon_name):
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)
        ic = QLabel()
        ic.setPixmap(pixmap(icon_name, MUTED, 14))
        lbl = QLabel(text)
        lbl.setObjectName("PanelTitle")
        lay.addWidget(ic)
        lay.addWidget(lbl)
        lay.addStretch()
        return w

    def _notice(self, text):
        box = QFrame()
        box.setObjectName("Notice")
        lay = QHBoxLayout(box)
        lay.setContentsMargins(12, 10, 12, 10)
        ic = QLabel()
        ic.setPixmap(pixmap("circle-alert", "#fcd34d", 18))
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(ic, 0, Qt.AlignTop)
        lay.addWidget(lbl, 1)
        return box

    # ---------------------------------------------------------- preview

    def _schedule_preview(self, *_):
        if not self.preview:
            return
        paths = self.files.paths()
        if len(paths) < self.tool.min_files:
            self.preview.hide()
            return
        if self.preview.isHidden():
            self.preview.show()
            QTimer.singleShot(0, self._size_split)
        self.preview.request(paths, self.form.values() if self.form else {})

    def _size_split(self):
        """Give the preview most of the space; the list only what its files need."""
        h = self.split.height()
        files_h = min(max(120, 62 * self.files.count() + 20), h // 3)
        self.split.setSizes([files_h, h - files_h])

    def shutdown(self):
        if self.preview:
            self.preview.shutdown()
        if self.worker and self.worker.isRunning():
            self.worker.cancel_event.set()
            self.worker.wait(5000)

    # ---------------------------------------------------------- actions

    def _go_back(self):
        if self.worker and self.worker.isRunning():
            self._cancel()
            self.worker.wait(3000)
        self.back.emit()

    def _add_files(self):
        label, exts = FILE_TYPES[self.tool.accepts]
        start = self.settings.value("last_open_dir", str(Path.home()), type=str)
        pattern = " ".join(f"*{e} *{e.upper()}" for e in exts)
        paths, _ = QFileDialog.getOpenFileNames(self, "Adicionar arquivos", start,
                                                f"{label} ({pattern});;Todos os arquivos (*)")
        if paths:
            self.settings.setValue("last_open_dir", str(Path(paths[0]).parent))
            self.files.add_paths(paths)

    def _choose_out(self):
        d = QFileDialog.getExistingDirectory(self, "Pasta de saída", self.out_edit.text())
        if d:
            self.out_edit.setText(d)

    def _pick_crop(self):
        paths = self.files.paths()
        if not paths:
            self.hint.setText("Adicione uma imagem primeiro.")
            return
        from ..core.image import aspect_value

        aspect = aspect_value(self.form.value("aspect")) if self.form else None
        try:
            dlg = CropDialog(paths[0], aspect, self)
        except ToolError as e:
            self.hint.setText(str(e))
            return
        if dlg.exec() and dlg.result_box:
            x, y, w, h = dlg.result_box
            self.form.set_value("mode", "area")
            for name, v in (("left", x), ("top", y), ("width", w), ("height", h)):
                self.form.set_value(name, v)
            self.hint.setText(f"Área selecionada: {w} × {h} px")

    def _update_state(self, *_):
        running = bool(self.worker and self.worker.isRunning())
        n = self.files.count()
        selected = bool(self.files.selectedItems())
        self.out_row.setVisible(not self.same_dir.isChecked())
        self.run_btn.setEnabled(not running and n >= self.tool.min_files and not missing_requirements(self.tool))
        self.add_btn.setEnabled(not running)
        self.clear_btn.setEnabled(n > 0 and not running)
        for b in (self.remove_btn, self.up_btn, self.down_btn):
            b.setEnabled(selected and not running)
        self.count_lbl.setText(f"{n} arquivo{'s' if n != 1 else ''}" if n else "")
        need = self.tool.min_files
        if running:
            self.hint.setText("")
        elif n < need:
            self.hint.setText(f"Adicione pelo menos {need} arquivos" if need > 1 else "Adicione um arquivo para começar")
        elif not self.hint.text().startswith("Área"):
            self.hint.setText("")

    def _run(self):
        if not self.run_btn.isEnabled() or self.run_btn.isHidden():
            return
        out_dir = None
        if not self.same_dir.isChecked():
            out_dir = Path(self.out_edit.text()).expanduser()
            self.settings.setValue("out_dir", str(out_dir))
        self.settings.setValue("same_dir", self.same_dir.isChecked())
        opts = self.form.values() if self.form else {}
        self.logs = []
        self.worker = Worker(self.tool, self.files.paths(), out_dir, opts)
        self.worker.progress.connect(self._on_progress)
        self.worker.log.connect(self.logs.append)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.finished.connect(self._update_state)
        self.result_box.hide()
        self.bar.setValue(0)
        self.pct.setText("0%")
        self.status.setText("Iniciando…")
        self.progress_box.show()
        self.run_btn.hide()
        self.worker.start()
        self._update_state()

    def _cancel(self):
        if self.worker:
            self.worker.cancel_event.set()
            self.status.setText("Cancelando…")

    def _on_progress(self, frac: float, msg: str):
        self.bar.setValue(int(frac * 1000))
        self.pct.setText(f"{frac * 100:.0f}%")
        if msg:
            self.status.setText(msg)

    def _show_result(self, ok: bool, title: str, text: str):
        self.progress_box.hide()
        self.run_btn.show()
        self.result_box.setObjectName("ResultOk" if ok else "ResultErr")
        repolish(self.result_box)
        self.result_icon.setPixmap(pixmap("circle-check-big" if ok else "circle-alert", SUCCESS if ok else DANGER, 20))
        self.result_title.setText(title)
        self.result_text.setText(text)
        self.result_text.setVisible(bool(text))
        self.result_box.show()

    def _on_done(self, results: list[str]):
        self.results = results
        self.results_list.clear()
        for r in results[:500]:
            item = QListWidgetItem(icon("file", MUTED, 16), Path(r).name)
            item.setData(Qt.UserRole, r)
            item.setToolTip(f"{r}\nClique duas vezes para abrir")
            self.results_list.addItem(item)
        self.results_list.setFixedHeight(min(150, 30 * max(1, self.results_list.count()) + 6))
        self.results_list.setVisible(bool(results))
        self.open_dir_btn.setVisible(bool(results))
        n = len(results)
        s = "s" if n != 1 else ""
        self._show_result(True, f"Pronto! {n} arquivo{s} gerado{s}", "\n".join(self.logs[-5:]))

    def _on_failed(self, msg: str):
        self.results_list.hide()
        self.open_dir_btn.hide()
        detail = "\n".join(line for line in self.logs if "Traceback" not in line)[-500:]
        if msg == "Cancelado.":
            self._show_result(False, "Cancelado", "")
        else:
            self._show_result(False, "Algo deu errado", msg + (f"\n{detail}" if detail else ""))

    def _open_dir(self):
        if self.results:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.results[0]).parent)))


# ====================================================================== window

class CategoryButton(QPushButton):
    def __init__(self, key: str, label: str, count: int | None, icon_name: str | None = None):
        super().__init__()
        self.key = key
        self.setObjectName("Category")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if key != "all":
            self.setProperty("cat", key)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 10, 0)
        lay.setSpacing(10)
        ic = QLabel()
        name_icon = icon_name or CATEGORY_ICONS.get(key, "layout-grid")
        ic.setPixmap(pixmap(name_icon, CATEGORY_COLORS.get(key, "#c9cad1"), 18))
        name = QLabel(label)
        name.setObjectName("CatName")
        widgets = [ic, name]
        if count is not None:
            cnt = QLabel(str(count))
            cnt.setObjectName("Count")
            widgets.append(cnt)
        for w in widgets:
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(ic)
        lay.addWidget(name, 1)
        if count is not None:
            cnt.setFixedHeight(20)
            cnt.setAlignment(Qt.AlignCenter)
            lay.addWidget(cnt, 0, Qt.AlignVCenter)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1280, 820)
        self.setMinimumSize(960, 640)
        self.settings = QSettings(APP_NAME, APP_NAME)
        self.tools = load_all()

        central = QWidget()
        h = QHBoxLayout(central)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(236)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(14, 20, 14, 16)
        sv.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo_pm = QPixmap(str(resource_path("assets", "icon-512.png")))
        if not logo_pm.isNull():
            logo_pm = logo_pm.scaled(68, 68, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            logo_pm.setDevicePixelRatio(2.0)
            logo.setPixmap(logo_pm)
        name = QLabel('My<span style="color:#ef4444">Tools</span>')
        name.setObjectName("Brand")
        name.setTextFormat(Qt.RichText)
        brand.addWidget(logo)
        brand.addWidget(name)
        brand.addStretch()
        sv.addLayout(brand)
        sv.addSpacing(14)

        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText("Buscar ferramenta…")
        self.search.addAction(icon("search", FAINT, 16), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.setToolTip("Ctrl+F")
        sv.addWidget(self.search)

        heading = QLabel("CATEGORIAS")
        heading.setObjectName("SideHeading")
        sv.addWidget(heading)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.nav: dict[str, CategoryButton] = {}
        for key, label in [("all", "Todas")] + list(CATEGORIES.items()):
            count = len(self.tools) if key == "all" else sum(t.category == key for t in self.tools.values())
            btn = CategoryButton(key, label, count)
            self.group.addButton(btn)
            self.nav[key] = btn
            sv.addWidget(btn)
        self.nav["all"].setChecked(True)
        sv.addStretch()
        about_btn = CategoryButton("about", "Sobre", None, "info")
        self.group.addButton(about_btn)
        self.nav["about"] = about_btn
        sv.addWidget(about_btn)
        sv.addSpacing(10)

        foot = QHBoxLayout()
        foot.setSpacing(6)
        shield = QLabel()
        shield.setPixmap(pixmap("shield-check", SUCCESS, 14))
        ver = QLabel(f"100% offline  ·  v{__version__}")
        ver.setObjectName("Footer")
        foot.addWidget(shield)
        foot.addWidget(ver)
        foot.addStretch()
        sv.addLayout(foot)
        h.addWidget(side)

        self.stack = QStackedWidget()
        self.home = HomePage(self.tools)
        self.home.open_tool.connect(self.open_tool)
        self.stack.addWidget(self.home)
        self.about = AboutPage(len(self.tools))
        self.stack.addWidget(self.about)
        h.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.group.buttonClicked.connect(self._category)
        self.search.textChanged.connect(self._search)
        QShortcut(QKeySequence("Ctrl+F"), self, lambda: (self.search.setFocus(), self.search.selectAll()))
        QShortcut(QKeySequence("Escape"), self, self.show_home)
        self.page: ToolPage | None = None
        QTimer.singleShot(0, self.home.setFocus)

    def _category(self, btn):
        if btn.key == "about":
            if self.page and self.page.worker and self.page.worker.isRunning():
                return
            self.stack.setCurrentWidget(self.about)
            self.setWindowTitle(f"Sobre · {APP_NAME}")
            QTimer.singleShot(0, self._drop_page)
            return
        self.home.filter(category=btn.key)
        self.show_home()

    def _search(self, text):
        if self.nav["about"].isChecked():
            self.nav["all"].setChecked(True)
            self.home.filter(category="all")
        self.home.filter(query=text)
        self.show_home()

    def open_tool(self, tool: Tool):
        self._drop_page()
        self.page = ToolPage(tool, self.settings)
        self.page.back.connect(self.show_home)
        self.stack.addWidget(self.page)
        self.stack.setCurrentWidget(self.page)
        self.setWindowTitle(f"{tool.name} · {APP_NAME}")

    def show_home(self):
        if self.page and self.page.worker and self.page.worker.isRunning():
            return
        if self.nav["about"].isChecked():
            self.nav[self.home.category].setChecked(True)
        self.stack.setCurrentWidget(self.home)
        self.setWindowTitle(APP_NAME)
        QTimer.singleShot(0, self._drop_page)

    def _drop_page(self):
        if self.page and self.stack.currentWidget() is not self.page:
            self.page.shutdown()
            self.stack.removeWidget(self.page)
            self.page.deleteLater()
            self.page = None

    def closeEvent(self, e):
        if self.page and self.page.worker and self.page.worker.isRunning():
            ans = QMessageBox.question(self, APP_NAME, "Uma tarefa está em andamento. Cancelar e sair?")
            if ans != QMessageBox.Yes:
                e.ignore()
                return
        if self.page:
            self.page.shutdown()
        e.accept()


def run() -> int:
    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationVersion(__version__)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(stylesheet())
    app_icon = resource_path("assets", "icon.png")
    if app_icon.exists():
        app.setWindowIcon(QIcon(str(app_icon)))
    if sys.platform.startswith("linux"):
        app.setDesktopFileName("mytools")
    win = MainWindow()
    win.show()
    return app.exec()
