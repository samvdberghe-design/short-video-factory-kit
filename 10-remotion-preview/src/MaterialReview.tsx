import React, {useEffect,useRef,useState,useSyncExternalStore} from 'react';
import {createRoot} from 'react-dom/client';
import {getRemotionEnvironment,useCurrentFrame} from 'remotion';
const BASE='http://127.0.0.1:9155';
const SLIP_STEP_KEY='studio-material-slip-frames';
type SlipAuth = {project:string; hash:string; token:string};
type SlipQueue = SlipAuth & {clip:TimelineClip; steps:number[]};
type TimelineClip = {from:number; duration:number; src:string; name:string; position_score?:number};
let latestFrame=0;
let reportedProject='';
const frameListeners=new Set<()=>void>();

function currentProject(){return location.pathname.split('/').filter(Boolean).pop()||'LongmenTrial01';}
function subscribeToFrame(listener:()=>void){
 frameListeners.add(listener);
 return()=>{frameListeners.delete(listener);};
}

export const ReviewFrameReporter:React.FC=()=>{
 const frame=useCurrentFrame();
 useEffect(()=>{
  if(!getRemotionEnvironment().isStudio)return;
  latestFrame=frame;
  const project=currentProject();
  if(project!==reportedProject){
   reportedProject=project;
   window.dispatchEvent(new Event('material-review-project'));
  }
  for(const listener of frameListeners)listener();
 },[frame]);
 return null;
};
async function api(path:string,options?:RequestInit,project=currentProject()){const r=await fetch(BASE+path+(path.includes('?')?'&':'?')+'project='+encodeURIComponent(project),options);const d=await r.json();if(!r.ok)throw new Error(d.error||'操作失败');return d;}

type ScoreContext = {src:string; group_key:string; score:number|null; timeline_score?:number|null; timeline_score_count?:number; token:string; can_score:boolean};
let scoreWrites = Promise.resolve();

function MaterialScore({context,project,positionScore}:{context:ScoreContext;project:string;positionScore?:number}){
 const [value,setValue]=useState(context.score);
 const [status,setStatus]=useState<'idle'|'saving'|'saved'|'error'>('idle');
 const [error,setError]=useState('');
 const pending=useRef<number|null>(null);
 const timer=useRef<number|undefined>(undefined);
 const revision=useRef(0);
 const mounted=useRef(true);

 function flush(){
  window.clearTimeout(timer.current);
  const score=pending.current;
  if(score===null)return;
  pending.current=null;
  const version=revision.current;
  scoreWrites=scoreWrites.then(async()=>{
   try{
    await api('/score',{
     method:'POST',
     headers:{'Content-Type':'application/json','X-Studio-Token':context.token},
     body:JSON.stringify({src:context.src,group_key:context.group_key,score}),
     keepalive:true,
    },project);
    if(mounted.current&&revision.current===version)setStatus('saved');
    window.dispatchEvent(new CustomEvent('material-score-saved',{detail:{group:context.group_key,score}}));
   }catch(e){
    if(mounted.current&&revision.current===version){
     pending.current=score;
     setError((e as Error).message);
     setStatus('error');
    }
   }
  });
 }

 useEffect(()=>{
  mounted.current=true;
  return()=>{mounted.current=false;flush();};
 },[project,context.src,context.group_key,context.token]);
 useEffect(()=>{
  if(pending.current===null&&status!=='saving')setValue(context.score);
 },[context.score]);

 function change(score:number){
  revision.current++;
  pending.current=score;
  setValue(score);
  setStatus('saving');
  window.clearTimeout(timer.current);
  timer.current=window.setTimeout(flush,220);
 }

 return <div style={{margin:'0 0 10px'}}>
  <div style={{display:'flex',justifyContent:'space-between',alignItems:'baseline',gap:8}}>
   <label htmlFor="studio-material-score" style={{color:'#d9e3ed'}}>素材组评分</label>
   <output htmlFor="studio-material-score" style={{fontVariantNumeric:'tabular-nums',color:'#b5e1d0'}}>{value===null?'未评分':`${value} / 100`}</output>
  </div>
  <input id="studio-material-score" type="range" min={0} max={100} step={0.1}
   value={value??0} aria-valuetext={value===null?'未评分':`${value} 分`}
   disabled={!context.can_score} onChange={e=>change(e.currentTarget.valueAsNumber)}
   onPointerUp={flush} onBlur={flush}
   style={{width:'100%',margin:'4px 0',accentColor:'#68bfa1'}}/>
  <div role="status" style={{fontSize:11,color:status==='error'?'#edb5b8':'#aab7c9',minHeight:15}}>
   {!context.can_score?'素材组归为实拍感后可评分':status==='saving'?'保存中…':status==='saved'?'已保存':status==='error'?error:'拖动自动保存'}
   {status==='error'&&<button onClick={()=>{setStatus('saving');flush();}} style={{marginLeft:6}}>重试</button>}
  </div>
  <div style={{fontSize:11,color:'#b5c6d8',marginTop:3}}>
   本镜位置分 {positionScore??'—'} · 素材组顺序分 {context.timeline_score??'—'}
   {context.timeline_score_count? `（${context.timeline_score_count} 次出现）`:''}
  </div>
 </div>;
}
function Panel({host}:{host:HTMLElement}){
 const [discardScope,setDiscardScope]=useState('asset');
 const [project,setProject]=useState(currentProject),[timelineProject,setTimelineProject]=useState('');
 const [positionRevision,setPositionRevision]=useState('');
 const [timelineAuth,setTimelineAuth]=useState<SlipAuth|null>(null);
 const [slipFrames,setSlipFrames]=useState(()=>localStorage.getItem(SLIP_STEP_KEY)||'30');
 const [slipMessage,setSlipMessage]=useState('');
 const slipQueue=useRef<SlipQueue|null>(null);
 const [scoreSnapshot,setScoreSnapshot]=useState<{project:string; scores:Record<string,ScoreContext>}|null>(null);
 const scoreRevision=useRef(0);
 const [open,setOpen]=useState(()=>host.style.display!=='none'),[clips,setClips]=useState<TimelineClip[]>([]),[ctx,setCtx]=useState<any>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState(''),[refresh,setRefresh]=useState(0),[last,setLast]=useState<any>(null),[lastSwap,setLastSwap]=useState<any>(null);
 useEffect(()=>{
  const updateVisibility=()=>setOpen(host.style.display!=='none');
  const observer=new MutationObserver(updateVisibility);
  observer.observe(host,{attributes:true,attributeFilter:['style']});
  updateVisibility();
  return()=>observer.disconnect();
 },[host]);
 useEffect(()=>{
  const sync=()=>setProject(currentProject());
  window.addEventListener('material-review-project',sync);
  window.addEventListener('popstate',sync);
  return()=>{
   window.removeEventListener('material-review-project',sync);
   window.removeEventListener('popstate',sync);
  };
 },[]);
 useEffect(()=>{
  if(!open)return;
  const controller=new AbortController();
  let loading=false;
  async function load(){
   const next=currentProject();
   if(next!==project){setProject(next);return;}
   if(loading)return;
   loading=true;
   try{
    const data=await api('/timeline',{signal:controller.signal},project);
    if(controller.signal.aborted)return;
    setClips(data.clips);
    setTimelineProject(data.project);
    setTimelineAuth({project:data.project,hash:data.hash,token:data.token});
    setPositionRevision(data.position_revision);
    setLastSwap(data.last_swap?{...data.last_swap,token:data.token}:null);
   }catch(e){
    if(!controller.signal.aborted)setError((e as Error).message);
   }finally{
    loading=false;
   }
  }
  void load();
  const timer=window.setInterval(load,3000);
  return()=>{controller.abort();window.clearInterval(timer);};
 },[open,refresh,project]);
 useEffect(()=>{
  if(!open||timelineProject!==project)return;
  const controller=new AbortController();
  let loading=false;
  async function loadScores(){
   if(loading)return;
   loading=true;
   const readRevision=scoreRevision.current;
   try{
    const data=await api('/timeline?scores=1',{signal:controller.signal},project);
    if(!controller.signal.aborted&&readRevision===scoreRevision.current&&data.scores){
     setScoreSnapshot({project:data.project,scores:data.scores});
    }
   }catch{
    // A preview may remain open while the local service restarts.
   }finally{
    loading=false;
   }
  }
  void loadScores();
  const timer=window.setInterval(loadScores,15000);
  return()=>{controller.abort();window.clearInterval(timer);};
 },[open,project,timelineProject,positionRevision,refresh]);
 // The review panel follows the hit clip, not the individual playhead frames.
 const clip=useSyncExternalStore(subscribeToFrame,()=>open&&timelineProject===project
  ? clips.find(c=>latestFrame>=c.from&&latestFrame<c.from+c.duration)
  : undefined);
 const src=clip?.src;
 const scoreContext=src&&scoreSnapshot?.project===project?scoreSnapshot.scores[src]:undefined;

 useEffect(()=>{
  if(!open||!src){setCtx(null);return;}
  setError('');
  const controller=new AbortController();
  const timer=window.setTimeout(()=>{
   api('/context?src='+encodeURIComponent(src),{signal:controller.signal},project)
    .then(d=>{if(!controller.signal.aborted)setCtx({...d,project});})
    .catch(e=>{if(!controller.signal.aborted)setError(e.message);});
  },90);
  return()=>{window.clearTimeout(timer);controller.abort();};
 },[src,open,refresh,project,positionRevision]);
 useEffect(()=>{
  const saved=(e:Event)=>{
   const {group,score}=(e as CustomEvent<{group:string;score:number}>).detail;
   scoreRevision.current++;
   setScoreSnapshot(previous=>previous&&{
    ...previous,
    scores:Object.fromEntries(Object.entries(previous.scores).map(([source,context])=>[
     source,context.group_key===group?{...context,score}:context,
    ])),
   });
  };
  window.addEventListener('material-score-saved',saved);
  return()=>window.removeEventListener('material-score-saved',saved);
 },[]);
 const slipStep=Number(slipFrames);
 const validSlipStep=Number.isSafeInteger(slipStep)&&slipStep>0;
 const queueMatches=Boolean(clip&&slipQueue.current?.project===project&&
  slipQueue.current.clip.from===clip.from&&slipQueue.current.clip.src===clip.src);
 const canSlip=Boolean(clip&&timelineAuth?.project===project&&validSlipStep&&(!busy||queueMatches));

 function updateSlipFrames(value:string){
  setSlipFrames(value);
  const step=Number(value);
  if(Number.isSafeInteger(step)&&step>0)localStorage.setItem(SLIP_STEP_KEY,String(step));
 }

 async function slipCurrent(){
  if(!canSlip||!clip||!timelineAuth)return;
  if(slipQueue.current){
   if(queueMatches)slipQueue.current.steps.push(slipStep);
   return;
  }
  const queue:SlipQueue={...timelineAuth,clip,steps:[slipStep]};
  slipQueue.current=queue;
  setBusy(true);
  setSlipMessage('滑移中…');
  let moved=0;
  try{
   while(queue.steps.length){
    if(currentProject()!==queue.project||latestFrame<clip.from||latestFrame>=clip.from+clip.duration)break;
    const frames=queue.steps.shift()!;
    const result=await api('/slip',{
     method:'POST',
     headers:{'Content-Type':'application/json','X-Studio-Token':queue.token},
     body:JSON.stringify({src:clip.src,from:clip.from,hash:queue.hash,frames}),
    },queue.project);
    queue.hash=result.hash;
    moved+=frames;
    setSlipMessage('已滑移 '+moved+' 帧');
   }
  }catch(error){
   setSlipMessage((moved?'已滑移 '+moved+' 帧。':'')+(error as Error).message);
  }finally{
   slipQueue.current=null;
   setBusy(false);
   if(currentProject()===queue.project){
    setTimelineAuth({project:queue.project,hash:queue.hash,token:queue.token});
   }
   window.dispatchEvent(new Event('studio-global-history'));
  }
 }

 const defaultCandidate=ctx?.candidates[0]?.id;
 const ready=Boolean(clip&&ctx?.project===project&&ctx.src===src);
 async function replaceCurrent(){
  if(!ready||busy||!ctx||!clip)return;
  setBusy(true);
  setError('');
  setMessage('');
  setLast(null);
  try{
   const {token,hash,revision,merge_revision}=ctx;
   const result=await api('/replace-shot',{
    method:'POST',
    headers:{'Content-Type':'application/json','X-Studio-Token':token},
    body:JSON.stringify({src,from:clip.from,hash,revision,merge_revision}),
   },project);
   setMessage(result.message);
   setCtx(null);
   setRefresh(value=>value+1);
  }catch(error){setError((error as Error).message);}
  finally{setBusy(false);}
 }
 useEffect(()=>{
  const changed=()=>{setLast(null);setLastSwap(null);setMessage('');setRefresh(x=>x+1);};
  window.addEventListener('studio-global-history',changed);
  window.addEventListener('material-review-operation',changed);
  return()=>{window.removeEventListener('studio-global-history',changed);window.removeEventListener('material-review-operation',changed);};
 },[]);
 async function commit(category:string){if(!ctx||ctx.src!==src||(!['A','D'].includes(category)&&!defaultCandidate))return;setBusy(true);setError('');setMessage('');try{const d=await api(category==='A'?'/label-realistic':category==='D'?'/label-long-shot':'/replace',{method:'POST',headers:{'Content-Type':'application/json','X-Studio-Token':ctx.token},body:JSON.stringify({...ctx,candidate:defaultCandidate,category,from:clip?.from})});setMessage(d.message);setLast({id:d.id,token:ctx.token});setCtx(null);setRefresh(x=>x+1);}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function undoLast(){if(!last)return;setBusy(true);try{const d=await api('/undo',{method:'POST',headers:{'Content-Type':'application/json','X-Studio-Token':last.token},body:JSON.stringify({id:last.id})});setMessage(d.message);setLast(null);setRefresh(x=>x+1);}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function undoSwap(){if(!lastSwap)return;setBusy(true);try{const d=await api('/undo',{method:'POST',headers:{'Content-Type':'application/json','X-Studio-Token':lastSwap.token},body:JSON.stringify({id:lastSwap.id})});setMessage(d.message);setLastSwap(null);setRefresh(x=>x+1);}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function discard(){if(!ctx||ctx.src!==src||!defaultCandidate)return;setBusy(true);setError('');try{const d=await api('/discard',{method:'POST',headers:{'Content-Type':'application/json','X-Studio-Token':ctx.token},body:JSON.stringify({...ctx,candidate:defaultCandidate,scope:discardScope,from:clip?.from})});window.dispatchEvent(new Event('studio-global-history'));setMessage(d.message);setCtx(null);setRefresh(x=>x+1)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 const btn:React.CSSProperties={border:'1px solid #46505d',borderRadius:6,color:'#e9edf3',background:'#252d38',padding:'8px 12px',cursor:'pointer',fontSize:13};
 return <div style={{fontFamily:'Microsoft YaHei, sans-serif',fontSize:13,color:'#edf0f5',height:'100%',width:'100%',display:'flex',minHeight:0}}>
 {open&&<aside aria-label="素材纠正" style={{width:'100%',height:'100%',minHeight:0,boxSizing:'border-box',background:'#1f2429',display:'flex',flexDirection:'column'}}>
 <div style={{padding:'10px 16px 0',borderBottom:'1px solid #343c47'}}> <div style={{display:'flex',alignItems:'center',gap:8,margin:'8px 0 14px'}}><div style={{fontWeight:600,flex:1,minWidth:0}}>{clip?.name||'正在读取时间线…'}</div>{lastSwap&&<button disabled={busy} onClick={undoSwap} title="撤销最近互换" aria-label="撤销最近互换" style={{...btn,padding:'3px 7px',fontSize:11,whiteSpace:'nowrap',flexShrink:0}}>撤销互换</button>}{busy&&<span role="status" style={{fontSize:11,color:'#aab7c9',whiteSpace:'nowrap'}}>保存中…</span>}</div>
 <div aria-label="快捷纠正" style={{display:'flex',marginBottom:12}}>{[['A','实拍感','#2d795e'],['B','待定','#967a38'],['C','CG感','#98464a'],['D','长镜头','#7562a6']].map(([category,label,color],i)=><button key={category} data-testid={'quick-label-'+category} disabled={busy||!ctx||ctx.src!==src||(!['A','D'].includes(category)&&!defaultCandidate)} onClick={()=>commit(category)} style={{...btn,flex:1,borderRadius:i===0?'5px 0 0 5px':i===3?'0 5px 5px 0':0,borderColor:color,color:category==='A'?'#b5e1d0':category==='B'?'#e4d39f':category==='D'?'#d3c4ef':'#edb5b8',background:category==='A'?'#20382f':'#242b35',padding:'9px 0',opacity:busy||!ctx?0.5:1}}>{label}</button>)}</div>
 <div style={{display:'flex',gap:8,alignItems:'center',flexWrap:'wrap',marginBottom:10}}><select aria-label="丢弃范围" value={discardScope} onChange={e=>setDiscardScope(e.target.value)} disabled={busy} style={{background:'#252d38',color:'#c4d0dd',border:'1px solid #46505d',borderRadius:4,fontSize:12,padding:'5px 6px'}}><option value="asset">当前素材</option><option value="group">整组素材</option></select><button onClick={discard} disabled={busy||!ctx||ctx.src!==src||!defaultCandidate} title="后续禁用所选范围的原素材，自动补位；保留原文件，可在编辑菜单撤销" style={{...btn,color:'#edb5b8',borderColor:'#98464a',padding:'5px 10px',fontSize:12}}>丢弃素材</button><button onClick={replaceCurrent} disabled={busy||!ready} title="抽取符合条件的素材并替换当前镜头" style={{...btn,padding:'5px 10px',fontSize:12,whiteSpace:'nowrap'}}>替换素材</button>{ctx?.discarded&&<span style={{fontSize:12,color:'#edb5b8'}}>已丢弃 · 禁用</span>}</div>
 <div style={{display:'flex',alignItems:'center',gap:8,flexWrap:'wrap',marginBottom:10}}>
  <label htmlFor="studio-slip-frames">滑移帧数</label>
  <input id="studio-slip-frames" type="number" min={1} step={1} value={slipFrames}
   onChange={event=>updateSlipFrames(event.currentTarget.value)}
   style={{width:64,boxSizing:'border-box',padding:'5px 6px',border:'1px solid #46505d',borderRadius:4,background:'#252d38',color:'#edf0f5'}}/>
  <button type="button" onClick={slipCurrent} disabled={!canSlip}
   title="按设定帧数向后滑移播放头所在镜头，滑过的区间计入素材账本"
   style={{...btn,padding:'5px 10px'}}>素材滑移</button>
  {slipMessage&&<span role="status" style={{fontSize:11,color:'#b5c6d8'}}>{slipMessage}</span>}
 </div>
 {scoreContext&&<MaterialScore key={`${project}:${src}:${scoreContext.group_key}:${scoreContext.token}`} context={scoreContext} project={project} positionScore={clip?.position_score}/>}
</div>
 <div style={{padding:16,overflowY:'auto',flex:1,minHeight:0}}>
 {message&&<div role="status" style={{padding:12,background:'#173c30',lineHeight:1.7,marginBottom:12}}>{message}{last&&<button disabled={busy} style={{...btn,marginTop:8}} onClick={undoLast}>撤销本次归类与补位</button>}</div>}
 {error&&<div role="alert" style={{padding:12,background:'#492a2c',lineHeight:1.7,marginBottom:12}}>{error}<button style={{...btn,marginTop:8}} onClick={()=>setRefresh(x=>x+1)}>重新加载</button></div>}

 </div>

 </aside>}
 </div>;
}
export function mountMaterialReview(){
 if(!getRemotionEnvironment().isStudio||(window as any).__reviewDockObserver)return;
 const mount=()=>{const host=document.getElementById('studio-material-review-host');if(!host||host.querySelector('#studio-material-review'))return;const node=document.createElement('div');node.id='studio-material-review';Object.assign(node.style,{height:'100%',minHeight:'0',width:'100%'});host.append(node);createRoot(node).render(<Panel host={host}/>);};
 const observer=new MutationObserver(mount);observer.observe(document.body,{childList:true,subtree:true});(window as any).__reviewDockObserver=observer;mount();
}
