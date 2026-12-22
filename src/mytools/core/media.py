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


def run_ffmpeg(ctx, src: Path, args: list[str], dest: Path, duration: float | None = None) -> Path:
    ffmpeg = find_program("ffmpeg")
    total = duration if duration is not None else _duration(src)
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(src), *args,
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
