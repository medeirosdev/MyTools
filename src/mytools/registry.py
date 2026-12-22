"""Tool registry.

Each tool declares its inputs and options once; the GUI builds its form and the
CLI builds its arguments from that declaration.

Tool functions receive a :class:`Context` first, then either one input path
(mode ``"each"``) or the list of all inputs (mode ``"combine"``), then the
options as keyword arguments. They return the list of files they produced.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

CATEGORIES: dict[str, str] = {
    "pdf": "PDF",
    "image": "Imagem",
    "convert": "Converter",
    "media": "Mídia",
}

CATEGORY_COLORS: dict[str, str] = {
    "pdf": "#ef4444",
    "image": "#3b82f6",
    "convert": "#a855f7",
    "media": "#f59e0b",
}

CATEGORY_ICONS: dict[str, str] = {
    "pdf": "file-text",
    "image": "image",
    "convert": "arrow-right-left",
    "media": "film",
}

IMAGE_EXTS = [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".ico", ".avif", ".heic", ".heif"]
VIDEO_EXTS = [".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".wmv", ".flv", ".mpeg", ".mpg", ".3gp"]
AUDIO_EXTS = [".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac", ".opus", ".wma"]

FILE_TYPES: dict[str, tuple[str, list[str]]] = {
    "pdf": ("PDF", [".pdf"]),
    "image": ("Imagens", IMAGE_EXTS),
    "office": (
        "Documentos Office",
        [".doc", ".docx", ".odt", ".rtf", ".txt", ".xls", ".xlsx", ".ods", ".csv", ".ppt", ".pptx", ".odp"],
    ),
    "pdf_image": ("PDF e imagens", [".pdf"] + IMAGE_EXTS),
    "heic": ("Fotos HEIC", [".heic", ".heif"]),
    "svg": ("SVG", [".svg"]),
    "html": ("HTML e texto", [".html", ".htm", ".txt", ".md"]),
    "ebook": ("E-books", [".epub", ".mobi", ".fb2", ".xps", ".oxps", ".cbz"]),
    "video": ("Vídeos", VIDEO_EXTS),
    "audio_only": ("Áudio", AUDIO_EXTS),
    "audio": ("Áudio e vídeo", AUDIO_EXTS + VIDEO_EXTS),
}


class ToolError(Exception):
    """An error with a message meant for the user."""


class Cancelled(Exception):
    """Raised when the user cancels a running job."""


@dataclass
class Option:
    name: str
    label: str
    type: str = "str"  # str | int | float | bool | choice | password | pages | color
    default: Any = None
    choices: list[tuple[str, str]] | None = None
    min: float | None = None
    max: float | None = None
    help: str = ""
    show_if: tuple[str, tuple[Any, ...]] | None = None

    @property
    def is_px(self) -> bool:
        """Pixel values; the live preview scales them when it works on a reduced image."""
        return self.type in ("int", "float") and "(px" in self.label

    def coerce(self, value: Any) -> Any:
        if value is None:
            return self.default
        t = self.type
        if t == "bool":
            if isinstance(value, str):
                return value.strip().lower() in ("1", "true", "yes", "sim", "on")
            return bool(value)
        if t == "int":
            value = int(value)
        elif t == "float":
            value = float(value)
        elif t == "choice":
            value = str(value)
            valid = [c[0] for c in self.choices or []]
            if value not in valid:
                raise ToolError(f"Valor inválido para '{self.label}': {value} (opções: {', '.join(valid)})")
            return value
        else:
            return str(value)
        if self.min is not None and value < self.min:
            raise ToolError(f"'{self.label}' deve ser no mínimo {self.min}.")
        if self.max is not None and value > self.max:
            raise ToolError(f"'{self.label}' deve ser no máximo {self.max}.")
        return value


@dataclass
class Tool:
    id: str
    name: str
    category: str
    description: str
    func: Callable[..., list[Path]]
    accepts: str
    mode: str = "each"  # each | combine
    options: list[Option] = field(default_factory=list)
    min_files: int = 1
    icon: str = "file"
    hint: str | None = None
    order: int = 100
    requires: tuple[str, ...] = ()
    preview: bool | None = None  # None = by category (PDF and image tools)

    @property
    def can_preview(self) -> bool:
        return self.preview if self.preview is not None else self.category in ("pdf", "image")

    @property
    def extensions(self) -> list[str]:
        return FILE_TYPES[self.accepts][1]

    def accepts_path(self, path: Path) -> bool:
        return path.suffix.lower() in self.extensions


TOOLS: dict[str, Tool] = {}


def tool(
    id: str,
    name: str,
    category: str,
    description: str,
    accepts: str,
    *,
    mode: str = "each",
    options: Iterable[Option] = (),
    min_files: int = 1,
    icon: str = "file",
    hint: str | None = None,
    order: int = 100,
    requires: Iterable[str] = (),
    preview: bool | None = None,
):
    def deco(func):
        TOOLS[id] = Tool(
            id=id,
            name=name,
            category=category,
            description=description,
            func=func,
            accepts=accepts,
            mode=mode,
            options=list(options),
            min_files=min_files,
            icon=icon,
            order=order,
            hint=hint,
            requires=tuple(requires),
            preview=preview,
        )
        return func

    return deco


class Context:
    """Passed to every tool: output paths, progress, logging, cancellation."""

    def __init__(
        self,
        out_dir: Path,
        on_progress: Callable[[float, str], None] | None = None,
        on_log: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
        span: tuple[float, float] = (0.0, 1.0),
    ):
        self.out_dir = Path(out_dir)
        self._on_progress = on_progress
        self._on_log = on_log
        self._cancel = cancel_event or threading.Event()
        self._span = span

    def child(self, out_dir: Path, start: float, end: float) -> "Context":
        a, b = self._span
        return Context(
            out_dir, self._on_progress, self._on_log, self._cancel,
            (a + (b - a) * start, a + (b - a) * end),
        )

    def progress(self, frac: float, msg: str = "") -> None:
        self.check()
        if self._on_progress:
            a, b = self._span
            self._on_progress(a + (b - a) * max(0.0, min(1.0, frac)), msg)

    def log(self, msg: str) -> None:
        if self._on_log:
            self._on_log(msg)

    def check(self) -> None:
        if self._cancel.is_set():
            raise Cancelled()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def out(self, stem: str, ext: str) -> Path:
        """A path in the output folder that does not overwrite an existing file."""
        self.out_dir.mkdir(parents=True, exist_ok=True)
        ext = ext if ext.startswith(".") else "." + ext
        path = self.out_dir / f"{stem}{ext}"
        n = 1
        while path.exists():
            path = self.out_dir / f"{stem} ({n}){ext}"
            n += 1
        return path

    def out_folder(self, name: str) -> Path:
        """A new sub-folder of the output folder, for tools that write many files."""
        path = self.out_dir / name
        n = 1
        while path.exists():
            path = self.out_dir / f"{name} ({n})"
            n += 1
        path.mkdir(parents=True)
        return path


def resolve_options(tool: Tool, values: dict[str, Any] | None) -> dict[str, Any]:
    values = values or {}
    unknown = set(values) - {o.name for o in tool.options}
    if unknown:
        raise ToolError(f"Opções desconhecidas: {', '.join(sorted(unknown))}")
    return {o.name: o.coerce(values.get(o.name)) for o in tool.options}


def run_tool(
    tool: Tool,
    inputs: list[Path],
    out_dir: Path | None = None,
    options: dict[str, Any] | None = None,
    on_progress: Callable[[float, str], None] | None = None,
    on_log: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[Path]:
    """Run a tool. ``out_dir=None`` writes next to each input file."""
    from .utils import missing_requirements

    inputs = [Path(p) for p in inputs]
    if len(inputs) < tool.min_files:
        raise ToolError(f"'{tool.name}' precisa de pelo menos {tool.min_files} arquivo(s).")
    for p in inputs:
        if not p.is_file():
            raise ToolError(f"Arquivo não encontrado: {p}")
        if not tool.accepts_path(p):
            raise ToolError(f"Tipo de arquivo não suportado por '{tool.name}': {p.name}")
    missing = missing_requirements(tool)
    if missing:
        raise ToolError(missing)

    opts = resolve_options(tool, options)
    root = Context(out_dir or inputs[0].parent, on_progress, on_log, cancel_event)
    root.progress(0.0, "Iniciando…")

    results: list[Path] = []
    if tool.mode == "combine":
        results = list(tool.func(root, inputs, **opts) or [])
    else:
        n = len(inputs)
        for i, path in enumerate(inputs):
            ctx = root.child(out_dir or path.parent, i / n, (i + 1) / n)
            ctx.progress(0.0, f"[{i + 1}/{n}] {path.name}")
            results.extend(tool.func(ctx, path, **opts) or [])
    root.progress(1.0, "Concluído")
    return results


def load_all() -> dict[str, Tool]:
    """Import every tool module so they register themselves."""
    from .core import pdf, image, compose, convert, media  # noqa: F401  (order = display order)

    if list(TOOLS) != sorted(TOOLS, key=lambda k: TOOLS[k].order):
        ordered = sorted(TOOLS.values(), key=lambda t: t.order)  # stable: keeps module order on ties
        TOOLS.clear()
        TOOLS.update((t.id, t) for t in ordered)
    return TOOLS
