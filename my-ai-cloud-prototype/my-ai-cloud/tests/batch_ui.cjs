// Optional mobile integration test. Run with Node, Playwright and Chromium.
// FLASHHOOK_CHROMIUM can point to an installed Chromium executable.
// All HTTP requests are intercepted. No service, printer or slicer is used.
const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const {createHash} = require('node:crypto');
let chromium;
try { chromium = require('playwright').chromium; }
catch (error) { if (error.code !== 'MODULE_NOT_FOUND') throw error; }
const executablePath = process.env.FLASHHOOK_CHROMIUM || chromium?.executablePath();
const skip = !chromium || !executablePath || !fs.existsSync(executablePath)
  ? 'Install Playwright and Chromium for the mobile batch test.' : false;
const hash = raw => createHash('sha256').update(raw).digest('hex');
const files = {stl:'synthetic single', ams:'synthetic assembled', 'no-ams':'synthetic parts', parts:'synthetic separate',all:'synthetic bundle'};
const modes = ['stl','ams','no-ams'];

// Minimal generated print scene with an assembly and bed/grid/part plate nodes.
function preview(plates) {
  const extras = {dimensionsMm:[150,72,58],colors:['#b73129'],parts:1};
  const glb = {asset:{version:'2.0'},extras:{flashhookPrintPreview:true},buffers:[{byteLength:36}],
    bufferViews:[{buffer:0,byteLength:36}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3'}],
    meshes:[{primitives:[{attributes:{POSITION:0}}]}],nodes:[{mesh:0},{mesh:0},{mesh:0}],
    scenes:[{nodes:[0],extras:{...extras,kind:'assembled'}},
      ...plates.map(p=>({nodes:[0,1,2],extras:{...extras,kind:'plate',colors:p.colors}}))]};
  const text = JSON.stringify(glb), json = Buffer.from(text.padEnd(Math.ceil(text.length/4)*4));
  const binary = Buffer.alloc(36);
  [0,0,0,1,0,0,0,1,0].forEach((n,i)=>binary.writeFloatLE(n,i*4));
  const head = Buffer.alloc(20),bin = Buffer.alloc(8);
  head.write('glTF');head.writeUInt32LE(2,4);head.writeUInt32LE(28+json.length+binary.length,8);
  head.writeUInt32LE(json.length,12);head.write('JSON',16);
  bin.writeUInt32LE(binary.length);bin.write('BIN',4);
  return Buffer.concat([head,json,bin,binary]);
}

function fixture() {
  return {
    nodes:[{id:'host',label:'Coordinator',transport:'local',capabilities:['shapecast']},
      {id:'laptop',label:'Laptop',transport:'outbound',capabilities:['qwen']}],
    demo:false, reservations:[],
    workflows:[{id:'boat',brief:'Sample vessel',state:'completed',dispatchId:'known',retrySource:{file:'ref2'},
      tasks:{asset:{state:'completed',engine:'shapecast',nodeId:'host',jobId:'model2'},
        writing:{state:'completed',nodeId:'laptop',output:'Already completed'}}}],
    slicing:{enabled:true,workers:[{id:'laptop',label:'Laptop',ready:true,printers:['x1c','a1-mini']}],
      jobs:{},batches:{}}
  };
}

function prepare(input) {
  const b = {id:'batch1',workflowId:'boat',jobId:'model2',stage:'prepared',printer:input.printer,
    sizeMm:input.sizeMm,recipe:input.recipe,color:input.color,label:'',node:'',autoSend:false,
    message:'Review each version separately.',profile:'bambu-pla-04-020-textured-v1',variants:{}};
  for (const mode of modes) {
    const colors = mode === 'stl' ? [input.color] : input.recipe.colors;
    const plates = (mode === 'no-ams' ? colors.map(c=>[c]) : [colors]).map((partColors,i) => ({
      id:mode+'-'+i,plate:i+1,batch:b.id,mode,jobId:b.jobId,stage:'ready',node:'',colors:partColors,
      printer:b.printer,label:'',sizeMm:b.sizeMm,profile:b.profile,workflowId:b.workflowId,message:'Ready to send.'
    }));
    b.variants[mode] = {plates, stage:'ready',colors,dimensions:[150,72,58],notes:['Synthetic test only.'],
      modelSha:hash(preview(plates)),sha256:hash(files[mode])};
  }
  b.variants['no-ams'].partsSha = hash(files.parts);
  return b;
}

function transition(v,stage) {
  v.stage = stage;
  for (const p of v.plates) {
    Object.assign(p,{stage,node:'laptop',label:'Laptop',message:stage});
    if (stage === 'review') p.stats = {sha256:hash(p.id),version:'2',time:'1h 7m',layers:210,
      preview:'First layer',filament:'28 g'};
  }
}

async function mobile(t,snap) {
    const browser = await chromium.launch({executablePath,headless:true});
    t.after(()=>browser.close());
    const page = await browser.newPage({viewport:{width:360,height:800},isMobile:true,hasTouch:true,acceptDownloads:true});
    page.setDefaultTimeout(4200);
    const calls = [], errors = [];
    const origin = 'https://flashhook.test';
    const png = await page.evaluate(()=>{
      const c=document.createElement('canvas');
      c.width=c.height=512;
      const ctx=c.getContext('2d');
      ctx.fillStyle='#d94144';ctx.fillRect(90,90,220,180);
      return c.toDataURL('image/png').split(',')[1];
    });
    page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',async route=>{
      const req=route.request(), url=new URL(req.url()), p=url.pathname;
      if(url.origin!==origin) {errors.push('Unexpected origin');return route.abort();}
      if(p==='/' || /^\/(model-preview\.js|print-batch\.js|print-review\.css|print-source\.js|style\.css|app\.js)$/.test(p))
        return route.fulfill({path:path.join(__dirname,'../web',p==='/'?'index.html':p.slice(1))});
      if(p==='/favicon.ico')return route.fulfill({status:204});
      if(p==='/api/session')return route.fulfill({json:{authorized:true,csrf:'synthetic'}});
      if(p==='/api/cloud/snapshot')return route.fulfill({json:snap});
      if(p==='/api/preview/info/boat')return route.fulfill({json:{attached:true,bytes:1024}});
      if(p==='/api/print/info/boat')return route.fulfill({json:{projects:[]}});
      if(p==='/api/cloud/slicing') {
        const data=req.postDataJSON();
        if (req.method() !== 'POST' || req.headers()['x-flashhook-csrf'] !== 'synthetic')
          errors.push('Slicing request lacks a session check.');
        if (['batch-download','batch-preview','batch-model'].includes(data.action) && data.pin !== undefined)
          errors.push('Preview or download sent an unnecessary PIN.');
        calls.push(data);
        const v=snap.slicing.batches.boat?.variants[data.mode];
        switch(data.action) {
          case 'generate-all':
            snap.slicing.batches.boat=prepare(data);
            return route.fulfill({json:{id:'batch1',stage:'waiting'}});
          case 'batch-model':
            return route.fulfill({body:preview(v.plates),contentType:'model/gltf-binary'});
          case 'batch-download':
            return route.fulfill({body:files[data.mode],contentType:'application/octet-stream'});
          case 'batch-send':
            transition(v,'review');
            return route.fulfill({json:{stage:'queued'}});
          case 'batch-retry':
            transition(v,'queued');
            v.retryable=false;
            return route.fulfill({json:{stage:'queued'}});
          case 'batch-preview':
            return route.fulfill({json:{png,samples:[{layer:175,png}],sha256:hash(data.mode==='ams'?'stale':data.plate)}});
          case 'batch-approve':
          case 'batch-reject':
            transition(v,data.action==='batch-approve'?'approved':'rejected');
            return route.fulfill({json:{stage:v.stage}});
        }
      }
      errors.push(p);
      return route.fulfill({status:400,json:{error:'Unexpected request'}});
    });
    await page.goto(origin);
    return {page,calls,errors};
}

test('phone retries only the cancelled AMS version on the chosen laptop, without preparing files or printing',
  {skip,timeout:45000},async t=>{
    const snap=fixture();
    const batch=snap.slicing.batches.boat=prepare({
      printer:'x1c',sizeMm:150,color:'#B73129',
      recipe:{method:'bands',cuts:[45,75],colors:['#B73129','#F4F1DC','#272933']}
    });
    for(const v of Object.values(batch.variants))transition(v,'cancelled');
    batch.variants.ams.retryable=true;
    batch.variants['no-ams'].retryable=false;
    const {page,calls,errors}=await mobile(t,snap);
    const $=s=>page.locator(s), ams=$('#batchVariant-ams');
    const retry=ams.getByRole('button',{name:'Retry slicing',exact:true});
    const pin=ams.locator('input[type=password]:not(#batchHostPin)');
    await $('#batchTab-ams').click();
    await ams.locator('.batchScene canvas').waitFor({state:'visible'});
    // Neither a cancelled stage alone nor a denied retry gets this control.
    assert.equal(await $('#batchCards [data-action=retry]').count(),1);
    assert.ok(await retry.isDisabled());
    assert.ok(await ams.evaluate(root=>root.querySelector('[data-action=retry]').getBoundingClientRect().bottom
      <=root.querySelector('.batchScene').getBoundingClientRect().top));
    assert.ok(await $('#batchPanel').evaluate(p=>p.scrollWidth<=p.clientWidth+1));
    await pin.fill('1234');
    await $('#batchNode').selectOption('laptop');
    assert.equal(await pin.inputValue(),'');
    await pin.fill('12X4');
    assert.ok(await retry.isDisabled());
    await pin.fill('0123');
    await $('#batchTab-no-ams').click();
    assert.equal(await pin.inputValue(),'');
    await $('#batchTab-ams').click();
    assert.ok(await retry.isDisabled());
    await pin.fill('0123');
    assert.ok(await retry.isEnabled());
    await retry.evaluate(btn=>{btn.click();btn.click();});
    await ams.getByText('Queued',{exact:true}).first().waitFor();
    assert.equal(await ams.locator('[data-action=retry]').count(),0);
    assert.deepEqual(calls.filter(c=>c.action!=='batch-model'),[{
      workflowId:'boat',id:'batch1',action:'batch-retry',mode:'ams',node:'laptop',
      plateIds:['ams-0'],pin:'0123'
    }]);
    assert.equal(await $('#batchCount').textContent(),'3 / 3 files');
    for(const mode of ['stl','no-ams'])assert.equal(batch.variants[mode].stage,'cancelled');
    assert.deepEqual(errors,[]);
  });

test('phone prepares three files, downloads independently and approves only the reviewed variant',
  {skip,timeout:45000},async t=>{
    const snap=fixture(), {page,calls,errors}=await mobile(t,snap);
    const $ = selector=>page.locator(selector);
    const panel=$('#batchPanel');
    try {
      await panel.waitFor({state:'visible'});
      const select=async selector=>$(selector).inputValue();
      assert.equal(await select('#batchPrinter'),'x1c');
      assert.equal(await select('#batchSize'),'150');
      assert.equal(await select('#batchMethod'),'bands');
      assert.equal(await $('#batchAuto').isChecked(),false);
      await $('#batchPin').fill('012');
      if(await $('#batchGenerate').isEnabled())await $('#batchGenerate').click();
      assert.equal(calls.length,0);
      await $('#batchPin').fill('0123');
      await $('#batchGenerate').click();
      await $('#batchVariant-stl').waitFor({state:'visible'});
      assert.equal(calls.length,1);
      const action=calls[0];
      assert.equal(action.action,'generate-all');
      assert.equal(action.autoSend,false);
      assert.equal(action.workflowId,'boat');
      assert.equal(action.jobId,'model2');
      assert.equal(action.pin,'0123');
      assert.equal(action.sizeMm,150);
      assert.deepEqual(action.recipe.cuts,[45,75]);
      assert.equal(action.recipe.colors.length,3);
      assert.equal(await select('#batchPin'),'');
      const variant=mode=>$('#batchVariant-'+mode);
      const control=(mode,action)=>variant(mode).locator('[data-action="'+action+'"]');
      const choose=async mode=>{
        const tab=$('#batchCompare [role=tab][data-mode="'+mode+'"]');
        await tab.click();
        assert.equal(await tab.getAttribute('aria-selected'),'true');
        assert.equal(await $('#batchCards [role=tabpanel]:visible').count(),1);
        await variant(mode).locator('.batchScene canvas').waitFor({state:'visible'});
        assert.equal(await $('#batchCards .batchScene canvas').count(),1);
      };
      const download=async (button,mode,extension)=>{
        const [file]=await Promise.all([page.waitForEvent('download'),button.click()]);
        assert.match(file.suggestedFilename(),extension);
        assert.equal(fs.readFileSync(await file.path(),'utf8'),files[mode]);
        assert.equal(calls.at(-1).action,'batch-download');
        assert.equal(calls.at(-1).mode,mode);
      };
      await download($('#batchAll'),'all',/\.zip$/i);
      for(const mode of modes) {
        await choose(mode);
        await download(control(mode,'download'),mode,mode==='stl'?/\.stl$/i:/\.3mf$/i);
      }
      assert.equal(await select('.batchScene select'),'0');
      const sample=preview(snap.slicing.batches.boat.variants['no-ams'].plates);
      assert.deepEqual(await page.evaluate(bytes=>{
        const raw=new Uint8Array(bytes).buffer;
        return [ModelPreview.parse(raw,1).parts.length,ModelPreview.parse(raw,1,true).parts.length];
      },Array.from(sample)),[3,1]);
      await control('no-ams','next').click();
      assert.equal(await select('.batchScene select'),'1');
      const plate=control('no-ams','plate');
      await plate.click();
      assert.equal(await plate.getAttribute('aria-pressed'),'true');
      await $('.batchScene select').selectOption('3');
      assert.equal(await plate.getAttribute('aria-pressed'),'false');
      assert.ok(await control('no-ams','next').isDisabled());
      assert.equal(calls.filter(c=>c.action==='batch-send').length,0);
      await download(control('no-ams','parts'),'parts',/\.zip$/i);
      const phoneWidth=()=>panel.evaluate(el=>el.scrollWidth<=el.clientWidth+1 && el.getBoundingClientRect().right<=innerWidth+1);
      assert.ok(await phoneWidth(),'The three cards should fit a phone screen.');
      const pin=mode=>variant(mode).locator('input[type=password]:not(#batchHostPin)');
      await choose('stl');
      await $('#batchNode').selectOption('laptop');
      await pin('stl').fill('0123');
      // Switching versions clears the prior action. A disappearing target never
      // silently becomes "any available device", even after it comes back.
      await choose('ams');
      assert.equal(await pin('stl').inputValue(),'');
      await choose('stl');
      await pin('stl').fill('0123');
      const laptop=snap.slicing.workers.pop();
      await page.evaluate(()=>refresh());
      await page.waitForFunction(()=>document.getElementById('batchNode').value==='');
      assert.equal(await pin('stl').inputValue(),'');
      assert.ok(await control('stl','send').isDisabled());
      snap.slicing.workers.push(laptop);
      await page.evaluate(()=>refresh());
      await $('#batchNode option[value=laptop]').waitFor({state:'attached'});
      assert.equal(await select('#batchNode'),'');
      await $('#batchNode').selectOption('laptop');
      await pin('stl').fill('0123');
      await control('stl','send').evaluate(b=>{b.click();b.click();});
      await control('stl','preview').first().waitFor({state:'visible'});
      const sent=calls.find(c=>c.action==='batch-send');
      assert.equal(sent.node,'laptop');
      assert.equal(sent.mode,'stl');
      assert.equal(await pin('stl').inputValue(),'');
      assert.ok(await control('stl','approve').isDisabled());
      await control('stl','preview').first().click();
      await variant('stl').locator('.batchLayers canvas').waitFor({state:'visible'});
      await control('stl','layer').last().click();
      await variant('stl').getByText(/Layer 175 of 210/).waitFor();
      await variant('stl').locator('input[type=checkbox]').check();
      await pin('stl').fill('0123');
      await control('stl','approve').click();
      await control('stl','approve').waitFor({state:'hidden'});
      const approvals=calls.filter(c=>c.action==='batch-approve');
      assert.equal(approvals.length,1);
      assert.equal(approvals[0].mode,'stl');
      assert.equal(approvals[0].checked,true);
      assert.deepEqual(approvals[0].hashes,[hash('stl-0')]);
      assert.equal(calls.filter(c=>c.action==='batch-send').length,1);
      await control('stl','open').waitFor();
      assert.equal(calls.some(c=>c.action==='batch-open'),false);
      // A stale preview must not enable approval even with valid user confirmation.
      await choose('ams');
      await pin('ams').fill('0123');
      await control('ams','send').click();
      await control('ams','preview').first().click();
      await variant('ams').getByText(/slice changed/).waitFor();
      await variant('ams').locator('input[type=checkbox]').check();
      await pin('ams').fill('0123');
      assert.ok(await control('ams','approve').isDisabled());
      await control('ams','reject').click();
      await control('ams','reject').waitFor({state:'hidden'});
      assert.equal(calls.at(-1).mode,'ams');
      assert.equal(calls.at(-1).action,'batch-reject');

      // Every plate must be reviewed. One valid preview cannot release all three.
      await choose('no-ams');
      await pin('no-ams').fill('0123');
      await control('no-ams','send').click();
      await variant('no-ams').locator('input[type=checkbox]').check();
      await pin('no-ams').fill('0123');
      const previews=control('no-ams','preview');
      assert.equal(await previews.count(),3);
      assert.match(await variant('no-ams').innerText(),/3 h 21 min · 84 g/);
      for(let i=0;i<3;i++){
        assert.ok(await control('no-ams','approve').isDisabled());
        await previews.nth(i).click();
        await variant('no-ams').locator('.batchLayers canvas').nth(i).waitFor({state:'visible'});
      }
      assert.ok(await control('no-ams','approve').isEnabled());
      assert.equal(calls.filter(c=>c.action==='batch-approve').length,1);
      assert.ok(await phoneWidth(),'Review samples and controls fit a phone.');
      await $('#batchCompare [data-mode=no-ams]').press('Home');
      assert.equal(await $('#batchCompare [data-mode=stl]').getAttribute('aria-selected'),'true');
      assert.equal(await pin('no-ams').inputValue(),'');
      await page.evaluate(()=>clearSlices());
      assert.equal(await $('#batchCards [role=tabpanel]').count(),0);
      assert.equal(await $('#batchCompare button').count(),0);
      assert.equal(await $('#batchTargetHome #batchTarget').count(),1);
      assert.deepEqual(errors,[]);
    } catch (error) {
      t.diagnostic(JSON.stringify({errors, notice:await $('#notice').textContent(),actions:calls.map(c=>c.action),
        panel:(await panel.count()) ? (await panel.innerText()).slice(0,1200) : 'missing'}));
      throw error;
    }
  });
