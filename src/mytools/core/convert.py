"""Document conversions (LibreOffice, pdf2docx, PyMuPDF tables)."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf

from ..registry import Option, ToolError, tool
from ..utils import find_program, parse_pages, subprocess_kwargs


def _lo_workdir(soffice: str) -> Path:
    # Snap/Flatpak LibreOffice cannot see /tmp or removable drives: work in $HOME.
    if "/snap/" in soffice or "flatpak" in soffice:
        return Path(tempfile.mkdtemp(prefix="mytools-lo-", dir=Path.home()))
    return Path(tempfile.mkdtemp(prefix="mytools-lo-"))


@tool("office-to-pdf", "Office para PDF", "convert",
      "Converte Word, Excel, PowerPoint, ODT, RTF e TXT em PDF (usa o LibreOffice).",
      "office", icon="file-output", requires=("soffice",))
def office_to_pdf(ctx, path):
    soffice = find_program("soffice")
    work = _lo_workdir(soffice)
    try:
        src = work / f"input{path.suffix.lower()}"
        shutil.copyfile(path, src)
        ctx.progress(0.2, "Convertendo com LibreOffice…")
        cmd = [soffice, f"-env:UserInstallation={(work / 'profile').as_uri()}",
               "--headless", "--norestore", "--convert-to", "pdf", "--outdir", str(work), str(src)]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", **subprocess_kwargs())
        while True:
            try:
                out, _ = proc.communicate(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                if ctx.cancelled:
                    proc.kill()
                    ctx.check()
        result = work / "input.pdf"
        if proc.returncode != 0 or not result.exists():
            raise ToolError(f"LibreOffice não conseguiu converter {path.name}:\n{(out or '').strip()[-500:]}")
        dest = ctx.out(path.stem, ".pdf")
        shutil.move(str(result), dest)
        return [dest]
    finally:
        shutil.rmtree(work, ignore_errors=True)


@tool("pdf-to-word", "PDF para Word", "convert",
      "Converte PDF em DOCX editável. Funciona melhor com PDFs digitais (não escaneados).",
      "pdf", icon="file-pen-line", options=[
          Option("pages", "Páginas", "pages", "", help="Ex: 1-5 (vazio = todas)"),
      ])
def pdf_to_word(ctx, path, pages):
    try:
        from pdf2docx import Converter
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"Módulo pdf2docx indisponível: {e}") from e
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ToolError(f"{path.name} está protegido por senha. Use 'Desbloquear PDF' antes.")
        sel = parse_pages(pages, doc.page_count)
    dest = ctx.out(path.stem, ".docx")
    ctx.progress(0.1, "Analisando layout…")
    cv = Converter(str(path))
    try:
        cv.convert(str(dest), pages=sel)
    except Exception as e:  # noqa: BLE001
        dest.unlink(missing_ok=True)
        raise ToolError(f"Falha ao converter {path.name}: {e}") from e
    finally:
        cv.close()
    return [dest]


@tool("pdf-to-excel", "PDF para Excel", "convert",
      "Detecta tabelas no PDF e salva cada uma em uma aba de planilha XLSX.",
      "pdf", icon="file-spreadsheet", options=[
          Option("pages", "Páginas", "pages", "", help="Ex: 1-5 (vazio = todas)"),
      ])
def pdf_to_excel(ctx, path, pages):
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    count = 0
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ToolError(f"{path.name} está protegido por senha. Use 'Desbloquear PDF' antes.")
        sel = parse_pages(pages, doc.page_count)
        for k, i in enumerate(sel):
            ctx.progress(k / len(sel), f"Página {i + 1}")
            for t in doc[i].find_tables().tables:
                rows = t.extract()
                if not rows:
                    continue
                count += 1
                ws = wb.create_sheet(f"P{i + 1} T{count}"[:31])
                for row in rows:
                    ws.append([_cell(v) for v in row])
                for col in range(1, ws.max_column + 1):
                    width = max((len(str(c.value or "")) for c in ws[get_column_letter(col)]), default=8)
                    ws.column_dimensions[get_column_letter(col)].width = min(60, max(8, width + 2))
    if not count:
        raise ToolError(f"{path.name}: nenhuma tabela encontrada.")
    dest = ctx.out(path.stem, ".xlsx")
    wb.save(dest)
    ctx.log(f"{path.name}: {count} tabela(s) exportada(s)")
    return [dest]


_BR_NUMBER = re.compile(r"^-?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?$")


def _cell(value):
    """Table cell text; plain numbers (1234.5 or 1.234,5) become numbers."""
    if value is None:
        return None
    text = str(value).replace("\n", " ").strip()
    compact = text.replace(" ", "")
    try:
        return float(compact) if compact and compact[-1].isdigit() else text
    except ValueError:
        pass
    if _BR_NUMBER.match(compact):
        return float(compact.replace(".", "").replace(",", "."))
    return text
