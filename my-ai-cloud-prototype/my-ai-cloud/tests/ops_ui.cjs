const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const src=fs.readFileSync(__dirname+'/../web/app.js','utf8');
const ctx=vm.createContext({});
vm.runInContext(src.slice(src.indexOf('function opsReport'),src.indexOf('let lastOps')),ctx);
test('export excludes identity, credentials, briefs and stale metrics',()=>{
  const s={nodes:[{id:'x',label:'secret'}],updates:{note:'secret',events:[{title:'secret',event:'ready'}]},
    devices:{x:{age:0,load:{cpu:3},vram:{totalMiB:8192,freeMiB:5701,at:10}}},
    workflows:[{brief:'secret',state:'needs_attention',review:{ticket:'secret'}}]};
  const r=ctx.opsReport(s,11000);
  assert.equal(r.devices[0].freeMiB,5701);
  assert.equal(r.attention,1);
  assert.equal(r.reviews,1);
  assert.ok(!JSON.stringify(r).includes('secret'));
  s.devices.x.age=30;
  assert.equal(ctx.opsReport(s,41000).devices[0].freeMiB,null);
});
