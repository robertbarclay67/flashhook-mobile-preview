(()=>{
'use strict';
const $=s=>document.querySelector(s);
const screenEl=$('#screen'),dock=$('#dock'), overlay=$('#overlay'),dialog=$('.dialog');
const paths={
home:'M3 10l9-7 9 7v10a1 1 0 0 1-1 1h-5v-8H9v8H4a1 1 0 0 1-1-1z',projects:'M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18',create:'M12 5v14M5 12h14',
devices:'M11 17H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h13a2 2 0 0 1 2 2v1M7 20h4m-2 0v-3M15 10h6a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-6a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1M18 18h.1',
settings:'M9 5.4l1.1-3h3.8l1.1 3 1.8 1 3.1-.5 1.8 3.3-2 2.3v2l2 2.4-1.8 3.2-3.1-.6-1.8 1-1.1 2.5h-3.8L9 19.2l-1.8-1-3.1.6-1.8-3.2 2-2.4v-2L2.3 8.9l1.8-3.3 3.1.5zM15.4 12a3.4 3.4 0 1 1-6.8 0 3.4 3.4 0 0 1 6.8 0',
laptop:'M4 16V6a1 1 0 0 1 1-1h14a1 1 0 0 1 1 1v10M2 17h20l-2 3H4z',
desk:'M3 5a1 1 0 0 1 1-1h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM12 17v4m-4 0h8',
arrow:'M4 12h16m-7-7 7 7-7 7',back:'M20 12H4m7-7-7 7 7 7',next:'M9 5l7 7-7 7',close:'M6 6l12 12M6 18 18 6',clock:'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0M12 6v6l4 2',
cube:'M12 2L3 7v10l9 5 9-5V7zM3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5',
layers:'M12 2 2 7l10 5 10-5zM2 12l10 5 10-5M2 17l10 5 10-5',
check:'M4 12l5 5L20 6',refresh:'M21 4v6h-6M3 20v-6h6M20.5 10A9 9 0 0 0 4 7m-.5 7A9 9 0 0 0 20 17',
pause:'M8 5v14M16 5v14',wire:'M2 8Q12 0 22 8M5 12q7-6 14 0M8 16q4-4 8 0M12 20h.1',
grid:'M6 5h12a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1M9 9h6v6H9zM9 2v3m6-3v3m-6 14v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
shield:'M12 2l8 3v6q0 7-8 11-8-4-8-11V5zM8 11l3 3 5-5',pen:'M4 20l4-1L21 6l-3-3L5 16zM15 6l3 3',history:'M3 5v5h5M3.5 10a9 9 0 1 1 2 8M12 7v5l3 2',info:'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0M12 11v5m0-9v.4',
sliders:'M4 7h7m5 0h4M4 17h4m5 0h7M16 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M13 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0',
light:'M7 21l2-12h6l2 12M8 9h8M9 9V5l3-2 3 2v4M5 21h14M3 5l2 1M19 6l2-1M9 15l6-2',
write:'M5 3h14v18H5zM9 8h6M9 12h6M9 16h3',flask:'M9 3h6M10 3v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3M8 13h8',
phone:'M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zM10 18h4',
tablet:'M4 2h16a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zM10 18h4',
list:'M4 6h16M4 12h16M4 18h16',compact:'M3 5h18M3 10h18M3 15h18M3 20h18',
smallgrid:'M3 3h5v5H3zM10 3h5v5h-5zM17 3h4v5h-4zM3 10h5v5H3zM10 10h5v5h-5zM17 10h4v5h-4zM3 17h5v4H3zM10 17h5v4h-5zM17 17h4v4h-4z',
power:'M5 6a9 9 0 1 0 14 0M12 2v10',zap:'M13 2 4 14h7l-1 8 10-13h-8z'
};
const ic=(name,size='')=>`<svg aria-hidden="true" class="ic ${size}" viewBox="0 0 24 24"><path d="${paths[name]}"/></svg>`;
const logo=`<svg aria-hidden="true" class="logo" viewBox="0 0 36 36"><path d="M12 29h-2a8 8 0 0 1-2-15.6A10.2 10.2 0 0 1 28.1 15a7.1 7.1 0 0 1-1.3 14H23" fill="none" stroke="currentColor" stroke-linecap="round" stroke-width="3.3"/><path d="M21 8 10 21h7l-2 10 11-14h-7z" fill="currentColor"/></svg>`;
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const btn=(act,label,cls='primary',extra='')=>`<button class="${cls}" data-act="${act}" ${extra}>${label}</button>`;
const action=(act,label,icon='arrow')=>btn(act,`${label}${ic(icon)}`);
const head=(label,sub='',end='')=>`<div class="pagetop"><div class="grow"><h1 class="clip">${label}</h1>${sub?`<p>${sub}</p>`:''}</div>${end}</div>`;
const group=(...items)=>`<div class="group">${items.join('')}</div>`;
const ico=(icon,color='')=>`<span class="ico ${color}">${ic(icon)}</span>`;
const copy=(title,sub='')=>`<span class="copy"><span class="name wrap">${title}</span>${sub?`<span class="sub wrap">${sub}</span>`:''}</span>`;
const item=(act,icon,title,sub='',color='')=>btn(act,(icon==='ship'?`<span class="ico ship">${boat()}</span>`:ico(icon,color))+copy(title,sub)+ic('next','sm'),'item');
const read=(icon,title,sub,color='')=>`<div class="item">${ico(icon,color)}${copy(title,sub)}</div>`;
const lockline=(s='Printing stays manual in Studio')=>`<div class="footline">${ic('shield','sm')}${s}</div>`;
const tab=(act,label,selected,small='')=>btn(act,`<span>${label}</span>${small?`<small>${small}</small>`:''}`,'',`aria-pressed="${selected}"`);
const navTitles={home:'Home',projects:'Projects',create:'Create',devices:'Devices',settings:'Settings'};
const variants=['Single STL','AMS','No AMS'];

const boat=()=>'<img alt="Harbor tugboat illustration" src="/phone-tug.svg">';
const modes=['stl','ams','no-ams'];
const text=(s='')=>esc(String(s||'').replaceAll('_',' '));
const title=s=>text(s).replace(/^./,l=>l.toUpperCase());
const advanced=(label='Full AI Director controls',section='')=>`<a class="secondary" href="/director.html${section&&projectId?'#project='+encodeURIComponent(projectId)+'&section='+encodeURIComponent(section):''}">${esc(label)}</a>`;
const bar=(parent='')=>`<header class="bar">${parent?btn(parent,ic('back')+(navTitles[parent]||({director:'AI Director',inventory:'AI tool inventory',updates:'Updates',pair:'Pair a device'})[parent]||'Back'),'back'):`<span class="logoWrap">${logo}<strong>My AI Cloud</strong></span>`}
${btn('refresh',`<span class="tag">${ic('refresh','sm')}${data?.demo?'Simulation':'Refresh'}</span>`,'previewBtn','aria-label="Refresh status"')}</header>`;
let data, csrf='', page=globalThis.location?.hash==='#settings'?'settings':'home', projectId, deviceId, mode='ams', busy=false, fetching=null;
let lastHtml='', toastTimer, focusBefore, formContext='', generation=0;
let projectTab='overview',deviceTab='overview',directorTab='work',toolFilter='detected',inventoryModule='',inventoryCategory='',toolPage=0,projectListPage=0;
let maintenanceStatus=null,maintenanceBusy=false,referenceView=null,printView=null;
const pageSize=5;
const routeStamp=Date.now();
const sectionTabs=(name,options,selected)=>`<div class="tabs sectionTabs n${options.length}" role="group" aria-label="${name}">${options.map(([k,label])=>tab(name+':'+k,label,selected===k)).join('')}</div>`;
const shortTitle=(s,limit=85)=>esc(String(s||'').slice(0,limit))+(String(s||'').length>limit?'…':'');
const pageActions=(total,offset,prefix)=>total>pageSize?`<div class="row between pager">${btn(prefix+':prev','Previous','secondary',offset===0?'disabled':'')}<span class="small muted">${offset*pageSize+1}–${Math.min(total,(offset+1)*pageSize)} of ${total}</span>${btn(prefix+':next','Next','secondary',(offset+1)*pageSize>=total?'disabled':'')}</div>`:'';
const reviewKey=w=>JSON.stringify([w?.id,w?.state,w?.review?.id,w?.review?.expires,w?.tasks?.asset?.jobId,w?.referenceDecision]);
const referenceKey=w=>JSON.stringify([w?.id,w?.tasks?.asset?.state,w?.tasks?.asset?.jobId,w?.referenceDecision]);
const printKey=w=>JSON.stringify([w?.id,w?.dispatchId,w?.tasks?.asset?.state,w?.tasks?.asset?.jobId,data.slicing?.batches?.[w?.id]?.id,data.slicing?.batches?.[w?.id]?.stage]);
const seen=new Map();
const node=id=>data.nodes?.find(n=>n.id===id);
const workers=()=>[...(data.slicing?.workers||[]),...(data.slicing?.localStudio?[data.slicing.localStudio]:[])];
const worker=id=>workers().find(w=>w.id===id);
const local=n=>n.transport==='local';
const connected=n=>{
  const agent=worker(n.id)?.agent,age=data.devices?.[n.id]?.age;
  return local(n)||(agent ? agent.online===true&&!(age>=15) : age!=null&&age<15);
};
const devices=()=>data.nodes||[];
const interfaceDevices=()=>data.interfaces?.devices||[];
const fleet=()=>[...devices(),...interfaceDevices()];
const fleetNode=id=>node(id)||interfaceDevices().find(n=>n.id===id);
const interfaceNode=n=>n?.role==='interface';
const fleetOnline=n=>interfaceNode(n)?n.online===true:connected(n);
const layouts=['list','compact','large','small'];
const storageGet=k=>{try{return globalThis.localStorage?.getItem(k)||'';}catch(e){return '';}};
const storageSet=(k,v)=>{try{globalThis.localStorage.setItem(k,v);return storageGet(k)===v;}catch(e){return false;}};
const storageRemove=k=>{try{globalThis.localStorage.removeItem(k);}catch(e){}};
const interfaceKeyName='my-ai-cloud.interface-key.v1';
const interfaceKey=()=>{const k=storageGet(interfaceKeyName);return /^[a-f0-9]{64}$/.test(k)?k:'';};
const storedLayout=storageGet('my-ai-cloud.device-layout');
let deviceLayout=layouts.includes(storedLayout)?storedLayout:'list';
const canRegister=()=>deviceAccess()&&!!data.interfaces&&!data.interfaces.current;
const displayKind=n=>({phone:'Phone',tablet:'Tablet',desktop:'Desktop',laptop:'Laptop',display:'Display'}[n.kind]||'Display');
const displayOS=n=>({android:'Android',ios:'iOS / iPadOS',windows:'Windows',linux:'Linux',macos:'macOS',other:'Other'}[n.platform]||'Other');
const isThisDisplay=n=>interfaceNode(n)&&data.interfaces?.current===n.id;
function fleetIcon(n){
  if(interfaceNode(n))return ({phone:'phone',tablet:'tablet',desktop:'desk',laptop:'laptop',display:'desk'})[n.kind]||'devices';
  const inv=data.devices?.[n.id]?.inventory;
  if(inv?.platform==='linux')return 'grid';
  return local(n)?'desk':'laptop';
}
const mobileDevice=n=>interfaceNode(n)&&['phone','tablet'].includes(n.kind);
const clientRole=n=>mobileDevice(n)?'Mobile coordinator':'Workspace client';
const fleetRole=n=>interfaceNode(n)?displayKind(n)+' · '+displayOS(n):role(n);
function browserHardware(){
  const n=globalThis.navigator||{},screen=globalThis.screen||{};
  return {threads:n.hardwareConcurrency,memoryGiB:n.deviceMemory,screenW:screen.width,screenH:screen.height,touchPoints:n.maxTouchPoints,
    features:{wasm:typeof WebAssembly==='object',webgpu:!!n.gpu,fileAccess:typeof File==='function'&&typeof Blob==='function',shareSheet:typeof n.share==='function'}};
}

const presence=n=>interfaceNode(n)?(fleetOnline(n)?'Active':'Not active'):(fleetOnline(n)?'Online':'Offline');

const jobs=()=>data.workflows||[];
const project=()=>jobs().find(w=>w.id===projectId);
const batch=w=>{
  const b=data.slicing?.batches?.[w?.id];
  return b?.jobId && b.jobId===w?.tasks?.asset?.jobId ? b : null;
};
const current=()=>batch(project())?.variants?.[mode];
const retryable=v=>v?.stage==='cancelled' && v.retryable===true && v.plates?.length>0 &&
  v.plates.every(p=>p.id&&p.stage==='cancelled');
const tagFor=stage=>({review:'Review ready',ready:'File ready',awaiting_review:'Review plan',needs_attention:'Needs attention'}[stage] ||title(stage||'Pending'));
const tags=['blocked','review','slicing','queued','approved','ready','cancelled'];
const score=v=>tags.includes(v?.stage)?tags.indexOf(v.stage):tags.length;
const activeMode=w=>['ams','stl','no-ams'].sort((a,b)=>score(batch(w)?.variants?.[a])-score(batch(w)?.variants?.[b]))[0];
const tug=w=>/\btugboat\b/i.test(w?.brief||'');
const jobName=w=>esc(w.name||w.title||w.brief||'Untitled project');
const statusFor=(w,m)=>{
  const b=batch(w),v=b?.variants?.[m],stage=v?.stage||b?.stage||w.state;
  const plate=v?.plates?.find(p=>p.stage===stage)||v?.plates?.[0];
  const device=plate?.node==='any-studio'?'Any available device':node(plate?.node)?.label||plate?.label;
  const destination=worker(plate?.node);
  let reason=plate?.message||v?.message||(v ? '' : b?.message);
  if(stage==='queued' && destination){
    if(destination.agent?.online===false)reason='Agent offline. Check the private connection and resume sharing.';
    else if(!destination.ready)reason=destination.message||'Waiting for Bambu Studio.';
    else if(!destination.printers?.includes(b.printer))reason='Check the printer profile in Bambu Studio.';
    else reason='Waiting for the device to claim the plate.';
  }
  const blocked=stage==='blocked'||stage==='failed'||stage==='needs_attention';
  const badge=`<span class="status ${blocked?'wait': ['queued','slicing','planning'].includes(stage)?'busy':''}">${ic(blocked?'info':stage==='review'?'layers': ['approved','completed','ready'].includes(stage)?'check':'clock','sm')}${tagFor(stage)}</span>`;
  return {v,stage,device,blocked,badge,reason:esc(reason||(blocked?'No reason reported. Check the device and file in AI Director.':''))};
};
const palette=colors=>`<span class="swatches">${(colors||[]).filter(c=>/^#[\da-f]{6}$/i.test(c)).map(c=>`<svg viewBox="0 0 18 18" aria-label="${c}"><rect x="1" y="1" width="16" height="16" rx="5" fill="${c}" stroke="#ffffff66"/></svg>`).join('')}</span>`;
const available=n=>`<span class="cond"><i class="dot ${connected(n)?'live':'gold'}"></i>${connected(n)?'Online':'Offline'}</span>`;
const deviceTile=n=>btn('node:'+esc(n.id),`<span class="row between">${ic(local(n)?'desk':'laptop','dtype')}${available(n)}</span><span class="grow"><span class="name clip">${esc(n.label)}</span><span class="subline">${local(n)?'Coordinator':worker(n.id)?.agent?.platform==='linux'?'Linux agent':'Cloud agent'}</span></span>`,'tile');
const count=()=>`${fleet().filter(fleetOnline).length} of ${fleet().length} online`;
const illustration=w=>`<span class="art">${tug(w)?boat():ic('cube')}</span>${tug(w)?'<span class="illus">Illustration</span>':''}`;
const compactName=w=>w.name||w.title ? jobName(w) : esc(w.brief?.replace(/^create (?:a |an )?/i,'').split(/ (?:with|for|and) /i)[0].replace(/^./,c=>c.toUpperCase())||'Untitled project');
function home(){
  const attention=w=>{
    const stage=batch(w)?.variants?.[activeMode(w)]?.stage;
    if(w.tasks?.asset?.state==='awaiting_selection' || ['awaiting_approval','awaiting_review','needs_attention'].includes(w.state) || ['review','blocked'].includes(stage))return 0;
    if(['planning','queued_for_capacity','preparing','running','queued'].includes(w.state)||['slicing','queued'].includes(stage))return 1;
    return 2;
  };
  const sorted=[...jobs()].sort((a,b)=>attention(a)-attention(b)||(b.updated||b.created||0)-(a.updated||a.created||0));
  const focus=sorted.find(w=>attention(w)<2);
  const a=data.slicing?.coordinatorAgent;
  let work='';
  if(focus){
    const m=activeMode(focus),status=statusFor(focus,m),waiting=focus.tasks?.asset?.state==='awaiting_selection'&&!focus.referenceDecision;
    work='<h2>Needs your attention</h2><div class="card stack tight hero attention">'+
      '<div class="row between"><span class="status '+(waiting||status.blocked?'wait':'busy')+'">'+(waiting?'Reference needed':tagFor(status.stage))+'</span><span class="small muted">'+(status.v?'Print files':'Project')+'</span></div>'+
      '<h3 class="wrap">'+compactName(focus)+'</h3>'+
      (status.reason?'<p class="reason wrap">'+status.reason+'</p>':waiting?'<p>Choose a reference to continue 3D generation on '+esc(node(focus.tasks.asset.nodeId)?.label||'the asset worker')+'.</p>':'')+
      action('project:'+esc(focus.id),'Review project')+'</div>';
  }
  const recent=sorted.filter(w=>w!==focus).slice(0,2);
  return bar()+head('Home','Your personal AI network',a?.version?'<span class="status">v'+esc(a.version)+'</span>':'')+
    '<div class="stack"><div class="card networkSummary stack tight"><div class="row between"><div><p>Network status</p><h1>'+count()+'</h1></div>'+ico('devices','green')+'</div>'+
    btn('devices','View devices '+ic('next','sm'),'link')+'</div>'+
    (work||(!jobs().length?'<div class="card stack"><h2>Ready to plan</h2><p>Choose the devices for your first project.</p>'+action('create','New project')+'</div>':''))+
    (recent.length?'<div class="row between"><h2>Recent projects</h2>'+btn('projects','View all','link')+'</div>'+group(...recent.map(projectRow)):'')+'</div>';
}
function projectRow(w){
  const m=activeMode(w),status=statusFor(w,m);
  return item('project:'+esc(w.id),tug(w)?'ship':'cube',`<span class="short">${jobName(w)}</span>`,w.tasks?.asset?.state==='awaiting_selection'&&!w.referenceDecision?'Reference needed':(status.v?variants[modes.indexOf(m)]+' · ':'')+tagFor(status.stage),status.blocked?'amber':'');
}
function projectsPage(){
  const rows=[...jobs()].sort((a,b)=>(b.updated||b.created||0)-(a.updated||a.created||0));
  projectListPage=Math.max(0,Math.min(projectListPage,Math.ceil(rows.length/pageSize)-1));
  return bar()+head('Projects',rows.length+' projects',btn('create',ic('create','sm')+'New','link'))+
    (rows.length?group(...rows.slice(projectListPage*pageSize,(projectListPage+1)*pageSize).map(projectRow))+pageActions(rows.length,projectListPage,'project-page'):'<p>No projects yet.</p>');
}
const key=()=>JSON.stringify([projectId,batch(project())?.id,mode,current()?.sha256,current()?.stage,current()?.plates?.map(p=>[p.id,p.stage,p.stats?.sha256])]);
const reviewed=p=>seen.get(key()+p.id)>Date.now();
const plateSummary=p=>`Plate ${esc(p.plate||1)} · ${esc(p.stats?.time||tagFor(p.stage))}`;
function projectPage(){
  const w=project(); if(!w)return projectsPage();
  const a=w.tasks?.asset||{},t=w.tasks?.writing||{};
  const context=bar('projects')+head(compactName(w),tagFor(w.state))+
    sectionTabs('project-tab',[['overview','Overview'],['tasks','Tasks'],['print','Print files'],['history','History']],projectTab);
  if(projectTab==='print')return context+printPage();
  const review=w.review&&!w.review.otherSession&&w.review.id&&w.review.expires>Date.now()/1000;
  const waiting=a.state==='awaiting_selection'&&!w.referenceDecision;
  const queueable=['awaiting_review','awaiting_approval'].includes(w.state)||w.resumeRequired;
  const manage=waiting?group(item('references','layers','Choose a reference','Review the actual Shapecast images','amber')):
    review?group(item('review-plan','shield','Review exact request','Approve before running either task','amber')):
    queueable?group(item('queue-plan','layers','Queue for validation','Review planned devices and request','amber')):'';
  if(projectTab==='tasks')return context+`<div class="stack">
    <div class="card stack tight"><div class="row between"><h2>3D asset</h2><span class="status">${tagFor(a.state)}</span></div><p>${esc(node(a.nodeId)?.label||'Unassigned')} · Shapecast</p>
    ${a.diagnostic?'<p class="caption wrap">'+esc(a.diagnostic)+'</p>':''}
    ${a.jobId?'<p class="wrap small">Job '+esc(a.jobId)+'</p>':''}
    ${w.referenceDecision?'<p class="caption">Reference '+esc(w.referenceDecision.number)+' · '+esc(w.referenceDecision.status)+'. Check the existing job before taking another action.</p>':''}
    ${waiting?btn('references','View references'):''}${w.dispatchId?btn('reconcile','Check existing job record','secondary'):''}
    ${a.state==='failed'||w.state==='needs_attention'?advanced('Advanced recovery controls','tasks'):''}</div>
    <div class="card stack tight"><div class="row between"><h2>Writing</h2><span class="status">${tagFor(t.state)}</span></div><p>${esc(node(t.nodeId)?.label||'Unassigned')} · Qwen</p>
    ${w.plan?.writingTask?'<p class="wrap">'+esc(w.plan.writingTask)+'</p>':''}
    ${t.output?'<pre class="output">'+esc(t.output)+'</pre>':t.diagnostic?'<p class="caption wrap">'+esc(t.diagnostic)+'</p>':'<p>Writing starts after approval.</p>'}
    ${t.started?'<p>Started '+localDate(t.started)+(t.finished?' · Finished '+localDate(t.finished):'')+'</p>':''}</div>${manage}</div>`;
  if(projectTab==='history'){
    const taskRows=[['Plan',w.planner,w.planningTiming||{}],['3D asset',a.nodeId,a],['Writing',t.nodeId,t]];
    return context+'<div class="stack">'+group(...taskRows.map(([label,n,task])=>read(label==='Writing'?'write':'clock',label+' · '+esc(node(n)?.label||'Unassigned'),(task.started?'Started '+localDate(task.started):'Not started')+(task.finished?' · Finished '+localDate(task.finished):'') )))+
      (w.assetAttempts?.length?'<p class="caption">'+w.assetAttempts.length+' previous asset attempt(s)</p>':'')+advanced('Advanced project history','tasks')+'</div>';
  }
  const steps=['planning','awaiting_review','awaiting_approval','running','completed'];
  const phase=w.state==='queued_for_capacity'||w.state==='preparing'?1:w.state==='queued'?3:steps.indexOf(w.state);
  return context+`<div class="stack"><div class="card stack tight"><p class="wrap">${esc(w.brief||'')}</p>
    ${w.plan?.summary?'<p class="wrap">'+esc(w.plan.summary)+'</p>':''}
    <div class="flowProgress" aria-label="Project progress">${steps.map((_,i)=>'<i class="'+(i<phase?'done':i===phase?'now':'')+'"></i>').join('')}</div><p class="small">Plan · Queue · Approve · Generate · Results</p>
    ${w.diagnostic?'<p class="caption wrap">'+esc(w.diagnostic)+'</p>':''}
    ${w.review?.otherSession?'<p class="caption warn">Review belongs to another browser session. Queue a fresh review here if needed.</p>':''}</div>
    ${manage}
    ${group(item('project-tab:tasks','cube','3D asset',esc(node(a.nodeId)?.label||'Unassigned')+' · '+tagFor(a.state)),item('project-tab:tasks','write','Writing',esc(node(t.nodeId)?.label||'Unassigned')+' · '+tagFor(t.state)),item('project-tab:print','layers','Print files',batch(w)?tagFor(batch(w).stage):'Prepare after the mesh finishes'))}
    ${queueable||['planning','queued_for_capacity','preparing','queued'].includes(w.state)?btn('cancel-project','Cancel before dispatch','secondary'):''}</div>`;
}
function printPage(){
  const w=project(); if(!w)return projectsPage();
  const b=batch(w),s=statusFor(w,mode),v=s.v,plates=v?.plates||[];
  if(!b)return `<div class="stack"><div class="card stack"><h2>Print files</h2><p>${w.tasks?.asset?.state==='completed'?'Choose the saved source model, printer and color recipe before preparing files.':'Print files become available when the mesh finishes.'}</p>${w.tasks?.asset?.state==='completed'&&data.slicing?.enabled?btn('prepare-print','Prepare print files'):btn('project-tab:tasks','Check task progress','secondary')}</div></div>`;
  const tabs=`<div class="tabs" role="group" aria-label="Print versions">${modes.map((m,i)=>tab('mode:'+m,variants[i],mode===m,b.variants?.[m]?tagFor(b.variants[m].stage):'Unavailable')).join('')}</div>`;
  let actions='';
  if(v?.sha256 && (v.stage==='ready'||retryable(v))){
    actions=action('send',retryable(v)?'Retry slicing':'Choose slicing device');
  } else if(['review','approved'].includes(s.stage)){
    actions=group(...plates.filter(p=>p.stats).map((p,i)=>item('layer:'+esc(p.id),'layers',plateSummary(p),`${reviewed(p)?'Reviewed · ':''}${esc(p.stats.layers)} layers · ${esc(p.stats.filament||'')} · View samples`,reviewed(p)?'green':'')));
    if(s.stage==='review' && plates.length>0 && plates.every(reviewed))actions+=action('approval','Review approval');
    if(s.stage==='approved')actions+=group(...plates.filter(p=>p.stats?.sha256).map(p=>item('studio:'+esc(p.id),'desk',
      'Open plate '+esc(p.plate||1)+' in Studio',esc(p.openStatus||p.label||'Manual printing only'))));
  } else if(s.blocked || s.stage==='queued'){
    actions=(s.device&&node(plates[0]?.node)?action('node:'+esc(plates[0].node),'Check '+esc(s.device)) :action('devices','Check devices'))+advanced('Advanced print controls','print');
  }
  return `<div class="stack tight">${tabs}<div class="card job">
    <div class="row between"><h3>${['Single color','AMS assembly','No AMS parts'][modes.indexOf(mode)]}</h3>${s.badge}</div>
    ${s.reason?`<p class="caption wrap ${s.blocked?'warn':''}">${s.reason}</p>`:''}
    ${s.device?`<div class="row small">${ic('laptop','sm')}${esc(s.device)}</div>`:''}
    ${v?.sha256?`<div class="row between"><strong>${plates.length} plate${plates.length===1?'':'s'}</strong>${palette(v.colors)}</div>
    <p>${esc(v.dimensions?.join(' × ')||'Unknown size')} mm assembled</p>`:''}
    </div>${actions}${v?.sha256&&b.stage==='prepared'?btn('download-print','Download this version','secondary'):''}${lockline()}${b.stage!=='waiting'&&b.stage!=='preparing'&&!Object.values(b.variants||{}).some(v=>v.plates?.some(p=>['queued','slicing'].includes(p.stage)))&&w.tasks?.asset?.state==='completed'&&data.slicing?.enabled?btn('prepare-print','Prepare a new set','secondary'):''}${advanced('Advanced print controls','print')}</div>`;
}


const tools={qwen:'Qwen',ollama:'Ollama',shapecast:'Shapecast',meshy:'Meshy desktop',meshmixer:'Meshmixer',meshlab:'MeshLab',blender:'Blender',freecad:'FreeCAD',openscad:'OpenSCAD',bambu:'Bambu Studio',orca:'OrcaSlicer',prusa:'PrusaSlicer',cura:'UltiMaker Cura',resolve:'DaVinci Resolve',comfyui:'ComfyUI',ltxdesktop:'LTX Desktop',wan2gp:'Wan2GP',pinokio:'Pinokio',
obs:'OBS Studio',ffmpeg:'FFmpeg',audacity:'Audacity',reaper:'REAPER',lmms:'LMMS',
whisper:'Whisper CLI',piper:'Piper TTS',kdenlive:'Kdenlive',shotcut:'Shotcut',gimp:'GIMP',krita:'Krita',inkscape:'Inkscape',libreoffice:'LibreOffice',
xtoolstudio:'xTool Studio',xcs:'xTool Creative Space (legacy)',lightburn:'LightBurn',cricut:'Cricut Design Space',
kicad:'KiCad',arduino:'Arduino IDE',arduinocli:'Arduino CLI',platformio:'PlatformIO',espidf:'ESP-IDF'};
const toolGroups={'AI planning & 3D generation':['qwen','ollama','shapecast','meshy'],'AI image & video':['comfyui','ltxdesktop','wan2gp'],'Mesh, modeling & CAD':['meshmixer','meshlab','blender','freecad','openscad'],'Slicing':['bambu','orca','prusa','cura'],'Video & capture':['resolve','obs','ffmpeg','kdenlive','shotcut'],'Audio & speech':['audacity','reaper','lmms','whisper','piper'],'Artwork & graphics':['gimp','krita','inkscape'],'Documents':['libreoffice'],
'Laser & craft':['xtoolstudio','xcs','lightburn','cricut'],'Electronics & firmware':['kicad','arduino','arduinocli','platformio','espidf'],'Launchers':['pinokio']};
const numeric=x=>Number.isFinite(x);
const unit=(x,u)=>numeric(x)?esc(x)+u:'—';
const localDate=x=>numeric(x)?esc(new Date(x*1000).toLocaleString()):'—';
const uptime=x=>numeric(x)?Math.floor(x/86400)+'d '+Math.floor(x%86400/3600)+'h '+Math.floor(x%3600/60)+'m':'—';
const pairMetric=(label,value)=>'<div class="row between"><span>'+label+'</span><b class="wrap">'+value+'</b></div>';
function detailMetrics(d,on){
  const h=d?.inventory?.hardware;
  if(!h)return '<p class="caption">Detailed sensor report unavailable. Enable inventory sharing and update this agent.</p>';
  const current=on&&numeric(h.sampledAt)&&Math.abs(Date.now()/1000-h.sampledAt)<90;
  const value=(v,u)=>current?unit(v,u):'—';
  return '<p class="caption">Hardware sample · '+localDate(h.sampledAt)+(current?'':' · stale or offline')+'</p>'+
    pairMetric('CPU temperature',value(h.cpuTempC,' °C'))+
    pairMetric('GPU temperature',value(h.gpuTempC,' °C'))+
    pairMetric('GPU power',value(h.gpuPowerW,' W'))+
    pairMetric('RAM available',current?gib(h.ramAvailableMiB):'—')+
    pairMetric('GPU VRAM used',current&&numeric(h.vramUsedMiB)?gib(h.vramUsedMiB)+' / '+gib(h.vramTotalMiB):'—')+
    (numeric(h.gttTotalMiB)?pairMetric('GPU GTT (shared)',current?gib(h.gttUsedMiB)+' / '+gib(h.gttTotalMiB):'—'):'')+
    pairMetric('Home disk free',current&&numeric(h.diskFreeMiB)?gib(h.diskFreeMiB)+' / '+gib(h.diskTotalMiB):'—')+
    pairMetric('Uptime',current?uptime(h.uptimeSeconds):'—');
}
function qwenMetrics(p){
  if(!p)return '<p class="caption">No measured Qwen job since agent start.</p>';
  return '<p class="caption">Last successful '+(p.operation==='plan'?'plan':'writing')+' · '+localDate(p.sampledAt)+'</p>'+
    pairMetric('Generation',numeric(p.evalNs)&&p.evalNs>0?(p.evalCount/(p.evalNs/1e9)).toFixed(1)+' tokens/s':'—')+
    pairMetric('Output tokens',unit(p.evalCount,''))+
    pairMetric('Prompt tokens',unit(p.promptCount,''))+
    pairMetric('Prompt processing',numeric(p.promptCount)&&numeric(p.promptNs)&&p.promptNs>0?(p.promptCount/(p.promptNs/1e9)).toFixed(1)+' tokens/s':'—')+
    pairMetric('Ollama duration',numeric(p.totalNs)?(p.totalNs/1e9).toFixed(2)+' s':'—')+
    pairMetric('Model load',numeric(p.loadNs)?(p.loadNs/1e9).toFixed(2)+' s':'—');
}
const workflowTools={
  flash:{name:'Flash-Hook',summary:'Music, comedy, creator, venture and teleprompter',keys:['qwen','ollama','comfyui','ltxdesktop','wan2gp','pinokio','resolve','obs','ffmpeg','audacity','reaper','lmms','whisper','piper','kdenlive','shotcut','gimp','krita','inkscape','libreoffice','shapecast','meshy','blender']},
  cortex:{name:'Cortex Workshop',summary:'3D printing, laser, vinyl and artwork preparation',keys:['qwen','shapecast','meshy','meshmixer','meshlab','blender','freecad','openscad','bambu','orca','prusa','cura','comfyui','gimp','krita','inkscape','xtoolstudio','xcs','lightburn','cricut']},
  r2:{name:'R2 project',summary:'Droid CAD, electronics, firmware and voice',keys:['qwen','ollama','piper','whisper','shapecast','blender','freecad','openscad','meshlab','bambu','orca','kicad','arduino','arduinocli','platformio','espidf','inkscape']}
};
function assetTools(filter){
  inventoryModule=filter||'';inventoryCategory='';toolFilter='detected';toolPage=0;navigate('inventory');
}
function inventoryPage(){
  const view=workflowTools[inventoryModule], keys=view?.keys;
  const choices=Object.entries(toolGroups).filter(([_,names])=>!keys||names.some(k=>keys.includes(k)));
  const reports=k=>devices().map(n=>({n,t:data.devices?.[n.id]?.inventory?.tools?.[k]})).filter(x=>x.t?.detected);
  const items=choices.filter(([cat])=>!inventoryCategory||cat===inventoryCategory).flatMap(([_,names])=>names.filter(k=>!keys||keys.includes(k))).filter(k=>toolFilter!=='detected'||reports(k).length);
  if(toolFilter==='prospect')return bar('settings')+head('AI tool inventory','Unqualified prospects')+sectionTabs('tool-filter',[['detected','Detected'],['all','All tools'],['prospect','Prospects']],toolFilter)+group(read('cube','Videosly.ai','Prospect · not qualified or connected','gray'));
  toolPage=Math.max(0,Math.min(toolPage,Math.ceil(items.length/pageSize)-1));
  return bar('settings')+head(view?view.name+' tools':'AI tool inventory','Detected software across your devices')+
    '<div class="stack">'+sectionTabs('tool-filter',[['detected','Detected'],['all','All tools'],['prospect','Prospects']],toolFilter)+
    group(item('tool-modules','grid',view?view.name:'All workflows','Filter by Flash-Hook, Cortex or R2'),item('tool-categories','sliders',inventoryCategory||'All categories','Choose a tool category'),item('qualification-queue','check','Qualification queue','Detected tools awaiting a supported adapter'),item('export-inventory','layers','Export qualification inventory','Save a private fleet report for evaluation'))+
    (items.length?group(...items.slice(toolPage*pageSize,(toolPage+1)*pageSize).map(k=>{
      const rs=reports(k);
      return read('cube',tools[k],rs.length?rs.map(({n,t})=>esc(n.label)+' · '+toolLabel(t)).join(' · ')+(rs.filter(x=>x.t.available).length>1?' · Multiple ready devices':''):'No detection in shared inventory',rs.some(x=>x.t.available)?'green':'gray');
    })): '<p>No matching shared detections.</p>')+
    pageActions(items.length,toolPage,'tool-page')+
    '<p>Available means an approved, connected adapter. Detection alone does not grant execution.</p>'+
    (inventoryModule==='cortex'?'<p>LightBurn and legacy XCS are not M2 control adapters.</p>':inventoryModule==='r2'?'<p>No automatic flash, drive or actuator control.</p>':'')+'</div>';
}
function qualificationRows(){
  const result=[];
  for(const n of devices()){
    const inv=data.devices?.[n.id]?.inventory;
    for(const [k,t] of Object.entries(inv?.tools||{})){
      if(Object.hasOwn(tools,k)&&t?.detected&&!t.compatible)result.push({n,k,t});
    }
  }
  return result;
}
const nextToolCheck={
  ollama:'Local runtime · check model/backend with Qwen',
  blender:'Headless cube export and mesh validation',
  openscad:'Scripted 20 mm cube STL and dimension check',
  freecad:'Headless solid creation and STEP export',
  meshmixer:'Manual offline mesh repair and STL export',
  meshlab:'Offline mesh validation and export',
  prusa:'Offline slice with known printer profile; no print',
  orca:'Offline slice with known printer profile; no print',
  cura:'Offline slice with known printer profile; no print',
  resolve:'Local short video import/export; check supported interface',
  ffmpeg:'Tiny silent video encode and decode',
  libreoffice:'Headless document-to-PDF conversion',
  xtoolstudio:'Offline SVG import and artwork review; no laser',
  xcs:'Offline artwork import; no laser',
  cricut:'Offline SVG import and layout review; no cutting',
  lightburn:'Offline artwork export; no machine control',
  kicad:'Synthetic board validation and Gerber export',
  arduino:'Compile a synthetic sketch; no upload',
  arduinocli:'Compile with installed board core; no upload',
  platformio:'Compile with installed toolchain; no upload',
  espidf:'Compile with installed toolchain; no flash',
  comfyui:'Check local API and installed model before sample',
  ltxdesktop:'Local backend and short video sample',
  wan2gp:'Local backend and short video sample',
  pinokio:'Launcher only · qualify individual installed applications'
};
const versionEvidence=t=>{
  const e=t?.versionEvidence;
  const sources={'windows-registry':'Windows registration',rpm:'RPM package',dpkg:'Debian package'};
  return e?.version&&Object.hasOwn(sources,e.source)?'Installed version '+esc(e.version)+' · '+sources[e.source]:'Installed version not reported';
};
function qualificationPage(){
  const rows=qualificationRows();
  const runtimes=rows.filter(({k})=>k==='ollama');
  const candidates=rows.filter(({k})=>k!=='ollama');
  const versions=rows.filter(({t})=>t.versionEvidence).length;
  toolPage=Math.max(0,Math.min(toolPage,Math.ceil(rows.length/pageSize)-1));
  const canScan=deviceAccess()&&devices().some(n=>connected(n)&&data.devices?.[n.id]?.inventory);
  return bar('inventory')+head('Qualification queue',candidates.length+(candidates.length===1?' tool candidate':' tool candidates')+' · '+runtimes.length+(runtimes.length===1?' runtime dependency':' runtime dependencies'))+
    '<div class="stack">'+group(read('check','Installed version evidence',versions+' of '+rows.length+' detections · workflow testing still required',versions?'green':'gray'),
    canScan?item('rescan-fleet','refresh','Rescan reporting devices','Read-only inventory and package metadata'):'')+
    (rows.length?group(...rows.slice(toolPage*pageSize,(toolPage+1)*pageSize).map(({n,k,t})=>
      read('cube',esc(tools[k])+' · '+esc(n.label),versionEvidence(t)+' · '+(k==='ollama'?'Runtime dependency; Qwen is a separate adapter':(t.localApi?'Local API detected · ':'')+(nextToolCheck[k]||'Verify an offline sample and supported interface')),'amber'))):
      '<p>No unqualified detections in the currently reported inventory. Offline devices may need to reconnect and rescan.</p>')+
    pageActions(rows.length,toolPage,'tool-page')+action('export-inventory','Export qualification inventory','layers')+
    '<p>Installed version evidence is not a qualification pass. Workflow checks and separately approved adapters are still required. This list never launches tools, installs packages, or sends jobs to equipment.</p></div>';
}
function exportInventory(){
  if(!data||!$('#offline').hidden||data.demo)return notify('Connect to the live coordinator before exporting inventory.');
  const report={schema:1,exportedAt:new Date().toISOString(),devices:devices().map(n=>{
    const d=data.devices?.[n.id],inv=d?.inventory,a=agentFor(n);
    return {name:n.label,online:connected(n),version:a?.version||null,revision:d?.revision||null,
      inventory:inv||null,performance:d?.performance||null};
  })};
  for(const n of interfaceDevices())report.devices.push({name:n.label,online:n.online,version:null,revision:null,
    deviceRole:mobileDevice(n)?'mobile-coordinator':'workspace-client',kind:n.kind,platform:n.platform,
    uiVersion:data.slicing?.coordinatorAgent?.version||null,inventory:null,performance:null,
    browserHardware:n.browserHardware||null,nativeAgent:false});
  const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'})),a=document.createElement('a');
  a.href=url;a.download='MyAICloud-Qualification-Inventory.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  notify('Private inventory export requested. No app launched.');
}
const gib=x=>Number.isFinite(x)?(x/1024).toFixed(1)+' GiB':'—';
const toolLabel=t=>!t?'Not reported':!t.detected?'Not detected':(!t.compatible?(t.localApi?'Detected · local API responding · adapter not qualified':'Detected · adapter not qualified'):!t.shared?'Detected · private':t.available?'Shared · available':'Shared · unavailable')+(t.versionEvidence?' · '+versionEvidence(t):'');
const agentFor=n=>local(n)?data.slicing?.coordinatorAgent:worker(n.id)?.agent;
const version=a=>a?.version?' · v'+esc(a.version):'';
const role=n=>local(n)?'Coordinator':agentFor(n)?.platform==='linux'?'Linux agent':'Cloud agent';
function linuxUpdateLabel(n){
  const a=agentFor(n),d=data.devices?.[n.id],u=d?.linuxOta;
  if(a?.platform!=='linux')return '';
  if(!u)return ' · One-time OTA setup needed';
  if(!connected(n))return ' · Waiting for connection';
  if(u.status==='failed')return ' · OTA failed · previous code retained';
  if(!u.follow)return ' · OTA paused · local follow disabled';
  if(!u.available)return ' · Following · host archive unavailable';
  if(d?.revision===data.updates?.installed)return ' · Following OTA · current';
  return ' · Following OTA · waiting for idle';
}
function deviceRow(n,showUpdate=false){
  const agent=agentFor(n);
  return item('node:'+esc(n.id),local(n)?'desk':'laptop',esc(n.label),
    `${connected(n)?'Online':'Offline'} · ${role(n)}${version(agent)}${showUpdate?linuxUpdateLabel(n):''}`,connected(n)?'green':'amber');
}
function fleetRow(n,compact=false){
  const status=presence(n),on=fleetOnline(n);
  const description=interfaceNode(n)?fleetRole(n)+' · '+clientRole(n)+(isThisDisplay(n)?' · This device':''):role(n)+version(agentFor(n));
  return item('node:'+esc(n.id),fleetIcon(n),esc(n.label),esc(status)+' · '+description,on?'green':'amber');
}
function fleetGrid(n,small=false){
  const on=fleetOnline(n);
  return btn('node:'+esc(n.id),`${ico(fleetIcon(n),on?'green':'amber')}<span class="name wrap">${esc(n.label)}</span>
    <span class="cond"><i class="dot ${on?'live':'gold'}"></i>${esc(presence(n))}</span>${small?'':'<span class="sub wrap">'+esc(fleetRole(n))+(interfaceNode(n)?'':version(agentFor(n)))+'</span>'}`,'deviceIconTile',`aria-label="${esc(n.label)}, ${esc(presence(n))}, ${esc(fleetRole(n))}"`);
}
function devicesPage(){
  const rows=fleet(),isGrid=['large','small'].includes(deviceLayout);
  const controls=sectionTabs('device-layout',[['list','List'],['compact','Compact'],['large','Large icons'],['small','Small icons']],deviceLayout);
  const list=isGrid?`<div class="deviceGrid ${deviceLayout}">${rows.map(n=>fleetGrid(n,deviceLayout==='small')).join('')}</div>`:
    `<div class="group ${deviceLayout==='compact'?'deviceCompact':''}">${rows.map(n=>fleetRow(n,deviceLayout==='compact')).join('')}</div>`;
  return bar()+head('Devices',count())+`<div class="stack">${controls}${data.interfaces?'<p class="small muted">'+devices().length+' agent devices · '+interfaceDevices().length+' registered workspace devices</p>':''}${list}
    ${canRegister()?action('register-interface','Add this phone, tablet or device','phone'):''}
    ${deviceAccess()?action('invite','Pair a device','devices'):''}
    ${deviceAccess()&&pendingList().length?pendingRows():''}
    ${item('asset-tools','cube','AI Director tool inventory','Compare software and available adapters')}
    ${item('settings','sliders','Device settings','Pairing, startup and updates')}</div>`;
}
function interfacePage(n){
  const own=isThisDisplay(n),h=n.browserHardware,shared=n.hardwareShared===true;
  const host=devices().find(local)?.label||'Primary coordinator';
  const heading=bar('devices')+head(esc(n.label),clientRole(n)+' · '+displayKind(n)+' · '+displayOS(n),`<span class="status ${n.online?'':'off'}">${presence(n)}</span>`)+
    sectionTabs('device-tab',[['overview','Overview'],['hardware','Hardware'],['tools','Tools'],['sharing','Sharing']],deviceTab);
  const pending='Native agent needed for installed apps and local inference.';
  if(deviceTab==='hardware')return heading+'<div class="stack">'+
    group(read(fleetIcon(n),displayOS(n),displayKind(n)+' · '+(own?'This device':'Registered device')),
      read('grid','Browser-reported CPU threads',h?.threads!=null?String(h.threads)+' logical threads · browser hint':'Not reported'),
      read('grid','Approximate browser memory',h?.memoryGiB!=null?esc(h.memoryGiB)+' GiB · browser-rounded hint, not measured RAM':'Not reported'),
      read('desk','Screen',h?.screenW&&h?.screenH?esc(h.screenW)+' × '+esc(h.screenH)+' CSS pixels':'Not reported'),
      read('grid','Touch input',h?.touchPoints!=null?esc(h.touchPoints)+' simultaneous points reported':'Not reported'))+
      '<p>CPU/GPU load, GPU model, VRAM, battery and sensor temperatures require native telemetry. Missing values are not zero.</p>'+
      (!shared&&own?btn('interface-sharing:'+esc(n.id),'Enable browser hardware reporting','secondary'):'')+'</div>';
  if(deviceTab==='tools'){
    const f=h?.features||{};
    return heading+'<div class="stack">'+group(read('devices','My AI Cloud','Full project and approval workspace · connected to '+esc(host),'green'),
      ...[['wasm','WebAssembly'],['webgpu','WebGPU API'],['fileAccess','Selected file import / export'],['shareSheet','System share sheet']].map(([k,name])=>read('cube',name,typeof f[k]!=='boolean'?'Not reported':f[k]?'Browser API present · not a qualified local adapter':'Browser API not reported available',f[k]?'green':'gray')))+
      group(read('cube','Installed native apps & AI','Not scanned · native agent not enrolled','amber'))+
      '<p>App presence and model compatibility must be verified on this device. A browser API does not grant local AI execution.</p>'+
      item('asset-tools','cube','All device inventory','Compare tools on your network')+'</div>';
  }
  if(deviceTab==='sharing')return heading+'<div class="stack">'+group(
      read('shield','Project coordination','Submit, review and approve jobs through '+esc(host),'green'),
      read('grid','Browser hardware reporting',shared?'Enabled · current browser reports while active':'Off · no browser hardware shared',shared?'green':'gray'),
      deviceAccess()&&(own||shared)?item('interface-sharing:'+esc(n.id),'sliders',shared?'Pause browser hardware sharing':'Enable browser hardware sharing',shared?'Remove reported browser hardware':'Share limited browser hints only'):'',
      read('cube','Local app / AI sharing','Not granted · '+pending),
      read('power','Background operation','Browser active only · no native service'),
      deviceAccess()?item('rename-interface:'+esc(n.id),'pen','Rename device','Keep your existing registration'):'',
      deviceAccess()?item('forget-interface:'+esc(n.id),'close','Remove registration','Does not revoke workspace PIN or Tailscale access','amber'):'')+
      '<p>Primary coordinator and independent failover are not interchangeable: this client coordinates projects through the primary host; standalone failover requires a separate approved coordinator implementation.</p></div>';
  return heading+'<div class="stack tight">'+
    group(read(fleetIcon(n),clientRole(n),esc(host)+' · '+(own?'This device':'Registered device'),'green'),
      read('wire','Presence',n.online?'Workspace recently active':'Browser closed, locked or inactive. Registration retained.'),
      read('shield','Project control','Create, review, route and approve work through the coordinator','green'))+
    '<div class="card dashMetric">'+pairMetric('Local CPU load','—')+pairMetric('Local GPU load','—')+pairMetric('Local RAM',h?.memoryGiB!=null?esc(h.memoryGiB)+' GiB browser hint':'—')+'</div>'+
    group(item('device-tab:hardware','grid','Hardware',h?'Browser hardware report available':'Native telemetry not reported'),
      item('device-tab:tools','cube','Tools & AI',pending),
      item('device-tab:sharing','sliders','Sharing & coordination',shared?'Browser hardware reporting enabled':'Browser hardware sharing off'))+
    action('create','Create project','create')+'</div>';
}
function registerInterfaceForm(){
  if(!canRegister())return;
  const nav=globalThis.navigator,ua=nav?.userAgent||'';
  const android=/Android/i.test(ua), ios=/iPhone|iPad|iPod/i.test(ua),tablet=android&&!/Mobile/i.test(ua)||/iPad/i.test(ua);
  const defaultKind=tablet?'tablet':android||ios?'phone':'display',defaultOS=android?'android':ios?'ios':/Windows/i.test(ua)?'windows':/Mac/i.test(ua)?'macos':/Linux/i.test(ua)?'linux':'other';
  const opts=(choices,def)=>choices.map(([v,l])=>`<option value="${v}" ${v===def?'selected':''}>${l}</option>`).join('');
  return modal('Add this device',`<form id="register-interface" class="stack"><p>Register this device for project coordination, hardware reporting (optional), and future local app/AI integration. Native execution requires a qualified agent.</p>
    <label class="field">Device name<input name="label" required maxlength="40" placeholder="${defaultKind==='tablet'?'Tablet':defaultKind==='phone'?'Phone':'Workshop display'}"></label>
    <label class="field">Device type<select name="kind">${opts([['phone','Phone'],['tablet','Tablet'],['desktop','Desktop'],['laptop','Laptop'],['display','Display']],defaultKind)}</select></label>
    <label class="field">Platform<select name="platform">${opts([['android','Android'],['ios','iOS / iPadOS'],['windows','Windows'],['linux','Linux'],['macos','macOS'],['other','Other']],defaultOS)}</select></label>
    ${pin}<button class="primary">Register this device</button></form>`);
}
function devicePage(){
  const n=fleetNode(deviceId); if(!n)return devicesPage();
  if(interfaceNode(n))return interfacePage(n);
  const d=data.devices?.[n.id],a=agentFor(n),inv=d?.inventory,w=worker(n.id),on=connected(n);
  const metrics=[['cpu','CPU'],['gpu','GPU'],['memory','RAM']].map(([k,label])=>{
    const x=on?d?.load?.[k]:null;
    return `<div class="row"><span>${label}</span><progress class="grow" aria-label="${label}" max="100" value="${Number.isInteger(x)?x:0}"></progress><b>${Number.isInteger(x)?x+'%':'—'}</b></div>`;
  }).join('');
  const vram=d?.vram, memory=on&&vram?.totalMiB&&Date.now()/1000-vram.at<20?
    `${gib(vram.freeMiB)} free of ${gib(vram.totalMiB)}`:on&&Number.isFinite(inv?.freeVramMiB)?`${gib(inv.freeVramMiB)} free at discovery`:'No recent report';
  const startup=local(n)?({registered:'Startup task registered',disabled:'Disabled'}[a?.startup]||'Unverified'):
    a?.startup!=null?`${a.startup?(a.platform==='linux'?'User service registered':'Starts at sign-in'):'Manual start'} · Auto-resume ${a.resume?'on':'off'}`:'Unverified';
  const priority=data.priority?.[n.id],rescan=deviceAccess()&&on?btn('rescan','Rescan tools','secondary'):'';
  const heading=bar('devices')+head(esc(n.label),role(n)+version(a),available(n))+
    sectionTabs('device-tab',[['overview','Overview'],['hardware','Hardware'],['tools','Tools'],['sharing','Sharing']],deviceTab);
  if(deviceTab==='hardware')return heading+`<div class="stack">${hardwareDetails(n)}<div class="card dashMetric"><h3>Hardware performance</h3>${detailMetrics(d,on)}</div>
    ${n.capabilities?.includes('qwen')?'<div class="card dashMetric"><h3>Qwen performance</h3>'+qwenMetrics(d?.performance)+'</div>':''}</div>`;
  if(deviceTab==='tools'){
    const detected=Object.keys(tools).filter(k=>inv?.tools?.[k]?.detected),all=Object.keys(tools);
    const names=toolFilter==='all'?all:detected;
    toolPage=Math.max(0,Math.min(toolPage,Math.ceil(names.length/pageSize)-1));
    return heading+'<div class="stack">'+sectionTabs('device-tools',[['detected','Detected'],['all','All tools']],toolFilter)+rescan+
      (names.length?group(...names.slice(toolPage*pageSize,(toolPage+1)*pageSize).map(k=>read('cube',tools[k],toolLabel(inv?.tools?.[k]),inv?.tools?.[k]?.available?'green':'gray'))):'<p>No shared detections. Check inventory sharing or rescan.</p>')+
      pageActions(names.length,toolPage,'tool-page')+item('asset-tools','cube','All device inventory','Compare installed tools')+'</div>';
  }
  if(deviceTab==='sharing')return heading+`<div class="stack">${group(
      priority?read('zap','Shapecast priority',!priority.enabled?'Off':priority.active?'Active':priority.draining?'Waiting for idle':'Standby','green'):'',
      w&&a?.platform!=='linux'?read('layers','Bambu Studio',on?(w.ready?'Ready for slicing':esc(w.message||'Unavailable')):'Offline',on&&w.ready?'green':'gray'):'',
      a?.platform==='linux'?read('wire','Shared mode',a.mode==='qwen'?'Qwen':'Telemetry only')+read('refresh','Linux OTA',linuxUpdateLabel(n).replace(/^ · /,'')):'',
      read('power','Automatic startup',(on?'':'Last reported · ')+startup),
      deviceAccess()&&data.sharing?.[n.id]?item('rule:'+esc(n.id),'sliders','Sharing rules',esc(holdText(n.id)||'No sharing hold')):'',
      item('rename','pen','Rename device',n.original?esc(n.original):'Only in My AI Cloud')
      )}${window.phoneExtension?.device?.(data,n)||''}<p>Pause new work through coordinator sharing rules; telemetry remains visible while the agent remains connected.</p></div>`;
  return heading+`<div class="stack tight">
    ${!on?'<div class="caption warn">No recent heartbeat. Check the private connection and resume sharing on this device.</div>':''}
    <div class="card dashMetric">${metrics}<div class="row between"><b>VRAM</b><span>${memory}</span></div></div>
    ${group(item('device-tab:hardware','grid','Hardware',inv?`${esc(inv.platform)} · ${esc(inv.arch)} · ${gib(inv.ramMiB)} RAM`:'Waiting for discovery'),
      item('device-tab:tools','cube','Installed tools',inv?Object.values(inv.tools||{}).filter(t=>t.detected).length+' detected':'Waiting for discovery'),
      item('device-tab:sharing','sliders','Sharing & startup',startup),
      read('devices','Visual interface','Private browser workspace · compatible browser required'))}</div>`;
}
function hardwareDetails(n){
  const inv=data.devices?.[n?.id]?.inventory,h=inv?.hardware||{};
  if(!inv)return '<p>No hardware report yet. Check the agent inventory permission and version.</p>';
  return group(read('grid',esc(h.cpuModel||h.board||inv.platform+' · '+inv.arch),`${esc(inv.platform)} · ${esc(inv.arch)} · ${esc(h.physicalCores??'—')} physical cores · ${esc(inv.cpuThreads??'—')} threads · ${gib(inv.ramMiB)} RAM`),
    read('desk',esc(h.gpuModel||inv.gpu?.toUpperCase()||'Unknown')+' GPU',`${gib(inv.vramMiB??h.vramTotalMiB)} VRAM · ${esc(h.gpuPciId||'PCI identity unavailable')}`),
    numeric(h.activeCUs)?read('grid','Active GPU compute units',unit(h.activeCUs,' CUs')+' · '+esc(h.cuSource)):'',
    numeric(h.cuWriteMode)?read('info','BC-250 driver mode',unit(h.cuWriteMode,'')+' · Configured mode, not a CU count'):'',
    h.osRelease||h.kernel?read('info',esc(h.osRelease||inv.platform),esc(h.kernel||'Kernel unavailable')):'');
}
function hardware(){ deviceTab='hardware';return render(true); }
const grantNames={qwen:'Qwen planning and writing',studio:'Bambu Studio slicing',inventory:'Hardware and software inventory'};
const memberList=()=>data.network?.members||[];
const pendingList=()=>data.network?.pending||[];
const pendingRows=()=>group(...pendingList().map(m=>item('recover:'+esc(m.request),'devices',esc(m.label),'Previously paired · approve reconnect','amber')));
const linkBlurb=()=>({connected:'Tailscale connected',offline:'Tailscale offline',checking:'Checking Tailscale'})[data.network?.state]||'Private link status unknown';
const scopeNames=m=>m.legacy?'Legacy pairing · Check access on the agent':['Basic activity',...m.scopes.map(x=>grantNames[x])].join(' · ');
const holdText=n=>[...new Set(Object.values(data.sharing?.[n]?.holds||{}))].join(' ');
const clockValue=v=>[Math.floor(v/60),v%60].map(x=>String(x).padStart(2,'0')).join(':');
const deviceAccess=()=> data.network && !data.demo;
const privateControls=()=>!deviceAccess()?'':group(
  item('private','wire','Private devices',linkBlurb()+' · '+memberList().length+' paired'),
  item('rules','sliders','Sharing rules','Hours, load and battery limits')
);
function privatePanel(){
  modal('Private devices',
    '<p>'+esc(linkBlurb())+'. Check each agent’s heartbeat separately.</p>'+
    '<p class="wrap">'+esc(location.origin)+'</p>'+
    action('invite','Pair a device','devices')+
    action('tailscale-discovery','Find Tailscale devices','wire')+
    (pendingList().length?pendingRows():'')+
    (memberList().length?group(...memberList().map(m=>item('member:'+esc(m.id),'shield',esc(m.label),esc(m.hostname&&m.hostname!==m.label?m.hostname+' · '+scopeNames(m):scopeNames(m))))):'<p>No agents paired yet.</p>')+
    btn('legacy-options','Older agent / USB setup','secondary'));
}
function legacyOptions(){
  return modal('Older agent / USB setup','<p>Current agents use your existing four-digit workspace PIN. These options are only for older agents or offline USB setup.</p>'+
    btn('invite-legacy','Older agent: 12-character code','secondary')+btn('legacy-pin','Older agent: six-digit PIN','secondary')+
    btn('setup-usb','Create USB setup file','secondary')+btn('withdraw','Cancel unused invitation','secondary'));
}
function inviteForm(legacy=false){
  modal('Pair a device',`<form class="stack" id="issue">
    <p>Enter the ${legacy?'12-character code':'six-digit pairing PIN'} on the new agent. Its hostname appears after connection.</p>
    <p>Hardware and supported software are discovered automatically. Tools still need local permission and supported execution.</p>
    ${legacy?'<input name="legacy" type="hidden" value="1">':''}${pin}
    <button class="primary">Create ${legacy?'legacy code':'pairing PIN'}</button></form>
    ${!legacy?btn('invite-legacy','Older agent? Use 12-character code','secondary')+btn('setup-usb','Create USB setup file','secondary'):''}`);
}
function reconnectForm(request,block=false){
  const m=pendingList().find(x=>x.request===request);
  if(!m)throw Error('Reconnect request expired. Refresh devices.');
  modal(block?'Forget previous device':'Recognized device',group(read('devices',esc(m.label),esc(m.hostname)+' · Previously paired'))+
    (block?'<p>Block this reconnect identity. A fresh pairing code will be required.</p>':
      '<p>Reauthorize this previous device with a new worker credential and its prior scoped access. Linux model approval and Studio opt-ins must be reviewed locally. Its old token stays revoked.</p>')+
    `<form id="${block?'block-reconnect':'recover'}" class="stack"><input type="hidden" name="request" value="${esc(request)}">
    ${!block?'<label class="choice"><input name="reuseName" type="checkbox" checked><span>Reuse previous device name</span></label>':''}
    ${pin}<button class="primary">${block?'Forget permanently':'Approve reconnect'}</button></form>`+
    (!block?btn('block-recover:'+esc(request),'Forget permanently','secondary'):''));
}
function memberPanel(id){
  const m=memberList().find(x=>x.id===id);
  if(!m)throw Error('Device no longer paired.');
  modal('Device access',group(read('devices',esc(m.label),esc(scopeNames(m))))+
      `<p>Disconnecting revokes work access. Updated agents can request approval to reconnect. A running application may still finish its current task.</p>
      <form class="stack" id="revoke"><input type="hidden" name="device" value="${esc(m.id)}">${pin}
      <button class="secondary">Disconnect device</button></form>`+btn('forget:'+esc(id),'Forget permanently','secondary'));
}
function rulePicker(){
  modal('Sharing rules','<p>Choose a device. Existing tasks will finish.</p>'+group(...devices().filter(n=>data.sharing?.[n.id]).map(n=>item('rule:'+esc(n.id),'sliders',esc(n.label),esc(holdText(n.id)||'No sharing hold')))));
}
function ruleForm(id){
  const n=node(id),r=data.sharing?.[id]?.rule;
  if(!n||!r)throw Error('Device is no longer available.');
  const field=(k,label,min,max)=>`<label class="field">${label}<input type="number" name="${k}" value="${Number(r[k])}" min="${min}" max="${max}" required></label>`;
  const toggle=(k,label)=>`<label class="choice"><input type="checkbox" name="${k}" ${r[k]?'checked':''}><span>${label}</span></label>`;
  modal('Sharing rules',`<form id="rules" class="stack">
    <h3 class="wrap">${esc(n.label)}</h3>
    ${toggle('paused','Pause new work')}${toggle('prefer','Prefer for suggested split')}
    <input name="device" type="hidden" value="${esc(id)}">
    <p>Coordinator time. Matching times allow all day. Overnight hours work too.</p>
    <div class="pair">${['start','end'].map(k=>`<label class="field">${title(k)}<input type="time" name="${k}" value="${clockValue(r[k])}" required></label>`).join('')}</div>
    ${field('minBattery','Minimum battery (%)',0,100)}
    ${field('maxCpu','Maximum CPU (%)',1,100)}
    ${field('maxRam','Maximum RAM (%)',1,100)}
    ${n.capabilities.includes('shapecast')?field('minFreeMiB','Free VRAM for Shapecast (MiB)',0,262144):''}
    <p>Set a minimum to 0 or a maximum to 100 to remove that limit. Missing readings pause new tasks if a limit is active.</p>
    ${pin}<button class="primary">Save sharing rules</button></form>`);
}
let invitationUntil=0, invitationMembers=new Set();
function clearCode(){
  if($('#privateCode'))closeModal();
  invitationUntil=0; invitationMembers.clear();
}
function verifyDisplay(){
  const el=$('#privateCode');
  if(!el)return;
  if(Date.now()>=invitationUntil){clearCode();notify('Pairing code expired.');return;}
  const m=memberList().find(m=>!invitationMembers.has(m.id));
  if(m){
    clearCode();
    modal('Device paired',group(read('devices',esc(m.hostname||m.label),'Reported hostname'))+
      item('name-paired:'+esc(m.id),'pen','Choose device name','Set a friendly display name')+
      btn('close','Done'));
  }
}
document.addEventListener('visibilitychange',()=>{if(document.hidden){clearCode();if(formContext==='tailscale-peers')closeModal();}});
window.addEventListener('pagehide',clearCode);
async function storeAccess(form,fields){
  const id=form.id,device=fields.get('device');
  const body={pin:fields.get('pin')};
  if(id==='rules'){
    const rule={paused:fields.has('paused'),prefer:fields.has('prefer')};
    for(const k of ['start','end'])rule[k]=form.elements[k].valueAsNumber/60000;
    for(const k of ['minBattery','minFreeMiB','maxCpu','maxRam'])rule[k]=Number(fields.get(k));
    await api('/api/cloud/sharing',{...body,rule,node:device});
  }else{
    if(id==='issue')Object.assign(body,{action:fields.has('legacy')?'invite-scan':'invite-pin'});
    else if(id==='revoke'||id==='forget')Object.assign(body,{action:id,id:device});
    else if(id==='usb-setup')Object.assign(body,{action:'invite-usb'});
    else if(id==='recover')Object.assign(body,{action:'approve-reconnect',request:fields.get('request'),reuseName:fields.has('reuseName')});
    else if(id==='block-reconnect')Object.assign(body,{action:'block-reconnect',request:fields.get('request')});
    else body.action='cancel';
    const previous=new Set(memberList().map(m=>m.id));
    const requestAt=Date.now(),result=await api('/api/cloud/enrollment',body);
    if(id==='usb-setup'){
      if(document.hidden||!form.isConnected)return;
      if(typeof result.ticket!=='string'||!/^[A-F0-9]{64}$/.test(result.ticket)||!Number.isInteger(result.expiresAt))
        throw Error('Invalid setup response.');
      const url=URL.createObjectURL(new Blob([JSON.stringify({schema:1,origin:location.origin,ticket:result.ticket,expiresAt:result.expiresAt})],{type:'application/json'}));
      const a=document.createElement('a');a.href=url;a.download='MyAICloud-Setup.json';a.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
      closeModal();notify('Setup file created. Copy to USB and use within 30 minutes; single use.');
      return;
    }
    if(id==='issue'){
      if(document.hidden||!form.isConnected)return;
      invitationUntil=requestAt+Math.min(300,Number(result.expiresIn)||0)*1000;
      invitationMembers=previous;
      modal('Pair a device',`<p class="wrap">${esc(location.origin)}</p><p>Enter this code in the agent within five minutes.</p>
        <h2 class="wrap" id="privateCode">${esc(result.code)}</h2>
        <p>Keep it private. Leaving this screen hides the code.</p>`+btn('close','Done')+btn('withdraw','Cancel code','secondary'));
      setTimeout(verifyDisplay,Math.max(0,invitationUntil-Date.now()));
      return;
    }
  }
  closeModal();await refresh(true);notify(id==='rules'?'Rules saved.':id==='revoke'?'Device disconnected.':id==='recover'?'Reconnect approved.':id==='forget'||id==='block-reconnect'?'Device forgotten.':'Open invitation cancelled.');
}

function updateSummary(u){
  if(!u)return 'Managed updates unavailable';
  if(u.pending)return 'Queued · waiting for idle';
  if(u.checking)return 'Checking for updates…';
  if(u.note)return u.note;
  if(!u.checked)return 'Waiting for update check';
  if(!/^[0-9a-f]{40}$/.test(u.installed||''))return 'Installed revision unavailable';
  if(!u.offer||u.offer===u.installed)return 'Up to date · latest version installed';
  return /^[0-9a-f]{40}$/.test(u.offer)?'Update available':'Update revision unavailable';
}
function settingsPage(){
  const u=data.updates,a=data.slicing?.coordinatorAgent;
  return bar()+head('Settings','My AI Cloud'+version(a))+`<div class="stack">
    <h3>Device management</h3>
    ${group(item('devices','devices','Devices & startup',count()),item('updates','refresh','Updates & maintenance',esc(updateSummary(u))),item('asset-tools','cube','AI tool inventory','Discover and review software'))}
    ${deviceAccess()?group(item('private','wire','Devices & pairing',esc(linkBlurb())+' · '+memberList().length+' paired'),item('rules','sliders','Sharing rules','Hours, load and battery limits')):''}
    <h3>Workspace</h3>${group(item('director','zap','AI Director','Advanced controls and project planning','green'),item('lock','shield','Lock workspace','End this browser session','amber'))}
    ${window.phoneExtension?.settings?.(data)||''}</div>`;
}
function directorPage(){
  const a=data.slicing?.coordinatorAgent;
  let content=directorTab==='work'?group(item('create','create','Start project','Choose workers and plan with Qwen'),item('projects','projects','Project queue','Review requests and approvals'),item('priority-controls','zap','GPU reservations','Advanced resource controls')):
    directorTab==='resources'?group(item('devices','devices','Live device activity',count()),item('asset-tools','cube','AI Directory','Software and hardware discovery'),deviceAccess()?item('rules','sliders','Device sharing rules','Manage job eligibility'):''):
    group(item('updates','refresh','Updates & maintenance',esc(updateSummary(data.updates))),deviceAccess()?item('private','shield','Private device access','Pairing and recovery'):'');
  return bar('settings')+head('AI Director','Advanced workspace')+sectionTabs('director-tab',[['work','Work queue'],['resources','Resources'],['advanced','Advanced']],directorTab)+
    '<div class="stack"><div class="card stack tight"><div class="row between"><div><h3>'+esc(devices().find(local)?.label||'Coordinator')+'</h3><p>Primary coordinator'+version(a)+'</p></div><span class="status">'+count()+'</span></div></div>'+
    content+advanced('Full advanced controls')+btn('settings','Done · Return to Settings','secondary')+'</div>';
}
function pairPage(){
  return bar('devices')+head('Pair a device','Connect privately, then enroll in My AI Cloud')+'<div class="stack">'+
    '<div class="card stack tight"><h2>1. Private network</h2><p>'+esc(linkBlurb())+'. Connect the new device to your Tailscale network first, then confirm it is visible here.</p>'+
    (deviceAccess()?btn('tailscale-discovery','Find Tailscale devices','primary'):'')+
    '<p>New phone or tablet: open the installed Tailscale client, sign in and return to this workspace. Desktop or Linux: the guided installer checks the connection before pairing.</p></div>'+
    '<div class="card stack tight"><h2>2. My AI Cloud enrollment</h2>'+
    (canRegister()?btn('register-interface','Register this phone or tablet','primary'):'')+
    '<p>Open the My AI Cloud Agent on the new device. Use this private address and the same four-digit PIN you chose when setting up this workspace. No separate code or approval is needed.</p><p class="wrap">'+esc(location.origin)+'</p>'+
    '<p>The new device reports its hostname and installed tools automatically. Rename it in Devices.</p></div>'+
    '<div class="card stack tight"><h2>Headless Linux</h2><p>From a Windows PC, open the setup wizard. Enter the Pi or Linux PC’s private IP and SSH username. It handles Tailscale and agent installation, then asks for your workspace PIN.</p>'+btn('headless-wizard','Download Windows setup wizard','secondary')+'</div>'+
    group(item('legacy-options','shield','Older agent / USB setup','Optional compatibility and headless setup'))+'</div>';
}
function createPage(){
  const pick=(field,label,c)=>`<label class="field">${label}<select name="${field}" required>
      <option value="">Select a device</option>${devices().filter(n=>n.capabilities?.includes(c)).map(n=>`<option value="${esc(n.id)}" ${connected(n)?'':'disabled'}>${esc(n.label)}${connected(n)?'':' · Offline'}</option>`).join('')}
    </select></label>`;
  return bar()+head('Create','Plan a model and its writing together.')+`<form id="create" class="stack">
    <label class="field">Project brief<textarea name="brief" required maxlength="4000" rows="4" placeholder="Describe the model and the text you need"></textarea></label>
    <label class="field">Constraints (optional)<input name="constraints" maxlength="500" placeholder="Size, style or audience"></label>
    ${pick('textNode','Qwen · Plan & write','qwen')}${pick('assetNode','Shapecast · Model','shapecast')}
    <button class="primary">Create plan${ic('arrow')}</button><p>This sends a planning request to Qwen. Review the exact plan before starting generation.</p>
  </form>${group(item('asset-tools','cube','AI Director tool inventory','See available and detected tools'))}`;
}
const pages={home,projects:projectsPage,project:projectPage,create:createPage,devices:devicesPage,device:devicePage,settings:settingsPage,director:directorPage,inventory:inventoryPage,qualification:qualificationPage,updates:updatesPage,pair:pairPage};
function render(force=false){
  if(!data)return;
  const currentPage={project:'projects',device:'devices',pair:'devices',director:'settings',updates:'settings',inventory:'settings',qualification:'settings'}[page]||page;
  dock.hidden=false;
  screenEl.dataset.page=page;
  const html=pages[page]();
  const focus=document.activeElement;
  if(force||html!==lastHtml){
    const act=screenEl.contains(focus)?focus.dataset.act:null;
    // Never replace an in-progress brief during a background refresh.
    if(force||!$('#create')){
      screenEl.innerHTML=lastHtml=html;
      if(!force&&act)[...screenEl.querySelectorAll('button')].find(b=>b.dataset.act===act)?.focus({preventScroll:true});
    }
  }
  if(force||dock.querySelector('[aria-current]')?.dataset.act!==currentPage){
    dock.innerHTML=Object.entries(navTitles).map(([k,label])=>btn(k,(k==='create'?'<span class="fab">'+ic(k,'lg')+'</span>':ic(k))+label,'',k===currentPage?'aria-current="page"':'')).join('');
  }
  if(formContext&&formContext!=='tailscale-peers'){
    const expected=formContext.startsWith('review:')?'review:'+reviewKey(project()):formContext.startsWith('reference:')?'reference:'+referenceKey(project()):formContext.startsWith('print-source:')?'print-source:'+printKey(project()):key();
    if(formContext!==expected){closeModal();notify('The project changed. Review the latest version.');}
  }
}
function routeState(){return {stamp:routeStamp,generation,page,projectId,deviceId,projectTab,deviceTab,directorTab,mode};}
function rememberRoute(push=false){
  const h=globalThis.history;if(!h||!data)return;
  const state=routeState(),old=h.state;
  if(push&&old?.stamp===routeStamp&&old.generation===generation&&
      (old.page!==page||old.projectId!==projectId||old.deviceId!==deviceId))h.pushState(state,'');
  else h.replaceState(state,'');
}
function navigate(to){
  closeModal();if(!pages[to])return;page=to;render(true);rememberRoute(true);
  screenEl.scrollTop=0;screenEl.focus({preventScroll:true});
}
window.addEventListener('popstate',event=>{
  if(!data)return;
  const r=event.state;
  closeModal();
  if(r?.stamp!==routeStamp||r.generation!==generation||!Object.hasOwn(pages,r.page)){
    page='home';projectId=deviceId=null;
  }else{
    page=r.page;projectId=r.projectId;deviceId=r.deviceId;
    projectTab=['overview','tasks','print','history'].includes(r.projectTab)?r.projectTab:'overview';
    deviceTab=['overview','hardware','tools','sharing'].includes(r.deviceTab)?r.deviceTab:'overview';
    directorTab=['work','resources','advanced'].includes(r.directorTab)?r.directorTab:'work';
    mode=modes.includes(r.mode)?r.mode:'ams';
    if(page==='project'&&!project())page='projects';
    if(page==='device'&&!fleetNode(deviceId))page='devices';
  }
  render(true);screenEl.scrollTop=0;screenEl.focus({preventScroll:true});
});
function notify(message){
  const out=$('#notice');
  out.textContent=message;clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>{out.textContent='';},5000);
}
function modal(title,content,context=''){
  if(overlay.hidden)focusBefore=document.activeElement;
  formContext=context;
  dialog.innerHTML=`<div class="row between"><h2 id="dialogTitle">${title}</h2>${btn('close',ic('close'),'close','aria-label="Close"')}</div>${content}`;
  overlay.hidden=false;screenEl.inert=dock.inert=$('#extension').inert=true;
  dialog.scrollTop=0;$('.close').focus();
}
function closeModal(){
  if(overlay.hidden)return;
  overlay.hidden=true;dialog.replaceChildren();formContext='';referenceView=null;printView=null;
  screenEl.inert=dock.inert=$('#extension').inert=false;
  if(focusBefore?.isConnected)focusBefore.focus({preventScroll:true});
}
function details(){ projectTab='tasks';render(true); }
function offered(u){
  return u&&!u.pending&&!u.checking&&!u.note&&u.checked&&/^[0-9a-f]{40}$/.test(u.installed||'')&&/^[0-9a-f]{40}$/.test(u.offer||'')&&u.offer!==u.installed?u.offer:'';
}
function updatesPage(){
  const u=data.updates,offer=offered(u),status=maintenanceStatus;
  return bar('settings')+head('Software updates',esc(updateSummary(u)))+'<div class="stack">'+
    '<div class="card stack tight"><h2>'+esc(updateSummary(u))+'</h2>'+
    pairMetric('Installed',esc(u?.installed?.slice(0,12)||'Unknown'))+
    pairMetric('Last check',u?.checked?localDate(u.checked):'Not checked')+
    (offer?pairMetric('Available',esc(offer.slice(0,12))):'')+
    '<div class="pair">'+btn('maint:check','Check updates','secondary',!u||maintenanceBusy?'disabled':'')+
    btn('maint:install','Install when idle','primary',offer&&!maintenanceBusy?'':'disabled')+'</div></div>'+
    '<h3>Device versions</h3>'+group(...devices().map(n=>deviceRow(n,true)))+
    (devices().some(n=>connected(n)&&agentFor(n)?.platform==='linux'&&data.devices?.[n.id]?.linuxOta?.follow===false)?
      '<div class="card"><h3>Linux OTA paused</h3><p>After checking the previous update and confirming the device is idle, resume following locally as the existing agent user:</p><p class="wrap"><code>python3 -I -B ~/.local/share/my-ai-cloud-ota/linux_ota.py enable-ota</code></p><p>Do not re-pair or use sudo. If it pauses again, check the retained update status before retrying.</p></div>':'')+
    (u?group(item('maint:'+(u.auto?'pause':'enable'),'refresh','Automatic updates',u.auto?'Enabled · pause':'Disabled · enable'),u.pending?item('maint:cancel','close','Cancel queued maintenance','Pause automatic updates'):'',item('maintenance-more','clock','Maintenance options','Restart or restore previous version')):'')+
    (status?.message?'<p class="caption wrap">'+esc(status.message)+'</p>':'')+
    '<p>Managed Linux agents follow the installed coordinator revision when idle, including after reconnect. Existing Linux agents need one-time local OTA setup. A failed update keeps previous code and pauses following.</p></div>';
}
async function updates(){
  maintenanceStatus=null;navigate('updates');
  if(!data.updates)return;
  try{maintenanceStatus=await api('/api/cloud/maintenance',{action:'status'});if(page==='updates')render(true);}
  catch(e){notify(e.message);}
}
const maintenanceLabels={check:'Check for updates',install:'Install when idle',enable:'Enable automatic updates',pause:'Pause automatic updates',cancel:'Cancel queued maintenance',restart:'Restart My AI Cloud',rollback:'Restore previous version',reboot:'Restart Windows'};
const maintenanceDescriptions={check:'Check the managed release branch. No installation is requested.',install:'Back up and install the exact offered revision when idle. Switching code signs you out.',enable:'Allow the managed release branch to install tested updates automatically when idle.',pause:'Pause automatic updates and cancel pending maintenance.',cancel:'Cancel queued maintenance and pause automatic updates.',restart:'Restart the coordinator and sign out browser sessions.',rollback:'Restore previous code when idle and pause automatic updates. Projects are preserved.',reboot:'Restart the entire Windows PC. Save independent work first.'};
function maintenanceForm(action){
  const u=data.updates,offer=offered(u);
  if(!u||maintenanceBusy||!Object.hasOwn(maintenanceLabels,action)||action==='install'&&!offer||action==='rollback'&&!maintenanceStatus?.previous||action==='reboot'&&!maintenanceStatus?.reboot)return;
  modal(maintenanceLabels[action],`<form id="maintenance" class="stack"><p>${esc(maintenanceDescriptions[action])}</p>
    <input type="hidden" name="action" value="${esc(action)}">${action==='install'?'<p class="wrap">'+esc(offer)+'</p><input type="hidden" name="commit" value="'+offer+'">':''}
    ${action==='check'?'':'<label class="choice"><input name="confirm" type="checkbox" required><span>Confirm this action</span></label>'}${pin}<button class="primary">${maintenanceLabels[action]}</button></form>`);
}
function queuePlan(){
  const w=project(); if(!w)return;
  modal('Queue for validation',`<form id="queue-plan" class="stack"><p class="wrap">${esc(w.plan?.summary||w.brief||'')}</p><p>3D asset: ${esc(node(w.tasks?.asset?.nodeId)?.label||'Unassigned')} · Writing: ${esc(node(w.tasks?.writing?.nodeId)?.label||'Unassigned')}</p>
    <details><summary>Advanced request settings</summary><label class="field">JSON object<textarea name="payload" rows="4">${esc(JSON.stringify(w.requestSettings||{},null,2))}</textarea></label></details>
    <button class="primary">Queue for validation and review</button></form>`,'review:'+reviewKey(w));
}
function reviewPlan(){
  const w=project(),r=w?.review;
  if(!r?.id||r.otherSession||r.expires<=Date.now()/1000)return notify('Review expired or unavailable. Queue a new review.');
  modal('Approve exact request',`<form id="start-plan" class="stack"><p>3D asset: ${esc(node(w.tasks?.asset?.nodeId)?.label||'Unassigned')} · Writing: ${esc(node(w.tasks?.writing?.nodeId)?.label||'Unassigned')}</p>
    <p>Expires ${localDate(r.expires)} · Schema ${esc(r.schemaHash?.slice(0,12)||'Unavailable')}</p>
    <pre class="output">${esc(JSON.stringify(r.payload,null,2))}</pre>
    <label class="choice"><input type="checkbox" name="approved" required><span>I approve this exact request and the associated writing task.</span></label>
    <button class="primary">Approve and run</button></form>`,'review:'+reviewKey(w));
}
async function referencePicker(){
  const w=project();if(w?.tasks?.asset?.state!=='awaiting_selection'||w.referenceDecision)return;
  if(!devices().some(n=>n.id===w.tasks.asset.nodeId&&local(n)))return modal('Choose reference','<p>Select in Shapecast on the assigned GPU computer.</p>');
  const context='reference:'+referenceKey(w);
  modal('Select reference','<p id="referenceMessage">Loading the existing job references…</p>',context);
  const view={context,wid:w.id,job:w.tasks.asset.jobId};referenceView=view;
  try{
    const reply=await api('/api/cloud/references',{workflowId:view.wid,action:'list'});
    if(referenceView!==view||formContext!==context)return;
    if(reply.jobId!==view.job||!Array.isArray(reply.images)||reply.images.length<1||reply.images.length>4||typeof reply.ticket!=='string')throw Error('Invalid or changed reference response.');
    view.ticket=reply.ticket;
    const message=$('#referenceMessage');message.textContent='Review and select the reference for this existing job.';
    const form=document.createElement('form');form.id='select-reference';form.className='stack';
    for(const [index,encoded] of reply.images.entries()){
      const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0)),bitmap=await createImageBitmap(new Blob([bytes]));
      if(referenceView!==view||formContext!==context){bitmap.close();return;}
      const canvas=document.createElement('canvas'),scale=Math.min(1,1200/Math.max(bitmap.width,bitmap.height));
      canvas.width=Math.max(1,Math.round(bitmap.width*scale));canvas.height=Math.max(1,Math.round(bitmap.height*scale));
      try{canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);}finally{bitmap.close();}
      canvas.className='referenceImage';canvas.setAttribute('aria-label','Reference '+(index+1));
      const label=document.createElement('label');label.className='referenceChoice';label.append(canvas);
      const choice=document.createElement('span');choice.className='choice';const input=document.createElement('input');
      input.type='radio';input.name='index';input.value=String(index);input.required=true;
      choice.append(input,document.createTextNode('Choose reference '+(index+1)));label.append(choice);form.append(label);
    }
    const approve=document.createElement('button');approve.className='primary';approve.textContent='Approve selection and continue';form.append(approve);dialog.append(form);
  }catch(e){if(referenceView===view)$('#referenceMessage').textContent=e.message;}
}
async function preparePrint(){
  const w=project();
  if(!data.slicing?.enabled||w?.tasks?.asset?.state!=='completed'||!w.tasks.asset.jobId)return notify('Wait for a finished model and enabled slicing.');
  const previous=data.slicing?.batches?.[w.id],context='print-source:'+printKey(w);
  if(previous&&(['waiting','preparing'].includes(previous.stage)||Object.values(previous.variants||{}).some(v=>v.plates?.some(p=>['queued','slicing'].includes(p.stage)))))return notify('Finish preparing or slicing the current set first.');
  modal('Prepare print files','<p id="printSourceMessage">Checking the completed job for models…</p>',context);
  const view={context,wid:w.id,job:w.tasks.asset.jobId,previous:previous?.id||null};printView=view;
  try{
    const r=await api('/api/cloud/slicing',{action:'batch-sources',workflowId:w.id,jobId:view.job});
    if(printView!==view||formContext!==context)return;
    if(r.attached===true&&Array.isArray(r.sources)&&!r.sources.length)view.attached=true;
    else if(r.attached===false&&Array.isArray(r.sources)&&r.sources.length&&r.sources.every(x=>x&&/^[a-f0-9]{64}$/.test(x.key)&&typeof x.name==='string'&&Number.isSafeInteger(x.sizeBytes)&&x.sizeBytes>0))view.sources=r.sources;
    else throw Error('No confirmed model. Check Shapecast or attach the model in AI Director.');
    $('#printSourceMessage').textContent=view.attached?'The saved attached model will be used.':'Choose one model from the completed job.';
    const form=document.createElement('form');form.id='prepare-print';form.className='stack';
    const colorInputs=['#b73129','#f4f1dc','#272933','#e6aa29'].map((c,i)=>`<div class="pair" data-color-row="${i}"><label class="field">Color ${i+1}<input type="color" name="color${i}" value="${c}"></label>${i<3?`<label class="field" data-cut="${i}">Cut at (%)<input type="number" name="cut${i}" min="5" max="95" step="1" value="${[33,66,80][i]}"></label>`:''}</div>`).join('');
    form.innerHTML=(view.sources?`<label class="field">Source model<select name="source" required><option value="">Choose one model</option>${view.sources.map(x=>`<option value="${esc(x.key)}">${esc(x.name)} · ${Math.ceil(x.sizeBytes/1024)} KiB</option>`).join('')}</select></label>`:'')+
      `<div class="pair"><label class="field">Printer<select name="printer"><option value="x1c">X1 Carbon</option><option value="a1-mini">A1 mini</option></select></label><label class="field">Longest dimension (mm)<input name="size" type="number" value="150" min="10" max="245" step="1" required></label></div>
      <label class="field">Color source<select name="method"><option value="bands">Horizontal bands</option><option value="native">Original solid colors</option></select></label>
      <div id="phoneBands" class="stack tight"><p>Colors from bottom to top; cuts are percentages of height. Textures and painted details are not included.</p><label class="field">Color count<select name="count"><option>2</option><option selected>3</option><option>4</option></select></label>${colorInputs}</div>
      <label id="phoneNativeColor" class="field" hidden>Single STL PLA color<input name="singleColor" type="color" value="#b73129"></label>
      ${previous?'<label class="choice"><input name="replace" type="checkbox" required><span>Replace the previous print set and its approvals. Keep the source model and writing.</span></label>':''}
      <p>Generic PLA · 0.4 mm nozzle · 0.20 mm layers · Textured PEI. Prepares STL and two 3MF versions; no slicing or printing starts automatically.</p>${pin}<button class="primary">Generate all three</button>`;
    dialog.append(form);syncPrintForm(form);
  }catch(e){if(printView===view)$('#printSourceMessage').textContent=e.message;}
}
function syncPrintForm(form){
  const count=Number(form.elements.count.value),native=form.elements.method.value==='native';
  $('#phoneBands').hidden=native;$('#phoneNativeColor').hidden=!native;
  form.querySelectorAll('[data-color-row]').forEach(row=>row.hidden=Number(row.dataset.colorRow)>=count);
  form.querySelectorAll('[data-cut]').forEach(row=>row.hidden=Number(row.dataset.cut)>=count-1);
  form.elements.size.max=form.elements.printer.value==='a1-mini'?'170':'245';
}
async function downloadPrint(){
  const token=key(),w=project(),b=batch(w),v=current();
  if(!b||b.stage!=='prepared'||!v?.sha256||!$('#offline').hidden)return;
  const res=await fetch('/api/cloud/slicing',{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{'Content-Type':'application/json','X-FlashHook-CSRF':csrf},body:JSON.stringify({action:'batch-download',workflowId:w.id,id:b.id,mode})});
  if(!res.ok)throw Error('Download unavailable. Refresh current project status.');
  const data=await res.arrayBuffer();if(token!==key())throw Error('Print set changed. Reopen the version.');
  const url=URL.createObjectURL(new Blob([data],{type:'application/octet-stream'})),a=document.createElement('a');
  a.href=url;a.download='MyAICloud-'+mode+(mode==='stl'?'.stl':'.3mf');a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
const pin='<label class="field">Workspace PIN<input type="password" name="pin" autocomplete="off" inputmode="numeric" pattern="[0-9]{4}" maxlength="4" required></label>';
const eligible=()=>workers().filter(w=>w.ready && w.agent?.online!==false && w.printers?.includes(batch(project())?.printer) && (!node(w.id)||connected(node(w.id))));
function send(){
  const v=current(),list=eligible();
  if(!v?.sha256 || !(v.stage==='ready'||retryable(v)))return;
  if(!list.length)return modal('No compatible device','<p>Check the Bambu Studio connection and printer profile. The file stays saved.</p>'+action('devices','Check devices'));
  modal('Slice '+variants[modes.indexOf(mode)],`<p>Only this version goes to Bambu Studio. Printing stays manual.</p>
    <form id="slice" class="stack"><label class="field">Slicing device<select required name="node">
      <option value="">Choose a device</option>${list.map(w=>`<option value="${esc(w.id)}">${esc(w.label)}</option>`).join('')}
    </select></label>${pin}<button class="primary">${retryable(v)?'Retry slicing':'Send for slicing'}</button></form>`,key());
}
async function layer(id){
  const p=current()?.plates?.find(p=>p.id===id);
  if(!p?.stats||!['review','approved'].includes(current().stage))return;
  const token=key(), stats=p.stats;
  modal('Plate '+esc(p.plate||1),`<p>${esc(stats.time)} · ${esc(stats.filament)} · ${esc(stats.layers)} layers</p>
    <p id="caption">Loading the first layer…</p><canvas id="layerCanvas" width="512" height="512" hidden></canvas>
    <div id="samples"></div><p>Sampled extrusion paths. Inspect supports, overhangs and all layers in Studio before printing.</p>${btn('close','Back to version','secondary')}`,token);
  const canvas=$('#layerCanvas'),caption=$('#caption'),samples=$('#samples');
  const live=()=>canvas.isConnected&&token===key();
  let revision=0;
  async function draw(sample){
    const currentRevision=++revision;
    if(!live())return;
    const bytes=Uint8Array.from(atob(sample.png),c=>c.charCodeAt(0));
    const img=await createImageBitmap(new Blob([bytes],{type:'image/png'}));
    try{
      if(!live()||revision!==currentRevision)return;
      if(img.width!==512||img.height!==512)throw Error('Unexpected preview size.');
      const context=canvas.getContext('2d');
      context.clearRect(0,0,512,512);context.drawImage(img,0,0);canvas.hidden=false;
      caption.textContent='Layer '+sample.layer+' of '+stats.layers;
    }finally{img.close();}
  }
  try{
    const r=await api('/api/cloud/slicing',{action:'batch-preview',workflowId:projectId,id:batch(project()).id,mode,plate:id});
    if(!live())return;
    if(!stats.sha256||stats.sha256!==r.sha256)throw Error('Slice changed. Refresh and review again.');
    const first={layer:1,png:r.png};
    await draw(first);
    if(!live())return;
    const layers=[first,...(r.samples||[])];
    if(layers.length>1){
      const select=document.createElement('select');
      select.setAttribute('aria-label','Sampled layers');
      layers.forEach((x,i)=>select.add(new Option('Layer '+x.layer,i)));
      select.onchange=()=>draw(layers[select.selectedIndex]).catch(()=>{if(live())caption.textContent='Layer unavailable.';});
      samples.append(select);
    }
    seen.set(token+p.id,Date.now()+890000);render();
  }catch(error){if(live())caption.textContent=error.message;}
}
function approval(){
  const v=current();
  if(v?.stage!=='review'||!v.plates?.length||!v.plates.every(reviewed))return;
  const check=mode==='ams'?'All colors are available in one printer’s AMS.':mode==='no-ams'?'I have filament for each separate plate.':'I have filament for the model.';
  modal('Approve '+variants[modes.indexOf(mode)],`<p>${esc(batch(project()).printer.toUpperCase())} · ${esc(v.dimensions.join(' × '))} mm · ${esc(v.colors.join(', '))}</p>
    <p>Generic PLA · 0.4 mm nozzle · 0.20 mm layers · Textured PEI</p>
    <form id="approve" class="stack"><label class="choice"><input name="confirm" type="checkbox" required><span>I reviewed all first layers, dimensions and profile. ${check}</span></label>
    ${pin}<button class="primary">Approve for Studio</button></form><p>This approves only the selected version. Check printer and filament mapping in Studio. Printing stays manual.</p>`,key());
}
function reset(){
  ++generation;clearCode();closeModal();seen.clear();data=null;csrf='';lastHtml='';
  dock.hidden=true;dock.replaceChildren();screenEl.replaceChildren();
  $('#extension').replaceChildren();$('#offline').hidden=true;
  page='home';projectId=deviceId=null;projectTab=deviceTab='overview';directorTab='work';toolFilter='detected';inventoryModule=inventoryCategory='';toolPage=projectListPage=0;maintenanceStatus=null;referenceView=null;printView=null;
}
async function api(path,body={}){
  const options={credentials:'same-origin',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(25000)};
  if(path!=='/api/session')Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json','X-FlashHook-CSRF':csrf},body:JSON.stringify(body)});
  const rev=generation;
  const res=await fetch(path,options);
  let result;try{result=await res.json();}catch(e){if(path==='/api/cloud/maintenance')throw Error('Coordinator response interrupted. Wait for any restart, then refresh status.');throw Error('Coordinator returned an incomplete response. Refresh status before retrying.');}
  if(rev!==generation)throw Error('Session changed.');
  if(!res.ok){
    if(res.status===401 && data){reset();start();}
    throw Error(result?.error||'Could not complete the request.');
  }
  return result;
}
// Polling is serialized. After a mutation we need a snapshot from *after*
// the server's reply, even if the previous poll was in flight at submission.
async function refresh(afterMutation=false){
  if(fetching && afterMutation)await fetching;
  if(!csrf)return;
  if(!fetching)fetching=readSnapshot().finally(()=>{fetching=null;});
  return fetching;
}
async function readSnapshot(){
  const rev=generation;
  try{
    const k=interfaceKey();
    const body=k&&!document.hidden?{interfaceKey:k}:{};
    const current=data?.interfaces?.devices?.find(n=>n.id===data.interfaces.current);
    if(body.interfaceKey&&current?.hardwareShared===true)body.interfaceReport=browserHardware();
    const snapshot=await api('/api/cloud/snapshot',body);
    if(!Array.isArray(snapshot.workflows)||!Array.isArray(snapshot.nodes))throw Error('Incomplete coordinator response.');
    data=snapshot; verifyDisplay();
    $('#offline').hidden=true;
    render();
  }catch(e){
    if(csrf && rev===generation){
      $('#offline').hidden=false;
      if(!data)screenEl.innerHTML='<p>Coordinator unavailable. Check the private connection and try again.</p>';
    }
  }
}
async function start(){
  try{
    const r=await api('/api/session');
    csrf=r.csrf;
    $('#offline').hidden=true;
    if(!r.authorized){
      screenEl.innerHTML=bar()+$('#login').innerHTML;return;
    }
    $('#extension').innerHTML=window.phoneExtension?.header?.()||'';
    await refresh();rememberRoute();
  }catch(e){screenEl.innerHTML='<p>Could not connect to My AI Cloud.</p>'+btn('refresh','Try again');}
}
async function dispatch(act){
  const [name,arg]=act.split(':');
  if(act==='refresh')return csrf && !$('#unlock') ? refresh() : start();
  if(act==='close')return closeModal();
  if(!data)return;
  if(Object.hasOwn(navTitles,act))return navigate(act);
  if(act==='director')return navigate('director');
  if(name==='director-tab'&&['work','resources','advanced'].includes(arg)){directorTab=arg;rememberRoute();return render(true);}
  if(act==='priority-controls'){return modal('GPU reservations','<p>Use the full AI Director for the existing protected GPU controls.</p>'+advanced('Open advanced controls'));}
  if(name==='project-tab'&&['overview','tasks','print','history'].includes(arg)){projectTab=arg;rememberRoute();return render(true);}
  if(name==='device-layout'&&layouts.includes(arg)){deviceLayout=arg;storageSet('my-ai-cloud.device-layout',arg);return render(true);}
  if(act==='register-interface')return registerInterfaceForm();
  if(name==='interface-sharing'&&deviceAccess()&&interfaceNode(fleetNode(arg))){
    const n=fleetNode(arg),enabled=n.hardwareShared!==true;
    if(enabled&&!isThisDisplay(n))throw Error('Enable reporting from that device itself.');
    return modal(enabled?'Share browser hardware':'Pause hardware sharing',`<form class="stack" id="interface-sharing" data-device="${esc(arg)}" data-enable="${enabled?'yes':'no'}"><p>${enabled?'Share browser-reported logical threads, approximate memory, CSS screen size, touch and selected web API availability. Native app inventory is not read.':'Stop reporting and clear the stored browser sample.'}</p>${pin}<button class="primary">${enabled?'Enable browser hardware reporting':'Pause hardware reporting'}</button></form>`);
  }
  if(name==='rename-interface'&&deviceAccess()&&interfaceNode(fleetNode(arg)))return modal('Rename device',`<form class="stack" id="rename-interface" data-device="${esc(arg)}"><label class="field">Device name<input name="label" required maxlength="40" value="${esc(fleetNode(arg).label)}"></label>${pin}<button class="primary">Save name</button></form>`);
  if(name==='forget-interface'&&deviceAccess()&&interfaceNode(fleetNode(arg)))return modal('Remove device',`<form class="stack" id="forget-interface" data-device="${esc(arg)}"><p>Remove ${esc(fleetNode(arg).label)} from the fleet. This does not lock or revoke workspace access.</p><label class="choice"><input type="checkbox" name="confirm" required>Remove registration</label>${pin}<button class="secondary">Remove device</button></form>`);
  if(name==='device-tab'&&['overview','hardware','tools','sharing'].includes(arg)){deviceTab=arg;toolPage=0;toolFilter='detected';rememberRoute();return render(true);}
  if(name==='project-page'){projectListPage=Math.max(0,projectListPage+(arg==='next'?1:-1));return render(true);}
  if(name==='tool-page'){toolPage=Math.max(0,toolPage+(arg==='next'?1:-1));return render(true);}
  if(name==='tool-filter'&&['all','detected','prospect'].includes(arg)){toolFilter=arg;toolPage=0;return render(true);}
  if(name==='device-tools'&&['all','detected'].includes(arg)){toolFilter=arg;toolPage=0;return render(true);}
  if(act==='tool-modules')return modal('Workflow tool filters',group(item('asset-tools','grid','All workflows','Compare the full fleet'),...Object.entries(workflowTools).map(([k,v])=>item('tool-module:'+k,'grid',v.name,v.summary))));
  if(act==='tool-categories')return modal('Tool categories',group(item('tool-category:all','cube','All categories'),...Object.keys(toolGroups).map(k=>item('tool-category:'+esc(k),'cube',esc(k)))));
  if(name==='tool-category'&&(arg==='all'||Object.hasOwn(toolGroups,arg))){inventoryCategory=arg==='all'?'':arg;toolPage=0;closeModal();return render(true);}
  if(name==='maint')return maintenanceForm(arg);
  if(act==='maintenance-more'){
    try{maintenanceStatus=await api('/api/cloud/maintenance',{action:'status'});}catch(e){return notify(e.message);}
    return modal('Maintenance options',group(item('maint:restart','refresh','Restart My AI Cloud','Wait until idle'),maintenanceStatus?.previous?item('maint:rollback','history','Restore previous version','Preserve projects'):'',maintenanceStatus?.reboot?item('maint:reboot','power','Restart Windows','Check unsaved work first','amber'):''));
  }
  if(act==='queue-plan')return queuePlan();
  if(act==='review-plan')return reviewPlan();
  if(act==='references')return referencePicker();
  if(act==='prepare-print')return preparePrint();
  if(act==='download-print')return downloadPrint();
  if(act==='headless-wizard'){
    if(!deviceAccess() || !$('#offline').hidden)throw Error('Connect to the private workspace before downloading.');
    const res=await fetch('/api/cloud/headless-wizard',{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{'Content-Type':'application/json','X-FlashHook-CSRF':csrf},body:'{}'});
    if(!res.ok||res.headers.get('Content-Type')!=='application/zip')throw Error('Setup wizard is not available on this coordinator.');
    const blob=await res.blob();if(!blob.size||blob.size>1048576)throw Error('Invalid setup download.');
    const url=URL.createObjectURL(blob),a=document.createElement('a');
    a.href=url;a.download='MyAICloud-Headless-Setup-v0.5.8.zip';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    notify('Extract on Windows, then double-click Start-Headless-Setup.cmd.');
    return;
  }
  if(act==='reconcile'){if(!$('#offline').hidden)throw Error('Reconnect before checking.');if(!project()?.dispatchId)return;await api('/api/cloud/reconcile',{workflowId:projectId});await refresh(true);return notify('Checked existing job. No resubmission.');}
  if(act==='cancel-project'){const w=project();if(w)return modal('Cancel before dispatch',`<form id="cancel-project" class="stack"><p>Cancel this request before dispatch. This does not retry or cancel a provider job already submitted.</p><label class="choice"><input type="checkbox" name="confirm" required><span>Confirm cancellation</span></label><button class="secondary">Cancel project</button></form>`,'review:'+reviewKey(w));}
  if(act.startsWith('ext-'))return window.phoneExtension?.action?.(act,data);
  if(deviceAccess()){
    if(name==='private')return privatePanel();
    if(name==='invite')return navigate('pair');
    if(name==='tailscale-discovery')return modal('Discover Tailscale devices',
      '<p>Read the coordinator’s local Tailscale peer list. No network scan, settings change or device enrollment.</p><form class="stack" id="tailscale-discovery">'+pin+'<button class="primary">Find devices</button></form>','tailscale-peers');

    if(name==='pair-pin')return navigate('pair');
    if(name==='legacy-options')return legacyOptions();
    if(name==='legacy-pin')return inviteForm();
    if(name==='invite-legacy')return inviteForm(true);
    if(name==='setup-usb')return modal('USB setup file',`<p>Creates a one-use Linux setup ticket. Save it privately to USB and select it in the installer within 30 minutes. Only the intended device should read it.</p><form id="usb-setup" class="stack">${pin}<button class="primary">Download setup file</button></form>`);
    if(name==='recover')return reconnectForm(arg);
    if(name==='block-recover')return reconnectForm(arg,true);
    if(name==='forget')return modal('Forget device',`<p>This removes access and reconnect identity. A fresh approved pairing is required.</p><form id="forget" class="stack"><input type="hidden" name="device" value="${esc(arg)}">${pin}<button class="secondary">Forget permanently</button></form>`);
    if(name==='member')return memberPanel(arg);
    if(name==='name-paired'&&node(arg)){deviceId=arg;deviceTab='overview';navigate('device');return dispatch('rename');}
    if(name==='withdraw')return modal('Cancel open invitation','<form class="stack" id="withdraw">'+pin+'<button class="primary">Cancel code</button></form>');
    if(name==='rules')return rulePicker();
    if(name==='rule')return ruleForm(arg);
  }
  if(name==='project'){
    projectId=arg;mode=activeMode(project());projectTab='overview';
    return navigate('project');
  }
  if(name==='node'){deviceId=arg;deviceTab='overview';toolFilter='detected';toolPage=0;return navigate('device');}
  if(name==='mode'&&modes.includes(arg)){mode=arg;rememberRoute();return render();}
  if(name==='layer')return layer(arg);
  if(act==='details')return details();
  if(act==='hardware')return hardware();
  if(act==='rescan-fleet'&&deviceAccess()){
    if(!$('#offline').hidden)throw Error('Reconnect before rescanning.');
    let queued=0,failed=0;
    for(const n of devices().filter(n=>connected(n)&&data.devices?.[n.id]?.inventory)){
      try{await api('/api/cloud/inventory-refresh',{node:n.id});queued++;}
      catch(e){failed++;}
    }
    notify(queued+' read-only rescans requested'+(failed?' · '+failed+' unavailable':'')+'. Refresh after devices report.');
    return;
  }
  if(act==='rescan'&&deviceAccess()){
    if(!$('#offline').hidden||!node(deviceId)||!connected(node(deviceId)))throw Error('Reconnect before rescanning.');
    await api('/api/cloud/inventory-refresh',{node:deviceId});
    closeModal();notify('Rescan requested. Results will appear after the next device report.');
    return;
  }
  if(act==='asset-tools'||act==='inventory')return assetTools();
  if(act==='qualification-queue'){toolPage=0;return navigate('qualification');}
  if(act==='export-inventory')return exportInventory();
  if(name==='tool-module'&&Object.hasOwn(workflowTools,arg))return assetTools(arg);
  if(act==='updates')return updates();
  if(act==='send')return send();
  if(act==='approval')return approval();
  if(name==='studio'){
    const v=current(),p=v?.plates.find(p=>p.id===arg);
    if(v?.stage!=='approved'||!p?.stats?.sha256)return;
    return modal('Open in Studio',`<p>Ask ${esc(p.label||'the slicing device')} to open approved plate ${esc(p.plate||1)} in Bambu Studio. This does not start a print.</p>
      <form class="stack" id="studio" data-plate="${esc(p.id)}">${pin}<button class="primary">Open approved plate</button></form>`,key());
  }
  if(act==='rename'){
    return modal('Rename device',`<p>This changes the label in My AI Cloud only.</p><form id="rename" class="stack">
      <label class="field">Display name<input required maxlength="32" name="alias" value="${esc(node(deviceId).label)}"></label><button class="primary">Save name</button></form>`);
  }
  if(act==='lock'){
    await api('/api/lock');reset();await start();
  }
}
async function submit(form){
  const fields=new FormData(form),id=form.id;
  form.querySelectorAll('[type=password]').forEach(el=>{el.value='';});
  if(id==='unlock'){
    await api('/api/unlock',{passphrase:fields.get('secret')});
    return start();
  }
  if(!data||!$('#offline').hidden)throw Error('Reconnect before submitting.');
  if(deviceAccess()&&['issue','revoke','withdraw','rules','forget','recover','block-reconnect','usb-setup'].includes(id))return storeAccess(form,fields);
  if(id==='tailscale-discovery'){
    if(!deviceAccess()||!/^\d{4}$/.test(fields.get('pin')||''))throw Error('Enter your workspace PIN.');
    const report=await api('/api/cloud/tailscale-discovery',{pin:fields.get('pin')});
    if(document.hidden||!form.isConnected)return;
    const rows=Array.isArray(report.peers)?report.peers.slice(0,64):[];
    if(report.state!=='connected')return modal('Tailscale devices','<p>Private network discovery unavailable. Check Tailscale on the coordinator and try again.</p>'+btn('tailscale-discovery','Try again','secondary'));
    const platformNames={windows:'Windows',linux:'Linux',android:'Android',ios:'iOS / iPadOS',macos:'macOS',freebsd:'FreeBSD',tvOS:'Apple TV'};
    return modal('Tailscale devices','<p>Visible private peers · not proof of app enrollment or connection reachability.</p>'+
      (rows.length?group(...rows.map(p=>read('devices',esc(p.name),esc((platformNames[p.platform]||'Other')+' · '+p.address+' · '+(p.online===true?'Reported online':p.online===false?'Reported offline':'Status unknown')),p.online===true?'green':'gray'))):'<p>No visible peer devices reported.</p>')+
      (report.truncated?'<p>Showing the first 64 peers.</p>':'')+
      '<p>Mobile: open the current private workspace URL on that device and register it. Windows/Linux: install the agent and enter your existing four-digit workspace PIN on the intended device. Network names are hints, not identity proof.</p>'+
      btn('pair-pin','Continue to My AI Cloud setup','primary')+btn('tailscale-discovery','Refresh discovery','secondary'),'tailscale-peers');
  }
  if(id==='interface-sharing'){
    const n=fleetNode(form.dataset.device),enabled=form.dataset.enable==='yes';
    if(!deviceAccess()||!interfaceNode(n)||!/^\d{4}$/.test(fields.get('pin')||''))throw Error('Review the device and enter your workspace PIN.');
    if(enabled&&!isThisDisplay(n)||enabled===(n.hardwareShared===true))throw Error('Sharing changed. Review again.');
    await api('/api/cloud/interface-device',{action:'sharing',id:n.id,key:isThisDisplay(n)?interfaceKey():'',hardware:enabled,pin:fields.get('pin')});
    closeModal();await refresh(true);await refresh(true);notify(enabled?'Browser hardware reporting enabled.':'Browser hardware reporting paused.');return;
  }
  if(['register-interface','rename-interface','forget-interface'].includes(id)){
    if(!data.interfaces||!deviceAccess())throw Error('Private workspace required.');
    const pinValue=fields.get('pin');
    if(!/^\d{4}$/.test(pinValue||''))throw Error('Enter your workspace PIN.');
    if(id==='register-interface'){
      if(!canRegister())throw Error('This browser is already registered.');
      let k=interfaceKey();
      if(!k){
        k=Array.from(globalThis.crypto.getRandomValues(new Uint8Array(32)),x=>x.toString(16).padStart(2,'0')).join('');
        if(!storageSet(interfaceKeyName,k))throw Error('Browser storage is unavailable. Enable site storage to register.');
      }
      await api('/api/cloud/interface-device',{action:'register',label:fields.get('label'),kind:fields.get('kind'),platform:fields.get('platform'),key:k,pin:pinValue});
    }else{
      const n=fleetNode(form.dataset.device);
      if(!interfaceNode(n))throw Error('Interface not registered.');
      if(id==='forget-interface'&&!fields.has('confirm'))throw Error('Confirm removal.');
      const request={action:id==='rename-interface'?'rename':'forget',id:n.id,pin:pinValue};
      if(request.action==='rename')request.label=fields.get('label');
      await api('/api/cloud/interface-device',request);
      if(request.action==='forget'&&isThisDisplay(n))storageRemove(interfaceKeyName);
    }
    closeModal();await refresh(true);navigate('devices');notify(id==='register-interface'?'Workspace device registered.':'Device registration updated.');return;
  }
  if(id==='create'){
    const assetNode=fields.get('assetNode'),textNode=fields.get('textNode');
    if(![assetNode,textNode].every(id=>node(id)&&connected(node(id))))throw Error('A selected device is unavailable.');
    const result=await api('/api/cloud/create',{brief:fields.get('brief'),constraints:fields.get('constraints'),assetNode,textNode,split:assetNode!==textNode});
    projectId=result.workflowId;mode='ams';projectTab='overview';
    await refresh(true);navigate('project');return;
  }
  if(id==='maintenance'){
    const action=fields.get('action'),offer=offered(data.updates);
    if(!Object.hasOwn(maintenanceLabels,action)||!/^\d{4}$/.test(fields.get('pin')||'')||action!=='check'&&!fields.has('confirm'))throw Error('Confirm the action and enter your workspace PIN.');
    if(action==='install'&&(!offer||offer!==fields.get('commit')))throw Error('The offered revision changed. Check updates again.');
    const request={action,password:fields.get('pin')};
    if(action!=='check')request.confirm=action.toUpperCase();
    if(action==='install')request.commit=offer;
    maintenanceBusy=true;
    try{
      const result=await api('/api/cloud/maintenance',request);
      closeModal();
      if(result.accepted){notify('Maintenance accepted. Reconnect after restart.');return;}
      await refresh(true);if(page==='updates')render(true);
      notify(action==='check'?'Update check complete.':result.queued?'Queued. Active jobs will finish first.':'Update preference saved.');
    }catch(e){closeModal();notify(e.message+' Check status before retrying.');}
    finally{maintenanceBusy=false;if(page==='updates')render(true);}
    return;
  }
  if(['queue-plan','start-plan','cancel-project'].includes(id)){
    const w=project();if(!w||formContext!=='review:'+reviewKey(w))throw Error('Project changed. Review again.');
    if(id==='queue-plan'){
      const input=fields.get('payload')||'{}',payload=JSON.parse(input);
      if(!payload||typeof payload!=='object'||Array.isArray(payload))throw Error('Request settings must be a JSON object.');
      await api('/api/cloud/prepare',{workflowId:w.id,payload});
    }else if(id==='start-plan'){
      if(!fields.has('approved')||!w.review?.id||w.review.otherSession||w.review.expires<=Date.now()/1000)throw Error('Review expired or not approved.');
      await api('/api/cloud/start',{workflowId:w.id,reviewId:w.review.id,approved:true});
    }else{
      if(!fields.has('confirm'))throw Error('Confirm cancellation.');
      await api('/api/cloud/cancel',{workflowId:w.id});
    }
    closeModal();await refresh(true);notify('Request saved. Check current project status.');return;
  }
  if(id==='prepare-print'){
    const w=project(),view=printView,previous=data.slicing?.batches?.[w?.id];
    if(!view||!w||formContext!=='print-source:'+printKey(w)||view.wid!==w.id||view.job!==w.tasks?.asset?.jobId||view.previous!==(previous?.id||null))throw Error('Model or print set changed. Review again.');
    const count=Number(fields.get('count')),method=fields.get('method'),printer=fields.get('printer'),sizeMm=Number(fields.get('size')),source=fields.get('source');
    if(!view.attached&&!view.sources?.some(x=>x.key===source)||!['x1c','a1-mini'].includes(printer)||!Number.isInteger(sizeMm)||sizeMm<10||sizeMm>(printer==='a1-mini'?170:245)||!['native','bands'].includes(method)||!/^\d{4}$/.test(fields.get('pin'))||previous&&!fields.has('replace'))throw Error('Review source, printer, size, replacement and PIN.');
    let recipe,color;
    if(method==='native'){recipe={method};color=fields.get('singleColor').toUpperCase();}
    else{
      if(![2,3,4].includes(count))throw Error('Choose two to four colors.');
      const colors=Array.from({length:count},(_,i)=>String(fields.get('color'+i)).toUpperCase());
      const cuts=Array.from({length:count-1},(_,i)=>Number(fields.get('cut'+i)));
      if(new Set(colors).size!==colors.length||colors.some(c=>!/^#[0-9A-F]{6}$/.test(c))||cuts.some((c,i)=>!Number.isInteger(c)||c<5||c>95||i&&c<=cuts[i-1]))throw Error('Choose valid colors and increasing cut percentages.');
      recipe={method,colors,cuts};color=colors[0];
    }
    const request={action:'generate-all',workflowId:w.id,jobId:view.job,previousId:view.previous,replace:!!previous,node:'',printer,sizeMm,autoSend:false,recipe,color,pin:fields.get('pin')};
    if(!view.attached)request.sourceKey=source;
    await api('/api/cloud/slicing',request);closeModal();await refresh(true);notify('Print preparation queued. No slicing or printing started.');return;
  }
  if(id==='select-reference'){
    const view=referenceView,w=project(),index=Number(fields.get('index'));
    if(!view||!view.ticket||!fields.has('index')||!Number.isInteger(index)||index<0||index>3||formContext!=='reference:'+referenceKey(w)||view.wid!==w.id||w.referenceDecision)throw Error('Reference changed. Reopen the project.');
    const request={workflowId:w.id,action:'select',ticket:view.ticket,index,approved:true};
    // A lost response is ambiguous; never allow a retry with the same UI ticket.
    view.ticket=null;closeModal();
    try{await api('/api/cloud/references',request);await refresh(true);notify('Reference accepted. Checking existing job.');}
    catch(e){await refresh(true);notify(e.message+' Check the existing job before taking another action.');}
    return;
  }
  if(id==='rename'){
    const name=fields.get('alias').trim();
    if(!name)throw Error('Enter a display name.');
    await api('/api/cloud/pairing',{action:'rename',id:deviceId,name});
  }else if(['slice','approve','studio'].includes(id)){
    if(!formContext||formContext!==key())throw Error('The slice changed. Review it again.');
    const v=current(),pin=fields.get('pin');
    if(!/^\d{4}$/.test(pin))throw Error('Enter your four-digit workspace PIN.');
    const request={workflowId:projectId,id:batch(project()).id,mode,pin};
    if(id==='slice'){
      const dest=fields.get('node');
      if(!eligible().some(w=>w.id===dest))throw Error('Device no longer ready.');
      if(v.stage==='ready')request.action='batch-send';
      else if(retryable(v))Object.assign(request,{action:'batch-retry',plateIds:v.plates.map(p=>p.id)});
      else throw Error('Review the latest slicing status.');
      request.node=dest;
    }else if(id==='studio'){
      const p=v.plates.find(p=>p.id===form.dataset.plate);
      if(v.stage!=='approved'||!p?.stats?.sha256)throw Error('Review the latest plate status.');
      Object.assign(request,{action:'batch-open',plate:p.id,sha256:p.stats.sha256});
    }else{
      if(!fields.has('confirm')||v.stage!=='review'||!v.plates.length||!v.plates.every(reviewed))throw Error('Review every first layer again.');
      Object.assign(request,{action:'batch-approve',hashes:v.plates.map(p=>p.stats.sha256),checked:true});
    }
    const result=await api('/api/cloud/slicing',request);
    if(result.message)notify(result.message);
    seen.clear();
  }else return;
  closeModal();await refresh(true);
}
$('#phone').addEventListener('click',event=>{
  const button=event.target.closest('[data-act]');
  if(!button||busy||button.disabled||!button.isConnected)return;
  event.preventDefault();
  const act=button.dataset.act;
  if(['rescan','rescan-fleet','reconcile','lock','references','prepare-print','download-print','headless-wizard'].includes(act)){busy=true;Promise.resolve(dispatch(act)).catch(e=>notify(e.message)).finally(()=>{busy=false;});}
  else dispatch(act).catch(e=>notify(e.message));
});
$('#phone').addEventListener('submit',async event=>{
  if(!['unlock','tailscale-discovery','interface-sharing','register-interface','rename-interface','forget-interface','slice','approve','studio','rename','create','issue','revoke','withdraw','rules','forget','recover','block-reconnect','usb-setup','maintenance','queue-plan','start-plan','cancel-project','select-reference','prepare-print'].includes(event.target.id))return;
  event.preventDefault();
  if(busy)return;
  busy=true;
  const button=event.target.querySelector('button');
  if(button)button.disabled=true;
  try{await submit(event.target);}catch(e){notify(e.message);}
  finally{busy=false;if(button)button.disabled=false;}
});
document.addEventListener('change',event=>{if(event.target.closest('#prepare-print')&&['method','count','printer'].includes(event.target.name))syncPrintForm(event.target.form);});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!busy)closeModal();});
window.refreshPhone=refresh;
window.addEventListener('pageshow',e=>{if(e.persisted){reset();start();}});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&data&&!busy)refresh();});
setInterval(()=>{if(data&&!document.hidden&&!busy)refresh();},4000);
start();


})();
