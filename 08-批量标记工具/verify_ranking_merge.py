import tempfile
from pathlib import Path
from server import Store,DEFAULT_MANIFEST,atomic_json
with tempfile.TemporaryDirectory(prefix='rank-merge-qa-') as directory:
    data=Path(directory);folder=data/'获客排序'
    atomic_json(folder/'相似画面合并.json',{'families':[{'id':'Mfixture','group_keys':['pilot93:T001','pilot93:T002']}]})
    atomic_json(folder/'获客排序.json',{'groups':{
      'pilot93:T001':{'score':80,'tier':'主力展示','tier_order':1,'reason':'fixture'},
      'pilot93:T002':{'score':70,'tier':'主力展示','tier_order':1,'reason':'fixture'}}})
    is_fixture=lambda g:set(g.get('original_keys',[]))=={'pilot93:T001','pilot93:T002'}
    store=Store(data,DEFAULT_MANIFEST);initial=store.state();merged=next(g for g in initial['groups'] if is_fixture(g))
    assert merged['total']==12 and merged['counts']=={'A':11,'B':0,'C':1,'D':0}
    assert merged['merged_count']==2 and sum(g['total'] for g in initial['groups'])==93
    key=merged['key'];before=store.log_path.read_bytes()
    result=store.apply_rank({'revision':0,'rank_revision':0,'groups':[key],'score':0})['state']
    merged=next(g for g in result['groups'] if is_fixture(g))
    assert merged['ranking']['score']==0 and merged['ranking']['tier']=='末位备用'
    assert before==store.log_path.read_bytes(),'scores must not modify classification log'
    assert Store(data,DEFAULT_MANIFEST).state()['rank_revision']==1
    result=store.apply_rank({'revision':0,'rank_revision':1,'groups':[key],'score':None})['state']
    assert next(g for g in result['groups'] if is_fixture(g))['ranking']['score']==80
    result=store.apply({'revision':0,'groups':[key],'assets':[],'category':'A'})
    assert result['changed']==11 and result['preserved_exceptions']==1
    result=store.apply({'revision':1,'groups':['pilot93:T002'],'assets':[],'category':'C'})['state']
    assert all(m['ranking'] is None for g in result['groups'] for m in g['members'] if m['effective']=='C')
    variants=[g for g in result['groups'] if {'T001','T002'}.intersection(g.get('original_ids',[g['id']]))]
    assert len(variants)==1 and is_fixture(variants[0])
    assert variants[0]['key']==key and variants[0]['merged_pools']==['A','C']
    assert not variants[0]['pool_reviewed']
    assert store.undo({'revision':2})['state']['groups']
    before=store.log_path.read_bytes()
    result=store.apply_merge({'revision':3,'merge_revision':0,'action':'split','groups':[key]})['state']
    assert not any(is_fixture(g) for g in result['groups'])
    result=store.apply_merge({'revision':3,'merge_revision':1,'action':'undo'})['state']
    assert any(is_fixture(g) for g in result['groups'])
    result=store.apply_merge({'revision':3,'merge_revision':2,'action':'merge','groups':['pilot93:T001','pilot93:T002','pilot93:T003']})['state']
    assert any(set(g.get('original_keys',[]))=={'pilot93:T001','pilot93:T002','pilot93:T003'} for g in result['groups'])
    assert before==store.log_path.read_bytes(),'manual merge must preserve human classification log'
    assert Store(data,DEFAULT_MANIFEST).state()['merge_revision']==3
    result=store.apply({'revision':3,'groups':['pilot93:T002'],'assets':[],'category':'C'})['state']
    before=store.log_path.read_bytes()
    result=store.apply_merge({'revision':4,'merge_revision':3,'action':'merge','groups':['pilot93:T001','pilot93:T002']})['state']
    merged=next(g for g in result['groups'] if is_fixture(g))
    assert merged['merged_pools']==['A','C'] and merged['counts']['A'] and merged['counts']['C']
    assert merged['total']==12 and before==store.log_path.read_bytes()
    result=store.apply_merge({'revision':4,'merge_revision':4,'action':'split','groups':[merged['key']]})['state']
    assert not any(is_fixture(g) for g in result['groups'])
    result=store.apply_merge({'revision':4,'merge_revision':5,'action':'undo'})['state']
    assert next(g for g in result['groups'] if is_fixture(g))['key']==merged['key']
    try:store.apply_rank({'revision':4,'rank_revision':2,'groups':[merged['key']],'score':101})
    except ValueError:pass
    else:raise AssertionError('invalid score accepted')
    result=store.apply({'revision':4,'groups':[merged['key']],'assets':[],'category':'C'})
    classified=next(g for g in result['state']['groups'] if is_fixture(g))
    assert classified['key']==key and classified['pool_reviewed'] and 'merged_pools' not in classified
    assert result['changed']==12 and classified['counts']['C']==12
    result=store.undo({'revision':5})['state']
    restored=next(g for g in result['groups'] if is_fixture(g))
    assert restored['merged_pools']==['A','C'] and restored['counts']==merged['counts']
    cross_batch_file=data/'全量扫描'/'cross_batch_scene_matches.json'
    atomic_json(cross_batch_file,[['pilot93:T002','pilot93:T004']])
    # Existing manual grouping takes precedence over automatic matches.
    assert next(g for g in store.state()['groups'] if is_fixture(g))['key']==key
    fresh_data=data/'cross-batch-fixture'
    atomic_json(fresh_data/'全量扫描'/'cross_batch_scene_matches.json',[['pilot93:T002','pilot93:T004']])
    atomic_json(fresh_data/'获客排序'/'相似画面合并.json',{'families':[{'group_keys':['pilot93:T001','pilot93:T002']}]})
    cards=Store(fresh_data,DEFAULT_MANIFEST).state()['groups']
    originals={'T001','T002','T004'}
    candidates=[g for g in cards if originals.intersection(g.get('original_ids',[g['id']]))]
    assert len(candidates)==1 and set(candidates[0]['original_ids'])==originals
print('PASS: display merge preserves assets and individual exclusions; zero score, reset, separate persistence, alias classification, CG removal, undo and bounds. Production untouched.')
