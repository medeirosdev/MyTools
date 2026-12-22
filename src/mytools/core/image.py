"""Image tools (Pillow, rembg)."""

from __future__ import annotations

import importlib.util
import os
import sys
import types
from pathlib import Path

from PIL import Image, ImageChops, ImageOps, features

from ..registry import Option, ToolError, tool
from ..utils import IS_FROZEN, hex_to_rgb, report_size, user_cache_dir

FORMATS = {
    "png": ("PNG", ".png"),
    "jpg": ("JPEG", ".jpg"),
    "webp": ("WEBP", ".webp"),
    "avif": ("AVIF", ".avif"),
    "bmp": ("BMP", ".bmp"),
    "tiff": ("TIFF", ".tiff"),
    "gif": ("GIF", ".gif"),
    "ico": ("ICO", ".ico"),
}
if not features.check("avif"):
    FORMATS.pop("avif")

FORMAT_CHOICES = [(k, v[0]) for k, v in FORMATS.items()]
KEEP_CHOICES = [("keep", "Manter o original")] + FORMAT_CHOICES
NO_ALPHA = {"JPEG", "BMP"}


def open_image(path: Path) -> Image.Image:
    try:
        im = Image.open(path)
        im.load()
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"Não foi possível abrir {path.name}: {e}") from e
    return ImageOps.exif_transpose(im)


def _format_for(path: Path, fmt: str) -> tuple[str, str]:
    if fmt == "keep":
        ext = path.suffix.lower()
        for name, e in FORMATS.values():
            if e == ext or (ext == ".jpeg" and name == "JPEG") or (ext == ".tif" and name == "TIFF"):
                return name, ext
        return "PNG", ".png"
    return FORMATS[fmt]


def save_image(im: Image.Image, dest: Path, pil_format: str, quality: int = 90,
               background: tuple[int, int, int] = (255, 255, 255), **extra) -> Path:
    if pil_format in NO_ALPHA or (pil_format == "JPEG"):
        if im.mode in ("RGBA", "LA", "P"):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, background)
            bg.paste(rgba, mask=rgba.getchannel("A"))
            im = bg
        elif im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
    elif im.mode == "CMYK":
        im = im.convert("RGB")
    kw: dict = {}
    if pil_format in ("JPEG", "WEBP", "AVIF"):
        kw["quality"] = quality
    if pil_format == "JPEG":
        kw.update(optimize=True, progressive=True)
    if pil_format == "PNG":
        kw["optimize"] = True
    if pil_format == "ICO":
        side = min(256, max(im.size))
        kw["sizes"] = [(s, s) for s in (16, 24, 32, 48, 64, 128, 256) if s <= side]
    kw.update(extra)
    try:
        im.save(dest, pil_format, **kw)
    except Exception as e:  # noqa: BLE001
        dest.unlink(missing_ok=True)
        raise ToolError(f"Falha ao salvar {dest.name}: {e}") from e
    return dest


# ------------------------------------------------------------------ basic edits

@tool("image-resize", "Redimensionar imagem", "image",
      "Muda o tamanho por porcentagem, largura, altura ou para caber em uma caixa.",
      "image", icon="scaling", options=[
          Option("mode", "Modo", "choice", "percent", choices=[
              ("percent", "Porcentagem"), ("width", "Largura (mantém proporção)"),
              ("height", "Altura (mantém proporção)"), ("fit", "Caber em L × A (mantém proporção)"),
              ("exact", "Exatamente L × A (distorce)")]),
          Option("percent", "Porcentagem", "int", 50, min=1, max=1000, show_if=("mode", ("percent",))),
          Option("width", "Largura (px)", "int", 1920, min=1, max=50000, show_if=("mode", ("width", "fit", "exact"))),
          Option("height", "Altura (px)", "int", 1080, min=1, max=50000, show_if=("mode", ("height", "fit", "exact"))),
          Option("no_upscale", "Não aumentar imagens menores", "bool", True),
          Option("fmt", "Formato de saída", "choice", "keep", choices=KEEP_CHOICES),
      ])
def resize(ctx, path, mode, percent, width, height, no_upscale, fmt):
    im = open_image(path)
    w, h = im.size
    if mode == "percent":
        size = (round(w * percent / 100), round(h * percent / 100))
    elif mode == "width":
        size = (width, round(h * width / w))
    elif mode == "height":
        size = (round(w * height / h), height)
    elif mode == "fit":
        s = min(width / w, height / h)
        size = (round(w * s), round(h * s))
    else:
        size = (width, height)
    size = (max(1, size[0]), max(1, size[1]))
    if no_upscale and (size[0] > w or size[1] > h) and mode != "exact":
        size = (w, h)
    out = im.resize(size, Image.LANCZOS) if size != (w, h) else im
    pil_fmt, ext = _format_for(path, fmt)
    dest = ctx.out(f"{path.stem}_{size[0]}x{size[1]}", ext)
    save_image(out, dest, pil_fmt)
    ctx.log(f"{path.name}: {w}×{h} → {size[0]}×{size[1]}")
    return [dest]


ASPECTS = [("free", "Livre"), ("1:1", "1:1 (quadrado)"), ("4:3", "4:3"), ("3:2", "3:2"),
           ("16:9", "16:9"), ("9:16", "9:16 (stories)"), ("4:5", "4:5 (Instagram)"), ("3:4", "3:4")]


def aspect_value(aspect: str) -> float | None:
    if aspect == "free":
        return None
    a, b = aspect.split(":")
    return int(a) / int(b)


@tool("image-crop", "Recortar imagem", "image",
      "Recorta uma área escolhida, centraliza numa proporção (1:1, 16:9…) ou remove bordas automaticamente.",
      "image", icon="crop", hint="crop", options=[
          Option("mode", "Modo", "choice", "area", choices=[
              ("area", "Área (selecione na imagem)"), ("aspect", "Centralizar na proporção"),
              ("trim", "Remover bordas lisas automaticamente")]),
          Option("aspect", "Proporção", "choice", "free", choices=ASPECTS, show_if=("mode", ("area", "aspect"))),
          Option("left", "X (px)", "int", 0, min=0, max=100000, show_if=("mode", ("area",))),
          Option("top", "Y (px)", "int", 0, min=0, max=100000, show_if=("mode", ("area",))),
          Option("width", "Largura (px)", "int", 0, min=0, max=100000, show_if=("mode", ("area",))),
          Option("height", "Altura (px)", "int", 0, min=0, max=100000, show_if=("mode", ("area",))),
          Option("tolerance", "Tolerância", "int", 10, min=0, max=255, show_if=("mode", ("trim",))),
          Option("fmt", "Formato de saída", "choice", "keep", choices=KEEP_CHOICES),
      ])
def crop(ctx, path, mode, aspect, left, top, width, height, tolerance, fmt):
    im = open_image(path)
    w, h = im.size
    if mode == "trim":
        box = _trim_box(im, tolerance)
        if not box:
            raise ToolError(f"{path.name}: não encontrei bordas para remover.")
    elif mode == "aspect":
        ratio = aspect_value(aspect)
        if not ratio:
            raise ToolError("Escolha uma proporção (ex: 1:1 ou 16:9).")
        cw, ch = (w, round(w / ratio)) if w / h < ratio else (round(h * ratio), h)
        box = ((w - cw) // 2, (h - ch) // 2, (w - cw) // 2 + cw, (h - ch) // 2 + ch)
    else:
        if width <= 0 or height <= 0:
            raise ToolError("Defina a área do recorte (largura e altura), ou selecione na imagem.")
        box = (min(left, w - 1), min(top, h - 1), min(left + width, w), min(top + height, h))
    out = im.crop(box)
    pil_fmt, ext = _format_for(path, fmt)
    dest = ctx.out(f"{path.stem}_recorte", ext)
    save_image(out, dest, pil_fmt)
    ctx.log(f"{path.name}: {w}×{h} → {out.width}×{out.height}")
    return [dest]


def _trim_box(im: Image.Image, tolerance: int):
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        alpha = im.convert("RGBA").getchannel("A")
        box = alpha.point(lambda v: 255 if v > tolerance else 0).getbbox()
        if box and box != (0, 0, *im.size):
            return box
    rgb = im.convert("RGB")
    bg = Image.new("RGB", rgb.size, rgb.getpixel((0, 0)))
    diff = ImageChops.difference(rgb, bg).convert("L").point(lambda v: 255 if v > tolerance else 0)
    box = diff.getbbox()
    return box if box and box != (0, 0, *im.size) else None


@tool("image-convert", "Converter imagem", "image",
      "Converte entre PNG, JPG, WEBP, AVIF, BMP, TIFF, GIF e ICO.",
      "image", icon="repeat-2", options=[
          Option("fmt", "Converter para", "choice", "jpg", choices=FORMAT_CHOICES),
          Option("quality", "Qualidade", "int", 90, min=1, max=100, show_if=("fmt", ("jpg", "webp", "avif"))),
          Option("background", "Fundo para transparência", "color", "#ffffff", show_if=("fmt", ("jpg", "bmp"))),
      ])
def convert(ctx, path, fmt, quality, background):
    im = open_image(path)
    pil_fmt, ext = FORMATS[fmt]
    dest = ctx.out(path.stem, ext)
    bg = tuple(round(c * 255) for c in hex_to_rgb(background, (1, 1, 1)))
    save_image(im, dest, pil_fmt, quality=quality, background=bg)
    return [dest]


@tool("image-compress", "Comprimir imagem", "image",
      "Reduz o tamanho do arquivo ajustando qualidade, dimensões e formato.",
      "image", icon="minimize-2", options=[
          Option("quality", "Qualidade (JPG/WEBP/AVIF)", "int", 75, min=1, max=100),
          Option("max_side", "Lado máximo (px, 0 = manter)", "int", 0, min=0, max=50000),
          Option("fmt", "Formato de saída", "choice", "keep", choices=[
              ("keep", "Manter o original"), ("jpg", "JPG"), ("webp", "WEBP (menor)"), ("png", "PNG")]),
          Option("png_colors", "PNG: reduzir para 256 cores", "bool", True),
      ])
def compress(ctx, path, quality, max_side, fmt, png_colors):
    im = open_image(path)
    if max_side and max(im.size) > max_side:
        im.thumbnail((max_side, max_side), Image.LANCZOS)
    pil_fmt, ext = _format_for(path, fmt)
    dest = ctx.out(f"{path.stem}_comprimido", ext)
    if pil_fmt == "PNG" and png_colors and im.mode != "P":
        im = im.convert("RGBA").quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG)
    save_image(im, dest, pil_fmt, quality=quality)
    report_size(ctx, path, dest)
    return [dest]


@tool("image-rotate", "Girar / espelhar imagem", "image",
      "Gira em 90°/180° ou espelha horizontal e verticalmente.",
      "image", icon="flip-horizontal-2", options=[
          Option("action", "Ação", "choice", "cw", choices=[
              ("cw", "Girar 90° horário"), ("ccw", "Girar 90° anti-horário"), ("180", "Girar 180°"),
              ("flip_h", "Espelhar horizontal"), ("flip_v", "Espelhar vertical")]),
      ])
def rotate(ctx, path, action):
    im = open_image(path)
    ops = {
        "cw": Image.Transpose.ROTATE_270, "ccw": Image.Transpose.ROTATE_90, "180": Image.Transpose.ROTATE_180,
        "flip_h": Image.Transpose.FLIP_LEFT_RIGHT, "flip_v": Image.Transpose.FLIP_TOP_BOTTOM,
    }
    out = im.transpose(ops[action])
    pil_fmt, ext = _format_for(path, "keep")
    dest = ctx.out(f"{path.stem}_girado", ext)
    save_image(out, dest, pil_fmt, quality=95)
    return [dest]


@tool("image-strip-metadata", "Remover metadados (EXIF)", "image",
      "Apaga dados de câmera, GPS e data das fotos, sem alterar a imagem.",
      "image", icon="eraser")
def strip_metadata(ctx, path):
    im = open_image(path)
    pil_fmt, ext = _format_for(path, "keep")
    dest = ctx.out(f"{path.stem}_limpo", ext)
    keep = {k: v for k, v in im.info.items() if k in ("transparency", "duration", "loop", "dpi")}
    im.info = keep
    if pil_fmt == "JPEG" and getattr(im, "format", None) == "JPEG":
        try:  # reuse the original quantization tables: no visible quality loss
            im.save(dest, "JPEG", quality="keep", optimize=True)
            return [dest]
        except Exception:  # noqa: BLE001
            dest.unlink(missing_ok=True)
    save_image(im, dest, pil_fmt, quality=95)
    return [dest]


# ------------------------------------------------------------------ AI

BG_MODELS = [
    ("isnet-general-use", "Geral, ISNet (recomendado, 170 MB)"),
    ("birefnet-general-lite", "Alta qualidade, BiRefNet lite (210 MB, mais lento)"),
    ("u2net", "Geral, U²-Net (170 MB)"),
    ("u2netp", "Rápido e leve, U²-Net-P (5 MB)"),
    ("u2net_human_seg", "Pessoas (170 MB)"),
    ("isnet-anime", "Anime e ilustrações (170 MB)"),
]

_sessions: dict = {}

# pymatting (alpha matting) pulls in numba + llvmlite (~180 MB). The packaged app leaves it out;
# rembg imports it at module level, so a stub stands in and the option is hidden.
HAS_MATTING = importlib.util.find_spec("pymatting") is not None


def _stub_pymatting() -> None:
    if HAS_MATTING or "pymatting" in sys.modules:
        return

    def unavailable(*_a, **_k):
        raise ToolError("Refinar bordas não está disponível nesta versão.")

    funcs = {
        "pymatting.alpha.estimate_alpha_cf": "estimate_alpha_cf",
        "pymatting.foreground.estimate_foreground_ml": "estimate_foreground_ml",
        "pymatting.util.util": "stack_images",
    }
    for name in ("pymatting", "pymatting.alpha", "pymatting.foreground", "pymatting.util", *funcs):
        mod = types.ModuleType(name)
        mod.__path__ = []  # mark as package
        if name in funcs:
            setattr(mod, funcs[name], unavailable)
        sys.modules[name] = mod


def _prepare_ai_env() -> Path:
    model_dir = Path(os.environ.get("U2NET_HOME", Path.home() / ".u2net"))
    os.environ.setdefault("U2NET_HOME", str(model_dir))
    if IS_FROZEN:
        os.environ.setdefault("NUMBA_CACHE_DIR", str(user_cache_dir() / "numba"))
    return model_dir


@tool("image-remove-bg", "Remover fundo", "image",
      "Remove o fundo da imagem com IA (roda no seu computador; o modelo é baixado no primeiro uso).",
      "image", icon="wand-sparkles", options=[
          Option("model", "Modelo", "choice", "isnet-general-use", choices=BG_MODELS),
          Option("background", "Novo fundo", "choice", "transparent", choices=[
              ("transparent", "Transparente (PNG)"), ("white", "Branco"), ("black", "Preto"), ("color", "Cor personalizada")]),
          Option("color", "Cor do fundo", "color", "#00b140", show_if=("background", ("color",))),
          Option("crop", "Recortar ao redor do objeto", "bool", False),
          *([Option("alpha_matting", "Refinar bordas (cabelo, pelos; mais lento)", "bool", False)]
            if HAS_MATTING else []),
          Option("mask_only", "Salvar só a máscara (preto e branco)", "bool", False),
      ])
def remove_bg(ctx, path, model, background, color, crop, mask_only, alpha_matting=False):
    model_dir = _prepare_ai_env()
    if not model_dir.exists() or not any(model_dir.rglob(f"{model}.onnx")):
        ctx.log(f"Baixando o modelo '{model}' (só na primeira vez)…")
    ctx.progress(0.05, "Carregando modelo…")
    _stub_pymatting()
    try:
        from rembg import new_session, remove
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"Falha ao carregar o módulo de IA: {e}") from e
    if model not in _sessions:
        try:
            _sessions[model] = new_session(model)
        except Exception as e:  # noqa: BLE001
            raise ToolError(f"Não foi possível carregar o modelo '{model}': {e}. "
                            "Verifique sua conexão na primeira execução.") from e
    ctx.progress(0.3, "Removendo fundo…")
    im = open_image(path).convert("RGBA")
    out = remove(im, session=_sessions[model], only_mask=mask_only, post_process_mask=True,
                 alpha_matting=alpha_matting)
    ctx.progress(0.9, "Salvando…")
    if crop and not mask_only:
        box = out.getchannel("A").point(lambda v: 255 if v > 10 else 0).getbbox()
        if box:
            out = out.crop(box)
    if mask_only:
        dest = ctx.out(f"{path.stem}_mascara", ".png")
        save_image(out.convert("L"), dest, "PNG")
        return [dest]
    if background == "transparent":
        dest = ctx.out(f"{path.stem}_sem_fundo", ".png")
        save_image(out, dest, "PNG")
    else:
        rgb = {"white": (255, 255, 255), "black": (0, 0, 0)}.get(background) or \
            tuple(round(c * 255) for c in hex_to_rgb(color))
        bg = Image.new("RGB", out.size, rgb)
        bg.paste(out, mask=out.getchannel("A"))
        dest = ctx.out(f"{path.stem}_novo_fundo", ".jpg")
        save_image(bg, dest, "JPEG", quality=95)
    return [dest]
