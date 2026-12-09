'use strict';
const $ = id => document.getElementById(id);
let csrf = '', schema = null, review = null, jobId = null, inflight = false;
const notice = (message, error = false) => { $('notice').textContent = message; $('notice').classList.toggle('error', error); };
const invalidate = () => { review = null; $('reviewPanel').hidden = true; $('approval').checked = false; $('generate').disabled = true; };
async function api(path, data) {
  const response = await fetch(path, { method: data === undefined ? 'GET' : 'POST', credentials: 'same-origin', cache: 'no-store',
    headers: data === undefined ? {} : { 'Content-Type': 'application/json', 'X-FlashHook-CSRF': csrf },
    body: data === undefined ? undefined : JSON.stringify(data), redirect: 'error' });
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401 && path !== '/api/unlock') { invalidate(); $('manager').hidden = true; $('unlockPanel').hidden = false; }
    throw new Error(result.error || 'The bridge request failed.');
  }
  return result;
}
async function task(work) {
  if (inflight) return;
  inflight = true;
  const buttons = [...document.querySelectorAll('button')];
  const states = buttons.map(b => b.disabled);
  buttons.forEach(b => { b.disabled = true; });
  try { await work(); } catch (e) { notice(e.message || 'Cannot reach the local bridge.', true); }
  finally { buttons.forEach((b, i) => { b.disabled = states[i]; }); inflight = false; updateButtons(); }
}
function updateButtons() {
  $('draftButton').disabled = !$('qwenBadge').classList.contains('ready');
  $('prepare').disabled = !schema;
  $('useDraft').disabled = !schema || schema.properties?.prompt?.type !== 'string';
  $('generate').disabled = !review || !$('approval').checked;
}
async function health() {
  invalidate(); schema = null; updateButtons();
  notice('Checking local engines and the installed Shapecast schema…');
  const result = await api('/api/health', {});
  for (const [engine, prefix] of [['ollama', 'qwen'], ['shapecast', 'shape']]) {
    $(prefix + 'Badge').textContent = result[engine].ready ? 'Ready' : 'Needs attention';
    $(prefix + 'Badge').classList.toggle('ready', result[engine].ready);
    $(prefix + 'State').textContent = result[engine].diagnostic;
  }
  schema = result.generationEnabled ? result.shapecast.schema : null;
  $('schema').textContent = schema ? JSON.stringify(schema, null, 2) : 'No validated schema. ' + result.shapecast.diagnostic;
  $('generationState').textContent = schema ? 'Live request schema validated. Fill the request, then review it before approval.' : 'Submission disabled: ' + result.shapecast.diagnostic;
  $('assetState').textContent = result.assetDiagnostic;
  notice('Engine check complete. Status reflects this check; generation revalidates the live schema.');
}
$('unlockForm').addEventListener('submit', e => { e.preventDefault(); task(async () => {
  const passphrase = $('passphrase').value; $('passphrase').value = '';
  const result = await api('/api/unlock', { passphrase }); csrf = result.csrf;
  $('unlockPanel').hidden = true; $('manager').hidden = false; await health();
}); });
$('tokenForm').addEventListener('submit', e => { e.preventDefault(); task(async () => {
  invalidate(); const token = $('token').value; $('token').value = '';
  await api('/api/credentials', { token }); await health();
}); });
$('forget').addEventListener('click', () => task(async () => { invalidate(); $('token').value = ''; await api('/api/credentials', { token: '' }); await health(); }));
$('refresh').addEventListener('click', () => task(health));
$('lock').addEventListener('click', () => task(async () => {
  await api('/api/lock', {}); location.reload();
}));
$('draftForm').addEventListener('submit', e => { e.preventDefault(); task(async () => {
  invalidate(); notice('Qwen is drafting on your local hardware. This can take up to two minutes…');
  const result = await api('/api/draft', { brief: $('brief').value }); $('draft').value = result.draft;
  notice('Draft ready. Edit it, add it to the validated request, and review before generating.');
}); });
$('useDraft').addEventListener('click', () => {
  try {
    invalidate(); const payload = JSON.parse($('payload').value);
    if (!payload || Array.isArray(payload) || typeof payload !== 'object') throw new Error('Request must be a JSON object.');
    payload.prompt = $('draft').value; $('payload').value = JSON.stringify(payload, null, 2);
    notice('Prompt copied. Fill any other required fields, then validate the request.');
  } catch (e) { notice(e.message, true); }
});
for (const id of ['payload', 'draft', 'brief', 'token']) $(id).addEventListener('input', invalidate);
$('prepare').addEventListener('click', () => task(async () => {
  invalidate(); const editorSnapshot = $('payload').value;
  const result = await api('/api/prepare', { payload: JSON.parse(editorSnapshot) });
  if ($('payload').value !== editorSnapshot) throw new Error('Request changed while validation was running. Validate the updated request again.');
  review = result; $('reviewPayload').textContent = JSON.stringify(result.payload, null, 2);
  $('destination').textContent = result.destination + ' · schema ' + result.schemaHash.slice(0, 12);
  $('reviewPanel').hidden = false; $('reviewPanel').scrollIntoView({ behavior: 'smooth', block: 'start' });
  notice('Request validated. Review the exact JSON below and approve it to generate.');
}));
$('approval').addEventListener('change', updateButtons);
$('cancelReview').addEventListener('click', invalidate);
$('generate').addEventListener('click', () => task(async () => {
  if (!review || !$('approval').checked) return;
  const reviewId = review.reviewId; invalidate(); $('checkJob').hidden = true; jobId = null;
  $('jobState').textContent = 'Sending one approved request. If the connection fails, inspect Shapecast before trying again.';
  try {
    const result = await api('/api/generate', { reviewId, approved: true }); jobId = result.jobId || null;
    $('jobState').textContent = jobId ? 'Accepted by Shapecast · job ' + jobId : result.diagnostic;
    $('checkJob').hidden = !jobId || !result.monitorAvailable;
    notice('Request accepted. Use Shapecast to inspect and export the result.');
  } catch (e) {
    $('jobState').textContent = 'Submission was not confirmed. Inspect Shapecast before preparing another request; no automatic retry was made.'; throw e;
  }
}));
$('checkJob').addEventListener('click', () => task(async () => {
  const result = await api('/api/job', { jobId }); $('jobState').textContent = 'Job ' + result.jobId + ' · ' + result.status + '. ' + result.diagnostic;
}));
task(async () => {
  const result = await api('/api/session'); csrf = result.csrf;
  $('unlockPanel').hidden = result.authorized; $('manager').hidden = !result.authorized;
  if (result.authorized) await health(); else notice('Bridge connected. Unlock to check your local engines.');
});
