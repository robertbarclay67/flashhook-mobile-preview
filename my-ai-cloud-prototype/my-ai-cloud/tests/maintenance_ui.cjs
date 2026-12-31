'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const code=fs.readFileSync(path.join(__dirname,'../web/app.js'),'utf8');
const html=fs.readFileSync(path.join(__dirname,'../web/index.html'),'utf8');
const css=fs.readFileSync(path.join(__dirname,'../web/style.css'),'utf8');
const installed='a'.repeat(40),offer='b'.repeat(40);
function fixture(){
  const els={},calls=[];
  const $=id=>els[id]??={value:'',hidden:false,disabled:false,textContent:'',
    addEventListener(){},focus(){},scrollIntoView(){}};
  const status={enabled:true,installed,current:installed,offer:null,checked:1,
    checking:false,auto:false,pending:null,note:''};
  let handler=async()=>status;
  const ctx=vm.createContext({$,formatTime:String,hideCode(){},window:{confirm:()=>true},
    api:async(route,data)=>{calls.push(JSON.parse(JSON.stringify(data)));return handler(data);}});
  vm.runInContext(code.slice(code.indexOf("let offeredRelease=''"),code.indexOf('// The slice review stays')),ctx);
  return {$,ctx,calls,status,setHandler(fn){handler=fn;}};
}
test('install button is always visible, disabled initially and when current',async()=>{
  assert.match(html,/<button[^>]+id="maintInstall"[^>]+disabled[^>]*>Install when idle<\/button>/);
  assert.match(css,/#maintInstall:disabled\{[^}]*background:#303b47/);
  const {$,ctx,status}=fixture();
  ctx.clearMaintenance();
  assert.equal($('maintInstall').disabled,true);
  await ctx.maintain('status');
  assert.equal($('maintTools').hidden,false);
  assert.equal($('maintInstall').hidden,false);
  assert.equal($('maintInstall').disabled,true);
  assert.match($('maintAvailability').textContent,/latest version installed/);
  ctx.showUpdates({...status,checked:2,offer});
  assert.equal($('maintInstall').disabled,false);
  assert.match($('maintAvailability').textContent,/Update available/);
  ctx.showUpdates({...status,checked:2,checking:true,offer});
  assert.equal($('maintInstall').disabled,true);
  ctx.showUpdates({...status,checked:3,note:'Offline',offer});
  assert.equal($('maintInstall').disabled,true);
  assert.match($('maintAvailability').textContent,/Offline/);
  ctx.showUpdates({...status,checked:2,offer});
  assert.equal($('maintInstall').disabled,true,'older poll must not restore offer');
  ctx.showUpdates({...status,checked:4,pending:{action:'install',commit:offer},offer});
  assert.equal($('maintInstall').disabled,true);
  assert.match($('maintAvailability').textContent,/queued/);
  ctx.showUpdates(null);
  assert.equal($('maintInstall').disabled,true);
  assert.match($('maintAvailability').textContent,/unavailable/);
});
test('manual check enables exact offer, in-flight or queued is disabled',async()=>{
  const {$,ctx,calls,status,setHandler}=fixture();
  await ctx.maintain('status');
  let finish;
  setHandler(()=>new Promise(resolve=>finish=resolve));
  $('maintPass').value='0123';
  const checking=ctx.maintain('check');
  assert.equal($('maintInstall').disabled,true);
  finish({...status,commit:offer,checked:2,offer});
  await checking;
  assert.equal($('maintInstall').disabled,false);
  assert.equal($('maintPass').value,'');
  setHandler(async()=>({...status,checked:2,offer,pending:{action:'install',commit:offer},queued:true}));
  $('maintPass').value='0123';
  await ctx.maintain('install');
  assert.equal(calls.at(-1).commit,offer);
  assert.equal(calls.at(-1).confirm,'INSTALL');
  assert.equal($('maintInstall').disabled,true);
  const count=calls.length;
  await ctx.maintain('install');
  assert.equal(calls.length,count);
});
