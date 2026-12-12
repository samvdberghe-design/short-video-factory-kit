"""Incrementally publish first-frame-checked groups without touching human judgments."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from functools import lru_cache
import hashlib
import json
from itertools import combinations
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps


SCAN = Path(__file__).resolve().parent
DATA = SCAN.parent
LIBRARY = Path(os.environ.get('MEDIA_LIBRARY_DIR', str(DATA.parent / 'media-library')))
VIDEO_SUFFIXES = {'.mp4', '.mov', '.m4v', '.webm'}
UUID = re.compile(r'-0-[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$')
TAKE = re.compile(r'-(?:(?:video|clip|take|t)-?\d{1,3}|\d{2})$')
SCENE_VARIANT = re.compile(
    r'-(?:\d{3,4}px|glow|snow|milk|wine|pink|props|faithful|sameframe\d*|'
    r'wide|close|mid|novig|remake|r\d+|gush)$'
)
GENERIC_SCENE_NAMES = {'copy', 'video', 'clip', 'pool', 'scene'}
GENERIC_PREFIX_TOKENS = GENERIC_SCENE_NAMES | {
    'media', 'generation', 'remake', 'indoor', 'outdoor', 'room', 'courtyard',
    'villa', 'terrace', 'onsen', 'night', 'day', 'dusk', 'rose', 'snow', 'cave',
    'style', 'wide', 'close', 'mid', 'real', 'scientific', 'final', 'take', 'open',
    'move', 'camera', 'test', 'new', 'panorama', 'poolside', 'indoorpool', 'outdoorpool',
}
SHOT_OR_VERSION_TOKEN = re.compile(r'(?:shot|seg|director|playful|surprise|take|video|clip|s|t|v|r)\d+[a-z]?')
SCENE_SERIES = re.compile(
    r'(?P<scene>.+?)-(?:shot|seg|director|playful|surprise|s)\d+(?:r\d+|[a-z])?(?:-|$)'
)
VERSIONED_SCENE = re.compile(
    r'(?!(?:shot|seg)\d+-)(?P<scene>[a-z][a-z0-9]*(?:-[a-z][a-z0-9]*)+?)'
    r'(?:-(?:real|scientific))?-v\d+[a-z]?(?:-|$)'
)
VERIFIED_SCENE_SERIES = {
    'copy-bamboo': re.compile(r'shot\d+(?:-dalian\d*)?(?:-vide(?:o)?(?:-v\d+)?)?'),
    'pooltub30': re.compile(r'(?:sunglasses|pullback|poolfirst|poolonly)'),
    'snowmountain': re.compile(r'(?:director\d+|playful\d+[a-z]?|surprise\d+|video-v\d+[a-z]?)(?:-.+)?'),
    'v28room': re.compile(r'nolimb|open2?|roam(?:1p)?'),
}
DCT = np.cos(np.pi * (2 * np.arange(32) + 1)[None, :] * np.arange(8)[:, None] / 64)


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def replace(temporary, path):
    for _ in range(20):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            time.sleep(0.05)
    temporary.replace(path)


def json_write(path, value):
    temporary = path.with_name(path.name + '.intake-tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    replace(temporary, path)


def filename_key(path):
    name = UUID.sub('', re.sub(r'\s*\(\d+\)$', '', path.stem.casefold()))
    name = name.removeprefix('media-generation-')
    name = re.sub(r'-\d{3,4}x\d{3,4}$', '', name)
    if len(re.findall('[a-z]', name)) >= 3:
        name = TAKE.sub('', name)
    return name


def verified_scene_key(filename):
    if filename in VERIFIED_SCENE_SERIES:
        return filename
    for scene, variants in VERIFIED_SCENE_SERIES.items():
        prefix = scene + '-'
        if filename.startswith(prefix) and variants.fullmatch(filename[len(prefix):]):
            return scene
    return None


def filename_scene_key(path):
    """Keep the scene or shot code and trim recognized suffix fields."""
    key = filename_key(path)
    if scene := verified_scene_key(key):
        return scene
    while (parent := SCENE_VARIANT.sub('', TAKE.sub('', key))) != key:
        if parent in GENERIC_SCENE_NAMES:
            break
        key = parent
    return key


def filename_scene_candidates(videos):
    by_scene = defaultdict(lambda: defaultdict(list))
    for path in videos:
        key = filename_scene_key(path)
        if key and key not in GENERIC_SCENE_NAMES:
            by_scene[(path.parent, key)][filename_key(path)].append(str(path))
    return [
        {'scene_key': key, 'directory': str(directory), 'variants': variants}
        for (directory, key), variants in by_scene.items() if len(variants) > 1
    ]


def filename_candidate_keys(path):
    """Emit exact, structured, and shared-prefix keys for visual review only."""
    name = filename_key(path)
    key = filename_scene_key(path)
    marker = SCENE_SERIES.match(key) or VERSIONED_SCENE.match(key)
    keys = {key} if key in VERIFIED_SCENE_SERIES else set()
    if marker and marker['scene'] not in GENERIC_SCENE_NAMES | {'remake'}:
        keys.add(marker['scene'])
    tokens = re.split(r'[-_\s]+', name)
    if SHOT_OR_VERSION_TOKEN.fullmatch(tokens[0]):
        return keys
    for index, token in enumerate(tokens):
        if SHOT_OR_VERSION_TOKEN.fullmatch(token):
            break
        if token not in GENERIC_PREFIX_TOKENS and any(c.isalpha() for c in token):
            keys.update('-'.join(tokens[:end]) for end in range(index + 1, len(tokens) + 1))
            break
    return keys


def catalog_scene_candidates(groups, *batches):
    """Find named scene series split across groups or dates for visual review."""
    by_scene = defaultdict(lambda: defaultdict(list))
    for group in groups:
        for member in group['members']:
            for scene in filename_candidate_keys(Path(member['source_path'])):
                by_scene[scene][group['group_id']].append(member)
    prefixes = tuple(batch + '-' for batch in batches)
    return [
        {'scene_key': scene, 'groups': candidates}
        for scene, candidates in sorted(by_scene.items())
        if len(candidates) > 1 and any(key.startswith(prefixes) for key in candidates)
    ]


def frame_signature(frame):
    with Image.open(frame) as image:
        tiny = np.asarray(image.convert('L').resize((32, 32), Image.Resampling.LANCZOS), dtype=np.float64)
    low = (DCT @ tiny @ DCT.T).flatten()[1:]
    return low > np.median(low), tiny


def cross_batch_scene_matches(groups):
    by_scene = defaultdict(list)
    for group in groups:
        batch = group['group_id'].split('-', 1)[0]
        for member in group['members']:
            scene = filename_scene_key(Path(member['source_path']))
            if scene in VERIFIED_SCENE_SERIES or re.search(r'-(?:shot|seg)\d+\b', scene):
                by_scene[scene].append((batch, 'scan:' + group['group_id'], member['frame_path']))

    @lru_cache(maxsize=512)
    def signature(path):
        try:
            return (None, None, *frame_signature(path))
        except OSError:
            return None

    matches = set()
    for variants in by_scene.values():
        if len({batch for batch, _, _ in variants}) < 2:
            continue
        for (first_batch, first_key, first_frame), (second_batch, second_key, second_frame) in combinations(variants, 2):
            if first_batch == second_batch:
                continue
            keys = tuple(sorted((first_key, second_key)))
            if keys in matches:
                continue
            first, second = signature(first_frame), signature(second_frame)
            if first is not None and second is not None and close(first, second):
                matches.add(keys)
    return sorted(matches)


def first_frame(path, frame_dir):
    before = path.stat()
    ident = hashlib.sha256(str(path).casefold().encode()).hexdigest()[:20]
    frame = frame_dir / (ident + '.jpg')
    command = ['ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'info', '-threads', '1',
               '-filter_threads', '1', '-y', '-i', str(path), '-map', '0:v:0',
               '-vf', "showinfo,scale='min(320,iw)':-2", '-frames:v', '1',
               '-q:v', '3', '-update', '1', str(frame)]
    result = subprocess.run(command, capture_output=True, timeout=35, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    match = re.search(rb'sar:(\d+)/(\d+)\s+s:(\d+)x(\d+)', result.stderr)
    if result.returncode or not match:
        raise RuntimeError(result.stderr[-700:].decode(errors='replace'))
    sar_n, sar_d, width, height = map(int, match.groups())
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise RuntimeError('文件仍在写入')
    fingerprint, tiny = frame_signature(frame)
    member = {'source_path': str(path), 'file_size': after.st_size,
              'file_mtime_ns': after.st_mtime_ns, 'frame_path': str(frame)}
    ratio = width / height * (sar_n / sar_d if sar_n and sar_d else 1)
    bucket = next((label for label, norm in [('3:4', 3/4), ('9:16', 9/16)]
                   if abs(ratio / norm - 1) <= .04), '其他')
    aspect = {**member, 'width': width, 'height': height, 'display_width': width,
              'display_height': height, 'display_aspect': f'{width}:{height}',
              'ratio': round(ratio, 8), 'aspect_bucket': bucket}
    return member, aspect, fingerprint, tiny


def close(a, b):
    if np.count_nonzero(a[2] != b[2]) > 6:
        return False
    delta = a[3] - b[3]
    return np.mean(np.abs(delta - np.median(delta))) <= 9


def every_cluster(items):
    clusters = []
    for item in sorted(items, key=lambda entry: entry[0]['source_path']):
        target = next((group for group in clusters if all(close(item, other) for other in group)), None)
        if target is None:
            clusters.append([item])
        else:
            target.append(item)
    return clusters


def sheet(path, groups):
    font = ImageFont.truetype(r'C:/Windows/Fonts/msyh.ttc', 16)
    columns, cell_w, cell_h = 5, 200, 262
    board = Image.new('RGB', (columns * cell_w, ((len(groups) + columns - 1) // columns) * cell_h), '#242729')
    draw = ImageDraw.Draw(board)
    for index, group in enumerate(groups):
        x, y = index % columns * cell_w, index // columns * cell_h
        draw.text((x + 6, y + 2), f"{group['group_id']}  {len(group['members'])} 条", font=font, fill='white')
        with Image.open(group['representative_frame']) as source:
            image = ImageOps.contain(source.convert('RGB'), (cell_w - 10, cell_h - 29))
        board.paste(image, (x + (cell_w - image.width) // 2, y + 26))
    temp = path.with_suffix('.tmp.jpg')
    board.save(temp, quality=93)
    replace(temp, path)


def main(folder, workers):
    source = folder.resolve(strict=True)
    if source.parent != LIBRARY.resolve() or not re.fullmatch(r'\d{6}', source.name):
        raise ValueError('请输入素材库内的六位日期目录')
    batch = source.name
    staging = SCAN / batch
    frames = staging / 'frames'
    pages = staging / 'sheets'
    frames.mkdir(parents=True, exist_ok=True)
    pages.mkdir(exist_ok=True)
    lock = staging / 'scan.lock'
    with lock.open('x', encoding='utf-8') as flag:
        flag.write(str(os.getpid()))
    try:
        run(source, batch, staging, frames, pages, workers)
    finally:
        lock.unlink(missing_ok=True)


def run(source, batch, staging, frames, pages, workers):
    started = time.time()
    videos = sorted(p for p in source.rglob('*') if p.is_file() and p.suffix.casefold() in VIDEO_SUFFIXES)
    if not videos:
        raise ValueError('目录没有可扫描的视频')
    manifest = SCAN / 'groups.json'
    all_groups = read(manifest)
    known = {Path(m['source_path']) for g in all_groups for m in g['members']}
    new_groups = [g for g in all_groups if g['group_id'].startswith(batch + '-')]
    completed = {Path(m['source_path']) for g in new_groups for m in g['members']}
    index = DATA / '全库索引.csv'
    with index.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames
        rows = list(reader)
    indexed = {Path(r['source_path']) for r in rows}
    ratios_path = DATA / '画面比例/比例索引.json'
    ratios = read(ratios_path)
    aspects_by_path = {item['source_path']: item for item in ratios['assets']}
    by_name = defaultdict(list)
    for path in videos:
        by_name[(path.parent, filename_key(path))].append(path)
    work = []
    singles = defaultdict(list)
    by_verified_scene = defaultdict(list)
    for path in videos:
        if scene := verified_scene_key(filename_key(path)):
            by_verified_scene[(path.parent, scene)].append(path)
    verified_paths = {path for paths in by_verified_scene.values() for path in paths}
    for (_, key), paths in by_verified_scene.items():
        if remaining := [path for path in paths if path not in known]:
            work.append((remaining, key, True))
    for (parent, key), paths in by_name.items():
        remaining = [p for p in paths if p not in known and p not in verified_paths]
        if len(paths) > 1 and remaining:
            work.append((remaining, key, False))
        elif remaining:
            singles[parent].extend(remaining)
    for paths in singles.values():
        for start in range(0, len(paths), 24):
            work.append((paths[start:start + 24], None, False))
    json_write(staging/'filename_candidates.json', [
        {'key': key, 'videos': [str(p) for p in paths]} for (_, key), paths in by_name.items() if len(paths) > 1
    ])
    json_write(staging/'filename_scene_candidates.json', filename_scene_candidates(videos))
    print(json.dumps({'target':len(videos),'name_families':sum(len(v)>1 for v in by_name.values()),
        'name_members':sum(len(v) for v in by_name.values() if len(v)>1),'dirs':dict(Counter(p.relative_to(source).parts[0] for p in videos))}),flush=True)
    errors = []
    pending = []
    page_size = 20
    group_index = max((int(g['group_id'].rsplit('-', 1)[1]) for g in new_groups), default=0)

    def progress(status):
        value = {'status': status, 'batch': batch, 'target_videos': len(videos),
            'completed_videos': len(completed), 'total_library': len(indexed),
            'deferred_videos': 0, 'published_groups': len(all_groups), 'new_groups':len(new_groups),
            'errors':len(errors),'workers':workers,'elapsed_seconds':round(time.time()-started,1)}
        json_write(SCAN/'progress.json', value)
        json_write(staging/'progress.json', value)
        print(json.dumps(value), flush=True)

    def publish(status):
        if pending:
            temp = index.with_suffix('.intake-tmp')
            with temp.open('w', encoding='utf-8-sig', newline='') as handle:
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
            replace(temp, index)
            json_write(ratios_path, {**ratios, 'assets': list(aspects_by_path.values())})
            json_write(manifest, all_groups)
            pending.clear()
        for offset in range(0, len(new_groups), page_size):
            chunk = new_groups[offset:offset + page_size]
            target = pages / f'{offset//page_size+1:03}.jpg'
            if len(chunk) == page_size and not target.exists():
                sheet(target, chunk)
            elif len(chunk) < page_size and status != 'running':
                sheet(target, chunk)
        json_write(staging/'errors.json', errors)
        progress(status)

    progress('running')
    buffers = {i: [] for i in range(len(work))}
    remaining = {i: len(paths) for i, (paths, _, _) in enumerate(work)}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(first_frame, path, frames): (i, path)
                   for i, (paths, _, _) in enumerate(work) for path in paths}
        last = time.monotonic()
        for future in as_completed(futures):
            number, path = futures[future]
            try:
                buffers[number].append(future.result())
            except (RuntimeError, OSError, subprocess.TimeoutExpired):
                try:
                    buffers[number].append(first_frame(path, frames))
                except (RuntimeError, OSError, subprocess.TimeoutExpired) as retry:
                    errors.append({'source_path': str(path), 'error': str(retry)})
            remaining[number] -= 1
            if remaining[number] or len(buffers[number]) != len(work[number][0]):
                continue
            _, name_key, verified_scene = work[number]
            frames_for_group = buffers.pop(number)
            clusters = [sorted(frames_for_group, key=lambda entry: entry[0]['source_path'])] if verified_scene else every_cluster(frames_for_group)
            for cluster in clusters:
                group_index += 1
                members = [entry[0] for entry in cluster]
                group = {'group_id':f'{batch}-{group_index:03}', 'batch':batch,
                         'representative_frame':members[0]['frame_path'], 'members':members,
                         'filename_key':name_key,
                         'grouping_method':('已核实的文件名场景系列' if verified_scene else
                                            '文件名候选内核对首帧' if name_key else '同目录无可靠名称对应，首帧核对')}
                all_groups.append(group)
                new_groups.append(group)
                pending.append(group)
                for member, aspect, _, _ in cluster:
                    file = Path(member['source_path'])
                    completed.add(file)
                    if file not in indexed:
                        indexed.add(file)
                        try:
                            rel_path = str(file.relative_to(LIBRARY))
                        except ValueError:
                            rel_path = str(file.relative_to(source.parent)) if source.parent in file.parents else file.name
                        rows.append({'id':f'V{len(rows)+1:05}', 'relative_path':rel_path,
                                     'source_path':str(file), 'bytes':member['file_size'], 'review_status':'未复核',
                                     'category':'B', 'reason':'已入库，待实拍感初筛'})
                    aspects_by_path[aspect['source_path']] = aspect
            if time.monotonic() - last >= 3:
                publish('running')
                last = time.monotonic()
    json_write(SCAN/'cross_batch_scene_matches.json', cross_batch_scene_matches(all_groups))
    json_write(staging/'scene_series_candidates.json', catalog_scene_candidates(all_groups, batch))
    publish('complete_with_errors' if errors else 'complete')
    if set(videos) != completed and not errors:
        raise RuntimeError('扫描后核对路径数量不一致')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path, nargs='?')
    parser.add_argument('--library', type=Path, default=None,
                        help='Base media library directory for relative_path (defaults to MEDIA_LIBRARY_DIR or source parent)')
    parser.add_argument('--workers', type=int, default=12)
    parser.add_argument('--audit-batches', nargs='+', metavar='YYMMDD',
                        help='List scene candidates across the existing catalog without rescanning video')
    args = parser.parse_args()
    if args.audit_batches:
        if args.source or any(not re.fullmatch(r'\d{6}', batch) for batch in args.audit_batches):
            parser.error('--audit-batches takes six-digit batch dates and no source directory')
        groups = read(SCAN/'groups.json')
        print(json.dumps(catalog_scene_candidates(groups, *args.audit_batches), ensure_ascii=False))
    elif args.source:
        if args.library is not None:
            LIBRARY = args.library.resolve()
        elif 'MEDIA_LIBRARY_DIR' not in os.environ:
            LIBRARY = args.source.resolve().parent
        main(args.source, args.workers)
    else:
        parser.error('provide a source directory or --audit-batches')
