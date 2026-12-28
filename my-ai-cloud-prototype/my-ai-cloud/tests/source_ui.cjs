// Real mobile layout with synthetic Shapecast metadata and no printer access.
const assert = require('node:assert/strict');
const test = require('node:test');
const path = require('node:path');
const fs = require('node:fs');
let chromium;
try { chromium = require('playwright').chromium; }
catch (e) { if(e.code !== 'MODULE_NOT_FOUND') throw e; }
const executablePath = process.env.FLASHHOOK_CHROMIUM || chromium?.executablePath();
const skip = !chromium || !executablePath || !fs.existsSync(executablePath);
test('a completed job with two models requires an explicit source and a separate slicing decision',
  {skip,timeout:45000}, async t => {
    const browser = await chromium.launch({executablePath,headless:true});
    t.after(()=>browser.close());
    const page = await browser.newPage({viewport:{width:360,height:780},isMobile:true,hasTouch:true});
    page.setDefaultTimeout(6500);
    const errors = [], calls = [], origin = 'https://flashhook.test';
    const job = {id:'sample',brief:'Sample vessel',state:'completed',dispatchId:'item',
      tasks:{asset:{state:'completed',engine:'shapecast',nodeId:'host',jobId:'model'},
        writing:{state:'completed',nodeId:'host',output:'Saved'}}};
    const snap = {nodes:[{id:'host',label:'Coordinator',transport:'local',capabilities:['shapecast']}],
      demo:false,reservations:[],workflows:[job],slicing:{enabled:true,workers:[],jobs:{},batches:{}}};
    const sources = [{key:'a'.repeat(64),name:'Final GLB',sizeBytes:358400,final:true},
      {key:'b'.repeat(64),name:'GLB',sizeBytes:13631488,final:false}];
    let answer = {sources,attached:false}, hold, resolve;
    page.on('pageerror',e=>errors.push(e.message));
    await page.route('**/*',async route => {
      const req = route.request(), url = new URL(req.url()), p = url.pathname;
      if(url.origin!==origin) {errors.push('Unexpected origin');return route.abort();}
      if(p==='/' || /^\/[\w-]+\.(?:js|css)$/.test(p))
        return route.fulfill({path:path.join(__dirname,'../web',p==='/'?'index.html':p.slice(1))});
      if(p==='/favicon.ico')return route.fulfill({status:204});
      if(p==='/api/session')return route.fulfill({json:{authorized:true,csrf:'synthetic'}});
      if(p==='/api/cloud/snapshot')return route.fulfill({json:snap});
      if(p==='/api/preview/info/sample')return route.fulfill({json:{attached:false}});
      if(p==='/api/print/info/sample')return route.fulfill({json:{projects:[]}});
      if(p==='/api/cloud/slicing') {
        const data=req.postDataJSON();
        if(req.method()!=='POST' || req.headers()['x-flashhook-csrf']!=='synthetic')errors.push('Missing session check');
        calls.push(data);
        if(data.action==='batch-sources'){
          if(hold)await hold;
          return route.fulfill({json:answer});
        }
        if(data.action==='generate-all')return route.fulfill({json:{message:'Prepared.'}});
      }
      errors.push(p);
      return route.fulfill({status:400,json:{error:'Unexpected request'}});
    });
    await page.goto(origin);
    const $ = sel=>page.locator(sel);
    await $('#jumpPrint').click();
    assert.equal(await page.evaluate(()=>document.activeElement.id),'batchTitle');
    assert.equal(calls.length,0);
    await $('#batchAutoOptions summary').click();
    await $('#batchAuto').check();
    await $('#checkModels').click();
    const first=$('#sourceChoices button').first();
    await first.waitFor();
    assert.deepEqual(calls,[{action:'batch-sources',workflowId:'sample',jobId:'model'}]);
    assert.equal(await $('#batchAuto').isChecked(),false);
    assert.equal(await $('#batchAutoOptions').isVisible(),false);
    assert.match(await first.textContent(),/Final GLB.*358,400 bytes/);
    await $('#batchPin').fill('1234');
    assert.equal(await $('#batchGenerate').isDisabled(),true);
    await $('#sourceChoices button').last().click();
    await $('#batchPin').fill('1234');
    await first.click();
    assert.equal(await $('#batchPin').inputValue(),'');
    assert.equal(await $('#sourceChoices [aria-pressed=true]').count(),1);
    await page.evaluate(()=>refresh());
    assert.equal(await first.getAttribute('aria-pressed'),'true');
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= window.innerWidth),true);
    await $('#batchPin').fill('1234');
    await $('#batchGenerate').click();
    await page.waitForFunction(()=>document.getElementById('batchResult').textContent==='Prepared.');
    assert.equal(calls.length,2);
    const d = calls[1];
    assert.equal(d.action,'generate-all');
    assert.equal(d.sourceKey,sources[0].key);
    assert.equal(d.autoSend,false);
    assert.deepEqual(d.recipe,{method:'bands',cuts:[45,75],colors:['#B73129','#F4F1DC','#272933']});
    answer = {sources:[],attached:false};
    await $('#checkModels').click();
    await page.waitForFunction(()=>!document.getElementById('checkModels').disabled);
    await $('#batchPin').fill('1234');
    assert.equal(await $('#batchGenerate').isDisabled(),true);
    answer={sources,attached:false};
    hold = new Promise(done=>{resolve=done;});
    const pending=page.waitForRequest(req=>req.url().endsWith('/api/cloud/slicing'));
    await $('#checkModels').click();
    await pending;
    job.tasks.asset.jobId='replacement';
    await page.evaluate(()=>refresh());
    const done=page.waitForResponse(res=>res.url().endsWith('/api/cloud/slicing'));
    resolve();
    await done;
    await page.evaluate(()=>refresh());
    assert.equal(await $('#sourceChoices button').count(),0);
    assert.equal(await $('#batchPin').inputValue(),'');
    assert.deepEqual(errors,[]);
  });
