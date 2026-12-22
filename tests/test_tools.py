import shutil
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from mytools.registry import TOOLS, ToolError, load_all, run_tool
from mytools.utils import find_program, parse_pages

load_all()


def run(tool_id, inputs, out, **opts):
    return run_tool(TOOLS[tool_id], inputs, out, opts)


@pytest.fixture
def pdf(tmp_path) -> Path:
    doc = pymupdf.open()
    for i in range(6):
        page = doc.new_page()
        page.insert_text((72, 72), f"Página {i + 1}", fontsize=24)
        if i == 0:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 800, 600), False)
            pix.set_rect(pix.irect, (200, 30, 30))
            page.insert_image(pymupdf.Rect(72, 100, 500, 400), pixmap=pix)
            # a simple table for pdf-to-excel
            y = 450
            for row in (["Item", "Valor"], ["A", "10"], ["B", "20"]):
                page.draw_line((72, y), (372, y))
                page.insert_text((80, y + 15), row[0])
                page.insert_text((230, y + 15), row[1])
                y += 22
            page.draw_line((72, y), (372, y))
            for x in (72, 222, 372):
                page.draw_line((x, 450), (x, y))
    path = tmp_path / "doc.pdf"
    doc.save(path)
    return path


@pytest.fixture
def img(tmp_path) -> Path:
    im = Image.new("RGB", (400, 300), "white")
    im.paste((30, 120, 220), (100, 80, 300, 220))
    path = tmp_path / "foto.jpg"
    exif = Image.Exif()
    exif[0x010F] = "CameraMaker"  # Make
    im.save(path, quality=95, exif=exif)
    return path


def pages(path):
    with pymupdf.open(path) as d:
        return d.page_count


def test_parse_pages():
    assert parse_pages("1-3, 5, 8-", 10) == [0, 1, 2, 4, 7, 8, 9]
    assert parse_pages("3-1", 5) == [2, 1, 0]
    assert parse_pages("", 3) == [0, 1, 2]
    assert parse_pages("fim", 4) == [3]
    with pytest.raises(ToolError):
        parse_pages("9", 3)


def test_merge_split(pdf, tmp_path):
    other = tmp_path / "b.pdf"
    shutil.copy(pdf, other)
    [merged] = run("pdf-merge", [pdf, other], tmp_path)
    assert pages(merged) == 12
    parts = run("pdf-split", [pdf], tmp_path, mode="ranges", ranges="1-2, 3-")
    assert [pages(p) for p in parts] == [2, 4]
    assert len(run("pdf-split", [pdf], tmp_path, mode="every", every=4)) == 2
    assert len(run("pdf-split", [pdf], tmp_path)) == 6


def test_extract_delete_rotate_crop(pdf, tmp_path):
    [ex] = run("pdf-extract", [pdf], tmp_path, pages="3,1")
    with pymupdf.open(ex) as d:
        assert d.page_count == 2 and "Página 3" in d[0].get_text()
    [de] = run("pdf-delete", [pdf], tmp_path, pages="1-2")
    assert pages(de) == 4
    [ro] = run("pdf-rotate", [pdf], tmp_path, angle="90", pages="2")
    with pymupdf.open(ro) as d:
        assert d[1].rotation == 90 and d[0].rotation == 0
    [cr] = run("pdf-crop", [ro], tmp_path)
    with pymupdf.open(cr) as d:
        assert d[1].rect.width == pytest.approx(842 - 2 * 10 * 72 / 25.4, abs=1)


def test_compress(pdf, tmp_path):
    [out] = run("pdf-compress", [pdf], tmp_path, level="high")
    assert out.stat().st_size <= pdf.stat().st_size


def test_protect_unlock(pdf, tmp_path):
    [locked] = run("pdf-protect", [pdf], tmp_path, password="s3nha")
    with pymupdf.open(locked) as d:
        assert d.needs_pass
    with pytest.raises(ToolError):
        run("pdf-merge", [locked, pdf], tmp_path)
    with pytest.raises(ToolError):
        run("pdf-unlock", [locked], tmp_path, password="errada")
    [open_] = run("pdf-unlock", [locked], tmp_path, password="s3nha")
    with pymupdf.open(open_) as d:
        assert not d.is_encrypted


def test_watermark_numbers(pdf, tmp_path):
    [wm] = run("pdf-watermark", [pdf], tmp_path, text="RASCUNHO", tile=True)
    with pymupdf.open(wm) as d:
        assert "RASCUNHO" in d[0].get_text()
    [nu] = run("pdf-page-numbers", [pdf], tmp_path, fmt="{n} / {total}")
    with pymupdf.open(nu) as d:
        assert "6 / 6" in d[5].get_text()


def test_pdf_images_text(pdf, tmp_path):
    imgs = run("pdf-to-image", [pdf], tmp_path, fmt="jpg", dpi=50, pages="1-2")
    assert len(imgs) == 2 and all(p.suffix == ".jpg" for p in imgs)
    [back] = run("image-to-pdf", imgs, tmp_path, page_size="a4", margin=10)
    assert pages(back) == 2
    assert run("pdf-extract-images", [pdf], tmp_path)
    [txt] = run("pdf-extract-text", [pdf], tmp_path)
    assert "Página 4" in txt.read_text(encoding="utf-8")
    [rep] = run("pdf-repair", [pdf], tmp_path)
    assert pages(rep) == 6


def test_pdf_to_office(pdf, tmp_path):
    [xlsx] = run("pdf-to-excel", [pdf], tmp_path)
    from openpyxl import load_workbook

    values = [c for row in load_workbook(xlsx).active.iter_rows(values_only=True) for c in row]
    assert "Item" in values and 20 in values
    [docx] = run("pdf-to-word", [pdf], tmp_path, pages="1-2")
    assert docx.stat().st_size > 1000


def test_image_tools(img, tmp_path):
    [r] = run("image-resize", [img], tmp_path, mode="width", width=200)
    assert Image.open(r).size == (200, 150)
    [c] = run("image-crop", [img], tmp_path, mode="area", left=10, top=20, width=100, height=50)
    assert Image.open(c).size == (100, 50)
    [a] = run("image-crop", [img], tmp_path, mode="aspect", aspect="1:1")
    assert Image.open(a).size == (300, 300)
    [t] = run("image-crop", [img], tmp_path, mode="trim", tolerance=40)
    assert Image.open(t).size == (200, 140)
    for fmt in ("png", "webp", "ico", "gif", "tiff"):
        [cv] = run("image-convert", [img], tmp_path, fmt=fmt)
        Image.open(cv).load()
    [cp] = run("image-compress", [img], tmp_path, quality=40, fmt="webp")
    assert cp.stat().st_size < img.stat().st_size
    [ro] = run("image-rotate", [img], tmp_path, action="cw")
    assert Image.open(ro).size == (300, 400)
    [st] = run("image-strip-metadata", [img], tmp_path)
    assert Image.open(img).getexif().get(0x010F) == "CameraMaker"
    assert not Image.open(st).getexif()


def test_invalid_inputs(img, tmp_path):
    with pytest.raises(ToolError):
        run("pdf-merge", [img, img], tmp_path)
    with pytest.raises(ToolError):
        run("image-resize", [img], tmp_path, bogus=1)


@pytest.mark.skipif(not find_program("ffmpeg"), reason="ffmpeg not installed")
def test_media(tmp_path):
    import subprocess

    video = tmp_path / "v.mp4"
    subprocess.run([find_program("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15",
                    "-f", "lavfi", "-i", "sine=frequency=440", "-t", "3", "-pix_fmt", "yuv420p", "-shortest",
                    str(video)], check=True)
    [gif] = run("video-to-gif", [video], tmp_path, duration=1.0, width=160)
    assert Image.open(gif).n_frames > 5
    [mp3] = run("audio-convert", [video], tmp_path, fmt="mp3")
    assert mp3.stat().st_size > 1000
    [cut] = run("video-cut", [video], tmp_path, start="1", end="2", precise=True)
    assert cut.exists()
    [webm] = run("video-convert", [video], tmp_path, fmt="webm", quality="low")
    assert webm.stat().st_size > 1000
