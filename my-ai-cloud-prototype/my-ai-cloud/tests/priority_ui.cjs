const test=require('node:test'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
test('priority preference uses enrolled host and renders server state',async()=>{
  const els={},calls=[];
  const $=id=>els[id]??={addEventListener(event,fn){this[event]=fn}};
  const code=fs.readFileSync(path.join(__dirname,'../web/app.js'),'utf8');
  const snapshot={nodes:[{id:'paired',label:'Laptop'},{id:'gpu',label:'DAMIEN'}],priority:{gpu:{enabled:false}}};
  const ctx=vm.createContext({$,snapshot,refresh:async()=>{},api:async(route,data)=>{calls.push([route,data]);return {enabled:true}}});
  vm.runInContext(code.slice(code.indexOf('let prioritySaving='),code.indexOf('function renderActivity(')),ctx);
  ctx.showPriority(snapshot);
  assert.match($('priorityTitle').textContent,/DAMIEN/);
  $('priorityEnabled').checked=true;
  await $('priorityEnabled').change();
  assert.equal(calls[0][0],'/api/cloud/priority');
  assert.equal(calls[0][1].node,'gpu');
  assert.equal(calls[0][1].enabled,true);
  ctx.showPriority({...snapshot,priority:{}});
  assert.equal($('priorityPanel').hidden,true);
});
