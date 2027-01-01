'use strict';
// Real mobile client, all engines/maintenance endpoints mocked. Never launches jobs.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
let chromium;
try{chromium=require('playwright').chromium;}catch(e){if(e.code!=='MODULE_NOT_FOUND')throw e;}
const executablePath=process.env.FLASHHOOK_CHROMIUM||chromium?.executablePath();
const skip=!chromium||!executablePath||!fs.existsSync(executablePath)?'Install Playwright and Chromium.':false;
test('phone-first route, four devices, direct planning, reference review, print source and exact OTA offer',{skip},async t=>{
  const origin='https://owner.test',old='a'.repeat(40),offer='b'.repeat(40),newer='c'.repeat(40),key='d'.repeat(64);
  const nodes=[{id:'host',label:'DAMIEN',transport:'local',capabilities:['shapecast','qwen']},
    {id:'laptop',label:'LAPTOP',transport:'outbound',capabilities:['qwen']},
    {id:'pi',label:'RASPI',transport:'outbound',capabilities:[]},
    {id:'bc',label:'BC-250',transport:'outbound',capabilities:['qwen']}];
  const snapshot={nodes,workflows:[],demo:false,devices:Object.fromEntries(nodes.map(n=>[n.id,{age:0,load:{cpu:5,gpu:12,memory:22}}])),
    network:{members:[],pending:[],transport:'tailscale',state:'connected'},updates:{installed:old,offer:null,checked:Date.now()/1000,auto:false},
    slicing:{enabled:true,coordinatorAgent:{version:'0.5.5',managed:true,startup:'registered'},workers:[
      {id:'laptop',agent:{version:'0.5.5',online:true}},
      {id:'pi',agent:{version:'0.5.2',online:true,platform:'linux'}},
      {id:'bc',agent:{version:'0.5.2',online:true,platform:'linux'}}],batches:{}}};
  snapshot.devices.bc.inventory={platform:'linux',arch:'x86_64',cpuThreads:12,ramMiB:16000,hardware:{activeCUs:40,cuSource:'driver',sampledAt:Date.now()/1000},tools:{qwen:{detected:true,compatible:true,shared:true,available:true},orca:{detected:true,compatible:false,shared:false,available:false}}};
  const w={id:'project',brief:'Make a desktop nameplate',state:'awaiting_review',plan:{summary:'Nameplate plan',writingTask:'Write description'},requestSettings:{},tasks:{asset:{state:'awaiting_review',nodeId:'host'},writing:{state:'pending',nodeId:'bc'}}};
  snapshot.devices.bc.revision=old;snapshot.devices.bc.linuxOta={follow:true,status:'following',available:true};
  const posts=[],errors=[];
  const browser=await chromium.launch({executablePath,headless:true});
  t.after(()=>browser.close());
  const p=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  p.setDefaultTimeout(5000);p.on('pageerror',e=>errors.push(e.message));
  await p.addInitScript(()=>{window.setInterval=()=>0;});
  let png='';
  await p.route('**/*',async r=>{
    const req=r.request(),url=new URL(req.url()),route=url.pathname;
    if(url.origin!==origin){errors.push('Unexpected origin');return r.abort();}
    if(route==='/'||route==='/phone.html'||route.startsWith('/phone.'))return r.fulfill({path:path.join(__dirname,'../web',route==='/'?'phone.html':route.slice(1))});
    if(route==='/favicon.ico')return r.fulfill({status:204});
    if(route==='/api/session')return r.fulfill({json:{authorized:true,csrf:'sample'}});
    assert.equal(req.headers()['x-flashhook-csrf'],'sample');
    const b=req.postDataJSON();
    if(route==='/api/cloud/snapshot')return r.fulfill({json:snapshot});
    posts.push({route,...b});
    if(route==='/api/cloud/maintenance'){
      if(b.action==='status')return r.fulfill({json:{...snapshot.updates,current:old}});
      if(b.action==='check'){snapshot.updates.offer=offer;return r.fulfill({json:snapshot.updates});}
      if(b.action==='install'){snapshot.updates.pending={action:'install'};return r.fulfill({json:{queued:true}});}
    }
    if(route==='/api/cloud/create'){snapshot.workflows=[w];return r.fulfill({json:{workflowId:w.id}});}
    if(route==='/api/cloud/prepare'){w.state='awaiting_approval';w.review={id:'review',expires:Date.now()/1000+290,payload:{prompt:'Nameplate'},schemaHash:'schema'};return r.fulfill({json:{queued:true}});}
    if(route==='/api/cloud/start'){w.state='running';w.review=null;w.dispatchId='dispatch';w.tasks.asset={state:'awaiting_selection',nodeId:'host',jobId:'mesh'};return r.fulfill({json:{ok:true}});}
    if(route==='/api/cloud/references'&&b.action==='list')return r.fulfill({json:{jobId:'mesh',ticket:'ticket',images:[png,png]}});
    if(route==='/api/cloud/references'&&b.action==='select'){w.referenceDecision={number:2,status:'accepted'};w.tasks.asset.state='completed';w.state='completed';return r.fulfill({json:{accepted:true}});}
    if(route==='/api/cloud/slicing'&&b.action==='batch-sources')return r.fulfill({json:{attached:false,sources:[{name:'Final GLB',sizeBytes:4096,key}]}});
    if(route==='/api/cloud/slicing'&&b.action==='generate-all')return r.fulfill({json:{queued:true}});
    errors.push(route);return r.abort();
  });
  const tap=async k=>{const root=await p.locator('#overlay').isVisible()?p.locator('.dialog'):p.locator('#phone');await root.locator('[data-act="'+k+'"]').first().click();};
  const send=async id=>{await p.locator('#'+id+' button').click();await p.locator('#'+id).waitFor({state:'hidden'});};
  await p.goto(origin);await p.waitForSelector('#screen h1:has-text("Home")');
  assert.match(await p.locator('#screen').innerText(),/4 of 4 online/);
  assert.equal(await p.locator('a[href="/director.html"]').count(),0);
  await tap('devices');await tap('node:bc');await tap('device-tab:hardware');
  assert.match(await p.locator('#screen').innerText(),/40 CUs · driver/);
  assert.match(await p.locator('#screen').innerText(),/v0.5.2/);
  await p.goBack();await p.waitForSelector('#screen h1:has-text("Devices")');
  await tap('settings');await tap('director');assert.match(await p.locator('#screen').innerText(),/AI Director/);
  assert.equal(await p.locator('a[href="/director.html"]').count(),1);
  await tap('director-tab:resources');assert.match(await p.locator('#screen').innerText(),/Software and hardware discovery/);
  await tap('settings');await tap('asset-tools');await tap('qualification-queue');
  assert.match(await p.locator('#screen').innerText(),/OrcaSlicer · BC-250/);
  assert.match(await p.locator('#screen').innerText(),/Installed version not reported|Installed version evidence/);
  const download=p.waitForEvent('download');
  await tap('export-inventory');const file=await download;
  assert.equal(file.suggestedFilename(),'MyAICloud-Qualification-Inventory.json');
  const report=JSON.parse(fs.readFileSync(await file.path(),'utf8'));
  assert.equal(report.devices.length,4);assert.equal(report.devices.find(x=>x.name==='BC-250').inventory.tools.orca.compatible,false);
  assert.equal(Object.hasOwn(report,'network'),false);
  await tap('settings');await tap('updates');
  assert.match(await p.locator('#screen').innerText(),/Following OTA · current/);
  assert.match(await p.locator('#screen').innerText(),/One-time OTA setup needed/);
  assert.ok(await p.locator('[data-act="maint:install"]').isDisabled());
  await tap('maint:check');await p.locator('#maintenance [name=pin]').fill('1234');await send('maintenance');
  await p.waitForFunction(()=>!document.querySelector('[data-act="maint:install"]').disabled);
  await tap('maint:install');assert.match(await p.locator('.dialog').innerText(),new RegExp(offer));
  snapshot.updates.offer=newer;await p.evaluate(()=>window.refreshPhone());
  await p.locator('#maintenance [name=confirm]').check();await p.locator('#maintenance [name=pin]').fill('1234');await p.locator('#maintenance button').click();
  await p.waitForSelector('#notice:has-text("offered revision changed")');
  assert.equal(posts.filter(x=>x.action==='install').length,0);
  await tap('close');await tap('maint:install');await p.locator('#maintenance [name=confirm]').check();await p.locator('#maintenance [name=pin]').fill('1234');await send('maintenance');
  assert.deepEqual(posts.find(x=>x.action==='install'),{route:'/api/cloud/maintenance',action:'install',password:'1234',confirm:'INSTALL',commit:newer});
  await tap('create');await p.locator('[name=brief]').fill(w.brief);await p.locator('[name=textNode]').selectOption('bc');await p.locator('[name=assetNode]').selectOption('host');await send('create');
  await tap('queue-plan');await send('queue-plan');await tap('review-plan');
  assert.match(await p.locator('#start-plan').innerText(),/Nameplate/);
  await p.locator('#start-plan button').click();assert.equal(posts.filter(x=>x.route==='/api/cloud/start').length,0);
  await p.locator('#start-plan [name=approved]').check();await send('start-plan');
  assert.deepEqual(posts.find(x=>x.route==='/api/cloud/start'),{route:'/api/cloud/start',workflowId:w.id,reviewId:'review',approved:true});
  png=await p.evaluate(()=>{const c=document.createElement('canvas');c.width=c.height=16;return c.toDataURL('image/png').split(',')[1];});
  await tap('references');await p.waitForSelector('#select-reference canvas');await p.locator('#select-reference [value="1"]').check();await send('select-reference');
  assert.deepEqual(posts.find(x=>x.action==='select'),{route:'/api/cloud/references',workflowId:w.id,action:'select',ticket:'ticket',index:1,approved:true});
  await tap('project-tab:print');await tap('prepare-print');await p.waitForSelector('#prepare-print');
  await p.locator('#prepare-print [name=source]').selectOption(key);
  await p.locator('#prepare-print [name=printer]').selectOption('a1-mini');
  assert.equal(await p.locator('#prepare-print [name=size]').getAttribute('max'),'170');
  await p.locator('#prepare-print [name=pin]').fill('1234');await send('prepare-print');
  const generation=posts.find(x=>x.action==='generate-all');
  assert.equal(generation.autoSend,false);assert.equal(generation.sourceKey,key);assert.equal(generation.printer,'a1-mini');
  assert.equal(posts.some(x=>x.action==='batch-send'||x.action==='batch-open'),false);
  assert.deepEqual(errors,[]);
});
