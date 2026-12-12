"""Choose and prepare one repeatable background music bed per film."""

import json
import math
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile

from pipeline_core import ROOT, sha


MUSIC_LIBRARY = Path(os.environ.get('MUSIC_LIBRARY_DIR', str(ROOT.parent.parent / '000001-素材' / 'music')))
SHARED_RESOURCES = ROOT / '共用资源'


def choose_music(batch, plan, library=None):
    library = MUSIC_LIBRARY if library is None else library
    sequence = int(plan['sequence'])
    overrides = batch.data.get('music_map') or {}
    pick = (overrides.get(plan['basename']) or overrides.get(str(sequence))
            or overrides.get(f'{sequence:03d}') or overrides.get(f'{sequence:02d}'))
    if pick:
        for directory in (library, SHARED_RESOURCES / '配乐'):
            path = directory / pick
            if path.is_file():
                return path.resolve()
        raise FileNotFoundError(f'找不到指定配乐：{pick}')

    recorded = plan.get('music_source')
    if recorded and Path(recorded).is_file():
        return Path(recorded)

    tracks = sorted(path for path in library.glob('WQbgm-*.mp3') if path.is_file()) if library.is_dir() else []
    if not tracks and (SHARED_RESOURCES / '配乐').is_dir():
        tracks = sorted(
            path for path in (SHARED_RESOURCES / '配乐').iterdir()
            if path.is_file() and path.suffix.lower() in ('.mp3', '.wav', '.m4a', '.flac')
        )
    if not tracks:
        original = SHARED_RESOURCES / '原创配乐.wav'
        if original.is_file():
            return original
        raise FileNotFoundError(f'没有找到配乐素材，请将 .mp3/.wav 放入：{SHARED_RESOURCES / "配乐"}')

    cycle, index = divmod(sequence - 1, len(tracks))
    random.Random(f'{batch.out.name}/{cycle}').shuffle(tracks)
    return tracks[index]


def loudness(path, duration=None, loop=False):
    command = ['ffmpeg', '-nostdin', '-hide_banner', '-nostats']
    if loop:
        command += ['-stream_loop', '-1']
    if duration is not None:
        command += ['-t', f'{duration:.6f}']
    command += ['-i', str(path), '-vn', '-af',
                'aformat=channel_layouts=stereo,loudnorm=print_format=json', '-f', 'null', '-']
    result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
    match = re.search(r'\{\s*"input_i"\s*:.*?\}', result.stderr, re.DOTALL)
    if result.returncode or match is None:
        raise RuntimeError(f'配乐响度测量失败：{path}\n{result.stderr[-1200:]}')
    metrics = json.loads(match[0])
    return float(metrics['input_i']), float(metrics['input_tp'])


def prepare_music_bed(batch, plan):
    output = batch.audio_dir / f'{plan["basename"]}.music.wav'
    source = choose_music(batch, plan)
    source_hash = sha(source)
    settings = batch.rules['music']
    voice = Path(plan['master'])
    mix = {'voice_sha256': sha(voice), 'frames': plan['total_frames'],
           'fps': batch.rules['fps'], 'settings': settings}
    if output.is_file() and plan.get('music_source_sha256') == source_hash:
        if plan.get('music_mix', mix) == mix and plan.get('music_sha256') == sha(output):
            return output

    seconds = plan['total_frames'] / batch.rules['fps']
    voice_lufs, _ = loudness(voice)
    music_lufs, music_peak = loudness(source, seconds, loop=True)
    reference = voice_lufs if math.isfinite(voice_lufs) else -18.0
    target = min(settings['max_lufs'], reference - settings['below_voice_lu'])
    requested_gain = target - music_lufs if math.isfinite(music_lufs) else 0.0
    gain = min(requested_gain, settings['max_peak_dbtp'] - music_peak, 6.0)
    fade_out = min(0.30, seconds / 2)
    filters = (f'volume={gain:.3f}dB,afade=t=in:d={min(0.08, seconds / 2):.6f},'
               f'afade=t=out:st={seconds - fade_out:.6f}:d={fade_out:.6f}')
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix='.wav', delete=False) as handle:
        temporary = Path(handle.name)
    try:
        command = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
                   '-stream_loop', '-1', '-i', str(source), '-t', f'{seconds:.6f}', '-vn',
                   '-af', filters, '-ac', '2', '-ar', '48000', '-c:a', 'pcm_s16le', str(temporary)]
        subprocess.run(command, check=True, capture_output=True, timeout=30)
        output_hash = sha(temporary)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)

    plan.update(music_master=str(output), music_sha256=output_hash,
                music_source=str(source), music_source_sha256=source_hash,
                music_gain_db=round(gain, 2), music_target_lufs=target, music_mix=mix)
    return output
