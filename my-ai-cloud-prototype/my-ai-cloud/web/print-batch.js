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
  const current=c=>ctx===c&&!D('workspace').hidden;
  function clear(lock=false){
    if(lock){D('batchNotices').replaceChildren();D('batchNotices').hidden=true;noticeKey='';}
    if(!ctx)return;
    for(const item of ctx.cards.values())item.dispose();
    ctx=null;
    D('batchPanel').hidden=true;D('batchCards').replaceChildren();D('batchNode').replaceChildren();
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
    if(!current(c)||button.disabled||c.busy)return;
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
  function card(c,mode,v,key){
    const root=el('article',null,'batchVariant'),head=el('div',null,'titleRow'),out=el('p','');
    root.id='batchVariant-'+mode;out.setAttribute('role','status');
    const item={root,key,active:true,dispose(){item.active=false;item.viewer?.dispose();clearTimeout(item.timer);}};
    const live=()=>current(c)&&item.active;
    const plates=v.plates||[],review=v.stage==='review',approved=v.stage==='approved';
    const stats=totals(plates);
    head.append(el('h3',titles[mode]),el('span',v.stage==='ready'?'File ready':sliceStates[v.stage]||v.stage,'badge'));
    root.append(head);
    if(!v.sha256){root.append(el('p',v.message||'Check the source model.','warning'));return item;}
    const summary=el('strong',stats,'batchTotal');
    root.append(summary,el('p',names[mode]+' · '+v.dimensions.join(' × ')+' mm assembled','muted'));
    if(mode==='no-ams')root.append(el('p',plates.length+' plates, one part at a time. Total excludes color swaps and assembly.','muted'));
    const palette=el('div',null,'batchPalette');
    for(const color of v.colors){
      const tag=el('span'),swatch=el('canvas');swatch.width=swatch.height=15;
      const ctx=swatch.getContext('2d');ctx.fillStyle=color;ctx.fillRect(0,0,15,15);
      tag.append(swatch,document.createTextNode(color));palette.append(tag);
    }
    root.append(palette);
    const tools=el('div',null,'batchButtons'),scene=el('div',null,'batchScene');
    root.append(tools,scene);
    btn(tools,'Download '+(mode==='stl'?'STL':'3MF'),'download',()=>download(c,mode,out));
    if(v.modelSha){
      const view=btn(tools,'3D preview','model',async()=>{
        if(scene.childElementCount){scene.replaceChildren();item.viewer?.dispose();item.viewer=null;view.textContent='3D preview';return;}
        view.disabled=true;
        try{
          const raw=await file(c,mode,true),scenes=window.ModelPreview.scenes(raw);
          if(!live())return;
          const choice=el('select'),display=el('div');
          for(const [i,s] of scenes.entries())choice.append(new Option(s.name,String(i)));
          scene.append(choice,display,el('p','Drag to rotate. Plate placement is illustrative.','muted'));
          view.textContent='Close 3D preview';
          const show=async()=>{
            const n=Number(choice.value),canvas=el('canvas');
            item.viewer?.dispose();display.replaceChildren(canvas);
            const viewer=await window.ModelPreview.open(canvas,raw,n,scenes[n].kind==='plate');
            if(!live()||!canvas.isConnected)viewer.dispose();else item.viewer=viewer;
          };
          choice.addEventListener('change',()=>show().catch(e=>msg(out,e.message,true)));await show();
        }catch(e){msg(out,e.message,true);}
        finally{view.disabled=false;}
      });
    }
    if(mode==='no-ams'&&v.partsSha)btn(tools,'Individual parts ZIP','parts',()=>download(c,'parts',out));
    const info=el('details');info.append(el('summary','Preparation notes'));
    for(const note of v.notes||[])info.append(el('p',note,'muted'));
    root.append(info);
    if(plates[0]?.node)root.append(el('p','Slicing device · '+plates[0].label,'muted'));
    const seen=new Map(),actions=el('div'),openers=[];
    let syncApproval=()=>{};
    for(const plate of plates){
      if(plate.stage==='ready')continue;
      const block=el('div',null,'batchPlate'),s=plate.stats;
      block.append(el('strong','Plate '+plate.plate+' · '+plate.colors.join(' / ')));
      if(s)block.append(el('p',s.time+' · '+s.filament+' · '+s.layers+' layers','muted'));
      else block.append(el('p',plate.message,plate.stage==='blocked'?'warning':'muted'));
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
    root.append(actions);
    if(v.stage==='ready'){
      const pin=pinBox(actions);
      const send=btn(actions,'Send for slicing','send',()=>{
        if(!D('batchNode').value){msg(out,'Choose a slicing device above.',true);return;}
        submit(c,out,send,pin,{action:'batch-send',mode,node:D('batchNode').value});
      },true);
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
    root.append(out);
    return item;
  }
  function sync(c){
    const method=D('batchMethod').value;
    D('batchBands').hidden=method!=='bands';D('batchNative').hidden=method==='bands';
    D('batchSize').max=D('batchPrinter').value==='a1-mini'?170:245;
    D('batchGenerate').disabled=c.busy||!normal(D('batchPin'))||(!!c.prev&&!D('batchReplace').checked);
    const id=D('batchNode').value;
    const target=c.workers.find(w=>w.id===id);
    D('batchAvailability').textContent=target?target.message:
      'Uses an opted-in device with the selected printer profile. If none is ready the request waits. You can always download the files.';
  }
  function generate(){
    const c=ctx,colors=Array.from(D('batchBandRows').querySelectorAll('[type=color]'),e=>e.value.toUpperCase());
    const cuts=Array.from(D('batchBandRows').querySelectorAll('[type=number]'),e=>Number(e.value));
    const recipe=D('batchMethod').value==='native'?{method:'native'}:{method:'bands',colors,cuts};
    submit(c,D('batchResult'),D('batchGenerate'),D('batchPin'),{action:'generate-all',jobId:c.jobId,
      previousId:c.prev?.id||null,replace:D('batchReplace').checked,node:D('batchNode').value,
      printer:D('batchPrinter').value,sizeMm:Number(D('batchSize').value),autoSend:D('batchAuto').checked,recipe,color:colors[0]});
  }
  function update(w,s){
    const prev=s.batches[w.id],jobId=w.tasks.asset.jobId;
    const b=prev?.jobId===jobId?prev:null,key=[w.id,jobId,prev?.id,b?.stage].join('/');
    if(ctx?.key!==key){
      const prior=ctx?.wid===w.id?D('batchNode').value:null;
      clear();
      ctx={key,wid:w.id,jobId,cards:new Map(),busy:false,prior};
      configure(prev);
      D('batchPanel').hidden=false;
      D('batchSource').textContent=w.brief.slice(0,80)+(w.retrySource?.file?' · Selected reference '+w.retrySource.file.slice(-8):'');
      D('batchPin').value='';D('batchStopPin').value='';
    }
    const c=ctx;
    c.batch=b;c.prev=prev;c.host=!!s.studioHost;
    c.workers=[...(s.workers||[]),...(s.localStudio?[s.localStudio]:[])];
    const target=D('batchNode'),choices=JSON.stringify(c.workers.map(w=>[w.id,w.label]));
    if(choices!==c.choices){
      c.choices=choices;
      const before=c.prior||target.value;c.prior=null;
      target.replaceChildren(new Option('Any available device','any-studio'),...c.workers.map(w=>new Option(w.label,w.id)));
      if(c.workers.some(w=>w.id===before))target.value=before;
    }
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
      'Use the saved model. No new image, writing or Shapecast job.';
    D('batchQueueAll').hidden=count!==3||!plates.every(p=>p.stage==='ready');
    D('batchChoose').hidden=!plates.some(p=>p.stage==='review');
    const overview=D('batchCompare');overview.hidden=!count;
    const lines=[];
    for(const mode of modes){
      const v=variants[mode];if(!v)continue;
      const old=c.cards.get(mode),hash=JSON.stringify(v);
      if(!old||old.key!==hash){
        old?.dispose();
        const obj=card(c,mode,v,hash);c.cards.set(mode,obj);
        if(old)old.root.replaceWith(obj.root);else D('batchCards').append(obj.root);
      }
      const row=el('button',null,'secondary');row.type='button';
      row.append(el('span',titles[mode]),el('strong',v.sha256?totals(v.plates):'Check model'));
      row.addEventListener('click',()=>c.cards.get(mode).root.scrollIntoView({block:'start'}));lines.push(row);
    }
    const compareKey=lines.map(r=>r.textContent).join('/');
    if(c.compareKey!==compareKey){overview.replaceChildren(...lines);c.compareKey=compareKey;}
    sync(c);
  }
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
        D('batchTitle').focus({preventScroll:true});D('batchPanel').scrollIntoView({block:'start'});
      });
    }
  }
  return {update,clear,notify};
})();
