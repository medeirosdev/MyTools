"""PDF tools (PyMuPDF + pikepdf)."""

from __future__ import annotations

import io
import secrets
import shutil
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps

from ..registry import Option, ToolError, tool
from ..utils import hex_to_rgb, parse_groups, parse_pages, report_size

MM = 72 / 25.4
PAGES_HELP = "Ex: 1-3, 5, 8-  (vazio = todas)"


def _open(path: Path, password: str = "") -> pymupdf.Document:
    try:
        doc = pymupdf.open(path)
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"Não foi possível abrir {path.name}: {e}") from e
    if doc.needs_pass:
        if not password or not doc.authenticate(password):
            doc.close()
            raise ToolError(f"{path.name} está protegido por senha. Use 'Desbloquear PDF' antes.")
    return doc


def _save(doc: pymupdf.Document, dest: Path, **kw) -> Path:
    opts = dict(garbage=3, deflate=True)
    opts.update(kw)
    doc.save(dest, **opts)
    return dest


def _straighten(page: pymupdf.Page) -> None:
    """Make page coordinates match what the user sees on rotated pages."""
    if page.rotation:
        page.remove_rotation()


# ------------------------------------------------------------------ organize

@tool("pdf-merge", "Juntar PDF", "pdf",
      "Combina vários PDFs (e imagens, se quiser) em um único arquivo, na ordem da lista.",
      "pdf_image", mode="combine", min_files=2, icon="merge")
def merge(ctx, paths):
    out = pymupdf.open()
    for i, p in enumerate(paths):
        ctx.progress(i / len(paths), p.name)
        if p.suffix.lower() == ".pdf":
            with _open(p) as src:
                out.insert_pdf(src)
        else:  # an image becomes a page of its own size
            data, (w, h) = _image_for_pdf(p)
            page = out.new_page(width=w * 0.75, height=h * 0.75)
            page.insert_image(page.rect, stream=data)
    dest = ctx.out(f"{paths[0].stem}_juntado", ".pdf")
    _save(out, dest)
    ctx.log(f"{len(paths)} arquivos, {out.page_count} páginas → {dest.name}")
    return [dest]


@tool("pdf-split", "Dividir PDF", "pdf",
      "Separa um PDF em vários: página a página, por intervalos ou a cada N páginas.",
      "pdf", icon="split", options=[
          Option("mode", "Modo", "choice", "pages", choices=[
              ("pages", "Uma página por arquivo"),
              ("ranges", "Por intervalos"),
              ("every", "A cada N páginas"),
          ]),
          Option("ranges", "Intervalos", "str", "", help="Cada item vira um arquivo. Ex: 1-3, 4-6, 7-",
                 show_if=("mode", ("ranges",))),
          Option("every", "N páginas", "int", 2, min=1, max=10000, show_if=("mode", ("every",))),
      ])
def split(ctx, path, mode, ranges, every):
    with _open(path) as doc:
        n = doc.page_count
        if mode == "pages":
            groups = [[i] for i in range(n)]
        elif mode == "every":
            groups = [list(range(i, min(i + every, n))) for i in range(0, n, every)]
        else:
            groups = parse_groups(ranges, n)
        folder = ctx.out_folder(f"{path.stem}_dividido") if len(groups) > 1 else ctx.out_dir
        results = []
        for gi, pages in enumerate(groups):
            ctx.progress(gi / len(groups))
            part = pymupdf.open()
            for p in pages:
                part.insert_pdf(doc, from_page=p, to_page=p)
            label = f"p{pages[0] + 1}" if len(pages) == 1 else f"p{pages[0] + 1}-{pages[-1] + 1}"
            dest = folder / f"{path.stem}_{label}.pdf"
            _save(part, dest)
            part.close()
            results.append(dest)
    ctx.log(f"{path.name}: {len(results)} arquivos em {folder}")
    return results


@tool("pdf-extract", "Extrair / reordenar páginas", "pdf",
      "Cria um PDF só com as páginas escolhidas, na ordem em que você digitar (pode repetir).",
      "pdf", icon="arrow-down-up", options=[
          Option("pages", "Páginas", "pages", "", help="Ex: 3, 1, 2, 5-8, 4"),
      ])
def extract(ctx, path, pages):
    with _open(path) as doc:
        sel = parse_pages(pages, doc.page_count, allow_empty_all=False)
        doc.select(sel)
        dest = ctx.out(f"{path.stem}_paginas", ".pdf")
        _save(doc, dest, garbage=4)
    return [dest]


@tool("pdf-delete", "Excluir páginas", "pdf",
      "Remove as páginas escolhidas do PDF.",
      "pdf", icon="file-x", options=[
          Option("pages", "Páginas a remover", "pages", "", help="Ex: 2, 5-7, fim"),
      ])
def delete(ctx, path, pages):
    with _open(path) as doc:
        remove = set(parse_pages(pages, doc.page_count, allow_empty_all=False))
        keep = [i for i in range(doc.page_count) if i not in remove]
        if not keep:
            raise ToolError("Não dá para remover todas as páginas.")
        doc.select(keep)
        dest = ctx.out(f"{path.stem}_editado", ".pdf")
        _save(doc, dest, garbage=4)
    ctx.log(f"{path.name}: {len(remove)} página(s) removida(s)")
    return [dest]


@tool("pdf-rotate", "Girar PDF", "pdf",
      "Gira todas as páginas ou só as escolhidas.",
      "pdf", icon="rotate-cw", options=[
          Option("angle", "Ângulo", "choice", "90", choices=[
              ("90", "90° horário"), ("180", "180°"), ("270", "90° anti-horário")]),
          Option("pages", "Páginas", "pages", "", help=PAGES_HELP),
      ])
def rotate(ctx, path, angle, pages):
    with _open(path) as doc:
        for i in parse_pages(pages, doc.page_count):
            page = doc[i]
            page.set_rotation((page.rotation + int(angle)) % 360)
        dest = ctx.out(f"{path.stem}_girado", ".pdf")
        _save(doc, dest)
    return [dest]


@tool("pdf-crop", "Recortar margens do PDF", "pdf",
      "Corta as margens das páginas (em milímetros).",
      "pdf", icon="frame", options=[
          Option("top", "Topo (mm)", "float", 10.0, min=0, max=500),
          Option("bottom", "Base (mm)", "float", 10.0, min=0, max=500),
          Option("left", "Esquerda (mm)", "float", 10.0, min=0, max=500),
          Option("right", "Direita (mm)", "float", 10.0, min=0, max=500),
          Option("pages", "Páginas", "pages", "", help=PAGES_HELP),
      ])
def crop(ctx, path, top, bottom, left, right, pages):
    with _open(path) as doc:
        for i in parse_pages(pages, doc.page_count):
            page = doc[i]
            _straighten(page)
            cb = page.cropbox
            r = pymupdf.Rect(cb.x0 + left * MM, cb.y0 + top * MM, cb.x1 - right * MM, cb.y1 - bottom * MM)
            if r.is_empty or r.width < 10 or r.height < 10:
                raise ToolError(f"Margens grandes demais para a página {i + 1}.")
            page.set_cropbox(r)
        dest = ctx.out(f"{path.stem}_recortado", ".pdf")
        _save(doc, dest)
    return [dest]


# ------------------------------------------------------------------ optimize

COMPRESS_LEVELS = {
    "low": None,  # lossless only
    "medium": dict(dpi_threshold=180, dpi_target=150, quality=75),
    "high": dict(dpi_threshold=110, dpi_target=96, quality=55),
}


@tool("pdf-compress", "Comprimir PDF", "pdf",
      "Reduz o tamanho do PDF recomprimindo imagens e limpando dados não usados.",
      "pdf", icon="shrink", options=[
          Option("level", "Compressão", "choice", "medium", choices=[
              ("low", "Leve (sem perda de qualidade)"),
              ("medium", "Recomendada (imagens a 150 dpi)"),
              ("high", "Extrema (imagens a 96 dpi)"),
          ]),
          Option("grayscale", "Converter para tons de cinza", "bool", False),
      ])
def compress(ctx, path, level, grayscale):
    with _open(path) as doc:
        ctx.progress(0.1, "Recomprimindo imagens…")
        params = COMPRESS_LEVELS[level]
        if params or grayscale:
            params = dict(params or dict(dpi_threshold=10_000, dpi_target=0, quality=0, lossy=False))
            if grayscale:
                params["set_to_gray"] = True
            doc.rewrite_images(**params)
        ctx.progress(0.6, "Otimizando fontes…")
        try:
            doc.subset_fonts()
        except Exception:  # noqa: BLE001 - optional optimization
            pass
        ctx.progress(0.8, "Salvando…")
        dest = ctx.out(f"{path.stem}_comprimido", ".pdf")
        _save(doc, dest, garbage=4, clean=True, deflate_images=True, deflate_fonts=True, use_objstms=1)
    if dest.stat().st_size >= path.stat().st_size:
        shutil.copyfile(path, dest)
        ctx.log(f"{path.name}: já estava otimizado, mantido o original.")
    else:
        report_size(ctx, path, dest)
    return [dest]


@tool("pdf-repair", "Reparar PDF", "pdf",
      "Tenta recuperar PDFs corrompidos ou que não abrem direito.",
      "pdf", icon="wrench")
def repair(ctx, path):
    dest = ctx.out(f"{path.stem}_reparado", ".pdf")
    try:
        import pikepdf

        with pikepdf.open(path) as pdf:
            pdf.save(dest)
        ctx.log(f"{path.name}: reconstruído com pikepdf")
    except Exception as e:  # noqa: BLE001
        ctx.log(f"pikepdf falhou ({e}), tentando com PyMuPDF…")
        try:
            doc = pymupdf.open(path)
            _save(doc, dest, garbage=4, clean=True)
        except Exception as e2:  # noqa: BLE001
            raise ToolError(f"Não foi possível reparar {path.name}: {e2}") from e2
    return [dest]


# ------------------------------------------------------------------ security

@tool("pdf-protect", "Proteger PDF", "pdf",
      "Adiciona senha ao PDF (criptografia AES-256).",
      "pdf", icon="lock", options=[
          Option("password", "Senha", "password", ""),
          Option("allow_print", "Permitir impressão", "bool", True),
          Option("allow_copy", "Permitir copiar texto", "bool", True),
          Option("allow_edit", "Permitir edição", "bool", False),
      ])
def protect(ctx, path, password, allow_print, allow_copy, allow_edit):
    if not password:
        raise ToolError("Informe uma senha.")
    perm = pymupdf.PDF_PERM_ACCESSIBILITY
    if allow_print:
        perm |= pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ
    if allow_copy:
        perm |= pymupdf.PDF_PERM_COPY
    if allow_edit:
        perm |= pymupdf.PDF_PERM_MODIFY | pymupdf.PDF_PERM_ANNOTATE | pymupdf.PDF_PERM_FORM | pymupdf.PDF_PERM_ASSEMBLE
    with _open(path) as doc:
        dest = ctx.out(f"{path.stem}_protegido", ".pdf")
        _save(doc, dest, encryption=pymupdf.PDF_ENCRYPT_AES_256,
              user_pw=password, owner_pw=secrets.token_urlsafe(24), permissions=perm)
    return [dest]


@tool("pdf-unlock", "Desbloquear PDF", "pdf",
      "Remove a senha e as restrições de um PDF (você precisa saber a senha, se houver).",
      "pdf", icon="lock-open", options=[
          Option("password", "Senha atual", "password", "", help="Deixe vazio se o PDF abre sem senha"),
      ])
def unlock(ctx, path, password):
    with _open(path, password) as doc:
        dest = ctx.out(f"{path.stem}_desbloqueado", ".pdf")
        _save(doc, dest, encryption=pymupdf.PDF_ENCRYPT_NONE)
    return [dest]


# ------------------------------------------------------------------ edit

COLOR_CHOICES = [("#808080", "Cinza"), ("#e5322d", "Vermelho"), ("#1f5fbf", "Azul"), ("#000000", "Preto")]


@tool("pdf-watermark", "Marca d'água", "pdf",
      "Escreve um texto semitransparente sobre as páginas.",
      "pdf", icon="stamp", options=[
          Option("text", "Texto", "str", "CONFIDENCIAL"),
          Option("fontsize", "Tamanho da fonte", "int", 60, min=6, max=400),
          Option("opacity", "Opacidade (%)", "int", 25, min=1, max=100),
          Option("angle", "Inclinação (graus)", "int", 45, min=-180, max=180),
          Option("color", "Cor", "color", "#808080"),
          Option("tile", "Repetir em mosaico", "bool", False),
          Option("pages", "Páginas", "pages", "", help=PAGES_HELP),
      ])
def watermark(ctx, path, text, fontsize, opacity, angle, color, tile, pages):
    if not text.strip():
        raise ToolError("Informe o texto da marca d'água.")
    font = pymupdf.Font("helv")
    rgb = hex_to_rgb(color)
    width = font.text_length(text, fontsize)
    with _open(path) as doc:
        sel = parse_pages(pages, doc.page_count)
        for k, i in enumerate(sel):
            ctx.progress(k / len(sel))
            page = doc[i]
            _straighten(page)
            r = page.rect
            if tile:
                step_x, step_y = width + fontsize * 2, fontsize * 4
                centers = [pymupdf.Point(x, y)
                           for y in _frange(-r.height * 0.25, r.height * 1.25, step_y)
                           for x in _frange(-r.width * 0.25, r.width * 1.25, step_x)]
            else:
                centers = [pymupdf.Point(r.width / 2, r.height / 2)]
            for c in centers:
                tw = pymupdf.TextWriter(r, opacity=opacity / 100, color=rgb)
                tw.append(pymupdf.Point(c.x - width / 2, c.y + fontsize * 0.35), text, font=font, fontsize=fontsize)
                tw.write_text(page, morph=(c, pymupdf.Matrix(-angle)))
        dest = ctx.out(f"{path.stem}_marca", ".pdf")
        _save(doc, dest)
    return [dest]


def _frange(start, stop, step):
    v = start
    while v < stop:
        yield v
        v += step


@tool("pdf-page-numbers", "Numerar páginas", "pdf",
      "Adiciona números de página no rodapé ou no topo.",
      "pdf", icon="list-ordered", options=[
          Option("position", "Posição", "choice", "bottom-center", choices=[
              ("bottom-center", "Rodapé, centro"), ("bottom-right", "Rodapé, direita"),
              ("bottom-left", "Rodapé, esquerda"), ("top-center", "Topo, centro"),
              ("top-right", "Topo, direita"), ("top-left", "Topo, esquerda")]),
          Option("fmt", "Formato", "choice", "{n}", choices=[
              ("{n}", "1"), ("{n} / {total}", "1 / 10"),
              ("Página {n}", "Página 1"), ("Página {n} de {total}", "Página 1 de 10")]),
          Option("start", "Começar em", "int", 1, min=0, max=100000),
          Option("skip_first", "Não numerar a primeira página", "bool", False),
          Option("fontsize", "Tamanho da fonte", "int", 11, min=5, max=72),
          Option("margin", "Distância da borda (mm)", "float", 10.0, min=0, max=100),
          Option("color", "Cor", "color", "#000000"),
      ])
def page_numbers(ctx, path, position, fmt, start, skip_first, fontsize, margin, color):
    rgb = hex_to_rgb(color, (0, 0, 0))
    font = pymupdf.Font("helv")
    with _open(path) as doc:
        total = doc.page_count
        first = 1 if skip_first else 0
        for i in range(first, total):
            page = doc[i]
            _straighten(page)
            r = page.rect
            label = fmt.format(n=start + i - first, total=total - first + start - 1)
            w = font.text_length(label, fontsize)
            vert, horiz = position.split("-")
            x = {"left": margin * MM, "center": (r.width - w) / 2, "right": r.width - margin * MM - w}[horiz]
            y = margin * MM + fontsize if vert == "top" else r.height - margin * MM
            page.insert_text((x, y), label, fontsize=fontsize, fontname="helv", color=rgb)
        dest = ctx.out(f"{path.stem}_numerado", ".pdf")
        _save(doc, dest)
    return [dest]


# ------------------------------------------------------------------ images

@tool("pdf-to-image", "PDF para imagem", "pdf",
      "Converte cada página em uma imagem PNG ou JPG.",
      "pdf", icon="file-image", options=[
          Option("fmt", "Formato", "choice", "png", choices=[("png", "PNG"), ("jpg", "JPG"), ("webp", "WEBP")]),
          Option("dpi", "Resolução (DPI)", "int", 150, min=36, max=1200),
          Option("pages", "Páginas", "pages", "", help=PAGES_HELP),
      ])
def to_image(ctx, path, fmt, dpi, pages):
    results = []
    with _open(path) as doc:
        sel = parse_pages(pages, doc.page_count)
        folder = ctx.out_folder(f"{path.stem}_imagens") if len(sel) > 1 else ctx.out_dir
        for k, i in enumerate(sel):
            ctx.progress(k / len(sel), f"Página {i + 1}")
            pix = doc[i].get_pixmap(dpi=dpi, alpha=False)
            dest = folder / f"{path.stem}_p{i + 1:03d}.{fmt}"
            if fmt == "png":
                pix.save(dest)
            else:
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                img.save(dest, quality=90, dpi=(dpi, dpi))
            results.append(dest)
    return results


@tool("image-to-pdf", "Imagem para PDF", "pdf",
      "Junta imagens (JPG, PNG, WEBP…) em um PDF, uma por página, na ordem da lista.",
      "image", mode="combine", icon="images", options=[
          Option("page_size", "Tamanho da página", "choice", "fit", choices=[
              ("fit", "Igual à imagem"), ("a4", "A4 (orientação automática)"),
              ("a4p", "A4 retrato"), ("letter", "Carta (orientação automática)")]),
          Option("margin", "Margem (mm)", "float", 0.0, min=0, max=100, show_if=("page_size", ("a4", "a4p", "letter"))),
      ])
def image_to_pdf(ctx, paths, page_size, margin):
    out = pymupdf.open()
    for k, p in enumerate(paths):
        ctx.progress(k / len(paths), p.name)
        data, (w, h) = _image_for_pdf(p)
        if page_size == "fit":
            pw, ph = w * 0.75, h * 0.75  # px at 96 dpi -> pt
        else:
            base = pymupdf.paper_size("letter" if page_size == "letter" else "a4")
            pw, ph = base
            if page_size != "a4p" and w > h:
                pw, ph = ph, pw
        page = out.new_page(width=pw, height=ph)
        m = 0 if page_size == "fit" else margin * MM
        page.insert_image(pymupdf.Rect(m, m, pw - m, ph - m), stream=data, keep_proportion=True)
    dest = ctx.out(f"{paths[0].stem}_imagens" if len(paths) > 1 else paths[0].stem, ".pdf")
    _save(out, dest)
    ctx.log(f"{len(paths)} imagem(ns) → {dest.name}")
    return [dest]


def _image_for_pdf(path: Path) -> tuple[bytes, tuple[int, int]]:
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        size = im.size
        if path.suffix.lower() in (".jpg", ".jpeg") and im.mode in ("RGB", "L") and \
                not im.getexif().get(0x0112, 1) > 1:
            return path.read_bytes(), size
        buf = io.BytesIO()
        if im.mode in ("RGBA", "LA", "P"):
            im.convert("RGBA").save(buf, "PNG")
        else:
            im.convert("RGB").save(buf, "JPEG", quality=92)
        return buf.getvalue(), size


@tool("pdf-extract-images", "Extrair imagens do PDF", "pdf",
      "Salva todas as imagens embutidas no PDF em seus formatos originais.",
      "pdf", icon="image-down", options=[
          Option("min_size", "Ignorar menores que (px)", "int", 50, min=0, max=5000),
      ])
def extract_images(ctx, path, min_size):
    results, seen = [], set()
    folder = None
    with _open(path) as doc:
        for i, page in enumerate(doc):
            ctx.progress(i / doc.page_count)
            for img in page.get_images(full=True):
                xref = img[0]
                if xref in seen:
                    continue
                seen.add(xref)
                info = doc.extract_image(xref)
                if not info or min(info["width"], info["height"]) < min_size:
                    continue
                folder = folder or ctx.out_folder(f"{path.stem}_imagens")
                dest = folder / f"{path.stem}_p{i + 1:03d}_{len(results) + 1:03d}.{info['ext']}"
                dest.write_bytes(info["image"])
                results.append(dest)
    ctx.log(f"{path.name}: {len(results)} imagem(ns) extraída(s)")
    return results


@tool("pdf-extract-text", "Extrair texto do PDF", "pdf",
      "Salva todo o texto do PDF em um arquivo .txt.",
      "pdf", icon="file-text")
def extract_text(ctx, path):
    with _open(path) as doc:
        parts = []
        for i, page in enumerate(doc):
            ctx.progress(i / doc.page_count)
            parts.append(page.get_text("text", sort=True))
    text = "\f".join(parts)
    if not text.strip():
        ctx.log(f"{path.name}: nenhum texto encontrado (o PDF pode ser escaneado; seria preciso OCR).")
    dest = ctx.out(path.stem, ".txt")
    dest.write_text(text, encoding="utf-8")
    return [dest]


# ------------------------------------------------------------------ more

NUP_GRIDS = {"2": (2, 1), "4": (2, 2), "6": (2, 3), "8": (2, 4), "9": (3, 3), "16": (4, 4)}


@tool("pdf-nup", "Várias páginas por folha", "pdf",
      "Coloca 2, 4, 6, 9 ou 16 páginas em cada folha, para imprimir economizando papel.",
      "pdf", icon="grid-2x2", options=[
          Option("per_sheet", "Páginas por folha", "choice", "2", choices=[(k, k) for k in NUP_GRIDS]),
          Option("paper", "Papel", "choice", "a4", choices=[("a4", "A4"), ("letter", "Carta"), ("a3", "A3")]),
          Option("margin", "Margem (mm)", "float", 5.0, min=0, max=50),
          Option("frame", "Desenhar contorno nas páginas", "bool", False),
      ])
def nup(ctx, path, per_sheet, paper, margin, frame):
    a, b = NUP_GRIDS[per_sheet]
    with _open(path) as src:
        paper_w, paper_h = pymupdf.paper_size(paper)
        first = src[0].rect
        m = margin * MM
        # pick the sheet orientation and grid that make the pages biggest
        best = None
        for cols, rows in {(a, b), (b, a)}:
            for pw, ph in ((paper_w, paper_h), (paper_h, paper_w)):
                cw, ch = (pw - 2 * m) / cols, (ph - 2 * m) / rows
                scale = min(cw / first.width, ch / first.height)
                if best is None or scale > best[0]:
                    best = (scale, cols, rows, pw, ph, cw, ch)
        _, cols, rows, pw, ph, cw, ch = best
        out = pymupdf.open()
        page = None
        for i in range(src.page_count):
            ctx.progress(i / src.page_count)
            k = i % (cols * rows)
            if k == 0:
                page = out.new_page(width=pw, height=ph)
            r, c = divmod(k, cols)
            cell = pymupdf.Rect(m + c * cw, m + r * ch, m + (c + 1) * cw, m + (r + 1) * ch)
            cell = cell + (2, 2, -2, -2)
            page.show_pdf_page(cell, src, i, keep_proportion=True)
            if frame:
                page.draw_rect(cell, color=(0.6, 0.6, 0.6), width=0.5)
        dest = ctx.out(f"{path.stem}_{per_sheet}por_folha", ".pdf")
        _save(out, dest)
    ctx.log(f"{path.name}: {out.page_count} folha(s)")
    return [dest]


@tool("pdf-metadata", "Editar metadados do PDF", "pdf",
      "Altera título, autor, assunto e palavras-chave, ou apaga todos os metadados.",
      "pdf", icon="file-cog", options=[
          Option("title", "Título", "str", "", help="Vazio = manter o atual"),
          Option("author", "Autor", "str", "", help="Vazio = manter o atual"),
          Option("subject", "Assunto", "str", "", help="Vazio = manter o atual"),
          Option("keywords", "Palavras-chave", "str", "", help="Vazio = manter o atual"),
          Option("clear", "Apagar todos os metadados", "bool", False),
      ])
def metadata(ctx, path, title, author, subject, keywords, clear):
    with _open(path) as doc:
        meta = {} if clear else dict(doc.metadata or {})
        for key, value in (("title", title), ("author", author), ("subject", subject), ("keywords", keywords)):
            if value.strip():
                meta[key] = value.strip()
        if clear:
            doc.del_xml_metadata()
        doc.set_metadata({k: v for k, v in meta.items() if k in (
            "title", "author", "subject", "keywords", "creator", "producer", "creationDate", "modDate")})
        dest = ctx.out(f"{path.stem}_metadados", ".pdf")
        _save(doc, dest)
    return [dest]


@tool("pdf-remove-blank", "Remover páginas em branco", "pdf",
      "Detecta e remove páginas vazias (comum em PDFs escaneados).",
      "pdf", icon="file-minus-2", options=[
          Option("tolerance", "Tolerância p/ escaneados (% de pixels com conteúdo)", "float", 0.2, min=0, max=20,
                 help="Para páginas escaneadas: abaixo disso a página é considerada em branco"),
      ])
def remove_blank(ctx, path, tolerance):
    with _open(path) as doc:
        keep = []
        for i, page in enumerate(doc):
            ctx.progress(i / doc.page_count)
            if _page_has_content(page, tolerance):
                keep.append(i)
        removed = doc.page_count - len(keep)
        if not keep:
            raise ToolError(f"{path.name}: todas as páginas parecem em branco; nada foi alterado.")
        doc.select(keep)
        dest = ctx.out(f"{path.stem}_sem_brancas", ".pdf")
        _save(doc, dest, garbage=4)
    ctx.log(f"{path.name}: {removed} página(s) em branco removida(s)")
    return [dest]


def _page_has_content(page: pymupdf.Page, tolerance: float) -> bool:
    if page.get_text("text").strip():
        return True
    if any(d.get("items") for d in page.get_drawings()):
        return True
    if not page.get_images():
        return False
    # scanned page: count non-white pixels (scanner noise stays under the tolerance)
    pix = page.get_pixmap(dpi=50, colorspace=pymupdf.csGRAY, alpha=False)
    samples = pix.samples
    dark = sum(1 for v in samples if v < 200)
    return dark / max(1, len(samples)) * 100 > tolerance


@tool("pdf-interleave", "Intercalar frente e verso", "pdf",
      "Junta dois PDFs alternando as páginas (1ª do primeiro, 1ª do segundo…). Ideal para scanner sem duplex.",
      "pdf", mode="combine", min_files=2, icon="shuffle", options=[
          Option("reverse_second", "O segundo PDF está em ordem inversa (versos escaneados de trás para frente)",
                 "bool", True),
      ])
def interleave(ctx, paths, reverse_second):
    if len(paths) != 2:
        raise ToolError("Adicione exatamente 2 PDFs: frentes e versos.")
    with _open(paths[0]) as a, _open(paths[1]) as b:
        out = pymupdf.open()
        backs = list(range(b.page_count))
        if reverse_second:
            backs.reverse()
        for i in range(max(a.page_count, b.page_count)):
            if i < a.page_count:
                out.insert_pdf(a, from_page=i, to_page=i)
            if i < len(backs):
                out.insert_pdf(b, from_page=backs[i], to_page=backs[i])
        dest = ctx.out(f"{paths[0].stem}_intercalado", ".pdf")
        _save(out, dest)
    return [dest]
