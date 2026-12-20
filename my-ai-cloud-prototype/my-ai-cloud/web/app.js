'use strict';
const $ = id => document.getElementById(id);
let csrf = '', selected = null, snapshot = null, reviewing = null, dirty = false, polling = false, populated = false, creating = false;
let lastListKey = '', importSequence = 0, checkingWorkflow = null, retryingWorkflow = null;
const assetActionErrors = new Map();
const say = (message, error = false) => { $('notice').textContent = message; $('notice').classList.toggle('error', error); };
async function api(route, data = {}) {
  const response = await fetch(route, { method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
    headers: { 'Content-Type': 'application/json', 'X-FlashHook-CSRF': csrf }, body: JSON.stringify(data) });
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401) { clearModel(); importSequence++; $('workspace').hidden = true; $('unlock').hidden = false; }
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
  $('automaticReference').checked = item.requestSettings?.concept_auto === true;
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
    retrying: [3, 'The 3D asset is being retried automatically. Existing writing is kept.'],
    completed: [4, 'Both tasks completed. Open the model preview when it is ready below.'],
    cancelled: [-1, 'Project cancelled. Inspect any previously dispatched job in Shapecast.'],
    needs_attention: [-1, 'Action required. Check the task diagnostics; uncertain submissions must not be repeated.']
  };
  let [current, hint] = guide[w.state] || [-1, 'Check the workflow and task status below.'];
  if(w.assetOnlyRetry && w.state === 'awaiting_approval') hint = 'Inspect and approve the new 3D asset request. Existing writing will be kept.';
  if(w.assetOnlyRetry && w.state === 'queued') hint = 'The approved 3D asset retry is queued. Existing writing is kept.';
  if(w.assetOnlyRetry && w.state === 'running') hint = 'Track the 3D asset retry below. Existing writing is kept.';
  if(w.autoRetry?.phase === 'waiting') hint = 'Another 3D asset attempt is scheduled ('+(w.autoRetry.attempt+1)+' of '+w.autoRetry.limit+'). Existing writing is kept.';
  if(w.autoRetry?.phase === 'preparing') hint = 'Preparing automatic 3D asset attempt '+w.autoRetry.attempt+' of '+w.autoRetry.limit+'.';
  if(w.autoRetry?.phase === 'exhausted') hint = 'Automatic 3D asset attempts are exhausted. Check the failure details and recovery options below.';
  if (w.review?.otherSession) hint = 'The active review belongs to another browser session. No approval is available here.';
  else if (w.resumeRequired) hint = 'Pending request restored. Queue it for fresh validation and session review.';
  else if (w.tasks.asset.state === 'awaiting_selection') hint = 'Reference images are ready. Continue with the first reference below.';
  else if (w.state === 'awaiting_approval' && dirty) hint = 'Request settings changed. Queue a new review before approving.';
  for (const [index, id] of stages.entries()) {
    const step = $(id);
    step.classList.toggle('current', index === current);
    step.classList.toggle('done', current >= 0 && index < current);
    step.setAttribute('aria-current', index === current ? 'step' : 'false');
  }
  $('stageHint').textContent = hint;
}
function render() {
  const w = snapshot.workflows.find(item => item.id === selected);
  $('detail').hidden = !w; $('composer').hidden = !!w;
  const listKey = JSON.stringify([selected, snapshot.workflows.map(item => [item.id, item.brief, item.state])]);
  if (listKey !== lastListKey) {
  $('workflowList').replaceChildren();
  for (const item of snapshot.workflows) {
    const b = button(item.brief.slice(0, 80), () => { const latest = snapshot.workflows.find(candidate => candidate.id === item.id); if (latest) selectWorkflow(latest); }, item.id === selected);
    const state = document.createElement('small'); state.textContent = item.state.replaceAll('_', ' '); b.append(state); $('workflowList').append(b);
  }
  if (!snapshot.workflows.length) $('workflowList').textContent = 'No projects yet.';
  lastListKey = listKey;
  }
  updateModel(w);
  if (!w) return;
  $('projectTitle').textContent = w.brief.slice(0, 140);
  $('workflowState').textContent = w.state.replaceAll('_', ' ');
  $('summary').textContent = w.plan?.summary || (w.state === 'planning' ? 'Qwen is preparing a two-task plan.' : 'No completed plan available.');
  const retry = w.autoRetry, silentRetry = retry && (['waiting','preparing'].includes(retry.phase) || (retry.attempt>1 && retry.phase==='running'));
  $('workflowDiagnostic').hidden = !w.diagnostic; $('workflowDiagnostic').textContent = w.diagnostic || '';
  for (const [key, prefix] of [['asset', 'asset'], ['writing', 'writing']]) {
    const task = w.tasks[key]; $(prefix + 'State').textContent = key==='asset' && silentRetry ? 'retrying' : task.state.replaceAll('_', ' ');
    $(prefix + 'Destination').textContent = snapshot.nodes.find(n => n.id === task.nodeId)?.label || task.nodeId;
    $(prefix + 'Timing').textContent = 'Started ' + formatTime(task.started) + (task.finished ? ' · finished ' + formatTime(task.finished) : '');
  }
  $('assetDiagnostic').textContent = silentRetry ?
    'Working on the 3D asset automatically. Attempt '+(retry.phase==='waiting'?retry.attempt+1:retry.attempt)+' of '+retry.limit+'.' :
    w.tasks.asset.diagnostic || (w.tasks.asset.state === 'completed' ? 'Worker reported completion.' : '');
  const reservation = snapshot.reservations?.find(item => item.workflowId === w.id);
  $('assetQueue').textContent = w.resumeRequired ? 'Queued settings restored. Review again in this session to resume.' :
    w.tasks.asset.queuePosition ? 'Queue position ' + w.tasks.asset.queuePosition + ' on the selected GPU worker.' :
    reservation ? 'GPU slot reserved for this project · ' + reservation.phase.replaceAll('_', ' ') : '';
  $('assetJob').textContent = w.tasks.asset.jobId ? 'Job ' + w.tasks.asset.jobId : '';
  $('writingTask').textContent = w.plan?.writingTask || '';
  $('writingOutput').textContent = w.tasks.writing.output || w.tasks.writing.diagnostic || 'Writing starts after approval; it does not wait for the GPU job to finish.';
  const asset = w.tasks.asset, checking = checkingWorkflow === w.id || asset.checkState === 'checking';
  $('reconcile').disabled = !w.dispatchId || checking;
  $('reconcile').textContent = checking ? 'Checking existing job…' : 'Check existing job record';
  $('continueAsset').hidden = asset.state !== 'awaiting_selection' || w.requestSettings?.concept_auto !== true;
  $('continueAsset').disabled = checking;
  $('assetCheckStatus').textContent = checking ? 'Checking the existing Shapecast job. No new generation is being submitted.' : assetActionErrors.get(w.id) ||
    (asset.checkDiagnostic || '') + (asset.lastChecked ? ' Checked ' + formatTime(asset.lastChecked) + '.' : '');
  const failure = asset.failure || w.assetAttempts?.[w.assetAttempts.length - 1]?.asset.failure;
  $('assetFailureSummary').textContent = asset.failure ? 'Failure details' : 'Previous failure details';
  $('assetFailureDetails').hidden = !failure || !!silentRetry;
  $('assetFailureText').textContent = failure ? [asset.failure ? 'Current attempt' : 'Previous attempt', failure.summary, 'Reason: ' + failure.code,
    failure.engineExitCode !== undefined ? 'Engine exit: ' + failure.engineExitCode : '',
    failure.offlineModeReported ? 'Offline mode was reported during model loading.' : '',
    'Diagnostic reference: ' + failure.reference].filter(Boolean).join('\n') : '';
  $('retryAsset').hidden = asset.state !== 'failed' || !!silentRetry;
  $('retryAsset').disabled = !w.dispatchId || !asset.jobId || asset.retryBlocked === true || checking || retryingWorkflow === w.id;
  $('retryAsset').textContent = retryingWorkflow === w.id ? 'Verifying failed job…' : 'Review 3D asset retry';
  $('assetRecoveryHint').textContent = silentRetry ? '' : asset.state === 'failed' ?
    (retry?.phase === 'exhausted' ? 'Automatic attempts are exhausted. ' : '') +
    (w.tasks.writing.state === 'completed' ? 'Your completed writing is saved. ' : '') +
    (asset.retryBlocked ? 'Check the existing job record successfully before reviewing a retry.' : 'A retry checks the failed job and opens a fresh approval for the 3D asset only.') :
    ['uncertain','unknown'].includes(asset.state) ? 'Submission is unresolved. Check the existing record before any new generation.' :
    asset.state === 'awaiting_selection' ? (asset.referenceError || 'Continue the existing 3D asset with its first generated reference. Your writing stays saved.') : '';
  const waiting = ['queued_for_capacity', 'preparing'].includes(w.state);
  $('preparePanel').hidden = !!silentRetry || !['awaiting_review', 'awaiting_approval', 'preparing', 'queued_for_capacity', 'queued'].includes(w.state);
  $('prepare').disabled = waiting || w.state === 'queued';
  $('payload').disabled = waiting || w.state === 'queued';
  $('automaticReference').disabled = waiting || w.state === 'queued';
  const review = w.review && !w.review.otherSession && !silentRetry ? w.review : null;
  $('reviewPanel').hidden = !review;
  if (review) {
    if (reviewing !== review.id) { reviewing = review.id; dirty = false; $('approval').checked = false; }
    $('reviewPayload').textContent = JSON.stringify(review.payload, null, 2);
    $('reviewDestination').textContent = 'Worker ' + w.tasks.asset.nodeId + ' · POST /v1/jobs · schema ' + review.schemaHash.slice(0, 12) + ' · expires ' + formatTime(review.expires);
  }
  $('start').disabled = !review || dirty || !$('approval').checked || review.expires <= Date.now() / 1000;
  $('start').textContent = w.assetOnlyRetry ? 'Approve and retry 3D asset' : 'Approve and run both tasks';
  $('approvalText').textContent = w.assetOnlyRetry ?
    'I approve this exact 3D asset request with up to three automatic attempts after confirmed failures, plus GLB export and private preview storage. Existing writing will be kept.' :
    'I approve this exact Shapecast request with up to three automatic 3D asset attempts after confirmed failures, the Qwen writing task, and automatic GLB export and private preview storage.';
  showStage(w);
  $('joined').hidden = !w.result; $('exportResult').disabled = !resultText(w, snapshot.nodes, snapshot.demo);
  $('joinedText').textContent = w.result ? 'Both tasks completed for project ' + w.id + '. Asset job: ' + w.result.asset.jobId : '';
}
async function refresh() {
  if (polling || $('workspace').hidden) return;
  polling = true;
  try {
    snapshot = await api('/api/cloud/snapshot'); $('demo').hidden = !snapshot.demo;
    if (!populated) {
      for (const [id, capability] of [['assetNode', 'shapecast'], ['textNode', 'qwen']]) {
        $(id).replaceChildren();
        for (const n of snapshot.nodes.filter(node => node.capabilities.includes(capability))) { const option = document.createElement('option'); option.value = n.id; option.textContent = n.label; $(id).append(option); }
      }
      populated = true;
    }
    if (!creating && !selected && snapshot.workflows.length) { selected = snapshot.workflows[0].id; $('payload').value = JSON.stringify(snapshot.workflows[0].requestSettings || {}, null, 2); $('automaticReference').checked=snapshot.workflows[0].requestSettings?.concept_auto===true; }
    if (snapshot.schedulerError) say(snapshot.schedulerError, true);
    render();
  } finally { polling = false; }
}
// Model attachment is independent of generation and writing; no provider call.
let modelKey = null, modelSequence = 0, modelViewer = null, modelReady = false, modelChecking = false;
function clearModel() {
  modelSequence++; modelKey = null; modelReady = false;
  modelViewer?.dispose(); modelViewer = null;
  $('modelViewport').hidden = true; $('modelAttach').hidden = true;
  $('modelFile').value = ''; $('modelPanel').hidden = true;
  $('prepareModel').hidden = true;
  $('viewModel').disabled = true; $('downloadModel').disabled = true;
}
async function modelRequest(action, id, file = null) {
  const response = await fetch('/api/preview/' + action + '/' + id, {
    method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
    headers: {'Content-Type': file ? 'model/gltf-binary' : 'application/json', 'X-FlashHook-CSRF': csrf},
    body: file || '{}'
  });
  if (!response.ok) {
    if (response.status === 401) { clearModel(); $('workspace').hidden = true; $('unlock').hidden = false; }
    const result = await response.json(); throw new Error(result.error || 'Model request failed.');
  }
  return action === 'view' ? response.arrayBuffer() : response.json();
}
function modelInfo(info) {
  modelReady = info.attached;
  $('modelBadge').textContent = info.attached ? 'Model ready' : info.automatic ? (info.state === 'failed' ? 'Preview needs attention' : 'Preparing preview') : 'Preview available to prepare';
  $('modelStatus').textContent = info.attached ? 'Saved on this coordinator · ' + (info.bytes / 1048576).toFixed(1) + ' MiB. Open the preview on this device.' :
    info.automatic ? (info.state === 'failed' ? 'Preview needs attention. ' : 'Preparing the completed model for your phone. ') + (info.diagnostic || 'Export and private transfer run on the worker; keep this project open or return later.') : 'The job completed. Prepare its preview here, or attach a supported export below.';
  $('modelAttach').hidden = info.attached || info.automatic;
  $('prepareModel').hidden = info.attached || (info.automatic && info.state !== 'failed');
  $('prepareModel').textContent = info.automatic ? 'Retry preparing preview' : 'Prepare preview';
  $('viewModel').disabled = !info.attached; $('downloadModel').disabled = !info.attached;
}
function updateModel(w) {
  const key = !snapshot?.demo && w?.tasks.asset.state === 'completed' && w.tasks.asset.jobId ? w.id : null;
  if (key === modelKey) {
    if (key && !modelReady && !modelChecking) checkModel(key);
    return;
  }
  clearModel();
  if (!key) return;
  modelKey = key; $('modelPanel').hidden = false;
  $('modelBadge').textContent = 'Checking'; $('modelStatus').textContent = 'Checking for an attached model…';
  checkModel(key);
}
function checkModel(key) {
  const sequence = modelSequence; modelChecking = true;
  modelRequest('info',key).then(info=>{if(sequence===modelSequence)modelInfo(info);}).catch(e=>{
    if(sequence===modelSequence){$('modelStatus').textContent=e.message+' Refresh model status to retry.';$('modelAttach').hidden=true;}
  }).finally(()=>{modelChecking=false;});
}
$('prepareModel').addEventListener('click',()=>attempt(async()=>{
  if(!modelKey||modelReady)return;
  $('prepareModel').disabled=true;
  try{await modelRequest('prepare',modelKey);await refresh();say('Preparing the existing completed model. No generation was submitted.');}
  finally{$('prepareModel').disabled=false;}
}));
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
    modelViewer=viewer;$('modelStatus').textContent='Model displayed · preview rendering is not an independent mesh quality certification.';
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
$('unlockForm').addEventListener('submit', event => { event.preventDefault(); attempt(async () => {
  const passphrase = $('passphrase').value; $('passphrase').value = '';
  const result = await api('/api/unlock', { passphrase }); csrf = result.csrf;
  $('unlock').hidden = true; $('workspace').hidden = false; await refresh(); say('Coordinator unlocked. Select workers and ask Qwen to plan your project.');
}); });
$('newProject').addEventListener('click', () => {
  if (!snapshot) { say('The workspace is still loading. Try New again when it is connected.', true); return; }
  importSequence++; creating = true; selected = null; reviewing = null; dirty = false; $('approval').checked = false; render();
  $('automaticReference').checked = true;
  say('New project ready. Enter your project brief.');
  $('brief').focus({preventScroll:true});
  $('brief').scrollIntoView({block:'center'});
});
$('lock').addEventListener('click', () => attempt(async () => { importSequence++; clearModel(); await api('/api/lock'); location.reload(); }));
$('checkNodes').addEventListener('click', () => attempt(async () => {
  $('checkNodes').disabled = true; say('Checking enrolled workers and their actual engines…');
  try {
    const result = await api('/api/cloud/nodes'); $('nodeList').replaceChildren();
    for (const n of result.nodes) { const card = document.createElement('div'); card.className = 'node'; const name = document.createElement('strong'); name.textContent = n.label; card.append(name);
      const content = document.createElement('span'); content.textContent = Object.entries(n.capabilities).map(([cap, status]) => cap + ': ' + (status.ready ? 'ready' : status.diagnostic)).join(' · ') || n.diagnostic; card.append(content); $('nodeList').append(card); }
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
    '', 'ASSET STATUS', 'Worker reported job completion. View or download the GLB separately in the model preview card; this text receipt contains no model bytes or independent mesh validation.'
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
  importSequence++; $('planButton').disabled = true; $('newProject').disabled = true; $('briefFile').disabled = true;
  try { const result = await api('/api/cloud/create', { brief: $('brief').value, constraints: $('constraints').value, assetNode: $('assetNode').value, textNode: $('textNode').value }); creating = false; selected = result.workflowId; reviewing = null; dirty = false; $('approval').checked = false; $('payload').value = '{}'; $('schema').textContent = 'Not checked in this view.'; $('brief').value = ''; $('constraints').value = ''; await refresh(); say('Qwen is planning. You can track progress on the workflow board.'); }
  finally { $('planButton').disabled = false; $('newProject').disabled = false; $('briefFile').disabled = false; }
}); });
$('getSchema').addEventListener('click', () => attempt(async () => { say('Reading the selected worker’s installed contract…'); const result = await api('/api/cloud/schema', { workflowId: selected }); $('schema').textContent = JSON.stringify(result.schema, null, 2); say('Live schema received. Use only its supported settings.'); }));
$('payload').addEventListener('input', () => { dirty = true; $('approval').checked = false; $('start').disabled = true; if (snapshot) render(); });
$('automaticReference').addEventListener('change', () => { dirty = true; $('approval').checked = false; $('start').disabled = true; if(snapshot)render(); });
$('prepare').addEventListener('click', () => attempt(async () => {
  const payload = JSON.parse($('payload').value);
  if($('automaticReference').checked){
    if(payload.rig === true)throw new Error('Static phone previews do not support rigged models. Turn rig off in the request settings.');
    payload.concept_auto=true;payload.rig=false;
  }
  await api('/api/cloud/prepare', { workflowId: selected, payload }); $('approval').checked = false; await refresh(); say('Request queued. Validation and review will appear when this worker has a free GPU slot.');
}));
$('approval').addEventListener('change', render);
$('start').addEventListener('click', () => attempt(async () => {
  const w = snapshot.workflows.find(item => item.id === selected); if (!w?.review || w.review.otherSession || w.review.expires <= Date.now() / 1000 || dirty || !$('approval').checked) return;
  $('start').disabled = true; await api('/api/cloud/start', { workflowId: selected, reviewId: w.review.id, approved: true });
  $('approval').checked = false; await refresh(); say(w.assetOnlyRetry ? '3D asset retry approved and queued. Existing writing is kept.' : 'Both tasks approved and queued. Watch each lane for dispatch, progress or a required action.');
}));
$('reconcile').addEventListener('click', () => attempt(async () => {
  const id = selected; checkingWorkflow = id; assetActionErrors.delete(id); render();
  try { await api('/api/cloud/reconcile', { workflowId: id }); await refresh(); }
  catch(error) { assetActionErrors.set(id,error.message); throw error; }
  finally { checkingWorkflow = null; if(snapshot) render(); }
}));
$('continueAsset').addEventListener('click', () => attempt(async () => {
  $('continueAsset').disabled = true;
  await api('/api/cloud/continue-asset', {workflowId:selected, approved:true});
  await refresh(); say('Continuing the existing model with its first generated reference. Completed writing is kept.');
}));
$('retryAsset').addEventListener('click', () => attempt(async () => {
  const id = selected; retryingWorkflow = id; assetActionErrors.delete(id); render();
  try {
    await api('/api/cloud/retry-asset', {workflowId:id}); await refresh();
    say('Failed job verified. Review and approve a new 3D asset request; existing writing is kept.');
    if(selected === id) $('preparePanel').scrollIntoView({block:'start'});
  } catch(error) { assetActionErrors.set(id,error.message); throw error; }
  finally { retryingWorkflow = null; if(snapshot) render(); }
}));
$('cancel').addEventListener('click', () => attempt(async () => { await api('/api/cloud/cancel', { workflowId: selected }); await refresh(); }));
attempt(async () => {
  const response = await fetch('/api/session', { credentials: 'same-origin', cache: 'no-store', redirect: 'error' }); if (!response.ok) throw new Error('Cannot initialize a local session.');
  const result = await response.json(); csrf = result.csrf; $('unlock').hidden = result.authorized; $('workspace').hidden = !result.authorized;
  const pin = result.unlockMode === 'pin', credential = $('passphrase');
  $('credentialLabel').textContent = pin ? '4-digit PIN' : 'Session passphrase';
  $('unlockHelp').textContent = pin ? 'Enter the four-digit PIN from the coordinator setup.' : 'Enter the session passphrase from the coordinator launch window.';
  credential.minLength = pin ? 4 : 12; credential.maxLength = pin ? 4 : 256;
  credential.inputMode = pin ? 'numeric' : 'text'; credential.pattern = pin ? '[0-9]{4}' : '.{12,256}';
  if (result.authorized) await refresh(); say(result.authorized ? 'Coordinator connected. Existing projects restored.' : 'Coordinator connected. Unlock to view your projects.');
});
setInterval(() => attempt(refresh), 2000);
