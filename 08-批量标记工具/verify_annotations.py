import json,tempfile
from pathlib import Path
from server import Store,DEFAULT_MANIFEST,atomic_json
with tempfile.TemporaryDirectory(prefix='review-annotations-') as directory:
    data=Path(directory);store=Store(data,DEFAULT_MANIFEST)
    store.apply({'revision':0,'groups':['pilot93:T002'],'assets':[],'category':'A'})
    member=next(g for g in store.state()['groups'] if g['id']=='T002')['members'][0]
    path=member['path'];before=store.log_path.read_bytes()
    atomic_json(data/'画面比例'/'比例索引.json',{'assets':[{'source_path':path,'width':832,'height':1104,'aspect_bucket':'3:4'}]})
    atomic_json(data/'实拍感复检'/'疑似CG记录.json',{'snapshot_revision':1,'assets':{path:{'reason':'QA suspicion'}}})
    s=store.state();g=next(g for g in s['groups'] if g['id']=='T002')
    assert g['suspected_cg'] and '3:4' in g['aspect_buckets'] and g['pool']=='A'
    assert before==store.log_path.read_bytes(),'metadata must not alter human marks'
    s=store.apply({'revision':1,'groups':['pilot93:T002'],'assets':[],'category':'A'})['state']
    assert not next(g for g in s['groups'] if g['id']=='T002')['suspected_cg']
    assert store.undo({'revision':2})['state']['suspected_cg_groups']==1
    s=store.apply({'revision':3,'groups':['pilot93:T002'],'assets':[],'category':'C'})['state']
    assert not next(g for g in s['groups'] if g['id']=='T002')['suspected_cg']
    reloaded=Store(data,DEFAULT_MANIFEST);assert reloaded.state()['suspected_cg_groups']==0
    exported=json.loads((data/'素材有效判定.json').read_text(encoding='utf-8'))
    row=next(a for a in exported['assets'] if a['source_path']==path)
    assert row['aspect']['aspect_bucket']=='3:4' and row['effective_category']=='C' and not row['cg_suspicion']
print('PASS: independent aspect/suspicion metadata, no label mutation, A confirmation resolves suspicion, undo restores it, CG/reload/export. Production unchanged.')
