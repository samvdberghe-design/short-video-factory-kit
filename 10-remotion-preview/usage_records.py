"""Shared immutable history reader. Missing old project files never release used ranges."""
import json


def record_key(record):
    return (record['project'],record['original_path'].casefold(),round(record['source_in_seconds'],4),
            round(record['source_out_seconds'],4),record.get('shot'),record.get('timeline_in_seconds'))


def frozen_records(folder):
    unique={}
    if folder.exists():
        for path in sorted(folder.glob('*.json')):
            snapshot=json.loads(path.read_text(encoding='utf-8'))
            for record in snapshot.get('records',[]):
                # Bad history must fail visibly, never silently release an occupied range.
                if record['source_out_seconds']<=record['source_in_seconds']:raise ValueError('历史使用区间无效：'+str(path))
                unique.setdefault(record_key(record),{**record,'scope':'history'})
    return list(unique.values())
