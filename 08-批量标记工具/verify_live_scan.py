"""Isolated regression for incremental arrivals and independent human overrides."""
import hashlib,json,tempfile
from pathlib import Path
from server import Store,atomic_json
with tempfile.TemporaryDirectory(prefix='live-review-qa-') as directory:
    base=Path(directory);data=base/'data';folder=data/'全量扫描';folder.mkdir(parents=True)
    manifest=base/'empty.json';atomic_json(manifest,[])
    def group(name):
        source=base/(name+'.mp4');source.write_bytes(b'fixture');st=source.stat()
        return {'group_id':name,'representative_frame':str(base/'preview.jpg'),
                'members':[{'source_path':str(source),'file_size':st.st_size,'file_mtime_ns':st.st_mtime_ns}]}
    first=group('Ftest-01');atomic_json(folder/'groups.json',[first]);store=Store(data,manifest)
    assert store.state()['groups'][0]['classification_pending']
    result=store.apply({'revision':0,'groups':['scan:Ftest-01'],'assets':[],'category':'A'})
    before=store.log_path.read_bytes()
    atomic_json(folder/'judgments.json',{'Ftest-01':{'category':'C','reason':'visual QA'}})
    state=store.state();assert state['groups'][0]['model']=='C'
    assert state['groups'][0]['members'][0]['effective']=='A' and state['groups'][0]['pool']=='A'
    second=group('Ftest-02');atomic_json(folder/'groups.json',[first,second])
    state=store.state();assert len(state['groups'])==2 and state['revision']==1
    assert before==store.log_path.read_bytes(),'arrival or model update modified human log'
    store.apply({'revision':1,'groups':['scan:Ftest-02'],'assets':[],'category':'C'})
    reloaded=Store(data,manifest);state=reloaded.state()
    assert state['counts']=={'A':1,'B':0,'C':1,'D':0} and state['reviewed_groups']==2
    exported=json.loads((data/'素材有效判定.json').read_text(encoding='utf-8'))
    for g in state['groups']:
        m=g['members'][0];row=next(a for a in exported['assets'] if a['source_path']==m['path'])
        assert row['effective_category']==m['effective'] and row['human_reviewed']
    marked=reloaded.apply({'revision':state['revision'],'groups':['scan:Ftest-01'],'assets':[],'category':'D'})
    reopened=Store(data,manifest)
    assert reopened.state()['counts']['D']==1
    assert next(g for g in reopened.state()['groups'] if g['id']=='Ftest-01')['pool']=='D'
    exported=json.loads((data/'素材有效判定.json').read_text(encoding='utf-8'))
    assert any(a['effective_category']=='D' and a['selection_state']=='长镜头素材池' for a in exported['assets'])
    restored=reopened.undo({'revision':marked['state']['revision']})['state']
    assert restored['counts']['D']==0 and restored['counts']['A']==1
print('PASS: live arrivals, model updates, manual priority, stable revision/log, restart and export. Production decisions untouched.')
