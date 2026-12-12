"""Studio source corrections; classification remains authoritative in the existing review service."""
import json,urllib.request,urllib.error,subprocess,hashlib,shutil,threading,time,uuid,os,copy,re,math
from asset_storage import ensure_media_reference
from opening_preferences import PositionScores, position_revision, position_score, sync_history, timeline_positions
from usage_records import frozen_records,record_key
from pipeline_core import scene_key,material_usage,scene_usage
from pathlib import Path
from random import choice
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
ROOT=Path(__file__).resolve().parent;SOURCE=ROOT/'src/LongmenPreview.tsx';REVIEW='http://127.0.0.1:9152'
LOCK=threading.RLock();TOKEN=uuid.uuid4().hex
MAPPING=ROOT/'迁移来源.json';HISTORY=ROOT/'素材纠正历史';HISTORY.mkdir(exist_ok=True)
DISCARDS=ROOT.parent/'11-素材使用账本/丢弃素材.json'
SLIP_USAGE=DISCARDS.with_name('素材滑移占用.json')


def slip_usage():
    return json.loads(SLIP_USAGE.read_bytes()) if SLIP_USAGE.exists() else {}


def merge_source_intervals(intervals):
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1] + 1e-6:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged

def discard_registry():
    return json.loads(DISCARDS.read_text(encoding='utf-8')) if DISCARDS.exists() else {'revision':0,'entries':{}}

def is_discarded(path):
    return bool(path) and str(Path(path).resolve()).casefold() in discard_registry()['entries']
CURRENT_PROJECT=threading.local()
PROJECTS={"LongmenTrial01":ROOT/"src/LongmenPreview.tsx","LongmenTrial02":ROOT/"src/LongmenTrial02.tsx"}
PROJECTS.update({p.stem:p for p in (ROOT/'src').glob('LongmenTrial*.tsx') if p.stem.removeprefix('LongmenTrial').isdigit()})
def get_source():return getattr(CURRENT_PROJECT,"source",SOURCE)
def select_project(url):
    from urllib.parse import urlparse,parse_qs
    project=parse_qs(urlparse(url).query).get("project",["LongmenTrial01"])[0]
    if project not in PROJECTS or not PROJECTS[project].exists():raise ValueError("当前合成未接入素材工具")
    CURRENT_PROJECT.source=PROJECTS[project];return project

def request(path,payload=None,token=None):
    headers={'Content-Type':'application/json'}
    if token:headers['X-Review-Token']=token
    review_url = REVIEW
    try:
        runtime = json.loads((ROOT.parent/'08-批量标记工具/runtime.json').read_text(encoding='utf-8'))
        local_url = runtime.get('url', '')
        if re.fullmatch(r'http://127\.0\.0\.1:\d{1,5}/', local_url):
            review_url = local_url.rstrip('/')
    except (OSError, ValueError):
        pass
    req=urllib.request.Request(review_url+path,data=json.dumps(payload).encode() if payload is not None else None,headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=30) as res:return json.load(res)
    except urllib.error.HTTPError as e:raise ValueError(json.load(e).get('error','分类服务请求失败'))
TOOLS=json.loads((ROOT/'bridge-tools.json').read_text(encoding='utf-8')) if (ROOT/'bridge-tools.json').is_file() else {'node':shutil.which('node') or 'node','ffprobe':shutil.which('ffprobe') or 'ffprobe'}
AST_CACHE={};AST_LOCK=threading.RLock();DURATION_CACHE={};DURATION_LOCK=threading.RLock()
def _inspect_cached(copy_result=True):
    fingerprint=(str(get_source().resolve()),hashlib.sha256(get_source().read_bytes()).hexdigest())
    with AST_LOCK:
        if fingerprint not in AST_CACHE:
            for key in list(AST_CACHE):
                if key[0]==fingerprint[0]:del AST_CACHE[key]
            AST_CACHE[fingerprint]=json.loads(subprocess.check_output([TOOLS['node'],str(ROOT/'clip-source.cjs'),str(get_source())],cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW))
        return copy.deepcopy(AST_CACHE[fingerprint]) if copy_result else AST_CACHE[fingerprint]

def inspect():
    return _inspect_cached(copy_result=True)

_DEFAULT_INSPECT=inspect

def _inspect_readonly():
    if inspect is not _DEFAULT_INSPECT:
        return inspect()
    return _inspect_cached(copy_result=False)

def fast_source_changes(timeline,changes):
    source=get_source().read_bytes().decode('utf-8')
    if hashlib.sha256(source.encode('utf-8')).hexdigest()!=timeline['hash']:raise ValueError('时间线已更新，请再拖一次')
    # TypeScript positions count UTF-16 code units; retain CRLF and non-BMP text exactly.
    utf16=source.encode('utf-16-le')
    position=lambda n:len(utf16[:n*2].decode('utf-16-le'))
    edits=[]
    for clip in timeline['clips']:
        change=next((x for x in changes if x['src']==clip['src'] and x['from']==clip['from']),None)
        if not change:continue
        values={'src':'src={staticFile('+json.dumps(change['newSrc'],ensure_ascii=False)+')}',
                'name':'name={'+json.dumps(change['name'],ensure_ascii=False)+'}',
                'trimBefore':'trimBefore={'+str(change['trim'])+'}'}
        for key,field in (('from','newFrom'),('durationInFrames','duration')):
            if field in change:values[key]=key+'={'+str(change[field])+'}'
        for key,text in values.items():
            attr=clip['attrs'].get(key)
            if attr:edits.append((position(attr['start']),position(attr['end']),text))
            elif key in ('trimBefore','from'):edits.append((position(clip['end']-2),position(clip['end']-2),' '+text+' '))
    expected=sum(3+int('newFrom' in change)+int('duration' in change) for change in changes)
    if len(edits)!=expected:raise ValueError('镜头属性已变化，请刷新')
    for start,end,text in sorted(edits,reverse=True):source=source[:start]+text+source[end:]
    return {'source':source,'hash':hashlib.sha256(source.encode('utf-8')).hexdigest()}

def mapping():return json.loads(MAPPING.read_text(encoding='utf-8'))
def find_group(state,path):return next((g for g in state['groups'] if any(m['path'].casefold()==path.casefold() for m in g['members'])),None)
def source_for(src):
    meta=mapping()
    return meta.get('asset_sources',{}).get(src) or next((p for p,n in meta['assets'].items() if 'assets/'+n==src),None)
def duration(path):
    stat=Path(path).stat();key=(str(Path(path).resolve()),stat.st_size,stat.st_mtime_ns)
    with DURATION_LOCK:
        if key not in DURATION_CACHE:
            data=subprocess.check_output([TOOLS['ffprobe'],'-v','error','-show_entries','format=duration','-of','json',path],creationflags=subprocess.CREATE_NO_WINDOW)
            DURATION_CACHE[key]=float(json.loads(data)['format']['duration'])
        return DURATION_CACHE[key]

def warm_timeline():
    try:
        for clip in inspect()['clips']:duration(str(ROOT/'public'/clip['src']))
    except Exception:pass

def live_usage_intervals(ignore_current_froms=(),ignore_projects=(),target_paths=None):
    """Reserve only live used source ranges; retain future published snapshots too."""
    by_path={};meta=mapping();lookup={('assets/'+name):path for path,name in meta['assets'].items()};lookup.update(meta.get('asset_sources',{}))
    target_set={str(p).casefold() for p in target_paths} if target_paths is not None else None
    previous=getattr(CURRENT_PROJECT,'source',None);live_keys=set()
    try:
        for project,path in PROJECTS.items():
            if project in ignore_projects:continue
            if not path.exists():continue
            CURRENT_PROJECT.source=path
            for clip in _inspect_readonly()['clips']:
                original=lookup.get(clip['src'])
                if not original:continue
                orig_cf=original.casefold()
                if target_set is not None and orig_cf not in target_set:continue
                if path==(previous or SOURCE) and clip['from'] in ignore_current_froms:continue
                rate=clip['attrs'].get('playbackRate',{}).get('value') or 1
                start=clip['trim']/30;end=start+clip['duration']/30*rate
                by_path.setdefault(orig_cf,[]).append((start,end))
                live_keys.add((project,orig_cf,round(start,4),round(end,4)))
        frozen_dir=LEDGER_DIR/'锁定快照'
        if frozen_dir.exists():
            for record in frozen_records(frozen_dir):
                orig_cf=record['original_path'].casefold()
                if target_set is not None and orig_cf not in target_set:continue
                key=(record['project'],orig_cf,round(record['source_in_seconds'],4),round(record['source_out_seconds'],4))
                if key in live_keys:continue
                by_path.setdefault(orig_cf,[]).append((record['source_in_seconds'],record['source_out_seconds']))
    finally:
        if previous is None:
            if hasattr(CURRENT_PROJECT,'source'):del CURRENT_PROJECT.source
        else:CURRENT_PROJECT.source=previous
    for key, record in slip_usage().items():
        if target_set is not None and key not in target_set:continue
        by_path.setdefault(key, []).extend(tuple(interval) for interval in record['intervals'])
    return by_path


HEAD_EXCLUSION_CACHE={}
def source_head_seconds(path):
    stat=Path(path).stat();key=(str(path),stat.st_size,stat.st_mtime_ns)
    if key not in HEAD_EXCLUSION_CACHE:
        data=json.loads(subprocess.check_output([TOOLS['ffprobe'],'-v','error','-select_streams','v:0','-show_entries','stream=avg_frame_rate','-of','json',str(path)],creationflags=subprocess.CREATE_NO_WINDOW))
        from fractions import Fraction
        fps=float(Fraction(data['streams'][0]['avg_frame_rate']))
        if fps<=0:raise ValueError('无法识别素材帧率')
        HEAD_EXCLUSION_CACHE[key]=10/fps
    return HEAD_EXCLUSION_CACHE[key]

def unused_windows(path,occupied):
    if is_discarded(path):return []
    length=duration(path);merged=[]
    for start,end in sorted([(0,source_head_seconds(path))]+occupied.get(path.casefold(),[])):
        start=max(0,start);end=min(length,end)
        if end<=start:continue
        if merged and start<=merged[-1][1]+0.000001:merged[-1][1]=max(merged[-1][1],end)
        else:merged.append([start,end])
    windows=[];cursor=0
    for start,end in merged:
        if start>cursor:windows.append([cursor,start])
        cursor=max(cursor,end)
    if cursor<length:windows.append([cursor,length])
    return windows


def eligible_video(member):
    return (
        member['effective'] == 'A' and member['human']
        and not member['source_changed'] and not member['cg_suspicion']
        and (member.get('aspect') or {}).get('aspect_bucket') == '9:16'
    )


def available_clip(group, frames, occupied):
    members = sorted(
        (member for member in group['members'] if eligible_video(member)),
        key=lambda member: material_usage(member, occupied),
    )
    for member in members:
        try:
            windows = unused_windows(member['path'], occupied)
        except (OSError, subprocess.CalledProcessError, ValueError, KeyError):
            continue
        for start, end in windows:
            trim = math.ceil(start * 30 - 0.000001)
            if (trim + frames) / 30 <= end + 0.000001:
                return member, trim, end
    return None


def context(src):
    timeline=inspect();state=request('/api/state');path=source_for(src)
    group=find_group(state,path or '')
    if not group:raise ValueError('当前镜头未找到素材库映射，暂不允许批量归类')
    paths={m['path'].casefold() for m in group['members']}
    affected=[c for c in timeline['clips'] if (source_for(c['src']) or '').casefold() in paths]
    used={(source_for(c['src']) or '').casefold() for c in timeline['clips']}
    used_keys={scene_key(g) for g in state['groups'] if any(m['path'].casefold() in used for m in g['members'])}
    used_keys.add(scene_key(group))
    rank=group.get('ranking') or {};scene=rank.get('scene_type');pool=[]
    for g in state['groups']:
        if scene_key(g) in used_keys:continue
        gr=g.get('ranking') or {}
        if any(eligible_video(member) for member in g['members']):
            pool.append((int(gr.get('scene_type')==scene), float(gr.get('score') or 0), g))
    occupied=live_usage_intervals();candidates=[];required=max(c['duration'] for c in affected)
    for _,_,g in sorted(pool,key=lambda item:(-item[0],scene_usage(item[2],occupied),-item[1])):
        if scene_key(g) in used_keys:continue
        clip = available_clip(g, required, occupied)
        if clip is None:continue
        m, trim, end = clip
        window = [trim / 30, end]
        used_keys.add(scene_key(g))
        candidates.append({'id':m['id'],'group':g['id'],'path':m['path'],'name':m['name'],'video':REVIEW+m['video'],'scene':(g.get('ranking') or {}).get('scene_type',''),'score':(g.get('ranking') or {}).get('score'),'image':REVIEW+g['image'],'trim_before':trim,'available_source_range':window,'previously_used':bool(occupied.get(m['path'].casefold()))})
        if len(candidates)>=6:break
    positions=PositionScores(timeline_positions(ROOT,mapping()),state['groups'])
    return {'token':TOKEN,'hash':timeline['hash'],'revision':state['revision'],'merge_revision':state['merge_revision'],'src':src,'group':group['id'],'group_key':group['key'],'group_count':len(group['members']),'discarded':is_discarded(path),'original_ids':group.get('original_ids',[group['id']]),'affected':[{'name':c['name'],'from':c['from']} for c in affected],'candidates':candidates,
            'score':rank.get('score'),'timeline_score':positions.scores.get(group['key']),
            'timeline_score_count':positions.counts[group['key']],
            'can_score':any(m['effective']=='A' for m in group['members'])}

def score_material(payload):
    score=payload['score']
    if type(score) not in (int,float) or not 0<=score<=100:
        raise ValueError('评分须在 0–100 之间')
    src=payload['src']
    with LOCK:
        if not any(clip['src']==src for clip in inspect()['clips']):
            raise ValueError('该素材已离开时间线，请重新选择镜头')
        state=request('/api/state')
        group=find_group(state,source_for(src) or '')
        if not group or group['key']!=payload['group_key']:
            raise ValueError('素材分组已变化，请重新加载面板')
        if (group.get('ranking') or {}).get('score')==score:
            return {'score':score}
        request('/api/rank',{'groups':group.get('original_keys',[group['key']]),
                             'score':score,'revision':state['revision'],
                             'rank_revision':state['rank_revision']},state['token'])
        return {'score':score}

def discard_material(payload):
    with LOCK:
        c=context(payload['src'])
        if any(c[k]!=payload.get(k) for k in ('hash','revision','merge_revision')):raise ValueError('工程或分类已更新，请重试')
        scope=payload.get('scope','asset')
        if scope not in ('asset','group'):raise ValueError('丢弃范围无效')
        state=request('/api/state');original=source_for(payload['src']);group=find_group(state,original)
        paths=[m['path'] for m in group['members']] if scope=='group' else [original]
        keys={str(Path(path).resolve()).casefold() for path in paths}
        timeline=inspect();affected=[clip for clip in timeline['clips'] if str(Path(source_for(clip['src']) or ROOT/'public'/clip['src']).resolve()).casefold() in keys]
        preferred=next((candidate for candidate in c['candidates'] if candidate['id']==payload.get('candidate')),None)
        candidates=([preferred] if preferred else [])+[candidate for candidate in c['candidates'] if candidate!=preferred]
        if len(candidates)<len(affected):raise ValueError('可用补位场景不足，尚未丢弃素材')
        changes=[];meta=mapping()
        for clip,candidate in zip(affected,candidates):
            dest='discard-replacement-'+candidate['id']+'.mp4';ensure_media_reference(candidate['path'],ROOT/'public/assets'/dest)
            meta.setdefault('asset_sources',{})['assets/'+dest]=candidate['path']
            prefix=clip['name'].split('·')[0].strip()
            changes.append({'src':clip['src'],'from':clip['from'],'newSrc':'assets/'+dest,'trim':candidate['trim_before'],'name':prefix+' · '+candidate['group']+' · 丢弃后补位'})
        result=fast_source_changes(timeline,changes)
        registry=discard_registry()
        for path in paths:
            key=str(Path(path).resolve()).casefold()
            registry['entries'][key]={'path':path,'group':group['id'],'scope':scope,'discarded_at':time.time()}
        registry['revision']+=1
        if hashlib.sha256(get_source().read_bytes()).hexdigest()!=timeline['hash']:raise ValueError('时间线已更新，尚未丢弃素材')
        MAPPING.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
        temp=get_source().with_suffix('.tsx.tmp');temp.write_bytes(result['source'].encode('utf-8'));os.replace(temp,get_source())
        DISCARDS.parent.mkdir(exist_ok=True);temp=DISCARDS.with_suffix('.json.tmp');temp.write_text(json.dumps(registry,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temp,DISCARDS)
        return {'message':f'已丢弃 {len(paths)} 条素材，补位 {len(affected)} 处；后续禁用，原文件保留。'}

def attach_pipeline(payload):
    """Register a whole new batch in one undoable operation; never overwrite edits."""
    import re
    with LOCK:
        artifacts=payload.get('artifacts',[])
        if not artifacts or len(artifacts)>100:raise ValueError('批次项目数量无效')
        names=[item.get('project','') for item in artifacts]
        if len(set(names))!=len(names):raise ValueError('批次中有重复项目编号')
        root_file=ROOT/'src/Root.tsx';root_source=root_file.read_text(encoding='utf-8')
        if '</>' not in root_source:raise ValueError('合成注册格式已变化，未改动工程')
        for item in artifacts:
            name=item['project']
            if not re.fullmatch(r'LongmenTrial\d+',name):raise ValueError('非法项目编号')
            if name in PROJECTS or (ROOT/'src'/f'{name}.tsx').exists():raise ValueError('时间线已存在，保留人工修改：'+name)
            if not isinstance(item.get('duration'),int) or item['duration']<=0:raise ValueError('视频时长无效')
        sources=payload.get('asset_sources',{})
        state=request('/api/state')
        scene_by_path={m['path'].casefold():scene_key(g) for g in state['groups'] for m in g['members']}
        for item in artifacts:
            families=[scene_by_path[path.casefold()] for path in item.get('clip_paths',[]) if path.casefold() in scene_by_path]
            if len(set(families))!=len(families):raise ValueError('同一成片含有同场景变体，请重新选镜：'+item['project'])
        eligible={m['path'].casefold() for g in state['groups'] for m in g['members'] if m['effective']=='A' and m['human'] and not m['source_changed'] and not m['cg_suspicion']}
        for asset,path in sources.items():
            if not asset.startswith('assets/') or '..' in Path(asset).parts:raise ValueError('素材引用无效')
            if is_discarded(path) or path.casefold() not in eligible:raise ValueError('素材已禁用或分类已变化，请重新选镜')
        imports='\n'.join('import {'+item['project']+'} from "./'+item['project']+'";' for item in artifacts)
        if not re.search(r'import\s*\{[^}]*\bComposition\b[^}]*\}\s*from\s*[\'"]remotion[\'"]',root_source):imports='import {Composition} from "remotion";\n'+imports
        nodes='\n'.join('<Composition id="'+item['project']+'" component={'+item['project']+'} durationInFrames={'+str(item['duration'])+'} fps={30} width={1080} height={1920}/>' for item in artifacts)
        index=root_source.rfind('</>');new_root=imports+'\n'+root_source[:index]+nodes+'\n'+root_source[index:]
        meta=mapping();meta.setdefault('asset_sources',{}).update(sources)
        for item in artifacts:
            if item.get('basename'):
                if not re.fullmatch(r'\d{6}-\d{2,}[^<>:"/\\|?*]*',item['basename']):raise ValueError('制片文件名格式无效')
                meta.setdefault('production_names',{})[item['project']]={key:item[key] for key in ('basename','title','delivery_dir')}
                if item.get('subtitle_path'):
                    meta['production_names'][item['project']]['subtitle_path'] = item['subtitle_path']
        MAPPING.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
        for item in artifacts:
            path=ROOT/'src'/f'{item["project"]}.tsx';path.write_text(item['source'],encoding='utf-8');PROJECTS[item['project']]=path
        root_file.write_text(new_root,encoding='utf-8')
        config=LEDGER_DIR/'规则与状态.json';data=json.loads(config.read_text(encoding='utf-8'))
        for name in names:data['projects'][name]='draft'
        config.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        return {'projects':[{'project':name,'url':'http://localhost:9154/'+name} for name in names]}
def reedit_pipeline(payload):
    state=request('/api/state')
    by_path={m['path'].casefold():(g,m) for g in state['groups'] for m in g['members']}
    artifacts=payload['artifacts']
    if len({item['project'] for item in artifacts})!=len(artifacts):raise ValueError('重复工程')
    pending=[]
    for item in artifacts:
        path=PROJECTS.get(item['project'])
        if not path or not path.is_file():raise ValueError('工程不存在')
        source=path.read_bytes().decode('utf-8')
        if hashlib.sha256(source.encode('utf-8')).hexdigest()!=item['before_hash']:
            raise ValueError('工程正在修改，请重新生成重剪计划')
        families=[]
        for original in item['clip_paths']:
            group,member=by_path[original.casefold()]
            if member['effective']!='A' or not member['human'] or member['source_changed'] or member['cg_suspicion'] or is_discarded(original):
                raise ValueError('选中素材已不可用，请重新选镜')
            families.append(scene_key(group))
        if len(set(families))!=len(families):raise ValueError('同一片出现重复场景')
        pattern=r'(<Track\s+name="画面镜头"\s*>).*?(</Track>)'
        rewritten,count=re.subn(pattern,lambda match:match[1]+'\n'+item['picture_nodes']+'\n'+match[2],source,count=1,flags=re.S)
        if count!=1:raise ValueError('画面轨道结构已变化，请核对工程')
        pending.append((path,source,rewritten))
    if any(path.read_bytes().decode('utf-8')!=source for path,source,_ in pending):raise ValueError('工程正在修改，请重试')
    meta=mapping();meta.setdefault('asset_sources',{}).update(payload['asset_sources'])
    MAPPING.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    completed=[]
    try:
        for path,source,rewritten in pending:
            temporary=path.with_suffix('.reedit.tmp')
            temporary.write_bytes(rewritten.encode('utf-8'));os.replace(temporary,path)
            completed.append((path,source))
    except Exception:
        for path,source in completed:path.write_bytes(source.encode('utf-8'))
        raise
    return {'projects':[item['project'] for item in artifacts]}

def replace(payload):
    with LOCK:
        c=context(payload['src'])
        category=payload.get('category','C')
        if category not in ('B','C'):raise ValueError('请选择待定或CG感')
        category_name={'B':'待定','C':'CG感'}[category]
        for key in ('hash','revision','merge_revision'):
            if c[key]!=payload.get(key):raise ValueError('时间线或分类已更新，请重新加载候选后再操作')
        candidate=next((x for x in c['candidates'] if x['id']==payload.get('candidate')),None)
        if not candidate:raise ValueError('补位素材已失效，请重新选择')
        # Recheck the candidate and source set against live classification before committing.
        state=request('/api/state');oldgroup=find_group(state,source_for(payload['src']));paths={m['path'].casefold() for m in oldgroup['members']}
        clips=inspect()['clips'];affected=[x for x in clips if (source_for(x['src']) or '').casefold() in paths]
        affected.sort(key=lambda x:(x['from']!=payload.get('from'),x['from']))
        available=[candidate]+[x for x in c['candidates'] if x['id']!=candidate['id']]
        if len(available)<len(affected):raise ValueError('不重复的补位场景不足，暂不修改分类或时间线')
        ident=uuid.uuid4().hex;changes=[];replacements=[]
        for clip,choice in zip(affected,available):
            dest='replacement-'+choice['id']+'.mp4';ensure_media_reference(choice['path'],ROOT/'public/assets'/dest)
            changes.append({'src':clip['src'],'from':clip['from'],'newSrc':'assets/'+dest,'label':choice['group'],'trim':choice['trim_before']})
            replacements.append({'from':clip['from'],'candidate':choice,'dest':dest})
        result=json.loads(subprocess.check_output([TOOLS['node'],str(ROOT/'clip-source.cjs'),str(get_source()),'replace'],input=json.dumps({'hash':c['hash'],'changes':changes}).encode(),cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW))
        before=get_source().read_bytes();backup=HISTORY/(ident+'.tsx');backup.write_bytes(before)
        if hashlib.sha256(get_source().read_bytes()).hexdigest()!=c['hash']:raise ValueError('时间线已更新，请重试')
        label=request('/api/label',{'revision':c['revision'],'category':category,'groups':oldgroup.get('original_keys',[oldgroup['key']]),'assets':[m['id'] for m in oldgroup['members']],'reason':'Studio预览人工判定'+category_name+'；整组暂不用于成片并补位'},state['token'])
        record={'id':ident,'before_hash':c['hash'],'after_hash':result['hash'],'source':payload['src'],'group':c['group'],'count':c['group_count'],'replacement':candidate,'classification_revision':label['state']['revision'],'status':'classified','backup':str(backup),'created_at':time.time()}
        log=HISTORY/(ident+'.json');log.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
        # If a concurrent native Studio edit occurs, keep it and report the classification-only result.
        if hashlib.sha256(get_source().read_bytes()).hexdigest()!=c['hash']:
            raise ValueError('整组已完成分类；期间时间线发生修改，未覆盖。请重新加载后补位。记录：'+ident)
        meta=mapping()
        for replacement in replacements:
            meta.setdefault('asset_sources',{})['assets/'+replacement['dest']]=replacement['candidate']['path']
            meta['assets'].setdefault(replacement['candidate']['path'],replacement['dest'])
        MAPPING.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
        temp=get_source().with_suffix('.tsx.tmp');temp.write_bytes(result['source'].encode('utf-8'));os.replace(temp,get_source())
        record['status']='complete';record['replacements']=replacements;log.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
        return {'message':f"已将 {c['group_count']} 条归入{category_name}，补位 {len(affected)} 处镜头；时长、字幕和配乐保留。",'id':ident}
def swap_shots(payload):
    with LOCK:
        timeline=inspect()
        if timeline['hash']!=payload.get('hash'):raise ValueError('时间线已更新，请再拖一次')
        a=next((c for c in timeline['clips'] if c['from']==payload.get('source_from')),None)
        z=next((c for c in timeline['clips'] if c['from']==payload.get('target_from')),None)
        if not a or not z or a is z:raise ValueError('请选择两个不同镜头')
        if (a['attrs'].get('playbackRate',{}).get('value') or 1)!=(z['attrs'].get('playbackRate',{}).get('value') or 1):
            raise ValueError('两个镜头的播放速度不同，请先设为相同速度再互换')
        from swap_timing import plan_swap
        ordered=sorted(timeline['clips'],key=lambda clip:clip['from'])
        slots=[ordered.index(a),ordered.index(z)]
        affected={i for slot in slots for i in (slot-1,slot,slot+1) if 0<=i<len(ordered)}
        paths={clip['src']:source_for(clip['src']) or str(ROOT/'public'/clip['src']) for clip in ordered}
        target_paths={paths[ordered[i]['src']] for i in affected}
        occupied=live_usage_intervals(ignore_current_froms=tuple(ordered[i]['from'] for i in affected),target_paths=target_paths)
        if any(is_discarded(paths[clip['src']]) for clip in (a,z)):
            raise ValueError('该素材已丢弃，不能再次使用；可通过编辑菜单撤销丢弃')
        assignments=plan_swap(ordered,a['from'],z['from'],paths,occupied,unused_windows)
        changes=[]
        for target,(chosen,start,length,trim) in zip(ordered,assignments):
            if target is chosen and start==target['from'] and length==target['duration'] and trim==target['trim']:continue
            number=target['name'].split('·')[0].strip();tail='·'.join(chosen['name'].split('·')[1:]).strip()
            changes.append({'src':target['src'],'from':target['from'],'newSrc':chosen['src'],'trim':trim,
                            'name':number+' · '+tail,'newFrom':start,'duration':length})
        adjusted=any(start!=target['from'] or length!=target['duration'] for target,(_,start,length,_) in zip(ordered,assignments))
        result=fast_source_changes(timeline,changes)
        ident=uuid.uuid4().hex;backup=HISTORY/(ident+'.tsx');backup.write_bytes(get_source().read_bytes())
        if hashlib.sha256(get_source().read_bytes()).hexdigest()!=timeline['hash']:raise ValueError('时间线已更新，请再拖一次')
        record={'id':ident,'status':'complete','kind':'timeline_only','operation':'swap','froms':[a['from'],z['from']],'before_hash':timeline['hash'],'after_hash':result['hash'],'backup':str(backup),'created_at':time.time()}
        (HISTORY/(ident+'.json')).write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
        temp=get_source().with_suffix('.tsx.tmp');temp.write_bytes(result['source'].encode('utf-8'));os.replace(temp,get_source())
        SWAP_CACHE[result['hash']]={'id':ident,'message':'两处镜头已互换，时长、字幕和配乐保持不变。'}
        return {'message':'镜头已互换，相邻切点已微调。' if adjusted else '两处镜头已互换。','id':ident}

def slip_shot(payload):
    frames = payload.get('frames')
    if type(frames) is not int or frames < 1:
        raise ValueError('请输入大于 0 的整数帧数')
    timeline = inspect()
    if payload.get('hash') != timeline['hash']:
        raise ValueError('时间线已更新，请再点一次')
    clip = next((c for c in timeline['clips'] if (c['src'], c['from']) ==
                 (payload.get('src'), payload.get('from'))), None)
    if clip is None:
        raise ValueError('播放头所在镜头已变化')
    source = source_for(clip['src'])
    if not source or not Path(source).is_file() or is_discarded(source):
        raise ValueError('原素材不可用')
    original_trim = clip['trim']
    new_trim = original_trim + frames
    rate = clip['attrs'].get('playbackRate', {}).get('value') or 1
    if not isinstance(rate, (int, float)) or rate <= 0:
        raise ValueError('该镜头的播放速度不支持滑移')
    old_end = (original_trim + clip['duration'] * rate) / 30
    new_end = (new_trim + clip['duration'] * rate) / 30
    length = duration(source)
    if new_end > length + 1e-6:
        raise ValueError('素材剩余长度不足，请缩小滑移帧数')
    if new_trim / 30 < source_head_seconds(source) - 1e-6:
        raise ValueError('滑移后的镜头仍落在源素材前 10 帧内，请增大滑移帧数')
    key = source.casefold()
    # Only the newly traversed range can conflict with this shot's own earlier slips.
    occupied = live_usage_intervals().get(key, [])
    if any(min(end, new_end) - max(start, old_end) > 1e-6 for start, end in occupied):
        raise ValueError('滑移会碰到已占用的素材区间，请缩小滑移帧数')
    result = fast_source_changes(timeline, [{
        'src': clip['src'], 'from': clip['from'], 'newSrc': clip['src'],
        'name': clip['name'], 'trim': new_trim,
    }])
    registry = slip_usage()
    previous = registry.get(key, {}).get('intervals', [])
    registry[key] = {
        'original_path': source, 'duration_seconds': length,
        'intervals': merge_source_intervals([*previous, [original_trim / 30, new_end]]),
    }

    source_file = get_source()
    old_registry = SLIP_USAGE.read_bytes() if SLIP_USAGE.exists() else None
    registry_temp = SLIP_USAGE.with_suffix('.slip.tmp')
    source_temp = source_file.with_suffix('.slip.tmp')
    try:
        registry_temp.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding='utf-8')
        source_temp.write_bytes(result['source'].encode('utf-8'))
        if hashlib.sha256(source_file.read_bytes()).hexdigest() != timeline['hash']:
            raise ValueError('时间线已更新，请再点一次')
        os.replace(registry_temp, SLIP_USAGE)
        try:
            os.replace(source_temp, source_file)
        except OSError:
            if old_registry is None:
                SLIP_USAGE.unlink(missing_ok=True)
            else:
                registry_temp.write_bytes(old_registry)
                os.replace(registry_temp, SLIP_USAGE)
            raise
    finally:
        registry_temp.unlink(missing_ok=True)
        source_temp.unlink(missing_ok=True)
    return {'hash': result['hash'], 'trim': new_trim}


def replace_shot(payload):
    """Replace one timeline occurrence without changing any library labels."""
    with LOCK:
        c=context(payload['src'])
        if any(c[k]!=payload.get(k) for k in ('hash','revision','merge_revision')):raise ValueError('分类或时间线已更新，请重新加载')
        eligible=c['candidates']
        if 'candidate' in payload:
            candidate=next((item for item in eligible if item['id']==payload['candidate']),None)
        else:
            if not eligible:raise ValueError('没有符合当前镜头时长和比例的备用素材')
            candidate=choice(eligible)
        clip=next((x for x in inspect()['clips'] if x['src']==payload['src'] and x['from']==payload.get('from')),None)
        if not candidate or not clip:raise ValueError('候选或镜头已失效')
        ident=uuid.uuid4().hex;dest='replacement-'+candidate['id']+'.mp4'
        ensure_media_reference(candidate['path'],ROOT/'public/assets'/dest)
        change={'src':clip['src'],'from':clip['from'],'newSrc':'assets/'+dest,'label':candidate['group'],'trim':candidate['trim_before']}
        result=json.loads(subprocess.check_output([TOOLS['node'],str(ROOT/'clip-source.cjs'),str(get_source()),'replace'],input=json.dumps({'hash':c['hash'],'changes':[change]}).encode(),cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW))
        backup=HISTORY/(ident+'.tsx');backup.write_bytes(get_source().read_bytes())
        if hashlib.sha256(get_source().read_bytes()).hexdigest()!=c['hash']:raise ValueError('时间线已更新，请重试')
        meta=mapping();meta.setdefault('asset_sources',{})['assets/'+dest]=candidate['path'];meta['assets'].setdefault(candidate['path'],dest)
        MAPPING.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
        record={'id':ident,'status':'complete','kind':'timeline_only','source':payload['src'],'from':clip['from'],'replacement':candidate,'before_hash':c['hash'],'after_hash':result['hash'],'backup':str(backup),'created_at':time.time()}
        (HISTORY/(ident+'.json')).write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
        temp=get_source().with_suffix('.tsx.tmp');temp.write_bytes(result['source'].encode('utf-8'));os.replace(temp,get_source())
        return {'message':'当前镜头已换成不同场景，素材分类保持原样。','id':ident}
def label_realistic(payload):
    with LOCK:
        category=payload.get('category','A')
        if category not in ('A','D'):raise ValueError('请选择实拍感或长镜头')
        label={'A':'实拍感','D':'长镜头'}[category]
        c=context(payload['src'])
        if any(c[k]!=payload.get(k) for k in ('hash','revision','merge_revision')):raise ValueError('分类或时间线已更新，请重新加载')
        state=request('/api/state');g=find_group(state,source_for(payload['src']))
        ident=uuid.uuid4().hex;backup=HISTORY/(ident+'.tsx');backup.write_bytes(get_source().read_bytes())
        result=request('/api/label',{'revision':c['revision'],'category':category,'groups':g.get('original_keys',[g['key']]),'assets':[m['id'] for m in g['members']],'reason':'Studio预览人工快捷纠正为'+label},state['token'])
        record={'id':ident,'status':'complete','before_hash':c['hash'],'after_hash':c['hash'],'backup':str(backup),'classification_revision':result['state']['revision'],'category':category,'count':c['group_count'],'created_at':time.time()}
        (HISTORY/(ident+'.json')).write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
        return {'message':f"已将 {c['group_count']} 条归入{label}，当前镜头保留。",'id':ident}
def undo(payload):
    with LOCK:
        ident=payload.get('id','')
        if len(ident)!=32 or any(c not in '0123456789abcdef' for c in ident):raise ValueError('撤销记录无效')
        log=HISTORY/(ident+'.json');record=json.loads(log.read_text(encoding='utf-8'))
        if record['status']!='complete':raise ValueError('该操作不能整体撤销，请在素材分类页复核')
        if hashlib.sha256(get_source().read_bytes()).hexdigest()!=record['after_hash']:raise ValueError('时间线已继续修改，为保护修改，请在素材分类页纠正并手动调整镜头')
        state=request('/api/state')
        if record.get('kind')=='timeline_only':
            get_source().write_bytes(Path(record['backup']).read_bytes());record['status']='undone';log.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');return {'message':'本次换镜头已撤销，素材分类未改动。'}
        if state['revision']!=record['classification_revision']:raise ValueError('分类记录已继续更新，请到素材分类页纠正，避免撤销其他操作')
        request('/api/undo',{'revision':state['revision']},state['token'])
        get_source().write_bytes(Path(record['backup']).read_bytes())
        record['status']='undone';log.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
        return {'message':'本次归类与补位已撤销。'}
def reveal_source_file(payload):
    src=payload.get('src')
    if not isinstance(src,str) or not any(clip['src']==src for clip in inspect()['clips']):
        raise ValueError('当前时间线没有这个镜头')
    source=source_for(src)
    if not source or not Path(source).is_file():
        raise ValueError('原素材已移动或删除，无法定位')
    explorer=Path(os.environ['SystemRoot'])/'explorer.exe'
    subprocess.Popen([str(explorer),'/select,',str(Path(source).resolve())],creationflags=subprocess.CREATE_NO_WINDOW)
    return {'ok':True}


def timeline_scores(clips, sources, meta):
    state = request('/api/state')
    groups_by_path = {
        member['path'].casefold(): group
        for group in state['groups']
        for member in group['members']
    }
    positions = PositionScores(timeline_positions(ROOT, meta), state['groups'])
    scores = {}
    for src in {clip['src'] for clip in clips}:
        group = groups_by_path.get((sources.get(src) or '').casefold())
        if not group:
            continue
        key = group['key']
        scores[src] = {
            'src': src,
            'group_key': key,
            'score': (group.get('ranking') or {}).get('score'),
            'timeline_score': positions.scores.get(key),
            'timeline_score_count': positions.counts[key],
            'token': TOKEN,
            'can_score': any(member['effective'] == 'A' for member in group['members']),
        }
    return scores


SWAP_CACHE={};SWAP_CACHE_MTIME=None
def last_swap_for(after_hash):
    global SWAP_CACHE_MTIME
    if after_hash in SWAP_CACHE:return SWAP_CACHE[after_hash]
    mtime=HISTORY.stat().st_mtime_ns if HISTORY.exists() else None
    if mtime!=SWAP_CACHE_MTIME:
        for p in sorted(HISTORY.glob('*.json'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
            if p.name=='global-history.json':continue
            try:record=json.loads(p.read_text(encoding='utf-8'))
            except (OSError,ValueError):continue
            if record.get('operation')=='swap' and record.get('status')=='complete' and record.get('after_hash'):
                SWAP_CACHE.setdefault(record['after_hash'],{'id':record['id'],'message':'两处镜头已互换，时长、字幕和配乐保持不变。'})
        SWAP_CACHE_MTIME=mtime
    return SWAP_CACHE.get(after_hash)

def timeline_state(include_scores=False):
    data=inspect();data['token']=TOKEN;data['last_swap']=None;data['project']=next((k for k,v in PROJECTS.items() if v==get_source()),'LongmenTrial01')
    data['position_revision']=position_revision(ROOT)
    clips=sorted(data['clips'],key=lambda clip:clip['from'])
    meta=mapping()
    sources={'assets/'+name:path for path,name in meta['assets'].items()}
    sources.update(meta.get('asset_sources',{}))
    for slot,clip in enumerate(clips,1):
        source=sources.get(clip['src'])
        clip['source_name']=Path(source).name if source else None
        clip['position_score']=position_score(slot,len(clips))
    if include_scores:
        try:
            data['scores'] = timeline_scores(clips, sources, meta)
        except (OSError, ValueError, RuntimeError):
            # Keep timeline controls usable when the review service is down.
            data['scores'] = None
    data['last_swap']=last_swap_for(data['hash'])
    return data
LEDGER_DIR=ROOT.parent/'11-素材使用账本'
def build_usage_ledger():
    import csv,io
    LEDGER_DIR.mkdir(exist_ok=True)
    config=json.loads((LEDGER_DIR/'规则与状态.json').read_text(encoding='utf-8'))
    state=request('/api/state');path_groups={m['path'].casefold():g for g in state['groups'] for m in g['members']}
    meta=mapping();sources={'assets/'+name:path for path,name in meta['assets'].items()};sources.update(meta.get('asset_sources',{}))
    discarded_entries=discard_registry()['entries']
    records=[];source_assets={};fingerprints={};previous=getattr(CURRENT_PROJECT,'source',None)
    try:
        for project,path in PROJECTS.items():
            if not path.exists():continue
            CURRENT_PROJECT.source=path;timeline=_inspect_readonly();fingerprints[project]=timeline['hash']
            for index,clip in enumerate(timeline['clips'],1):
                original=sources.get(clip['src'])
                if not original:raise ValueError('无法追溯原素材：'+clip['src'])
                orig_cf=original.casefold()
                g=path_groups.get(orig_cf);stat=Path(original).stat();rate=clip['attrs'].get('playbackRate',{}).get('value') or 1
                begin=clip['trim']/30;end=begin+clip['duration']/30*rate
                asset_id=hashlib.sha256(orig_cf.encode('utf-8')).hexdigest()[:20]
                record={'project':project,'status':config['projects'].get(project,'draft'),'shot':index,'shot_name':clip['name'],'asset_id':asset_id,'original_path':original,'source_in_seconds':round(begin,4),'source_out_seconds':round(end,4),'timeline_in_seconds':round(clip['from']/30,4),'timeline_duration_seconds':round(clip['duration']/30,4),'playback_rate':rate,'group_key':g['key'] if g else None,'family_id':g.get('family_id',g['key']) if g else None,'original_group_ids':g.get('original_ids',[g['id']]) if g else [],'source_size':stat.st_size,'source_mtime_ns':stat.st_mtime_ns}
                records.append(record)
                record['discarded']=str(Path(original).resolve()).casefold() in discarded_entries
                a=source_assets.setdefault(asset_id,{'original_path':original,'duration_seconds':duration(original),'intervals':[],'uses':[]})
                a['intervals'].append([begin,end]);a['uses'].append({'project':project,'shot':index,'status':record['status']})
    finally:
        if previous is None:
            if hasattr(CURRENT_PROJECT,'source'):del CURRENT_PROJECT.source
        else:CURRENT_PROJECT.source=previous
    live_count=len(records)
    live_records=list(records)
    frozen_dir=LEDGER_DIR/'锁定快照';frozen_dir.mkdir(exist_ok=True)
    for project,status in config['projects'].items():
        snapshot=frozen_dir/(project+'.json')
        project_records=[x for x in live_records if x['project']==project]
        if status in ('confirmed','rendered','published') and project_records and not snapshot.exists():
            snapshot.write_text(json.dumps({'project':project,'status':status,'records':project_records,'frozen_at':time.time()},ensure_ascii=False,indent=2),encoding='utf-8')
    history=frozen_records(frozen_dir)
    historical_keys={record_key(x) for x in history}
    for record in records:record['scope']='history_and_current' if record_key(record) in historical_keys else 'current'
    live_keys={record_key(x) for x in records}
    for record in history:
        if record_key(record) in live_keys:continue
        record['discarded']=str(Path(record['original_path']).resolve()).casefold() in discarded_entries;records.append(record)
        asset_id=record['asset_id'];a=source_assets.setdefault(asset_id,{'original_path':record['original_path'],'duration_seconds':duration(record['original_path']),'intervals':[],'uses':[]})
        a['intervals'].append([record['source_in_seconds'],record['source_out_seconds']]);a['uses'].append({'project':record['project'],'shot':record['shot'],'status':record['status']})
    for key, record in slip_usage().items():
        asset_id = hashlib.sha256(key.encode('utf-8')).hexdigest()[:20]
        asset = source_assets.setdefault(asset_id, {
            'original_path': record['original_path'], 'duration_seconds': record['duration_seconds'],
            'intervals': [], 'uses': [],
        })
        asset['slip_intervals'] = record['intervals']
        asset['intervals'].extend(record['intervals'])
    for a in source_assets.values():
        merged=merge_source_intervals(a.pop('intervals'))
        remaining=[];cursor=0
        for start,end in merged:
            if start>cursor:remaining.append([round(cursor,4),round(start,4)])
            cursor=max(cursor,end)
        if cursor<a['duration_seconds']:remaining.append([round(cursor,4),round(a['duration_seconds'],4)])
        a['discarded']=str(Path(a['original_path']).resolve()).casefold() in discarded_entries
        if a['discarded']:remaining=[]
        a['used_or_reserved_intervals']=merged;a['remaining_intervals']=remaining;a['used_or_reserved_seconds']=round(sum(y-x for x,y in merged),4)
    conflicts=[];by_asset={}
    for r in records:by_asset.setdefault(r['asset_id'],[]).append(r)
    for group_records in by_asset.values():
        for i,a in enumerate(group_records):
            for z in group_records[i+1:]:
                if a['project']==z['project'] and (a['scope']=='history' or z['scope']=='history'):continue
                if a['scope']=='history' and z['scope']=='history':continue
                start=max(a['source_in_seconds'],z['source_in_seconds']);end=min(a['source_out_seconds'],z['source_out_seconds'])
                if end>start+0.000001:conflicts.append({'asset_id':a['asset_id'],'first':[a['project'],a['shot']],'second':[z['project'],z['shot']],'overlap_seconds':[start,end]})
    data={'schema_version':2,'updated_at':time.time(),'reuse_policy':config['reuse_policy'],'classification_revision':state['revision'],'merge_revision':state['merge_revision'],'project_hashes':fingerprints,'overlap_conflicts':conflicts,'records':records,'assets':source_assets,'counts':{'shots':len(records),'original_assets':len(source_assets),'projects':len({x['project'] for x in records}),'current_shots':live_count,'historical_shots':len(history),'current_projects':len(fingerprints),'historical_projects':len({x['project'] for x in history})},'note':'统一汇总历史已用与当前预占；重复快照按使用记录去重。旧工程删除不释放历史已用区间；剩余时段不代表通过动态质量复核。'}
    for project,path in PROJECTS.items():
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest()!=fingerprints[project]:raise ValueError('时间线正在编辑，稍后重试记账')
    temp=LEDGER_DIR/'素材使用账本.json.tmp';temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temp,LEDGER_DIR/'素材使用账本.json')
    stream=io.StringIO();writer=csv.writer(stream);writer.writerow(['视频','状态','镜头','原素材','相似组','使用起点秒','使用终点秒','成片位置秒','成片时长秒','占用来源'])
    for x in records:writer.writerow([x['project'],x['status'],x['shot'],x['original_path'],x['group_key'],x['source_in_seconds'],x['source_out_seconds'],x['timeline_in_seconds'],x['timeline_duration_seconds'],x['scope']])
    (LEDGER_DIR/'使用明细.csv').write_text(stream.getvalue(),encoding='utf-8-sig',newline='')
    return data

def usage_ledger_watcher():
    signature=None
    while True:
        try:
            paths=list(PROJECTS.values())+[MAPPING,DISCARDS,SLIP_USAGE,LEDGER_DIR/'规则与状态.json']+list((LEDGER_DIR/'锁定快照').glob('*.json'))
            current=tuple((str(p),p.stat().st_mtime_ns,p.stat().st_size) for p in paths if p.exists())
            if current!=signature:build_usage_ledger();signature=current
        except Exception as e:print('Usage ledger pending: '+str(e),flush=True)
        time.sleep(1)
class Handler(BaseHTTPRequestHandler):
    def send(self,code,data):
        self.send_response(code);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store')
        self.send_header('Access-Control-Allow-Origin',self.headers.get('Origin','http://localhost:9154'));self.send_header('Vary','Origin');self.end_headers();self.wfile.write(json.dumps(data,ensure_ascii=False).encode())
    def allowed(self):return self.headers.get('Origin') in (None,'http://localhost:9154','http://127.0.0.1:9154') and self.headers.get('Host') in ('localhost:9155','127.0.0.1:9155')
    def do_OPTIONS(self):
        if not self.allowed():return self.send(403,{'error':'仅允许本地Studio'})
        self.send_response(204);self.send_header('Access-Control-Allow-Origin',self.headers.get('Origin'));self.send_header('Access-Control-Allow-Headers','Content-Type,X-Studio-Token');self.send_header('Access-Control-Allow-Methods','GET,POST,OPTIONS');self.end_headers()
    def do_GET(self):
        if not self.allowed():return self.send(403,{'error':'仅允许本地Studio'})
        try:
            from urllib.parse import urlparse,parse_qs
            u=urlparse(self.path)
            if u.path=='/project-names':return self.send(200,{key:value['basename'] for key,value in mapping().get('production_names',{}).items()})
            if u.path=='/history':
                with LOCK:return self.send(200,EDIT_HISTORY.status())
            select_project(self.path)
            if u.path=='/timeline':return self.send(200,timeline_state(include_scores=parse_qs(u.query).get('scores') == ['1']))
            if u.path=='/context':return self.send(200,context(parse_qs(u.query)['src'][0]))
            return self.send(404,{'error':'不存在'})
        except Exception as e:self.send(400,{'error':str(e)})
    def do_POST(self):
        if not self.allowed() or self.headers.get('X-Studio-Token')!=TOKEN:return self.send(403,{'error':'请重新载入面板'})
        try:
            n=int(self.headers.get('Content-Length',0))
            if not 0<n<(2000000 if self.path.split('?')[0] in ('/pipeline/attach','/pipeline/reedit') else 10000):raise ValueError('请求无效')
            payload=json.loads(self.rfile.read(n))
            from urllib.parse import urlparse
            route=urlparse(self.path).path
            if route=='/history/undo':return self.send(200,EDIT_HISTORY.step('undo',payload))
            if route=='/history/redo':return self.send(200,EDIT_HISTORY.step('redo',payload))
            if route=='/pipeline/attach':return self.send(200,EDIT_HISTORY.operation('新增批次',attach_pipeline,payload))
            if route=='/pipeline/reedit':return self.send(200,EDIT_HISTORY.operation('重剪指定工程',reedit_pipeline,payload))
            if route=='/shorten-shots':
                import shot_pacing,sys
                return self.send(200,EDIT_HISTORY.operation('整批缩短长镜头',lambda data:shot_pacing.shorten_shots(sys.modules[__name__],data),payload))
            select_project(self.path)
            if route=='/reveal-source':return self.send(200,reveal_source_file(payload))
            if route=='/score':return self.send(200,score_material(payload))
            if route=='/swap':return self.send(200,EDIT_HISTORY.operation('互换镜头',swap_shots,payload))
            if route=='/slip':return self.send(200,EDIT_HISTORY.operation('素材滑移',slip_shot,payload))
            if route=='/discard':return self.send(200,EDIT_HISTORY.operation('丢弃素材与补位',discard_material,payload))
            if route=='/replace-shot':return self.send(200,EDIT_HISTORY.operation('替换镜头',replace_shot,payload))
            if route=='/label-realistic':return self.send(200,EDIT_HISTORY.operation('归入实拍感',label_realistic,payload,labels=True))
            if route=='/label-long-shot':return self.send(200,EDIT_HISTORY.operation('归入长镜头',label_realistic,{**payload,'category':'D'},labels=True))
            if route=='/undo':
                with LOCK:return self.send(200,EDIT_HISTORY.step('undo',{'version':EDIT_HISTORY.status()['version']}))
            if route!='/replace':return self.send(404,{'error':'不存在'})
            self.send(200,EDIT_HISTORY.operation('分类与补位',replace,payload,labels=True))
        except Exception as e:self.send(409,{'error':str(e)})
    def log_message(self,*args):pass
class BridgeServer(ThreadingHTTPServer):
    allow_reuse_address=False
if __name__=='__main__':
    import sys
    from live_subtitles import watch as watch_subtitles
    from studio_history import StudioHistory
    EDIT_HISTORY=StudioHistory(sys.modules[__name__])
    sync_history(ROOT,EDIT_HISTORY.data,mapping(),refresh_archives=True)
    threading.Thread(target=EDIT_HISTORY.watch,daemon=True).start()
    threading.Thread(target=warm_timeline,daemon=True).start()
    threading.Thread(target=usage_ledger_watcher,daemon=True).start()
    threading.Thread(target=watch_subtitles,args=(sys.modules[__name__],),daemon=True).start()
    print('Studio review bridge: http://127.0.0.1:9155',flush=True);BridgeServer(('127.0.0.1',9155),Handler).serve_forever()
