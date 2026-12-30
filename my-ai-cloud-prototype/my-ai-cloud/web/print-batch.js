// Phone controls private preparation and review. Studio owns printer confirmation.
'use strict';
globalThis.PrintBatch=(()=>{
  const modes=['stl','ams','no-ams'], titles={stl:'Single color',ams:'AMS assembly','no-ams':'No-AMS parts'};
  const names={stl:'Single.stl',ams:'AMS.3mf','no-ams':'No-AMS.3mf',parts:'Individual-parts.zip',all:'All-three.zip'};
  const D=id=>document.getElementById(id);
  const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e;};
  const msg=(e,t,error=false)=>{e.textContent=t;e.classList.toggle('warning',error);};
  const normal=(f)=>/^\d{4}$/.test(f.value);
  const btn=(parent,title,action,handler,primary=false)=>{
    const e=el('button',title,primary?'':'secondary');e.type='button';e.dataset.action=action;parent.append(e);
    e.addEventListener('click',handler);return e;
  };
  let ctx=null;
  const current=c=>!!c&&ctx===c&&!D('workspace').hidden;
  function clear(lock=false){
    if(lock){D('batchNotices').replaceChildren();D('batchNotices').hidden=true;noticeKey='';}
    window.PrintSource?.reset();
    if(!ctx)return;
    parkTarget();D('batchCompare').replaceChildren();
    for(const item of ctx.cards.values())item.dispose();
    ctx=null;
    D('batchPanel').hidden=true;D('batchCards').replaceChildren();D('batchNode').replaceChildren();
    for(const id of ['batchAutoOptions','batchQueueAll','batchHost'])D(id).open=false;
    for(const id of ['batchHostToggle','batchSliceAll','batchCancel'])D(id).disabled=false;
    for(const e of D('batchPanel').querySelectorAll('input[type=password]'))e.value='';
    for(const id of ['batchSource','batchStatus','batchResult','batchAvailability','batchCount'])D(id).textContent='';
  }
  function bands(plan={}){
    const n=Number(D('batchColors').value), cuts=plan.cuts||({2:[55],3:[45,75],4:[18,48,74]})[n];
    D('batchBandRows').replaceChildren();
    for(let i=0;i<n;i++){
      const row=el('div',null,'batchGrid');
      const label=el('label',!i?'Bottom':i===n-1?'Top':'Band '+(i+1)),col=el('input');
      col.type='color';col.value=(plan.colors||['#b73129','#f4f1dc','#272933','#e6aa29'])[i];label.append(col);row.append(label);
      if(i<n-1){
        const label=el('label','Cut at (%)'),val=el('input');
        val.type='number';val.inputMode='numeric';val.min=5;val.max=95;val.step=1;val.value=cuts[i];
        label.append(val);row.append(label);
      }
      D('batchBandRows').append(row);
    }
  }
  function configure(prev){
    D('batchPrinter').value=prev?.printer||'x1c';D('batchSize').value=prev?.sizeMm||150;
    D('batchMethod').value=prev?.recipe.method||'bands';D('batchColors').value=prev?.recipe.colors?.length||3;
    D('batchAuto').checked=false;D('batchReplace').checked=false;
    bands(prev?.recipe);
    D('batchSetup').open=!prev||prev.stage==='blocked'||prev.stage==='cancelled';
    D('batchReplaceLabel').hidden=!prev;
    D('batchSetupTitle').textContent=prev?'Prepare a new set':'Choose your print settings';
  }
  async function submit(c,out,button,pin,data){
    if(!current(c)||!button.isConnected||button.closest('[hidden]')||button.disabled||c.busy)return;
    if((data.action==='batch-send'||data.action==='batch-retry'||data.autoSend)&&!data.node){
      msg(out,'Choose a slicing device.',true);D('batchNode').focus();return;
    }
    if(!normal(pin)){msg(out,'Enter your four-digit workspace PIN.',true);pin.focus();return;}
    const secret=pin.value;pin.value='';c.busy=true;button.disabled=true;
    msg(out,'Saving your choice…');
    try{
      const result=await sliceApi({workflowId:c.wid,id:c.batch?.id,...data,pin:secret});
      if(current(c)){msg(out,result.message||'Saved. Checking status…');await refresh();}
    }catch(e){if(current(c))msg(out,e.message||'Refresh to check this request.',true);}
    finally{c.busy=false;if(current(c)){button.disabled=false;sync(c);}}
  }
  async function file(c,mode,model=false){
    const response=await fetch('/api/cloud/slicing',{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',
      headers:{'X-FlashHook-CSRF':csrf,'Content-Type':'application/json'},
      body:JSON.stringify({action:model?'batch-model':'batch-download',workflowId:c.wid,id:c.batch.id,mode})});
    if(!response.ok){
      if(response.status===401){clearSlices();clearModel();D('workspace').hidden=true;D('unlock').hidden=false;}
      throw Error((await response.json()).error||'File unavailable.');
    }
    const raw=await response.arrayBuffer();
    if(!current(c))throw Error('Project changed.');
    return raw;
  }
  async function download(c,mode,out){
    msg(out,'Getting your file…');
    try{
      const raw=await file(c,mode);
      const type=names[mode].endsWith('.zip')?'application/zip':mode==='stl'?'model/stl':'model/3mf';
      const name='FlashHook-'+c.wid.slice(0,8)+'-'+names[mode];
      printDownload(raw,type,name);msg(out,'Download requested · '+name);
    }catch(e){msg(out,e.message,true);}
  }
  function totals(plates){
    if(!plates.length||!plates.every(p=>p.stats))return 'Estimates after slicing';
    let seconds=0,g=0;
    for(const {stats:s} of plates){
      const t=s.time.trim();
      if(!/^(?:\d+\s*[dhms]\s*)+$/.test(t))seconds=NaN;
      for(const [,n,u] of t.matchAll(/(\d+)\s*([dhms])/g))seconds+=Number(n)*({d:86400,h:3600,m:60,s:1})[u];
      g+=/^\d+(?:\.\d+)?\s*g$/.test(s.filament)?parseFloat(s.filament):NaN;
    }
    const m=Math.ceil(seconds/60);
    return [!Number.isFinite(m)?'Time unavailable':(m>=60?Math.floor(m/60)+' h ':'')+(m%60)+' min',
      Number.isFinite(g)?Number(g.toFixed(1))+' g':'Weight unavailable'].join(' · ');
  }
  function pinBox(host){
    const label=el('label','4-digit workspace PIN'),input=el('input');
    input.type='password';input.inputMode='numeric';input.maxLength=4;input.autocomplete='off';label.append(input);host.append(label);
    return input;
  }
  // Only one WebGL view is active. A tab change can invalidate a pending GET
  // or a WebGL initialization, even if the user comes back to the same tab.
  function modelControl(c,item,mode,tools,scene,out){
    let generation=0,viewer=null;
    const live=t=>current(c)&&item.active&&t===generation&&c.mode===mode;
    const view=btn(tools,'3D preview','model',()=>scene.childElementCount?close():start());
    view.setAttribute('aria-controls',scene.id='batchScene-'+mode);
    view.setAttribute('aria-expanded','false');
    function close(){
      generation++;viewer?.dispose();viewer=null;scene.replaceChildren();
      view.textContent='3D preview';view.setAttribute('aria-expanded','false');
    }
    async function start(){
      if(!current(c)||!item.active||mode!==c.mode||scene.childElementCount)return;
      const token=++generation;
      view.textContent='Close 3D preview';view.setAttribute('aria-expanded','true');
      scene.replaceChildren(el('p','Loading the model…','muted'));
      try{
        const raw=await file(c,mode,true);
        if(!live(token))return;
        const scenes=window.ModelPreview.scenes(raw);
        const controls=el('div',null,'sceneControls'),display=el('div');
        const choice=el('select'),readout=el('div',null,'sceneReadout'),caption=el('span');
        const separate=mode==='no-ams';
        choice.setAttribute('aria-label','Assembly or plate');
        readout.setAttribute('aria-live','polite');
        scenes.forEach((s,i)=>choice.append(new Option(i===0?'Assembled':separate?'Part '+i:'On plate',String(i))));
        const move=step=>{choice.selectedIndex+=step;show();};
        const back=btn(controls,'‹','back',()=>move(-1));
        back.setAttribute('aria-label','Previous view');controls.append(choice);
        const next=btn(controls,'›','next',()=>move(1));
        next.setAttribute('aria-label','Next view');
        const reset=btn(controls,'Reset','reset',()=>viewer?.reset());
        readout.append(caption);
        const plate=btn(readout,'Show plate','plate',()=>show(plate.getAttribute('aria-pressed')!=='true'));
        scene.replaceChildren(controls,display,readout,
          el('p','Drag to rotate. Pinch to zoom. Check actual placement in Studio.','muted'));
        async function show(onBed=false){
          if(!live(token))return;
          const i=choice.selectedIndex,s=scenes[i],part=separate&&i!==0;
          const canvas=el('canvas');canvas.tabIndex=0;
          canvas.setAttribute('aria-label',titles[mode]+' · '+choice.selectedOptions[0].text);
          back.disabled=!i;next.disabled=i===scenes.length-1;reset.disabled=true;
          plate.hidden=!part;plate.textContent=onBed?'Fit part':'Show plate';
          plate.setAttribute('aria-pressed',String(onBed));
          caption.textContent=(part?s.colors.join(' / '):s.parts+' '+(s.parts===1?'part':'parts'))+
            ' · '+s.dimensionsMm.join(' × ')+' mm';
          viewer?.dispose();viewer=null;display.replaceChildren(canvas);
          try{
            const v=await window.ModelPreview.open(canvas,raw,i,part?onBed:s.kind==='plate',part&&!onBed);
            if(!live(token)||!canvas.isConnected)v.dispose();
            else{viewer=v;reset.disabled=false;}
          }catch(e){
            if(live(token)&&canvas.isConnected)display.replaceChildren(el('p',e.message||'3D view unavailable. Inspect the model in Studio.','warning'));
          }
        }
        choice.addEventListener('change',()=>show());await show();
      }catch(e){
        if(live(token)){close();msg(out,e.message||'Preview unavailable.',true);}
      }
    }
    item.preview=start;
    item.close=close;
  }

  const shortNames={stl:'Single STL',ams:'AMS','no-ams':'No AMS'};
  function forgetInputs(root){
    for(const input of root.querySelectorAll('input[type=password]'))input.value='';
    for(const check of root.querySelectorAll('input[type=checkbox]'))check.checked=false;
  }
  function parkTarget(){
    const home=D('batchTargetHome'),target=D('batchTarget');
    if(target.parentElement!==home){
      D('batchHostPin').value='';home.append(target);
    }
  }
  function setMode(c,mode,preview=false){
    if(!current(c)||!c.cards.has(mode))return;
    const previous=c.cards.get(c.mode);
    if(previous&&mode!==c.mode){
      D('batchHost').open=false;D('batchHostPin').value='';
      previous.close?.();forgetInputs(previous.root);previous.syncApproval?.();
    }
    c.mode=mode;
    for(const [id,item] of c.cards){
      const active=id===mode;
      item.root.hidden=!active;
      item.tab.setAttribute('aria-selected',String(active));
      item.tab.tabIndex=active?0:-1;
    }
    const active=c.cards.get(mode);
    if(active.destination){
      if(D('batchTarget').parentElement!==active.destination)active.destination.append(D('batchTarget'));
    }else parkTarget();
    active.syncSend?.();
    if(preview)active.preview?.();
  }
  function canRetry(v){
    return v.retryable===true&&v.stage==='cancelled'&&v.plates?.length>0&&
      v.plates.every(p=>p.stage==='cancelled'&&typeof p.id==='string'&&p.id.length>0);
  }
  // A queued plate keeps its original routing even if a different device is
  // selected for another version. Listen to the latest report from its agent.
  function waitingFor(c,plate){
    const any=plate.node==='any-studio';
    const devices=c.workers.filter(w=>any ? plate.allowed?.includes(w.id) : w.id===plate.node);
    const label=any?'Any available device':devices[0]?.label||plate.label||'Selected device';
    function reason(w){
      if(w.agent?.online===false)return 'Agent offline. Check the laptop and Tailscale. Resume sharing if paused.';
      if(!w.ready)return w.message||'Waiting for Bambu Studio to become available.';
      if(!w.printers?.includes(c.batch.printer))return 'Check the printer profile in Bambu Studio.';
      return '';
    }
    const issues=devices.map(reason);
    const message=!devices.length?'No eligible device is reporting. Check AI Directory.':
      issues.some(line=>!line)?'Waiting for an idle device to pick up the plate.':
      any?devices.map((w,i)=>w.label+' · '+issues[i]).join('\n'):issues[0];
    return [label,message];
  }
  function tabFor(c,mode,v){
    const tab=el('button',null,'secondary'),plates=v.plates||[];
    tab.type='button';tab.dataset.mode=mode;
    tab.id='batchTab-'+mode;
    tab.setAttribute('role','tab');tab.setAttribute('aria-controls','batchVariant-'+mode);
    const status=(!v.sha256?'Blocked':v.stage==='ready'?plates.length+(plates.length===1?' plate':' plates'):
      canRetry(v)?'Retry available':v.stage==='queued'?'Queued':sliceStates[v.stage]||'Check status');
    tab.append(el('b',shortNames[mode]),el('span',status));
    if(plates.length&&plates.every(p=>p.stats))tab.append(el('small',totals(plates)));
    tab.addEventListener('click',()=>setMode(c,mode,true));
    tab.addEventListener('keydown',e=>{
      const list=[...c.cards.keys()],i=list.indexOf(mode);
      const dest={ArrowRight:(i+1)%list.length,ArrowLeft:(i+list.length-1)%list.length,Home:0,End:list.length-1};
      if(!Object.hasOwn(dest,e.key))return;
      e.preventDefault();const next=list[dest[e.key]];
      setMode(c,next,true);c.cards.get(next).tab.focus();
    });
    return tab;
  }
  function card(c,mode,v,key){
    const root=el('article',null,'batchVariant'),head=el('div',null,'titleRow'),out=el('p','');
    root.id='batchVariant-'+mode;out.setAttribute('role','status');
    root.setAttribute('role','tabpanel');root.setAttribute('aria-labelledby','batchTab-'+mode);
    const item={root,key,active:true,dispose(){item.active=false;item.close?.();forgetInputs(root);clearTimeout(item.timer);}};
    const live=()=>current(c)&&item.active&&mode===c.mode;
    const plates=v.plates||[],review=v.stage==='review',approved=v.stage==='approved';
    const stats=totals(plates);
    const stage=v.stage==='ready'?'File ready':canRetry(v)?'Retry available':v.stage==='queued'?'Queued':sliceStates[v.stage]||v.stage;
    head.append(el('h3',titles[mode]),el('span',stage,'badge'));
    root.append(head);
    if(!v.sha256){root.append(el('p',v.message||'Check the source model.','warning'));return item;}
    const parts=mode==='no-ams'?plates.length+(plates.length===1?' part · ':' parts · '):'';
    const summary=el('strong',parts+plates.length+(plates.length===1?' plate':' plates')+
      (plates.every(p=>p.stats)?' · '+stats:''),'batchTotal');
    root.append(summary,el('p',names[mode]+' · '+v.dimensions.join(' × ')+' mm assembled','muted'));
    if(mode==='no-ams')root.append(el('p','One part per plate. Time excludes swaps and assembly.','muted'));
    const palette=el('div',null,'batchPalette');
    for(const color of v.colors){
      const tag=el('span'),swatch=el('canvas');swatch.width=swatch.height=15;
      const ctx=swatch.getContext('2d');ctx.fillStyle=color;ctx.fillRect(0,0,15,15);
      tag.append(swatch,document.createTextNode(color));palette.append(tag);
    }
    root.append(palette);
    const seen=new Map(),actions=el('div'),openers=[],retry=canRetry(v);
    const blocked=plates.filter(p=>p.stage==='blocked');
    if (blocked.length || v.stage==='blocked') {
      const box=el('div',null,'node batchBlocked');
      box.setAttribute('role','status');
      box.append(el('strong','Slicing blocked'));
      for (const p of blocked.length ? blocked : [v]) {
        const label=p.node ? waitingFor(c,p)[0] : 'Check the saved plate';
        box.append(el('p',(p.plate?'Plate '+p.plate+' · ':'')+label),
          el('p',p.message||v.message||'No reason reported. Check the device before retrying.','warning'));
      }
      root.append(box);
    }
    const queued=plates.find(p=>p.stage==='queued');
    if(queued){
      const box=el('div',null,'node batchWaiting'),name=el('strong'),message=el('p');
      box.setAttribute('role','status');box.append(name,message);root.append(box);
      item.syncQueue=()=>{
        const [device,reason]=waitingFor(c,queued),label='Queued · '+device;
        if(name.textContent!==label)name.textContent=label;
        if(message.textContent!==reason)message.textContent=reason;
      };
    }
    // The phone opens a tall 3D scene on tab change. Keep the retry controls above it.
    if(retry)root.append(actions,out);
    const tools=el('div',null,'batchButtons'),scene=el('div',null,'batchScene');
    root.append(tools,scene);
    if(v.modelSha)modelControl(c,item,mode,tools,scene,out);
    btn(tools,'Download '+(mode==='stl'?'STL':'3MF'),'download',()=>download(c,mode,out));
    if(mode==='no-ams'&&v.partsSha)btn(tools,'Individual parts ZIP','parts',()=>download(c,'parts',out));
    const info=el('details');info.append(el('summary','Preparation notes'));
    for(const note of v.notes||[])info.append(el('p',note,'muted'));
    root.append(info);
    if(!retry&&!queued&&plates[0]?.node)root.append(el('p','Slicing device · '+plates[0].label,'muted'));
    let syncApproval=()=>{};
    for(const plate of plates){
      if(retry||plate.stage==='ready'||(plate.stage==='queued'&&plates.length===1))continue;
      const block=el('div',null,'batchPlate'),s=plate.stats;
      block.append(el('strong','Plate '+plate.plate+' · '+plate.colors.join(' / ')));
      if(s)block.append(el('p',s.time+' · '+s.filament+' · '+s.layers+' layers','muted'));
      else block.append(el('p',plate.stage==='queued'?'Queued':plate.message,plate.stage==='blocked'?'warning':'muted'));
      root.append(block);
      if(!s||!(review||approved))continue;
      const display=el('div',null,'batchLayers'),switches=el('div',null,'batchButtons');
      const show=btn(block,'Review layers','preview',async()=>{
        show.disabled=true;msg(out,'Loading preview…');
        try{
          const r=await sliceApi({action:'batch-preview',workflowId:c.wid,id:c.batch.id,mode,plate:plate.id});
          if(!live()||r.sha256!==s.sha256)throw Error('The slice changed. Refresh this project.');
          const first=await sliceLayer({layer:1,png:r.png});
          if(!live())return;
          const draw=x=>display.replaceChildren(x.canvas,el('p','Layer '+x.layer+' of '+s.layers+' · Sampled toolpaths','muted'));
          draw(first);switches.replaceChildren();
          btn(switches,'Layer 1','layer',()=>draw(first));
          for(const sample of r.samples||[])btn(switches,String(sample.layer),'layer',async()=>{
            try{const image=await sliceLayer(sample);if(live())draw(image);}catch(e){msg(out,e.message,true);}
          });
          show.textContent='Reviewed · Refresh layers';seen.set(plate.id,Date.now()+890000);
          syncApproval();msg(out,review?'Reviewed '+seen.size+' of '+plates.length+' plates.':'Approved slice.');
          clearTimeout(item.timer);item.timer=setTimeout(syncApproval,890000);
        }catch(e){msg(out,e.message,true);}finally{show.disabled=false;}
      });
      block.append(switches,display);
      if(approved)openers.push([block,plate]);
    }
    if(!retry)root.append(actions,out);
    if(v.stage==='ready'||retry){
      item.destination=el('div',null,'batchDestination');actions.append(item.destination);
      const pin=pinBox(actions);
      const title=retry?'Retry slicing':'Slice '+shortNames[mode]+' in Bambu Studio';
      const send=btn(actions,title,retry?'retry':'send',()=>{
        if(!live())return;
        if(!D('batchNode').value){msg(out,'Choose a slicing device above.',true);return;}
        const request=retry?{action:'batch-retry',plateIds:plates.map(p=>p.id)}:{action:'batch-send'};
        submit(c,out,send,pin,{...request,mode,node:D('batchNode').value});
      },true);
      item.syncSend=()=>{
        send.disabled=c.busy||!live()||!normal(pin)||!D('batchNode').value||!c.workers.length;
      };
      pin.addEventListener('input',item.syncSend);
      actions.append(el('p',retry?'Only this saved version goes to Bambu Studio. Printing stays manual.':
        'This sends one version for slicing. Printing stays manual.','muted'));
    }else if(review){
      const label=el('label',null,'check'),check=el('input');check.type='checkbox';
      const line=mode==='ams'?'All colors are available together on one printer’s AMS.':mode==='no-ams'?'I have the listed filament for each separate plate.':'I have the single filament for this model.';
      label.append(check,el('span','I reviewed all first layers, size and profile. '+line));
      actions.append(label);
      const pin=pinBox(actions),row=el('div',null,'batchButtons');
      const decide=(action,control)=>submit(c,out,control,pin,{action,mode,hashes:plates.map(p=>p.stats.sha256),checked:check.checked});
      const approve=btn(row,'Approve '+titles[mode],'approve',()=>decide('batch-approve',approve),true);
      const reject=btn(row,'Reject','reject',()=>decide('batch-reject',reject));
      syncApproval=()=>{
        approve.disabled=!check.checked||!normal(pin)||!plates.every(p=>seen.get(p.id)>Date.now());
        reject.disabled=!normal(pin);
      };
      item.syncApproval=syncApproval;
      check.addEventListener('change',syncApproval);pin.addEventListener('input',syncApproval);
      actions.append(row,el('p','Approval releases only this version to Studio. Confirm supports, printer and filament mapping there before printing.','muted'));syncApproval();
    }else if(approved){
      actions.append(el('p','Approved · Open each plate in Bambu Studio. Confirm the final print in Studio.'));
      for(const [block,plate] of openers){
        const pin=pinBox(block);
        const open=btn(block,'Open in Studio','open',()=>submit(c,out,open,pin,{action:'batch-open',mode,plate:plate.id,sha256:plate.stats.sha256}));
        if(plate.openStatus)block.append(el('p',plate.openStatus,'muted'));
      }
    }
    return item;
  }
  function sync(c){
    const method=D('batchMethod').value;
    D('batchBands').hidden=method!=='bands';D('batchNative').hidden=method==='bands';
    D('batchSize').max=D('batchPrinter').value==='a1-mini'?170:245;
    D('batchGenerate').disabled=!!window.PrintSource?.blocked()||c.busy||!normal(D('batchPin'))||(!!c.prev&&!D('batchReplace').checked);
    const id=D('batchNode').value;
    const target=c.workers.find(w=>w.id===id);
    const compatible=w=>w.ready&&w.printers?.includes(c.batch?.printer||D('batchPrinter').value);
    const prompt=!id?'Device unavailable. Choose where to slice.':
      target?(target.ready&&!compatible(target)?'This printer profile is unavailable. The request will wait.':
        target.message||(target.ready?'Ready for slicing.':'Waits until this device is ready.')):
      !c.workers.length?'Enable coordinator slicing or pair a laptop first.':
      c.workers.some(compatible)?'The first compatible device slices this version.':
      c.host?'No compatible device is ready. The request will wait.':
      'No device is ready. Enable coordinator slicing above or wait for a paired laptop.';
    D('batchAvailability').textContent=prompt;
    c.cards.get(c.mode)?.syncSend?.();
    c.cards.get(c.mode)?.syncApproval?.();
  }
  function generate(){
    if(window.PrintSource?.blocked())return;
    const c=ctx,colors=Array.from(D('batchBandRows').querySelectorAll('[type=color]'),e=>e.value.toUpperCase());
    const cuts=Array.from(D('batchBandRows').querySelectorAll('[type=number]'),e=>Number(e.value));
    const recipe=D('batchMethod').value==='native'?{method:'native'}:{method:'bands',colors,cuts};
    submit(c,D('batchResult'),D('batchGenerate'),D('batchPin'),{action:'generate-all',jobId:c.jobId,...window.PrintSource?.selection(),
      previousId:c.prev?.id||null,replace:D('batchReplace').checked,node:D('batchNode').value,
      printer:D('batchPrinter').value,sizeMm:Number(D('batchSize').value),autoSend:D('batchAuto').checked,recipe,color:colors[0]});
  }
  function update(w,s){
    const prev=s.batches[w.id],jobId=w.tasks.asset.jobId;
    const b=prev?.jobId===jobId?prev:null,key=[w.id,jobId,prev?.id,b?.stage].join('/');
    if(ctx?.key!==key){
      const prior=ctx?.wid===w.id&&ctx.jobId===jobId?D('batchNode').value:null;
      clear();
      ctx={key,wid:w.id,jobId,cards:new Map(),busy:false,prior};
      configure(prev);
      D('batchPanel').hidden=false;
      const source=b?.source;
      D('batchSource').textContent=w.brief.slice(0,80)+(source?.name?' · '+source.name+
        (source.sizeBytes?' · '+Math.ceil(source.sizeBytes/1024)+' KiB':''):
        w.retrySource?.file?' · Selected reference '+w.retrySource.file.slice(-8):'');
      D('batchPin').value='';D('batchStopPin').value='';
    }
    const c=ctx;
    if(c.host!==!!s.studioHost)D('batchHostPin').value='';
    c.batch=b;c.prev=prev;c.host=!!s.studioHost;
    c.workers=[...(s.workers||[]),...(s.localStudio?[s.localStudio]:[])];
    const target=D('batchNode'),choices=JSON.stringify(c.workers.map(w=>[w.id,w.label]));
    if(choices!==c.choices){
      c.choices=choices;
      const before=c.prior??(target.options.length?target.value:'any-studio');c.prior=null;
      target.replaceChildren(new Option('Any available device','any-studio'),...c.workers.map(w=>new Option(w.label,w.id)));
      if(before==='any-studio'||c.workers.some(w=>w.id===before))target.value=before;
      else{
        const placeholder=new Option('Choose a device','');placeholder.disabled=true;
        target.prepend(placeholder);target.value='';
        clearRouteInputs();
      }
    }
    window.PrintSource?.update(w,s);
    D('batchHostInfo').textContent=c.host?s.localStudio?.message||'Enabled while idle.':'Allow this coordinator to slice when idle and open only reviewed plates on request. Printing stays manual.';
    D('batchHostToggle').textContent=c.host?'Disable coordinator slicing':'Enable coordinator slicing';
    const variants=b?.variants||{},all=Object.values(variants),count=all.filter(v=>v.sha256).length;
    const plates=all.flatMap(v=>v.plates||[]),running=plates.some(p=>p.stage==='slicing'),queued=plates.some(p=>p.stage==='queued');
    const preparing=['waiting','preparing'].includes(b?.stage);
    D('batchSetup').hidden=preparing||running||queued;
    D('batchComparePin').value=plates.some(p=>p.stage!=='ready')?'':D('batchComparePin').value;
    D('batchSummary').hidden=!count;
    D('batchAll').hidden=count!==3;
    D('batchStop').hidden=running||!(queued||b?.stage==='waiting');
    D('batchCount').textContent=b?count+' / 3 files':'STL + 2 × 3MF';
    D('batchStatus').textContent=b?(b.printer.toUpperCase()+' · '+b.sizeMm+' mm · '+b.message):
      (w.tasks.asset.state==='completed' ? 'Use the attached model or check Shapecast files. Preparing previews does not start a print.' : 'You can prepare print files when the model finishes.');
    D('batchQueueAll').hidden=count!==3||!plates.every(p=>p.stage==='ready');
    D('batchChoose').hidden=!plates.some(p=>p.stage==='review');
    D('batchChoose').textContent='Choose a sliced version to review its layers.';
    const overview=D('batchCompare');overview.hidden=!all.length;
    overview.setAttribute('role','tablist');overview.setAttribute('aria-label','Print version');
    for(const mode of modes){
      const v=variants[mode],old=c.cards.get(mode);
      if(!v&&!old)continue;
      const hash=JSON.stringify(v);
      if(old&&old.key===hash)continue;
      if(old){
        if(old.root.contains(target))parkTarget();
        old.dispose();
        if(!v){old.root.remove();old.tab.remove();c.cards.delete(mode);continue;}
      }
      const obj=card(c,mode,v,hash);
      obj.tab=tabFor(c,mode,v);c.cards.set(mode,obj);
      if(old){old.root.replaceWith(obj.root);old.tab.replaceWith(obj.tab);}
      else{D('batchCards').append(obj.root);overview.append(obj.tab);}
    }
    for(const item of c.cards.values())item.syncQueue?.();
    setMode(c,c.cards.has(c.mode)?c.mode:modes.find(m=>variants[m]?.stage==='review')||
      modes.find(m=>variants[m]?.stage==='queued')||
      modes.find(m=>variants[m]?.sha256)||c.cards.keys().next().value);
    sync(c);
  }
  function clearRouteInputs(){
    for(const id of ['batchPin','batchComparePin','batchHostPin'])D(id).value='';
    for(const item of ctx.cards.values())if(item.destination)forgetInputs(item.root);
  }
  D('batchNode').addEventListener('change',()=>ctx&&clearRouteInputs());
  D('batchColors').addEventListener('change',()=>bands());
  for(const id of ['batchMethod','batchPrinter','batchNode','batchReplace','batchPin'])
    D(id).addEventListener(id==='batchPin'?'input':'change',()=>ctx&&sync(ctx));
  D('batchGenerate').addEventListener('click',generate);
  D('batchSliceAll').addEventListener('click',()=>submit(ctx,D('batchResult'),D('batchSliceAll'),D('batchComparePin'),
    {action:'batch-send',mode:'all',node:D('batchNode').value}));
  D('batchCancel').addEventListener('click',()=>submit(ctx,D('batchResult'),D('batchCancel'),D('batchStopPin'),{action:'batch-cancel'}));
  D('batchAll').addEventListener('click',()=>download(ctx,'all',D('batchResult')));
  D('batchHostToggle').addEventListener('click',()=>submit(ctx,D('batchResult'),D('batchHostToggle'),D('batchHostPin'),{action:'studio-host',enabled:!ctx.host}));
  let noticeKey='';
  function notify(s){
    const container=D('batchNotices');
    const reviews=s.slicing?.enabled&&!s.demo?s.workflows.flatMap(w=>{
      const b=s.slicing.batches?.[w.id];
      if(!b||b.jobId!==w.tasks.asset.jobId||w.tasks.asset.state!=='completed')return [];
      const ready=modes.filter(m=>b.variants?.[m]?.stage==='review');
      return ready.length?[{w,b,ready}]:[];
    }):[];
    const key=JSON.stringify(reviews.map(({b,ready})=>[b.id,ready]));
    if(noticeKey===key)return;
    noticeKey=key;container.replaceChildren();container.hidden=!reviews.length;
    for(const {w,b,ready} of reviews){
      const title='Review '+ready.length+' sliced version'+(ready.length===1?'':'s')+' · '+w.brief.slice(0,60);
      btn(container,title,'review-batch',()=>{
        const now=snapshot?.workflows.find(item=>item.id===w.id);
        if(!now||D('workspace').hidden||snapshot?.slicing?.batches?.[w.id]?.id!==b.id)return;
        selectWorkflow(now);
        if(ctx?.batch?.id===b.id)setMode(ctx,ready[0]);
        D('batchTitle').focus({preventScroll:true});D('batchPanel').scrollIntoView({block:'start'});
      });
    }
  }
  return {update,clear,notify};
})();
