'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
let chromium;
try{chromium=require('playwright').chromium;}catch(e){if(e.code!=='MODULE_NOT_FOUND')throw e;}
const executablePath=process.env.FLASHHOOK_CHROMIUM||chromium?.executablePath();
const skip=!chromium||!executablePath||!fs.existsSync(executablePath)?'Install Playwright and Chromium.':false;
test('phone and tablet register separately, layouts persist and interface devices never become workers',{skip},async t=>{
  const browser=await chromium.launch({executablePath,headless:true});t.after(()=>browser.close());
  const origin='https://owner.test';
  const nodes=[{id:'host',label:'DAMIEN',transport:'local',capabilities:['qwen','shapecast']},
    {id:'laptop',label:'Laptop',transport:'outbound',capabilities:['qwen']},
    {id:'bc',label:'BC-250',transport:'outbound',capabilities:['qwen']},
    {id:'pi',label:'RASPI',transport:'outbound',capabilities:[]}];
  const base={nodes,workflows:[],demo:false,devices:Object.fromEntries(nodes.map(n=>[n.id,{age:0,load:{}}])),
    network:{state:'connected',members:[],pending:[]},updates:{installed:'a'.repeat(40)},slicing:{coordinatorAgent:{version:'0.5.6'},workers:[]}};
  const records=new Map(),posts=[],errors=[];
  const setup=async (size,ua)=>{
    const p=await browser.newPage({viewport:size,isMobile:true,hasTouch:true,userAgent:ua});
    p.on('pageerror',e=>errors.push(e.message));p.setDefaultTimeout(5000);
    await p.addInitScript(()=>{window.setInterval=()=>0;});
    await p.route('**/*',async r=>{
      const req=r.request(),url=new URL(req.url());assert.equal(url.origin,origin);
      const route=url.pathname;
      if(route==='/'||route.startsWith('/phone.'))return r.fulfill({path:path.join(__dirname,'../web',route==='/'?'phone.html':route.slice(1))});
      if(route==='/favicon.ico')return r.fulfill({status:204});
      if(route==='/api/session')return r.fulfill({json:{authorized:true,csrf:'sample'}});
      assert.equal(req.headers()['x-flashhook-csrf'],'sample');
      const b=req.postDataJSON();
      if(route==='/api/cloud/snapshot'){
        const current=records.get(b.interfaceKey);
        return r.fulfill({json:{...base,interfaces:{devices:[...records.values()],current:current?.id||null}}});
      }
      if(route==='/api/cloud/interface-device'){
        posts.push(b);assert.equal(b.pin,'1234');
        if(b.action==='register'){
          assert.match(b.key,/^[a-f0-9]{64}$/);const d={id:'interface-'+(records.size+1).toString().padStart(32,'0'),label:b.label,role:'interface',kind:b.kind,platform:b.platform,online:true,visualInterface:true};
          records.set(b.key,d);return r.fulfill({json:{id:d.id}});
        }
        const ent=[...records.entries()].find(([_,d])=>d.id===b.id);assert.ok(ent);
        if(b.action==='rename')ent[1].label=b.label;else if(b.action==='forget')records.delete(ent[0]);else assert.fail('unexpected action');
        return r.fulfill({json:{id:b.id}});
      }
      errors.push(route);return r.abort();
    });
    await p.goto(origin);await p.waitForSelector('#screen h1:has-text("Home")');return p;
  };
  const tap=(p,k)=>p.locator('[data-act="'+k+'"]').first().click();
  const register=async(p,name,kind)=>{
    await tap(p,'devices');await tap(p,'register-interface');
    await p.locator('#register-interface [name=label]').fill(name);
    await p.locator('#register-interface [name=kind]').selectOption(kind);
    await p.locator('#register-interface [name=platform]').selectOption('android');
    await p.locator('#register-interface [name=pin]').fill('1234');
    await p.locator('#register-interface button').click();
    await p.waitForSelector('#overlay[hidden]',{state:'attached'});
  };
  const phone=await setup({width:390,height:844},'Mozilla/5.0 (Linux; Android 16; Mobile) Chrome/140');
  await register(phone,'Bob Phone','phone');assert.match(await phone.locator('#screen').innerText(),/5 of 5 online/);
  const tablet=await setup({width:900,height:1200},'Mozilla/5.0 (Linux; Android 16; Tablet) Chrome/140');
  await register(tablet,'Workshop Tablet','tablet');
  assert.match(await tablet.locator('#screen').innerText(),/6 of 6 online/);
  assert.notEqual(posts[0].key,posts[1].key);
  const tabletId=[...records.values()][1].id;
  await tap(tablet,'node:'+tabletId);
  assert.match(await tablet.locator('#screen').innerText(),/Tablet · Android/);
  assert.match(await tablet.locator('#screen').innerText(),/Interface only · not an AI worker/);
  await tap(tablet,'devices');
  for(const layout of ['compact','large','small','list']){
    await tap(tablet,'device-layout:'+layout);
    assert.ok(await tablet.locator('[data-act="device-layout:'+layout+'"][aria-pressed="true"]').count());
    if(layout==='compact')assert.equal(await tablet.locator('.deviceCompact [data-act^="node:"]').count(),6);
    if(layout==='large'||layout==='small')assert.equal(await tablet.locator('.deviceGrid.'+layout+' .deviceIconTile').count(),6);
  }
  await tap(tablet,'device-layout:small');
  await tablet.reload();await tablet.waitForSelector('#screen h1:has-text("Home")');await tap(tablet,'devices');
  assert.equal(await tablet.locator('.deviceGrid.small .deviceIconTile').count(),6);
  assert.equal(await tablet.locator('[data-act="register-interface"]').count(),0);
  await tap(tablet,'create');
  assert.equal(await tablet.locator('select option[value^="interface-"]').count(),0);
  await tap(tablet,'devices');await tap(tablet,'node:'+tabletId);
  await tap(tablet,'rename-interface:'+tabletId);
  await tablet.locator('#rename-interface [name=label]').fill('Tablet');
  await tablet.locator('#rename-interface [name=pin]').fill('1234');
  await tablet.locator('#rename-interface button').click();
  await tablet.waitForSelector('#overlay[hidden]',{state:'attached'});
  assert.match(await tablet.locator('#screen').innerText(),/Tablet/);
  await tap(tablet,'node:'+tabletId);await tap(tablet,'forget-interface:'+tabletId);
  await tablet.locator('#forget-interface [name=confirm]').check();
  await tablet.locator('#forget-interface [name=pin]').fill('1234');
  await tablet.locator('#forget-interface button').click();
  await tablet.waitForSelector('#overlay[hidden]',{state:'attached'});
  assert.match(await tablet.locator('#screen').innerText(),/5 of 5 online/);
  assert.equal(await tablet.locator('[data-act="register-interface"]').count(),1);
  assert.deepEqual(errors,[]);
});
