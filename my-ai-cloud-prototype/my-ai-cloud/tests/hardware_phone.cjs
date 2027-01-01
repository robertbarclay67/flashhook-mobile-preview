'use strict';
// DOM-free rendering assertions. The separate Playwright suite covers navigation.
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
test('hardware, stale readings and tool inventory are rendered without routing grants',()=>{
  const elements=new Map();
  function el(k){if(!elements.has(k))elements.set(k,{hidden:true,focus(){}});return elements.get(k);}
  const ctx=vm.createContext({document:{querySelector:el,addEventListener(){}},window:{addEventListener(){}}});
  let source=fs.readFileSync(path.join(__dirname,'../web/phone.js'),'utf8');
  const end=source.indexOf("$('#phone').addEventListener('click'");
  assert.ok(end>0);
  source=source.slice(0,end)+`globalThis.fixture={set(v,id){data=v;deviceId=id;deviceTab="overview";},tab(t){deviceTab=t;},inventory(filter="",kind="detected",category=""){inventoryModule=filter;toolFilter=kind;inventoryCategory=category;toolPage=0;return inventoryPage();},devicePage,qualificationPage,detailMetrics,qwenMetrics,inviteForm,verifyDisplay,setupInvite(ids,until){invitationMembers=new Set(ids);invitationUntil=until;}};})();`;
  vm.runInContext(source,ctx);
  const {fixture:f}=ctx, saved=Date.now()/1000;
  const device={age:0,load:{cpu:5,gpu:31,memory:27},inventory:{platform:'linux',arch:'x86_64',cpuThreads:12,
    ramMiB:8192,gpu:'amd',hardware:{sampledAt:saved,cpuModel:'AMD BC-250',gpuModel:'AMD Radeon Graphics',activeCUs:40,cuSource:'Vulkan',
      cpuTempC:45,gpuTempC:55,vramUsedMiB:2500,vramTotalMiB:8192,ramAvailableMiB:6300},
    tools:{qwen:{detected:true,compatible:true,shared:true,available:true},
    orca:{detected:true,compatible:false,shared:false,available:false,versionEvidence:{version:'2.3.0',source:'rpm'}},
    ollama:{detected:true,compatible:false,shared:false,available:false}}},performance:{operation:'write',sampledAt:saved,evalCount:50,evalNs:2e9,totalNs:3e9}};
  f.set({nodes:[{id:'bc',label:'BC-250',transport:'outbound',capabilities:['qwen']}],devices:{bc:device},
    workflows:[]},'bc');
  assert.doesNotMatch(f.devicePage(),/25\.0 tokens/);
  f.tab("hardware");
  assert.match(f.devicePage(),/25\.0 tokens\/s/);
  assert.match(f.devicePage(),/55 °C/);
  assert.match(f.detailMetrics(device,false),/stale or offline/);
  assert.doesNotMatch(f.detailMetrics(device,false),/55 °C/);
  assert.match(f.devicePage(),/40 CUs · Vulkan/);
  f.tab('tools');assert.match(f.devicePage(),/OrcaSlicer/);
  assert.match(f.inventory(),/BC-250 · Shared · available/);
  assert.match(f.inventory(),/BC-250 · Detected · adapter not qualified/);
  assert.match(f.qualificationPage(),/1 tool candidate · 1 runtime dependency/);
  assert.match(f.qualificationPage(),/Installed version 2.3.0 · RPM package/);
  assert.match(f.qualificationPage(),/Offline slice with known printer profile; no print/);
  assert.match(f.qualificationPage(),/Runtime dependency; Qwen is a separate adapter/);
  assert.match(f.inventory('', 'all', 'Mesh, modeling & CAD'),/Shapecast|Meshmixer|Blender/);
  assert.match(f.inventory('', 'prospect'),/Videosly.ai/);
  f.set({nodes:[{id:'bc',label:'BC-250',transport:'outbound',capabilities:['qwen']}],devices:{bc:device},workflows:[],network:{members:[]}},'bc');
  f.inviteForm();assert.match(el('.dialog').innerHTML,/Create pairing PIN/);
  assert.doesNotMatch(el('.dialog').innerHTML,/type="checkbox"|name="hostname"/);
  f.tab('tools');assert.match(f.devicePage(),/Rescan tools/);
  assert.match(f.inventory('flash','all'),/Flash-Hook/);
  assert.match(f.inventory('cortex','all'),/not M2 control adapters/);
  assert.match(f.inventory('r2','all'),/No automatic flash/);
});
