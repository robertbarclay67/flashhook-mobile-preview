'use strict';
const $ = id => document.getElementById(id);
let csrf = '', selected = null, snapshot = null, reviewing = null, dirty = false, polling = false, populated = false, creating = false;
let lastListKey = '', importSequence = 0;
let directorOpened=false;
function showDirectorSection(section){
  if(location.pathname!=='/director.html')return;
  const root=$('workspace');root.dataset.directorSection=section;
  document.querySelectorAll('#directorSections button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.section===section)));
  if(section==='settings')$('settingsPanel').open=true;
}
if(location.pathname==='/director.html'){
  const nav=document.createElement('nav');nav.id='directorSections';nav.setAttribute('aria-label','Advanced AI Director sections');
  for(const [key,label] of [['projects','Projects'],['resources','Resources'],['settings','Settings']]){
    const b=document.createElement('button');b.type='button';b.className='secondary';b.dataset.section=key;b.textContent=label;b.onclick=()=>showDirectorSection(key);nav.append(b);
  }
  $('workspace').prepend(nav);showDirectorSection('projects');
}

const say = (message, error = false) => { $('notice').textContent = message; $('notice').classList.toggle('error', error); };
async function api(route, data = {}) {
  const response = await fetch(route, { method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
    headers: { 'Content-Type': 'application/json', 'X-FlashHook-CSRF': csrf }, body: JSON.stringify(data) });
  let result;
  try { result=await response.json(); }
  catch(error) {
    if(route==='/api/cloud/maintenance')throw Error('Coordinator response interrupted. Wait for any restart, then refresh status.');
    throw error;
  }
  if (!response.ok) {
    if (response.status === 401) { resetInvitation(); clearSlices(); clearGpuApps(); if(snapshot?.updates && route==='/api/cloud/snapshot'){location.reload();throw Error('Reloading after session ended.');} clearMaintenance(); clearModel(); importSequence++; $('workspace').hidden = true; $('unlock').hidden = false; }
    throw new Error(result.error || 'Coordinator request failed.');
  }
  return result;
}
async function attempt(work) { try { await work(); } catch (error) { say(error.message || 'Coordinator is unavailable.', true); } }
function button(label, action, active = false) {
  const b = document.createElement('button'); b.type = 'button'; b.className = 'workflow' + (active ? ' active' : ''); b.textContent = label; b.addEventListener('click', action); return b;
}
function formatTime(value) { return value ? new Date(value * 1000).toLocaleTimeString() : '—'; }
function selectWorkflow(item) {
  importSequence++;
  creating = false; selected = item.id; reviewing = null; dirty = false;
  $('approval').checked = false; $('payload').value = JSON.stringify(item.requestSettings || {}, null, 2);
  $('schema').textContent = 'Not checked in this view.'; render();
}
function showStage(w) {
  const stages = ['stagePlan', 'stageQueue', 'stageReview', 'stageRun', 'stageResult'];
  const guide = {
    planning: [0, 'Qwen is planning your project.'],
    awaiting_review: [1, 'Review the plan, then queue the asset request.'],
    queued_for_capacity: [1, 'Waiting for capacity on your selected GPU worker.'],
    preparing: [1, 'Validating the request against the installed worker schema.'],
    awaiting_approval: [2, 'Inspect the exact request and approve it to start both tasks.'],
    queued: [3, 'Approved. Both tasks are queued for execution.'],
    running: [3, 'Track generation and writing independently below.'],
    completed: [4, 'Generation and writing finished. Review the model below or in Shapecast.'],
    cancelled: [-1, 'Project cancelled. Inspect any previously dispatched job in Shapecast.'],
    needs_attention: [-1, 'Action required. Check the task diagnostics; uncertain submissions must not be repeated.']
  };
  let [current, hint] = guide[w.state] || [-1, 'Check the workflow and task status below.'];
  if (w.review?.otherSession) hint = 'The active review belongs to another browser session. No approval is available here.';
  else if (w.resumeRequired) hint = 'Pending request restored. Queue it for fresh validation and session review.';
  else if (w.tasks.asset.state === 'awaiting_selection') hint = 'Check 3D asset below for reference selection.';
  else if (w.state === 'awaiting_approval' && dirty) hint = 'Request settings changed. Queue a new review before approving.';
  else if (w.retrySource && w.state === 'awaiting_review') hint = 'Select Queue for validation and review to recheck the saved image. Completed writing stays in this project.';
  else if (w.retrySource && w.state === 'awaiting_approval') hint = 'Review the saved image request. Approval starts one new Shapecast job and keeps the completed writing.';
  for (const [index, id] of stages.entries()) {
    const step = $(id);
    step.classList.toggle('current', index === current);
    step.classList.toggle('done', current >= 0 && index < current);
    step.setAttribute('aria-current', index === current ? 'step' : 'false');
  }
  $('stageHint').textContent = hint;
}
let recoveryView=null;
function updateRecovery(w) {
  const asset=w?.tasks.asset, retry=!!w?.retrySource;
  const key=asset?.state==='failed' && asset.jobId && w.tasks.writing.state==='completed' && !snapshot.demo
    ? w.id+'|'+asset.jobId : '';
  if(key!==(recoveryView?.key||'')){
    recoveryView=key?{key,wid:w.id,job:asset.jobId}:null;
    $('releaseQwen').checked=false;
    $('retryPanel').hidden=!key;
    $('retryControls').hidden=true;
    $('retryImage').width=0;
    $('inspectFailure').disabled=false;
    $('retryStatus').textContent='Check whether the failed job has a reusable selected reference.';
  }
  const local=snapshot.nodes?.find(n=>n.id===asset?.nodeId);
  $('releaseOption').hidden=!(key && local?.capabilities?.includes('qwen') && snapshot.priority?.[asset.nodeId]?.enabled);
  if($('releaseOption').hidden)$('releaseQwen').checked=false;
  const attempts=Array.isArray(w?.assetAttempts)?w.assetAttempts.filter(a=>a?.jobId):[];
  $('retryHistory').textContent=attempts.map(a=>'Previous job '+a.jobId+' · out of VRAM'+
    (a.peakMiB?' · peak '+gib(a.peakMiB):'')).join(' • ');
  $('retryHistory').hidden=!attempts.length;
  $('prepareSettings').hidden=retry;
  $('cancel').textContent=retry?'Cancel image retry':'Cancel before dispatch';
  $('queueHint').textContent=retry?'Reuses the verified reference and completed writing. A new Shapecast job requires fresh approval.':
    'The prompt includes your locked constraints. Review is available after a GPU slot is reserved.';
  $('approvalLabel').textContent=retry?'I approve one new Shapecast job from this saved image. Keep my completed writing.':
    'I approve this exact Shapecast request and the Qwen writing task alongside it.';
  $('start').textContent=retry?'Approve image retry':'Approve and run both tasks';
  $('memoryRecord').textContent=asset?.peakMiB!=null?'GPU memory at start '+gib(asset.startUsedMiB)+' · sampled peak '+gib(asset.peakMiB)+' across this device':'';
}
function gib(value){return (value/1024).toFixed(2)+' GiB';}
$('inspectFailure').addEventListener('click',async()=>{
  const view=recoveryView;
  if(!view)return;
  $('inspectFailure').disabled=true;
  $('retryControls').hidden=true;
  $('retryStatus').textContent='Checking the failed job, selected image and installed API…';
  try{
    const r=await api('/api/cloud/recover-image',{action:'inspect',workflowId:view.wid});
    if(view!==recoveryView || view.job!==r.failedJob)return;
    const bytes=Uint8Array.from(atob(r.image),c=>c.charCodeAt(0));
    const bitmap=await createImageBitmap(new Blob([bytes]));
    try{if(view!==recoveryView)return;drawReference($('retryImage'),bitmap,1200);}
    finally{bitmap.close();}
    view.ticket=r.ticket;
    $('retryStatus').textContent='Confirmed out of VRAM · Selected reference '+r.reference.file+' · Verify the image below.';
    $('retryControls').hidden=false;
    $('queueRetry').disabled=false;
  }catch(e){if(view===recoveryView)$('retryStatus').textContent=e.message;}
  finally{if(view===recoveryView)$('inspectFailure').disabled=false;}
});
$('queueRetry').addEventListener('click',async()=>{
  const view=recoveryView;
  if(!view?.ticket||view.sending)return;
  view.sending=true;
  $('queueRetry').disabled=true;
  $('inspectFailure').disabled=true;
  try{
    await api('/api/cloud/recover-image',{workflowId:view.wid,action:'queue',mode:$('retryMode').value,ticket:view.ticket,releaseQwen:$('releaseQwen').checked===true});
    if(view===recoveryView){$('payload').value='{}';dirty=false;$('approval').checked=false;}
    await refresh();
    say('Image retry queued for review. No generation submitted.');
  }catch(e){
    if(view===recoveryView){view.sending=false;$('inspectFailure').disabled=false;$('retryStatus').textContent=e.message;}
  }
});

let choiceView=null;
function updateChoices(w) {
  const a=w?.tasks.asset, decision=w?.referenceDecision;
  $('lastCheck').textContent=a?.checkedAt?'Last checked '+formatTime(a.checkedAt):'';
  if(decision) $('lastCheck').textContent+=' · Reference '+decision.number+' '+decision.status+
    (decision.status==='unconfirmed'?' · Inspect Shapecast before continuing. Do not resend.':'');
  const key=a?.state==='awaiting_selection' && a.jobId && !decision ? w.id+'|'+a.jobId : '';
  if(key && choiceView?.key===key) return;
  if(!key && !choiceView) return;
  if($('zoomChoice').open) $('zoomChoice').close();
  $('zoomCanvas').width=0;
  $('choices').replaceChildren();
  $('choicePanel').hidden=!key;
  $('approveChoice').hidden=true;
  $('approveChoice').disabled=true;
  choiceView=null;
  if(!key)return;
  const local=!snapshot.demo && snapshot.nodes.some(n=>n.id===a.nodeId && n.transport==='local');
  $('choiceStatus').textContent=local?'View the images, then choose one to build the mesh.':'Select in Shapecast on the GPU computer.';
  $('loadChoices').hidden=!local;
  $('loadChoices').disabled=false;
  choiceView={key,workflowId:w.id,job:a.jobId};
}
function drawReference(canvas,source,limit){
  const scale=Math.min(1,limit/Math.max(source.width,source.height));
  canvas.width=Math.max(1,Math.round(source.width*scale));
  canvas.height=Math.max(1,Math.round(source.height*scale));
  canvas.getContext('2d').drawImage(source,0,0,canvas.width,canvas.height);
}
$('loadChoices').addEventListener('click',async()=>{
  const view=choiceView;
  if(!view || view.loading)return;
  view.loading=true;
  $('loadChoices').disabled=true;
  $('choiceStatus').textContent='Checking references against the current job…';
  try{
    const reply=await api('/api/cloud/references',{workflowId:view.workflowId,action:'list'});
    if(choiceView!==view)return;
    if(reply.jobId!==view.job)throw Error('Job changed. Refresh the project.');
    const cards=[], picks=[];
    for(const [index,encoded] of reply.images.entries()){
      const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
      const bitmap=await createImageBitmap(new Blob([bytes]));
      if(choiceView!==view){bitmap.close();return;}
      const canvas=document.createElement('canvas');
      try{ drawReference(canvas,bitmap,1600); }finally{bitmap.close();}
      const card=document.createElement('div');
      const zoom=button('Enlarge '+(index+1),()=>{
        drawReference($('zoomCanvas'),canvas,1600);
        $('zoomChoice').showModal();
      });
      zoom.className='secondary'; zoom.append(canvas);
      const pick=button('Choose '+(index+1),()=>{
        if(choiceView!==view || view.sent)return;
        view.index=index;
        picks.forEach((p,i)=>p.setAttribute('aria-pressed',String(i===index)));
        $('approveChoice').disabled=false;
        $('approveChoice').textContent='Approve #'+(index+1)+' & continue 3D generation';
        $('choiceStatus').textContent='Reference '+(index+1)+' selected. Approval continues this job on the GPU computer.';
      });
      pick.className='secondary'; pick.setAttribute('aria-pressed','false');
      picks.push(pick); card.append(zoom); card.append(pick); cards.push(card);
    }
    view.ticket=reply.ticket;
    $('choices').replaceChildren(...cards);
    $('choiceStatus').textContent='Tap an image to enlarge. Choose one before approving.';
    $('loadChoices').hidden=true;
    $('approveChoice').hidden=false;
    $('approveChoice').textContent='Approve & continue 3D generation';
  }catch(e){
    if(view===choiceView){
      $('choiceStatus').textContent=e.message;
      view.loading=false; $('loadChoices').disabled=false;
    }
  }
});
$('approveChoice').addEventListener('click',async()=>{
  const v=choiceView;
  if(!v || v.sent || !Number.isInteger(v.index))return;
  v.sent=true;
  $('approveChoice').disabled=true;
  $('choiceStatus').textContent='Sending your choice once…';
  try{
    await api('/api/cloud/references',{workflowId:v.workflowId,action:'select',ticket:v.ticket,index:v.index,approved:true});
    if(v===choiceView)$('choiceStatus').textContent='Accepted. Checking the existing job…';
  }catch(e){
    if(v===choiceView){
      $('choiceStatus').textContent=e.message+' Check existing job record before taking another action.';
      if(e.message.includes('Priority hold') || e.message.includes('expired') || e.message.includes('Images changed')){
        $('choices').replaceChildren(); $('approveChoice').hidden=true;
        $('loadChoices').hidden=false; $('loadChoices').disabled=false;
        choiceView={key:v.key,workflowId:v.workflowId,job:v.job};
      }
    }
  }
  await attempt(refresh);
});

function render() {
  const w = snapshot.workflows.find(item => item.id === selected);
  $('detail').hidden = !w; $('composer').hidden = !!w;
  const listKey = JSON.stringify([selected, snapshot.workflows.map(item => [item.id, item.brief, item.state])]);
  if (listKey !== lastListKey) {
  $('workflowList').replaceChildren();
  for (const item of snapshot.workflows) {
    const b = button(item.brief.slice(0, 80), () => { const latest = snapshot.workflows.find(candidate => candidate.id === item.id); if (latest) selectWorkflow(latest); }, item.id === selected);
    const state = document.createElement('small'); state.textContent = statusText(item.state); b.append(state); $('workflowList').append(b);
  }
  if (!snapshot.workflows.length) $('workflowList').textContent = 'No projects yet.';
  lastListKey = listKey;
  }
  updateModel(w);
  updateChoices(w);
  updateRecovery(w);
  updateSlice(w);
  if (!w) return;
  $('projectTitle').textContent = w.brief.slice(0, 140);
  $('workflowState').textContent = statusText(w.state);
  $('summary').textContent = w.plan?.summary || (w.state === 'planning' ? 'Qwen is preparing a two-task plan.' : 'No completed plan available.');
  $('workflowDiagnostic').hidden = !w.diagnostic; $('workflowDiagnostic').textContent = w.diagnostic || '';
  for (const [key, prefix] of [['asset', 'asset'], ['writing', 'writing']]) {
    const task = w.tasks[key]; $(prefix + 'State').textContent = statusText(task.state);
    $(prefix + 'Destination').textContent = snapshot.nodes.find(n => n.id === task.nodeId)?.label || task.nodeId;
    $(prefix + 'Timing').textContent = 'Started ' + formatTime(task.started) + (task.finished ? ' · finished ' + formatTime(task.finished) : '');
  }
  if (w.split) {
    const a=w.tasks.asset, t=w.tasks.writing;
    $('summary').textContent += ' · Split plan and writing on ' + (snapshot.nodes.find(n=>n.id===w.planner)?.label || w.planner);
    if (a.finished && t.finished && a.started && t.started) {
      const overlap=Math.max(0,Math.min(a.finished,t.finished)-Math.max(a.started,t.started));
      $('summary').textContent += ' · Coordinator task overlap ' + overlap.toFixed(1) + ' s (includes polling delay)';
    }
  }
  $('assetDiagnostic').textContent = [w.tasks.asset.releaseStatus,w.tasks.asset.diagnostic || (w.tasks.asset.state === 'completed' ? 'Worker reported completion.' : '')].filter(Boolean).join(' · ');
  const reservation = snapshot.reservations?.find(item => item.workflowId === w.id);
  $('assetQueue').textContent = w.resumeRequired ? 'Queued settings restored. Review again in this session to resume.' :
    w.tasks.asset.queuePosition ? 'Queue position ' + w.tasks.asset.queuePosition + ' on the selected GPU worker.' :
    reservation ? 'GPU slot reserved for this project · ' + statusText(reservation.phase) : '';
  $('assetJob').textContent = w.tasks.asset.jobId ? 'Job ' + w.tasks.asset.jobId : '';
  $('writingTask').textContent = w.plan?.writingTask || '';
  $('writingOutput').textContent = w.tasks.writing.output || w.tasks.writing.diagnostic || 'Writing starts after approval; it does not wait for the GPU job to finish.';
  $('reconcile').disabled = !w.dispatchId;
  const waiting = ['queued_for_capacity', 'preparing'].includes(w.state);
  $('preparePanel').hidden = !['awaiting_review', 'awaiting_approval', 'preparing', 'queued_for_capacity', 'queued'].includes(w.state);
  $('prepare').disabled = waiting || w.state === 'queued';
  $('payload').disabled = waiting || w.state === 'queued';
  const review = w.review && !w.review.otherSession ? w.review : null;
  $('reviewPanel').hidden = !review;
  if (review) {
    if (reviewing !== review.id) { reviewing = review.id; dirty = false; $('approval').checked = false; }
    $('reviewPayload').textContent = JSON.stringify(review.payload, null, 2);
    $('reviewDestination').textContent = 'Worker ' + (snapshot.nodes.find(n=>n.id===w.tasks.asset.nodeId)?.label || w.tasks.asset.nodeId) + (w.retrySource?' · POST /v1/jobs/from-image · schema ':' · POST /v1/jobs · schema ') + review.schemaHash.slice(0, 12) + ' · expires ' + formatTime(review.expires);
  }
  $('start').disabled = !review || dirty || !$('approval').checked || review.expires <= Date.now() / 1000;
  showStage(w);
  $('joined').hidden = !w.result; $('exportResult').disabled = !resultText(w, snapshot.nodes, snapshot.demo);
  $('joinedText').textContent = w.result ? 'Both tasks completed for project ' + w.id + '. Asset job: ' + w.result.asset.jobId : '';
}
// This panel stays mounted while the device tiles redraw. A scan belongs to
// one device, workflow and session. Never post a previous selection on refresh.
let gpuView = null;
function resetGpuScan(message='') {
  const v = gpuView;
  if (!v) return;
  clearTimeout(v.timer);
  v.scan = null;
  v.picks = [];
  $('gpuSaved').checked = false;
  $('gpuPin').value = '';
  $('gpuApprove').disabled = true;
  $('gpuReview').hidden = $('gpuResults').hidden = true;
  $('gpuSelected').textContent = $('gpuTime').textContent = $('gpuPrompt').textContent = $('gpuConfirm').textContent = '';
  $('gpuChoices').replaceChildren();
  $('gpuOthers').replaceChildren();
  $('gpuResult').textContent = message;
}
function dismissGpuApps() {
  if (!gpuView) return;
  resetGpuScan();
  gpuView = null;
  $('gpuPanel').hidden = true;
  $('gpuEvents').replaceChildren();
  for (const id of ['gpuTitle','gpuMemory','gpuTarget']) $(id).textContent = '';
}
function clearGpuApps() {
  dismissGpuApps();
  if (snapshot) delete snapshot.deviceApps;
  $('deviceGrid').replaceChildren();
}
function gpuContext(s) {
  const d = s?.deviceApps;
  if (!d?.enabled || s.demo || $('workspace').hidden) return;
  const host = s.nodes.find(n=>n.id===d.node && n.transport==='local');
  if (!host) return;
  const project = s.workflows.find(w=>w.id===d.workflowId && w.tasks.asset.nodeId===host.id);
  const reason = d.reason || (!project ? 'Closing apps requires a Shapecast priority request on this device.' : '');
  const key = JSON.stringify([host.id,host.label,d.workflowId,!!reason]);
  return {host,project,d,reason,key};
}
function updateGpuApps(s) {
  const v = gpuView;
  if (!v) return;
  const c = gpuContext(s);
  if (!c || v.node!==c.host.id) return dismissGpuApps();
  const {host,project,d,reason,key} = c;
  if (v.key!==key && !v.sending) {
    resetGpuScan('The request changed. Refresh apps to check this device again.');
    v.key = key;
  }
  $('gpuTitle').textContent = 'VRAM by app · '+host.label;
  const m = s.devices?.[host.id]?.vram;
  const fresh = m?.totalMiB && Number.isFinite(m.freeMiB) && Math.abs(Date.now()/1000-m.at)<20;
  const hold = fresh && d.gapMiB>0;
  $('gpuMemory').classList.toggle('short',!!hold);
  $('gpuMemory').textContent = fresh
    ? gib(m.freeMiB)+' free of '+gib(m.totalMiB)+(hold?' · Need '+d.gapMiB+' MiB more':'')
    : 'Current VRAM reading unavailable';
  $('gpuTarget').textContent = [project && 'Shapecast · '+project.brief.slice(0,76)+' · '+project.id.slice(0,8),reason].filter(Boolean).join(' · ');
  const changes = JSON.stringify(d.items);
  if (v.events!==changes) {
    v.events=changes;
    $('gpuEvents').replaceChildren();
    for (const item of d.items || []) {
      const line = document.createElement('p');
      line.textContent = item.name+' · PID '+item.pid+' · '+statusText(item.status);
      const note = document.createElement('small');
      note.textContent = item.message || '';
      line.append(note);
      $('gpuEvents').append(line);
    }
  }
}
function renderGpuRows(v, data, context) {
  const reason = context.reason || data.reason;
  const writable = !reason && data.workflowId && data.ticket && context.project;
  const apps = data.apps.slice().sort((a,b)=>b.usedMiB-a.usedMiB);
  for (const app of apps) {
    const eligible = writable && app.eligible===true && app.id;
    const row = document.createElement(eligible?'label':'div');
    row.className = 'check gpuRow';
    if (eligible) {
      const input = document.createElement('input');
      input.type='checkbox'; input.autocomplete='off'; input.checked=false;
      input.addEventListener('change',()=>updateGpuSelection(true));
      v.picks.push({app,input});
      row.append(input);
    }
    const name = document.createElement('span'), meta = document.createElement('small');
    name.className='gpuName';
    name.textContent=app.name;
    meta.textContent='PID '+app.pid+(app.reason?' · '+app.reason:'');
    name.append(meta);
    const usage = document.createElement('span');
    usage.className='gpuEstimate';
    usage.textContent=Number.isFinite(app.usedMiB)?app.usedMiB.toLocaleString()+' MiB':'Unknown';
    row.append(name,usage);
    $(eligible?'gpuChoices':'gpuOthers').append(row);
  }
  const others = apps.length-v.picks.length;
  $('gpuProtected').hidden=!others;
  $('gpuProtected').open=!v.picks.length;
  $('gpuProtectedTitle').textContent='View only · '+others;
  $('gpuPrompt').textContent=!apps.length?'No apps reported dedicated GPU memory.':
    v.picks.length?'Choose up to four apps to close for Shapecast.':
    data.reason || (!reason?'No apps are eligible for remote closure.':'');
  $('gpuTime').textContent='Measured '+formatTime(data.measuredAt)+' · expires '+formatTime(v.deadline/1000);
  $('gpuResults').hidden=false;
}
async function scanGpuApps(note='') {
  const v = gpuView, c = gpuContext(snapshot);
  if (!v || !c || v.node!==c.host.id || v.sending || v.loading) return;
  v.key=c.key;
  resetGpuScan(note+'Checking GPU apps…');
  $('gpuScan').disabled=v.loading=true;
  const start=Date.now();
  try {
    const data=await api('/api/cloud/gpu-apps',{action:'scan',node:v.node});
    if (v!==gpuView) return;
    const current=gpuContext(snapshot);
    if (!current || c.key!==current.key || data.workflowId!==current.d.workflowId)
      throw Error('Shapecast request changed. Refresh apps to review again.');
    if (!Array.isArray(data.apps) || !Number.isFinite(data.measuredAt))
      throw Error('Windows app readings unavailable.');
    v.deadline=Math.min(start,data.measuredAt*1000)+90000;
    if (Date.now()>=v.deadline) throw Error('Scan expired. Refresh apps to check again.');
    v.scan=data;
    renderGpuRows(v,data,current);
    $('gpuResult').textContent=note;
    v.timer=setTimeout(()=>{
      if (v===gpuView && v.scan===data) resetGpuScan('Scan expired. Refresh apps for new readings.');
    },v.deadline-Date.now());
  } catch (err) {
    if (v===gpuView) resetGpuScan(note+err.message);
  } finally {
    if (v===gpuView) $('gpuScan').disabled=v.loading=false;
  }
}
function openGpuApps() {
  const c=gpuContext(snapshot);
  if (!c) return;
  if (!gpuView) {
    gpuView={node:c.host.id,key:c.key};
    $('gpuPanel').hidden=false;
    updateGpuApps(snapshot);
    scanGpuApps();
  }
  $('gpuTitle').focus();
  $('gpuPanel').scrollIntoView({block:'start'});
}
function updateGpuSelection(changed=false) {
  const v=gpuView;
  if (!v?.scan || v.sending) return;
  if (Date.now()>=v.deadline || v.key!==gpuContext(snapshot)?.key)
    return resetGpuScan('Refresh apps for a new review.');
  if (changed) {
    $('gpuPin').value='';
    $('gpuSaved').checked=false;
  }
  const picks=v.picks.filter(p=>p.input.checked);
  for (const p of v.picks) p.input.disabled=!p.input.checked && picks.length>=4;
  $('gpuReview').hidden=!picks.length;
  const {host,project}=gpuContext(snapshot);
  $('gpuConfirm').textContent=picks.length ? host.label+' · '+project.brief.slice(0,55)+' · '+project.id.slice(0,8) : '';
  $('gpuSelected').textContent=picks.map(({app})=>app.name+' · PID '+app.pid).join(' / ');
  const valid=picks.length>0 && picks.length<=4 && $('gpuSaved').checked && /^[0-9]{4}$/.test($('gpuPin').value);
  $('gpuApprove').disabled=!valid;
  return valid ? picks.map(p=>p.app.id) : null;
}
document.addEventListener?.('visibilitychange',()=>{
  if (document.hidden && gpuView) {
    $('gpuPin').value='';
    $('gpuApprove').disabled=true;
  }
});
$('gpuSaved').addEventListener('change',()=>updateGpuSelection());
$('gpuPin').addEventListener('input',()=>updateGpuSelection());
$('gpuScan').addEventListener('click',()=>scanGpuApps());
$('gpuDismiss').addEventListener('click',dismissGpuApps);
$('activityPanel').addEventListener('toggle',()=>{if (!$('activityPanel').open) dismissGpuApps();});
$('gpuApprove').addEventListener('click',async()=>{
  const v=gpuView, selected=updateGpuSelection();
  if (!selected) return;
  const {workflowId,ticket}=v.scan;
  const request={action:'close',node:v.node,workflowId,ticket,selected,saved:true,pin:$('gpuPin').value};
  $('gpuScan').disabled=v.sending=true;
  resetGpuScan('Requesting a normal close…');
  try {
    const result=await api('/api/cloud/gpu-apps',request);
    if (v!==gpuView) return;
    v.sending=false;
    await scanGpuApps((result.message||'Request received.')+' ');
  } catch(err) {
    if (v===gpuView) $('gpuResult').textContent=err.message+' Check app status before trying again.';
  } finally {
    if (v===gpuView) $('gpuScan').disabled=v.sending=false;
  }
});

let prioritySaving=false;
function showPriority(s){
  const host=s.nodes.find(n=>s.priority?.[n.id]);
  $('priorityPanel').hidden=!host;
  if(!host)return;
  $('priorityTitle').textContent='Shapecast priority · '+host.label;
  if(!prioritySaving)$('priorityEnabled').checked=s.priority[host.id].enabled;
}
$('priorityEnabled').addEventListener('change',async()=>{
  const host=snapshot?.nodes.find(n=>snapshot.priority?.[n.id]);
  if(!host||prioritySaving)return;
  const input=$('priorityEnabled');
  prioritySaving=true;input.disabled=true;
  try{
    const r=await api('/api/cloud/priority',{node:host.id,enabled:input.checked});
    snapshot.priority[host.id].enabled=r.enabled;
    $('priorityResult').textContent=r.enabled?'Saved · Priority activates when a Shapecast request queues.':'Saved · Normal GPU reservation checks still apply.';
    await refresh();
  }catch(e){$('priorityResult').textContent=e.message;}
  finally{prioritySaving=false;input.disabled=false;showPriority(snapshot);}
});
function statusText(value) {
  return typeof value==='string' && value.trim() ? value.replace(/_/g,' ') : 'Status unavailable';
}
function renderActivity(s) {
  const root = $('deviceGrid'), log = $('taskLog');
  if (!root || !log) return;
  const add = (parent, tag, text, cls='') => {
    const el = document.createElement(tag);
    el.className = cls; el.textContent = text; parent.append(el); return el;
  };
  const stamp = t => t ? new Date(t*1000).toLocaleString() : '—';
  const node = id => s.nodes.find(n => n.id === id);
  const notice = $('selectionNotice');
  const waiting = s.workflows.filter(w=>w.tasks.asset.state==='awaiting_selection' && !w.referenceDecision);
  if (notice) {
    notice.hidden=!waiting.length;
    notice.textContent=waiting.map(w=>{
      const a=w.tasks.asset;
      return 'Reference selection needed · '+w.brief.slice(0,52)+ ' · '+(node(a.nodeId)?.label || a.nodeId)+' for job '+(a.jobId || 'ID unavailable')+'. Open this project → 3D asset → View references.';
    }).join(' • ');
  }
  const rows = [];
  for (const w of s.workflows) {
    const plan = w.planningTiming || {};
    const slot = s.reservations?.find(r=>r.workflowId===w.id);
    function record(name, op, id, task, state, reserved=false) {
      const d = s.devices?.[id];
      const confirmed = task.returnedBy || task.acceptedBy;
      const terminal = ['completed','cancelled','failed','interrupted','rejected','needs_attention'].includes(state);
      const proof = task.returnedBy ? 'Result received' : task.acceptedBy || task.jobId ? 'Job ID received' :
        !terminal && d?.picked===op && task.started ? 'Worker picked up' : 'Assigned';
      const label = node(confirmed || id)?.label || id || 'Unknown device';
      rows.push({id, title:name+' · '+label, task, brief:w.brief.slice(0,70),
        detail:statusText(state)+' · '+proof+(reserved?' · GPU reserved':''),
        live:typeof state==='string' && !!state.trim() && !terminal && !task.finished, time:task.finished || task.started || w.created});
    }
    if (w.plan || plan.started || w.state==='planning')
      record('Qwen planning','plan',w.planner,plan,w.plan?'completed':plan.failed?'failed':w.state);
    const a=w.tasks.asset, t=w.tasks.writing;
    if(Array.isArray(w.assetAttempts))for(const old of w.assetAttempts){
      if(old && typeof old==='object')record('Shapecast · previous attempt','asset',old.nodeId,old,old.state);
    }
    if (a.started || a.jobId || slot || a.state==='queued' || a.state==='waiting_for_worker')
      record('Shapecast','asset',a.nodeId,a,a.state,!!slot);
    if (t.started || t.queuedAt) record('Qwen writing','write',t.nodeId,t,t.state);
  }
  const refocus=document.activeElement?.classList?.contains('gpuOpen');
  root.replaceChildren();
  for (const n of s.nodes) {
    const d=s.devices?.[n.id], stale=d?.age>=15;
    const card=add(root,'div','','deviceTile');
    add(card,'strong',n.label);
    const p=s.priority?.[n.id];
    if(p?.enabled){
      add(card,'div',p.draining?'Letting current work finish':p.active?'Shapecast priority active':'Shapecast priority · standby','liveTask');
      if(p.waiting)add(card,'small',p.waiting+' local Qwen task(s) waiting · automatic resume');
    }
    if(n.transport==='outbound' && (!d || d.age==null || stale)){
      add(card,'div',d?.age==null?'No heartbeat since startup':'Worker stopped reporting','liveTask');
      add(card,'small','Check power and Tailscale. Open My AI Cloud Agent on the laptop and choose Resume sharing if paused. Keep the existing pairing.');
    }
    if(d?.revision)add(card,'small','Revision '+d.revision.slice(0,10),'muted');
    if(s.slicing?.enabled && !s.demo && n.transport==='outbound'){
      const worker=s.slicing.workers?.find(item=>item.id===n.id);
      if(worker)add(card,'small','Bambu Studio · '+(worker.ready?'Ready for slicing':worker.message||'Unavailable'),'muted');
      for(const w of s.workflows){
        const part=s.slicing.jobs?.[w.id];
        if(part?.node===n.id && part.jobId===w.tasks.asset.jobId && ['queued','slicing','review'].includes(part.stage))
          add(card,'div','Bambu Studio · '+(part.stage==='review'?'Review ready':part.stage)+' · '+w.brief.slice(0,48),'liveTask');
      }
    }
    add(card,'small',stale?'Last report '+d.age+' s ago · stale':(d?.status || 'No telemetry')+(d?.age!=null?' · '+d.age+' s ago':''),'muted');
    for (const [key,title] of [['cpu','CPU'],['gpu','GPU'],['memory','RAM']]) {
      const value=stale?null:d?.load?.[key], line=add(card,'div','','usageRow');
      add(line,'span',title);
      if (Number.isInteger(value)) {
        const bar=add(line,'progress',''); bar.max=100; bar.value=value;
        bar.setAttribute('aria-label',n.label+' '+title); add(line,'span',value+'%');
      } else add(line,'small','Unavailable','muted');
    }
    if(n.transport==='outbound' && !stale && d?.age!=null && !d?.vram)
      add(card,'small','VRAM unavailable · requires a supported NVIDIA GPU and current worker','muted');
    if(d?.vram){
      const m=d.vram;
      if(m.totalMiB && Date.now()/1000-m.at<20){
        add(card,'div','VRAM · '+gib(m.freeMiB)+' free of '+gib(m.totalMiB));
        add(card,'small',gib(m.usedMiB)+' used · '+m.source+(m.ollamaMiB?' · Ollama '+gib(m.ollamaMiB):''),'muted');
      }else add(card,'small',n.transport==='outbound'?'VRAM reading expired':'VRAM reading unavailable · GPU scheduling paused','muted');
    }
    if (s.deviceApps?.enabled && s.deviceApps.node===n.id && !s.demo && n.transport==='local') {
      const open=add(card,'button','VRAM by app','secondary gpuOpen');
      open.type='button';
      open.setAttribute('aria-controls','gpuPanel');
      open.addEventListener('click',openGpuApps);
      if (refocus) open.focus({preventScroll:true});
      const recent=s.deviceApps.items?.[0];
      if (recent) add(card,'small',recent.name+' · '+statusText(recent.status)+' · View app activity','muted');
    }
    for (const hold of new Set(Object.values(s.sharing?.[n.id]?.holds||{})))add(card,'p',hold,'warning');
    const active=rows.filter(r=>r.id===n.id && r.live);
    const busySlicing=s.slicing?.enabled && Object.values(s.slicing.jobs||{}).some(j=>j.node===n.id && j.stage==='slicing');
    if (!active.length && !busySlicing) add(card,'small','No active project tasks','muted');
    for (const r of active) {
      add(card,'div',r.title.split(' · ')[0]+' · '+r.detail,'liveTask');
      add(card,'small',r.brief+' · Start '+stamp(r.task.started));
    }
  }
  $('activityStamp').textContent='Updated '+new Date().toLocaleTimeString();
  const history=rows.sort((a,b)=>b.time-a.time);
  const key=JSON.stringify(history.map(r=>[r.title,r.brief,r.detail,r.task.started,r.task.finished]));
  if (key===log.historyKey) return;
  log.historyKey=key; log.replaceChildren();
  for (const r of history) {
    const entry=add(log,'div','','logEntry');
    add(entry,'strong',r.title); add(entry,'div',r.brief,'muted');
    add(entry,'div',r.detail);
    add(entry,'small','Start '+stamp(r.task.started)+' · Finish '+stamp(r.task.finished));
  }
  if (!history.length) add(log,'p','No task history yet.');
}

function renderAgents(s) {
  const list=$('agentList'), info=s.slicing;
  if(!list)return;
  const expanded=new Set(Array.from(list.querySelectorAll?.('details[open]')||[],el=>el.dataset.node));
  list.replaceChildren();
  list.hidden=true;
  if(!info?.enabled || s.demo || location.protocol!=='https:')return;
  function addInventory(tile,id){
    const d=s.devices?.[id]?.inventory;
    if(!d?.tools)return;
    const details=document.createElement('details'), summary=document.createElement('summary');
    details.dataset.node=id;
    details.open=expanded.has(id);
    summary.textContent='Hardware & tools';
    details.append(summary);
    function line(text){
      const p=document.createElement('p'); p.textContent=text; details.append(p);
    }
    const cpu=[d.platform==='windows'?'Windows':d.platform==='linux'?'Linux':'Other', d.arch];
    if(d.cpuThreads)cpu.push(d.cpuThreads+' threads');
    if(d.ramMiB)cpu.push((d.ramMiB/1024).toFixed(1)+' GiB RAM');
    line(cpu.join(' · '));
    if(d.gpu && d.gpu!=='unknown'){
      const gpu=[d.gpu.toUpperCase()+' GPU'];
      if(d.vramMiB)gpu.push(d.vramMiB+' MiB VRAM');
      if(d.freeVramMiB!=null)gpu.push(d.freeVramMiB+' MiB free at scan');
      line(gpu.join(' · '));
    }
    const labels={qwen:'Qwen 3 · 4B',shapecast:'Shapecast',bambu:'Bambu Studio',
                  ollama:'Ollama',orca:'OrcaSlicer',resolve:'DaVinci Resolve'};
    let count=0;
    for(const [key,label] of Object.entries(labels)){
      const t=d.tools[key];
      if(!t?.detected)continue;
      const status=t.available?'Available':t.shared?'Shared · unavailable':
        t.compatible?'Compatible · not shared':'Detected only';
      line(label+' · '+status);
      count++;
    }
    if(!count)line('No supported tools detected');
    line('Inventory refreshes about once a minute. Sharing and job approval are separate.');
    tile.append(details);
  }
  function card(label,online,role,lines,id){
    const tile=document.createElement('div'), head=document.createElement('div');
    tile.className='node'; head.className='agentHeading';
    const name=document.createElement('strong'), badge=document.createElement('span');
    name.textContent=label;
    badge.className='badge '+(online?'agentOnline':'agentOffline');
    badge.textContent=online?'Online':'Offline';
    head.append(name,badge); tile.append(head);
    for(const line of [role,...lines]){
      const p=document.createElement('p'); p.textContent=line;
      if(line!==role)p.className='muted';
      tile.append(p);
    }
    if(online)addInventory(tile,id);
    list.append(tile);list.hidden=false;
  }
  const host=s.nodes.find(n=>n.transport==='local'), coordinator=info.coordinatorAgent;
  if(host && coordinator){
    const startup=coordinator.startup==='registered'?'Startup task registered':
      coordinator.startup==='disabled'?'Startup disabled':'Startup unverified';
    card(host.label,true,'Coordinator · v'+coordinator.version,
      [coordinator.managed?'Managed · '+startup:startup],host.id);
  }
  for(const worker of info.workers||[]){
    const node=s.nodes.find(n=>n.id===worker.id && n.transport==='outbound');
    if(!node)continue;
    const agent=worker.agent, age=s.devices?.[node.id]?.age;
    const online=agent ? agent.online===true && !(age>=15) : age!=null && age<15;
    const lines=[];
    if(agent?.platform==='linux'){
      const reasons={arm64:'ARM64 · telemetry only',hardware:'Unsupported hardware',
        owner:'Qwen sharing off',memory:'Low available memory',model:'Check the approved local model',
        backend:'GPU acceleration unverified',ready:'Qwen sharing enabled'};
      lines.push((online?'':'Last reported · ')+(agent.startup?'User service registered':'Manual start'));
      lines.push(online?reasons[agent.reason]||'Telemetry only':'Check the Linux service or resume sharing.');
      card(node.label,online,'Linux agent · v'+agent.version,lines,node.id);
      continue;
    }
    if(agent){
      lines.push((online?'':'Last reported · ')+
        (agent.startup?'Starts at sign-in':'Manual start')+' · '+
        (agent.resume?'Auto-resume on':'Auto-resume off'));
      if(online)lines.push(agent.tray?'Tray icon available':'Tray icon unavailable');
    }else lines.push('Startup settings unavailable. Check the laptop agent version.');
    if(online)lines.push(worker.ready?'Bambu Studio ready':worker.message||'Slicing unavailable');
    else lines.push('Check the laptop and its private connection. Resume sharing if paused.');
    card(node.label,online,agent?'My AI Cloud Agent · v'+agent.version:'Paired laptop',lines,node.id);
  }
}

async function refresh() {
  if (polling || $('workspace').hidden) return;
  polling = true;
  let received=false;
  try {
    // A registered browser can remain a workspace device while using
    // the advanced director. The identity hint never authenticates requests.
    let interfaceKey='';
    try { if(!document.hidden)interfaceKey=localStorage.getItem('my-ai-cloud.interface-key.v1')||''; } catch(e) {}
    const body=/^[a-f0-9]{64}$/.test(interfaceKey)?{interfaceKey}:{};
    const current=snapshot?.interfaces?.devices?.find(n=>n.id===snapshot.interfaces.current);
    if(body.interfaceKey&&current?.hardwareShared===true){
      const n=globalThis.navigator||{},screen=globalThis.screen||{};
      body.interfaceReport={threads:n.hardwareConcurrency,memoryGiB:n.deviceMemory,screenW:screen.width,screenH:screen.height,touchPoints:n.maxTouchPoints,
        features:{wasm:typeof WebAssembly==='object',webgpu:!!n.gpu,fileAccess:typeof File==='function'&&typeof Blob==='function',shareSheet:typeof n.share==='function'}};
    }
    const next = await api('/api/cloud/snapshot',body);
    if ($('workspace').hidden) return;
    snapshot=next; received=true; sliceNotices(snapshot); globalThis.PrintBatch?.notify(snapshot); showPriority(snapshot); updateGpuApps(snapshot); renderActivity(snapshot); showUpdates(snapshot.updates); $('demo').hidden = !snapshot.demo;
    renderAgents(snapshot); renderSharing(snapshot);
    renderInvitations(snapshot);
    const directoryKey = JSON.stringify(snapshot.nodes);
    if (populated !== directoryKey) {
      const host=snapshot.nodes.find(n=>n.transport==='local');
      $("hostName").textContent=host ? 'Coordinator · '+host.label : 'Coordinator';
      for (const [id, capability] of [['assetNode', 'shapecast'], ['textNode', 'qwen']]) {
        const previous = $(id).value;
        $(id).replaceChildren();
        for (const n of snapshot.nodes.filter(node => node.capabilities.includes(capability))) { const option = document.createElement('option'); option.value = n.id; option.textContent = n.label; $(id).append(option); }
        if (populated) $(id).value = previous;
      }
      if (location.protocol === 'https:') {
        const picker=$('nameDevice'), previous=picker.value;
        picker.replaceChildren();
        for (const n of snapshot.nodes) addOption(picker,n.id,n.original && n.label!==n.original ? n.label+' ('+n.original+')' : n.label);
        if (snapshot.nodes.some(n=>n.id===previous)) picker.value=previous;
        else loadName();
        $('nodeList').replaceChildren();
      }
      populated = directoryKey;
    }
    // An explicit advanced link may select a saved project/section. No
    // action is dispatched by opening it; the owner still reviews and approves.
    if(location.pathname==='/director.html'&&!directorOpened){
      directorOpened=true;
      const route=new URLSearchParams(location.hash.slice(1));
      const requested=snapshot.workflows.find(w=>w.id===route.get('project'));
      if(requested){
        selected=requested.id;creating=false;reviewing=null;dirty=false;
        $('payload').value=JSON.stringify(requested.requestSettings||{},null,2);
      }
      const area=route.get('section');
      if(requested&&['print','tasks'].includes(area))requestAnimationFrame(()=>{
        showDirectorSection('projects');
        const target=$(area==='print'?'batchPanel':'assetState');
        if(target&&!target.closest('[hidden]'))target.scrollIntoView({block:'start'});
      });
    }
    if (!creating && !selected && snapshot.workflows.length) { selected = snapshot.workflows[0].id; $('payload').value = JSON.stringify(snapshot.workflows[0].requestSettings || {}, null, 2); }
    if (snapshot.schedulerError) say(snapshot.schedulerError, true);
    render();
  } catch (error) {
    clearInvitation(); clearSlices(); clearGpuApps();
    if(!received)showUpdates(null,true);
    if ($('activityStamp')) $('activityStamp').textContent=received ? 'Connected · display error' : 'Disconnected · readings paused';
    throw error;
  } finally { polling = false; }
}
// Model attachment is independent of generation and writing; no provider call.
let modelKey = null, modelSequence = 0, modelViewer = null, modelReady = false;
function clearModel() {
  updateChoices(null);
  updateRecovery(null);
  hideCode();
  modelSequence++; modelKey = null; modelReady = false;
  modelViewer?.dispose(); modelViewer = null;
  $('modelViewport').hidden = true; $('modelAttach').hidden = true;
  $('modelFile').value = ''; $('modelPanel').hidden = true;
  $('viewModel').disabled = true; $('downloadModel').disabled = true;
  clearPrint();
}
async function modelRequest(action, id, file = null) {
  const response = await fetch('/api/preview/' + action + '/' + id, {
    method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
    headers: {'Content-Type': file ? 'model/gltf-binary' : 'application/json', 'X-FlashHook-CSRF': csrf},
    body: file || '{}'
  });
  if (!response.ok) {
    if (response.status === 401) { resetInvitation(); clearSlices(); clearGpuApps(); clearMaintenance(); clearModel(); $('workspace').hidden = true; $('unlock').hidden = false; }
    const result = await response.json(); throw new Error(result.error || 'Model request failed.');
  }
  return action === 'view' ? response.arrayBuffer() : response.json();
}
function modelInfo(info) {
  modelReady = info.attached;
  $('modelBadge').textContent = info.attached ? 'Saved GLB' : 'No saved model yet';
  $('modelStatus').textContent = info.attached ? 'Saved on this coordinator · ' + (info.bytes / 1048576).toFixed(1) + ' MiB. Open the preview on this device.' : 'There is no saved GLB yet. If you selected laptop slicing, check the handoff above before attaching a file.';
  $('modelAttach').hidden = info.attached;
  $('viewModel').disabled = !info.attached; $('downloadModel').disabled = !info.attached;
  syncPrint();
  if(modelReady&&$('printMode').value==='no-ams')attempt(refreshAssembly);
}
function updateModel(w) {
  const key = !snapshot?.demo && w?.tasks.asset.state === 'completed' && w.tasks.asset.jobId ? w.id : null;
  if (key === modelKey) return;
  clearModel();
  if (!key) return;
  modelKey = key; $('modelPanel').hidden = false;
  $('printPanel').hidden=false; syncPrint(); loadPrint();
  $('modelBadge').textContent = 'Checking'; $('modelStatus').textContent = 'Checking for an attached model…';
  const sequence = modelSequence;
  modelRequest('info',key).then(info=>{if(sequence===modelSequence)modelInfo(info);}).catch(e=>{
    if(sequence===modelSequence){$('modelStatus').textContent=e.message+' Refresh model status to retry.';$('modelAttach').hidden=true;}
  });
}
$('refreshModel').addEventListener('click',()=>{if(snapshot && !$('workspace').hidden){clearModel();updateModel(snapshot.workflows.find(w=>w.id===selected));}});
$('attachModel').addEventListener('click',()=>attempt(async()=>{
  const id=modelKey, sequence=modelSequence, file=$('modelFile').files?.[0];
  if(!id||modelReady||!file||!/\.glb$/i.test(file.name)||file.size>32*1024*1024)throw new Error('Choose an exported GLB file no larger than 32 MiB.');
  $('attachModel').disabled=true; $('modelStatus').textContent='Saving model privately on this coordinator…';
  try{
    const info=await modelRequest('attach',id,file);
    if(sequence===modelSequence){$('modelFile').value='';modelInfo(info);}
  }catch(e){if(sequence===modelSequence){$('modelStatus').textContent=e.message;try{const info=await modelRequest('info',id);if(sequence===modelSequence)modelInfo(info);}catch{} }throw e;}
  finally{$('attachModel').disabled=false;}
}));
$('viewModel').addEventListener('click',()=>attempt(async()=>{
  const id=modelKey,sequence=++modelSequence;if(!id||!modelReady)return;
  modelViewer?.dispose();modelViewer=null;
  $('viewModel').disabled=true;$('modelStatus').textContent='Loading the saved model…';
  try{
    const raw=await modelRequest('view',id);if(sequence!==modelSequence)return;
    $('modelViewport').hidden=false;
    const canvas=$('modelCanvas').cloneNode(false);$('modelCanvas').replaceWith(canvas);
    const viewer=await window.ModelPreview.open(canvas,raw);
    if(sequence!==modelSequence){viewer.dispose();return;}
    modelViewer=viewer;$('modelStatus').textContent='Saved model displayed. Check its geometry before printing.';
  }catch(e){if(sequence===modelSequence){$('modelViewport').hidden=true;$('modelStatus').textContent=e.message;}throw e;}
  finally{if(sequence===modelSequence)$('viewModel').disabled=false;}
}));
$('downloadModel').addEventListener('click',()=>attempt(async()=>{
  const id=modelKey,sequence=modelSequence;if(!id||!modelReady)return;
  const raw=await modelRequest('view',id);if(sequence!==modelSequence)return;
  const url=URL.createObjectURL(new Blob([raw],{type:'model/gltf-binary'}));
  const link=document.createElement('a');link.href=url;link.download='flashhook-'+id+'.glb';
  try{link.click();}finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
}));
$('zoomIn').addEventListener('click',()=>modelViewer?.zoomIn());
$('zoomOut').addEventListener('click',()=>modelViewer?.zoomOut());
$('resetModel').addEventListener('click',()=>modelViewer?.reset());
// Print candidates are local, explicit downloads. Native projects are separate
// owner attachments; the original GLB and generation job are never modified.
let printRevision=0, printFiles=[], printBusy=false, printKnown=false;
let printPreviewVersion=0, candidateRaw=null, candidateScenes=[], printViewer=null, nativeImages=[];
function clearPrintPreviews(){
  printPreviewVersion++;candidateRaw=null;candidateScenes=[];nativeImages=[];
  printViewer?.dispose();printViewer=null;
  $('printPreviewBox').hidden=true;$('nativePreviewBox').hidden=true;
  $('printScene').replaceChildren();$('nativePlate').replaceChildren();$('printPalette').replaceChildren();
  $('printSceneInfo').textContent='';$('nativePreviewStatus').textContent='';
  // Canvas resize clears any previously decoded owner project image.
  $('nativeCanvas').width=1;$('nativeCanvas').height=1;
}
function selectedPrint(){
  const data={mode:$('printMode').value,printer:$('printPrinter').value,sizeMm:Number($('printSize').value),colors:Number($('printColors').value)};
  if($('cutEnabled').checked&&['ams','no-ams'].includes(data.mode)){
    data.manufacturing={height:Number($('cutHeight').value),bottom:$('cutBottom').value,top:$('cutTop').value};
  }
  return data;
}
function restoreCut(recipe){
  $('cutEnabled').checked=!!recipe;
  $('cutHeight').value=recipe?.height??75;
  $('cutBottom').value=recipe?.bottom??'#f1eadb';
  $('cutTop').value=recipe?.top??'#b87333';
}
function addOption(select,value,label){
  const o=document.createElement('option');o.value=String(value);o.textContent=label;select.append(o);
}

const printHints={
  ams:'Existing closed solid color parts only. Open the standard 3MF in Bambu Studio and assign actual filaments to its objects; texture colors cannot become print colors automatically.',
  'no-ams':'Exports independently closed color parts in a ZIP plus an assembled reference. Generic export has no engineered joints. Use No-AMS assembly below for an editable connector revision.',
  manual:'Prepare layer pauses or manual filament changes in Bambu Studio, then attach the saved project below. Not every color pattern is suitable for this method.',
  single:'Exports closed geometry in one color. Surface textures are deliberately omitted.',
  stl:'Exports closed geometry without colors or printer settings.'
};
function clearPrint(){
  restoreCut(null);
  printRevision++;printFiles=[];printKnown=false; printBusy=false;clearPrintPreviews();resetAssembly();
  $('printPanel').hidden=true;$('nativeFile').value='';$('nativeConfirm').checked=false;
  $('printStatus').textContent='';$('nativeStatus').textContent='';
  $('attachPrint').disabled=true;$('getPrint').disabled=true;$('makePrint').disabled=true;$('previewPrint').disabled=true;$('previewNative').disabled=true;
}
function syncPrint(){
  const mode=$('printMode').value||'ams', saved=printFiles.find(f=>f.mode===mode);
  $('manufacturingPanel').hidden=!['ams','no-ams'].includes(mode);
  $('cutFields').hidden=!$('cutEnabled').checked;
  for(const id of ['cutEnabled','cutHeight','cutBottom','cutTop'])$(id).disabled=printBusy;
  $('printHint').textContent=selectedPrint().manufacturing?
    (mode==='ams'?'Preview both colors together. Assign filaments in Bambu Studio.':'Preview the two plates. For sockets and a dowel, open No-AMS assembly below and download the saved test ZIP.'):printHints[mode]||'';
  $('makePrint').disabled=!modelReady||printBusy||mode==='manual';
  $('previewPrint').disabled=!modelReady||printBusy||mode==='manual';
  for(const id of ['printMode','printPrinter','printSize','printColors'])$(id).disabled=printBusy;
  $('nativePrint').hidden=mode==='stl';
  $('assemblyPlan').hidden=mode!=='no-ams';$('couponPrint').disabled=printBusy||!modelKey;
  $('attachPrint').disabled=!modelKey||!printKnown||printBusy||!!saved||!$('nativeConfirm').checked||mode==='stl';
  $('getPrint').disabled=!saved||printBusy;$('previewNative').disabled=!saved||printBusy;
  syncAssembly();
  $('nativeStatus').textContent=!printKnown?'Checking saved project files…':saved?'Owner-attached Bambu project · '+(saved.bytes/1048576).toFixed(1)+' MiB. Existing file is preserved.':'No prepared Bambu Studio project saved for this mode.';
}
async function printRequest(action,id,data={},file=null,mode=null){
  const headers={'Content-Type':file?'model/3mf':'application/json','X-FlashHook-CSRF':csrf};
  if(file)headers['X-FlashHook-Print-Mode']=mode;
  const response=await fetch('/api/print/'+action+'/'+id,{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',headers,body:file||JSON.stringify(data)});
  if(!response.ok){
    if(response.status===401){resetInvitation();clearSlices();clearGpuApps();clearMaintenance();clearModel();$('workspace').hidden=true;$('unlock').hidden=false;}
    const result=await response.json();throw new Error(result.error||'Print preparation failed.');
  }
  return ['generate','download','preview','native-image','coupon','assembly-preview','assembly-download'].includes(action)?response.arrayBuffer():response.json();
}
async function loadPrint(){
  const id=modelKey,rev=printRevision;if(!id)return;
  try{const data=await printRequest('info',id);if(rev===printRevision){printFiles=data.projects;printKnown=true;syncPrint();if($('printMode').value==='no-ams')await refreshAssembly();}}
  catch(e){if(rev===printRevision)$('nativeStatus').textContent=e.message;}
}
function printDownload(raw,mime,name){
  const url=URL.createObjectURL(new Blob([raw],{type:mime}));const link=document.createElement('a');link.href=url;link.download=name;
  try{link.click();}finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
}
// Immutable assembly revisions, separate from the source GLB and generic exports.
let assemblyRows=[],assemblyPairs=[],jointDraft=[],assemblyParent=null,assemblyKnown=false;
function resetJointDraft(){
  assemblyPairs=[];jointDraft=[];assemblyParent=null;$('jointEditor').hidden=true;$('jointPair').replaceChildren();$('jointList').textContent='';
}
function resetAssembly(){
  resetJointDraft();assemblyRows=[];assemblyKnown=false;$('assemblyHistory').hidden=true;$('assemblyRevision').replaceChildren();$('assemblyStatus').textContent='';
}
function syncAssembly(){
  const ready=!!modelKey&&modelReady&&!printBusy;
  for(const id of ['findJoints','assemblyRefresh'])$(id).disabled=!ready;
  for(const id of ['jointPair','jointDiameter','jointLength','jointClearance','jointEnd','stageJoint','removeJoint'])$(id).disabled=!ready||!assemblyPairs.length;
  $('saveAssembly').disabled=!ready||!jointDraft.length||!assemblyKnown;
  for(const id of ['assemblyRevision','previewAssembly','downloadAssembly','editAssembly'])$(id).disabled=!ready||!assemblyRows.length;
}
function renderAssembly(preferred){
  const value=preferred??Number($('assemblyRevision').value);
  $('assemblyRevision').replaceChildren();
  assemblyRows.forEach(r=>addOption($('assemblyRevision'),r.revision,'Revision '+r.revision+(r.parent?' · from '+r.parent:'')));
  if(assemblyRows.some(r=>r.revision===value))$('assemblyRevision').value=String(value);
  $('assemblyHistory').hidden=!assemblyRows.length;syncAssembly();
}
async function assemblyAction(fn){
  const id=modelKey,rev=printRevision;if(!id||!modelReady||printBusy)return;
  printBusy=true;syncPrint();
  try{await fn(id,()=>rev===printRevision);}
  catch(e){if(rev===printRevision)$('assemblyStatus').textContent=e.message;}
  finally{if(rev===printRevision){printBusy=false;syncPrint();}}
}
async function refreshAssembly(){
  await assemblyAction(async(id,current)=>{
    const result=await printRequest('assembly-info',id);if(!current())return;
    assemblyRows=result.revisions;assemblyKnown=true;renderAssembly();
  });
}
function selectedJoint(){
  const pair=$('jointPair').value;
  return {pair,diameter:Number($('jointDiameter').value),length:Number($('jointLength').value),clearance:Number($('jointClearance').value),endClearance:Number($('jointEnd').value)};
}
function showJoint(){
  const j=jointDraft.find(j=>j.pair===$('jointPair').value)||{diameter:4,length:8,clearance:.4,endClearance:.3};
  $('jointDiameter').value=j.diameter;$('jointLength').value=j.length;$('jointClearance').value=j.clearance;$('jointEnd').value=j.endClearance;
}
function renderJointList(){
  $('jointList').textContent=jointDraft.length?jointDraft.map(j=>'Parts '+j.pair+': pin '+j.diameter+' × '+j.length+' mm; bore '+(j.diameter+j.clearance).toFixed(3)+' mm; depth '+(j.length/2+j.endClearance).toFixed(3)+' mm').join(' | '):'No joints staged.';
  syncAssembly();
}
async function findJoints(saved=null){
  await assemblyAction(async(id,current)=>{
    if(saved){
      restoreCut(saved.settings.manufacturing);
      for(const [key,input] of [['printer','printPrinter'],['sizeMm','printSize'],['colors','printColors']])$(input).value=saved.settings[key];
    }
    clearPrintPreviews();resetJointDraft();
    const info=await printRequest('assembly-info',id);if(!current())return;
    assemblyRows=info.revisions;assemblyKnown=true;renderAssembly(saved?.revision);
    const found=await printRequest('assembly-inspect',id,selectedPrint());if(!current())return;
    assemblyPairs=found.pairs;assemblyParent=saved?.revision??null;jointDraft=saved?saved.joints.map(j=>({...j})):[];
    assemblyPairs.forEach(p=>addOption($('jointPair'),p.id,'Part '+p.lower+' → Part '+p.upper));
    $('jointEditor').hidden=!assemblyPairs.length;showJoint();renderJointList();
    $('assemblyStatus').textContent=assemblyPairs.length?(saved?'Editing revision '+saved.revision+'. Save creates a new revision.':'Choose a mating pair and stage its joint.'):'No compatible touching convex flat faces found. Source and previous revisions are unchanged.';
  });
}
$('findJoints').addEventListener('click',()=>findJoints());
$('assemblyRefresh').addEventListener('click',refreshAssembly);
$('jointPair').addEventListener('change',showJoint);
$('stageJoint').addEventListener('click',()=>{
  const j=selectedJoint();if(!j.pair)return;
  if(!['jointDiameter','jointLength','jointClearance','jointEnd'].every(id=>$(id).checkValidity())){$('assemblyStatus').textContent='Enter valid dimensions in the allowed ranges.';return;}
  jointDraft=jointDraft.filter(old=>old.pair!==j.pair).concat(j);renderJointList();
});
$('removeJoint').addEventListener('click',()=>{jointDraft=jointDraft.filter(j=>j.pair!==$('jointPair').value);showJoint();renderJointList();});
$('editAssembly').addEventListener('click',()=>{const saved=assemblyRows.find(r=>r.revision===Number($('assemblyRevision').value));if(saved)return findJoints(saved);});
$('saveAssembly').addEventListener('click',()=>assemblyAction(async(id,current)=>{
  $('assemblyStatus').textContent='Building and checking actual connector geometry…';
  const result=await printRequest('assembly-build',id,{...selectedPrint(),parent:assemblyParent,expectedHead:assemblyRows[0]?.revision??0,joints:jointDraft});if(!current())return;
  assemblyRows=result.revisions;assemblyParent=assemblyRows[0].revision;renderAssembly(assemblyParent);
  $('assemblyStatus').textContent='Revision '+assemblyParent+' saved. Preview or download its exact test files.';
}));
$('previewAssembly').addEventListener('click',()=>assemblyAction(async(id,current)=>{
  const revision=Number($('assemblyRevision').value);clearPrintPreviews();
  const raw=await printRequest('assembly-preview',id,{revision});if(!current())return;
  candidateScenes=window.ModelPreview.scenes(raw);candidateRaw=raw;
  candidateScenes.forEach((s,i)=>addOption($('printScene'),i,s.name));$('printScene').value='0';$('printPreviewBox').hidden=false;
  $('printStatus').textContent='Saved assembly revision '+revision+' preview. Use Download test ZIP below for these exact files (generic export excludes joints).';
  await showPrintScene();
  if(current()){$('assemblyStatus').textContent='Preview of revision '+revision+' ready above.';$('printPreviewBox').scrollIntoView({block:'nearest'});}
}));
$('downloadAssembly').addEventListener('click',()=>assemblyAction(async(id,current)=>{
  const revision=Number($('assemblyRevision').value),raw=await printRequest('assembly-download',id,{revision});if(!current())return;
  printDownload(raw,'application/zip','flashhook-'+id+'-assembly-r'+revision+'.zip');$('assemblyStatus').textContent='Revision '+revision+' downloaded. Slice and dry fit, then resume this revision if needed.';
}));
$('printMode').addEventListener('change',()=>{clearPrintPreviews();$('nativeFile').value='';$('nativeConfirm').checked=false;$('printStatus').textContent='';syncPrint();if($('printMode').value==='no-ams')attempt(refreshAssembly);});
for(const id of ['printPrinter','printSize','printColors','cutEnabled','cutHeight','cutBottom','cutTop'])$(id).addEventListener('input',()=>{
  clearPrintPreviews();resetJointDraft();$('assemblyStatus').textContent='';
  $('printStatus').textContent='Settings changed. Preview again.';syncPrint();
});

$('nativeConfirm').addEventListener('change',syncPrint);
$('refreshPrint').addEventListener('click',loadPrint);
$('makePrint').addEventListener('click',()=>attempt(async()=>{
  const id=modelKey,rev=printRevision,mode=$('printMode').value;
  if(!id||!modelReady||printBusy||mode==='manual')return;
  const data=selectedPrint();
  printBusy=true;syncPrint();$('printStatus').textContent='Checking geometry and preparing local download…';
  try{
    const raw=await printRequest('generate',id,data);if(rev!==printRevision)return;
    const ext=mode==='no-ams'?'zip':mode==='stl'?'stl':'3mf';
    printDownload(raw,ext==='zip'?'application/zip':ext==='stl'?'model/stl':'model/3mf','flashhook-'+id+'-'+mode+'-candidate.'+ext);
    $('printStatus').textContent='Geometry candidate downloaded. Open in Bambu Studio and review before printing.';
  }catch(e){if(rev===printRevision)$('printStatus').textContent=e.message;throw e;}
  finally{if(rev===printRevision){printBusy=false;syncPrint();}}
}));
// Candidate preview: render the same validated 3MF/STL geometry and scale
// as the downloader. Scene selection is local; no extra provider/server call.
async function showPrintScene(){
  const raw=candidateRaw, index=Number($('printScene').value), scene=candidateScenes[index], rev=printRevision, epoch=++printPreviewVersion;
  if(!raw||!scene)return;
  printViewer?.dispose();printViewer=null;
  $('printSceneInfo').textContent=scene.parts+' part'+(scene.parts===1?'':'s')+' · '+scene.dimensionsMm.join(' × ')+' mm'+(scene.plateMm?' · nominal build volume '+scene.plateMm.join(' × ')+' mm':'');
  $('printPalette').replaceChildren();
  for(const color of scene.colors){
    if(!/^#[0-9A-F]{6}$/i.test(color))continue;
    const tag=document.createElement('span'),swatch=document.createElement('canvas');swatch.width=14;swatch.height=14;
    const ctx=swatch.getContext('2d');if(ctx){ctx.fillStyle=color;ctx.fillRect(0,0,14,14);}
    tag.append(swatch,document.createTextNode(' '+color));$('printPalette').append(tag);
  }
  const canvas=$('printCanvas').cloneNode(false);$('printCanvas').replaceWith(canvas);
  try{
    const viewer=await window.ModelPreview.open(canvas,raw,index,scene.kind==='plate');
    if(rev!==printRevision||epoch!==printPreviewVersion){viewer.dispose();return;}
    printViewer=viewer;
  }catch(e){if(rev===printRevision&&epoch===printPreviewVersion)$('printSceneInfo').textContent=e.message;throw e;}
}
$('previewPrint').addEventListener('click',()=>attempt(async()=>{
  const id=modelKey,rev=printRevision;if(!id||!modelReady||printBusy||$('printMode').value==='manual')return;
  clearPrintPreviews();const epoch=printPreviewVersion,data=selectedPrint();
  printBusy=true;syncPrint();$('printStatus').textContent='Checking geometry and preparing interactive preview…';
  try{
    const raw=await printRequest('preview',id,data);
    if(rev!==printRevision||epoch!==printPreviewVersion)return;
    candidateScenes=window.ModelPreview.scenes(raw);candidateRaw=raw;
    $('printScene').replaceChildren();candidateScenes.forEach((s,i)=>addOption($('printScene'),i,s.name));
    $('printScene').value='0';$('printPreviewBox').hidden=false;
    await showPrintScene();
    if(rev===printRevision)$('printStatus').textContent='Candidate geometry preview ready. Choose a view or download the matching print files.';
  }catch(e){if(rev===printRevision)$('printStatus').textContent=e.message;throw e;}
  finally{if(rev===printRevision){printBusy=false;syncPrint();}}
}));
$('printScene').addEventListener('change',()=>attempt(showPrintScene));
$('printZoomOut').addEventListener('click',()=>printViewer?.zoomOut());
$('printZoomIn').addEventListener('click',()=>printViewer?.zoomIn());
$('printReset').addEventListener('click',()=>printViewer?.reset());
// Native 3MF preview uses embedded PNGs, never pretends a proposed layout
// corresponds to slicer plate arrangements or actual painted filament colors.
async function showNativeImage(){
  const id=modelKey,rev=printRevision,epoch=++printPreviewVersion,mode=$('printMode').value;
  const item=nativeImages[Number($('nativePlate').value)];
  if(!id||!item)return;
  $('nativePreviewStatus').textContent='Loading saved plate image…';
  try{
    const raw=await printRequest('native-image',id,{mode,plate:item.plate,view:item.view});
    if(rev!==printRevision||epoch!==printPreviewVersion)return;
    const image=await createImageBitmap(new Blob([raw],{type:'image/png'}));
    try{
      if(rev!==printRevision||epoch!==printPreviewVersion)return;
      if(image.width>2048||image.height>2048)throw new Error('Plate image exceeds preview limits.');
      const canvas=$('nativeCanvas');canvas.width=image.width;canvas.height=image.height;
      const ctx=canvas.getContext('2d');if(!ctx)throw new Error('Cannot display this plate image.');
      ctx.drawImage(image,0,0);
      $('nativePreviewStatus').textContent='Embedded plate '+item.plate+' · '+(item.view==='top'?'top view':'perspective view');
    }finally{image.close();}
  }catch(e){if(rev===printRevision&&epoch===printPreviewVersion)$('nativePreviewStatus').textContent=e.message;throw e;}
}
$('previewNative').addEventListener('click',()=>attempt(async()=>{
  const id=modelKey,rev=printRevision,mode=$('printMode').value;
  if(!id||printBusy||!printFiles.some(f=>f.mode===mode))return;
  clearPrintPreviews();const epoch=printPreviewVersion;
  printBusy=true;syncPrint();$('printStatus').textContent='Reading embedded Bambu plate images…';
  try{
    const result=await printRequest('native-views',id,{mode});
    if(rev!==printRevision||epoch!==printPreviewVersion)return;
    nativeImages=result.images;
    if(!nativeImages.length){$('printStatus').textContent='No supported plate images saved inside this Bambu project. Reopen it in Bambu Studio; the original file is still available.';return;}
    $('nativePlate').replaceChildren();nativeImages.forEach((item,i)=>addOption($('nativePlate'),i,'Plate '+item.plate+' · '+(item.view==='top'?'top view':'perspective')));
    $('nativePlate').value='0';$('nativePreviewBox').hidden=false;await showNativeImage();
    if(rev===printRevision)$('printStatus').textContent='Embedded preview ready. Download the original saved Bambu 3MF when ready.';
  }catch(e){if(rev===printRevision)$('printStatus').textContent=e.message;throw e;}
  finally{if(rev===printRevision){printBusy=false;syncPrint();}}
}));
$('nativePlate').addEventListener('change',()=>attempt(showNativeImage));
$('couponPrint').addEventListener('click',()=>attempt(async()=>{
  const id=modelKey,rev=printRevision;if(!id||printBusy||$('printMode').value!=='no-ams')return;
  printBusy=true;syncPrint();
  try{
    const raw=await printRequest('coupon',id,{diameterMm:Number($('pinDiameter').value),lengthMm:Number($('pinLength').value)});
    if(rev===printRevision){printDownload(raw,'model/3mf','flashhook-connector-fit-coupon.3mf');$('printStatus').textContent='Slip-fit calibration coupon downloaded. Slice and test before engineering model-specific connectors.';}
  }finally{if(rev===printRevision){printBusy=false;syncPrint();}}
}));
$('attachPrint').addEventListener('click',()=>attempt(async()=>{
  const id=modelKey,rev=printRevision,mode=$('printMode').value,file=$('nativeFile').files?.[0];
  if(!id||printBusy||!printKnown||!$('nativeConfirm').checked||mode==='stl'||printFiles.some(f=>f.mode===mode))return;
  if(!file||!/\.3mf$/i.test(file.name)||file.size>32*1024*1024)throw new Error('Choose an unsliced Bambu Studio .3mf project up to 32 MiB.');
  printBusy=true;syncPrint();$('printStatus').textContent='Saving owner-labeled project…';
  try{const result=await printRequest('attach',id,{},file,mode);if(rev===printRevision){printFiles=result.projects;$('nativeFile').value='';$('nativeConfirm').checked=false;$('printStatus').textContent='Prepared project saved privately.';}}
  catch(e){if(rev===printRevision)$('printStatus').textContent=e.message;throw e;}
  finally{if(rev===printRevision){printBusy=false;syncPrint();}}
}));
$('getPrint').addEventListener('click',()=>attempt(async()=>{
  const id=modelKey,rev=printRevision,mode=$('printMode').value;if(!id||printBusy||!printFiles.some(f=>f.mode===mode))return;
  printBusy=true;syncPrint();
  try{const raw=await printRequest('download',id,{mode});if(rev===printRevision){printDownload(raw,'model/3mf','flashhook-'+id+'-'+mode+'-bambu.3mf');$('printStatus').textContent='Saved Bambu project downloaded.';}}
  finally{if(rev===printRevision){printBusy=false;syncPrint();}}
}));
$('unlockForm').addEventListener('submit', event => { event.preventDefault(); attempt(async () => {
  const passphrase = $('passphrase').value; $('passphrase').value = '';
  const result = await api('/api/unlock', { passphrase }); csrf = result.csrf;
  $('unlock').hidden = true; $('workspace').hidden = false; await refresh(); say('Coordinator unlocked. Select workers and ask Qwen to plan your project.');
}); });
$('newProject').addEventListener('click', () => {
  if (!snapshot) return;
  importSequence++; creating = true; selected = null; reviewing = null; dirty = false; $('approval').checked = false; render();
});
$('lock').addEventListener('click', () => attempt(async () => { resetInvitation(); importSequence++; clearSlices(); clearGpuApps(); clearMaintenance(); clearModel(); await api('/api/lock'); location.reload(); }));
function loadName(){
  const n=snapshot?.nodes.find(n=>n.id===$('nameDevice').value);
  $('friendly').value=n && n.label!==n.original ? n.label : '';
  $('nameResult').textContent='';
}
$('nameDevice').addEventListener('change',loadName);
async function saveDeviceName(reset){
  const id=$('nameDevice').value, name=reset?'':$('friendly').value.trim();
  if (!reset && !name) { $('nameResult').textContent='Enter a name or choose Use original name.'; return; }
  try {
    const saved=await api('/api/cloud/pairing',{action:'rename',id,name});
    $('friendly').value=reset?'':saved.label;
    $('nameResult').textContent='Saved as '+saved.label;
    $('planError').hidden=true;
    await refresh(); await showWorkers();
  } catch(e) { $('nameResult').textContent=e.message; }
}
$('saveName').addEventListener('click',()=>saveDeviceName(false));
$('resetName').addEventListener('click',()=>saveDeviceName(true));
const pairApi = (action,id) => api('/api/cloud/pairing',{action,id});
$('workerPanel').hidden = location.protocol !== 'https:';
$('pairOrigin').textContent = location.origin;
function hideCode(){
  $('workerCode').textContent='';
  $('cancelCode').hidden=true;
}
let pairingTimer;
async function showWorkers(){
  if ($('workerPanel').hidden || !$('settingsPanel').open || $('workspace').hidden) return;
  const {workers,active}=await pairApi('list');
  if (!active) hideCode();
  $('pullList').replaceChildren();
  for (const w of workers) {
    const row=document.createElement('div'); row.className='node';
    const name=document.createElement('strong'); name.textContent=w.label+' · '+w.status;
    if (w.load?.cpu != null) name.textContent+=' · CPU '+w.load.cpu+'%';
    if (w.load?.memory != null) name.textContent+=' · RAM '+w.load.memory+'%';
    const revoke=button('Revoke',()=>attempt(async()=>{
      if (!confirm('Stop sharing with '+w.label+'? In-flight work may fail.')) return;
      await pairApi('revoke',w.id); await showWorkers(); await refresh();
    }));
    row.append(name,revoke); $('pullList').append(row);
  }
}
$('issueCode').addEventListener('click',()=>attempt(async()=>{
  const {code}=await pairApi('issue');
  $('workerCode').textContent=code.slice(0,4)+'-'+code.slice(4,8)+'-'+code.slice(8)+' · expires in 5 minutes';
  $('cancelCode').hidden=false;
  clearTimeout(pairingTimer); pairingTimer=setTimeout(hideCode,300000);
}));
$('cancelCode').addEventListener('click',()=>attempt(async()=>{await pairApi('cancel'); hideCode();}));
$('settingsPanel').addEventListener('toggle',()=>{
  if(!$('settingsPanel').open)clearInvitation();
  else attempt(showWorkers);
});
setInterval(()=>{if (!document.hidden) attempt(showWorkers);},5000);
$('findPair').addEventListener('click', () => attempt(async () => {
  $('findPair').disabled = true;
  $('splitMode').checked = true;
  $('textNode').value = '';
  $('pairStatus').textContent = 'Checking enrolled adapters…';
  try {
    const {split} = await api('/api/cloud/nodes');
    if (!split) {
      $('pairStatus').textContent = 'No available pair. See Settings → AI Directory for diagnostics.';
      return;
    }
    await refresh();
    $('assetNode').value = split.assetNode;
    $('textNode').value = split.textNode;
    $('pairStatus').textContent = 'Review the selected pair. Both workers will be checked again before planning.';
  } catch(e) {
    $('pairStatus').textContent = 'Discovery failed. No work submitted.';
    throw e;
  } finally { $('findPair').disabled = false; }
}));
$('checkNodes').addEventListener('click', () => attempt(async () => {
  $('checkNodes').disabled = true; say('Checking enrolled workers and their actual engines…');
  try {
    const result = await api('/api/cloud/nodes'); $('nodeList').replaceChildren();
    for (const n of result.nodes) { const card = document.createElement('div'); card.className = 'node'; const name = document.createElement('strong'); name.textContent = n.label; card.append(name);
      const content = document.createElement('span'); content.textContent = n.diagnostic || Object.entries(n.capabilities).map(([cap, status]) => cap + ': ' + (status.ready ? 'ready' + (cap === 'shapecast' ? ' · '+status.diagnostic : '') : status.diagnostic)).join(' · ') || n.diagnostic; card.append(content); $('nodeList').append(card); }
    say('Worker checks complete. No generation was submitted.');
  } finally { $('checkNodes').disabled = false; }
}));
// Local text handoff only. Choosing a file never invokes an API or submits a workflow.
async function readBrief(file) {
  if (!file || !/\.txt$/i.test(file.name)) throw new Error('Choose a UTF-8 .txt workshop brief.');
  if (file.size > 16000) throw new Error('Brief exceeds the supported size; copy a shorter excerpt instead.');
  let text;
  try { text = new TextDecoder('utf-8', {fatal:true}).decode(await file.arrayBuffer()); }
  catch { throw new Error('This file is not readable UTF-8 text.'); }
  text = text.replace(/\r\n?/g, '\n').trim();
  if (!text || /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(text)) throw new Error('Choose a nonempty plain-text brief.');
  if (text.length > 4000) throw new Error('Brief exceeds 4,000 characters. Shorten it first; nothing was truncated.');
  return text;
}
$('briefFile').addEventListener('change', () => {
  const file = $('briefFile').files?.[0]; $('briefFile').value = '';
  if (!file) return;
  const sequence = ++importSequence;
  attempt(async () => {
    if ($('brief').value.trim()) throw new Error('Clear the project brief before importing. Existing text was preserved.');
    const text = await readBrief(file);
    if (sequence !== importSequence || $('composer').hidden || $('workspace').hidden || $('brief').value) return;
    $('brief').value = text;
    say('Brief imported locally. Review it, add locked constraints, and create a plan when ready.');
  });
});
function resultText(w, nodes, demo) {
  if (!w || w.state !== 'completed' || !w.result || !w.result.asset?.jobId || w.tasks.writing.state !== 'completed' || w.tasks.asset.state !== 'completed') return null;
  const label = id => nodes.find(n=>n.id===id)?.label || id;
  // Export only the user-facing result; never serialize the workflow, review, ticket, credentials or config.
  return [
    demo ? 'SIMULATED FlashHook result — no actual asset generated' : 'FlashHook My AI Cloud — project result',
    'Workflow: '+w.id, 'Asset worker: '+label(w.tasks.asset.nodeId),
    'Shapecast job reference: '+w.result.asset.jobId, 'Writing worker: '+label(w.tasks.writing.nodeId),
    '', 'PROJECT BRIEF', w.brief, '', 'LOCKED CONSTRAINTS', w.constraints || '(none)',
    '', 'WRITING', w.tasks.writing.output || '',
    '', 'ASSET STATUS', 'Worker reported job completion. Inspect/export the asset in Shapecast; no asset file or independent mesh validation is included.'
  ].join('\n');
}
$('exportResult').addEventListener('click', () => attempt(async () => {
  const w = snapshot?.workflows.find(item=>item.id===selected);
  const text = !$('workspace').hidden && resultText(w,snapshot?.nodes || [],snapshot?.demo);
  if (!text) throw new Error('Only a completed project result can be downloaded.');
  const url = URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));
  const link = document.createElement('a'); link.href = url; link.download = 'flashhook-project-result.txt';
  try { link.click(); } finally { setTimeout(()=>URL.revokeObjectURL(url),1000); }
  say('Result downloaded locally. Attach the text to your FlashHook project if desired.');
}));
$('projectForm').addEventListener('submit', event => { event.preventDefault(); attempt(async () => {
  $('planError').hidden=true;
  importSequence++; $('planButton').disabled = true; $('newProject').disabled = true; $('briefFile').disabled = true;
  try { const result = await api('/api/cloud/create', { brief: $('brief').value, constraints: $('constraints').value, assetNode: $('assetNode').value, textNode: $('textNode').value, split: $('splitMode').checked }); creating = false; selected = result.workflowId; reviewing = null; dirty = false; $('approval').checked = false; $('payload').value = '{}'; $('schema').textContent = 'Not checked in this view.'; $('brief').value = ''; $('constraints').value = ''; await refresh(); say('Qwen is planning. You can track progress on the workflow board.'); }
  catch(e) {
    $('planError').textContent=e.message;
    $('planError').hidden=false;
    throw e;
  }
  finally { $('planButton').disabled = false; $('newProject').disabled = false; $('briefFile').disabled = false; }
}); });
$('getSchema').addEventListener('click', () => attempt(async () => { say('Reading the selected worker’s installed contract…'); const result = await api('/api/cloud/schema', { workflowId: selected }); $('schema').textContent = JSON.stringify(result.schema, null, 2); say('Live schema received. Use only its supported settings.'); }));
$('payload').addEventListener('input', () => { dirty = true; $('approval').checked = false; $('start').disabled = true; if (snapshot) render(); });
$('prepare').addEventListener('click', () => attempt(async () => { const payload = JSON.parse($('payload').value); await api('/api/cloud/prepare', { workflowId: selected, payload }); $('approval').checked = false; await refresh(); say('Request queued. Validation and review will appear when this worker has a free GPU slot.'); }));
$('approval').addEventListener('change', render);
$('start').addEventListener('click', () => attempt(async () => {
  const w = snapshot.workflows.find(item => item.id === selected); if (!w?.review || w.review.otherSession || w.review.expires <= Date.now() / 1000 || dirty || !$('approval').checked) return;
  $('start').disabled = true; await api('/api/cloud/start', { workflowId: selected, reviewId: w.review.id, approved: true });
  $('approval').checked = false; await refresh(); say(w.retrySource?'Image retry approved. Writing preserved.':'Both tasks approved and queued. Watch each lane for dispatch, progress or a required action.');
}));
$('reconcile').addEventListener('click', () => attempt(async () => { await api('/api/cloud/reconcile', { workflowId: selected }); $('lastCheck').textContent='Checking existing job…'; say('Checking the existing job. No generation is being resubmitted.'); }));
$('cancel').addEventListener('click', () => attempt(async () => { await api('/api/cloud/cancel', { workflowId: selected }); await refresh(); }));
attempt(async () => {
  const response = await fetch('/api/session', { credentials: 'same-origin', cache: 'no-store', redirect: 'error' }); if (!response.ok) throw new Error('Cannot initialize a local session.');
  const result = await response.json(); csrf = result.csrf; $('unlock').hidden = result.authorized; $('workspace').hidden = !result.authorized;
  if (result.authorized) await refresh(); say(result.authorized ? 'Coordinator connected. Existing projects restored.' : 'Coordinator connected. Unlock to view your projects.');
});
setInterval(() => attempt(refresh), 2000);

let offeredRelease='', maintenanceBusy=false, updateState=null;
function updateAvailability(u){
  if(!u)return {label:'Update status unavailable. Refresh status.',offer:''};
  if(u.pending)return {label:u.pending.action==='rollback'?'Rollback queued · waiting for idle.':'Update queued · waiting for idle.',offer:''};
  if(u.checking)return {label:'Checking for updates…',offer:''};
  if(u.note)return {label:'Update check or maintenance unavailable: '+u.note,offer:''};
  if(!u.checked)return {label:'Waiting for update check.',offer:''};
  if(!/^[0-9a-f]{40}$/.test(u.installed||u.current||''))return {label:'Installed revision unavailable. Refresh status.',offer:''};
  if(!u.offer || u.offer===(u.installed||u.current))return {label:'Up to date · latest version installed.',offer:''};
  if(!/^[0-9a-f]{40}$/.test(u.offer))return {label:'Update revision unavailable. Check again.',offer:''};
  return {label:'Update available · '+u.offer.slice(0,10),offer:u.offer};
}
function renderInstallState(){
  const availability=updateAvailability(updateState);
  offeredRelease=maintenanceBusy?'':availability.offer;
  $('maintInstall').disabled=!offeredRelease;
  $('maintAvailability').textContent=maintenanceBusy?'Contacting the coordinator…':availability.label;
}
function showUpdates(u,direct=false){
  // Ignore unsolicited poll responses while a maintenance request is in flight.
  // A delayed poll from before a check must not resurrect an older offer.
  if(maintenanceBusy&&!direct)return;
  if(u&&updateState&&u.installed===updateState.installed&&
      (u.checked||0)<(updateState.checked||0))return;
  updateState=u||null;
  renderInstallState();
  const notice=$('updateNotice');
  if(!u){notice.hidden=true;$('updatePolicy').textContent='Update status unavailable.';return;}
  const pending=u.pending, availability=updateAvailability(u);
  const info=pending?(pending.action==='rollback'?'Rollback':'Update')+' queued · waiting for idle':
    u.note || (availability.offer?availability.label:'');
  notice.hidden=!info;
  notice.textContent=info+' · Manage';
  $('maintEnable').hidden=u.auto || !!pending;
  $('maintPause').hidden=!u.auto || !!pending;
  $('maintCancel').hidden=!pending;
  $('updatePolicy').textContent='Automatic updates '+(u.auto?'on':'off')+' · Checks every 15 min · '+
    (u.checking?'Checking…':u.checked?'Last checked '+formatTime(u.checked):'Waiting for first check')+
    (info?' · '+info:'');
}
$('updateNotice').addEventListener('click',()=>{
  showDirectorSection('settings');
  $('settingsPanel').open=true;
  $('maintPanel').open=true;
  $('maintPanel').scrollIntoView({block:'start'});
  maintain('status');
});
function clearMaintenance(){
  updateState=null;$('maintPass').value='';$('maintTools').hidden=true;
  $('maintStatus').textContent='';renderInstallState();
}
async function maintain(action){
  if(maintenanceBusy)return;
  const message=$('maintStatus'), body={action};
  if(action==='install'&&(!offeredRelease||$('maintInstall').disabled)){message.textContent='Check for an available update first.';return;}
  if(action!=='status'){
    body.password=$('maintPass').value;$('maintPass').value='';
    if(!/^[0-9]{4}$/.test(body.password)){message.textContent='Enter your four-digit PIN and try again.';$('maintPass').focus();return;}
    if(action!=='check'){
      const descriptions={
        enable:'Trust the managed GitHub release branch to install tested updates automatically when idle? A switch signs everyone out.',
        pause:'Pause automatic updates and cancel pending maintenance?',
        cancel:'Cancel queued maintenance and pause automatic updates?',
        restart:'Restart My AI Cloud and sign out all devices?',
        install:'When idle, back up and install '+offeredRelease+'? The coordinator will be offline during testing.',
        rollback:'Restore previous code when idle and pause automatic updates? Current projects will be kept.',
        reboot:'Restart the entire Windows PC now? Check for unsaved work and independent generation jobs first.'};
      if(!window.confirm(descriptions[action]))return;
      body.confirm=action.toUpperCase();
      if(action==='install')body.commit=offeredRelease;
    }
  }
  maintenanceBusy=true;renderInstallState();message.textContent='Contacting the coordinator…';
  try{
    const result=await api('/api/cloud/maintenance',body);
    if(action==='status'){
      hideCode();
      clearMaintenance();
      if(!result.enabled){message.textContent='Managed launch is not enabled on this coordinator.';return;}
      showUpdates(result,true);
      $('maintTools').hidden=false;$('maintReboot').hidden=!result.reboot;$('maintRollback').hidden=!result.previous;
      message.textContent='Installed '+result.current.slice(0,12)+(result.previous?' · Previous '+result.previous.slice(0,12):'')+' · '+(result.message||'Ready');
    }else if(result.saved||result.queued){
      showUpdates(result,true);
      message.textContent=result.queued?'Queued. Active jobs will finish first.':'Update preference saved.';
    }else if(action==='check'){
      showUpdates(result,true);
      message.textContent=updateAvailability(result).label;
    }else{
      hideCode();
  clearMaintenance();message.textContent='Request accepted. Reopen this page after restart and check maintenance status.';
    }
  }catch(e){updateState=null;message.textContent=e.message+' Check status before retrying.';}
  finally{maintenanceBusy=false;renderInstallState();}
}
$('maintPanel').addEventListener('toggle',()=>{if($('maintPanel').open)maintain('status');else clearMaintenance();});
for(const [id,action] of Object.entries({Refresh:'status',Enable:'enable',Pause:'pause',Cancel:'cancel',Check:'check',Install:'install',Restart:'restart',Rollback:'rollback',Reboot:'reboot'})){
  $('maint'+id).addEventListener('click',()=>maintain(action));
}

// The slice review stays anchored to a single project, source job and output.
// Never transfer consent, typed PINs or delayed images across projects.
let sliceView=null, sliceNoticeKey='';
const sliceApi=data=>api('/api/cloud/slicing',data);
const sliceStates={
  setup:'One-time handoff', waiting:'Waiting for model', preparing:'Preparing model', queued:'Queued for laptop',
  slicing:'Slicing', review:'Review ready', approved:'Approved', rejected:'Rejected', blocked:'Blocked', cancelled:'Cancelled'
};
function sliceNotices(s){
  const ready=s.slicing?.enabled && !s.demo ? s.workflows.filter(w=>{
    const job=s.slicing.jobs?.[w.id];
    return job?.stage==='review' && job.jobId===w.tasks.asset.jobId;
  }) : [];
  const key=JSON.stringify(ready.map(w=>[w.id,w.brief,s.slicing.jobs[w.id].id]));
  if(key===sliceNoticeKey)return;
  sliceNoticeKey=key;
  const notices=$('sliceNotices');
  notices.hidden=!ready.length;
  notices.replaceChildren();
  for(const w of ready){
    const target=s.slicing.jobs[w.id].id;
    const link=button('Review slice → '+w.brief.slice(0,72),()=>{
      const latest=snapshot?.workflows.find(item=>item.id===w.id);
      if(!latest || snapshot.slicing?.jobs?.[w.id]?.id!==target || $('workspace').hidden)return;
      selectWorkflow(latest);
      $('sliceTitle').focus({preventScroll:true});
      $('slicePanel').scrollIntoView({block:'start'});
    });
    link.className='secondary';
    notices.append(link);
  }
}
function clearSliceView(){
  if(sliceView?.timer)clearTimeout(sliceView.timer);
  sliceView=null;
  $('slicePin').value='';
  $('sliceReviewed').checked=false;
  $('sliceCanvas').width=0;
  $('sliceCanvas').hidden=$('slicePanel').hidden=$('sliceSamples').hidden=true;
  $('sliceLayerButtons').replaceChildren();
  $('sliceNode').replaceChildren();
  for(const name of ['Status','Route','Project','Reference','Updated','Message','Spec','Manual','Result','PreviewStatus','Caption','Hash','File','Availability','Dimensions','Layers','Time','Filament'])
    $('slice'+name).textContent='';
}
function clearSlices(){
  const list=$('agentList');
  if(list){list.hidden=true;list.replaceChildren();}
  globalThis.PrintBatch?.clear(true);
  clearSliceView();
  sliceNoticeKey='';
  $('sliceNotices').replaceChildren();
  $('sliceNotices').hidden=true;
  if(snapshot)delete snapshot.slicing;
}
function updateSlice(w){
  const s=snapshot?.slicing, a=w?.tasks.asset, job=s?.jobs?.[w?.id];
  const host=snapshot?.nodes.find(n=>n.id===a?.nodeId && n.transport==='local');
  const active=a?.jobId && w.dispatchId && w.state!=='cancelled' && a.engine==='shapecast' &&
    ['queued','pending','submitted','running','processing','generating_shape','generating_texture','generating_textures',
      'texturing','rigging','exporting','awaiting_views','awaiting_rig','generating_image','awaiting_selection','reconciling','completed'].includes(a.state);
  const same=job?.jobId===a?.jobId ? job : null;
  if(s?.enabled && !snapshot.demo && !$('workspace').hidden && host && active && s.batches)
    globalThis.PrintBatch?.update(w,s);
  else globalThis.PrintBatch?.clear();
  if(!s?.enabled || snapshot.demo || $('workspace').hidden || !host || !a?.jobId || (!active && !same)){
    if(sliceView)clearSliceView();
    return;
  }
  const stage=same?.stage || 'setup';
  const setup=active && ['setup','cancelled','rejected','blocked'].includes(stage);
  const key=JSON.stringify([w.id,a.jobId,job?.id,stage,same?.stats?.sha256,same?.node,same?.printer,same?.sizeMm,setup]);
  if(sliceView?.key!==key){
    clearSliceView();
    sliceView={key,wid:w.id,jobId:a.jobId,previousId:job?.id,id:same?.id,stage,setup,hash:same?.stats?.sha256};
    $('slicePanel').hidden=false;
    $('slicePanel').classList.toggle('review',stage==='review');
    $('sliceBadge').textContent=sliceStates[stage]||'Status unavailable';
    $('sliceProject').textContent=w.brief.slice(0,84);
    $('sliceReference').textContent=(w.retrySource?.file?'Saved reference '+w.retrySource.file+' · ':'')+'Job '+a.jobId;
    $('sliceSize').value=String(same?.sizeMm||150);
    $('slicePrinter').value=same?.printer||'x1c';
    $('sliceSetup').hidden=!setup;
    $('sliceReview').hidden=stage!=='review' && stage!=='approved';
    $('sliceCheck').hidden=$('sliceReload').hidden=true;
    $('sliceArm').hidden=!setup;
    $('sliceApprove').hidden=$('sliceReject').hidden=stage!=='review';
    $('sliceCancel').hidden=!['waiting','queued'].includes(stage);
    $('sliceManual').textContent=stage==='approved'
      ? 'On the laptop, select the entry ending in '+String(same.stats?.sha256||'').slice(0,12)+
        ' in My AI Cloud Agent and choose Open approved slice. Open plate.gcode.3mf in Bambu Studio. Check every layer, supports, build plate and filament before starting a print manually.' : '';
    const stats=same?.stats;
    if(stats && !$('sliceReview').hidden){
      $('sliceLayers').textContent=String(stats.layers||'—');
      $('sliceTime').textContent=stats.time||'—';
      $('sliceFilament').textContent=stats.filament||'—';
      $('sliceHash').textContent='Sliced file · '+String(stats.sha256||'').slice(0,12);
      $('sliceFile').textContent='SHA-256 · '+stats.sha256;
      $('sliceDimensions').textContent=[Array.isArray(same.dimensions) && same.dimensions.length===3
        ? same.dimensions.map(v=>Number(v).toFixed(1)).join(' × ')+' mm' : '',
        stats.version && 'Bambu Studio '+stats.version].filter(Boolean).join(' · ');
    }
    if(stage==='review' && /^[a-f0-9]{64}$/.test(sliceView.hash))loadSlicePreview();
    if(modelKey===w.id && !modelReady && ['queued','slicing','review','approved'].includes(stage)){
      const seq=modelSequence;
      modelRequest('info',w.id).then(info=>{if(seq===modelSequence && info.attached)modelInfo(info);}).catch(()=>{});
    }
  }
  const v=sliceView;
  v.complete=a.state==='completed';
  v.host=host.label;
  v.job=same;
  v.workers=(s.workers||[]).filter(worker=>snapshot.nodes.some(n=>n.transport==='outbound' && n.id===worker.id));
  const options=JSON.stringify(v.workers.map(worker=>[worker.id,worker.label]));
  if(setup && v.options!==options){
    const was=$('sliceNode').value;
    const previous=v.options===undefined ? same?.node : was;
    v.options=options;
    $('sliceNode').replaceChildren();
    addOption($('sliceNode'),'',v.workers.length?'Choose a laptop':'No paired laptop');
    for(const worker of v.workers)addOption($('sliceNode'),worker.id,worker.label);
    const current=v.workers.find(worker=>worker.id===previous);
    $('sliceNode').value=current?.id||(!previous && v.workers.length===1?v.workers[0].id:'');
    $('slicePin').value='';
  }
  $('sliceUpdated').textContent=same?.updated?'Updated '+new Date(same.updated*1000).toLocaleString():'';
  const hint=setup
    ? (v.complete?'Send a copy of the finished model to Bambu Studio for slicing.':'Automatically send a copy to Bambu Studio when this job finishes.')+' The original stays on '+v.host+'.'
    : (stage==='review'?'Check the first layer, profile and size before approving this sliced file.':'');
  if($('sliceStatus').textContent!==hint)$('sliceStatus').textContent=hint;
  $('sliceMessage').textContent=same?.message||'';
  syncSlice();
}
function syncSlice(){
  const v=sliceView;
  if(!v)return;
  const node=v.setup?$('sliceNode').value:v.job.node;
  const worker=v.workers.find(row=>row.id===node);
  const printer=v.setup?$('slicePrinter').value:v.job.printer;
  const mm=v.setup?Number($('sliceSize').value):v.job.sizeMm;
  const limit=printer==='x1c'?245:170;
  const sized=Number.isInteger(mm)&&mm>=10&&mm<=limit;
  const validPrinter=['x1c','a1-mini'].includes(printer);
  const unavailable=worker?.ready && !worker.printers?.includes(printer);
  const valid=worker && sized && validPrinter && !unavailable;
  const review=v.stage==='review' && /^[a-f0-9]{64}$/.test(v.hash);
  const canCancel=['waiting','queued'].includes(v.stage);
  const canAct=!v.busy && !v.sent;
  const pin=canAct && /^\d{4}$/.test($('slicePin').value);
  $('sliceSize').max=String(limit);
  $('sliceLimit').textContent='10–'+limit+' mm · whole numbers';
  $('sliceRoute').textContent=v.host+' → '+(worker?.label || (!v.setup&&v.job?.label) || 'Laptop')+' → Review';
  $('sliceSpec').textContent=(printer==='x1c'?'X1 Carbon':printer==='a1-mini'?'A1 mini':'Check profile')+' · '+(sized?mm+' mm':'Check size');
  $('sliceAvailability').textContent=v.setup || v.stage==='queued' ? (
    !worker?(v.workers.length?'Choose the paired laptop.':'Pair a laptop in Settings & connections → AI Directory.') :
    unavailable?'This profile is unavailable on the laptop. Check the installed Bambu Studio presets.' :
    worker.ready?'Bambu Studio is ready on '+worker.label+'.' :
      [worker.message,'The handoff waits for the laptop. In My AI Cloud Agent, choose Resume sharing and enable Allow Bambu Studio slicing.'].filter(Boolean).join(' ')
  ) : '';
  $('sliceActions').hidden=!(v.setup && worker || review || canCancel);
  for(const id of ['sliceNode','slicePrinter','sliceSize','slicePin','sliceReviewed'])$(id).disabled=!canAct;
  $('sliceArm').textContent=v.complete?'Slice this model once':'Slice once when ready';
  $('sliceArm').disabled=!(v.setup && valid && pin);
  $('sliceApprove').disabled=!(review && v.drawn && Date.now()<v.expires && $('sliceReviewed').checked && pin);
  $('sliceReject').disabled=!(review && pin);
  $('sliceCancel').disabled=!(canCancel && pin);
  $('sliceReload').disabled=!canAct || !!v.loading;
}
// A successful first-layer decode gates review. Other samples are optional,
// never substitute for the first and stay local to this single preview.
async function sliceLayer(data){
  const bytes=Uint8Array.from(atob(data.png),c=>c.charCodeAt(0));
  const image=await createImageBitmap(new Blob([bytes],{type:'image/png'}));
  try{
    if(image.width!==512 || image.height!==512)throw Error('Unexpected slice preview dimensions.');
    const canvas=document.createElement('canvas');
    drawReference(canvas,image,512);
    return {layer:data.layer,canvas};
  }finally{image.close();}
}
function showSliceLayers(v,layers){
  const buttons=[];
  v.layers=layers;
  function display(item){
    if(v!==sliceView || layers!==v.layers || v.busy || v.sent)return;
    drawReference($('sliceCanvas'),item.canvas,512);
    buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(item===layers[i])));
    const name=item.layer===1?'First layer':'Layer '+item.layer+' of '+v.job.stats.layers;
    $('sliceCaption').textContent=name+' · extrusion paths. Check all layers and overhangs in Bambu Studio.';
  }
  if(layers.length>1){
    for(const item of layers){
      const b=button(String(item.layer),()=>display(item));
      b.className='secondary';
      b.setAttribute('aria-label','Layer '+item.layer);
      b.setAttribute('aria-controls','sliceCanvas');
      buttons.push(b);
    }
    $('sliceLayerButtons').replaceChildren(...buttons);
    $('sliceSamples').hidden=false;
  }
  display(layers[0]);
}
async function loadSlicePreview(){
  const v=sliceView;
  if(!v || v.stage!=='review' || v.busy || v.sent || v.loading)return;
  clearTimeout(v.timer);
  v.loading=true;
  v.drawn=false;
  $('slicePin').value='';
  $('sliceCanvas').width=0;
  v.layers=null;
  $('sliceCanvas').hidden=$('sliceCheck').hidden=$('sliceSamples').hidden=true;
  $('sliceLayerButtons').replaceChildren();
  $('sliceReviewed').checked=false;
  $('sliceReload').hidden=false;
  $('slicePreviewStatus').textContent='Loading the sliced first layer…';
  $('sliceResult').textContent=$('sliceCaption').textContent='';
  try{
    const result=await sliceApi({action:'preview',workflowId:v.wid,id:v.id});
    if(v!==sliceView)return;
    if(result.sha256!==v.hash || typeof result.png!=='string' || result.png.length>710000)
      throw Error('Cannot match the preview to this sliced file. Refresh before approval.');
    const first=await sliceLayer({layer:1,png:result.png});
    if(v!==sliceView)return;
    const samples=[];
    let budget=1048592-result.png.length; // 768 KiB in base64, including padding.
    if(Array.isArray(result.samples))for(const row of result.samples.slice(0,4)){
      if(!Number.isInteger(row?.layer) || row.layer<=1 || row.layer>v.job.stats.layers ||
         samples.some(item=>item.layer===row.layer) || typeof row.png!=='string' ||
         !row.png || row.png.length>Math.min(699052,budget))continue;
      budget-=row.png.length;
      samples.push(row);
    }
    const decoded=await Promise.all(samples.map(row=>sliceLayer(row).catch(()=>null)));
    if(v!==sliceView || v.sent || v.busy)return;
    showSliceLayers(v,[first,...decoded.filter(Boolean).sort((a,b)=>a.layer-b.layer)]);
    $('sliceCanvas').hidden=$('sliceCheck').hidden=false;
    $('slicePreviewStatus').textContent='';
    v.drawn=true;
    v.expires=Date.now()+14*60*1000;
    v.timer=setTimeout(()=>{
      if(v!==sliceView || v.sent)return;
      $('slicePin').value='';
      $('sliceReviewed').checked=false;
      v.drawn=false;
      $('slicePreviewStatus').textContent='Refresh the preview to renew your review.';
      syncSlice();
    },14*60*1000);
  }catch(error){
    if(v===sliceView)$('slicePreviewStatus').textContent=error.message||'Could not display this preview.';
  }finally{
    v.loading=false;
    if(v===sliceView)syncSlice();
  }
}
async function decideSlice(action){
  const v=sliceView;
  if(!v || v.wid!==selected || $('workspace').hidden || v.busy || v.sent)return;
  syncSlice();
  const submit=$({arm:'sliceArm',cancel:'sliceCancel',approve:'sliceApprove',reject:'sliceReject'}[action]);
  if(submit.disabled || submit.hidden || $('sliceActions').hidden)return;
  const data={action,workflowId:v.wid,pin:$('slicePin').value};
  if(action==='arm'){
    if(v.previousId)data.previousId=v.previousId;
    Object.assign(data,{jobId:v.jobId,node:$('sliceNode').value,printer:$('slicePrinter').value,sizeMm:Number($('sliceSize').value)});
  }else{
    data.id=v.id;
    if(action!=='cancel')data.sha256=v.hash;
  }
  v.busy=true;
  $('slicePin').value='';
  $('sliceReviewed').checked=false;
  $('sliceResult').textContent='Sending your choice…';
  syncSlice();
  try{
    await sliceApi(data);
    v.sent=true;
    if(v===sliceView)$('sliceResult').textContent='Saved. Checking the latest status…';
  }catch(error){
    if(v===sliceView)$('sliceResult').textContent=(error.message||'Connection lost.')+' Check the current status before trying again.';
  }finally{
    v.busy=false;
    if(v===sliceView)syncSlice();
  }
  await attempt(refresh);
}
for(const name of ['sliceNode','slicePrinter','sliceSize'])$(name).addEventListener('input',()=>{
  $('slicePin').value='';syncSlice();
});
$('slicePin').addEventListener('input',syncSlice);
$('sliceReviewed').addEventListener('change',syncSlice);
$('sliceReload').addEventListener('click',loadSlicePreview);
$('sliceArm').addEventListener('click',()=>decideSlice('arm'));
$('sliceCancel').addEventListener('click',()=>decideSlice('cancel'));
$('sliceApprove').addEventListener('click',()=>decideSlice('approve'));
$('sliceReject').addEventListener('click',()=>decideSlice('reject'));

function renderSharing(s,reset=false) {
  const panel=$('sharePanel'),choose=$('shareNode');
  if(!panel)return;
  panel.hidden=!s?.sharing || s.demo || !s.nodes?.length;
  if(panel.hidden)return;
  const key=JSON.stringify(s.nodes.map(n=>[n.id,n.label]));
  if(key!==choose.dataset.nodes){
    const previous=choose.value;
    choose.dataset.nodes=key;
    choose.replaceChildren(...s.nodes.map(n=>new Option(n.label,n.id)));
    if(s.nodes.some(n=>n.id===previous))choose.value=previous;
    reset=true;
  }
  const n=s.nodes.find(n=>n.id===choose.value),state=s.sharing[n.id];
  if(!state)return;
  $('shareHold').textContent=[...new Set(Object.values(state.holds))].join(' ')||'No sharing hold';
  if(!reset)return;
  $('sharePin').value=''; $('shareAnswer').textContent='';
  $('shareMem').hidden=!n.capabilities.includes('shapecast');
  for(const [k,v] of Object.entries(state.rule)){
    const input=$('shr-'+k); if(!input)continue;
    if(input.type==='checkbox')input.checked=v;
    else if(input.type==='time')input.value=[Math.floor(v/60),v%60].map(x=>String(x).padStart(2,'0')).join(':');
    else input.value=v;
  }
}
$('shareNode')?.addEventListener('change',()=>renderSharing(snapshot,true));
$('shareApply')?.addEventListener('click',async()=>{
  const node=$('shareNode').value,rule={},out=$('shareAnswer'),pin=$('sharePin').value;
  $('sharePin').value='';$('shareApply').disabled=true;
  try{
    for(const k of Object.keys(snapshot.sharing[node].rule)){
      const i=$('shr-'+k);
      if(i.type==='checkbox')rule[k]=i.checked;
      else{
        if(!i.value || !i.checkValidity())throw Error('Check the sharing limits.');
        rule[k]=i.type==='time'?i.valueAsNumber/60000:i.valueAsNumber;
      }
    }
    await api('/api/cloud/sharing',{node,rule,pin});await refresh();
    if(node===$('shareNode').value)out.textContent='Rules saved for new tasks.';
  }catch(e){if(node===$('shareNode').value)out.textContent=e.message;}
  finally{$('shareApply').disabled=false;}
});
// Coordinator-bound invitations. Keep the one-time code in the visible panel only.
const inviteScopeLabels={qwen:'Qwen planning and writing',studio:'Bambu Studio slicing',inventory:'Hardware and software inventory'};
const inviteChecks=Object.keys(inviteScopeLabels);
const inviteView={generation:0,timer:null,pending:false,members:'',expires:0,prior:new Set()};

function inviteSummary(scopes){
  const labels=inviteChecks.filter(k=>scopes?.includes(k)).map(k=>inviteScopeLabels[k]);
  return labels.length ? ['Basic activity',...labels].join(' · ') : 'Basic activity only';
}
function syncInvitation(){
  const freeze=inviteView.pending || inviteView.expires>0;
  $('inviteIssue').disabled=freeze;
  $('inviteLegacy').disabled=freeze;
  $('inviteUsb').disabled=freeze;
  $('inviteCancel').disabled=inviteView.pending;
  $('invitePin').disabled=inviteView.pending;
  for(const b of $('inviteMembers').querySelectorAll?.('button')||[])b.disabled=inviteView.pending;
}
function clearInvitation(message=''){
  inviteView.generation++;
  if(inviteView.timer!==null)clearTimeout(inviteView.timer);
  inviteView.timer=null;
  inviteView.expires=0;
  $('invitePin').value='';
  $('inviteCode').textContent='';
  $('inviteResult').textContent=message;
  syncInvitation();
}
function resetInvitation(){
  inviteView.prior.clear();
  $('inviteMembers').replaceChildren();
  inviteView.members='';
  clearInvitation();
}
function renderInvitations(s){
  const panel=$('invitePanel'), net=s.network;
  const enabled=location.protocol==='https:' && !s.demo && net?.transport==='tailscale' && Array.isArray(net.members);
  if(!enabled){
    if(!panel.hidden)resetInvitation();
    panel.hidden=true;
    return;
  }
  panel.hidden=false;
  $('inviteAddress').textContent=location.origin;
  const statuses={connected:'Coordinator connected to Tailscale. Check each agent separately.',
    offline:'Coordinator reports Tailscale offline. Check its private connection.',
    checking:'Checking Tailscale on the coordinator…'};
  $('inviteLink').textContent=statuses[net.state]||'Tailscale status unavailable on the coordinator.';
  if(inviteView.expires && Date.now()>=inviteView.expires)clearInvitation('Code expired. Request a new code.');
  const paired=inviteView.expires&&net.members.find(m=>!inviteView.prior.has(m.id));
  if(paired)clearInvitation('Device paired: '+(paired.hostname||paired.label)+'. Choose its display name in Device names.');
  const key=JSON.stringify({members:net.members,pending:net.pending||[]});
  if(key!==inviteView.members){
    inviteView.members=key;
    const list=$('inviteMembers');
    list.replaceChildren();
    if(!net.members.length)list.textContent='No paired devices yet.';
    for(const m of net.members){
      const row=document.createElement('div'), title=document.createElement('strong');
      row.className='node';
      title.textContent=m.label+(m.hostname&&m.hostname!==m.label?' · '+m.hostname:'');
      const permissions=document.createElement('p');
      permissions.textContent=m.legacy?'Legacy pairing · Check permissions on the device.':inviteSummary(m.scopes);
      const revoke=document.createElement('button');
      revoke.type='button'; revoke.className='secondary'; revoke.textContent='Revoke access';
      revoke.setAttribute('aria-label','Revoke access for '+m.label);
      revoke.addEventListener('click',()=>sendInvitation('revoke',m));
      row.append(title,permissions,revoke);
      const forget=document.createElement('button');
      forget.type='button';forget.className='secondary';forget.textContent='Forget permanently';
      forget.addEventListener('click',()=>sendInvitation('forget',m));
      row.append(forget);list.append(row);
    }
    for(const m of net.pending||[]){
      const row=document.createElement('div'),title=document.createElement('strong'),description=document.createElement('p');
      row.className='node';title.textContent='Previously paired: '+m.label;
      description.textContent=m.hostname+' · Reapprove the previous scoped access; local execution controls still apply.';
      const approve=document.createElement('button'),block=document.createElement('button');
      approve.type=block.type='button';approve.textContent='Approve reconnect';block.textContent='Forget permanently';
      approve.addEventListener('click',()=>sendInvitation('approve-reconnect',m));
      block.addEventListener('click',()=>sendInvitation('block-reconnect',m));
      row.append(title,description,approve,block);list.append(row);
    }
  }
  syncInvitation();
}
async function sendInvitation(action,member){
  if(inviteView.pending || $('invitePanel').hidden || !$('invitePanel').open ||
     !$('settingsPanel').open || $('workspace').hidden || document.hidden)return;
  const pin=$('invitePin').value;
  $('invitePin').value='';
  if(['invite','invite-legacy'].includes(action) && inviteView.expires)return;
  if(!/^[0-9]{4}$/.test(pin)){
    $('inviteResult').textContent='Enter your four-digit workspace PIN for this action.';
    $('invitePin').focus();return;
  }
  if(['revoke','forget','block-reconnect','approve-reconnect'].includes(action) && !confirm(action==='approve-reconnect'?'Reauthorize '+member.label+' with previously granted scopes?':'Remove access for '+member.label+'? Active work may be interrupted.'))return;
  const body={action:action==='invite'?'invite-pin':action==='invite-legacy'?'invite-scan':action,pin};
  if(['revoke','forget'].includes(action))body.id=member.id;
  if(['approve-reconnect','block-reconnect'].includes(action))body.request=member.request;
  if(action==='approve-reconnect')body.reuseName=true;
  inviteView.pending=true;
  clearInvitation('Contacting coordinator…');
  const generation=inviteView.generation, started=Date.now(), prior=new Set((JSON.parse(inviteView.members||'{}').members||[]).map(m=>m.id));
  try{
    const result=await api('/api/cloud/enrollment',body);
    if(generation!==inviteView.generation || $('workspace').hidden || document.hidden ||
       !$('invitePanel').open || !$('settingsPanel').open)return;
    if(action==='invite-usb'){
      if(typeof result.ticket!=='string'||!/^[A-F0-9]{64}$/.test(result.ticket)||!Number.isInteger(result.expiresAt))throw Error();
      const url=URL.createObjectURL(new Blob([JSON.stringify({schema:1,origin:location.origin,ticket:result.ticket,expiresAt:result.expiresAt})],{type:'application/json'}));
      const a=document.createElement('a');a.href=url;a.download='MyAICloud-Setup.json';a.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
      $('inviteResult').textContent='Setup file created. Save to the intended USB; expires in 30 minutes and can be used once.';
    }else if(['invite','invite-legacy'].includes(action)){
      if(typeof result.code!=='string'||!(/^[0-9]{6}$/.test(result.code)||/^[A-F0-9]{12}$/.test(result.code))||
         !Number.isInteger(result.expiresIn)||result.expiresIn<1||result.expiresIn>300)throw Error();
      const expires=started+result.expiresIn*1000;
      if(expires<=Date.now()){clearInvitation('Code expired. Request a new code.');return;}
      inviteView.prior=prior;
      inviteView.expires=expires;
      $('inviteCode').textContent=result.code;
      $('inviteResult').textContent='Enter this code on the new device by '+new Date(expires).toLocaleTimeString()+'. Keep it private.';
      inviteView.timer=setTimeout(()=>clearInvitation('Code expired. Request a new code.'),expires-Date.now());
    }else{
      if(result.ok!==true)throw Error();
      $('inviteResult').textContent=action==='cancel'?'Pending invitation cancelled.':'Device access revoked.';
      if(action!=='cancel')await attempt(refresh);
    }
  }catch{
    if(generation===inviteView.generation)
      clearInvitation('Action unconfirmed. Check the PIN and connection, then refresh device status.');
  }finally{
    inviteView.pending=false;syncInvitation();
  }
}
$('inviteIssue').addEventListener('click',()=>sendInvitation('invite'));
$('inviteLegacy').addEventListener('click',()=>sendInvitation('invite-legacy'));
$('inviteUsb').addEventListener('click',()=>sendInvitation('invite-usb'));
$('inviteCancel').addEventListener('click',()=>sendInvitation('cancel'));
$('invitePanel').addEventListener('toggle',()=>{if(!$('invitePanel').open)clearInvitation();});
document.addEventListener?.('visibilitychange',()=>{if(document.hidden)clearInvitation();});
globalThis.addEventListener?.('pagehide',()=>clearInvitation());
