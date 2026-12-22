"""Main window."""

from __future__ import annotations

import sys
import threading
import traceback
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QProgressBar, QPushButton, QScrollArea,
    QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from .. import APP_NAME, __version__
from ..registry import CATEGORIES, CATEGORY_COLORS, FILE_TYPES, Cancelled, Tool, ToolError, load_all, run_tool
from ..utils import missing_requirements, resource_path
from .theme import QSS
from .widgets import CropDialog, FileList, FlowLayout, OptionsForm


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


class ToolCard(QFrame):
    clicked = Signal(object)

    def __init__(self, tool: Tool):
        super().__init__()
        self.tool = tool
        self.setObjectName("ToolCard")
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(250, 132)
        self.setToolTip(tool.description)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 12)
        lay.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(10)
        badge = QLabel(tool.badge)
        badge.setObjectName("Badge")
        badge.setFixedSize(40, 40)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(f"background: {CATEGORY_COLORS[tool.category]};")
        title = QLabel(tool.name)
        title.setObjectName("CardTitle")
        title.setWordWrap(True)
        top.addWidget(badge)
        top.addWidget(title, 1)
        desc = QLabel(tool.description)
        desc.setObjectName("CardDesc")
        desc.setWordWrap(True)
        desc.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay.addLayout(top)
        lay.addWidget(desc, 1)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.tool)


class HomePage(QWidget):
    open_tool = Signal(object)

    def __init__(self, tools: dict[str, Tool]):
        super().__init__()
        self.setObjectName("Page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 22, 18, 0)
        self.heading = QLabel("Todas as ferramentas")
        self.heading.setObjectName("PageTitle")
        self.sub = QLabel()
        self.sub.setObjectName("Muted")
        lay.addWidget(self.heading)
        lay.addWidget(self.sub)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        grid = QWidget()
        grid.setObjectName("Grid")
        self.flow = FlowLayout(grid)
        self.flow.setContentsMargins(0, 14, 10, 24)
        self.cards: list[ToolCard] = []
        for t in tools.values():
            card = ToolCard(t)
            card.clicked.connect(self.open_tool.emit)
            self.flow.addWidget(card)
            self.cards.append(card)
        scroll.setWidget(grid)
        lay.addWidget(scroll, 1)
        self.scroll = scroll
        self.category, self.query = "all", ""
        self.refresh()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._fit_cards)

    def _fit_cards(self):
        """Stretch cards so each row fills the available width."""
        avail = self.scroll.viewport().width() - 10 - 2
        sp, min_w = 14, 240
        cols = max(1, (avail + sp) // (min_w + sp))
        width = max(min_w, (avail - sp * (cols - 1)) // cols)
        for card in self.cards:
            card.setFixedWidth(width)
        self.flow.invalidate()

    def filter(self, category: str | None = None, query: str | None = None):
        if category is not None:
            self.category = category
        if query is not None:
            self.query = query.strip().lower()
        self.refresh()

    def refresh(self):
        shown = 0
        for card in self.cards:
            t = card.tool
            ok = self.category in ("all", t.category)
            if self.query:
                hay = f"{t.name} {t.description} {t.id}".lower()
                ok = ok and all(w in hay for w in self.query.split())
            card.setVisible(ok)
            shown += ok
        self.heading.setText("Todas as ferramentas" if self.category == "all" else CATEGORIES[self.category])
        self.sub.setText(f"{shown} ferramenta(s)  ·  tudo roda offline no seu computador")
        self.flow.invalidate()


class ToolPage(QWidget):
    back = Signal()

    def __init__(self, tool: Tool, settings: QSettings):
        super().__init__()
        self.setObjectName("Page")
        self.tool = tool
        self.settings = settings
        self.worker: Worker | None = None
        self.results: list[str] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 16, 28, 20)
        root.setSpacing(10)

        back = QPushButton("←  Voltar para as ferramentas")
        back.setObjectName("Link")
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(self._go_back)
        title = QLabel(tool.name)
        title.setObjectName("PageTitle")
        desc = QLabel(tool.description)
        desc.setObjectName("Muted")
        desc.setWordWrap(True)
        root.addWidget(back, 0, Qt.AlignLeft)
        root.addWidget(title)
        root.addWidget(desc)

        missing = missing_requirements(tool)
        if missing:
            warn = QLabel(missing)
            warn.setObjectName("Warning")
            warn.setWordWrap(True)
            warn.setTextInteractionFlags(Qt.TextSelectableByMouse)
            root.addWidget(warn)

        body = QHBoxLayout()
        body.setSpacing(18)
        root.addLayout(body, 1)

        # ---- files column
        left = QVBoxLayout()
        self.files = FileList(tool.extensions, multiple=True)
        self.files.changed.connect(self._update_state)
        hint = "Arraste para reordenar: a ordem da lista é a ordem do resultado." if tool.mode == "combine" \
            else "Vários arquivos são processados um por vez."
        lbl = QLabel(f"Arquivos  ·  {hint}")
        lbl.setObjectName("SectionTitle")
        left.addWidget(lbl)
        left.addWidget(self.files, 1)
        btns = QHBoxLayout()
        for text, slot in (("Adicionar…", self._add_files), ("Remover", self.files.remove_selected),
                           ("Limpar", self._clear), ("▲", lambda: self.files.move_selected(-1)),
                           ("▼", lambda: self.files.move_selected(1))):
            b = QPushButton(text)
            b.clicked.connect(slot)
            if text in ("▲", "▼"):
                b.setFixedWidth(42)
                b.setToolTip("Mover para cima" if text == "▲" else "Mover para baixo")
            btns.addWidget(b)
        btns.addStretch()
        left.addLayout(btns)
        body.addLayout(left, 3)

        # ---- options column
        panel = QFrame()
        panel.setObjectName("Panel")
        panel.setMinimumWidth(360)
        panel.setMaximumWidth(460)
        right = QVBoxLayout(panel)
        right.setContentsMargins(18, 14, 18, 16)
        right.setSpacing(10)
        if tool.options:
            o = QLabel("Opções")
            o.setObjectName("SectionTitle")
            right.addWidget(o)
            self.form = OptionsForm(tool.options)
            right.addWidget(self.form)
        else:
            self.form = None
        if tool.hint == "crop":
            self.crop_btn = QPushButton("Selecionar área na imagem…")
            self.crop_btn.clicked.connect(self._pick_crop)
            right.addWidget(self.crop_btn)

        right.addStretch(1)
        out_lbl = QLabel("Salvar em")
        out_lbl.setObjectName("SectionTitle")
        right.addWidget(out_lbl)
        self.same_dir = QCheckBox("Mesma pasta do arquivo original")
        self.same_dir.setChecked(settings.value("same_dir", True, type=bool))
        self.same_dir.toggled.connect(self._update_state)
        right.addWidget(self.same_dir)
        row = QHBoxLayout()
        self.out_edit = QLineEdit(settings.value("out_dir", str(Path.home()), type=str))
        choose = QPushButton("Escolher…")
        choose.clicked.connect(self._choose_out)
        row.addWidget(self.out_edit, 1)
        row.addWidget(choose)
        self.out_row = QWidget()
        self.out_row.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        right.addWidget(self.out_row)

        self.run_btn = QPushButton(f"{tool.name}  →")
        self.run_btn.setObjectName("Primary")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(self._run)
        self.cancel_btn = QPushButton("Cancelar")
        self.cancel_btn.clicked.connect(self._cancel)
        self.cancel_btn.hide()
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.hide()
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        right.addWidget(self.run_btn)
        right.addWidget(self.cancel_btn)
        right.addWidget(self.bar)
        right.addWidget(self.status)

        self.results_list = QListWidget()
        self.results_list.setObjectName("Results")
        self.results_list.setMaximumHeight(150)
        self.results_list.itemDoubleClicked.connect(
            lambda it: QDesktopServices.openUrl(QUrl.fromLocalFile(it.data(Qt.UserRole))))
        self.results_list.hide()
        self.open_dir_btn = QPushButton("Abrir pasta do resultado")
        self.open_dir_btn.clicked.connect(self._open_dir)
        self.open_dir_btn.hide()
        right.addWidget(self.results_list)
        right.addWidget(self.open_dir_btn)
        body.addWidget(panel, 2)

        QShortcut(QKeySequence("Ctrl+O"), self, self._add_files)
        QShortcut(QKeySequence("Ctrl+Return"), self, self._run)
        QShortcut(QKeySequence("Delete"), self.files, self.files.remove_selected)
        self._update_state()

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

    def _clear(self):
        self.files.clear()
        self._update_state()

    def _choose_out(self):
        d = QFileDialog.getExistingDirectory(self, "Pasta de saída", self.out_edit.text())
        if d:
            self.out_edit.setText(d)

    def _pick_crop(self):
        paths = self.files.paths()
        if not paths:
            self.status.setText("Adicione uma imagem primeiro.")
            return
        from ..core.image import aspect_value

        aspect = aspect_value(self.form.value("aspect")) if self.form else None
        try:
            dlg = CropDialog(paths[0], aspect, self)
        except ToolError as e:
            self.status.setText(str(e))
            return
        if dlg.exec() and dlg.result_box:
            x, y, w, h = dlg.result_box
            self.form.set_value("mode", "area")
            for name, v in (("left", x), ("top", y), ("width", w), ("height", h)):
                self.form.set_value(name, v)
            self.status.setText(f"Área: {w}×{h} px a partir de ({x}, {y}).")

    def _update_state(self, *_):
        running = bool(self.worker and self.worker.isRunning())
        n = self.files.count()
        self.out_row.setVisible(not self.same_dir.isChecked())
        self.run_btn.setEnabled(not running and n >= self.tool.min_files and not missing_requirements(self.tool))
        if not running and n < self.tool.min_files:
            need = self.tool.min_files
            self.status.setText(f"Adicione {'pelo menos ' + str(need) + ' arquivos' if need > 1 else 'um arquivo'}.")
        elif not running and self.status.text().startswith("Adicione"):
            self.status.setText(f"{n} arquivo(s) pronto(s).")

    def _run(self):
        if not self.run_btn.isEnabled():
            return
        out_dir = None
        if not self.same_dir.isChecked():
            out_dir = Path(self.out_edit.text()).expanduser()
            self.settings.setValue("out_dir", str(out_dir))
        self.settings.setValue("same_dir", self.same_dir.isChecked())
        opts = self.form.values() if self.form else {}
        self.worker = Worker(self.tool, self.files.paths(), out_dir, opts)
        self.worker.progress.connect(self._on_progress)
        self.worker.log.connect(self._on_log)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.finished.connect(self._on_finished)
        self.logs: list[str] = []
        self.results_list.clear()
        self.results_list.hide()
        self.open_dir_btn.hide()
        self.bar.setValue(0)
        self.bar.show()
        self.cancel_btn.show()
        self.run_btn.setEnabled(False)
        self.status.setText("Processando…")
        self.worker.start()

    def _cancel(self):
        if self.worker:
            self.worker.cancel_event.set()
            self.status.setText("Cancelando…")

    def _on_progress(self, frac: float, msg: str):
        self.bar.setValue(int(frac * 1000))
        if msg:
            self.status.setText(msg)

    def _on_log(self, msg: str):
        self.logs.append(msg)

    def _on_done(self, results: list[str]):
        self.results = results
        self.bar.setValue(1000)
        summary = f"Pronto! {len(results)} arquivo(s) gerado(s)."
        if self.logs:
            summary += "\n" + "\n".join(self.logs[-6:])
        self.status.setText(summary)
        for r in results[:500]:
            item = QListWidgetItem(Path(r).name)
            item.setData(Qt.UserRole, r)
            item.setToolTip(f"{r}\nClique duas vezes para abrir")
            self.results_list.addItem(item)
        self.results_list.setVisible(bool(results))
        self.open_dir_btn.setVisible(bool(results))

    def _on_failed(self, msg: str):
        self.bar.hide()
        detail = "\n".join(line for line in self.logs if "Traceback" not in line)[-600:]
        self.status.setText(f"⚠ {msg}" + (f"\n{detail}" if detail and msg != "Cancelado." else ""))

    def _on_finished(self):
        self.cancel_btn.hide()
        self._update_state()

    def _open_dir(self):
        if self.results:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.results[0]).parent)))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1240, 800)
        self.setMinimumSize(900, 600)
        self.settings = QSettings(APP_NAME, APP_NAME)
        self.tools = load_all()

        central = QWidget()
        h = QHBoxLayout(central)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(220)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(14, 18, 14, 14)
        sv.setSpacing(4)
        brand = QHBoxLayout()
        brand.setSpacing(0)
        a = QLabel("My")
        a.setObjectName("AppTitle")
        b = QLabel("Tools")
        b.setObjectName("AppTitle")
        b.setProperty("accent", True)
        brand.addWidget(a)
        brand.addWidget(b)
        brand.addStretch()
        sv.addLayout(brand)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar ferramenta…  (Ctrl+F)")
        self.search.setClearButtonEnabled(True)
        sv.addWidget(self.search)
        sv.addSpacing(10)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        cats = [("all", "Todas")] + list(CATEGORIES.items())
        for key, label in cats:
            count = len(self.tools) if key == "all" else sum(t.category == key for t in self.tools.values())
            btn = QPushButton(f"{label}   ({count})")
            btn.setObjectName("Category")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setProperty("key", key)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            if key != "all":
                btn.setStyleSheet(f"QPushButton:checked {{ border-left: 3px solid {CATEGORY_COLORS[key]}; }}")
            self.group.addButton(btn)
            sv.addWidget(btn)
            if key == "all":
                btn.setChecked(True)
        sv.addStretch()
        ver = QLabel(f"v{__version__}  ·  offline")
        ver.setObjectName("Version")
        sv.addWidget(ver)
        h.addWidget(side)

        self.stack = QStackedWidget()
        self.home = HomePage(self.tools)
        self.home.open_tool.connect(self.open_tool)
        self.stack.addWidget(self.home)
        h.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.group.buttonClicked.connect(self._category)
        self.search.textChanged.connect(self._search)
        QShortcut(QKeySequence("Ctrl+F"), self, lambda: (self.search.setFocus(), self.search.selectAll()))
        QShortcut(QKeySequence("Escape"), self, self.show_home)
        self.page: ToolPage | None = None
        QTimer.singleShot(0, self.home.setFocus)

    def _category(self, btn):
        self.home.filter(category=btn.property("key"))
        self.show_home()

    def _search(self, text):
        self.home.filter(query=text)
        self.show_home()

    def open_tool(self, tool: Tool):
        self._drop_page()
        self.page = ToolPage(tool, self.settings)
        self.page.back.connect(self.show_home)
        self.stack.addWidget(self.page)
        self.stack.setCurrentWidget(self.page)

    def show_home(self):
        if self.page and self.page.worker and self.page.worker.isRunning():
            return
        self.stack.setCurrentWidget(self.home)
        QTimer.singleShot(0, self._drop_page)

    def _drop_page(self):
        if self.page and self.stack.currentWidget() is not self.page:
            self.stack.removeWidget(self.page)
            self.page.deleteLater()
            self.page = None

    def closeEvent(self, e):
        if self.page and self.page.worker and self.page.worker.isRunning():
            ans = QMessageBox.question(self, APP_NAME, "Uma tarefa está em andamento. Cancelar e sair?")
            if ans != QMessageBox.Yes:
                e.ignore()
                return
            self.page.worker.cancel_event.set()
            self.page.worker.wait(5000)
        e.accept()


def run() -> int:
    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationVersion(__version__)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    check = resource_path("assets", "check.svg").as_posix()
    app.setStyleSheet(QSS + f'QCheckBox::indicator:checked {{ image: url("{check}"); }}')
    icon = resource_path("assets", "icon.png")
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    if sys.platform.startswith("linux"):
        app.setDesktopFileName("mytools")
    win = MainWindow()
    win.show()
    return app.exec()
