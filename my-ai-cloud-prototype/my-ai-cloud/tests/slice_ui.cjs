// Exercise the phone's actual handlers with synthetic snapshots. No Windows,
// Bambu Studio, external URL or physical printer is used.
const test=require('node:test'), assert=require('node:assert/strict');
const vm=require('node:vm'), fs=require('node:fs');
const code=fs.readFileSync(__dirname+'/../web/app.js','utf8');
const markup=fs.readFileSync(__dirname+'/../web/index.html','utf8');
const sha='b'.repeat(64);
const next=()=>new Promise(resolve=>setImmediate(resolve));
class Element {
  constructor(){
    this.value=this.textContent=''; this.checked=false; this.children=[];
    this.classList={toggle(){}};
  }
  setAttribute(name,value){this[name]=value;}
  addEventListener(t,fn){this[t]=fn;}
  replaceChildren(...v){this.children=v;}
  append(...v){this.children.push(...v);}
  focus(){}
  scrollIntoView(){}
  getContext(){return {drawImage:()=>this.drawn=true};}
}
function setup(){
  const els={},calls=[],timers=[];
  const $=id=>{
    if(id.startsWith('slice'))assert.ok(markup.includes('id="'+id+'"'),id);
    return els[id]??=new Element();
  };
  const w={id:'project',brief:'Tugboat',state:'running',dispatchId:'known',retrySource:{file:'ref2'},
    tasks:{asset:{state:'generating_shape',engine:'shapecast',nodeId:'host',jobId:'img2'}}};
  const worker={id:'w',label:'Laptop',ready:true,printers:['x1c','a1-mini']};
  const snapshot={nodes:[{id:'host',label:'Host',transport:'local'},{id:'w',label:'Laptop',transport:'outbound'}],
    workflows:[w],slicing:{enabled:true,workers:[worker],jobs:{}}};
  let now=1000;
  const ctx=vm.createContext({$,snapshot,selected:w.id,document:{createElement:()=>new Element()},
    modelKey:null,attempt:fn=>fn(),refresh:async()=>{},atob,Blob,
    Date:{now:()=>now},clearTimeout(){},setTimeout:fn=>timers.push(fn),
    createImageBitmap:async()=>({width:512,height:512,close(){}}),
    api:async(route,data)=>{
      assert.equal(route,'/api/cloud/slicing');
      calls.push(JSON.parse(JSON.stringify(data)));
      return {png:'AQ==',sha256:sha};
    }
  });
  vm.runInContext(code.slice(code.indexOf('function button('),code.indexOf('function formatTime('))+
    code.slice(code.indexOf('function drawReference('),code.indexOf("$('loadChoices').addEventListener"))+
    code.slice(code.indexOf('function addOption('),code.indexOf('const printHints='))+
    code.slice(code.indexOf('// The slice review stays')),ctx);
  function update(){ctx.sliceNotices(snapshot);ctx.updateSlice(w);}
  function stage(state){
    snapshot.slicing.jobs.project={
      id:'slice1',jobId:w.tasks.asset.jobId,node:'w',label:'Laptop',stage:state,printer:'x1c',sizeMm:110,
      dimensions:[110,53,42],stats:{sha256:sha,version:'2',time:'1h 7m',layers:210,filament:'28 g'}
    };
    update();
  }
  function pin(value='0123'){$('slicePin').value=value;$('slicePin').input();}
  function review(){$('sliceReviewed').checked=true;$('sliceReviewed').change();pin();}
  function expire(){now+=900000;timers.at(-1)();}
  update();
  return {$,calls,w,snapshot,worker,ctx,stage,update,pin,review,expire};
}
test('arms once for the exact running asset with paired worker, profile, size and fresh PIN',async()=>{
  const {$,w,calls,worker,update,pin}=setup();
  assert.equal(calls.length,0);
  assert.equal($('sliceNode').value,'w');
  assert.equal($('sliceSize').value,'150');
  assert.equal($('slicePrinter').value,'x1c');
  assert.match($('sliceReference').textContent,/ref2.*img2/);
  assert.match($('sliceArm').textContent,/when ready/);
  assert.match(markup,/Textured PEI Plate/);
  pin('123A');
  await $('sliceArm').click();
  assert.equal(calls.length,0);
  pin();update();
  assert.equal($('slicePin').value,'0123','ordinary polling preserves PIN');
  $('slicePrinter').value='a1-mini';$('slicePrinter').input();
  assert.equal($('slicePin').value,'');
  for(const invalid of ['8','170.5','171']){
    $('sliceSize').value=invalid;$('sliceSize').input();pin();
    assert.equal($('sliceArm').disabled,true);
  }
  $('sliceSize').value='165';$('sliceSize').input();
  worker.printers=['x1c'];update();pin();
  assert.equal($('sliceArm').disabled,true);
  worker.ready=false;worker.message='Offline';update();
  assert.match($('sliceAvailability').textContent,/Allow Bambu Studio slicing/);
  pin();
  await Promise.all([$('sliceArm').click(),$('sliceArm').click()]);
  assert.deepEqual(calls,[{action:'arm',workflowId:w.id,jobId:'img2',printer:'a1-mini',sizeMm:165,node:'w',pin:'0123'}]);
  assert.equal($('slicePin').value,'');
});
test('completed jobs can arm, queued jobs can cancel, slicing cannot replay or cancel',async()=>{
  const {$,w,stage,calls,update,pin}=setup();
  w.tasks.asset.state='completed';update();
  assert.match($('sliceArm').textContent,/this model once/);
  stage('queued');pin();await $('sliceCancel').click();
  assert.deepEqual(calls,[{action:'cancel',workflowId:'project',id:'slice1',pin:'0123'}]);
  stage('slicing');pin();await $('sliceArm').click();await $('sliceCancel').click();
  assert.equal(calls.length,1);
  assert.equal($('sliceActions').hidden,true);
  for(const action of ['blocked','cancelled','rejected']){
    stage(action);assert.equal($('sliceSetup').hidden,false);
    assert.equal($('slicePin').value,'');
    assert.equal(calls.length,1);
  }
  pin();await $('sliceArm').click();
  assert.equal(calls.at(-1).previousId,'slice1');
});
test('approval requires a decoded matching preview, acknowledgement, and fresh PIN for the exact slice',async()=>{
  const {$,calls,stage,update,pin,review,expire}=setup();
  stage('review');await next();
  assert.ok($('sliceCanvas').drawn);
  assert.equal($('sliceNotices').hidden,false);
  assert.equal($('sliceLayers').textContent,'210');
  assert.match($('sliceDimensions').textContent,/110.0 × 53.0 × 42.0/);
  assert.match($('sliceCaption').textContent,/First layer/);
  pin();await $('sliceApprove').click();
  assert.equal(calls.length,1);
  review();update();assert.equal($('sliceApprove').disabled,false);
  expire();review();await $('sliceApprove').click();
  assert.equal(calls.length,1);
  await $('sliceReload').click();
  assert.equal($('sliceReviewed').checked,false);
  assert.equal($('slicePin').value,'');
  review();await Promise.all([$('sliceApprove').click(),$('sliceApprove').click()]);
  assert.deepEqual(calls.map(c=>c.action),['preview','preview','approve']);
  assert.deepEqual(calls.at(-1),{action:'approve',workflowId:'project',id:'slice1',sha256:sha,pin:'0123'});
  stage('approved');assert.equal($('sliceNotices').hidden,true);
  assert.equal($('sliceActions').hidden,true);
  assert.match($('sliceManual').textContent,/Open approved slice/);
  assert.match($('sliceManual').textContent,/manually/);
});
test('mismatched output cannot be approved but a PIN can reject it without re-slicing',async()=>{
  const {$,calls,stage,ctx,review}=setup();
  const normal=ctx.api;
  ctx.api=async(...args)=>({...await normal(...args),sha256:'a'.repeat(64)});
  stage('review');await next();review();await $('sliceApprove').click();
  assert.equal($('sliceCanvas').hidden,true);
  assert.equal(calls.length,1);
  await $('sliceReject').click();
  assert.deepEqual(calls.at(-1),{action:'reject',workflowId:'project',id:'slice1',sha256:sha,pin:'0123'});
  stage('rejected');assert.equal(calls.length,2);
});
test('selection change, stale reply, lock, pairing loss and demo mode invalidate controls',async()=>{
  const {$,ctx,w,snapshot,calls,stage,update,pin}=setup();
  let release;
  ctx.api=async()=>new Promise(resolve=>{release=resolve;});
  stage('review');pin();
  w.tasks.asset.jobId='new-job';update();
  assert.equal($('slicePin').value,'');
  release({png:'AQ==',sha256:sha});await next();
  assert.equal($('sliceCanvas').hidden,true);
  snapshot.slicing.workers=[];update();
  assert.equal($('sliceActions').hidden,true);
  snapshot.demo=true;update();
  assert.equal($('slicePanel').hidden,true);
  ctx.clearSlices();
  assert.ok($('sliceNotices').hidden);
  assert.equal(calls.length,0);
});
test('sampled layers retain the first layer and switch locally, then clear on refresh',async()=>{
  const {$,calls,ctx,stage,review}=setup();
  const normal=ctx.api;
  ctx.api=async(...args)=>({...await normal(...args),samples:[210,52,105,158].map(layer=>({layer,png:'AQ=='}))});
  stage('review');await next();
  const options=$('sliceLayerButtons').children;
  assert.deepEqual(options.map(b=>b.textContent),['1','52','105','158','210']);
  assert.equal($('sliceSamples').hidden,false);
  assert.equal(options[0]['aria-pressed'],'true');
  options[2].click();
  assert.match($('sliceCaption').textContent,/Layer 105 of 210/);
  assert.equal(options[2]['aria-pressed'],'true');
  assert.equal(options[0]['aria-pressed'],'false');
  assert.equal(calls.length,1);
  review();assert.equal($('sliceApprove').disabled,false);
  ctx.api=normal;
  await $('sliceReload').click();
  assert.equal($('sliceSamples').hidden,true);
  assert.equal($('sliceLayerButtons').children.length,0);
  options[4].click();
  assert.match($('sliceCaption').textContent,/First layer/);
  assert.equal($('sliceReviewed').checked,false);
  assert.equal($('sliceApprove').disabled,true);
});
test('extra layers never replace an invalid first layer or a stale handoff',async()=>{
  const {$,ctx,stage,review,w,update}=setup();
  const normal=ctx.api;
  ctx.api=async(...args)=>({...await normal(...args),png:'?',samples:[{layer:57,png:'AQ=='}]});
  stage('review');await next();review();
  assert.equal($('sliceCanvas').hidden,true);
  assert.equal($('sliceSamples').hidden,true);
  assert.equal($('sliceApprove').disabled,true);
  ctx.api=async(...args)=>({...await normal(...args),samples:[{layer:57,png:'AQ=='},{layer:2,png:'?'},{layer:300,png:'AQ=='}]});
  await $('sliceReload').click();
  const options=$('sliceLayerButtons').children;
  assert.deepEqual(options.map(b=>b.textContent),['1','57']);
  w.tasks.asset.jobId='different';update();
  options[1].click();
  assert.equal($('sliceCaption').textContent,'');
  assert.equal($('sliceSamples').hidden,true);
});
