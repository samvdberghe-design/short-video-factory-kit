import json,re,time,subprocess,concurrent.futures,hashlib,datetime
from pathlib import Path
import review_bridge as b
ROOT=Path(__file__).resolve().parent;JOB=Path(json.loads((ROOT/'当前导出任务.json').read_text(encoding='utf-8'))['job_dir']);status_file=JOB/'导出状态.json'
while True:
 state=json.loads(status_file.read_text(encoding='utf-8'))
 if state['phase']in('done','completed_with_errors','failed'):break
 time.sleep(3)
timeline_fps=state.get('timeline_source_fps',60)
completed=[j for j in state['jobs']if j['state']=='done']
def verify(j):
 r=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate','-of','json',str(JOB/j['output'])],capture_output=True,text=True,encoding='utf-8',check=True);raw=json.loads(r.stdout)
 vs=next(s for s in raw['streams']if s.get('codec_type')=='video');au=next((s for s in raw['streams']if s.get('codec_type')=='audio'),None)
 num,den=map(int,vs['r_frame_rate'].split('/'));fps=num/den;dur=float(raw['format']['duration'])
 v={'codec':vs['codec_name'],'width':int(vs['width']),'height':int(vs['height']),'fps':fps}
 good=v['codec']=='hevc'and v['width']==2160 and v['height']==3840 and abs(fps-60)<.001 and abs(dur-j['duration'])<.12
 return {'project':j['id'],'file':j['output'],'valid':good,'video':v,'duration':dur,'audio':au,'size_bytes':int(raw['format']['size'])}
with concurrent.futures.ThreadPoolExecutor(max_workers=4)as pool:verified=list(pool.map(verify,completed))
(JOB/'导出规格核对.json').write_text(json.dumps(verified,ensure_ascii=False,indent=2),encoding='utf-8');valid={r['project']for r in verified if r['valid']};records=[];meta=b.mapping();lookup={'assets/'+n:p for p,n in meta.get('assets',{}).items()};lookup.update(meta.get('asset_sources',{}));groups=b.request('/api/state')['groups'];path_groups={m['path'].casefold():g for g in groups for m in g['members']};hashes={m['file']:m['sha256']for m in state['snapshot']};config_path=b.LEDGER_DIR/'规则与状态.json';config=json.loads(config_path.read_text(encoding='utf-8'))
for j in completed:
 if j['id']not in valid:continue
 name='LongmenPreview.tsx'if j['id']=='LongmenTrial01'else j['id']+'.tsx';source=JOB/'工程快照/src'/name
 timeline=json.loads(subprocess.check_output([b.TOOLS['node'],str(ROOT/'clip-source.cjs'),str(source)],cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW))
 for i,c in enumerate(timeline['clips'],1):
  original=lookup[c['src']];rate=c['attrs'].get('playbackRate',{}).get('value')or 1;start=c['trim']/timeline_fps;end=start+c['duration']/timeline_fps*rate;g=path_groups.get(original.casefold());records.append({'project':j['id'],'status':'rendered','shot':i,'original_path':original,'source_in_seconds':round(start,6),'source_out_seconds':round(end,6),'timeline_in_seconds':round(c['from']/timeline_fps,6),'timeline_duration_seconds':round(c['duration']/timeline_fps,6),'group_key':g['key']if g else None,'asset_id':hashlib.sha256(original.casefold().encode()).hexdigest()[:20]})
 live=ROOT/'src'/name
 if live.exists()and hashlib.sha256(live.read_bytes()).hexdigest()==hashes[name]:config['projects'][j['id']]='rendered'
snapshot_name='4K60-'+re.sub('[^0-9]','',state['started_at'])[:14]+'.json'
locked=b.LEDGER_DIR/'锁定快照';locked.mkdir(exist_ok=True);(locked/snapshot_name).write_text(json.dumps({'status':'rendered','job_dir':str(JOB),'frozen_at':time.time(),'records':records},ensure_ascii=False,indent=2),encoding='utf-8');config_path.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
print('EXPORT_COMPLETE',len(completed),'valid',len(valid),'of',len(state['jobs']),flush=True)
