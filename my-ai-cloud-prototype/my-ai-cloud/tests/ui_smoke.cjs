// Tests frontend state transitions without a browser or visual rendering.
// Run against the explicitly synthetic preview_demo.py server only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');

class Element {
  constructor(id = '') { this.id = id; this.value = ''; this.textContent = ''; this.hidden = false; this.disabled = false; this.checked = false; this.children = []; this.handlers = {}; this.classList = { toggle() {} }; }
  setAttribute(name, value) { this[name] = value; }
  addEventListener(event, callback) { this.handlers[event] = callback; }
  replaceChildren(...children) { this.children = children; }
  append(child) { this.children.push(child); if (['assetNode', 'textNode'].includes(this.id) && !this.value) this.value = child.value; }
  click() { this.clicked = true; }
  focus() { this.focused = true; }
  scrollIntoView() { this.scrolledIntoView = true; }
  fire(event) { assert.ok(this.handlers[event], `Missing ${event} handler on ${this.id}`); this.handlers[event]({ preventDefault() {} }); }
}

test('frontend plans, reviews, runs both lanes, and joins a synthetic project', { timeout: 40000 }, async () => {
  const elements = new Map();
  const element = id => { if (!elements.has(id)) elements.set(id, new Element(id)); return elements.get(id); };
  const intervals = [];
  let cookie = '', createCalls = 0, downloadedBlob = null;
  const file = (text, name='flash-hook-studio3d-brief.txt') => { const bytes = new TextEncoder().encode(text); return {name, size:bytes.byteLength, arrayBuffer:async()=>bytes.buffer}; };
  const origin = 'http://127.0.0.1:47842';
  const fetchWithCookie = async (route, options = {}) => {
    if (route === '/api/cloud/create') createCalls++;
    const headers = { ...options.headers, ...(cookie ? { Cookie: cookie } : {}) };
    if (options.method === 'POST') headers.Origin = origin;
    const response = await fetch(origin + route, { ...options, headers });
    const setCookie = response.headers.get('set-cookie'); if (setCookie) cookie = setCookie.split(';')[0];
    return response;
  };
  const context = vm.createContext({ document: { getElementById: element, createElement: () => new Element() },
    TextDecoder, Blob, URL: {createObjectURL(blob) { downloadedBlob = blob; return 'blob:synthetic'; }, revokeObjectURL() {}}, setTimeout,
    fetch: fetchWithCookie, location: { reload() {} }, Date, console,
    setInterval: (fn, ms) => { const handle = setInterval(fn, ms); intervals.push(handle); return handle; } });
  const until = async (predicate, label, timeout = 25000) => {
    const end = Date.now() + timeout;
    while (Date.now() < end) { if (predicate()) return; await new Promise(resolve => setTimeout(resolve, 30)); }
    throw new Error(label + ': ' + element('notice').textContent);
  };
  try {
    vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'web', 'app.js'), 'utf8'), context);
    await until(() => element('notice').textContent.includes('Unlock'), 'session bootstrap');
    element('passphrase').value = 'synthetic-demo-only-123'; element('unlockForm').fire('submit');
    await until(() => element('assetNode').children.length > 0, 'node selector population');
    await until(() => !element('composer').hidden && element('detail').hidden, 'new project view');
    element('newProject').fire('click');
    assert.equal(element('brief').focused, true, 'New must move focus to the project brief');
    assert.equal(element('brief').scrolledIntoView, true, 'New must bring the brief into view on phones');
    assert.match(element('notice').textContent, /New project ready/);
    assert.equal(createCalls, 0, 'Opening a new project must not submit work');
    // This fixture exercises the existing manual-reference workflow.
    element('automaticReference').checked = false;
    element('checkNodes').fire('click');
    await until(() => element('notice').textContent.includes('Worker checks complete'), 'read-only worker checks');
    assert.equal(element('demo').hidden, false, 'Demo must be labeled');
    const imported = '3D Studio brief\n\nGoal\nCreate a lighthouse prop and a scene introduction.\n\nCreator notes only.';
    const picker = element('briefFile');
    picker.files = [file(imported)]; picker.fire('change');
    await until(() => element('brief').value === imported, 'local brief import');
    assert.equal(createCalls, 0, 'Import must not submit a plan');
    picker.files = [file('Replacement')]; picker.fire('change');
    await until(() => element('notice').textContent.includes('Existing text was preserved'), 'non-destructive import');
    assert.equal(element('brief').value, imported);
    element('brief').value = '';
    picker.files = [file('x'.repeat(4001))]; picker.fire('change');
    await until(() => element('notice').textContent.includes('4,000 characters'), 'oversized brief rejected');
    assert.equal(element('brief').value, '');
    picker.files = [file('not plain text', 'file.html')]; picker.fire('change');
    await until(() => element('notice').textContent.includes('UTF-8 .txt'), 'wrong file type rejected');
    picker.files = [file('bad\u0000text')]; picker.fire('change');
    await until(() => element('notice').textContent.includes('nonempty plain-text'), 'binary content rejected');
    picker.files = [file(imported)]; picker.fire('change');
    await until(() => element('brief').value === imported, 'valid import restored');
    assert.equal(createCalls, 0);
    element('constraints').value = 'Copper roof, no lettering.';
    element('projectForm').fire('submit');
    await until(() => element('workflowState').textContent === 'awaiting review', 'Qwen plan');
    assert.equal(createCalls, 1, 'Planning is explicit');
    assert.equal(element('exportResult').disabled, true);
    assert.equal(element('composer').hidden, true);
    assert.equal(element('stageQueue')['aria-current'], 'step');
    assert.match(element('writingTask').textContent, /scene introduction/);
    element('payload').value = '{}'; element('prepare').fire('click');
    await until(() => !element('reviewPanel').hidden, 'review panel');
    assert.match(element('reviewPayload').textContent, /Copper roof, no lettering/);
    assert.equal(element('start').disabled, true, 'No implicit generation approval');
    assert.equal(element('stageReview')['aria-current'], 'step');
    const originalReview = vm.runInContext('reviewing', context);
    element('payload').value = '{"unexpected":true}'; element('payload').fire('input');
    element('approval').checked = true; element('approval').fire('change');
    assert.equal(element('start').disabled, true, 'Editing invalidates approval');
    element('payload').value = '{}'; element('prepare').fire('click');
    await until(() => !element('reviewPanel').hidden && !element('approval').checked && vm.runInContext('reviewing', context) !== originalReview, 'fresh review');
    element('approval').checked = true; element('approval').fire('change');
    assert.equal(element('start').disabled, false);
    element('start').fire('click');
    await until(() => ['running', 'submitted'].includes(element('assetState').textContent) && element('writingState').textContent === 'running', 'both lanes active');
    await until(() => !element('joined').hidden, 'dependency join');
    assert.match(element('writingOutput').textContent, /evening tide/);
    assert.match(element('joinedText').textContent, /job_1/);
    assert.equal(element('workflowState').textContent, 'completed');
    assert.equal(element('stageResult')['aria-current'], 'step');
    assert.equal(element('exportResult').disabled,false);
    element('exportResult').fire('click');
    await until(()=>downloadedBlob !== null,'local result download');
    const result=await downloadedBlob.text();
    assert.match(result,/SIMULATED FlashHook result/);
    assert.match(result,/job_1/);
    assert.match(result,/evening tide/);
    assert.match(result,/contains no model bytes/);
    assert.doesNotMatch(result,/ticket|schemaHash|synthetic-demo-token/);
    element('newProject').fire('click');
    assert.equal(element('composer').hidden, false);
    assert.equal(element('detail').hidden, true);
    await new Promise(resolve => setTimeout(resolve, 2300));
    assert.equal(element('composer').hidden, false, 'Polling must not replace the new-project composer');
    element('workflowList').children[0].fire('click');
    assert.equal(element('composer').hidden, true);
    assert.equal(element('joined').hidden, false);
  } finally { intervals.forEach(clearInterval); }
});
