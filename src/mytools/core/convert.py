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


# ------------------------------------------------------------------ more formats

@tool("svg-convert", "SVG para PNG / JPG / PDF", "convert",
      "Converte desenhos vetoriais SVG em imagem (na resolução que quiser) ou em PDF.",
      "svg", icon="shapes", preview=True, options=[
          Option("fmt", "Converter para", "choice", "png", choices=[
              ("png", "PNG (fundo transparente)"), ("jpg", "JPG"), ("webp", "WEBP"), ("pdf", "PDF")]),
          Option("width", "Largura (px, 0 = original)", "int", 0, min=0, max=20000, show_if=("fmt", ("png", "jpg", "webp"))),
      ])
def svg_convert(ctx, path, fmt, width):
    try:
        doc = pymupdf.open(path)
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"Não foi possível ler o SVG {path.name}: {e}") from e
    with doc:
        if fmt == "pdf":
            dest = ctx.out(path.stem, ".pdf")
            with pymupdf.open("pdf", doc.convert_to_pdf()) as pdf:
                pdf.save(dest, garbage=3, deflate=True)
            return [dest]
        page = doc[0]
        zoom = width / page.rect.width if width else 1.0
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=fmt == "png")
        from PIL import Image

        mode = "RGBA" if pix.alpha else "RGB"
        img = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
    from .image import FORMATS, save_image

    pil_fmt, ext = FORMATS[fmt]
    dest = ctx.out(path.stem, ext)
    save_image(img, dest, pil_fmt, quality=93)
    return [dest]


def _html_for(path: Path) -> str:
    import html

    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() in (".html", ".htm"):
        return text
    return ("<pre style='white-space: pre-wrap; font-family: monospace; font-size: 10pt;'>"
            f"{html.escape(text)}</pre>")


@tool("html-to-pdf", "HTML / TXT para PDF", "convert",
      "Converte páginas HTML salvas, arquivos de texto e Markdown em PDF.",
      "html", icon="file-code-2", preview=True, options=[
          Option("paper", "Papel", "choice", "a4", choices=[("a4", "A4"), ("letter", "Carta"), ("a5", "A5")]),
          Option("margin", "Margem (mm)", "float", 18.0, min=0, max=60),
      ])
def html_to_pdf(ctx, path, paper, margin):
    from ..core.pdf import MM

    dest = ctx.out(path.stem, ".pdf")
    try:
        story = pymupdf.Story(html=_html_for(path), archive=str(path.parent))
        mediabox = pymupdf.paper_rect(paper)
        where = mediabox + (margin * MM, margin * MM, -margin * MM, -margin * MM)
        writer = pymupdf.DocumentWriter(str(dest))
        more, pages = True, 0
        while more:
            ctx.check()
            device = writer.begin_page(mediabox)
            more, _ = story.place(where)
            story.draw(device)
            writer.end_page()
            pages += 1
            if pages > 5000:
                break
        writer.close()
    except Exception as e:  # noqa: BLE001
        dest.unlink(missing_ok=True)
        raise ToolError(f"Falha ao converter {path.name}: {e}") from e
    ctx.log(f"{path.name}: {pages} página(s)")
    return [dest]


@tool("ebook-to-pdf", "E-book para PDF", "convert",
      "Converte EPUB, MOBI, FB2, XPS e CBZ (quadrinhos) em PDF.",
      "ebook", icon="book-open", preview=True, options=[
          Option("paper", "Tamanho da página", "choice", "a5", choices=[("a5", "A5 (livro)"), ("a4", "A4"), ("letter", "Carta")]),
      ])
def ebook_to_pdf(ctx, path, paper):
    try:
        doc = pymupdf.open(path)
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"Não foi possível abrir {path.name}: {e}") from e
    with doc:
        if doc.is_reflowable:
            doc.layout(rect=pymupdf.paper_rect(paper), fontsize=11)
        ctx.progress(0.3, "Convertendo…")
        data = doc.convert_to_pdf()
    dest = ctx.out(path.stem, ".pdf")
    with pymupdf.open("pdf", data) as pdf:
        pdf.save(dest, garbage=3, deflate=True)
        ctx.log(f"{path.name}: {pdf.page_count} página(s)")
    return [dest]


@tool("pdf-to-pptx", "PDF para PowerPoint", "convert",
      "Transforma cada página do PDF em um slide (PPTX) com a página como imagem.",
      "pdf", icon="presentation", options=[
          Option("dpi", "Qualidade (DPI)", "int", 150, min=72, max=400),
          Option("pages", "Páginas", "pages", "", help="Ex: 1-5 (vazio = todas)"),
      ])
def pdf_to_pptx(ctx, path, dpi, pages):
    import io

    from pptx import Presentation
    from pptx.util import Emu

    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ToolError(f"{path.name} está protegido por senha. Use 'Desbloquear PDF' antes.")
        sel = parse_pages(pages, doc.page_count)
        prs = Presentation()
        r = doc[sel[0]].rect
        prs.slide_width = Emu(int(r.width * 12700))  # 1 pt = 12700 EMU
        prs.slide_height = Emu(int(r.height * 12700))
        blank = prs.slide_layouts[6]
        for k, i in enumerate(sel):
            ctx.progress(k / len(sel), f"Página {i + 1}")
            pix = doc[i].get_pixmap(dpi=dpi, alpha=False)
            slide = prs.slides.add_slide(blank)
            slide.shapes.add_picture(io.BytesIO(pix.tobytes("png")), 0, 0,
                                     width=prs.slide_width, height=prs.slide_height)
    dest = ctx.out(path.stem, ".pptx")
    prs.save(dest)
    return [dest]
