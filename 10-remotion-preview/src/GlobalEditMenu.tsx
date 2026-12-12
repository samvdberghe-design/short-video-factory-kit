import {useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {createPortal} from 'react-dom';
import {getRemotionEnvironment} from 'remotion';

type HistoryState={token:string;version:number;canUndo:boolean;canRedo:boolean;undoName:string;redoName:string};
const endpoint=(path:string)=>'http://127.0.0.1:9155'+path+'?project='+encodeURIComponent(location.pathname.split('/').filter(Boolean).pop()||'LongmenTrial01');
let working=false;
async function readHistory():Promise<HistoryState>{const r=await fetch(endpoint('/history'));const d=await r.json();if(!r.ok)throw Error(d.error);return d;}
function notice(message:string){
 document.getElementById('studio-edit-notice')?.remove();const el=document.createElement('div');el.id='studio-edit-notice';el.role='status';el.textContent=message;
 Object.assign(el.style,{position:'fixed',left:'50%',bottom:'18px',transform:'translateX(-50%)',background:'#202b35',border:'1px solid #465361',borderRadius:'5px',padding:'6px 11px',color:'#d8e1eb',font:'12px Microsoft YaHei,sans-serif',zIndex:'10030',pointerEvents:'none'});document.body.append(el);setTimeout(()=>el.remove(),2200);
}
async function operate(direction:'undo'|'redo'){
 if(working)return;working=true;window.dispatchEvent(new Event('studio-edit-busy'));
 try{
  const state=await readHistory();if(direction==='undo'?!state.canUndo:!state.canRedo)return;
  const r=await fetch(endpoint('/history/'+direction),{method:'POST',headers:{'Content-Type':'application/json','X-Studio-Token':state.token},body:JSON.stringify({version:state.version})});const d=await r.json();if(!r.ok)throw Error(d.error);
  notice(d.message);window.dispatchEvent(new Event('studio-global-history'));
 }catch(e){notice((e as Error).message)}finally{working=false;window.dispatchEvent(new Event('studio-edit-busy'));}
}
function Menu(){
 const [open,setOpen]=useState(false),[state,setState]=useState<HistoryState|null>(null),[busy,setBusy]=useState(false);const button=useRef<HTMLButtonElement>(null),menu=useRef<HTMLDivElement>(null);
 useEffect(()=>{
  if(!open)return;
  let active=true;const load=()=>readHistory().then(d=>{if(active)setState(d)}).catch(()=>{});const changed=()=>{setBusy(working);load()};load();window.addEventListener('studio-global-history',changed);window.addEventListener('studio-edit-busy',changed);
  return()=>{active=false;window.removeEventListener('studio-global-history',changed);window.removeEventListener('studio-edit-busy',changed)};
 },[open]);
 useEffect(()=>{
  if(!open)return;
  const outside=(e:PointerEvent)=>{if(!button.current?.contains(e.target as Node)&&!menu.current?.contains(e.target as Node))setOpen(false)};
  const key=(e:KeyboardEvent)=>{if(e.key==='Escape'){setOpen(false);button.current?.focus()}if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)){e.preventDefault();const items=Array.from(menu.current?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)')||[]);if(!items.length)return;let index=items.indexOf(document.activeElement as HTMLButtonElement);index=e.key==='Home'?0:e.key==='End'?items.length-1:(index+(e.key==='ArrowUp'?-1:1)+items.length)%items.length;items[index].focus()}};
  window.addEventListener('pointerdown',outside,true);window.addEventListener('keydown',key);return()=>{window.removeEventListener('pointerdown',outside,true);window.removeEventListener('keydown',key)};
 },[open]);
 const rect=button.current?.getBoundingClientRect();
 const choose=(direction:'undo'|'redo')=>{setOpen(false);void operate(direction)};
 return <><button ref={button} type="button" id="studio-edit-menu-button" aria-haspopup="menu" aria-expanded={open} onClick={()=>setOpen(x=>!x)} onKeyDown={e=>{if(e.key==='ArrowDown'){e.preventDefault();setOpen(true);setTimeout(()=>menu.current?.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus(),0)}}} style={{height:24,padding:'0 8px',border:0,borderRadius:3,background:open?'#373e47':'transparent',color:'#c4d0dd',font:'13px Microsoft YaHei,sans-serif',cursor:'default'}}>工程历史</button>
 {open&&createPortal(<div ref={menu} id="studio-global-edit-menu" role="menu" aria-label="工程历史" style={{position:'fixed',left:rect?.left||0,top:(rect?.bottom||24)+4,zIndex:10040,minWidth:275,padding:4,background:'#242a31',border:'1px solid #46505d',borderRadius:5,boxShadow:'0 5px 16px #0006',font:'13px Microsoft YaHei,sans-serif'}}>
 {(['undo','redo'] as const).map(direction=>{const enabled=Boolean(state&&(direction==='undo'?state.canUndo:state.canRedo))&&!busy;const name=state?(direction==='undo'?state.undoName:state.redoName):'';return <button key={direction} role="menuitem" disabled={!enabled} onClick={()=>choose(direction)} style={{display:'flex',alignItems:'center',justifyContent:'space-between',gap:24,width:'100%',minHeight:32,textAlign:'left',padding:'5px 9px',border:0,borderRadius:3,background:'transparent',color:enabled?'#edf0f5':'#87929f',font:'inherit',cursor:enabled?'pointer':'default'}} onPointerEnter={e=>{if(enabled)e.currentTarget.style.background='#3a4653'}} onPointerLeave={e=>e.currentTarget.style.background='transparent'}><span>{direction==='undo'?'撤销':'重做'}{name?' '+name:''}</span></button>})}
 </div>,document.body)}</>;
}
export function enableGlobalEditMenu(){
 if(!getRemotionEnvironment().isStudio||(window as any).__globalEditMenu)return;(window as any).__globalEditMenu=true;
 const mount=()=>{
  if(document.getElementById('studio-global-edit-host'))return;
  const file=Array.from(document.querySelectorAll('button')).find(el=>['文件','File'].includes(el.textContent?.trim()||'')&&el.getBoundingClientRect().top<45);if(!file?.parentElement)return;
  const host=document.createElement('span');host.id='studio-global-edit-host';host.style.display='inline-flex';file.after(host);createRoot(host).render(<Menu/>);
 };
 const observer=new MutationObserver(mount);observer.observe(document.body,{childList:true,subtree:true});mount();
}
