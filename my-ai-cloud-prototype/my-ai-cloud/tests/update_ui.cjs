const test=require('node:test'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
test('mobile maintenance banner differentiates available, queued, rollback and paused',()=>{
  const nodes={}, $=id=>nodes[id]??={};
  const s=fs.readFileSync(path.join(__dirname,'../web/app.js'),'utf8');
  const ctx=vm.createContext({$,formatTime:String});
  vm.runInContext(s.slice(s.indexOf("let offeredRelease=''"),s.indexOf("$('updateNotice').addEventListener(")),ctx);
  ctx.showUpdates({auto:false,installed:'a'.repeat(40),offer:'b'.repeat(40),checked:1});
  assert.match($('updateNotice').textContent,/available/);
  ctx.showUpdates({auto:true,pending:{action:'install',commit:'abcdef012345'}});
  assert.match($('updateNotice').textContent,/waiting for idle/);
  assert.equal($('maintCancel').hidden,false);
  ctx.showUpdates({auto:false,pending:{action:'rollback'}});
  assert.match($('updateNotice').textContent,/Rollback/);
  ctx.showUpdates({auto:false});
  assert.equal($('updateNotice').hidden,true);
  assert.equal($('maintEnable').hidden,false);
});
