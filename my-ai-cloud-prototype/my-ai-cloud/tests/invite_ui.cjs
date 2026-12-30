// Synthetic browser enrollment. Every request is intercepted before navigation.
const assert=require('node:assert/strict'), test=require('node:test');
const fs=require('node:fs'), path=require('node:path');
let chromium;
try{chromium=require('playwright').chromium;}catch(e){if(e.code!=='MODULE_NOT_FOUND')throw e;}
const executablePath=process.env.FLASHHOOK_CHROMIUM||chromium?.executablePath();
const skip=!chromium || !executablePath || !fs.existsSync(executablePath)
  ? 'Install Playwright and Chromium for the invitation test.' : false;

test('private invitation review, scope limits, expiry, cancellation, revocation and locked response',{skip},async t=>{
  const browser=await chromium.launch({executablePath,headless:true});
  t.after(()=>browser.close());
  const page=await browser.newPage({viewport:{width:360,height:800},isMobile:true,hasTouch:true});
  page.setDefaultTimeout(4000);
  const errors=[], calls=[], origin='https://fixture.test', code='ABCD1234EF56';
  const network={transport:'tailscale',state:'connected',members:[
    {id:'pc2',label:'Studio PC',legacy:false,scopes:['studio']},
    {id:'old',label:'Older device',legacy:true,scopes:[]}]};
  const snap={network,nodes:[{id:'host',label:'Fixture host',transport:'local',capabilities:['qwen','shapecast']}],
              demo:false,reservations:[],devices:{},workflows:[]};
  let expiresIn=1,delay=null,locked=false,fail=false;
  page.on('pageerror',e=>errors.push(e.message));
  page.on('dialog',dialog=>dialog.accept());
  await page.addInitScript(()=>{window.setInterval=()=>0;});
  await page.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url()),p=url.pathname;
    if(url.origin!==origin){errors.push('External request');return route.abort();}
    if(p==='/'||/^\/[a-z-]+\.(js|css)$/.test(p))
      return route.fulfill({path:path.join(__dirname,'../web',p==='/'?'index.html':p.slice(1))});
    if(p==='/favicon.ico')return route.fulfill({status:204});
    if(p==='/api/session')return route.fulfill({json:{authorized:true,csrf:'fixture-only'}});
    if(p==='/api/cloud/snapshot')return route.fulfill({json:snap});
    if(p==='/api/cloud/pairing'&&req.postDataJSON().action==='list')
      return route.fulfill({json:{active:false,workers:[]}});
    if(p==='/api/lock'){
      locked=true;
      return route.fulfill({status:503,json:{error:'Lock request could not be confirmed.'}});
    }
    if(p==='/api/cloud/enrollment'){
      if(req.method()!=='POST'||req.headers()['x-flashhook-csrf']!=='fixture-only') errors.push('Incorrect authentication');
      const data=req.postDataJSON();calls.push(data);
      if(fail)return route.fulfill({status:403,json:{error:'Must never be echoed '+code}});
      if(delay)await delay;
      if(data.action==='invite')return route.fulfill({json:{code,expiresIn}});
      if(data.action==='revoke')network.members=network.members.filter(m=>m.id!==data.id);
      return route.fulfill({json:{ok:true}});
    }
    errors.push(p);return route.abort();
  });
  await page.goto(origin);
  const poll=()=>page.evaluate(()=>refresh());
  const pin=()=>page.fill('#invitePin','1234');
  const issue=async()=>{await pin();await page.click('#inviteIssue');};
  const result=page.locator('#inviteResult');
  const shown=()=>page.locator('#inviteCode').getByText(code,{exact:true}).waitFor();
  const cleared=()=>page.waitForFunction(()=>document.getElementById('inviteCode').textContent==='');
  await page.click('#settingsPanel > summary');
  await page.click('#invitePanel > summary');
  assert.match(await page.innerText('#inviteLink'),/connected to Tailscale/i);
  assert.match(await page.innerText('#inviteMembers'),/Studio PC[\s\S]*Bambu Studio slicing[\s\S]*Legacy pairing/);
  assert.ok(await page.locator('#invitePanel').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  for(const name of ['','two names','host/URL','mé']){
    await page.fill('#inviteName',name);assert.ok(await page.isDisabled('#inviteIssue'));
  }
  await page.fill('#inviteName','PI');
  assert.match(await page.innerText('#inviteReview'),/PI · Basic activity only/);
  await page.click('#inviteIssue');assert.equal(calls.length,0);
  await issue();await shown();
  assert.deepEqual(calls[0],{action:'invite',pin:'1234',name:'PI',scopes:[]});
  assert.equal(await page.inputValue('#invitePin'),'');
  assert.ok(await page.isDisabled('#inviteName'));
  await cleared();assert.match(await result.innerText(),/expired/);
  expiresIn=300;
  await page.fill('#inviteName','Lab-PC_2.local');
  for(const k of ['qwen','studio','inventory'])await page.check('#invite-'+k);
  assert.match(await page.innerText('#inviteReview'),/Lab-PC_2.local.*Qwen.*Bambu.*inventory/);
  await issue();await shown();await poll();await shown();
  assert.deepEqual(calls[1],{action:'invite',pin:'1234',name:'Lab-PC_2.local',scopes:['qwen','studio','inventory']});
  await pin();await page.click('#inviteCancel');await page.getByText('Pending invitation cancelled.').waitFor();await cleared();
  assert.deepEqual(calls[2],{action:'cancel',pin:'1234'});
  await pin();await page.getByRole('button',{name:'Revoke access for Studio PC'}).click();
  await page.getByText('Device access revoked.').waitFor();
  assert.deepEqual(calls[3],{action:'revoke',pin:'1234',id:'pc2'});
  await page.getByRole('button',{name:'Revoke access for Studio PC'}).waitFor({state:'detached'});
  fail=true;
  await issue();await page.getByText(/Action unconfirmed/).waitFor();await cleared();
  assert.doesNotMatch(await page.innerText('#invitePanel'),/ABCD1234EF56/);
  fail=false;
  await issue();await shown();
  await page.click('#invitePanel > summary');await cleared();
  await page.click('#invitePanel > summary');
  network.state='offline';await poll();assert.match(await page.innerText('#inviteLink'),/offline/);
  network.state='unknown';await poll();assert.match(await page.innerText('#inviteLink'),/unavailable/);
  network.state='checking';await poll();assert.match(await page.innerText('#inviteLink'),/Checking/);
  snap.demo=true;await poll();assert.ok(await page.isHidden('#invitePanel'));
  snap.demo=false;await poll();
  await page.fill('#inviteName','Late-response');
  let resolve;delay=new Promise(r=>resolve=r);
  await issue();await page.waitForFunction(()=>document.getElementById('invitePin').disabled);
  await page.click('#lock');resolve();
  await page.waitForFunction(()=>!document.getElementById('invitePin').disabled);
  assert.ok(locked);await cleared();
  assert.equal(await page.inputValue('#inviteName'),'');
  assert.equal(await page.inputValue('#invitePin'),'');
  assert.deepEqual(errors,[]);
});
