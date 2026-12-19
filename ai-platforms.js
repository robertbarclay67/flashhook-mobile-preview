(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const storageKey = 'flashhook-platform-catalog-v1';
  const locations = {offline:'Offline · your hardware',hybrid:'Hybrid · local and cloud',cloud:'Cloud'};
  let catalog = [], state = {schemaVersion:1,suggestions:[],selectedId:null}, readable = true;
  const website = value => {
    const url = new URL(value);
    if (url.protocol !== 'https:' || url.username || url.password) throw new Error('Use the official HTTPS website without account credentials.');
    return url.href;
  };
  const validSuggestion = p => p && typeof p.id === 'string' && /^personal-[a-f0-9-]+$/.test(p.id) && typeof p.name === 'string' && p.name.length <= 100 &&
    typeof p.reason === 'string' && p.reason.length <= 600 && ['pending','approved'].includes(p.status) && Object.hasOwn(locations,p.deployment) &&
    Array.isArray(p.pricing) && p.pricing.length <= 2 && p.pricing.every(x=>['free','paid','unknown'].includes(x)) && typeof p.subscription === 'boolean' &&
    typeof p.website === 'string' && p.website.length <= 500 && website(p.website) === p.website;
  try {
    const saved = localStorage.getItem(storageKey);
    if (saved) {
      const v = JSON.parse(saved);
      if (v.schemaVersion !== 1 || !Array.isArray(v.suggestions) || v.suggestions.length > 100 || !v.suggestions.every(validSuggestion) ||
          (v.selectedId !== null && typeof v.selectedId !== 'string')) throw new Error('Unsupported saved catalog');
      state = v;
    }
  } catch { readable = false; }
  function save(next) {
    if (!readable) throw new Error('Saved catalog data could not be read. It has not been overwritten.');
    try { localStorage.setItem(storageKey,JSON.stringify(next)); }
    catch { throw new Error('Browser storage is unavailable. Your change was not saved.'); }
    state = next;
  }
  const el = (tag,text,cls) => { const n=document.createElement(tag); if(text)n.textContent=text; if(cls)n.className=cls; return n; };
  function personal(p) {
    return {...p,capabilities:[],myAiCloud:p.deployment!=='cloud',description:p.reason,costNote:'Pricing and subscription/API eligibility need provider-specific verification.',integration:'Personal catalog addition · integration unverified.',source:p.website};
  }
  function render() {
    const all = [...catalog,...state.suggestions.filter(p=>p.status==='approved').map(personal)];
    const query = $('platformSearch').value.trim().toLowerCase(), category = $('platformCategory').value, deployment = $('platformDeployment').value;
    const filtered = all.filter(p => (category==='all'||(category==='my-ai-cloud'?p.myAiCloud:p.pricing.includes(category))) &&
      (deployment==='all'||p.deployment===deployment) && [p.name,p.description,...p.capabilities].join(' ').toLowerCase().includes(query));
    $('platformList').replaceChildren();
    for (const p of filtered) {
      const card=el('article',null,'ai-card'); card.append(el('h3',p.name));
      const tags=el('div',null,'ai-tags');
      for(const tag of [...p.pricing.map(x=>x==='unknown'?'Pricing needs review':x==='free'?'Free':'Paid'),locations[p.deployment],...(p.myAiCloud?['My AI Cloud candidate']:[]),...p.capabilities]) tags.append(el('span',tag,'ai-tag'));
      card.append(tags,el('p',p.description),el('p',p.costNote),el('p',p.integration,'provider-note'));
      if(p.subscription)card.append(el('p','You reported an existing subscription or licence.','provider-note'));
      const link=el('a','Official information');link.href=website(p.source);link.target='_blank';link.rel='noopener noreferrer';card.append(link);
      const actions=el('div',null,'ai-actions'),choose=el('button',state.selectedId===p.id?'Chosen for this browser':'Choose for this browser');
      choose.type='button';choose.setAttribute('aria-pressed',String(state.selectedId===p.id));choose.addEventListener('click',()=>{
        try{save({...state,selectedId:p.id});render();}catch(e){$('selectedPlatform').textContent=e.message;}
      });actions.append(choose);card.append(actions);$('platformList').append(card);
    }
    if(!filtered.length)$('platformList').append(el('p','No matching platforms yet. Suggest one below to add it to your review list.','catalog-empty'));
    $('catalogStatus').textContent=`${filtered.length} of ${all.length} platforms shown. Initial catalog sources reviewed 19 December 2026. Personal additions remain unverified.`;
    const selected=all.find(p=>p.id===state.selectedId);
    $('selectedPlatform').textContent=!readable?'Saved catalog data could not be read. Existing data will not be overwritten.':selected?`Selected: ${selected.name}. Preference saved on this device; no provider connection or routing is activated.`:'Choose a platform to save a preference on this device.';
    $('platformReviews').replaceChildren();
    for(const p of state.suggestions){
      const card=el('article',null,'ai-card');card.append(el('h3',p.name),el('p',p.reason),el('p',p.status==='approved'?'Added to your personal catalog · integration unverified':'Pending your review','badge'));
      const link=el('a','Review official website');link.href=website(p.website);link.target='_blank';link.rel='noopener noreferrer';card.append(link);
      if(p.subscription)card.append(el('p','Existing subscription or licence reported. API access is not verified.'));
      if(p.status==='pending'){
        const approve=el('button','Add to my catalog');approve.type='button';approve.addEventListener('click',()=>{
          try{save({...state,suggestions:state.suggestions.map(s=>s.id===p.id?{...s,status:'approved'}:s)});render();}catch(e){$('suggestStatus').textContent=e.message;}
        });const actions=el('div',null,'ai-actions');actions.append(approve);card.append(actions);
      } else {
        const reconsider=el('button','Return to review');reconsider.type='button';reconsider.addEventListener('click',()=>{
          try{save({...state,selectedId:state.selectedId===p.id?null:state.selectedId,suggestions:state.suggestions.map(s=>s.id===p.id?{...s,status:'pending'}:s)});render();}catch(e){$('suggestStatus').textContent=e.message;}
        });const actions=el('div',null,'ai-actions');actions.append(reconsider);card.append(actions);
      }
      $('platformReviews').append(card);
    }
    if(!state.suggestions.length)$('platformReviews').append(el('p','No suggestions yet.','catalog-empty'));
    $('exportSuggestions').disabled=!state.suggestions.length;
  }
  for(const id of ['platformSearch','platformCategory','platformDeployment'])$(id).addEventListener(id==='platformSearch'?'input':'change',render);
  $('platformSuggestion').addEventListener('submit',event=>{
    event.preventDefault();
    try {
      const name=$('suggestName').value.trim(),url=website($('suggestWebsite').value.trim()),reason=$('suggestReason').value.trim();
      if(!name||!reason)throw new Error('Add a platform name and the workflow you need.');
      if(state.suggestions.length>=100)throw new Error('The review list is full. Download your suggestions for review.');
      if([...catalog,...state.suggestions].some(p=>p.name.toLowerCase()===name.toLowerCase()||p.website===url))throw new Error('This platform is already in the catalog or review list.');
      const price=$('suggestPricing').value;
      const suggestion={id:'personal-'+crypto.randomUUID(),name,website:url,pricing:price==='both'?['free','paid']:[price],deployment:$('suggestDeployment').value,subscription:$('suggestSubscription').checked,reason,status:'pending',suggestedOn:new Date().toISOString()};
      save({...state,suggestions:[...state.suggestions,suggestion]});$('platformSuggestion').reset();render();$('suggestStatus').textContent='Added to your review list on this device. No request was sent to the provider or to Flash-Hook maintainers.';
    } catch(e) { $('suggestStatus').textContent=e.message; }
  });
  $('exportSuggestions').addEventListener('click',()=>{
    const url=URL.createObjectURL(new Blob([JSON.stringify({schemaVersion:1,suggestions:state.suggestions},null,2)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download='flashhook-platform-suggestions.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  fetch('ai-platforms.json',{cache:'no-store'}).then(async response=>{
    if(!response.ok)throw new Error('The platform catalog could not be loaded.');
    const doc=await response.json();
    if(doc.schemaVersion!==1||!Array.isArray(doc.platforms))throw new Error('Unsupported catalog version.');
    catalog=doc.platforms;render();
  }).catch(error=>{$('catalogStatus').textContent=error.message;});
})();
