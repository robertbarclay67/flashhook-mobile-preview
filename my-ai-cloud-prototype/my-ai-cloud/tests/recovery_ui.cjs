const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),test=require('node:test');
test('mobile image recovery previews bytes and queues only the selected profile',async()=>{
  const elements={},calls=[];
  const $=id=>elements[id]??={addEventListener(k,f){this[k]=f;}};
  const code=fs.readFileSync(path.join(__dirname,'../web/app.js'),'utf8');
  const ctx=vm.createContext({$,Blob,atob,createImageBitmap:async()=>({close(){}}),snapshot:{demo:false},drawReference:()=>{},refresh:async()=>{},say:()=>{},
    api:async(path,body)=>{
      assert.equal(path,'/api/cloud/recover-image');
      calls.push(body);
      return {ticket:'one',failedJob:'old',image:'AQ==',reference:{file:'second'}};
    }});
  vm.runInContext(code.slice(code.indexOf('let recoveryView='),code.indexOf('let choiceView=')),ctx);
  const w={id:'boat',tasks:{asset:{state:'failed',jobId:'old'},writing:{state:'completed'}}};
  ctx.updateRecovery(w);
  assert.equal($('retryPanel').hidden,false);
  await $('inspectFailure').click();
  assert.match($('retryStatus').textContent,/second/);
  assert.equal(calls.length,1);
  $('retryMode').value='geometry';
  await Promise.all([$('queueRetry').click(),$('queueRetry').click()]);
  assert.equal(calls.length,2);
  assert.equal(calls[1].action,'queue');
  assert.equal(calls[1].mode,'geometry');
  assert.equal(calls[1].approved,undefined);
  assert.equal(calls[1].releaseQwen,false);
  w.retrySource={}; w.tasks.asset.state='queued';
  ctx.updateRecovery(w);
  assert.ok($('retryPanel').hidden);
  assert.match($('approvalLabel').textContent,/completed writing/);
});

test('retry guidance keeps the writing and never implies a new plan',()=>{
  const elements={};
  const $=id=>elements[id]??={classList:{toggle(){}},setAttribute(){}};
  const code=fs.readFileSync(path.join(__dirname,'../web/app.js'),'utf8');
  const ctx=vm.createContext({$,dirty:false});
  vm.runInContext(code.slice(code.indexOf('function showStage'),code.indexOf('let recoveryView=')),ctx);
  const w={retrySource:{file:'second'},state:'awaiting_review',tasks:{asset:{state:'awaiting_review'}}};
  ctx.showStage(w);
  assert.match($('stageHint').textContent,/Queue for validation and review/);
  w.state='awaiting_approval';
  ctx.showStage(w);
  assert.match($('stageHint').textContent,/one new Shapecast job/);
  assert.doesNotMatch($('stageHint').textContent,/both tasks/);
});
