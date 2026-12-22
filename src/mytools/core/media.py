"""Video and audio tools (FFmpeg)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from ..registry import Option, ToolError, tool
from ..utils import find_program, subprocess_kwargs

TIME_HELP = "hh:mm:ss ou segundos (vazio = início/fim)"


def _duration(path: Path) -> float:
    ffprobe = find_program("ffprobe")
    if not ffprobe:
        return 0.0
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, **subprocess_kwargs(),
        ).stdout.strip()
        return float(out)
    except (ValueError, subprocess.SubprocessError):
        return 0.0


def _seconds(value: str) -> float | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        parts = [float(p) for p in value.replace(",", ".").split(":")]
    except ValueError:
        raise ToolError(f"Tempo inválido: '{value}' (use hh:mm:ss ou segundos)") from None
    secs = 0.0
    for p in parts:
        secs = secs * 60 + p
    return secs


def run_ffmpeg(ctx, src: Path, args: list[str], dest: Path, duration: float | None = None,
               inputs: list[str] | None = None) -> Path:
    """Run ffmpeg with progress. ``inputs`` replaces the default ``-i src``."""
    ffmpeg = find_program("ffmpeg")
    total = duration if duration is not None else _duration(src)
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", *(inputs or ["-i", str(src)]), *args,
           "-progress", "pipe:1", "-nostats", str(dest)]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", **subprocess_kwargs())
    tail: list[str] = []
    try:
        import threading

        def drain():
            for line in proc.stderr:
                tail.append(line)
                del tail[:-30]

        t = threading.Thread(target=drain, daemon=True)
        t.start()
        for line in proc.stdout:
            if ctx.cancelled:
                proc.kill()
                break
            m = re.match(r"out_time_(?:us|ms)=(\d+)", line)
            if m and total:
                ctx.progress(min(0.99, int(m.group(1)) / 1e6 / total))
        proc.wait()
        t.join(timeout=2)
    finally:
        if proc.poll() is None:
            proc.kill()
    if ctx.cancelled:
        dest.unlink(missing_ok=True)
        ctx.check()
    if proc.returncode != 0:
        dest.unlink(missing_ok=True)
        raise ToolError(f"FFmpeg falhou em {src.name}:\n" + "".join(tail[-8:]).strip())
    return dest


QUALITY = [("high", "Alta"), ("medium", "Média (recomendada)"), ("low", "Baixa (arquivo menor)")]
CRF = {"high": 20, "medium": 25, "low": 31}
HEIGHTS = [("keep", "Manter"), ("2160", "4K (2160p)"), ("1080", "1080p"), ("720", "720p"), ("480", "480p"), ("360", "360p")]


def _scale_args(height: str) -> list[str]:
    return [] if height == "keep" else ["-vf", f"scale=-2:'min({height},ih)'"]


@tool("video-convert", "Converter vídeo", "media",
      "Converte vídeos entre MP4, MKV, WEBM e MOV.",
      "video", icon="clapperboard", requires=("ffmpeg",), options=[
          Option("fmt", "Formato", "choice", "mp4", choices=[
              ("mp4", "MP4 (H.264)"), ("mkv", "MKV (H.264)"), ("webm", "WEBM (VP9)"), ("mov", "MOV (H.264)")]),
          Option("quality", "Qualidade", "choice", "high", choices=QUALITY),
          Option("height", "Resolução máxima", "choice", "keep", choices=HEIGHTS),
      ])
def video_convert(ctx, path, fmt, quality, height):
    if fmt == "webm":
        args = ["-c:v", "libvpx-vp9", "-crf", str(CRF[quality] + 8), "-b:v", "0", "-row-mt", "1",
                "-c:a", "libopus", "-b:a", "128k"]
    else:
        args = ["-c:v", "libx264", "-preset", "medium", "-crf", str(CRF[quality]), "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k"]
        if fmt in ("mp4", "mov"):
            args += ["-movflags", "+faststart"]
    dest = ctx.out(path.stem if path.suffix.lower() != f".{fmt}" else f"{path.stem}_convertido", f".{fmt}")
    return [run_ffmpeg(ctx, path, _scale_args(height) + args, dest)]


@tool("video-compress", "Comprimir vídeo", "media",
      "Reduz o tamanho de vídeos (H.264/MP4), opcionalmente diminuindo a resolução.",
      "video", icon="file-video-camera", requires=("ffmpeg",), options=[
          Option("quality", "Compressão", "choice", "medium", choices=[
              ("high", "Leve (qualidade alta)"), ("medium", "Recomendada"), ("low", "Forte (arquivo bem menor)")]),
          Option("height", "Resolução máxima", "choice", "1080", choices=HEIGHTS),
          Option("remove_audio", "Remover áudio", "bool", False),
      ])
def video_compress(ctx, path, quality, height, remove_audio):
    crf = {"high": 23, "medium": 28, "low": 33}[quality]
    args = _scale_args(height) + ["-c:v", "libx264", "-preset", "slow", "-crf", str(crf), "-pix_fmt", "yuv420p",
                                  "-movflags", "+faststart"]
    args += ["-an"] if remove_audio else ["-c:a", "aac", "-b:a", "96k"]
    dest = ctx.out(f"{path.stem}_comprimido", ".mp4")
    run_ffmpeg(ctx, path, args, dest)
    from ..utils import report_size

    report_size(ctx, path, dest)
    return [dest]


@tool("video-cut", "Cortar vídeo ou áudio", "media",
      "Extrai um trecho do vídeo ou do áudio entre dois tempos.",
      "audio", icon="scissors", requires=("ffmpeg",), options=[
          Option("start", "Início", "str", "00:00:00", help=TIME_HELP),
          Option("end", "Fim", "str", "", help=TIME_HELP),
          Option("precise", "Corte preciso (recodifica, mais lento)", "bool", False),
      ])
def video_cut(ctx, path, start, end, precise):
    s, e = _seconds(start) or 0.0, _seconds(end)
    if e is not None and e <= s:
        raise ToolError("O fim precisa ser depois do início.")
    total = _duration(path)
    args = ["-ss", str(s)] + (["-to", str(e)] if e is not None else [])
    args = (["-map", "0", "-c", "copy", "-avoid_negative_ts", "make_zero"] if not precise else []) + args
    # -ss/-to after -i: accurate positions; with -c copy it snaps to keyframes.
    length = (e if e is not None else total) - s
    dest = ctx.out(f"{path.stem}_trecho", path.suffix.lower())
    return [run_ffmpeg(ctx, path, args, dest, duration=max(length, 0.1))]


@tool("video-to-gif", "Vídeo para GIF", "media",
      "Transforma um trecho do vídeo em GIF animado com paleta otimizada.",
      "video", icon="image-play", requires=("ffmpeg",), options=[
          Option("start", "Início", "str", "0", help=TIME_HELP),
          Option("duration", "Duração (s)", "float", 5.0, min=0.1, max=600),
          Option("fps", "Quadros por segundo", "int", 12, min=1, max=50),
          Option("width", "Largura (px)", "int", 480, min=32, max=3840),
      ])
def video_to_gif(ctx, path, start, duration, fps, width):
    s = _seconds(start) or 0.0
    vf = (f"fps={fps},scale={width}:-1:flags=lanczos,split[a][b];"
          f"[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4")
    args = ["-ss", str(s), "-t", str(duration), "-filter_complex", vf, "-loop", "0"]
    dest = ctx.out(path.stem, ".gif")
    return [run_ffmpeg(ctx, path, args, dest, duration=duration)]


AUDIO_FMTS = {
    "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
    "m4a": ["-c:a", "aac", "-b:a", "192k"],
    "ogg": ["-c:a", "libvorbis", "-q:a", "5"],
    "opus": ["-c:a", "libopus", "-b:a", "128k"],
    "flac": ["-c:a", "flac"],
    "wav": ["-c:a", "pcm_s16le"],
}


@tool("audio-convert", "Extrair / converter áudio", "media",
      "Extrai o áudio de vídeos ou converte entre MP3, M4A, OGG, OPUS, FLAC e WAV.",
      "audio", icon="audio-lines", requires=("ffmpeg",), options=[
          Option("fmt", "Formato", "choice", "mp3", choices=[(k, k.upper()) for k in AUDIO_FMTS]),
      ])
def audio_convert(ctx, path, fmt):
    dest = ctx.out(path.stem if path.suffix.lower() != f".{fmt}" else f"{path.stem}_convertido", f".{fmt}")
    return [run_ffmpeg(ctx, path, ["-vn", *AUDIO_FMTS[fmt]], dest)]


# ------------------------------------------------------------------ more

def _video_info(path: Path) -> tuple[int, int, bool]:
    """(width, height, has_audio)."""
    import json

    ffprobe = find_program("ffprobe")
    if not ffprobe:
        raise ToolError("ffprobe não encontrado (vem junto com o FFmpeg).")
    out = subprocess.run([ffprobe, "-v", "error", "-show_entries", "stream=codec_type,width,height",
                          "-of", "json", str(path)], capture_output=True, text=True, encoding="utf-8",
                         errors="replace", timeout=30, **subprocess_kwargs()).stdout
    streams = json.loads(out or "{}").get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        raise ToolError(f"{path.name} não tem trilha de vídeo.")
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return int(video["width"]), int(video["height"]), has_audio


H264 = ["-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]


@tool("video-merge", "Juntar vídeos", "media",
      "Une vários vídeos em um só, na ordem da lista (tamanhos diferentes são ajustados ao primeiro).",
      "video", mode="combine", min_files=2, icon="combine", requires=("ffmpeg",), order=10)
def video_merge(ctx, paths):
    w, h, _ = _video_info(paths[0])
    w, h = w // 2 * 2, h // 2 * 2
    inputs, chains, labels, total = [], [], [], 0.0
    n_inputs = 0
    for p in paths:
        _, _, has_audio = _video_info(p)
        dur = _duration(p)
        total += dur
        inputs += ["-i", str(p)]
        vi = n_inputs
        n_inputs += 1
        if has_audio:
            ai = f"{vi}:a"
        else:  # silent track so concat has audio for every clip
            inputs += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            ai = f"{n_inputs}:a"
            n_inputs += 1
        k = len(labels)
        chains.append(f"[{vi}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
                      f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p[v{k}]")
        chains.append(f"[{ai}]aresample=48000,aformat=channel_layouts=stereo[a{k}]")
        labels.append(f"[v{k}][a{k}]")
    graph = ";".join(chains) + ";" + "".join(labels) + f"concat=n={len(labels)}:v=1:a=1[v][a]"
    dest = ctx.out(f"{paths[0].stem}_juntado", ".mp4")
    args = ["-filter_complex", graph, "-map", "[v]", "-map", "[a]", *H264, "-c:a", "aac", "-b:a", "160k"]
    return [run_ffmpeg(ctx, paths[0], args, dest, duration=total, inputs=inputs)]


@tool("audio-merge", "Juntar áudios", "media",
      "Une várias músicas ou gravações em um único arquivo, na ordem da lista.",
      "audio", mode="combine", min_files=2, icon="list-music", requires=("ffmpeg",), order=11, options=[
          Option("fmt", "Formato", "choice", "mp3", choices=[(k, k.upper()) for k in AUDIO_FMTS]),
      ])
def audio_merge(ctx, paths, fmt):
    inputs, chains = [], []
    for i, p in enumerate(paths):
        inputs += ["-i", str(p)]
        chains.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo[a{i}]")
    graph = ";".join(chains) + ";" + "".join(f"[a{i}]" for i in range(len(paths))) + \
        f"concat=n={len(paths)}:v=0:a=1[a]"
    total = sum(_duration(p) for p in paths)
    dest = ctx.out(f"{paths[0].stem}_juntado", f".{fmt}")
    args = ["-filter_complex", graph, "-map", "[a]", *AUDIO_FMTS[fmt]]
    return [run_ffmpeg(ctx, paths[0], args, dest, duration=total, inputs=inputs)]


@tool("video-frames", "Extrair quadros do vídeo", "media",
      "Salva imagens do vídeo: alguns quadros por segundo ou todos.",
      "video", icon="aperture", requires=("ffmpeg",), options=[
          Option("fps", "Quadros por segundo (0 = todos)", "float", 1.0, min=0, max=120),
          Option("fmt", "Formato", "choice", "jpg", choices=[("jpg", "JPG"), ("png", "PNG")]),
      ])
def video_frames(ctx, path, fps, fmt):
    folder = ctx.out_folder(f"{path.stem}_quadros")
    args = (["-vf", f"fps={fps}"] if fps else []) + (["-q:v", "2"] if fmt == "jpg" else [])
    run_ffmpeg(ctx, path, args, folder / f"{path.stem}_%05d.{fmt}")
    results = sorted(folder.glob(f"*.{fmt}"))
    ctx.log(f"{path.name}: {len(results)} quadro(s)")
    return results


@tool("video-rotate", "Girar / espelhar vídeo", "media",
      "Gira o vídeo em 90°/180° ou espelha (útil para vídeos gravados de lado).",
      "video", icon="rotate-cw-square", requires=("ffmpeg",), options=[
          Option("action", "Ação", "choice", "cw", choices=[
              ("cw", "Girar 90° horário"), ("ccw", "Girar 90° anti-horário"), ("180", "Girar 180°"),
              ("hflip", "Espelhar horizontal"), ("vflip", "Espelhar vertical")]),
      ])
def video_rotate(ctx, path, action):
    vf = {"cw": "transpose=1", "ccw": "transpose=2", "180": "transpose=1,transpose=1",
          "hflip": "hflip", "vflip": "vflip"}[action]
    dest = ctx.out(f"{path.stem}_girado", ".mp4")
    return [run_ffmpeg(ctx, path, ["-vf", vf, *H264, "-c:a", "aac", "-b:a", "160k"], dest)]


def _atempo(factor: float) -> str:
    """atempo only accepts 0.5–2.0, so chain it for other speeds."""
    parts = []
    while factor > 2.0:
        parts.append("atempo=2.0")
        factor /= 2.0
    while factor < 0.5:
        parts.append("atempo=0.5")
        factor /= 0.5
    parts.append(f"atempo={factor:.4f}")
    return ",".join(parts)


@tool("video-speed", "Mudar velocidade do vídeo", "media",
      "Acelera ou deixa em câmera lenta (0,25× a 4×), ajustando o áudio junto.",
      "video", icon="gauge", requires=("ffmpeg",), options=[
          Option("speed", "Velocidade", "choice", "2", choices=[
              ("0.25", "0,25× (bem lento)"), ("0.5", "0,5× (câmera lenta)"), ("0.75", "0,75×"),
              ("1.25", "1,25×"), ("1.5", "1,5×"), ("2", "2× (dobro)"), ("3", "3×"), ("4", "4×")]),
          Option("keep_audio", "Manter o áudio", "bool", True),
      ])
def video_speed(ctx, path, speed, keep_audio):
    f = float(speed)
    _, _, has_audio = _video_info(path)
    args = ["-filter:v", f"setpts=PTS/{f}"]
    if keep_audio and has_audio:
        args += ["-filter:a", _atempo(f), "-c:a", "aac", "-b:a", "160k"]
    else:
        args += ["-an"]
    dest = ctx.out(f"{path.stem}_{speed}x", ".mp4")
    return [run_ffmpeg(ctx, path, args + H264, dest, duration=_duration(path) / f)]


@tool("video-mute", "Remover áudio do vídeo", "media",
      "Tira o som do vídeo sem recodificar a imagem (rápido, sem perda).",
      "video", icon="volume-x", requires=("ffmpeg",))
def video_mute(ctx, path):
    dest = ctx.out(f"{path.stem}_mudo", path.suffix.lower())
    return [run_ffmpeg(ctx, path, ["-map", "0:v", "-c", "copy", "-an"], dest)]


@tool("images-to-video", "Imagens para vídeo", "media",
      "Cria um vídeo (slideshow) com as imagens na ordem da lista.",
      "image", mode="combine", min_files=1, icon="monitor-play", requires=("ffmpeg",), options=[
          Option("seconds", "Segundos por imagem", "float", 3.0, min=0.1, max=600),
          Option("size", "Resolução", "choice", "1080", choices=[
              ("1080", "1920×1080 (horizontal)"), ("720", "1280×720 (horizontal)"),
              ("vertical", "1080×1920 (vertical, stories)"), ("square", "1080×1080 (quadrado)")]),
          Option("color", "Cor das bordas", "color", "#000000"),
      ])
def images_to_video(ctx, paths, seconds, size, color):
    import shutil
    import tempfile

    from PIL import Image

    from .image import open_image
    from ..utils import hex_to_rgb

    W, H = {"1080": (1920, 1080), "720": (1280, 720), "vertical": (1080, 1920), "square": (1080, 1080)}[size]
    bg = tuple(round(c * 255) for c in hex_to_rgb(color, (0, 0, 0)))
    work = Path(tempfile.mkdtemp(prefix="mytools-slides-"))
    try:
        for i, p in enumerate(paths):
            ctx.progress(i / len(paths) * 0.3, p.name)
            im = open_image(p).convert("RGBA")
            s = min(W / im.width, H / im.height)
            im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
            frame = Image.new("RGB", (W, H), bg)
            frame.paste(im, ((W - im.width) // 2, (H - im.height) // 2), im)
            frame.save(work / f"img_{i:05d}.png")
        dest = ctx.out(f"{paths[0].stem}_slideshow", ".mp4")
        inputs = ["-framerate", f"1/{seconds}", "-i", str(work / "img_%05d.png")]
        args = ["-r", "30", *H264]
        sub = ctx.child(ctx.out_dir, 0.3, 1.0)
        return [run_ffmpeg(sub, paths[0], args, dest, duration=seconds * len(paths), inputs=inputs)]
    finally:
        shutil.rmtree(work, ignore_errors=True)
