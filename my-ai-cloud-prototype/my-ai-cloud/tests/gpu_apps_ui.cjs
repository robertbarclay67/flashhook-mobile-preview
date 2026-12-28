// Synthetic phone UI. Use real DOM handlers with stubbed API responses only.
const test=require('node:test'), assert=require('node:assert/strict');
const vm=require('node:vm'), fs=require('node:fs');
const code=fs.readFileSync(__dirname+'/../web/app.js','utf8');
const html=fs.readFileSync(__dirname+'/../web/index.html','utf8');
class Element {
  constructor() {
    this.children=[]; this.value=this.textContent=''; this.checked=false;
    this.classList={toggle(){}};
  }
  setAttribute(k,v){this[k]=v;}
  addEventListener(k,fn){this[k]=fn;}
  replaceChildren(...nodes){this.children=nodes;}
  append(...nodes){this.children.push(...nodes);}
  focus(){}
  scrollIntoView(){}
}
function setup() {
  const els={}, calls=[], timers=[];
  const $=id=>{
    if (id.startsWith('gpu')) assert.ok(html.includes('id="'+id+'"'),id);
    return els[id]??=new Element();
  };
  const snapshot={
    nodes:[{id:'h',label:'DAMIEN',transport:'local'},{id:'w',label:'Laptop',transport:'outbound'}],
    devices:{h:{vram:{freeMiB:5695,totalMiB:8192,usedMiB:2330,at:Date.now()/1000}}},
    workflows:[{id:'job',brief:'Tugboat',tasks:{asset:{nodeId:'h'},writing:{nodeId:'w'}}}],
    deviceApps:{node:'h',enabled:true,workflowId:'job',gapMiB:449,items:[]}
  };
  const scan={workflowId:'job',ticket:'once',measuredAt:Date.now()/1000,apps:[
    {name:'dwm',pid:9,usedMiB:12714,eligible:false,reason:'Windows desktop',id:'protected'},
    ...[1,2,3,4,5].map(i=>({name:'Bambu Studio',pid:i,usedMiB:1000-i,eligible:true,id:'t'+i}))
  ]};
  const ctx=vm.createContext({$,snapshot,gib:String,formatTime:String,document:{createElement:()=>new Element()},
    setTimeout:fn=>timers.push(fn),clearTimeout(){},
    api:async(route,body)=>{
      assert.equal(route,'/api/cloud/gpu-apps');
      calls.push(body);
      if(body.action==='close') return {message:'Waiting for Shapecast.'};
      return scan;
    }});
  vm.runInContext(code.slice(code.indexOf('// This panel stays'),code.indexOf('let prioritySaving='))+
    code.slice(code.indexOf('function statusText'),code.indexOf('async function refresh')),ctx);
  function update(){ctx.updateGpuApps(snapshot);ctx.renderActivity(snapshot);}
  function select(index) {
    const input=$('gpuChoices').children[index].children[0];
    input.checked=true;input.change();
  }
  function approve() {
    $('gpuSaved').checked=true;$('gpuSaved').change();
    $('gpuPin').value='0123';$('gpuPin').input();
  }
  update();
  return {$,snapshot,ctx,scan,update,select,approve,calls,timers};
}
const next=()=>new Promise(resolve=>setImmediate(resolve));
test('VRAM inspection is local and on demand. Approve exact apps once and rescan',async()=>{
  const {$,snapshot,ctx,select,approve,calls,update}=setup();
  const [host,worker]=$('deviceGrid').children;
  const opener=card=>card.children.find(e=>e.textContent==='VRAM by app');
  assert.equal(opener(worker),undefined);
  assert.equal(calls.length,0);
  opener(host).click(); await next();
  assert.equal(calls.length,1);
  assert.match($('gpuTitle').textContent,/DAMIEN/);
  assert.match($('gpuMemory').textContent,/449 MiB/);
  assert.match($('gpuTarget').textContent,/Tugboat/);
  assert.equal($('gpuOthers').children.length,1);
  assert.match(JSON.stringify($('gpuOthers')), /Windows desktop/);
  assert.equal($('gpuChoices').children.length,5);
  assert.equal($('gpuReview').hidden,true);
  for(const row of $('gpuChoices').children) assert.equal(row.children[0].checked,false);
  select(0);
  assert.match($('gpuSelected').textContent,/PID 1/);
  $('gpuPin').value='1234';$('gpuPin').input();
  await $('gpuApprove').click();
  assert.equal(calls.length,1,'saved work confirmation required');
  approve(); update();
  assert.equal($('gpuPin').value,'0123','polling leaves approval input intact');
  select(1);
  assert.equal($('gpuPin').value,'');
  assert.equal($('gpuSaved').checked,false);
  approve();$('gpuPin').value='123a';$('gpuPin').input();
  assert.equal($('gpuApprove').disabled,true);
  approve();
  await Promise.all([$('gpuApprove').click(),$('gpuApprove').click()]);
  assert.deepEqual(JSON.parse(JSON.stringify(calls)),[
    {action:'scan',node:'h'},
    {action:'close',node:'h',selected:['t1','t2'],pin:'0123',ticket:'once',workflowId:'job',saved:true},
    {action:'scan',node:'h'}]);
  assert.equal($('gpuPin').value,'');
  assert.equal($('gpuReview').hidden,true);
  snapshot.deviceApps.items=[{name:'Bambu Studio',pid:1,status:'manual',message:'Reopen on the PC.'}];
  update();
  assert.match(JSON.stringify($('gpuEvents')), /Reopen on the PC/);
  ctx.clearGpuApps();
  for(const id of ['gpuEvents','gpuChoices','gpuOthers','deviceGrid']) assert.equal($(id).children.length,0);
});
test('blocked queue, changed workflow, expiry and lock revoke a pending approval',async()=>{
  const {$,ctx,scan,snapshot,calls,select,approve,update,timers}=setup();
  snapshot.deviceApps.reason='Priority is off.';
  ctx.openGpuApps();await next();
  assert.equal($('gpuChoices').children.length,0);
  assert.equal($('gpuOthers').children.length,6);
  assert.match($('gpuTarget').textContent,/Priority is off/);
  snapshot.deviceApps.reason='';update();
  await $('gpuScan').click();select(1);approve();
  timers.at(-1)();
  assert.equal($('gpuPin').value,'');
  assert.match($('gpuResult').textContent,/expired/);
  await $('gpuApprove').click();
  await $('gpuScan').click();select(1);approve();
  snapshot.deviceApps.workflowId=null;update();
  assert.equal($('gpuPin').value,'');
  await $('gpuApprove').click();
  await $('gpuScan').click();
  assert.match($('gpuResult').textContent,/changed/);
  scan.workflowId=null;
  const loading=$('gpuScan').click();ctx.clearGpuApps();await loading;
  assert.equal($('gpuPanel').hidden,true);
  assert.equal($('gpuOthers').children.length,0);
  assert.ok(calls.every(c=>c.action==='scan'));
});
test('limits app choices, handles a lost response without retry, discards stale data',async()=>{
  const {$,ctx,calls,select,approve,scan}=setup();
  ctx.openGpuApps();await next();
  for(let i=0;i<4;i++) select(i);
  assert.equal($('gpuChoices').children[4].children[0].disabled,true);
  const api=ctx.api;
  ctx.api=async(_,body)=>{calls.push(body);throw Error('Lost connection');};
  approve();
  await $('gpuApprove').click();
  await $('gpuApprove').click();
  assert.equal(calls.length,2);
  assert.match($('gpuResult').textContent,/Lost connection/);
  assert.equal($('gpuPin').value,'');
  assert.equal($('gpuChoices').children.length,0);
  ctx.api=api;
  scan.measuredAt-=100;
  await $('gpuScan').click();
  assert.match($('gpuResult').textContent,/expired/);
  assert.equal($('gpuApprove').disabled,true);
});
