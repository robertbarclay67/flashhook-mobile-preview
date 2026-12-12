'use strict';
const $ = id => document.getElementById(id);
let csrf = '', selected = null, snapshot = null, reviewing = null, dirty = false, polling = false, populated = false;
const say = (message, error = false) => { $('notice').textContent = message; $('notice').classList.toggle('error', error); };
async function api(route, data = {}) {
  const response = await fetch(route, { method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
    headers: { 'Content-Type': 'application/json', 'X-FlashHook-CSRF': csrf }, body: JSON.stringify(data) });
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401) { $('workspace').hidden = true; $('unlock').hidden = false; }
    throw new Error(result.error || 'Coordinator request failed.');
  }
  return result;
}
async function attempt(work) { try { await work(); } catch (error) { say(error.message || 'Coordinator is unavailable.', true); } }
function button(label, action, active = false) {
  const b = document.createElement('button'); b.type = 'button'; b.className = 'workflow' + (active ? ' active' : ''); b.textContent = label; b.addEventListener('click', action); return b;
}
function formatTime(value) { return value ? new Date(value * 1000).toLocaleTimeString() : '—'; }
function render() {
  const w = snapshot.workflows.find(item => item.id === selected);
  $('detail').hidden = !w;
  $('workflowList').replaceChildren();
  for (const item of snapshot.workflows) {
    const b = button(item.brief.slice(0, 80), () => { selected = item.id; reviewing = null; dirty = false; $('payload').value = JSON.stringify(item.requestSettings || {}, null, 2); $('schema').textContent = 'Not checked in this view.'; render(); }, item.id === selected);
    const state = document.createElement('small'); state.textContent = item.state.replaceAll('_', ' '); b.append(state); $('workflowList').append(b);
  }
  if (!snapshot.workflows.length) $('workflowList').textContent = 'No projects yet.';
  if (!w) return;
  $('projectTitle').textContent = w.brief.slice(0, 140);
  $('workflowState').textContent = w.state.replaceAll('_', ' ');
  $('summary').textContent = w.plan?.summary || 'Qwen is preparing a bounded two-task plan.';
  $('workflowDiagnostic').hidden = !w.diagnostic; $('workflowDiagnostic').textContent = w.diagnostic || '';
  for (const [key, prefix] of [['asset', 'asset'], ['writing', 'writing']]) {
    const task = w.tasks[key]; $(prefix + 'State').textContent = task.state.replaceAll('_', ' ');
    $(prefix + 'Destination').textContent = snapshot.nodes.find(n => n.id === task.nodeId)?.label || task.nodeId;
    $(prefix + 'Timing').textContent = 'Started ' + formatTime(task.started) + (task.finished ? ' · finished ' + formatTime(task.finished) : '');
  }
  $('assetDiagnostic').textContent = w.tasks.asset.diagnostic || 'Waiting for validation and explicit approval.';
  const reservation = snapshot.reservations?.find(item => item.workflowId === w.id);
  $('assetQueue').textContent = w.resumeRequired ? 'Queued settings restored. Review again in this session to resume.' :
    w.tasks.asset.queuePosition ? 'Queue position ' + w.tasks.asset.queuePosition + ' on the selected GPU worker.' :
    reservation ? 'GPU slot reserved for this project · ' + reservation.phase.replaceAll('_', ' ') : '';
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
    $('reviewDestination').textContent = 'Worker ' + w.tasks.asset.nodeId + ' · POST /v1/jobs · schema ' + review.schemaHash.slice(0, 12) + ' · expires ' + formatTime(review.expires);
  }
  $('start').disabled = !review || dirty || !$('approval').checked || review.expires <= Date.now() / 1000;
  $('joined').hidden = !w.result;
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
    if (!selected && snapshot.workflows.length) { selected = snapshot.workflows[0].id; $('payload').value = JSON.stringify(snapshot.workflows[0].requestSettings || {}, null, 2); }
    if (snapshot.schedulerError) say(snapshot.schedulerError, true);
    render();
  } finally { polling = false; }
}
$('unlockForm').addEventListener('submit', event => { event.preventDefault(); attempt(async () => {
  const passphrase = $('passphrase').value; $('passphrase').value = '';
  const result = await api('/api/unlock', { passphrase }); csrf = result.csrf;
  $('unlock').hidden = true; $('workspace').hidden = false; await refresh(); say('Coordinator unlocked. Select workers and ask Qwen to plan your project.');
}); });
$('lock').addEventListener('click', () => attempt(async () => { await api('/api/lock'); location.reload(); }));
$('checkNodes').addEventListener('click', () => attempt(async () => {
  $('checkNodes').disabled = true; say('Checking enrolled workers and their actual engines…');
  try {
    const result = await api('/api/cloud/nodes'); $('nodeList').replaceChildren();
    for (const n of result.nodes) { const card = document.createElement('div'); card.className = 'node'; const name = document.createElement('strong'); name.textContent = n.label; card.append(name);
      const content = document.createElement('span'); content.textContent = Object.entries(n.capabilities).map(([cap, status]) => cap + ': ' + (status.ready ? 'ready' : status.diagnostic)).join(' · ') || n.diagnostic; card.append(content); $('nodeList').append(card); }
    say('Worker checks complete. No generation was submitted.');
  } finally { $('checkNodes').disabled = false; }
}));
$('projectForm').addEventListener('submit', event => { event.preventDefault(); attempt(async () => {
  $('planButton').disabled = true;
  try { const result = await api('/api/cloud/create', { brief: $('brief').value, constraints: $('constraints').value, assetNode: $('assetNode').value, textNode: $('textNode').value }); selected = result.workflowId; reviewing = null; dirty = false; $('payload').value = '{}'; await refresh(); say('Qwen is planning. You can track progress on the workflow board.'); }
  finally { $('planButton').disabled = false; }
}); });
$('getSchema').addEventListener('click', () => attempt(async () => { say('Reading the selected worker’s installed contract…'); const result = await api('/api/cloud/schema', { workflowId: selected }); $('schema').textContent = JSON.stringify(result.schema, null, 2); say('Live schema received. Use only its supported settings.'); }));
$('payload').addEventListener('input', () => { dirty = true; $('approval').checked = false; $('start').disabled = true; });
$('prepare').addEventListener('click', () => attempt(async () => { const payload = JSON.parse($('payload').value); await api('/api/cloud/prepare', { workflowId: selected, payload }); $('approval').checked = false; await refresh(); say('Request queued. Validation and review will appear when this worker has a free GPU slot.'); }));
$('approval').addEventListener('change', render);
$('start').addEventListener('click', () => attempt(async () => {
  const w = snapshot.workflows.find(item => item.id === selected); if (!w?.review || dirty || !$('approval').checked) return;
  $('start').disabled = true; await api('/api/cloud/start', { workflowId: selected, reviewId: w.review.id, approved: true });
  $('approval').checked = false; await refresh(); say('Both tasks approved and queued. Watch each lane for dispatch, progress or a required action.');
}));
$('reconcile').addEventListener('click', () => attempt(async () => { await api('/api/cloud/reconcile', { workflowId: selected }); say('Checking the worker’s existing dispatch record. No generation is being resubmitted.'); }));
$('cancel').addEventListener('click', () => attempt(async () => { await api('/api/cloud/cancel', { workflowId: selected }); await refresh(); }));
attempt(async () => {
  const response = await fetch('/api/session', { credentials: 'same-origin', cache: 'no-store', redirect: 'error' }); if (!response.ok) throw new Error('Cannot initialize a local session.');
  const result = await response.json(); csrf = result.csrf; $('unlock').hidden = result.authorized; $('workspace').hidden = !result.authorized;
  if (result.authorized) await refresh(); say(result.authorized ? 'Coordinator connected. Existing projects restored.' : 'Coordinator connected. Unlock to view your projects.');
});
setInterval(() => attempt(refresh), 2000);
