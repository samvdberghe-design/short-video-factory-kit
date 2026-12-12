"""Publish validated timed cues from the production SRT to Remotion's static folder."""
import json
import os
from pathlib import Path
import re
import time
from tempfile import NamedTemporaryFile

from subtitle_core import frame_captions, read_srt


COMPOSITION = re.compile(
    r'<Composition id="([^"]+)"[^>]*\bdurationInFrames=\{(\d+)\}[^>]*\bfps=\{(\d+)\}'
)


def publish(destination, srt, duration, fps):
    cues = read_srt(srt)
    last_end = 0
    for index, cue in enumerate(cues, 1):
        if not cue['text'] or not last_end <= cue['start'] < cue['end'] <= (duration + 0.5) / fps:
            raise ValueError(f'SRT 第 {index} 屏为空、重叠或超出时间线')
        last_end = cue['end']
    captions = frame_captions(cues, fps)
    if any(cue['from'] + cue['duration'] > duration for cue in captions):
        raise ValueError('SRT 超出时间线')

    payload = json.dumps({'fps': fps, 'cues': captions}, ensure_ascii=False).encode('utf-8')
    if destination.exists() and destination.read_bytes() == payload:
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, suffix='.tmp', delete=False) as staging:
        temp = Path(staging.name)
        staging.write(payload)
    try:
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)
    return True


def watch(bridge):
    observed = {}
    while True:
        try:
            compositions = COMPOSITION.findall((bridge.ROOT / 'src/Root.tsx').read_text(encoding='utf-8'))
            names = bridge.mapping().get('production_names', {})
            for project, duration, fps in compositions:
                info = names.get(project)
                source = bridge.PROJECTS.get(project)
                if not info or not source:
                    continue
                static_name = f'subtitles/{project}.json'
                destination = bridge.ROOT / 'public' / static_name
                if not destination.exists():
                    continue
                srt = Path(info.get('subtitle_path') or
                           Path(info['delivery_dir']).parent / '02-配音' / (info['basename'] + '.srt'))
                try:
                    stat = srt.stat()
                except FileNotFoundError:
                    continue
                signature = (srt, stat.st_mtime_ns, stat.st_size, stat.st_ino, duration, fps)
                previous, checks = observed.get(project, (None, 0))
                if previous != signature:
                    observed[project] = (signature, 1)
                elif checks == 1:
                    # Archived and manually authored tracks keep their inline cues.
                    if not source.exists() or static_name not in source.read_text(encoding='utf-8'):
                        observed[project] = (signature, 2)
                        continue
                    try:
                        with bridge.LOCK:
                            publish(destination, srt, int(duration), int(fps))
                    except ValueError as error:
                        print(f'{project} 的 SRT 未同步：{error}', flush=True)
                    except OSError as error:
                        print(f'{project} 的 SRT 同步暂缓：{error}', flush=True)
                        continue
                    observed[project] = (signature, 2)
        except (OSError, ValueError) as error:
            print(f'SRT 同步暂缓：{error}', flush=True)
        time.sleep(0.75)
