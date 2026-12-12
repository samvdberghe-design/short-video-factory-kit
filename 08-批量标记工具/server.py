"""Local batch review. Originals read only; human decisions are an append-only log."""
import argparse
import csv
from datetime import datetime, timezone
from functools import lru_cache
import gzip
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import secrets
import threading
from urllib.parse import urlparse
import uuid

APP=Path(__file__).resolve().parent
PROJECT=APP.parent
DEFAULT_DATA=PROJECT/'07-素材筛选'
DEFAULT_MANIFEST=DEFAULT_DATA/'文件名归组'/'少量测试'/'realism_classified_groups.json'
LABELS={'A':'实拍感','B':'待定','C':'CG感','D':'长镜头'}

def now():return datetime.now(timezone.utc).isoformat()
def atomic_json(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.tmp')
    with tmp.open('w',encoding='utf-8') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)

class Store:
    def __init__(self,data_dir,manifest):
        self.data=Path(data_dir);self.data.mkdir(parents=True,exist_ok=True)
        self.log_path=self.data/'人工纠正记录.json'
        self.lock=threading.RLock();self.token=secrets.token_urlsafe(32)
        self.groups=[];self.assets={};self.media={}
        baseline={}
        snapshot=DEFAULT_DATA/'人工复核清单.json'
        if snapshot.exists():
            for g in json.loads(snapshot.read_text(encoding='utf-8')).get('groups',[]):
                for m in g['members']:baseline[m['source_path']]=m
        raw=json.loads(Path(manifest).read_text(encoding='utf-8'))
        for original in raw:
            gid='pilot93:'+original['group_id']
            image=Path(original['representative_frame']).parent.parent/'realism_frames'/(original['group_id']+'.png')
            if not image.exists():image=Path(original['representative_frame'])
            self.media['group-'+original['group_id']]=image
            group={'key':gid,'id':original['group_id'],'model':original['realism_category'],
                   'reason':original['realism_reason'],'image':'/media/group-'+original['group_id'],
                   'members':[],'batch':'首批复核 · 93条视频'}
            frames={m['source_path']:m.get('frame_path') for m in original.get('members',[])}
            for member in original['classified_members']:
                path=member['source_path']
                ident=hashlib.sha256(path.casefold().encode('utf-8')).hexdigest()[:20]
                stat=Path(path).stat()
                self.media['video-'+ident]=Path(path)
                asset={'id':ident,'path':path,'name':Path(path).name,'model':member['category'],
                       'flag':member['quality_flag'],'reason':member['reason'],'group_key':gid,
                       'video':'/media/video-'+ident,'size':stat.st_size,'mtime_ns':stat.st_mtime_ns,
                       'expected_size':member.get('file_size',baseline.get(path,{}).get('file_size',stat.st_size)),
                       'expected_mtime_ns':member.get('file_mtime_ns',baseline.get(path,{}).get('file_mtime_ns',stat.st_mtime_ns))}
                self.register_thumbnail(group,asset,frames.get(path),original['representative_frame'])
                self.assets[ident]=asset;group['members'].append(ident)
            self.groups.append(group)
        if not self.log_path.exists():atomic_json(self.log_path,{'schema_version':1,'events':[],'revision':0})
        self.publish()

    def register_thumbnail(self,group,asset,frame,representative):
        if not frame:return
        name='thumb-'+asset['id']
        self.media[name]=Path(frame)
        asset['thumbnail']='/media/'+name
        if Path(frame)==Path(representative):group['representative_asset_id']=asset['id']

    def sync_scan(self):
        folder=self.data/'全量扫描'
        manifest=folder/'groups.json';judgments=folder/'judgments.json'
        signature=tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in (manifest,judgments))
        if signature==getattr(self,'scan_signature',None):return False
        raw=json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else []
        decisions=json.loads(judgments.read_text(encoding='utf-8')) if judgments.exists() else {}
        self.scan_reviewed_count=len(decisions)
        existing={g['key']:g for g in self.groups}
        for item in raw:
            key='scan:'+item['group_id'];decision=decisions.get(item['group_id'])
            category=decision['category'] if decision else 'B'
            reason=decision['reason'] if decision else '已抽帧核对相似性，尚待实拍感视觉初筛；可直接人工归池。'
            g=existing.get(key)
            if g is None:
                g={'key':key,'id':item['group_id'],'image':'/media/group-'+item['group_id'],
                   'members':[],'batch':'全量扫描'}
                self.media['group-'+item['group_id']]=Path(item['representative_frame'])
                for member in item['members']:
                    path=member['source_path'];ident=hashlib.sha256(path.casefold().encode('utf-8')).hexdigest()[:20]
                    if ident in self.assets:raise ValueError('扫描批次出现重复素材：'+path)
                    self.media['video-'+ident]=Path(path)
                    asset={'id':ident,'path':path,'name':Path(path).name,'model':category,'flag':'','reason':reason,
                           'group_key':key,'video':'/media/video-'+ident,'size':member['file_size'],
                           'mtime_ns':member['file_mtime_ns'],'expected_size':member['file_size'],
                           'expected_mtime_ns':member['file_mtime_ns']}
                    self.register_thumbnail(g,asset,member.get('frame_path'),item['representative_frame'])
                    self.assets[ident]=asset;g['members'].append(ident)
                self.groups.append(g);existing[key]=g
            g.update(model=category,reason=reason,classification_pending=not bool(decision))
            for aid in g['members']:self.assets[aid].update(model=category,reason=reason)
        self.scan_signature=signature
        return True

    def log(self):
        value=json.loads(self.log_path.read_text(encoding='utf-8'))
        if not isinstance(value.get('events'),list):raise ValueError('纠正记录格式有误，请保留文件并联系助手修复。')
        value.setdefault('revision',len(value['events']))
        return value

    def sync_annotations(self):
        ratio_file=self.data/'画面比例'/'比例索引.json'
        audit_file=self.data/'实拍感复检'/'疑似CG记录.json'
        rank_file=self.data/'获客排序'/'获客排序.json';merge_file=self.data/'获客排序'/'相似画面合并.json'
        cross_batch_file=self.data/'全量扫描'/'cross_batch_scene_matches.json'
        signature=tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in (ratio_file,audit_file,rank_file,merge_file,cross_batch_file))
        if signature==getattr(self,'annotation_signature',None):return
        ratio=json.loads(ratio_file.read_text(encoding='utf-8')) if ratio_file.exists() else {}
        audit=json.loads(audit_file.read_text(encoding='utf-8')) if audit_file.exists() else {}
        self.ratios={r['source_path']:r for r in ratio.get('assets',[])}
        self.audit=audit;self.cg_flags=audit.get('assets',{});self.annotation_signature=signature
        rank=json.loads(rank_file.read_text(encoding='utf-8')) if rank_file.exists() else {}
        merges=json.loads(merge_file.read_text(encoding='utf-8')) if merge_file.exists() else {}
        self.rank_suggestions=rank.get('groups',{});self.display_families=merges.get('families',[])
        self.cross_batch_matches=json.loads(cross_batch_file.read_text(encoding='utf-8')) if cross_batch_file.exists() else []
        return True

    def rank_log(self):
        path=self.data/'获客排序'/'人工排序记录.json'
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'revision':0,'events':[]}

    def rankings(self):
        log=self.rank_log();overrides={}
        for event in log['events']:
            for key in event['groups']:
                if event['score'] is None:overrides.pop(key,None)
                else:overrides[key]=event['score']
        result={k:dict(v,manual=False,suggested_score=v['score']) for k,v in self.rank_suggestions.items()}
        for key,score in overrides.items():
            base=result.get(key,{'reason':'人工评分','dynamic_review':'未做动态抽帧复核','suggested_score':None})
            tier='开头优先' if score>=86 else '主力展示' if score>=70 else '补充镜头' if score>=50 else '末位备用'
            result[key]={**base,'score':score,'manual':True,'tier':tier,'tier_order':{'开头优先':0,'主力展示':1,'补充镜头':2,'末位备用':3}[tier]}
        return log,result

    def merge_display(self,groups):
        bykey={g['key']:g for g in groups};out=[];used=set();self.display_aliases={}
        def priority(g):
            r=g.get('ranking') or {};return (r.get('tier_order',9),-r.get('score',-1),g['key'])
        merge_log=self.merge_log();undone={e['undoes'] for e in merge_log['events'] if e['action']=='undo'}
        families=[set(f['group_keys']) for f in self.display_families]
        for pair in self.cross_batch_matches:
            keys=set(pair)
            related=[family for family in families if family & keys]
            families=[family for family in families if not family & keys]
            families.append(keys.union(*related))
        for event in merge_log['events']:
            if event['action']=='undo' or event['id'] in undone:continue
            keys=set(event['groups'])
            families=[part-keys for part in families if part-keys]
            families.extend([{k} for k in keys] if event['action']=='split' else [keys])
        for keys in families:
            group_keys=sorted(keys & bykey.keys())
            if not group_keys:continue
            used.update(group_keys)
            family_id='M'+hashlib.sha1('|'.join(group_keys).encode()).hexdigest()[:10]
            parts=sorted((bykey[k] for k in group_keys),key=priority)
            lead=parts[0]
            family_metadata={'family_id':family_id,'family_label':bykey[group_keys[0]]['id']}
            if len(parts)==1:out.append({**lead,**family_metadata});continue
            pools=sorted({g['pool'] for g in parts})
            if len(pools)>1:family_metadata['merged_pools']=pools
            members=[m for g in parts for m in g['members']]
            pool=lead['pool']
            key='family:'+family_id
            self.display_aliases[key]=group_keys
            counts={c:sum(m['effective']==c for m in members) for c in LABELS}
            out.append({**lead,'key':key,'members':members,'total':len(members),
                'counts':counts,'reviewed':sum(m['human'] for m in members),'pool':pool,
                'pool_reviewed':len(pools)==1 and all(g['pool_reviewed'] for g in parts),
                'mixed':sum(bool(v) for v in counts.values())>1,
                'exception_count':sum(m['effective']!=pool for m in members),
                'suspected_cg':any(m['cg_suspicion'] for m in members),
                'aspect_buckets':sorted({b for g in parts for b in g['aspect_buckets']}),
                'original_keys':group_keys,'original_ids':[bykey[k]['id'] for k in group_keys],
                'merged_count':len(parts),**family_metadata})
        out.extend(g for g in groups if g['key'] not in used)
        order={g['key']:i for i,g in enumerate(groups)}
        out.sort(key=lambda g:min(order[k] for k in g.get('original_keys',[g['key']])))
        return out

    def merge_log(self):
        path=self.data/'获客排序'/'人工合并记录.json'
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'revision':0,'events':[]}

    def apply_merge(self,payload):
        with self.lock:
            self.state();log=self.merge_log()
            if payload.get('merge_revision')!=log['revision'] or payload.get('revision')!=self.log()['revision']:raise Conflict('合并或分类已更新，已刷新，请重试。')
            action=payload.get('action')
            if action=='undo':
                undone={e['undoes'] for e in log['events'] if e['action']=='undo'}
                active=[e for e in log['events'] if e['action']!='undo' and e['id'] not in undone]
                if not active:raise ValueError('没有可撤销的合并操作。')
                event={'action':'undo','undoes':active[-1]['id']}
            elif action in {'merge','split'}:
                keys=self.expand_groups(payload.get('groups',[]));known={g['key'] for g in self.groups}
                if len(keys)<2 or keys-known:raise ValueError('请选择至少两个原画面组。')
                event={'action':action,'groups':sorted(keys)}
            else:raise ValueError('未知合并操作。')
            event.update(id=str(uuid.uuid4()),created_at=now(),actor='user');log['events'].append(event);log['revision']+=1
            atomic_json(self.data/'获客排序'/'人工合并记录.json',log);self.publish();return {'state':self.state()}

    def expand_groups(self,keys):
        expanded=set()
        for key in keys:expanded.update(self.display_aliases.get(key,[key]))
        return expanded

    def apply_rank(self,payload):
        with self.lock:
            self.state();log=self.rank_log()
            if payload.get('rank_revision')!=log['revision']:raise Conflict('评分已更新，请重试。')
            if payload.get('revision')!=self.log()['revision']:raise Conflict('分类已更新，已刷新，请重试评分。')
            score=payload.get('score')
            if score is not None and (isinstance(score,bool) or not isinstance(score,(int,float)) or not 0<=score<=100):raise ValueError('评分请输入0至100。')
            keys=self.expand_groups(payload.get('groups',[]));known={g['key'] for g in self.groups}
            if not keys or keys-known:raise ValueError('请先选择有效画面组。')
            current={g['key']:g for g in self.state()['groups']}
            active={m['group_key'] for g in current.values() for m in g['members'] if m['effective']=='A'}
            keys &= active
            if not keys:raise ValueError('只有当前实拍感素材可评分。')
            log['events'].append({'id':str(uuid.uuid4()),'created_at':now(),'groups':sorted(keys),'score':score,'actor':'user'})
            log['revision']+=1;log['updated_at']=now();atomic_json(self.data/'获客排序'/'人工排序记录.json',log)
            self.publish();return {'changed':len(keys),'state':self.state()}

    def derived(self,log,source_stat=os.stat):
        undone={e['undoes'] for e in log['events'] if e.get('kind')=='undo'}
        overrides={};active=[]
        for event_revision,e in enumerate(log['events'],log['revision']-len(log['events'])+1):
            if e.get('kind')!='label' or e['id'] in undone:continue
            active.append(e)
            for target in e.get('targets',[]):
                if target['category'] is None:overrides.pop(target['source_path'],None)
                else:overrides[target['source_path']]={'category':target['category'],'event_id':e['id'],'time':e['created_at'],'reason':e.get('reason',''),
                    'file_size':target.get('file_size'),'file_mtime_ns':target.get('file_mtime_ns'),
                    'scope':target.get('scope','asset' if target.get('asset_id') in e.get('explicit_assets',[]) else 'group'),
                    'revision':event_revision}
        for path,value in overrides.items():
            try:
                st=source_stat(path);value['valid']=st.st_size==value['file_size'] and st.st_mtime_ns==value['file_mtime_ns']
            except OSError:value['valid']=False
        return overrides,active

    def source_changed(self,a,source_stat=os.stat):
        try:
            st=source_stat(a['path'])
            return st.st_size!=a['expected_size'] or st.st_mtime_ns!=a['expected_mtime_ns']
        except OSError:return True

    def suspicion(self,path,effective,override,changed):
        if changed or effective!='A':return None
        if override and override.get('valid') and override.get('revision',0)>self.audit.get('snapshot_revision',float('inf')):return None
        return self.cg_flags.get(path)

    def pool_choices(self,log):
        undone={e['undoes'] for e in log['events'] if e.get('kind')=='undo'}
        choices={}
        for e in log['events']:
            if e.get('kind')!='label' or e['id'] in undone:continue
            category=e.get('category')
            for key in e.get('groups',[]):
                if category is None:choices.pop(key,None)
                elif category in LABELS:choices[key]={'category':category,'event_id':e['id'],'time':e['created_at']}
        return choices

    def state(self,*,source_stat=None,publish_changes=True):
        with self.lock:
            source_stat=source_stat or lru_cache(maxsize=None)(os.stat)
            version=self.version()
            scan_changed=self.sync_scan()
            annotations_changed=self.sync_annotations()
            rank_log,rankings=self.rankings()
            log=self.log();overrides,active=self.derived(log,source_stat);pool_choices=self.pool_choices(log)
            groups=[];counts={k:0 for k in LABELS};human=0
            for original in self.groups:
                g={**original,'members':[]};local={k:0 for k in LABELS};reviewed=0
                for aid in original['members']:
                    a=self.assets[aid];override=overrides.get(a['path'])
                    changed=self.source_changed(a,source_stat) or bool(override and not override['valid'])
                    valid=bool(override and override['valid'] and not changed)
                    effective='B' if changed else (override['category'] if valid else a['model'])
                    local[effective]+=1;counts[effective]+=1
                    reviewed+=valid;human+=valid
                    flag=(a['flag']+'；' if a['flag'] else '')+'源文件已变化，旧判定暂缓使用，请重新抽帧。' if changed else a['flag']
                    ratio=self.ratios.get(a['path']) if not changed else None
                    suspicion=self.suspicion(a['path'],effective,override,changed)
                    g['members'].append({**a,'flag':flag,'source_changed':changed,'effective':effective,'human':valid,'correction':override,
                        'aspect':ratio,'cg_suspicion':suspicion,'ranking':rankings.get(a['group_key']) if effective=='A' else None})
                changed=any(m['source_changed'] for m in g['members'])
                choice=pool_choices.get(g['key'])
                pool='B' if changed else (choice['category'] if choice else max(local,key=local.get))
                g.update(counts=local,reviewed=reviewed,total=len(g['members']),
                         effective=max(local,key=local.get),mixed=sum(bool(v) for v in local.values())>1,
                         pool=pool,pool_reviewed=bool(choice and not changed) or reviewed==len(g['members']),
                         pool_choice=choice,exception_count=sum(v for c,v in local.items() if c!=pool))
                g['suspected_cg']=any(m['cg_suspicion'] for m in g['members'])
                g['aspect_buckets']=sorted({m['aspect']['aspect_bucket'] for m in g['members'] if m['aspect']})
                g['ranking']=rankings.get(g['key']) if any(m['effective']=='A' for m in g['members']) else None
                groups.append(g)
            original_count=len(groups);groups=self.merge_display(groups)
            merge_log=self.merge_log();undone_merges={e['undoes'] for e in merge_log['events'] if e['action']=='undo'}
            progress_file=self.data/'全量扫描'/'progress.json'
            scan=json.loads(progress_file.read_text(encoding='utf-8')) if progress_file.exists() else None
            if scan is not None:scan['visually_screened_groups']=getattr(self,'scan_reviewed_count',0)
            snapshot={'groups':groups,'counts':counts,'reviewed_assets':human,'scan':scan,'version':version,
                    'catalog_version':str((getattr(self,'scan_signature',''),self.annotation_signature)),
                    'rank_revision':rank_log['revision'],'ranking_enabled':bool(self.rank_suggestions),'original_group_count':original_count,
                    'merge_revision':merge_log['revision'],'can_undo_merge':any(e['action']!='undo' and e['id'] not in undone_merges for e in merge_log['events']),
                    'suspected_cg_groups':sum(g['suspected_cg'] for g in groups),
                    'audit_progress':{k:v for k,v in self.audit.items() if k not in {'assets','reviewed_pages'}},
                    'reviewed_groups':sum(g['pool_reviewed'] for g in groups),
                    'revision':log['revision'],'can_undo':bool(active),'token':self.token,
                    'saved_at':log.get('updated_at'),'save_path':str(self.log_path),
                    'scope':f'目前载入{len(groups)}张画面卡片（原{original_count}组）、{sum(g["total"] for g in groups)}条视频。相似卡片合并，单条分类独立保留。'}
            if publish_changes and (scan_changed or annotations_changed):
                self.publish(snapshot,source_stat=source_stat)
            return snapshot

    def version(self):
        paths=(self.log_path,self.data/'全量扫描'/'groups.json',self.data/'全量扫描'/'judgments.json',
               self.data/'全量扫描'/'progress.json',self.data/'全量扫描'/'cross_batch_scene_matches.json',
               self.data/'画面比例'/'比例索引.json',self.data/'实拍感复检'/'疑似CG记录.json',
               *(self.data/'获客排序'/name for name in ('获客排序.json','相似画面合并.json','人工排序记录.json','人工合并记录.json')))
        stamps=[]
        for path in paths:
            try:stamps.append(path.stat().st_mtime_ns)
            except FileNotFoundError:stamps.append(0)
        return '-'.join(map(str,stamps))

    def publish(self,snapshot=None,*,source_stat=None):
        source_stat=source_stat or lru_cache(maxsize=None)(os.stat)
        if snapshot is None:
            snapshot=self.state(source_stat=source_stat,publish_changes=False)
        rank_log,rankings=self.rankings()
        log=self.log();overrides,_=self.derived(log,source_stat)
        index=DEFAULT_DATA/'全库索引.csv'
        records=[]
        if index.exists():
            with index.open(encoding='utf-8-sig',newline='') as f:records=list(csv.DictReader(f))
        if not records:records=[{'source_path':a['path'],'category':a['model'],'reason':a['reason']} for a in self.assets.values()]
        known={a['path']:a for a in self.assets.values()}
        indexed={r['source_path'] for r in records}
        records.extend({'source_path':a['path'],'category':a['model'],'reason':a['reason']} for a in self.assets.values() if a['path'] not in indexed)
        for row in records:
            path=row['source_path'];model=known[path]['model'] if path in known else row.get('category','');override=overrides.get(path)
            changed=bool(override and not override['valid']) or (path in known and self.source_changed(known[path],source_stat))
            valid=bool(override and override['valid'] and not changed)
            effective='B' if changed else (override['category'] if valid else model)
            row.update(model_category=model,human_category=override['category'] if valid else None,
                       effective_category=effective,human_reviewed=valid,source_changed=changed,
                       selection_state='候选，选用前复核动态' if effective=='A' else ('长镜头素材池' if effective=='D' else ('禁用' if effective=='C' else '暂缓')))
            if path in known:
                row['file_size']=known[path]['size'];row['file_mtime_ns']=known[path]['mtime_ns']
            row['aspect']=self.ratios.get(path) if not changed else None
            row['cg_suspicion']=self.suspicion(path,effective,override,changed)
            row['ranking']=rankings.get(known[path]['group_key']) if path in known and effective=='A' and not changed else None
        atomic_json(self.data/'素材有效判定.json',{'revision':log['revision'],'generated_at':now(),'assets':records,
            'image_group_pools':[{'key':g['key'],'id':g['id'],'original_keys':g.get('original_keys',[g['key']]),'category':g['pool'],'reviewed':g['pool_reviewed'],'exception_count':g['exception_count']} for g in snapshot['groups']],
            'rank_revision':rank_log['revision'],
            'policy':'只从有效A类选；B、未审暂缓；C禁用。人工作为独立覆盖层，模型原表不变。'})
        return snapshot

    def apply(self,payload):
        with self.lock:
            log=self.log()
            if payload.get('revision')!=log['revision']:raise Conflict('记录已被其他窗口更新，已刷新；请重新选择并标记。')
            category=payload.get('category')
            if category not in {*LABELS,'confirm',None}:raise ValueError('请选择实拍感、待定、CG感、长镜头或确认当前。')
            source_stat=lru_cache(maxsize=None)(os.stat)
            before=self.state(source_stat=source_stat)
            group_keys=self.expand_groups(payload.get('groups',[]));asset_ids=set(payload.get('assets',[]))
            if group_keys-{g['key'] for g in self.groups} or asset_ids-set(self.assets):raise ValueError('选中项已失效，请刷新后重试。')
            targets=set(asset_ids)
            for g in self.groups:
                if g['key'] in group_keys:targets.update(g['members'])
            if not targets:raise ValueError('请先选中画面组或视频。')
            reason=str(payload.get('reason','')).strip()[:2000]
            overrides,_=self.derived(log,source_stat);changes=[];preserved=[]
            for aid in sorted(targets):
                a=self.assets[aid]
                if self.source_changed(a):raise ValueError('源素材已变化，请重新抽帧更新该组后再标记：'+a['name'])
                previous=overrides.get(a['path'],{})
                current=previous.get('category',a['model']) if previous.get('valid',True) else a['model']
                value=current if category=='confirm' else category
                individual=previous.get('scope')=='asset'
                weakening=value in LABELS and {'A':0,'D':0,'B':1,'C':2}[value]<{'A':0,'D':0,'B':1,'C':2}[current]
                if aid not in asset_ids and ((value=='A' and a['flag'] and current!='A') or (individual and weakening)):
                    preserved.append(aid);continue
                changes.append({'asset_id':aid,'source_path':a['path'],'category':value,
                    'model_category':a['model'],'before_category':current,'file_size':a['size'],
                    'file_mtime_ns':a['mtime_ns'],'group_key':a['group_key'],
                    'scope':'asset' if aid in asset_ids or individual else 'group'})
            if not changes:raise ValueError('选中项均为单条异常。展开组后选择该视频，才能单独解除。')
            event={'id':str(uuid.uuid4()),'kind':'label','actor':'user','origin':'local_batch_review',
                'created_at':now(),'category':category,'groups':sorted(group_keys),
                'explicit_assets':sorted(asset_ids),'reason':reason,'targets':changes,
                'preserved_exception_ids':preserved}
            log['events'].append(event);log['revision']+=1;log['updated_at']=now()
            atomic_json(self.log_path,log)
            snapshot=self.publish(source_stat=source_stat)
            result={'changed':len(changes),'preserved_exceptions':len(preserved)}
            if payload.get('base_version')==before['version']:
                old_groups={g['key']:g for g in before['groups']}
                if list(old_groups)==[g['key'] for g in snapshot['groups']]:
                    result['state_patch']={**snapshot,'groups':[g for g in snapshot['groups'] if g!=old_groups[g['key']]]}
                    return result
            result['state']=snapshot
            return result

    def undo(self,payload):
        with self.lock:
            log=self.log()
            if payload.get('revision')!=log['revision']:raise Conflict('记录已更新，已刷新；请重试撤销。')
            _,active=self.derived(log)
            if not active:raise ValueError('当前没有可撤销的标记。')
            log['events'].append({'id':str(uuid.uuid4()),'kind':'undo','actor':'user',
                'created_at':now(),'undoes':active[-1]['id']})
            log['revision']+=1;log['updated_at']=now();atomic_json(self.log_path,log)
            return {'state':self.publish(),'undone':active[-1]['id']}

class Conflict(Exception):pass

class Handler(BaseHTTPRequestHandler):
    server_version='LocalReview/1'
    def json_response(self,code,value):
        data=json.dumps(value,ensure_ascii=False).encode('utf-8')
        accepts_gzip=any(item.strip().lower()=='gzip' for item in self.headers.get('Accept-Encoding','').split(','))
        compressed=len(data)>65536 and accepts_gzip
        if compressed:data=gzip.compress(data,compresslevel=1)
        self.send_response(code);self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store');self.send_header('Vary','Accept-Encoding')
        if compressed:self.send_header('Content-Encoding','gzip')
        self.send_header('Content-Length',str(len(data)));self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
    def send_file(self,path):
        size=path.stat().st_size;start=0;end=size-1;partial=False
        if self.headers.get('Range'):
            import re
            m=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers['Range'])
            if not m:return self.json_response(416,{'error':'无法读取指定视频范围。'})
            start=int(m[1]);end=min(int(m[2]) if m[2] else end,end);partial=True
            if start>end:return self.json_response(416,{'error':'指定范围超出文件长度。'})
        self.send_response(206 if partial else 200)
        self.send_header('Content-Type',mimetypes.guess_type(str(path))[0] or 'application/octet-stream')
        self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(end-start+1))
        if partial:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
        try:
            with path.open('rb') as f:
                f.seek(start);left=end-start+1
                while left:
                    chunk=f.read(min(65536,left))
                    if not chunk:break
                    self.wfile.write(chunk);left-=len(chunk)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
    def do_GET(self):
        route=urlparse(self.path).path
        if route=='/api/state':return self.json_response(200,self.server.store.state())
        if route=='/api/version':return self.json_response(200,{'version':self.server.store.version()})
        if route=='/health':return self.json_response(200,{'ok':True,'app':'realism-review','project':str(PROJECT)})
        if route=='/favicon.ico':
            self.send_response(204);self.end_headers();return
        if route=='/api/export':return self.send_file(self.server.store.data/'素材有效判定.json')
        if route.startswith('/media/'):
            path=self.server.store.media.get(route[len('/media/'):])
            if path and path.is_file():return self.send_file(path)
            return self.json_response(404,{'error':'素材不存在。'})
        static={'/':'index.html','/app.js':'app.js','/style.css':'style.css'}
        if route in static:return self.send_file(APP/static[route])
        return self.json_response(404,{'error':'页面不存在。'})
    def do_POST(self):
        host=self.headers.get('Host','');origin=self.headers.get('Origin')
        if host not in {f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}:
            return self.json_response(403,{'error':'请求地址不正确。'})
        if origin and origin not in {f'http://127.0.0.1:{self.server.server_port}',f'http://localhost:{self.server.server_port}'}:
            return self.json_response(403,{'error':'仅允许本地标记页面保存。'})
        if self.headers.get('X-Review-Token')!=self.server.store.token:return self.json_response(403,{'error':'会话已失效，请刷新。'})
        try:
            length=int(self.headers.get('Content-Length',0))
            if not 0<length<1000000:raise ValueError('保存内容为空或过大。')
            payload=json.loads(self.rfile.read(length))
            route=urlparse(self.path).path
            if route=='/api/label':return self.json_response(200,self.server.store.apply(payload))
            if route=='/api/rank':return self.json_response(200,self.server.store.apply_rank(payload))
            if route=='/api/merge':return self.json_response(200,self.server.store.apply_merge(payload))
            if route=='/api/undo':return self.json_response(200,self.server.store.undo(payload))
            return self.json_response(404,{'error':'操作不存在。'})
        except Conflict as e:return self.json_response(409,{'error':str(e),'state':self.server.store.state()})
        except (ValueError,KeyError,FileNotFoundError) as e:return self.json_response(400,{'error':str(e)})
        except Exception as e:return self.json_response(500,{'error':'保存未完成，请保留选择并重试。'+str(e)})
    def log_message(self,*args):pass

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=0)
    parser.add_argument('--data-dir',type=Path,default=DEFAULT_DATA)
    parser.add_argument('--manifest',type=Path,default=DEFAULT_MANIFEST)
    parser.add_argument('--runtime',type=Path,default=APP/'runtime.json')
    args=parser.parse_args();store=Store(args.data_dir,args.manifest)
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler);server.store=store
    atomic_json(args.runtime,{'url':f'http://127.0.0.1:{server.server_port}/','pid':os.getpid(),
        'data_dir':str(args.data_dir),'started_at':now()})
    server.serve_forever()
if __name__=='__main__':main()
