import subprocess
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from mytools.registry import TOOLS, ToolError, load_all, run_tool
from mytools.utils import find_program

load_all()


def run(tool_id, inputs, out, **opts):
    return run_tool(TOOLS[tool_id], inputs, out, opts)


def make_img(path: Path, size=(400, 300), color=(30, 120, 220)) -> Path:
    im = Image.new("RGB", size, "white")
    im.paste(color, (size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1] * 3 // 4))
    im.save(path)
    return path


def make_pdf(path: Path, n=4, blank_at=()) -> Path:
    doc = pymupdf.open()
    for i in range(n):
        page = doc.new_page()
        if i not in blank_at:
            page.insert_text((72, 100), f"Page {i + 1}", fontsize=40)
    doc.save(path)
    return path


@pytest.fixture
def imgs(tmp_path):
    return [make_img(tmp_path / "a.png", (400, 300)), make_img(tmp_path / "b.jpg", (200, 300), (220, 40, 40)),
            make_img(tmp_path / "c.webp", (300, 300), (40, 200, 40))]


def test_image_merge(imgs, tmp_path):
    [h] = run("image-merge", imgs, tmp_path, layout="horizontal", spacing=10)
    im = Image.open(h)
    assert im.height == 300 and im.width == 400 + 200 + 300 + 20
    [v] = run("image-merge", imgs, tmp_path, layout="vertical", match=False, fmt="jpg")
    assert Image.open(v).size == (400, 900)
    [g] = run("image-merge", imgs + imgs[:1], tmp_path, layout="grid", columns=2, margin=5, background="transparent")
    g = Image.open(g)
    assert g.mode == "RGBA" and g.size[0] > g.size[1] * 0.9


def test_split_pad_border(imgs, tmp_path):
    parts = run("image-split", [imgs[0]], tmp_path, rows=2, cols=3)
    assert len(parts) == 6 and Image.open(parts[0]).size == (133, 150)
    [sq] = run("image-pad", [imgs[0]], tmp_path, aspect="1:1", background="blur")
    assert Image.open(sq).size == (400, 400)
    [st] = run("image-pad", [imgs[0]], tmp_path, aspect="9:16", background="color", margin=10)
    w, h = Image.open(st).size
    assert abs(w / h - 9 / 16) < 0.01
    [b] = run("image-border", [imgs[1]], tmp_path, border=10, radius=30)
    b = Image.open(b)
    assert b.size == (220, 320) and b.format == "PNG" and b.getpixel((0, 0))[3] == 0


def test_filters_watermark(imgs, tmp_path):
    for effect in ("grayscale", "sepia", "invert", "blur", "pixelate", "posterize", "emboss"):
        [out] = run("image-filters", [imgs[0]], tmp_path, effect=effect, brightness=10, contrast=-10)
        assert Image.open(out).size == (400, 300)
    [gray] = run("image-filters", [imgs[0]], tmp_path, effect="grayscale")
    r, g, b = Image.open(gray).convert("RGB").getpixel((200, 150))
    assert r == g == b
    for pos in ("center", "bottom-right", "tile"):
        [wm] = run("image-watermark", [imgs[0]], tmp_path, text="Olá ©", position=pos, angle=30)
        assert Image.open(wm).size == (400, 300)


def test_gif_roundtrip_and_icons(imgs, tmp_path):
    [gif] = run("image-to-gif", imgs, tmp_path, duration=200)
    assert Image.open(gif).n_frames == 3
    [webp] = run("image-to-gif", imgs, tmp_path, fmt="webp")
    assert Image.open(webp).n_frames == 3
    frames = run("gif-frames", [gif], tmp_path)
    assert len(frames) == 3
    with pytest.raises(ToolError):
        run("gif-frames", [imgs[0]], tmp_path)
    icons = run("image-favicon", [imgs[0]], tmp_path)
    names = {p.name for p in icons}
    assert "favicon.ico" in names and Image.open(icons[-1]).size == (1024, 1024)


def test_heic(tmp_path):
    pytest.importorskip("pillow_heif")
    src = tmp_path / "foto.heic"
    Image.new("RGB", (64, 48), (10, 200, 10)).save(src)
    [jpg] = run("heic-to-jpg", [src], tmp_path)
    assert Image.open(jpg).size == (64, 48)


def test_pdf_more(tmp_path, imgs):
    pdf = make_pdf(tmp_path / "d.pdf", 6, blank_at=(2, 4))
    [mixed] = run("pdf-merge", [pdf, imgs[0], imgs[1]], tmp_path)
    assert pymupdf.open(mixed).page_count == 8
    [nup] = run("pdf-nup", [pdf], tmp_path, per_sheet="4", frame=True)
    assert pymupdf.open(nup).page_count == 2
    [two] = run("pdf-nup", [pdf], tmp_path, per_sheet="2")
    page = pymupdf.open(two)[0]
    assert page.rect.width > page.rect.height  # portrait pages -> landscape sheet
    [meta] = run("pdf-metadata", [pdf], tmp_path, title="Relatório", author="Eu")
    assert pymupdf.open(meta).metadata["title"] == "Relatório"
    [clean] = run("pdf-metadata", [meta], tmp_path, clear=True)
    assert not pymupdf.open(clean).metadata.get("title")
    [nb] = run("pdf-remove-blank", [pdf], tmp_path)
    assert pymupdf.open(nb).page_count == 4
    backs = make_pdf(tmp_path / "backs.pdf", 3)
    fronts = make_pdf(tmp_path / "fronts.pdf", 3)
    [inter] = run("pdf-interleave", [fronts, backs], tmp_path)
    doc = pymupdf.open(inter)
    assert doc.page_count == 6 and "Page 3" in doc[1].get_text()  # reversed backs


def test_convert_more(tmp_path):
    svg = tmp_path / "logo.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50">'
                   '<rect width="100" height="50" fill="red"/></svg>', encoding="utf-8")
    [png] = run("svg-convert", [svg], tmp_path, width=400)
    assert Image.open(png).size == (400, 200)
    [spdf] = run("svg-convert", [svg], tmp_path, fmt="pdf")
    assert pymupdf.open(spdf).page_count == 1
    html = tmp_path / "page.html"
    html.write_text("<h1>Título</h1>" + "<p>Parágrafo de teste.</p>" * 200, encoding="utf-8")
    [hpdf] = run("html-to-pdf", [html], tmp_path)
    d = pymupdf.open(hpdf)
    assert d.page_count >= 2 and "Título" in d[0].get_text()
    txt = tmp_path / "notas.txt"
    txt.write_text("linha 1\nlinha <2>\n", encoding="utf-8")
    [tpdf] = run("html-to-pdf", [txt], tmp_path)
    assert "linha <2>" in pymupdf.open(tpdf)[0].get_text()
    pdf = make_pdf(tmp_path / "slides.pdf", 3)
    [pptx] = run("pdf-to-pptx", [pdf], tmp_path, dpi=72)
    from pptx import Presentation

    assert len(Presentation(pptx).slides) == 3


@pytest.mark.skipif(not find_program("ffmpeg"), reason="ffmpeg not installed")
def test_media_more(tmp_path, imgs):
    ff = find_program("ffmpeg")
    a = tmp_path / "a.mp4"
    b = tmp_path / "b.mp4"
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15", "-f", "lavfi",
                    "-i", "sine=frequency=440", "-t", "2", "-pix_fmt", "yuv420p", "-shortest", str(a)], check=True)
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x160:rate=25", "-t", "1",
                    "-pix_fmt", "yuv420p", str(b)], check=True)  # different size, no audio
    [merged] = run("video-merge", [a, b], tmp_path)
    from mytools.core.media import _duration, _video_info

    assert _video_info(merged)[:2] == (320, 240) and 2.8 < _duration(merged) < 3.3
    [audio] = run("audio-merge", [a, a], tmp_path, fmt="wav")
    assert 3.8 < _duration(audio) < 4.3
    frames = run("video-frames", [a], tmp_path, fps=2)
    assert 3 <= len(frames) <= 5
    [rot] = run("video-rotate", [a], tmp_path, action="cw")
    assert _video_info(rot)[:2] == (240, 320)
    [fast] = run("video-speed", [a], tmp_path, speed="2")
    assert 0.8 < _duration(fast) < 1.3
    [mute] = run("video-mute", [a], tmp_path)
    assert not _video_info(mute)[2]
    [show] = run("images-to-video", imgs, tmp_path, seconds=1.0, size="720")
    assert _video_info(show)[:2] == (1280, 720) and 2.5 < _duration(show) < 3.5


def test_preview_prepare_scales_pixels(tmp_path):
    import threading

    from mytools.gui.preview import MAX_SIDE, _prepare

    big = make_img(tmp_path / "big.png", (MAX_SIDE * 2, MAX_SIDE))
    small = make_img(tmp_path / "small.png", (100, 100))
    t = TOOLS["image-crop"]
    opts = {o.name: o.default for o in t.options} | {"left": 400, "width": 1000, "height": 600}
    inputs, scaled, notes, factor = _prepare(t, [big, small], opts, tmp_path / "w", threading.Event())
    assert factor == 0.5 and notes
    assert Image.open(inputs[0]).size == (MAX_SIDE, MAX_SIDE // 2)
    assert Image.open(inputs[1]).size == (50, 50)  # same factor for every image
    assert (scaled["left"], scaled["width"], scaled["height"]) == (200, 500, 300)
    pdf = make_pdf(tmp_path / "long.pdf", 40)
    inputs, _, notes, factor = _prepare(TOOLS["pdf-rotate"], [pdf], {}, tmp_path / "w2", threading.Event())
    assert pymupdf.open(inputs[0]).page_count == 30 and factor == 1
