// Mobile view of simulated agent telemetry. Intercept every request.
const assert=require('node:assert/strict'),test=require('node:test');
const fs=require('node:fs'),path=require('node:path');
let chromium;
try{chromium=require('playwright').chromium;}
catch(e){if(e.code!=='MODULE_NOT_FOUND')throw e;}
const executablePath=process.env.FLASHHOOK_CHROMIUM||chromium?.executablePath();
const skip=!chromium||!executablePath||!fs.existsSync(executablePath)
  ? 'Install Playwright and Chromium for the agent UI test.' : false;

test('agent directory and queued AMS status follow the saved destination on a phone',{skip},async t=>{
  const agent={version:'0.3.5',startup:true,resume:true,tray:true,online:false};
  const pc={version:'0.3.5',managed:true,startup:'registered'};
  const worker={id:'pc2',label:'Study laptop',ready:false,printers:[],agent};
  const colors=['#E11111','#EEEEDD','#222222'];
  const plate={plate:1,id:'plate1',stage:'queued',node:worker.id,allowed:[worker.id],
    label:'Previous name',colors,message:'Outdated message'};
  const ams={stage:'queued',plates:[plate],colors,dimensions:[150,60,80],notes:[],sha256:'file'};
  const batch={id:'files',jobId:'vessel',stage:'prepared',printer:'x1c',sizeMm:150,
    recipe:{method:'bands',colors,cuts:[45,75]},message:'Prepared',variants:{ams}};
  let saved;
  const rule={paused:false,prefer:false,minBattery:0,maxRam:100,maxCpu:100,minFreeMiB:0,start:0,end:0};
  const snap={
    sharing:{host:{rule,holds:{}},pc2:{rule,holds:{studio:'Battery below sharing limit.'}}},
    nodes:[{id:'host',label:'Workshop',transport:'local',capabilities:['shapecast']},
      {id:'pc2',label:worker.label,transport:'outbound',capabilities:['qwen']}],
    demo:false,reservations:[],devices:{pc2:{age:25,status:'Offline'},host:{inventory:{
      platform:'windows',arch:'x86_64',cpuThreads:12,ramMiB:32768,
      gpu:'nvidia',vramMiB:8192,freeVramMiB:5632,
      tools:{shapecast:{detected:true,shared:true,available:true},resolve:{detected:true}}}}},
    workflows:[{id:'boat',brief:'Sample boat',state:'completed',dispatchId:'known',
      tasks:{asset:{state:'completed',engine:'shapecast',nodeId:'host',jobId:'vessel'},
        writing:{state:'completed',nodeId:'pc2',output:'Sample text'}}}],
    slicing:{enabled:true,coordinatorAgent:pc,workers:[worker],jobs:{},batches:{boat:batch}}
  };
  const browser=await chromium.launch({executablePath,headless:true});
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width:360,height:800},isMobile:true,hasTouch:true});
  page.setDefaultTimeout(4000);
  const errors=[],origin='https://flashhook.test';
  page.on('pageerror',e=>errors.push(e.message));
  // Drive polling manually as the laptop changes state.
  await page.addInitScript(()=>{window.setInterval=()=>0;});
  await page.route('**/*',route=>{
    const req=route.request(),url=new URL(req.url()),p=url.pathname;
    if(url.origin!==origin){errors.push('Unexpected origin');return route.abort();}
    if(p==='/'||/^\/[a-z-]+\.(js|css)$/.test(p))
      return route.fulfill({path:path.join(__dirname,'../web',p==='/'?'index.html':p.slice(1))});
    if(p==='/favicon.ico')return route.fulfill({status:204});
    if(p==='/api/session')return route.fulfill({json:{authorized:true,csrf:'sample'}});
    if(p==='/api/cloud/sharing'){saved=req.postDataJSON();return route.fulfill({json:{saved:true}});}
    if(p==='/api/cloud/snapshot')return route.fulfill({json:snap});
    if(p==='/api/preview/info/boat')return route.fulfill({json:{attached:true,bytes:1024}});
    if(p==='/api/print/info/boat')return route.fulfill({json:{projects:[]}});
    if(p==='/api/cloud/pairing'&&req.postDataJSON().action==='list')
      return route.fulfill({json:{active:false,workers:[{id:worker.id,label:worker.label,status:'Offline'}]}});
    errors.push(p);return route.abort();
  });
  await page.goto(origin);
  const poll=()=>page.evaluate(()=>refresh());
  const info=page.locator('#agentList'),card=page.locator('#batchVariant-ams');
  const waiting=card.locator('.batchWaiting');
  await waiting.waitFor();
  assert.match(await waiting.innerText(),/Study laptop[\s\S]*offline/i);
  assert.doesNotMatch(await card.innerText(),/Outdated|Previous name/);
  assert.ok(await card.evaluate(e=>e.querySelector('.batchWaiting').getBoundingClientRect().bottom<=
    e.querySelector('[data-action=download]').getBoundingClientRect().top));
  await page.locator('#settingsPanel > summary').click();
  assert.match(await info.innerText(),/Workshop[\s\S]*Startup task registered/);
  assert.match(await info.innerText(),/Study laptop[\s\S]*Offline[\s\S]*Last reported/);
  const inventory=info.locator('details[data-node=host]');
  await inventory.locator('summary').click();
  await poll();
  assert.match(await inventory.innerText(),/5632 MiB free at scan/);
  assert.match(await inventory.innerText(),/Shapecast · Available/);
  assert.match(await inventory.innerText(),/DaVinci Resolve · Detected only/);
  assert.ok(await info.evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  assert.ok(await info.evaluate(e=>e.clientWidth>=window.innerWidth-70));
  assert.ok(await page.evaluate(()=>document.querySelector('#settingsPanel > summary').getBoundingClientRect().right<=
      document.getElementById('lock').getBoundingClientRect().left));
  await page.locator('#sharePanel > summary').click();
  await page.selectOption('#shareNode','pc2');
  assert.match(await page.innerText('#shareHold'),/Battery/);
  await page.fill('#shr-start','22:00');
  await page.fill('#shr-end','07:15');
  await page.fill('#shr-minBattery','40');
  await page.fill('#sharePin','1234');
  await page.click('#shareApply');
  await page.getByText('Rules saved for new tasks.').waitFor();
  assert.deepEqual(saved,{node:'pc2',pin:'1234',rule:{...rule,minBattery:40,start:1320,end:435}});
  assert.equal(await page.inputValue('#sharePin'),'');
  pc.startup='unverified';agent.online=true;snap.devices.pc2={age:0,status:'Ready'};
  worker.message='Update the laptop agent.';
  await poll();
  assert.match(await info.innerText(),/Startup unverified/);
  assert.match(await info.innerText(),/Starts at sign-in · Auto-resume on/);
  assert.match(await waiting.innerText(),/Update the laptop agent/);
  worker.message='Enable Allow Bambu Studio slicing on the laptop.';
  agent.startup=agent.resume=agent.tray=false;
  await poll();
  assert.match(await waiting.innerText(),/Allow Bambu Studio slicing/);
  assert.match(await info.innerText(),/Manual start · Auto-resume off/);
  worker.ready=true;worker.printers=['a1-mini'];
  await poll();
  assert.match(await waiting.innerText(),/printer profile/);
  worker.printers.push('x1c');
  await poll();
  assert.match(await waiting.innerText(),/idle device/);
  // A device added after queuing cannot claim this plate.
  plate.node='any-studio';worker.ready=false;worker.message='Busy';
  snap.slicing.localStudio={id:'local-studio',label:'Workshop',ready:true,printers:['x1c']};
  await poll();
  assert.match(await waiting.innerText(),/Study laptop · Busy/);
  assert.doesNotMatch(await waiting.innerText(),/idle device/);
  delete worker.agent;delete snap.slicing.coordinatorAgent;
  ams.retryable=true;ams.stage=plate.stage='cancelled';
  await poll();
  assert.match(await info.innerText(),/Startup settings unavailable/);
  assert.equal(await card.locator('.badge').innerText(),'Retry available');
  assert.equal(await waiting.count(),0);
  assert.equal(await card.getByRole('button',{name:'Retry slicing'}).count(),1);
  plate.node=worker.id; ams.retryable=false; ams.stage=plate.stage='blocked';
  plate.message='No compatible X1C preset. <img src=invalid>';
  await poll();
  const block=card.locator('.batchBlocked');
  assert.match(await block.innerText(), /Plate 1 · Study laptop[\s\S]*No compatible X1C preset/);
  assert.equal(await block.locator('img').count(),0);
  assert.ok(await card.evaluate(e=>e.querySelector('.batchBlocked').getBoundingClientRect().bottom<=
    e.querySelector('[data-action=download]').getBoundingClientRect().top));
  assert.equal(await card.getByRole('button',{name:'Retry slicing'}).count(),0);
  await page.evaluate(()=>clearSlices());
  assert.ok(await info.isHidden());
  assert.equal(await info.textContent(),'');
  assert.deepEqual(errors,[]);
});
