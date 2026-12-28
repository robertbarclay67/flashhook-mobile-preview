// File choices are scoped to the unlocked session and the current dispatch.
// Polling never requests or chooses a file on the user's behalf.
window.PrintSource = (() => {
  const D = id => document.getElementById(id);
  let ctx = null;
  function clearChoices() {
    D('sourceChoices').replaceChildren();
    D('sourceStatus').textContent = '';
    D('batchAutoOptions').hidden = false;
    D('checkModels').disabled = false;
    D('batchPin').value = '';
  }
  function reset() {
    ctx = null;
    clearChoices();
    D('batchSources').hidden = D('jumpPrint').hidden = true;
    D('jumpPrint').textContent = 'Review print files';
  }
  function update(w) {
    const a = w.tasks.asset;
    const id = JSON.stringify([w.id, w.dispatchId, a.jobId, a.state]);
    if (ctx?.id === id) return;
    clearChoices();
    ctx = {id, workflowId:w.id, jobId:a.jobId};
    D('batchSources').hidden = a.state !== 'completed';
    D('jumpPrint').textContent = 'Review print files · ' + w.brief.slice(0,45);
    D('jumpPrint').hidden = false;
  }
  function sync() {
    D('batchPin').value = '';
    D('batchPin').dispatchEvent(new Event('input'));
  }
  function option(c, source) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'secondary';
    b.setAttribute('aria-pressed','false');
    const name = document.createElement('strong'), size = document.createElement('span');
    name.textContent = source.name;
    const n = source.sizeBytes;
    size.textContent = (n >= 1048576 ? (n / 1048576).toFixed(1)+' MiB' : Math.ceil(n/1024)+' KiB')
      +' · '+n.toLocaleString('en-US')+' bytes';
    b.append(name, size);
    b.onclick = () => {
      if (c !== ctx || c.loading) return;
      c.chosen = source.key;
      for (const btn of D('sourceChoices').children) btn.setAttribute('aria-pressed', String(btn === b));
      D('sourceStatus').textContent = source.name+' selected for these three files. Your project attachment stays unchanged.';
      sync();
    };
    return b;
  }
  async function check() {
    if (!ctx || ctx.loading || D('batchSources').hidden || D('workspace').hidden) return;
    const c = ctx = {id:ctx.id, workflowId:ctx.workflowId, jobId:ctx.jobId, checking:true, loading:true};
    clearChoices();
    D('checkModels').disabled = D('batchAutoOptions').hidden = true;
    D('batchAuto').checked = false;
    D('sourceStatus').textContent = 'Checking the completed job for available models…';
    sync();
    try {
      const {sources,attached} = await sliceApi({action:'batch-sources',workflowId:c.workflowId,jobId:c.jobId});
      if (ctx !== c || D('workspace').hidden) return;
      if (attached === true && sources?.length === 0) {
        c.attached = true;
        D('sourceStatus').textContent = 'This job already has an attached model. It will be used for all three files.';
        return;
      }
      if (attached !== false || !Array.isArray(sources) || !sources.length ||
          !sources.every(s => s && /^[a-f0-9]{64}$/.test(s.key) && typeof s.name === 'string' &&
            Number.isSafeInteger(s.sizeBytes) && s.sizeBytes > 0))
        throw new Error('No confirmed model. Check Shapecast files again.');
      D('sourceChoices').replaceChildren(...sources.map(s => option(c,s)));
      D('sourceStatus').textContent = 'Choose one model. Preparing the three files will not start slicing.';
    } catch (err) {
      if (ctx === c) D('sourceStatus').textContent = (err.message || 'Check Shapecast files again.').slice(0,300);
    } finally {
      if (ctx === c) {
        c.loading = D('checkModels').disabled = false;
        sync();
      }
    }
  }
  D('checkModels').addEventListener('click', check);
  D('jumpPrint').addEventListener('click', () => {
    if (!ctx) return;
    D('batchTitle').focus({preventScroll:true});
    D('batchPanel').scrollIntoView({block:'start'});
  });
  return {reset,update,blocked:()=>!!ctx?.checking && !ctx.chosen && !ctx.attached,
    selection:()=>ctx?.chosen ? {sourceKey:ctx.chosen} : {}};
})();
