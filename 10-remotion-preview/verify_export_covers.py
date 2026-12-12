"""Build numbered cover sheets from actual deliveries for visual inspection."""
import argparse
import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--page', type=int, required=True)
parser.add_argument('--inspect-existing', action='store_true')
parser.add_argument('--targets', action='store_true')
args = parser.parse_args()
job = Path(json.loads((ROOT/'当前导出任务.json').read_bytes())['job_dir'])
state = json.loads((job/'导出状态.json').read_bytes())
source_rows = state['jobs']
if args.targets:
    source_rows = [row for row in source_rows if row['id'] in state.get('cover_repair_targets', [])]
rows = source_rows[(args.page-1)*10:args.page*10]
assert rows
for row in rows:
    assert Path(row['output']).is_file(), row['id']
    if not args.inspect_existing:
        assert row['state'] == 'done', row['id']
        targets = state.get('cover_repair_targets')
        required = row.get('engine') == 'strobe' and (targets is None or row['id'] in targets)
        assert not required or row.get('cover_revision') == 'parent-relative-v1', row['id']
folder = job/'封面修复'
frames = folder/'frames'
frames.mkdir(exist_ok=True, parents=True)
look = Path.home()/'.codex/skills/ffmpeg-skill/scripts/look.py'

def extract(row):
    target = frames/(row['id']+'.png')
    subprocess.run([sys.executable, str(look), row['output'], '--at', '0', '--width', '300',
                    '--no-timecode', '-o', str(target), '--overwrite'],
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW, timeout=45)
    return target

with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    paths = list(pool.map(extract, rows))
sheet = Image.new('RGB', (1500, 1120), '#eeeeee')
draw = ImageDraw.Draw(sheet)
for index, (row, path) in enumerate(zip(rows, paths)):
    left, top = index % 5 * 300, index // 5 * 560
    with Image.open(path) as frame:
        sheet.paste(frame, (left, top+24))
    prefix = '-'.join(row['basename'].split('-', 2)[:2])
    draw.text((left+8, top+5), prefix, fill='black')
    draw.rectangle((left+1, top+24+67, left+298, top+24+466), outline='#38ccff', width=1)
target = folder/f'covers-{"targets-" if args.targets else ""}{args.page}.jpg'
sheet.save(target, quality=95)
print(target)
