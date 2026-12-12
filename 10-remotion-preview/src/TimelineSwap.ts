import {getRemotionEnvironment} from 'remotion';
const API='http://127.0.0.1:9155';
const project=()=>location.pathname.split('/').filter(Boolean).pop()||'LongmenTrial01';
const url=(path:string)=>API+path+'?project='+encodeURIComponent(project());
declare global {
 interface Window {
  longmenSourceExplorer?: {
   canReveal: (src: string) => boolean;
   reveal: (src: string) => Promise<void>;
  };
 }
}
export function enableTimelineSwap(){
 document.getElementById('studio-swap-toast')?.remove();
 if(!getRemotionEnvironment().isStudio||(window as any).__timelineSwap)return;
 (window as any).__timelineSwap=true;
 let timeline:any=null,gesture:any=null,busy=false;
 const mediaLabelSelector = 'div[role="group"][aria-label^="assets/"]';
 const sourceLabelStyle = document.createElement('style');
 sourceLabelStyle.textContent = `
  div:has(> span > [data-studio-source-name]) {
   height: auto !important;
  }
  span:has(> [data-studio-source-name]) {
   display: block !important;
   flex: 1;
  }
  [data-studio-source-name] {
   display: block !important;
   font-size: 0 !important;
   line-height: 0 !important;
   mask-image: none !important;
  }
  [data-studio-source-name]::before {
   content: attr(data-studio-source-name);
   display: block;
   white-space: normal;
   overflow-wrap: anywhere;
   font-size: 12px;
   line-height: 15px;
   color: #b0bac8;
  }
 `;
 document.head.append(sourceLabelStyle);
 function showSourceName(label: Element) {
  const src = label.getAttribute('aria-label');
  const name = timeline?.project === project()
   ? timeline.clips.find((clip: {src: string}) => clip.src === src)?.source_name
   : undefined;
  if (name) {
   label.setAttribute('data-studio-source-name', name);
   label.setAttribute('title', name);
  } else if (label.hasAttribute('data-studio-source-name')) {
   label.removeAttribute('data-studio-source-name');
   label.removeAttribute('title');
  }
 }
 const updateSourceNames = () => document.querySelectorAll(mediaLabelSelector).forEach(showSourceName);
 const labelsObserver = new MutationObserver(records => {
  for (const record of records) {
   if (record.type === 'attributes' && record.target instanceof Element) {
    if (record.target.matches(mediaLabelSelector + ',[data-studio-source-name]')) showSourceName(record.target);
    continue;
   }
   for (const added of record.addedNodes) {
    if (!(added instanceof Element)) continue;
    if (added.matches(mediaLabelSelector)) showSourceName(added);
    added.querySelectorAll(mediaLabelSelector).forEach(showSourceName);
   }
  }
 });
 labelsObserver.observe(document.body, {childList: true, subtree: true, attributes: true, attributeFilter: ['aria-label']});
 let loadRequest = 0;
 async function load(){
  const requestedProject = project();
  const request = ++loadRequest;
  try {
   const response = await fetch(url('/timeline'));
   const next = response.ok ? await response.json() : null;
   if (request !== loadRequest || requestedProject !== project()) return;
   timeline = next;
   updateSourceNames();
  } catch {
   // Keep the last loaded timeline available during a brief bridge restart.
  }
 }
 load();setInterval(load,2500);
 window.addEventListener('studio-global-history',load);
 function item(el: Element | null) {
  const block = el?.closest<HTMLElement>('[role="group"][data-timeline-marquee-item][aria-label]');
  const name = block?.getAttribute('aria-label')?.trim();
  const clip = timeline?.clips.find((entry: {name: string}) => entry.name.trim() === name);
  return block && clip ? {el: block, clip} : null;
 }
 function toast(message:string){document.getElementById('studio-swap-toast')?.remove();const box=document.createElement('div');box.id='studio-swap-toast';box.setAttribute('role','status');Object.assign(box.style,{position:'fixed',left:'50%',bottom:'18px',transform:'translateX(-50%)',padding:'6px 11px',border:'1px solid #465361',borderRadius:'5px',background:'#202b35',color:'#d8e1eb',font:'12px Microsoft YaHei, sans-serif',zIndex:'10010',pointerEvents:'none'});box.textContent=message;document.body.append(box);setTimeout(()=>box.remove(),3000);}
 window.longmenSourceExplorer = {
  canReveal: src => timeline?.project === project()
   && timeline.clips.some((clip: {src: string; source_name?: string}) => clip.src === src && Boolean(clip.source_name)),
  async reveal(src) {
   if (!window.longmenSourceExplorer?.canReveal(src)) return;
   try {
    const result = await fetch(url('/reveal-source'), {
     method: 'POST',
     headers: {'Content-Type': 'application/json', 'X-Studio-Token': timeline.token},
     body: JSON.stringify({src}),
    });
    if (!result.ok) throw Error((await result.json()).error);
   } catch (error) {
    toast(error instanceof Error ? error.message : '无法定位原素材');
   }
  },
 };
 function outline(target:any){if(gesture?.target)gesture.target.el.style.outline=gesture.previousOutline;gesture.target=target;gesture.previousOutline=target?.el.style.outline||'';if(target)target.el.style.outline='3px solid #63c4a5';}
 function cleanup(){if(!gesture)return;outline(null);gesture.ghost?.remove();gesture=null;document.body.style.cursor='';}
 window.addEventListener('pointerdown',(e:PointerEvent)=>{
  if(!e.isPrimary||e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey)return;
  const target=e.target as Element;if(target.closest('[role="separator"],button,input,textarea,[data-timeline-trim-outline]'))return;
  if(!timeline||timeline.project!==project())return;
  const hit=item(target);if(!hit)return;
  const rect=hit.el.getBoundingClientRect();
  const edge=Math.min(9,rect.width/4);
  if(e.clientX<rect.left+edge||e.clientX>rect.right-edge)return;
  e.stopImmediatePropagation();
  if(busy){toast('正在保存，请稍候');return;}
  gesture={source:hit,x:e.clientX,y:e.clientY,pointerId:e.pointerId,timeline,target:null,moved:false};
 },true);
 window.addEventListener('pointermove',(e:PointerEvent)=>{
  if(!gesture||e.pointerId!==gesture.pointerId)return;
  if(!gesture.moved&&Math.hypot(e.clientX-gesture.x,e.clientY-gesture.y)<7)return;
  e.stopImmediatePropagation();
  gesture.moved=true;e.preventDefault();document.body.style.cursor='grabbing';
  if(!gesture.ghost){const g=document.createElement('div');Object.assign(g.style,{position:'fixed',pointerEvents:'none',zIndex:'10020',padding:'8px 12px',borderRadius:'5px',background:'#285c4b',color:'white',font:'12px Microsoft YaHei, sans-serif'});document.body.append(g);gesture.ghost=g;}
  Object.assign(gesture.ghost.style,{left:e.clientX+14+'px',top:e.clientY+14+'px'});
  const hit=item(document.elementFromPoint(e.clientX,e.clientY));const target=hit&&hit.clip.from!==gesture.source.clip.from?hit:null;
  if(target?.el!==gesture.target?.el)outline(target);
  gesture.ghost.textContent=target?'松开：与 '+target.clip.name+' 互换':'拖到另一个镜头上互换';
 },{capture:true,passive:false});
 window.addEventListener('pointerup',async(e:PointerEvent)=>{
  if(!gesture||e.pointerId!==gesture.pointerId)return;
  const g=gesture;if(!g.moved){cleanup();return;}
  e.preventDefault();e.stopImmediatePropagation();
  const hit=item(document.elementFromPoint(e.clientX,e.clientY));
  const target=hit&&hit.clip.from!==g.source.clip.from?hit:null;
  cleanup();
  if(g.timeline.project!==project())return;
  if(!target){toast('未交换：请拖到另一个镜头块上再松开');return;}
  busy=true;toast('正在交换镜头…');
  try{const r=await fetch(url('/swap'),{method:'POST',headers:{'Content-Type':'application/json','X-Studio-Token':g.timeline.token},body:JSON.stringify({hash:g.timeline.hash,source_from:g.source.clip.from,target_from:target.clip.from})});const d=await r.json();if(!r.ok)throw Error(d.error);toast('镜头已互换');window.dispatchEvent(new CustomEvent('material-review-operation',{detail:{...d,token:g.timeline.token}}));await load();}catch(e){toast((e as Error).message);await load();}finally{busy=false;}
 },true);
 window.addEventListener('pointercancel',(e)=>{if(e.pointerId===gesture?.pointerId)cleanup();},true);
 window.addEventListener('blur',cleanup);
 window.addEventListener('keydown',(e)=>{if(e.key==='Escape')cleanup()},true);
}
