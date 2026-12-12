"""Pairwise editing preferences and scores based on timeline positions."""
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

from pipeline_core import save

VIDEO = re.compile(r'<(?:Video|OffthreadVideo)\b[^>]*?>')
ASSET = re.compile(r'staticFile\(["\']([^"\']+)')
TIMING = re.compile(r'\b(from|trimBefore|durationInFrames)\s*=\s*\{\s*(\d+)\s*\}')
COMPOSITION = re.compile(r'<Composition\s+[^>]*?\bid=["\'](LongmenTrial\d+)["\']')


def record_path(root):
    return root.parent / '07-素材筛选/获客排序/镜头偏好记录.json'


def load_preferences(root):
    path = record_path(root)
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {'version': 1, 'swaps': {}}

def archive_score_path(root):
    return record_path(root).with_name('历史镜头评分.json')


def load_archive_scores(root):
    path=archive_score_path(root)
    return json.loads(path.read_text(encoding='utf-8'))['shots'] if path.is_file() else []

@lru_cache(maxsize=512)
def shots(source):
    clips = []
    for tag in VIDEO.findall(source or ''):
        asset = ASSET.search(tag)
        timing = {key:int(value) for key,value in TIMING.findall(tag)}
        if asset and 'durationInFrames' in timing and ('from' in timing or not re.search(r'\bfrom\s*=',tag)):
            clips.append({'asset':asset[1], 'timeline_frame':timing.get('from',0),
                          'source_frame':timing.get('trimBefore',0), 'frames':timing['durationInFrames']})
    return sorted(clips,key=lambda clip:clip['timeline_frame'])


@lru_cache(maxsize=256)
def archived_batch(manifest, mtime, size):
    return json.loads(manifest.read_bytes())['batch']


def archive_catalog(root):
    factory = root.parent.parent / '000002-制片厂'
    locations = [(0, path.parents[1].name, path) for path in factory.glob('*/03-成片/工程')]
    records = root.parent / '06-导出记录'
    for archive_dir in ('工程', '工程归档'):
        for manifest in records.glob(f'*/{archive_dir}/工程清单.json'):
            stat = manifest.stat()
            batch = archived_batch(manifest, stat.st_mtime_ns, stat.st_size)
            locations.append((stat.st_mtime_ns, batch, manifest.parent))

    archives = {}
    for _, batch, archive in sorted(locations):
        for path in (archive / 'src').glob('Longmen*.tsx'):
            if path.stem != 'LongmenPreview' and not re.fullmatch(r'LongmenTrial\d+', path.stem):
                continue
            stat = path.stat()
            archives[path.name] = (batch, path, stat.st_mtime_ns, stat.st_size)
    return archives


def archive_sources(root):
    return {
        name: (batch, read_file_shots(path, mtime, size))
        for name, (batch, path, mtime, size) in archive_catalog(root).items()
    }


@lru_cache(maxsize=2048)
def read_file_shots(path,mtime,size):
    return shots(path.read_text(encoding='utf-8'))


def file_shots(path):
    stat=path.stat()
    return read_file_shots(path,stat.st_mtime_ns,stat.st_size)


def registered_sources(root):
    registry=root/'src/Root.tsx'
    if not registry.is_file():
        return {}
    return {
        project:root/'src'/('LongmenPreview.tsx' if project=='LongmenTrial01' else project+'.tsx')
        for project in COMPOSITION.findall(registry.read_text(encoding='utf-8'))
    }


def position_revision(root):
    versions=[]
    for project,path in sorted(registered_sources(root).items()):
        if path.is_file():
            stat=path.stat()
            versions.append((project,stat.st_mtime_ns,stat.st_size))
    return hashlib.sha256(repr(versions).encode()).hexdigest()[:16]


def position_score(slot,total):
    return round(100-70*(slot-1)/max(1,total-1),1)


def source_paths(mapping):
    paths = {'assets/'+name:path for path,name in mapping.get('assets',{}).items()}
    paths.update(mapping.get('asset_sources',{}))
    return paths


def positions_for_sources(sources, paths):
    positions = []
    for name, (batch, clips) in sources.items():
        for slot,clip in enumerate(clips,1):
            source_path = paths.get(clip['asset'])
            if source_path:
                project='LongmenTrial01' if name=='LongmenPreview.tsx' else Path(name).stem
                positions.append({'batch':batch,'project':project,'slot':slot,
                                  'shot_count':len(clips),'path':source_path,
                                  'source_frame':clip['source_frame'],'frames':clip['frames'],
                                  'score':position_score(slot,len(clips))})
    return positions


def archive_positions(root,mapping,archives=None):
    sources = archive_sources(root) if archives is None else archives
    return positions_for_sources(sources, source_paths(mapping))


@lru_cache(maxsize=8)
def cached_archive_positions(catalog, paths):
    sources = {
        name: (batch, read_file_shots(path, mtime, size))
        for name, (batch, path, mtime, size) in catalog
    }
    return positions_for_sources(sources, dict(paths))


def timeline_positions(root,mapping):
    paths = source_paths(mapping)
    sources = {}
    active = set()
    for project,path in registered_sources(root).items():
        if path.is_file():
            delivery=mapping.get('production_names',{}).get(project,{}).get('delivery_dir','')
            sources[path.name]=(Path(delivery).parent.name,file_shots(path))
            active.add(project)
    catalog = tuple(sorted(archive_catalog(root).items()))
    archived = cached_archive_positions(catalog, tuple(sorted(paths.items())))
    return [row for row in archived if row['project'] not in active] + positions_for_sources(sources, paths)


def sync_history(root, history, mapping, refresh_archives=False):
    """Persist available swaps and propagate undo without losing aged-out history."""
    data = load_preferences(root)
    records = data['swaps']
    original_paths = {'assets/'+name:path for path,name in mapping.get('assets',{}).items()}
    original_paths.update(mapping.get('asset_sources',{}))
    # Archives are read on initial import. New edits are captured as they happen.
    archives = archive_sources(root) if refresh_archives or not records else {}
    changed = 'archive_positions' in data
    data.pop('archive_positions',None)
    if refresh_archives or not archive_score_path(root).is_file():
        positions = archive_positions(root,mapping,archives or None)
        if positions != load_archive_scores(root) or not archive_score_path(root).is_file():
            save(archive_score_path(root),{'version':1,'shots':positions})
    for index,entry in enumerate(history['entries']):
        if entry['name'] != '互换镜头':
            continue
        for filename,change in entry['changes'].items():
            name = Path(filename).name
            if not re.fullmatch(r'Longmen(?:Preview|Trial\d+)\.tsx',name):
                continue
            before,after = shots(change['before']),shots(change['after'])
            if len(before)!=len(after):
                continue
            positions = [slot for slot,(old,new) in enumerate(zip(before,after)) if old['asset']!=new['asset']]
            if len(positions)!=2:
                continue
            earlier,later = positions
            favored,displaced = after[earlier],after[later]
            if favored['asset']!=before[later]['asset'] or displaced['asset']!=before[earlier]['asset']:
                continue
            favored_path = original_paths.get(favored['asset'])
            displaced_path = original_paths.get(displaced['asset'])
            if not favored_path or not displaced_path or favored_path.casefold()==displaced_path.casefold():
                continue
            project = 'LongmenTrial01' if name=='LongmenPreview.tsx' else Path(name).stem
            key = hashlib.sha256(f"{project}:{entry['created_at']}:{earlier}:{later}".encode()).hexdigest()[:24]
            active = index<history['cursor']
            if key in records:
                if records[key]['active']!=active:
                    records[key]['active']=active
                    changed=True
                continue
            batch = Path(mapping.get('production_names',{}).get(project,{}).get('delivery_dir','')).parent.name
            if name in archives:
                batch,final = archives[name]
                final_order = {clip['asset']:slot for slot,clip in enumerate(final)}
                if favored['asset'] not in final_order or displaced['asset'] not in final_order:
                    continue
                if final_order[favored['asset']]>=final_order[displaced['asset']]:
                    continue
            if not active:
                continue
            records[key] = {'project':project, 'batch':batch, 'created_at':entry['created_at'],
                            'active':True, 'earlier_slot':earlier+1, 'later_slot':later+1,
                            'favored':{**favored,'path':favored_path}, 'displaced':{**displaced,'path':displaced_path}}
            changed=True
    if changed or not record_path(root).is_file():
        save(record_path(root),data)
    return data


class OpeningPreferences:
    def __init__(self, data, groups):
        self.pairs = Counter()
        self.promotions = Counter()
        by_path = {member['path'].casefold():group['key'] for group in groups for member in group['members']}
        for swap in data['swaps'].values():
            if not swap['active']:
                continue
            favored = by_path.get(swap['favored']['path'].casefold())
            displaced = by_path.get(swap['displaced']['path'].casefold())
            if not favored or not displaced or favored==displaced:
                continue
            slot = swap['earlier_slot']
            self.pairs[favored,displaced]+=1
            if slot<=3 and swap['later_slot']>slot:
                self.promotions[favored]+=1
                self.promotions[displaced]-=1

    def ordered(self, ids, groups):
        candidate_keys = {groups[group_id]['key'] for group_id in ids if group_id in groups}
        def preference(group_id):
            if group_id not in groups:
                return (0,0)
            key = groups[group_id]['key']
            wins = sum(self.pairs[key,other]-self.pairs[other,key] for other in candidate_keys)
            return wins,self.promotions[key]
        return sorted(ids,key=preference,reverse=True)


class PositionScores:
    def __init__(self, positions, groups):
        by_path={member['path'].casefold():g['key'] for g in groups for member in g['members']}
        totals=Counter()
        self.counts=Counter()
        for position in positions:
            key=by_path.get(position['path'].casefold())
            if key:
                totals[key]+=position['score']
                self.counts[key]+=1
        self.scores={key:round(totals[key]/count,1) for key,count in self.counts.items()}

    def effective_score(self, group):
        ranking=group.get('ranking') or {}
        if ranking.get('manual'):
            return ranking.get('score')
        return self.scores.get(group['key'],ranking.get('score'))

    def ordered(self, ids, groups):
        def score(group_id):
            value=self.effective_score(groups[group_id]) if group_id in groups else None
            return value if value is not None else -1
        return sorted(ids,key=score,reverse=True)
