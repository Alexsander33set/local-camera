"""Plan and encode an MP4 export from privately staged SD recordings."""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import time
from fractions import Fraction

MAX_EXPORT_MS = 10 * 60_000
MAX_EXPORT_FILES = 24
MAX_EXPORT_SOURCE_BYTES = 256 * 1024 * 1024
MAX_JOIN_GAP_MS = 250


class ExportError(ValueError):
    """A range selection or its source cannot be exported."""


def export_tools():
    if os.name == 'nt':
        tools = [Path(__file__).resolve().parent/'media-tools'/name for name in ('ffmpeg.exe', 'ffprobe.exe')]
        return tuple(map(str, tools)) if all(p.is_file() for p in tools) else None
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if ffmpeg and ffprobe:
        return ffmpeg, ffprobe
    private = Path(__file__).resolve().parent / 'media-tools'
    tools = (private/'ffmpeg', private/'ffprobe')
    if all(tool.is_file() and os.access(tool, os.X_OK) for tool in tools):
        return tuple(map(str, tools))
    return None


def validate_range(start, end):
    if (type(start) is not int or type(end) is not int
            or not 0 <= start < end <= 253402300799999):
        raise ExportError('Escolha um horário final posterior ao inicial.')
    if end - start > MAX_EXPORT_MS:
        raise ExportError('Escolha um trecho de até 10 minutos.')


def plan_range(entries, start, end):
    validate_range(start, end)
    plan = []
    cursor = start
    # Keep the already selected file on overlaps. Trim the start of the next
    # file where it overlaps, so no time in the interval is duplicated.
    for entry in sorted(entries, key=lambda item: (item['start_ms'], -item['end_ms'])):
        if entry['end_ms'] <= cursor:
            continue
        part_start = max(cursor, entry['start_ms'])
        if part_start >= end:
            break
        gap = part_start - cursor
        if gap > MAX_JOIN_GAP_MS or (gap and not plan):
            break
        part_end = min(entry['end_ms'], end)
        plan.append((entry, part_start - entry['start_ms'], part_end - part_start, gap))
        if len(plan) > MAX_EXPORT_FILES:
            raise ExportError('O trecho ultrapassa o limite de 24 arquivos.')
        cursor = part_end
        if cursor == end:
            return plan
    raise ExportError('Há um período sem gravação no intervalo escolhido. Ajuste o início ou o fim.')


def run_tool(args, cancelled, timeout, *, capture=False):
    deadline = time.monotonic() + timeout
    with subprocess.Popen(args, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as process:
        try:
            while not cancelled() and time.monotonic() < deadline:
                try:
                    output, _ = process.communicate(timeout=.25)
                    if process.returncode:
                        raise ExportError('O FFmpeg não conseguiu ler ou montar os arquivos deste trecho.')
                    return output
                except subprocess.TimeoutExpired:
                    continue
            raise ExportError('A montagem do trecho excedeu o tempo limite.')
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()


def probe(ffprobe, path, cancelled):
    result = run_tool([ffprobe, '-v', 'error', '-protocol_whitelist', 'file',
                       '-show_entries', 'stream=codec_type,width,height,avg_frame_rate,duration:format=duration',
                       '-of', 'json', str(path)], cancelled, 8, capture=True)
    try:
        data = json.loads(result)
        streams = data['streams']
        video = next(stream for stream in streams if stream['codec_type'] == 'video')
        duration = float(video.get('duration') or data['format']['duration'])
        width, height = video['width'], video['height']
        try:
            fps = min(30, max(1, round(float(Fraction(video['avg_frame_rate'])))))
        except (KeyError, ZeroDivisionError, ValueError, OverflowError):
            fps = 25
        if not math.isfinite(duration) or duration <= 0 or not 0 < width <= 8192 or not 0 < height <= 8192:
            raise ValueError
        return width, height, fps, duration, any(stream['codec_type'] == 'audio' for stream in streams)
    except (KeyError, TypeError, StopIteration, ValueError) as error:
        raise ExportError('Um dos arquivos não tem vídeo ou duração válidos.') from error


def encode_range(tools, sources, target, length_ms, limit, cancelled):
    ffmpeg, ffprobe = tools
    metadata = [probe(ffprobe, path, cancelled) for path, *_ in sources]
    width, height, fps, _, _ = metadata[0]
    ratio = min(1, 1920 / width, 1080 / height)
    width, height = max(2, int(width * ratio) // 2 * 2), max(2, int(height * ratio) // 2 * 2)
    audio = any(item[4] for item in metadata)
    args = [ffmpeg, '-y', '-nostdin', '-v', 'error', '-filter_complex_threads', '2']
    graph, streams = [], []
    for index, ((path, offset, duration, gap), meta) in enumerate(zip(sources, metadata)):
        keep, padding = duration / 1000, gap / 1000
        length = keep + padding
        if offset / 1000 >= meta[3] or offset / 1000 + keep > meta[3] + .25:
            raise ExportError('Um arquivo termina antes do horário indicado pelo cartão. Ajuste o intervalo.')
        args += ['-protocol_whitelist', 'file', '-threads', '1', '-ss', f'{offset / 1000:.3f}', '-i', str(path)]
        graph.append(
            f'[{index}:v:0]trim=duration={keep:.3f},setpts=PTS-STARTPTS,'
            f'scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,'
            f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},'
            f'tpad=start_mode=clone:start_duration={padding:.3f}:stop_mode=clone:stop_duration=0.3,'
            f'trim=duration={length:.3f},setpts=PTS-STARTPTS[v{index}]'
        )
        streams.append(f'[v{index}]')
        if audio:
            source = (f'[{index}:a:0]atrim=duration={keep:.3f},asetpts=PTS-STARTPTS,'
                      f'aformat=sample_rates=48000:channel_layouts=stereo,adelay={gap}:all=1,apad,'
                      if meta[4] else 'anullsrc=r=48000:cl=stereo,')
            graph.append(source + f'atrim=duration={length:.3f},asetpts=PTS-STARTPTS[a{index}]')
            streams.append(f'[a{index}]')
    graph.append(''.join(streams) + f'concat=n={len(sources)}:v=1:a={int(audio)}[outv]' + ('[outa]' if audio else ''))
    args += ['-filter_complex', ';'.join(graph), '-map', '[outv]', '-c:v', 'libx264', '-threads', '2',
             '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p']
    if audio:
        args += ['-map', '[outa]', '-c:a', 'aac', '-b:a', '96k']
    requested = length_ms / 1000
    args += ['-t', f'{requested:.3f}', '-fs', str(limit), '-movflags', '+faststart', '-f', 'mp4', str(target)]
    run_tool(args, cancelled, 180)
    _, _, _, actual, _ = probe(ffprobe, target, cancelled)
    if abs(actual - requested) > 1 / fps + .05 or target.stat().st_size > limit:
        raise ExportError('O MP4 completo excedeu o limite de exportação.')
