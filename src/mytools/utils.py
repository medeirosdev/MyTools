"""Shared helpers: page ranges, sizes, external programs, paths."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from .registry import ToolError

if TYPE_CHECKING:
    from .registry import Tool

IS_WINDOWS = sys.platform.startswith("win")
IS_FROZEN = getattr(sys, "frozen", False)


def resource_path(*parts: str) -> Path:
    """Path to a file bundled in the package (works inside PyInstaller builds)."""
    if IS_FROZEN and hasattr(sys, "_MEIPASS"):
        base = Path(sys._MEIPASS) / "mytools"
    else:
        base = Path(__file__).resolve().parent
    return base.joinpath(*parts)


def user_cache_dir() -> Path:
    if IS_WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    path = base / "mytools"
    path.mkdir(parents=True, exist_ok=True)
    return path


def parse_pages(spec: str | None, total: int, *, allow_empty_all: bool = True) -> list[int]:
    """Parse '1-3, 5, 8-' into 0-based page indexes, keeping the given order.

    Supports N, N-M, N- (to the end), -M (from the start), M-N reversed, and
    'fim'/'end'/'last' as the last page. An empty spec means all pages.
    """
    spec = (spec or "").strip()
    if not spec:
        if allow_empty_all:
            return list(range(total))
        raise ToolError("Informe as páginas.")

    def num(token: str) -> int:
        token = token.strip().lower()
        if token in ("fim", "end", "last", "ultima", "última"):
            return total
        try:
            n = int(token)
        except ValueError:
            raise ToolError(f"Página inválida: '{token}'") from None
        if n < 1 or n > total:
            raise ToolError(f"Página {n} fora do intervalo (o documento tem {total} páginas).")
        return n

    pages: list[int] = []
    for part in spec.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            start = num(a) if a.strip() else 1
            end = num(b) if b.strip() else total
            step = 1 if end >= start else -1
            pages.extend(range(start - 1, end - 1 + step, step))
        else:
            pages.append(num(part) - 1)
    if not pages:
        raise ToolError("Nenhuma página selecionada.")
    return pages


def parse_groups(spec: str, total: int) -> list[list[int]]:
    """Each comma-separated item becomes its own group: '1-3, 4-6, 7-'."""
    groups = []
    for part in spec.replace(";", ",").split(","):
        if part.strip():
            groups.append(parse_pages(part, total, allow_empty_all=False))
    if not groups:
        raise ToolError("Informe pelo menos um intervalo, ex: 1-3, 4-6")
    return groups


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def report_size(ctx, before: Path, after: Path) -> None:
    a, b = before.stat().st_size, after.stat().st_size
    pct = (1 - b / a) * 100 if a else 0
    ctx.log(f"{after.name}: {human_size(a)} → {human_size(b)} ({pct:+.0f}% menor)" if pct >= 0
            else f"{after.name}: {human_size(a)} → {human_size(b)} (ficou {-pct:.0f}% maior)")


def hex_to_rgb(value: str, default=(0.5, 0.5, 0.5)) -> tuple[float, float, float]:
    """'#ff8800' -> (1.0, 0.53, 0.0)."""
    v = (value or "").strip().lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    try:
        return tuple(int(v[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]
    except (ValueError, IndexError):
        return default


# ---------------------------------------------------------------- programs

_PROGRAM_HINTS = {
    "soffice": "LibreOffice não encontrado. Instale em https://www.libreoffice.org/download/",
    "ffmpeg": "FFmpeg não encontrado. Instale o ffmpeg (Linux: sudo apt install ffmpeg; "
              "Windows: winget install ffmpeg) e reabra o MyTools.",
}


def find_program(name: str) -> str | None:
    if name == "soffice":
        for cand in ("soffice", "libreoffice"):
            found = shutil.which(cand)
            if found:
                return found
        if IS_WINDOWS:
            for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                         os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
                exe = Path(base) / "LibreOffice" / "program" / "soffice.exe"
                if exe.exists():
                    return str(exe)
        return None
    if name in ("ffmpeg", "ffprobe"):
        found = shutil.which(name)
        if found:
            return found
        if IS_WINDOWS:
            local = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / f"{name}.exe"
            if local.exists():
                return str(local)
        return None
    return shutil.which(name)


def missing_requirements(tool: "Tool") -> str | None:
    for req in tool.requires:
        if not find_program(req):
            return _PROGRAM_HINTS.get(req, f"Programa necessário não encontrado: {req}")
    return None


def subprocess_kwargs() -> dict:
    """Hide console windows spawned from the GUI on Windows."""
    if IS_WINDOWS:
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}
