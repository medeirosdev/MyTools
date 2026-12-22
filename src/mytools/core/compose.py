"""Image composition and editing: merge, split, pad, borders, filters, watermark, GIF, icons."""

from __future__ import annotations

import statistics
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from ..registry import Option, ToolError, tool
from ..utils import hex_to_rgb
from .image import ASPECTS, KEEP_CHOICES, _format_for, aspect_value, open_image, save_image

OUT_FORMATS = [("png", "PNG"), ("jpg", "JPG"), ("webp", "WEBP")]
PIL_OUT = {"png": ("PNG", ".png"), "jpg": ("JPEG", ".jpg"), "webp": ("WEBP", ".webp")}
ALIGN = [("center", "Centro"), ("start", "Início (topo/esquerda)"), ("end", "Fim (base/direita)")]


def _rgb255(color: str, default=(1.0, 1.0, 1.0)) -> tuple[int, int, int]:
    return tuple(round(c * 255) for c in hex_to_rgb(color, default))  # type: ignore[return-value]


def _offset(free: int, align: str) -> int:
    return {"start": 0, "center": free // 2, "end": free}[align]


def _resize(im: Image.Image, size: tuple[int, int]) -> Image.Image:
    size = (max(1, round(size[0])), max(1, round(size[1])))
    return im if im.size == size else im.resize(size, Image.LANCZOS)


# ------------------------------------------------------------------ merge

@tool("image-merge", "Juntar imagens", "image",
      "Une PNG, JPG, WEBP… em uma única imagem: lado a lado, uma embaixo da outra ou em grade (colagem).",
      "image", mode="combine", min_files=2, icon="layout-panel-left", order=10, options=[
          Option("layout", "Disposição", "choice", "horizontal", choices=[
              ("horizontal", "Lado a lado"), ("vertical", "Empilhadas"), ("grid", "Grade / colagem")]),
          Option("columns", "Colunas", "int", 2, min=1, max=50, show_if=("layout", ("grid",))),
          Option("match", "Igualar tamanhos", "bool", True,
                 help="Redimensiona para a mesma altura (horizontal), largura (vertical) ou célula (grade)"),
          Option("align", "Alinhamento", "choice", "center", choices=ALIGN),
          Option("spacing", "Espaço entre imagens (px)", "int", 0, min=0, max=2000),
          Option("margin", "Margem externa (px)", "int", 0, min=0, max=2000),
          Option("background", "Fundo", "choice", "color", choices=[("color", "Cor"), ("transparent", "Transparente")]),
          Option("color", "Cor do fundo", "color", "#ffffff", show_if=("background", ("color",))),
          Option("fmt", "Formato de saída", "choice", "png", choices=OUT_FORMATS),
      ])
def merge(ctx, paths, layout, columns, match, align, spacing, margin, background, color, fmt):
    imgs = []
    for i, p in enumerate(paths):
        ctx.progress(i / len(paths) * 0.5, p.name)
        imgs.append(open_image(p).convert("RGBA"))
    sp, m = spacing, margin

    if layout == "horizontal":
        if match:
            h = statistics.median_low(im.height for im in imgs)
            imgs = [_resize(im, (im.width * h / im.height, h)) for im in imgs]
        H = max(im.height for im in imgs)
        W = sum(im.width for im in imgs) + sp * (len(imgs) - 1)
        canvas = _canvas(W + 2 * m, H + 2 * m, background, color)
        x = m
        for im in imgs:
            canvas.alpha_composite(im, (x, m + _offset(H - im.height, align)))
            x += im.width + sp
    elif layout == "vertical":
        if match:
            w = statistics.median_low(im.width for im in imgs)
            imgs = [_resize(im, (w, im.height * w / im.width)) for im in imgs]
        W = max(im.width for im in imgs)
        H = sum(im.height for im in imgs) + sp * (len(imgs) - 1)
        canvas = _canvas(W + 2 * m, H + 2 * m, background, color)
        y = m
        for im in imgs:
            canvas.alpha_composite(im, (m + _offset(W - im.width, align), y))
            y += im.height + sp
    else:
        cols = max(1, min(columns, len(imgs)))
        rows = -(-len(imgs) // cols)
        if match:
            cw = statistics.median_low(im.width for im in imgs)
            ch = statistics.median_low(im.height for im in imgs)
            fitted = []
            for im in imgs:
                s = min(cw / im.width, ch / im.height)
                fitted.append(_resize(im, (im.width * s, im.height * s)))
            imgs = fitted
        else:
            cw, ch = max(im.width for im in imgs), max(im.height for im in imgs)
        W, H = cols * cw + sp * (cols - 1), rows * ch + sp * (rows - 1)
        canvas = _canvas(W + 2 * m, H + 2 * m, background, color)
        for i, im in enumerate(imgs):
            r, c = divmod(i, cols)
            x = m + c * (cw + sp) + _offset(cw - im.width, align)
            y = m + r * (ch + sp) + _offset(ch - im.height, align)
            canvas.alpha_composite(im, (x, y))

    ctx.progress(0.85, "Salvando…")
    pil_fmt, ext = PIL_OUT[fmt]
    dest = ctx.out(f"{paths[0].stem}_juntadas", ext)
    save_image(canvas, dest, pil_fmt, quality=92, background=_rgb255(color))
    ctx.log(f"{len(paths)} imagens → {canvas.width}×{canvas.height} px")
    return [dest]


def _canvas(w: int, h: int, background: str, color: str) -> Image.Image:
    fill = (0, 0, 0, 0) if background == "transparent" else (*_rgb255(color), 255)
    return Image.new("RGBA", (int(w), int(h)), fill)


# ------------------------------------------------------------------ split

@tool("image-split", "Dividir imagem em partes", "image",
      "Corta a imagem em uma grade de pedaços (ex: carrossel do Instagram, quebra-cabeça, impressão em folhas).",
      "image", icon="grid-3x3", order=11, options=[
          Option("rows", "Linhas", "int", 1, min=1, max=100),
          Option("cols", "Colunas", "int", 3, min=1, max=100),
          Option("fmt", "Formato de saída", "choice", "keep", choices=KEEP_CHOICES),
      ])
def split(ctx, path, rows, cols, fmt):
    im = open_image(path)
    w, h = im.size
    if cols > w or rows > h:
        raise ToolError("Mais partes do que pixels na imagem.")
    pil_fmt, ext = _format_for(path, fmt)
    folder = ctx.out_folder(f"{path.stem}_partes")
    results = []
    for r in range(rows):
        for c in range(cols):
            box = (round(c * w / cols), round(r * h / rows), round((c + 1) * w / cols), round((r + 1) * h / rows))
            dest = folder / f"{path.stem}_{r + 1}x{c + 1}{ext}"
            save_image(im.crop(box), dest, pil_fmt, quality=95)
            results.append(dest)
            ctx.progress(len(results) / (rows * cols))
    return results


# ------------------------------------------------------------------ pad to ratio

@tool("image-pad", "Encaixar em proporção (sem cortar)", "image",
      "Coloca a imagem inteira num formato (1:1, 9:16, 16:9…) preenchendo as sobras com cor ou fundo desfocado.",
      "image", icon="ratio", order=12, options=[
          Option("aspect", "Proporção", "choice", "1:1", choices=[a for a in ASPECTS if a[0] != "free"]),
          Option("background", "Preenchimento", "choice", "blur", choices=[
              ("blur", "Imagem desfocada"), ("color", "Cor"), ("transparent", "Transparente")]),
          Option("color", "Cor", "color", "#ffffff", show_if=("background", ("color",))),
          Option("margin", "Margem (%)", "int", 0, min=0, max=45),
          Option("fmt", "Formato de saída", "choice", "keep", choices=KEEP_CHOICES),
      ])
def pad(ctx, path, aspect, background, color, margin, fmt):
    im = open_image(path).convert("RGBA")
    ratio = aspect_value(aspect)
    w, h = im.size
    inner_w, inner_h = (w, w / ratio) if w / h > ratio else (h * ratio, h)
    scale = 1 / (1 - 2 * margin / 100)
    W, H = round(inner_w * scale), round(inner_h * scale)
    if background == "blur":
        s = max(W / w, H / h)
        bg = _resize(im, (w * s, h * s))
        bg = bg.crop(((bg.width - W) // 2, (bg.height - H) // 2, (bg.width - W) // 2 + W, (bg.height - H) // 2 + H))
        bg = bg.filter(ImageFilter.GaussianBlur(max(W, H) / 35))
        bg = ImageEnhance.Brightness(bg.convert("RGB")).enhance(0.8).convert("RGBA")
    else:
        bg = _canvas(W, H, background, color)
    bg.alpha_composite(im, ((W - w) // 2, (H - h) // 2))
    pil_fmt, ext = _format_for(path, fmt)
    if background == "transparent" and pil_fmt in ("JPEG", "BMP"):
        pil_fmt, ext = "PNG", ".png"
    dest = ctx.out(f"{path.stem}_{aspect.replace(':', 'x')}", ext)
    save_image(bg, dest, pil_fmt, quality=93, background=_rgb255(color))
    return [dest]


# ------------------------------------------------------------------ borders

@tool("image-border", "Bordas e cantos arredondados", "image",
      "Adiciona moldura colorida e/ou arredonda os cantos da imagem.",
      "image", icon="square-round-corner", order=13, options=[
          Option("border", "Espessura da borda (px)", "int", 20, min=0, max=2000),
          Option("color", "Cor da borda", "color", "#ffffff"),
          Option("radius", "Arredondar cantos (px)", "int", 0, min=0, max=5000),
          Option("fmt", "Formato de saída", "choice", "keep", choices=KEEP_CHOICES),
      ])
def border(ctx, path, border, color, radius, fmt):
    im = open_image(path).convert("RGBA")
    if border:
        framed = Image.new("RGBA", (im.width + 2 * border, im.height + 2 * border), (*_rgb255(color), 255))
        framed.alpha_composite(im, (border, border))
        im = framed
    pil_fmt, ext = _format_for(path, fmt)
    if radius:
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius=radius, fill=255)
        im.putalpha(Image.composite(im.getchannel("A"), mask, mask))
        if pil_fmt in ("JPEG", "BMP"):
            pil_fmt, ext = "PNG", ".png"  # keep the transparent corners
    if not border and not radius:
        raise ToolError("Defina a espessura da borda ou o arredondamento.")
    dest = ctx.out(f"{path.stem}_borda", ext)
    save_image(im, dest, pil_fmt, quality=95)
    return [dest]


# ------------------------------------------------------------------ filters

EFFECTS = [("none", "Nenhum"), ("grayscale", "Preto e branco"), ("sepia", "Sépia"), ("invert", "Negativo"),
           ("blur", "Desfocar"), ("sharpen", "Nitidez extra"), ("emboss", "Relevo"), ("contour", "Contorno"),
           ("posterize", "Posterizar"), ("pixelate", "Pixelar")]


@tool("image-filters", "Ajustes e filtros", "image",
      "Brilho, contraste, saturação, nitidez e efeitos (preto e branco, sépia, desfoque, pixelar…).",
      "image", icon="palette", order=14, options=[
          Option("brightness", "Brilho", "int", 0, min=-100, max=100),
          Option("contrast", "Contraste", "int", 0, min=-100, max=100),
          Option("saturation", "Saturação", "int", 0, min=-100, max=100),
          Option("sharpness", "Nitidez", "int", 0, min=-100, max=100),
          Option("effect", "Efeito", "choice", "none", choices=EFFECTS),
          Option("strength", "Intensidade do efeito", "int", 5, min=1, max=50,
                 show_if=("effect", ("blur", "pixelate", "posterize"))),
          Option("autocontrast", "Ajuste automático de níveis", "bool", False),
          Option("fmt", "Formato de saída", "choice", "keep", choices=KEEP_CHOICES),
      ])
def filters(ctx, path, brightness, contrast, saturation, sharpness, effect, strength, autocontrast, fmt):
    im = open_image(path)
    alpha = im.getchannel("A") if im.mode in ("RGBA", "LA") else None
    rgb = im.convert("RGB")
    if autocontrast:
        rgb = ImageOps.autocontrast(rgb, cutoff=1)
    for enh, val in ((ImageEnhance.Brightness, brightness), (ImageEnhance.Contrast, contrast),
                     (ImageEnhance.Color, saturation), (ImageEnhance.Sharpness, sharpness)):
        if val:
            rgb = enh(rgb).enhance(1 + val / 100 * (2 if enh is ImageEnhance.Sharpness else 1))
    if effect == "grayscale":
        rgb = ImageOps.grayscale(rgb).convert("RGB")
    elif effect == "sepia":
        rgb = ImageOps.colorize(ImageOps.grayscale(rgb), "#2b1d0e", "#f3e3c3", mid="#a9825a")
    elif effect == "invert":
        rgb = ImageOps.invert(rgb)
    elif effect == "blur":
        rgb = rgb.filter(ImageFilter.GaussianBlur(strength))
    elif effect == "sharpen":
        rgb = rgb.filter(ImageFilter.UnsharpMask(radius=2, percent=160, threshold=2))
    elif effect == "emboss":
        rgb = rgb.filter(ImageFilter.EMBOSS)
    elif effect == "contour":
        rgb = rgb.filter(ImageFilter.CONTOUR)
    elif effect == "posterize":
        rgb = ImageOps.posterize(rgb, max(1, 8 - min(7, strength // 3)))
    elif effect == "pixelate":
        block = max(2, strength * 2)
        small = rgb.resize((max(1, rgb.width // block), max(1, rgb.height // block)), Image.BILINEAR)
        rgb = small.resize(rgb.size, Image.NEAREST)
    out = rgb
    if alpha is not None:
        out = rgb.convert("RGBA")
        out.putalpha(alpha)
    pil_fmt, ext = _format_for(path, fmt)
    dest = ctx.out(f"{path.stem}_editada", ext)
    save_image(out, dest, pil_fmt, quality=93)
    return [dest]


# ------------------------------------------------------------------ watermark

POSITIONS = [("center", "Centro"), ("bottom-right", "Canto inferior direito"), ("bottom-left", "Canto inferior esquerdo"),
             ("top-right", "Canto superior direito"), ("top-left", "Canto superior esquerdo"), ("tile", "Mosaico")]


@tool("image-watermark", "Marca d'água em imagem", "image",
      "Escreve um texto semitransparente sobre as fotos, no centro, nos cantos ou em mosaico.",
      "image", icon="type", order=15, options=[
          Option("text", "Texto", "str", "© Meu nome"),
          Option("position", "Posição", "choice", "bottom-right", choices=POSITIONS),
          Option("size", "Tamanho (% da largura)", "int", 4, min=1, max=50),
          Option("opacity", "Opacidade (%)", "int", 60, min=1, max=100),
          Option("color", "Cor", "color", "#ffffff"),
          Option("angle", "Inclinação (graus)", "int", 0, min=-180, max=180),
          Option("fmt", "Formato de saída", "choice", "keep", choices=KEEP_CHOICES),
      ])
def watermark(ctx, path, text, position, size, opacity, color, angle, fmt):
    if not text.strip():
        raise ToolError("Informe o texto da marca d'água.")
    im = open_image(path).convert("RGBA")
    fsize = max(8, round(im.width * size / 100))
    try:
        font = ImageFont.load_default(size=fsize)
    except TypeError:  # very old Pillow
        font = ImageFont.load_default()
    l, t, r, b = font.getbbox(text)
    tw, th = r - l, b - t
    pad = round(fsize * 0.3)
    stamp = Image.new("RGBA", (tw + 2 * pad, th + 2 * pad), (0, 0, 0, 0))
    ImageDraw.Draw(stamp).text((pad - l, pad - t), text, font=font,
                               fill=(*_rgb255(color), round(255 * opacity / 100)))
    if angle:
        stamp = stamp.rotate(angle, expand=True, resample=Image.BICUBIC)
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    margin = round(min(im.size) * 0.03)
    W, H = im.size
    sw, sh = stamp.size
    if position == "tile":
        for y in range(-sh, H + sh, round(sh * 2.5)):
            for x in range(-sw, W + sw, round(sw * 1.6)):
                layer.paste(stamp, (x, y), stamp)
    else:
        pos = {
            "center": ((W - sw) // 2, (H - sh) // 2),
            "bottom-right": (W - sw - margin, H - sh - margin),
            "bottom-left": (margin, H - sh - margin),
            "top-right": (W - sw - margin, margin),
            "top-left": (margin, margin),
        }[position]
        layer.paste(stamp, pos, stamp)
    out = Image.alpha_composite(im, layer)
    pil_fmt, ext = _format_for(path, fmt)
    dest = ctx.out(f"{path.stem}_marca", ext)
    save_image(out, dest, pil_fmt, quality=93)
    return [dest]


# ------------------------------------------------------------------ animation

@tool("image-to-gif", "Imagens para GIF animado", "image",
      "Transforma uma sequência de imagens em GIF ou WEBP animado, na ordem da lista.",
      "image", mode="combine", min_files=2, icon="gallery-horizontal-end", order=16, options=[
          Option("fmt", "Formato", "choice", "gif", choices=[("gif", "GIF"), ("webp", "WEBP animado (melhor qualidade)")]),
          Option("duration", "Tempo de cada quadro (ms)", "int", 500, min=20, max=60000),
          Option("loop", "Repetir sem parar", "bool", True),
          Option("width", "Largura (px, 0 = da primeira imagem)", "int", 0, min=0, max=4000),
      ])
def to_gif(ctx, paths, fmt, duration, loop, width):
    first = open_image(paths[0])
    W = width or first.width
    H = round(first.height * W / first.width)
    frames = []
    for i, p in enumerate(paths):
        ctx.progress(i / len(paths) * 0.8, p.name)
        im = open_image(p).convert("RGBA")
        s = min(W / im.width, H / im.height)
        im = _resize(im, (im.width * s, im.height * s))
        frame = Image.new("RGBA", (W, H), (255, 255, 255, 255) if fmt == "gif" else (0, 0, 0, 0))
        frame.alpha_composite(im, ((W - im.width) // 2, (H - im.height) // 2))
        frames.append(frame)
    dest = ctx.out(f"{paths[0].stem}_animado", f".{fmt}")
    if fmt == "gif":
        frames = [f.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT) for f in frames]
        extra = dict(disposal=2, optimize=True)
    else:
        extra = dict(quality=90)
    frames[0].save(dest, fmt.upper(), save_all=True, append_images=frames[1:], duration=duration,
                   loop=0 if loop else 1, **extra)
    ctx.log(f"{len(frames)} quadros, {W}×{H} px")
    return [dest]


@tool("gif-frames", "Extrair quadros de GIF", "image",
      "Salva cada quadro de um GIF, WEBP ou PNG animado como imagem separada.",
      "image", icon="layers-2", order=17, options=[
          Option("fmt", "Formato", "choice", "png", choices=OUT_FORMATS),
      ])
def gif_frames(ctx, path, fmt):
    try:
        im = Image.open(path)
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"Não foi possível abrir {path.name}: {e}") from e
    n = getattr(im, "n_frames", 1)
    if n < 2:
        raise ToolError(f"{path.name} não é animado (tem só 1 quadro).")
    pil_fmt, ext = PIL_OUT[fmt]
    folder = ctx.out_folder(f"{path.stem}_quadros")
    results = []
    for i in range(n):
        im.seek(i)
        dest = folder / f"{path.stem}_{i + 1:04d}{ext}"
        save_image(im.convert("RGBA"), dest, pil_fmt, quality=95)
        results.append(dest)
        ctx.progress((i + 1) / n)
    return results


# ------------------------------------------------------------------ icons

@tool("image-favicon", "Gerar ícones e favicon", "image",
      "Cria favicon.ico e os ícones de app/site (16 a 512 px, Apple e Android) a partir de uma imagem.",
      "image", icon="app-window", order=18, options=[
          Option("square", "Para imagens não quadradas", "choice", "pad", choices=[
              ("pad", "Completar com transparência"), ("crop", "Cortar o centro")]),
      ])
def favicon(ctx, path, square):
    im = open_image(path).convert("RGBA")
    side = max(im.size) if square == "pad" else min(im.size)
    if square == "pad":
        sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        sq.alpha_composite(im, ((side - im.width) // 2, (side - im.height) // 2))
    else:
        sq = ImageOps.fit(im, (side, side), Image.LANCZOS)
    folder = ctx.out_folder(f"{path.stem}_icones")
    results = []
    ico = folder / "favicon.ico"
    sq.save(ico, "ICO", sizes=[(s, s) for s in (16, 32, 48, 64) if s <= side] or [(side, side)])
    results.append(ico)
    for name, s in (("favicon-16x16", 16), ("favicon-32x32", 32), ("apple-touch-icon", 180),
                    ("android-chrome-192x192", 192), ("android-chrome-512x512", 512), ("icon-1024", 1024)):
        dest = folder / f"{name}.png"
        _resize(sq, (s, s)).save(dest, "PNG", optimize=True)
        results.append(dest)
    if side < 512:
        ctx.log(f"Aviso: a imagem tem {side}px; os ícones maiores foram ampliados.")
    return results


@tool("heic-to-jpg", "HEIC (iPhone) para JPG", "image",
      "Converte fotos HEIC/HEIF do iPhone em JPG ou PNG, mantendo a orientação.",
      "heic", icon="tablet-smartphone", order=19, options=[
          Option("fmt", "Converter para", "choice", "jpg", choices=[("jpg", "JPG"), ("png", "PNG"), ("webp", "WEBP")]),
          Option("quality", "Qualidade", "int", 92, min=1, max=100),
      ])
def heic_to_jpg(ctx, path, fmt, quality):
    im = open_image(path)
    pil_fmt, ext = PIL_OUT[fmt]
    dest = ctx.out(path.stem, ext)
    save_image(im, dest, pil_fmt, quality=quality)
    return [dest]
