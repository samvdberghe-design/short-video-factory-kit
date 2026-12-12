const fs=require('fs'),path=require('path'),os=require('os');
if(process.platform==='win32'){
 const childProcess=require('node:child_process');
 const spawn=childProcess.spawn;
 // Remotion's headless browser can otherwise allocate a console of its own.
 childProcess.spawn=function(executable,args,options){
  if(path.basename(executable).toLowerCase()==='chrome-headless-shell.exe'){
   return spawn.call(this,executable,args,{...options,windowsHide:true});
  }
  return spawn.apply(this,arguments);
 };
}
const {bundle}=require('@remotion/bundler');
const {renderMedia,getCompositions,openBrowser}=require('@remotion/renderer');
const root=__dirname,job=JSON.parse(fs.readFileSync(path.join(root,'当前导出任务.json'),'utf8')).job_dir;
const statusPath=path.join(job,'导出状态.json');let state=JSON.parse(fs.readFileSync(statusPath,'utf8'));
let saveRetry=null;
function save(){state.updated_at=new Date().toISOString();const tmp=statusPath+'.tmp';try{fs.writeFileSync(tmp,JSON.stringify(state,null,2));fs.renameSync(tmp,statusPath);}catch(error){if(['EPERM','EBUSY','EACCES'].includes(error.code)){if(!saveRetry)saveRetry=setTimeout(()=>{saveRetry=null;save();},100);return;}throw error;}}
function errorText(e){return e?.stack||String(e)}
function capacity(){try{return JSON.parse(fs.readFileSync(path.join(root,'render_capacity.json'),'utf8'));}catch{return {parallelVideos:2,framesPerVideo:6,reserveGB:6};}}
async function main(){
 for(const row of state.jobs){if(row.state!=='done')fs.mkdirSync(path.dirname(path.resolve(job,row.output)),{recursive:true});}
 const snapshot=path.join(job,'工程快照');
 const bundlePath=path.join(job,'渲染包');
 const bundleDir=fs.existsSync(path.join(bundlePath,'index.html'))?bundlePath:await bundle({entryPoint:path.join(snapshot,'src/index.ts'),outDir:bundlePath,rootDir:root,publicDir:path.join(snapshot,'empty-public'),enableCaching:false,rspack:false,
 webpackOverride:config=>({...config,resolve:{...config.resolve,modules:[path.join(root,'node_modules'),'node_modules']}}),onProgress:p=>{state.bundleProgress=p;save();}});
 const publicPath=path.join(bundleDir,'public'),mediaRoot=state.public_dir||path.join(root,'public');if(!fs.existsSync(publicPath))fs.symlinkSync(mediaRoot,publicPath,'junction');else if(!fs.lstatSync(publicPath).isSymbolicLink()){fs.rmdirSync(publicPath);fs.symlinkSync(mediaRoot,publicPath,'junction');}
 for(const row of state.jobs){if(row.state!=='done'){row.state='queued';row.progress=0;delete row.error;}}
 state.phase='rendering';save();
 const serveUrl=bundleDir;
 const browser=await openBrowser('chrome',{logLevel:'error',chromiumOptions:{gl:'angle'}});
 try{
  const compositions=await getCompositions(serveUrl,{puppeteerInstance:browser,logLevel:'error'});
  let next=0,active=0;
  async function worker(){while(next<state.jobs.length){while(active>=capacity().parallelVideos||(active>0&&os.freemem()/1024**3<capacity().reserveGB+(active>=2?4:0)))await new Promise(resolve=>setTimeout(resolve,1500));const jobIndex=next++;const row=state.jobs[jobIndex];if(!row)break;if(row.state==='done')continue;const composition=compositions.find(c=>c.id===row.id);if(!composition)throw Error('Missing '+row.id);
   const budget=capacity();const freeGB=os.freemem()/1024**3;const frameConcurrency=Math.min(budget.framesPerVideo,freeGB>=8?8:freeGB>=6?4:2);active++;
   row.frameConcurrency=frameConcurrency;state.performance={parallelVideos:budget.parallelVideos,frameConcurrency,freeGB:Math.round(freeGB*10)/10,memoryReserveGB:budget.reserveGB};
   row.state='rendering';row.started_at=new Date().toISOString();save();console.log('RENDER_START',row.id);
   let last=0;
   try{
    for(let attempt=0;;attempt++){
     // A fresh local origin avoids reusing connections from a job whose server just closed.
     const port=9231+jobIndex*2+attempt;
     try{await renderMedia({serveUrl,port,composition,puppeteerInstance:browser,outputLocation:path.resolve(job,row.output),codec:'h265',hardwareAcceleration:'required',videoBitrate:'40M',audioBitrate:'320k',audioCodec:'aac',pixelFormat:'yuv420p',colorSpace:'bt709',scale:2,concurrency:frameConcurrency,mediaCacheSizeInBytes:512*1024**2,offthreadVideoCacheSizeInBytes:512*1024**2,imageFormat:'jpeg',jpegQuality:95,overwrite:true,logLevel:'error',timeoutInMilliseconds:120000,
    ffmpegOverride:({args})=>{const encoding=args.some(a=>a==='hevc_nvenc');const extra=encoding?['-rc','vbr','-preset','p5','-maxrate','60M','-bufsize','120M','-tag:v','hvc1']:['-tag:v','hvc1'];return [...args.slice(0,-1),...extra,args[args.length-1]];},
    onProgress:p=>{row.progress=p.progress;row.renderedFrames=p.renderedFrames;row.encodedFrames=p.encodedFrames;if(Date.now()-last>1200){last=Date.now();save();}}
     });break;}
     catch(error){
      const localUrl=`http://localhost:${port}/index.html`;
      const portBusy=attempt<10&&error.message.includes('is not available');
      const noResponse=attempt===0&&error.message.includes(localUrl)&&error.message.includes('got no response');
      if(!portBusy&&!noResponse)throw error;
      console.log('RENDER_RETRY',row.id,error.message);
      await new Promise(resolve=>setTimeout(resolve,portBusy?100:1000));
     }
    }
    row.state='done';row.progress=1;row.bytes=fs.statSync(path.resolve(job,row.output)).size;row.finished_at=new Date().toISOString();console.log('RENDER_DONE',row.id);}
   catch(e){row.state='failed';row.error=errorText(e);console.error('RENDER_FAILED',row.id,row.error);}
   active--;save();
  }}
  await Promise.all([worker(),worker(),worker()]);
  state.phase=state.jobs.some(j=>j.state==='failed')?'completed_with_errors':'done';save();
 }finally{await browser.close({silent:true});}
}
main().catch(e=>{state.phase='failed';state.error=errorText(e);save();console.error(state.error);process.exitCode=1;});
