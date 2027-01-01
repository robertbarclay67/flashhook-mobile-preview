
'use strict';
// Phone-only integration test. HTTPS, models, devices and commands are fixtures.
const assert=require('node:assert/strict'),test=require('node:test');
const fs=require('node:fs'),path=require('node:path');
let chromium;
try{chromium=require('playwright').chromium;}
catch(e){if(e.code!=='MODULE_NOT_FOUND')throw e;}
const executablePath=process.env.FLASHHOOK_CHROMIUM||chromium?.executablePath();
const skip=!chromium||!executablePath||!fs.existsSync(executablePath)
  ? 'Install Playwright and Chromium for the phone UI test.' : false;

test('phone unlock, blocked reason, device discovery, explicit slicing and hash-bound layer review',{skip},async t=>{
  const pc={version:'0.5.0',managed:true,startup:'registered'};
  const agent={version:'0.5.0',startup:true,resume:true,tray:true,online:false};
  const worker={id:'laptop',label:'Studio laptop',ready:false,printers:['x1c'],agent};
  const colors=['#b54132','#eeeedd','#222222','#d0aa30'];
  const plate={plate:1,id:'p1',stage:'blocked',node:worker.id,label:worker.label,
    colors,message:'Studio cannot find the X1C profile. Check the laptop.'};
  const ams={stage:'blocked',plates:[plate],colors,dimensions:[150,60.25,105.5],sha256:'file'};
  const batch={id:'set',jobId:'vessel',stage:'prepared',printer:'x1c',sizeMm:150,
    variants:{ams,stl:{...ams,stage:'ready',colors:colors.slice(0,1),plates:[{id:'p2',stage:'ready'}]},
      'no-ams':{...ams,stage:'ready',plates:[]}}};
  const snapshot={
    demo:true,
    nodes:[{id:'host',label:'Studio PC',transport:'local',capabilities:['shapecast']},
      {id:'laptop',label:worker.label,transport:'outbound',capabilities:['qwen']}],
    devices:{host:{age:0,load:{cpu:12,gpu:24,memory:49},
      inventory:{platform:'windows',arch:'x86_64',cpuThreads:8,ramMiB:16384,gpu:'nvidia',
        vramMiB:8192,freeVramMiB:5600,tools:{qwen:{detected:true,compatible:true,shared:true,available:true}}}},
      laptop:{age:25,status:'Offline'}},
    workflows:[{id:'boat',title:'Test Tugboat',brief:'Model a small tugboat',state:'completed',
      tasks:{asset:{state:'completed',engine:'shapecast',nodeId:'host',jobId:'vessel'},
        writing:{state:'completed',nodeId:'laptop'}}}],
    slicing:{enabled:true,coordinatorAgent:pc,workers:[worker],jobs:{},batches:{boat:batch}}
  };
  const browser=await chromium.launch({executablePath,headless:true});
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width:360,height:800},isMobile:true,hasTouch:true});
  page.setDefaultTimeout(3500);
  let authorized=false,png='',returned='wrong',expired=false;
  const errors=[],posts=[],origin='https://flashhook.test';
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',e=>{if(e.type()==='error'&&!e.text().includes('401'))errors.push(e.text());});
  await page.addInitScript(()=>{window.setInterval=()=>0;});
  await page.route('**/*',route=>{
    const req=route.request(),url=new URL(req.url()),p=url.pathname;
    if(url.origin!==origin){errors.push('Unexpected origin');return route.abort();}
    if(p==='/'||/^\/phone(?:-tug)?\.(html|js|css|svg)$/.test(p))
      return route.fulfill({path:path.join(__dirname,'../web',p==='/'?'phone.html':p.slice(1)),
        headers:{'Content-Security-Policy':"default-src 'self'; object-src 'none'"}});
    if(p==='/favicon.ico')return route.fulfill({status:204});
    if(p==='/api/session')return route.fulfill({json:{authorized,csrf:'sample'}});
    if(req.method()!=='POST'||req.headers()['x-flashhook-csrf']!=='sample')errors.push('Bad CSRF or verb');
    const body=req.postDataJSON();
    if(p==='/api/unlock'&&body.passphrase==='fixture only'){
      authorized=true;return route.fulfill({json:{csrf:'sample'}});
    }
    if(p==='/api/cloud/snapshot'){
      if(expired){authorized=false;return route.fulfill({status:401,json:{error:'Session expired'}});}
      return route.fulfill({json:snapshot});
    }
    if(p==='/api/cloud/slicing'&&body.action==='batch-preview')
      return route.fulfill({json:{sha256:returned,png,samples:[{layer:24,png}]}});
    if(p==='/api/cloud/slicing'){
      posts.push(body);plate.stage=ams.stage=body.action==='batch-send'?'queued':'approved';
      return route.fulfill({json:{message:'Saved'}});
    }
    errors.push(p);return route.abort();
  });
  await page.goto(origin);
  const click=act=>page.locator(`[data-act="${act}"]`).first().click();
  const poll=()=>page.evaluate(()=>window.refreshPhone());
  const checkScreen=async name=>{
    await page.waitForTimeout(150);
    const sizes=await page.evaluate(()=>{
      const screen=document.querySelector('#screen');
      return [screen.scrollWidth-screen.clientWidth,screen.scrollHeight-screen.clientHeight,
        [...document.querySelectorAll('#dock button, #screen button')].some(b=>b.offsetHeight<44||b.offsetWidth<44)];
    });
    if(process.env.PHONE_PICTURES)await page.screenshot({path:path.join(process.env.PHONE_PICTURES,name+'.png')});
    assert.equal(sizes[0],0,name+' horizontal overflow');
    assert.equal(sizes[2],false,name+' touch targets');
  };
  await page.locator('input[name=secret]').fill('fixture only');
  await page.locator('#unlock button').click();
  await page.waitForSelector('.hero .reason');
  assert.match(await page.locator('#screen').innerText(),/cannot find the X1C/);
  await checkScreen('home');
  await click('project:boat');await checkScreen('blocked');
  await click('project-tab:print');await click('mode:stl');await click('mode:ams');
  assert.equal(await page.locator('[data-act=send]').count(),0);
  await click('devices');await click('node:host');await checkScreen('device');
  await click('device-tab:tools');assert.match(await page.locator('#screen').innerText(),/Shared · available/);
  await click('settings');await checkScreen('settings');
  await click('create');await checkScreen('create');
  await page.locator('textarea').fill('Unsent draft');await poll();
  assert.equal(await page.locator('textarea').inputValue(),'Unsent draft');
  assert.equal(posts.length,0);
  agent.online=worker.ready=true;snapshot.devices.laptop.age=1;
  plate.stage=ams.stage='ready';plate.message='';await poll();
  await click('projects');await click('project:boat');await click('project-tab:print');await click('send');
  await page.locator('#slice select').selectOption('laptop');
  await page.locator('#slice [name=pin]').fill('0000');await page.locator('#slice button').click();
  await page.waitForSelector('.status:has-text("Queued")');
  assert.deepEqual(posts,[{workflowId:'boat',id:'set',mode:'ams',node:'laptop',action:'batch-send',pin:'0000'}]);
  png=await page.evaluate(()=>{const c=document.createElement('canvas');c.width=c.height=512;return c.toDataURL().split(',')[1];});
  plate.stage=ams.stage='review';plate.stats={sha256:'receipt',time:'4h',filament:'3m',layers:500};await poll();
  await click('layer:p1');await page.waitForSelector('#caption:has-text("Slice changed")');
  await click('close');assert.equal(await page.locator('[data-act=approval]').count(),0);
  returned='receipt';await click('layer:p1');await page.waitForSelector('#layerCanvas:visible');
  await page.locator('#samples select').selectOption('1');await page.waitForSelector('#caption:has-text("Layer 24")');
  await click('close');await click('approval');
  plate.stats.sha256='new';await poll();
  assert.equal(await page.locator('#approve').count(),0);
  assert.equal(posts.length,1);
  returned='new';await click('layer:p1');await page.waitForSelector('#layerCanvas:visible');
  await click('close');await click('approval');
  await page.locator('#approve [name=confirm]').check();await page.locator('#approve [name=pin]').fill('0000');
  await page.locator('#approve button').click();
  await page.waitForSelector('.status:has-text("Approved")');
  assert.deepEqual(posts[1],{workflowId:'boat',id:'set',mode:'ams',action:'batch-approve',hashes:['new'],checked:true,pin:'0000'});
  assert.equal(posts.length,2);  // Approval never opens Studio by itself.
  await click('studio:p1');
  await page.locator('#studio [name=pin]').fill('0000');await page.locator('#studio button').click();
  await page.waitForSelector('#overlay[hidden]',{state:'attached'});
  assert.deepEqual(posts[2],{workflowId:'boat',id:'set',mode:'ams',action:'batch-open',plate:'p1',sha256:'new',pin:'0000'});
  expired=true;await poll();await page.waitForSelector('#unlock');
  assert.doesNotMatch(await page.locator('#phone').innerText(),/Tugboat/);
  assert.deepEqual(errors,[]);
});
