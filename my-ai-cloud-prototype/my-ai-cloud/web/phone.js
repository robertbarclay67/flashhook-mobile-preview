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
const classic=(label='Open classic workspace')=>`<a class="secondary" href="/">${label}${ic('arrow','sm')}</a>`;
const bar=(parent='')=>`<header class="bar">${parent?btn(parent,ic('back')+navTitles[parent],'back'):`<span class="logoWrap">${logo}<strong>My AI Cloud</strong></span>`}
${btn('refresh',`<span class="tag">${ic('refresh','sm')}${data?.demo?'Simulation':'Refresh'}</span>`,'previewBtn','aria-label="Refresh status"')}</header>`;
let data, csrf='', page='home', projectId, deviceId, mode='ams', busy=false, fetching=null;
let lastHtml='', toastTimer, focusBefore, formContext='', generation=0;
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
  return {v,stage,device,blocked,badge,reason:esc(reason||(blocked?'No reason reported. Check the device and file in the classic workspace.':''))};
};
const palette=colors=>`<span class="swatches">${(colors||[]).filter(c=>/^#[\da-f]{6}$/i.test(c)).map(c=>`<svg viewBox="0 0 18 18" aria-label="${c}"><rect x="1" y="1" width="16" height="16" rx="5" fill="${c}" stroke="#ffffff66"/></svg>`).join('')}</span>`;
const available=n=>`<span class="cond"><i class="dot ${connected(n)?'live':'gold'}"></i>${connected(n)?'Online':'Offline'}</span>`;
const deviceTile=n=>btn('node:'+esc(n.id),`<span class="row between">${ic(local(n)?'desk':'laptop','dtype')}${available(n)}</span><span class="grow"><span class="name clip">${esc(n.label)}</span><span class="subline">${local(n)?'Coordinator':worker(n.id)?.agent?.platform==='linux'?'Linux agent':'Cloud agent'}</span></span>`,'tile');
const count=()=>`${devices().filter(connected).length} of ${devices().length} online`;
const illustration=w=>`<span class="art">${tug(w)?boat():ic('cube')}</span>${tug(w)?'<span class="illus">Illustration</span>':''}`;
const compactName=w=>w.name||w.title ? jobName(w) : esc(w.brief?.replace(/^create (?:a |an )?/i,'').split(/ (?:with|for|and) /i)[0].replace(/^./,c=>c.toUpperCase())||'Untitled project');
function home(){
  const attention=w=>{
    const stage=batch(w)?.variants?.[activeMode(w)]?.stage;
    if(['slicing','queued','review'].includes(stage))return 0;
    if(['planning','queued_for_capacity','preparing','running','awaiting_review','awaiting_approval'].includes(w.state))return 1;
    if(stage==='blocked'||w.state==='needs_attention')return 2;
    return 3;
  };
  const focus=[...jobs()].sort((a,b)=>attention(a)-attention(b)||(b.updated||b.created||0)-(a.updated||a.created||0))[0];
  let hero='<div class="card stack"><h2>Ready to plan</h2><p>Choose the devices to work on your first project.</p>'+action('create','New project')+'</div>';
  if(focus){
    const m=activeMode(focus),{v,badge,stage,device,blocked,reason}=statusFor(focus,m);
    const version=v?variants[modes.indexOf(m)]:'Project';
    hero=`<div class="card hero"><div class="stage">${illustration(focus)}
        <div class="topinfo">${badge}<span class="tech">${ic('layers','sm')}${version}</span></div></div>
        <div class="content"><div class="row between"><div class="grow"><h2 class="clip">${compactName(focus)}</h2>
        <div class="sub">${ic(device?'laptop':'cube','sm')}<span class="clip">${device?esc(device):v?'Print files':tagFor(stage)}</span></div></div>
        ${palette(v?.colors)}</div>
        ${blocked?`<p class="reason wrap">${reason}</p>`:''}
        ${btn('project:'+esc(focus.id),`<span>${blocked?'Check '+version:stage==='review'?'Review '+version+' layers':'View '+version.toLowerCase()}</span>${ic('arrow')}`,'primary right')}</div></div>`;
  }
  return bar()+head('AI Director','',btn('devices',`<span class="cond"><i class="dot live"></i>${count()}</span>`,'link'))+
    hero+`<div class="sectionhead"><h2>Devices</h2>${btn('devices','View all'+ic('next','sm'),'link')}</div>
    <div class="pair">${devices().slice(0,2).map(deviceTile).join('')}</div>`;
}
function projectsPage(){
  return bar()+head('Projects','',btn('create',ic('create','sm')+'New','link'))+
    (jobs().length?group(...jobs().map(w=>{
      const m=activeMode(w),s=statusFor(w,m);
      return item('project:'+esc(w.id),tug(w)?'ship':'cube',`<span class="short">${jobName(w)}</span>`,
        (s.v?variants[modes.indexOf(m)]+' · ':'')+tagFor(s.stage),s.blocked?'amber':'');
    })):'<p>No projects yet.</p>');
}
const key=()=>JSON.stringify([projectId,batch(project())?.id,mode,current()?.sha256,current()?.stage,current()?.plates?.map(p=>[p.id,p.stage,p.stats?.sha256])]);
const reviewed=p=>seen.get(key()+p.id)>Date.now();
const plateSummary=p=>`Plate ${esc(p.plate||1)} · ${esc(p.stats?.time||tagFor(p.stage))}`;
function projectPage(){
  const w=project(); if(!w)return projectsPage();
  const b=batch(w),s=statusFor(w,mode),v=s.v,plates=v?.plates||[];
  const summary=bar('projects')+head(compactName(w),b?`${esc(b.printer?.toUpperCase()||'')} · ${esc(b.sizeMm)} mm · ${esc(b.source?.name||'Print files')}`:tagFor(w.state));
  const detail=item('details','write','Project details','Brief, tasks and where they ran');
  if(!b)return summary+`<div class="stack">${group(detail)}
    <p>Open the classic workspace for planning, approvals and print preparation.</p>${classic()}</div>`;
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
    actions=(s.device&&node(plates[0]?.node)?action('node:'+esc(plates[0].node),'Check '+esc(s.device)) :action('devices','Check devices'))+classic('Advanced controls');
  }
  return summary+`<div class="stack tight">${tabs}<div class="card job">
    <div class="row between"><h3>${['Single color','AMS assembly','No AMS parts'][modes.indexOf(mode)]}</h3>${s.badge}</div>
    ${s.reason?`<p class="caption wrap ${s.blocked?'warn':''}">${s.reason}</p>`:''}
    ${s.device?`<div class="row small">${ic('laptop','sm')}${esc(s.device)}</div>`:''}
    ${v?.sha256?`<div class="row between"><strong>${plates.length} plate${plates.length===1?'':'s'}</strong>${palette(v.colors)}</div>
    <p>${esc(v.dimensions?.join(' × ')||'Unknown size')} mm assembled</p>`:''}
    </div>${actions}${lockline()}${group(detail)}</div>`;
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
  const view=workflowTools[filter], keys=view?.keys;
  const chooser=view?group(item('asset-tools','back','All workflow tools','Compare the full fleet')):
    group(...Object.entries(workflowTools).map(([k,v])=>item('tool-module:'+k,'grid',v.name,v.summary)));
  modal(view?view.name+' · Tools':'AI Director · Tool inventory',chooser+
    '<p>Available = approved, connected adapter. Detected tools require qualification before automatic dispatch. Meshy web/API access is not verified by a local installation scan. Pinokio is a launcher, not an engine.</p>'+
    (filter==='cortex'?'<p>Laser and printer preparation only. The xTool M2 uses xTool Studio; LightBurn and legacy XCS are not M2 control adapters.</p>':'')+
    (filter==='r2'?'<p>Firmware and electronics preparation only. No automatic flash, drive or actuator control.</p>':'')+
    Object.entries(toolGroups).filter(([_,names])=>!keys||names.some(k=>keys.includes(k))).map(([category,names])=>'<h3>'+category+'</h3>'+group(...names.filter(k=>!keys||keys.includes(k)).map(k=>{
      const reports=devices().map(n=>({n,t:data.devices?.[n.id]?.inventory?.tools?.[k]})).filter(x=>x.t?.detected);
      return read('cube',tools[k],reports.length?reports.map(({n,t})=>esc(n.label)+' · '+toolLabel(t)).join(' · ')+(reports.filter(x=>x.t.available).length>1?' · Multiple ready devices':''):'No detection in shared inventory',reports.some(x=>x.t.available)?'green':'gray');
    }))).join(''));
}
const gib=x=>Number.isFinite(x)?(x/1024).toFixed(1)+' GiB':'—';
const toolLabel=t=>!t?'Not reported':!t.detected?'Not detected':!t.compatible?(t.localApi?'Detected · local API responding · adapter not qualified':'Detected · adapter not qualified'):!t.shared?'Detected · private':t.available?'Shared · available':'Shared · unavailable';
const agentFor=n=>local(n)?data.slicing?.coordinatorAgent:worker(n.id)?.agent;
const version=a=>a?.version?' · v'+esc(a.version):'';
const role=n=>local(n)?'Coordinator':agentFor(n)?.platform==='linux'?'Linux agent':'Cloud agent';
function deviceRow(n){
  const agent=agentFor(n);
  return item('node:'+esc(n.id),local(n)?'desk':'laptop',esc(n.label),
    `${connected(n)?'Online':'Offline'} · ${role(n)}${version(agent)}`,connected(n)?'green':'amber');
}
function devicesPage(){
  return bar()+head('Devices',count())+`<div class="stack">${group(...devices().map(deviceRow))}
    ${deviceAccess()?action('invite','Pair a device','devices'):''}
    ${deviceAccess()&&pendingList().length?pendingRows():''}
    ${item('asset-tools','cube','AI Director tool inventory','Compare software and available adapters')}
    ${item('settings','sliders','Device settings','Pairing, startup and updates')}</div>`;
}
function devicePage(){
  const n=node(deviceId); if(!n)return devicesPage();
  const d=data.devices?.[n.id],a=agentFor(n),inv=d?.inventory,w=worker(n.id),on=connected(n);
  const metrics=[['cpu','CPU'],['gpu','GPU'],['memory','RAM']].map(([k,label])=>{
    const x=on?d?.load?.[k]:null;
    return `<div class="row"><span>${label}</span><progress class="grow" aria-label="${label}" max="100" value="${Number.isInteger(x)?x:0}"></progress><b>${Number.isInteger(x)?x+'%':'—'}</b></div>`;
  }).join('');
  const vram=d?.vram;
  const memory=on&&vram?.totalMiB&&Date.now()/1000-vram.at<20?
    `${gib(vram.freeMiB)} free of ${gib(vram.totalMiB)}`:
    on&&Number.isFinite(inv?.freeVramMiB)?`${gib(inv.freeVramMiB)} free at discovery`:'No recent report';
  const startup=local(n)?({registered:'Startup task registered',disabled:'Disabled'}[a?.startup]||'Unverified'):
    a?.startup!=null?`${a.startup?(a.platform==='linux'?'User service registered':'Starts at sign-in'):'Manual start'} · Auto-resume ${a.resume?'on':'off'}`:'Unverified';
  const priority=data.priority?.[n.id];
  return bar('devices')+head(esc(n.label),role(n)+version(a),available(n))+`<div class="stack tight">
    ${!on?'<div class="caption warn">No recent heartbeat. Check the private connection and resume sharing on this device.</div>':''}
    <div class="card dashMetric">${metrics}<div class="row between"><b>VRAM</b><span>${memory}</span></div></div>
    <div class="card dashMetric"><h3>Hardware performance</h3>${detailMetrics(d,on)}</div>
    ${n.capabilities?.includes('qwen')?'<div class="card dashMetric"><h3>Qwen performance</h3>'+qwenMetrics(d?.performance)+'</div>':''}
    ${group(
      priority?read('zap','Shapecast priority',!priority.enabled?'Off':priority.active?'Active':priority.draining?'Waiting for idle':'Standby','green'):'',
      w&&a?.platform!=='linux'?read('layers','Bambu Studio',on?(w.ready?'Ready for slicing':esc(w.message||'Unavailable')):'Offline',on&&w.ready?'green':'gray'):'',
      a?.platform==='linux'?read('wire','Shared mode',a.mode==='qwen'?'Qwen':'Telemetry only'):'',
      read('power','Automatic startup',(on?'':'Last reported · ')+startup),
      item('hardware','grid','Hardware & tools',inv?`${esc(inv.platform)} · ${esc(inv.arch)} · ${gib(inv.ramMiB)} RAM`:'Waiting for discovery'),
      deviceAccess()&&data.sharing?.[n.id]?item('rule:'+esc(n.id),'sliders','Sharing rules',esc(holdText(n.id)||'No sharing hold')):'',
      item('rename','pen','Rename device',n.original?esc(n.original):'Only in My AI Cloud')
    )}${window.phoneExtension?.device?.(data,n)||''}</div>`;
}
function hardware(){
  const n=node(deviceId),inv=data.devices?.[n?.id]?.inventory,h=inv?.hardware||{};
  const rescan=deviceAccess()&&connected(n)?btn('rescan','Rescan tools','secondary'):'';
  if(!inv)return modal('Hardware & tools','<p>No hardware report yet. Check the agent inventory permission and version.</p>'+rescan);
  modal('Hardware & tools',rescan+`<p class="wrap">${esc(n.label)} · ${connected(n)?'Last inventory':'Offline · Last known inventory'}</p>`+
    group(read('grid',esc(h.cpuModel||h.board||inv.platform+' · '+inv.arch),`${esc(inv.platform)} · ${esc(inv.arch)} · ${esc(h.physicalCores??'—')} physical cores · ${esc(inv.cpuThreads??'—')} threads · ${gib(inv.ramMiB)} RAM`),
    read('desk',esc(h.gpuModel||inv.gpu?.toUpperCase()||'Unknown')+' GPU',`${gib(inv.vramMiB??h.vramTotalMiB)} VRAM · ${esc(h.gpuPciId||'PCI identity unavailable')}`),
    numeric(h.activeCUs)?read('grid','Active GPU compute units',unit(h.activeCUs,' CUs')+' · '+esc(h.cuSource)):'',
    numeric(h.cuWriteMode)?read('info','BC-250 driver mode',unit(h.cuWriteMode,'')+' · Configured mode, not a CU count'):'',
    h.osRelease||h.kernel?read('info',esc(h.osRelease||inv.platform),esc(h.kernel||'Kernel unavailable')):'')+
    Object.entries(toolGroups).map(([category,keys])=>'<h3>'+category+'</h3>'+group(...keys.map(k=>read('cube',tools[k],inv.tools?.[k]?toolLabel(inv.tools[k]):'Not reported by this agent',inv.tools?.[k]?.available?'green':'gray')))).join(''));
}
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
    (pendingList().length?pendingRows():'')+
    (memberList().length?group(...memberList().map(m=>item('member:'+esc(m.id),'shield',esc(m.label),esc(m.hostname&&m.hostname!==m.label?m.hostname+' · '+scopeNames(m):scopeNames(m))))):'<p>No agents paired yet.</p>')+
    btn('withdraw','Cancel open invitation','secondary'));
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
document.addEventListener('visibilitychange',()=>{if(document.hidden)clearCode();});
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
  const updates=esc(updateSummary(u));
  return bar()+head('Settings','Personal Distributed AI'+version(a))+`<div class="stack">
    ${group(item('devices','devices','Devices & startup',count()),item('updates','refresh','Software updates',updates))}
    ${privateControls()}${window.phoneExtension?.settings?.(data)||''}
    ${group(item('classic','sliders','Classic workspace','Pairing, approvals and advanced settings'),
      item('lock','shield','Lock workspace','End this browser session','amber'))}
    ${lockline()}</div>`;
}
function createPage(){
  const pick=(field,label,c)=>`<label class="field">${label}<select name="${field}" required>
      <option value="">Select a device</option>${devices().filter(n=>n.capabilities?.includes(c)).map(n=>`<option value="${esc(n.id)}" ${connected(n)?'':'disabled'}>${esc(n.label)}${connected(n)?'':' · Offline'}</option>`).join('')}
    </select></label>`;
  return bar()+head('Create','Plan a model and its writing together.')+`<form id="create" class="stack">
    <label class="field">Project brief<textarea name="brief" required maxlength="4000" rows="4" placeholder="Describe the model and the text you need"></textarea></label>
    <label class="field">Constraints (optional)<input name="constraints" maxlength="500" placeholder="Size, style or audience"></label>
    ${pick('textNode','Qwen · Plan & write','qwen')}${pick('assetNode','Shapecast · Model','shapecast')}
    <button class="primary">Create plan${ic('arrow')}</button><p>This sends a planning request to Qwen. Review the plan in the classic workspace before starting generation.</p>
  </form>${group(item('asset-tools','cube','AI Director tool inventory','See available and detected tools'))}`;
}
const pages={home,projects:projectsPage,project:projectPage,create:createPage,devices:devicesPage,device:devicePage,settings:settingsPage};
function render(force=false){
  if(!data)return;
  const currentPage={project:'projects',device:'devices'}[page]||page;
  dock.hidden=false;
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
  if(formContext&&formContext!==key()){
    closeModal();notify('This slice changed. Review the latest version.');
  }
}
function navigate(to){
  closeModal();page=to;render(true);screenEl.scrollTop=0;screenEl.focus({preventScroll:true});
}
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
  overlay.hidden=true;dialog.replaceChildren();formContext='';
  screenEl.inert=dock.inert=$('#extension').inert=false;
  if(focusBefore?.isConnected)focusBefore.focus({preventScroll:true});
}
function details(){
  const w=project();
  modal('Project details',`<p class="wrap">${esc(w.brief)}</p>`+group(...Object.entries(w.tasks||{}).map(([k,t])=>read(k==='writing'?'write':'cube',title(k)+' · '+title(t.state),esc(node(t.nodeId)?.label||'Unassigned'))))+classic());
}
function updates(){
  const u=data.updates;
  const status=updateSummary(u);
  modal('Software updates',group(read('refresh','Automatic updates',u?u.auto?'Enabled':'Disabled':'Unavailable'),
    read('history','Installed revision',esc(u?.installed?.slice(0,12)||'Unknown')),
    read('clock','Status',esc(status)))+
    '<p>Open Settings &amp; connections in the classic workspace for updates and rollback.</p>'+classic());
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
  page='home';projectId=deviceId=null;
}
async function api(path,body={}){
  const options={credentials:'same-origin',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(25000)};
  if(path!=='/api/session')Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json','X-FlashHook-CSRF':csrf},body:JSON.stringify(body)});
  const rev=generation;
  const res=await fetch(path,options);
  const result=await res.json();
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
    const snapshot=await api('/api/cloud/snapshot');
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
    await refresh();
  }catch(e){screenEl.innerHTML='<p>Could not connect to My AI Cloud.</p>'+btn('refresh','Try again');}
}
async function dispatch(act){
  const [name,arg]=act.split(':');
  if(act==='refresh')return csrf && !$('#unlock') ? refresh() : start();
  if(act==='close')return closeModal();
  if(!data)return;
  if(Object.hasOwn(navTitles,act))return navigate(act);
  if(act==='classic'){location.href='/';return;}
  if(act.startsWith('ext-'))return window.phoneExtension?.action?.(act,data);
  if(deviceAccess()){
    if(name==='private')return privatePanel();
    if(name==='invite')return inviteForm();
    if(name==='invite-legacy')return inviteForm(true);
    if(name==='setup-usb')return modal('USB setup file',`<p>Creates a one-use Linux setup ticket. Save it privately to USB and select it in the installer within 30 minutes. Only the intended device should read it.</p><form id="usb-setup" class="stack">${pin}<button class="primary">Download setup file</button></form>`);
    if(name==='recover')return reconnectForm(arg);
    if(name==='block-recover')return reconnectForm(arg,true);
    if(name==='forget')return modal('Forget device',`<p>This removes access and reconnect identity. A fresh approved pairing is required.</p><form id="forget" class="stack"><input type="hidden" name="device" value="${esc(arg)}">${pin}<button class="secondary">Forget permanently</button></form>`);
    if(name==='member')return memberPanel(arg);
    if(name==='name-paired'&&node(arg)){deviceId=arg;navigate('device');return dispatch('rename');}
    if(name==='withdraw')return modal('Cancel open invitation','<form class="stack" id="withdraw">'+pin+'<button class="primary">Cancel code</button></form>');
    if(name==='rules')return rulePicker();
    if(name==='rule')return ruleForm(arg);
  }
  if(name==='project'){
    projectId=arg;mode=activeMode(project());
    return navigate('project');
  }
  if(name==='node'){deviceId=arg;return navigate('device');}
  if(name==='mode'&&modes.includes(arg)){mode=arg;return render();}
  if(name==='layer')return layer(arg);
  if(act==='details')return details();
  if(act==='hardware')return hardware();
  if(act==='rescan'&&deviceAccess()){
    await api('/api/cloud/inventory-refresh',{node:deviceId});
    closeModal();notify('Rescan requested. Reopen Hardware & tools after the next report.');
    return;
  }
  if(act==='asset-tools')return assetTools();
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
  if(id==='create'){
    const assetNode=fields.get('assetNode'),textNode=fields.get('textNode');
    if(![assetNode,textNode].every(id=>node(id)&&connected(node(id))))throw Error('A selected device is unavailable.');
    const result=await api('/api/cloud/create',{brief:fields.get('brief'),constraints:fields.get('constraints'),assetNode,textNode,split:assetNode!==textNode});
    projectId=result.workflowId;mode='ams';
    await refresh(true);navigate('project');return;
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
  dispatch(button.dataset.act).catch(e=>notify(e.message));
});
$('#phone').addEventListener('submit',async event=>{
  if(!['unlock','slice','approve','studio','rename','create','issue','revoke','withdraw','rules','forget','recover','block-reconnect','usb-setup'].includes(event.target.id))return;
  event.preventDefault();
  if(busy)return;
  busy=true;
  const button=event.target.querySelector('button');
  if(button)button.disabled=true;
  try{await submit(event.target);}catch(e){notify(e.message);}
  finally{busy=false;if(button)button.disabled=false;}
});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!busy)closeModal();});
window.refreshPhone=refresh;
window.addEventListener('pageshow',e=>{if(e.persisted){reset();start();}});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&data&&!busy)refresh();});
setInterval(()=>{if(data&&!document.hidden&&!busy)refresh();},4000);
start();


})();
