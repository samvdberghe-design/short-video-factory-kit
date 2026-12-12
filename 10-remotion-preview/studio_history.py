"""One persistent history for native source edits and bridge operations."""
import hashlib
import json
import os
import time
from pathlib import Path

from opening_preferences import sync_history


class StudioHistory:
    def __init__(self, bridge):
        self.b = bridge
        self.path = bridge.HISTORY / 'global-history.json'
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding='utf-8'))
            self.capture('调整时间线')
        else:
            self.data = {'entries': [], 'cursor': 0, 'version': 0, 'baseline': self.snapshot()}
            self.seed_recent_swaps()
            self.save()

    def watched_files(self):
        files = list(self.b.PROJECTS.values()) + [self.b.ROOT / 'src/Root.tsx']
        for name in ('DISCARDS', 'SLIP_USAGE'):
            if hasattr(self.b, name):
                files.append(getattr(self.b, name))
        return files

    def stat_signature(self):
        sig = []
        for p in self.watched_files():
            try:
                st = p.stat()
                sig.append((p, st.st_mtime_ns, st.st_size))
            except OSError:
                sig.append((p, None, None))
        return tuple(sig)

    def snapshot(self):
        return {Path(os.path.relpath(p, self.b.ROOT)).as_posix(): p.read_bytes().decode('utf-8') if p.exists() else None for p in self.watched_files()}

    def save(self):
        temp = self.path.with_suffix('.json.tmp')
        temp.write_text(json.dumps(self.data, ensure_ascii=False), encoding='utf-8')
        os.replace(temp, self.path)
        try:
            sync_history(self.b.ROOT,self.data,self.b.mapping())
        except (OSError, ValueError, KeyError) as error:
            print('Opening preferences pending: '+str(error),flush=True)

    def label_log(self):
        path = self.b.ROOT.parent / '07-素材筛选/人工纠正记录.json'
        return json.loads(path.read_text(encoding='utf-8'))

    def seed_recent_swaps(self):
        records = []
        for p in self.b.HISTORY.glob('*.json'):
            if p == self.path:
                continue
            try:
                r = json.loads(p.read_text(encoding='utf-8'))
                if r.get('kind') == 'timeline_only' and r.get('status') == 'complete':
                    records.append(r)
            except (ValueError, OSError):
                continue
        entries = []
        for path, current in self.data['baseline'].items():
            if current is None:
                continue
            seen = set()
            for _ in range(50):
                digest = hashlib.sha256(current.encode()).hexdigest()
                matches = [r for r in records if r.get('after_hash') == digest and r['id'] not in seen]
                if not matches:
                    break
                r = max(matches, key=lambda x: x.get('created_at', 0))
                before = Path(r['backup']).read_bytes().decode('utf-8')
                if before == current:
                    break
                entries.append({'name': '互换镜头' if r.get('operation') == 'swap' else '替换镜头',
                                'changes': {path: {'before': before, 'after': current}},
                                'created_at': r.get('created_at', 0)})
                current = before
                seen.add(r['id'])
        self.data['entries'] = sorted(entries, key=lambda e: e['created_at'])[-100:]
        self.data['cursor'] = len(self.data['entries'])

    def capture(self, name, classification=None):
        after = self.snapshot()
        before = self.data['baseline']
        changes = {p: {'before': before.get(p), 'after': after.get(p)}
                   for p in set(before) | set(after) if before.get(p) != after.get(p)}
        if not changes and not classification:
            return
        entries = self.data['entries'][:self.data['cursor']]
        entry = {'name': name, 'changes': changes, 'created_at': time.time()}
        if classification:
            entry['classification'] = classification
            self.data['classification_revision'] = self.label_log()['revision']
        entries.append(entry)
        self.data.update(entries=entries[-100:], cursor=min(len(entries), 100), baseline=after,
                         version=self.data['version'] + 1)
        self.save()

    def status(self):
        self.capture('调整时间线')
        entries, cursor = self.data['entries'], self.data['cursor']
        return {'token': self.b.TOKEN, 'version': self.data['version'], 'canUndo': cursor > 0,
                'canRedo': cursor < len(entries), 'undoName': entries[cursor-1]['name'] if cursor else '',
                'redoName': entries[cursor]['name'] if cursor < len(entries) else '',
                'undoCount': cursor, 'redoCount': len(entries)-cursor}

    def operation(self, name, function, payload, labels=False):
        with self.b.LOCK:
            self.capture('调整时间线')
            revision = self.label_log()['revision'] if labels else None
            try:
                return function(payload)
            finally:
                classification = None
                if labels:
                    log = self.label_log()
                    if log['revision'] != revision:
                        last = log['events'][-1]
                        if last.get('kind') == 'label':
                            classification = {'id': last['id'], 'category': last['category'],
                                              'groups': last.get('groups', []),
                                              'assets': last.get('explicit_assets', []),
                                              'reason': last.get('reason', '')}
                self.capture(name, classification)

    def step(self, direction, payload):
        with self.b.LOCK:
            self.capture('调整时间线')
            if payload.get('version') != self.data['version']:
                raise ValueError('编辑记录已更新，请再试一次')
            cursor = self.data['cursor']
            redo = direction == 'redo'
            index = cursor if redo else cursor - 1
            if index < 0 or index >= len(self.data['entries']):
                raise ValueError('没有可重做的操作' if redo else '没有可撤销的操作')
            entry = self.data['entries'][index]
            current_side, next_side = ('before', 'after') if redo else ('after', 'before')
            for path, change in entry['changes'].items():
                p = self.b.ROOT / path
                current = p.read_bytes().decode('utf-8') if p.exists() else None
                if current != change[current_side]:
                    raise ValueError('工程已被其他窗口修改，未覆盖当前修改')
            label = entry.get('classification')
            if label:
                log = self.label_log()
                state = self.b.request('/api/state')
                if redo:
                    if log['revision'] != self.data.get('classification_revision'):
                        raise ValueError('素材库有后续分类修改，暂不重做这次分类，避免覆盖你的决定')
                    self.b.request('/api/label', {'revision': state['revision'], **{k: label[k] for k in ('category','groups','assets','reason')}}, state['token'])
                    label['id'] = self.label_log()['events'][-1]['id']
                else:
                    undone = {e['undoes'] for e in log['events'] if e.get('kind') == 'undo'}
                    active = [e for e in log['events'] if e.get('kind') == 'label' and e['id'] not in undone]
                    if not active or active[-1]['id'] != label['id']:
                        raise ValueError('素材库有后续分类修改，暂不撤销这次分类，避免覆盖你的决定')
                    self.b.request('/api/undo', {'revision': state['revision']}, state['token'])
                self.data['classification_revision'] = self.label_log()['revision']
            for path, change in entry['changes'].items():
                p = self.b.ROOT / path
                value = change[next_side]
                if value is None:
                    p.unlink(missing_ok=True)
                else:
                    temp = p.with_suffix('.history.tmp')
                    temp.write_bytes(value.encode('utf-8'))
                    os.replace(temp, p)
            self.data.update(cursor=cursor + (1 if redo else -1), baseline=self.snapshot(),
                             version=self.data['version'] + 1)
            self.save()
            return {'message': ('已重做：' if redo else '已撤销：') + entry['name'], 'history': self.status()}

    def watch(self):
        pending = None
        changed_at = 0
        last_sig = None
        while True:
            try:
                sig = self.stat_signature()
                if sig != last_sig or pending is not None:
                    with self.b.LOCK:
                        snapshot = self.snapshot()
                        if snapshot != self.data['baseline']:
                            if snapshot != pending:
                                pending, changed_at = snapshot, time.monotonic()
                            elif time.monotonic() - changed_at > .3:
                                self.capture('调整时间线')
                                pending = None
                                last_sig = self.stat_signature()
                        else:
                            pending = None
                            last_sig = sig
            except Exception as error:
                print('History pending: ' + str(error), flush=True)
            time.sleep(.15)
