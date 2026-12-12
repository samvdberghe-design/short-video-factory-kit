"""Meaningful persistence checks use an isolated temporary data directory."""
import json
from pathlib import Path
import tempfile
from server import Store,DEFAULT_MANIFEST,Conflict

with tempfile.TemporaryDirectory(prefix='realism-review-qa-') as directory:
    store=Store(Path(directory),DEFAULT_MANIFEST)
    initial=store.state()
    assert initial['counts']=={'A':40,'B':37,'C':16,'D':0} and initial['reviewed_assets']==0
    result=store.apply({'revision':0,'groups':['pilot93:T015'],'assets':[],'category':'C','reason':'QA isolated'})
    assert result['changed']==5 and result['state']['counts']['C']==21
    reloaded=Store(Path(directory),DEFAULT_MANIFEST)
    assert reloaded.state()['reviewed_assets']==5 and reloaded.state()['counts']['C']==21
    restored=reloaded.undo({'revision':1})['state']
    assert restored['counts']==initial['counts'] and restored['reviewed_assets']==0
    result=reloaded.apply({'revision':2,'groups':['pilot93:T001'],'assets':[],'category':'A'})
    assert result['changed']==6 and result['preserved_exceptions']==1
    g=next(g for g in result['state']['groups'] if g['id']=='T001')
    bad=next(m for m in g['members'] if m['flag'])
    assert bad['effective']=='C' and not bad['human']
    result=reloaded.apply({'revision':3,'groups':[],'assets':[bad['id']],'category':'A'})
    assert result['state']['counts']['A']==41 and result['state']['counts']['C']==15
    assert reloaded.undo({'revision':4})['state']['counts']['C']==16
    result=reloaded.apply({'revision':5,'groups':['pilot93:T001'],'assets':[],'category':'confirm'})
    assert result['state']['reviewed_groups']==1
    assert next(g for g in result['state']['groups'] if g['id']=='T001')['counts']=={'A':6,'B':0,'C':1,'D':0}
    try:reloaded.apply({'revision':0,'groups':['pilot93:T001'],'assets':[],'category':'C'})
    except Conflict:pass
    else:raise AssertionError('stale revision should not overwrite decisions')
    try:reloaded.apply({'revision':6,'groups':['missing'],'assets':[],'category':'C'})
    except ValueError:pass
    else:raise AssertionError('unknown target must be rejected')
    effective=json.loads((Path(directory)/'素材有效判定.json').read_text(encoding='utf-8'))
    assert all(a['selection_state']=='禁用' for a in effective['assets'] if a['effective_category']=='C')
    assert all(a['selection_state']=='暂缓' for a in effective['assets'] if a['effective_category'] in ('B',''))
    assert reloaded.state()['revision']==6
    normal=next(g for g in reloaded.state()['groups'] if g['id']=='T002')['members'][0]
    reloaded.apply({'revision':6,'groups':[],'assets':[normal['id']],'category':'C'})
    changed=reloaded.apply({'revision':7,'groups':['pilot93:T002'],'assets':[],'category':'A'})
    assert changed['changed']==4 and changed['preserved_exceptions']==1
    assert next(m for g in changed['state']['groups'] for m in g['members'] if m['id']==normal['id'])['effective']=='C'
    reloaded.apply({'revision':8,'groups':['pilot93:T002'],'assets':[],'category':'confirm'})
    changed=reloaded.apply({'revision':9,'groups':['pilot93:T002'],'assets':[],'category':'A'})
    assert changed['preserved_exceptions']==1,'confirmation must preserve individual scope'
    reloaded=Store(Path(directory),DEFAULT_MANIFEST)
    assert next(m for g in reloaded.state()['groups'] for m in g['members'] if m['id']==normal['id'])['effective']=='C'

with tempfile.TemporaryDirectory(prefix='realism-review-identity-') as directory:
    base=Path(directory);source=base/'source.mp4';source.write_bytes(b'original fixture')
    stat=source.stat();raw=json.loads(DEFAULT_MANIFEST.read_text(encoding='utf-8'))[:1]
    member=raw[0]['classified_members'][0].copy()
    member.update(source_path=str(source),category='A',quality_flag='',file_size=stat.st_size,file_mtime_ns=stat.st_mtime_ns)
    raw[0]['classified_members']=[member];raw[0]['video_count']=1
    manifest=base/'fixture.json';manifest.write_text(json.dumps(raw),encoding='utf-8')
    store=Store(base/'decisions',manifest)
    store.apply({'revision':0,'groups':['pilot93:T001'],'assets':[],'category':'A'})
    source.write_bytes(b'replacement fixture with changed content')
    store=Store(base/'decisions',manifest)
    stale=store.state()['groups'][0]['members'][0]
    assert stale['effective']=='B' and stale['source_changed'] and not stale['human']
    effective=json.loads((base/'decisions'/'素材有效判定.json').read_text(encoding='utf-8'))
    changed=next(a for a in effective['assets'] if a['source_path']==str(source))
    assert changed['selection_state']=='暂缓' and changed['source_changed']
print('PASS: batch save, reload, undo, individual override, original/manual exception preservation across confirmation/restart, changed-source invalidation, revision conflict, target validation, CG exclusion. Production records untouched.')

with tempfile.TemporaryDirectory(prefix='realism-pool-qa-') as directory:
    store=Store(Path(directory),DEFAULT_MANIFEST)
    result=store.apply({'revision':0,'groups':['pilot93:T001'],'assets':[],'category':'C'})
    assert next(g for g in result['state']['groups'] if g['id']=='T001')['pool']=='C'
    result=store.apply({'revision':1,'groups':['pilot93:T001'],'assets':[],'category':'A'})
    g=next(g for g in result['state']['groups'] if g['id']=='T001')
    assert g['pool']=='A' and g['pool_reviewed'] and g['counts']=={'A':6,'B':0,'C':1,'D':0}
    assert g['exception_count']==1 and result['state']['reviewed_groups']==1
    store=Store(Path(directory),DEFAULT_MANIFEST)
    assert next(g for g in store.state()['groups'] if g['id']=='T001')['pool']=='A'
    published=json.loads((Path(directory)/'素材有效判定.json').read_text(encoding='utf-8'))
    assert next(g for g in published['image_group_pools'] if g['id']=='T001')['category']=='A'
    assert store.undo({'revision':2})['state']['groups'][0]['pool']=='C'
print('PASS: T001 C -> A pool reassignment, exception kept excluded, disk reload, effective export and undo.')
