
'use strict';
// Phone-only integration test. HTTPS, models, devices and commands are fixtures.
const assert=require('node:assert/strict'),test=require('node:test');
const fs=require('node:fs'),path=require('node:path');
let chromium;
try{chromium=require('playwright').chromium;}
catch(e){if(e.code!=='MODULE_NOT_FOUND')throw e;}
const executablePath=process.env.FLASHHOOK_CHROMIUM||chromium?.executablePath();
const skip=!chromium||!executablePath||!fs.existsSync(executablePath)

test('mobile owner reviews scope, cancels, revokes and changes sharing without interrupting a form',{skip},async t=>{
  const s={demo:false,workflows:[],devices:{pc:{age:0}},nodes:[{id:'pc',transport:'local',label:'Workshop',capabilities:['shapecast']}],
    network:{transport:'tailscale',state:'connected',members:[{id:'pi',label:'Pi 4',scopes:[],legacy:false}]},
    sharing:{pc:{rule:{start:0,end:0,paused:false,prefer:false,minBattery:0,maxCpu:100,maxRam:100,minFreeMiB:0},holds:{}}}};
  const browser=await chromium.launch({executablePath,headless:true});
  t.after(()=>browser.close());
  const p=await browser.newPage({viewport:{width:360,height:800},isMobile:true,hasTouch:true});
  p.setDefaultTimeout(3000);
  const origin='https://cloud.test',errors=[],changes=[];
  p.on('pageerror',err=>errors.push(err.message));
  await p.route('**/*',route=>{
    const req=route.request(),u=new URL(req.url()),pathName=u.pathname;
    if(u.origin!==origin){errors.push('external request');return route.abort();}
    if(pathName.startsWith('/phone.'))return route.fulfill({path:path.join(__dirname,'../web',pathName.slice(1))});
    if(pathName==='/favicon.ico')return route.fulfill({status:204});
    if(pathName==='/api/session')return route.fulfill({json:{authorized:true,csrf:'fixture'}});
    assert.equal(req.headers()['x-flashhook-csrf'],'fixture');
    if(pathName==='/api/cloud/snapshot')return route.fulfill({json:s});
    if(['/api/cloud/sharing','/api/cloud/enrollment','/api/cloud/pairing','/api/cloud/inventory-refresh'].includes(pathName)){
      const b=req.postDataJSON();changes.push(b);
      if(b.action==='rename'){s.nodes.find(n=>n.id===b.id).label=b.name;return route.fulfill({json:{label:b.name}});}
      return route.fulfill({json:b.action==='invite-pin'?{code:'001122',expiresIn:300}:{ok:true}});
    }
    errors.push(pathName);return route.abort();
  });
  const tap=async k=>{const root=await p.locator('#overlay').isVisible()?p.locator('.dialog'):p.locator('#phone');await root.locator('[data-act="'+k+'"]').first().click();};
  const send=async id=>{
    await p.fill('#'+id+' [name="pin"]','1234');
    await p.click('#'+id+' button');
    await p.locator('#'+id).waitFor({state:'hidden'});
  };
  await p.goto(origin+'/phone.html');
  await tap('settings');
  assert.ok(await p.locator('#screen').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  await tap('private');await tap('invite');await tap('pair-pin');
  assert.equal(await p.locator('#issue [name=hostname],#issue input[type=checkbox]').count(),0);
  assert.equal(changes.length,0);
  await send('issue');
  assert.deepEqual(changes[0],{action:'invite-pin',pin:'1234'});
  assert.equal(await p.innerText('#privateCode'),'001122');
  await tap('withdraw');await send('withdraw');
  assert.equal(await p.locator('#privateCode').count(),0);
  assert.equal(changes[1].action,'cancel');
  await tap('settings');await tap('private');await tap('member:pi');await send('revoke');
  assert.deepEqual(changes[2],{action:'revoke',id:'pi',pin:'1234'});
  await tap('rules');await tap('rule:pc');
  await p.fill('[name=minFreeMiB]','6144');
  await p.fill('[name=start]','22:00');await p.fill('[name=end]','07:15');
  await p.check('[name=prefer]');
  s.network.state='checking';await p.evaluate(()=>window.refreshPhone());
  assert.equal(await p.inputValue('[name=minFreeMiB]'),'6144');
  assert.ok(await p.locator('.dialog').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  await send('rules');
  assert.deepEqual(changes[3],{node:'pc',pin:'1234',rule:{...s.sharing.pc.rule,start:1320,end:435,minFreeMiB:6144,prefer:true}});
  await tap('devices');await tap('invite');await tap('pair-pin');await send('issue');
  s.network.members.push({id:'new',hostname:'DESKTOP-TEST',label:'DESKTOP-TEST',scopes:['qwen','studio','inventory'],legacy:false});
  s.nodes.push({id:'new',original:'DESKTOP-TEST',label:'DESKTOP-TEST',transport:'outbound',capabilities:['qwen']});
  s.devices.new={age:0};
  await p.evaluate(()=>window.refreshPhone());
  assert.match(await p.innerText('.dialog'),/DESKTOP-TEST/);
  await tap('name-paired:new');
  await p.fill('#rename [name=alias]','LAPTOP');
  await p.click('#rename button');
  await p.waitForFunction(()=>document.querySelector('#screen').textContent.includes('LAPTOP'));
  assert.deepEqual(changes[5],{action:'rename',id:'new',name:'LAPTOP'});
  await tap('device-tab:tools');await tap('rescan');assert.deepEqual(changes[6],{node:'new'});
  assert.deepEqual(errors,[]);
});
