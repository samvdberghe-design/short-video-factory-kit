// Freeze approved native timelines and hard-link only referenced media for one batch.
const fs=require('fs'),path=require('path'),crypto=require('crypto'),ts=require('typescript');
const {publicationOutput,checkProductionNames}=require('./publication_output.cjs');
const root=__dirname,batch=path.resolve(process.argv[2]||'.');
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
const save=(p,x)=>fs.writeFileSync(p,JSON.stringify(x,null,2));
const hash=x=>crypto.createHash('sha256').update(x).digest('hex');
const configPath=path.join(batch,'批次配置.json');
const hasConfig=fs.existsSync(configPath);
const config=hasConfig?read(configPath):{};
const usePublicationFolders = config.publication_folders ?? false;
const names=read(path.join(root,'迁移来源.json')).production_names;
const checkOnly=process.argv.includes('--check');
const revision=process.argv.slice(3).find(arg=>arg!=='--check');
const originalFps=30, deliveryFps=60;
const toDeliveryFrames=frames=>frames*deliveryFps/originalFps;
if(revision&&!/^[\p{L}\p{N}_-]+$/u.test(revision))throw Error('导出版本名无效');
const recordsDir=path.join(root,'..','06-导出记录');
const batchName=path.basename(batch);
const isPoster=batchName.endsWith('-大字报');
const job=path.join(recordsDir,batchName+'-4K60-H265'+(revision?'-'+revision:''));
const localPlan=path.join(batch,hasConfig?config.plans:'03-成片/剪辑计划.json');
const archivedPlan=!hasConfig&&isPoster&&!fs.existsSync(localPlan)
 ? [batchName,batchName.slice(0,-'-大字报'.length)].map(name=>path.join(recordsDir,name+'-4K60-H265'))
   .find(record=>{
    const statePath=path.join(record,'导出状态.json');
    return fs.existsSync(statePath)&&fs.existsSync(path.join(record,'剪辑计划.json'))&&
     path.resolve(read(statePath).batch_dir)===batch;
   })
 : null;
const plans=read(archivedPlan?path.join(archivedPlan,'剪辑计划.json'):localPlan);
if(!checkOnly&&fs.existsSync(job))throw Error('导出任务已存在，请复用状态并恢复未完成项：'+job);
if(!Array.isArray(plans)||!plans.length)throw Error('Empty batch');
if(!hasConfig){
 const delivery=path.resolve(batch,'03-成片');
 for(const plan of plans){
  const name=names[plan.project];
  if(plan.kind!=='single_material'||!name||name.basename!==plan.basename||
     name.title!==plan.title||path.resolve(name.delivery_dir)!==delivery){
   throw Error('单素材剪辑计划与工程登记不一致：'+plan.project);
  }
 }
}
if(hasConfig&&(config.sequence_digits ?? 3)===3)checkProductionNames(batch,config,plans,names);
const originals=new Map(fs.readdirSync(path.join(root,'src')).filter(n=>/\.(tsx?|json)$/.test(n)).map(n=>[n,fs.readFileSync(path.join(root,'src',n))]));
const rootSource=originals.get('Root.tsx').toString('utf8');
const rootAst=ts.createSourceFile('Root.tsx',rootSource,ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX),comps=new Map(),compositionNodes=new Map();
function value(a){const n=ts.isJsxExpression(a.initializer)?a.initializer.expression:a.initializer;return ts.isStringLiteral(n)?n.text:ts.isNumericLiteral(n)?Number(n.text):null;}
function walk(node){
 if(ts.isJsxSelfClosingElement(node)&&node.tagName.getText(rootAst)==='Composition'){
  const a={};
  for(const p of node.attributes.properties)if(ts.isJsxAttribute(p))a[p.name.text]=p.name.text==='component'?p.initializer.expression.getText(rootAst):value(p);
  comps.set(a.id,a);
  compositionNodes.set(a.id,node);
 }
 ts.forEachChild(node,walk);
}
walk(rootAst);
const jobs=plans.map(p=>{const c=comps.get(p.project),n=names[p.project];if(!c||c.fps!==originalFps||!n)throw Error('Missing native composition/name or unsupported fps: '+p.project);const output=publicationOutput(n,usePublicationFolders);if(!checkOnly&&fs.existsSync(output)&&!revision)throw Error('已有成片，未覆盖：'+output);return {id:p.project,title:p.title,basename:n.basename,frames:toDeliveryFrames(c.durationInFrames),duration:c.durationInFrames/originalFps,state:'queued',progress:0,output};});
const selectedComponents=new Set(jobs.map(j=>comps.get(j.id).component));
const rootImports=rootAst.statements.filter(ts.isImportDeclaration).filter(declaration=>{
 if(declaration.moduleSpecifier.text==='remotion')return true;
 const clause=declaration.importClause;
 const named=clause?.namedBindings;
 return (clause?.name&&selectedComponents.has(clause.name.text))||
  (named&&ts.isNamedImports(named)&&named.elements.some(e=>selectedComponents.has(e.name.text)));
}).map(declaration=>declaration.getText(rootAst));
function rootForRender(delivery){
 const registrations=jobs.map(job=>{
  const node=compositionNodes.get(job.id);
  if(!delivery)return node.getText(rootAst);
  const text=node.getText(rootAst);
  const start=node.getStart(rootAst);
  const values={fps:deliveryFps,durationInFrames:job.frames};
  const edits=node.attributes.properties.filter(prop=>ts.isJsxAttribute(prop)&&Object.hasOwn(values,prop.name.text))
   .map(prop=>[prop.initializer.getStart(rootAst)-start,prop.initializer.end-start,values[prop.name.text]]);
  return edits.sort((a,b)=>b[0]-a[0]).reduce((source,[from,to,value])=>source.slice(0,from)+'{'+value+'}'+source.slice(to),text);
 });
 return Buffer.from(rootImports.join('\n')+'\nexport const RemotionRoot: React.FC = () => (<>\n'+registrations.join('\n')+'\n</>);\n');
}
originals.set('Root.tsx',rootForRender(false));

const usedSources=new Set();
function include(name){
 if(usedSources.has(name))return;
 usedSources.add(name);
 if(name.endsWith('.json'))return;
 for(const {fileName} of ts.preProcessFile(originals.get(name).toString('utf8'),true,true).importedFiles){
  if(!fileName.startsWith('.'))continue;
  const relative=path.posix.normalize(path.posix.join(path.posix.dirname(name),fileName));
  const dependency=[relative,relative+'.tsx',relative+'.ts',relative+'.json'].find(candidate=>originals.has(candidate));
  if(!dependency)throw Error('Missing snapshot dependency: '+fileName+' in '+name);
  include(dependency);
 }
}
include('index.ts');
include('DeliveryTiming.tsx');
const renderEntry='import {registerRoot} from "remotion";import {RemotionRoot} from "./Root";registerRoot(RemotionRoot);\n';
const selectedSourceFiles=new Set(rootImports.flatMap(text=>{
 const declaration=ts.createSourceFile('import.ts',text,ts.ScriptTarget.Latest).statements[0];
 return ts.isImportDeclaration(declaration)&&declaration.moduleSpecifier.text.startsWith('./')?[declaration.moduleSpecifier.text.slice(2)+'.tsx']:[];
}));
const archive=revision?path.join(job,'工程归档'):path.join(isPoster?job:path.join(batch,'03-成片'),'工程');
const renderSrc=path.join(job,'工程快照','src'),publicDir=path.join(archive,'public');
const media=new Set(),snapshot=[],renderSources=new Map();
for(const name of usedSources){
 const bytes=originals.get(name),text=bytes.toString('utf8');
 snapshot.push({file:name,sha256:hash(bytes)});
 if(name.endsWith('.json')){renderSources.set(name,bytes);continue;}
 const ast=ts.createSourceFile(name,text,ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX),edits=[];
 function visit(node){
  if(selectedSourceFiles.has(name)&&ts.isImportDeclaration(node)&&
     ['@remotion/media','./EditableText'].includes(node.moduleSpecifier.text)){
   edits.push([node.moduleSpecifier.getStart(ast),node.moduleSpecifier.end,'"./DeliveryTiming"']);
  }
  if(ts.isCallExpression(node)&&node.expression.getText(ast)==='staticFile'){
   const arg=node.arguments[0];if(!ts.isStringLiteral(arg))throw Error('Dynamic asset path in '+name);media.add(arg.text);
  }
  ts.forEachChild(node,visit);
 }visit(ast);
 let out=text;for(const [a,z,x] of edits.sort((a,b)=>b[0]-a[0]))out=out.slice(0,a)+x+out.slice(z);
 if(name==='Root.tsx')out=rootForRender(true);
 if(name==='index.ts')out=renderEntry;
 renderSources.set(name,out);
}
const references=[];
for(const asset of media){
 const source=path.resolve(root,'public',asset),dest=path.resolve(publicDir,asset),stat=fs.statSync(source);
 if(!dest.startsWith(publicDir+path.sep)||!stat.isFile())throw Error('Invalid media reference: '+asset);
 if(fs.existsSync(dest)&&fs.statSync(dest).ino!==stat.ino)throw Error('Archive media differs: '+asset);
 references.push({asset,source,archive:dest,bytes:stat.size});
}
if(checkOnly){
 console.log(JSON.stringify({projects:jobs.map(({id,frames,duration})=>({id,frames,duration})),sourceFps:originalFps,deliveryFps,media:references.length}));
 process.exit(0);
}
fs.mkdirSync(renderSrc,{recursive:true});
fs.mkdirSync(path.join(archive,'src'),{recursive:true});
fs.mkdirSync(path.join(job,'工程快照','empty-public'),{recursive:true});
for(const [name,content] of renderSources){
 fs.writeFileSync(path.join(archive,'src',name),originals.get(name));
 fs.writeFileSync(path.join(renderSrc,name),content);
}
for(const reference of references){
 fs.mkdirSync(path.dirname(reference.archive),{recursive:true});
 if(!fs.existsSync(reference.archive))fs.linkSync(reference.source,reference.archive);
}
const state={phase:'bundling',timeline_source_fps:originalFps,settings:'竖屏2160×3840 · 60fps · H.265 NVENC · AAC320k',started_at:new Date().toISOString(),jobs,snapshot,job_dir:job,public_dir:publicDir,batch_dir:batch,bundleProgress:0,replace_existing:Boolean(revision)};
save(path.join(job,'导出状态.json'),state);save(path.join(archive,'工程清单.json'),{batch:path.basename(batch),source_fps:30,render_fps:60,snapshot,media:references,job_dir:job});save(path.join(root,'当前导出任务.json'),{job_dir:job});
console.log(JSON.stringify({job,projects:jobs.length,media:references.length,duration:jobs.reduce((n,j)=>n+j.duration,0)}));
