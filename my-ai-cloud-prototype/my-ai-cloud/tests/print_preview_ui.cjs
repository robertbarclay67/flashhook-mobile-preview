// Local UI state test; synthetic response and renderer, no real browser or GPU.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),test=require('node:test');
test('mobile preview selection, settings invalidation, candidate download and fit coupon',async()=>{
  const els=new Map(),calls=[],downloads=[],renders=[],revisions=[];
  class El{
    constructor(id=''){this.id=id;this.value='';this.hidden=false;this.disabled=false;this.checked=false;this.handlers={};this.children=[];this.classList={toggle(){}};}
    append(...v){this.children.push(...v);} replaceChildren(...v){this.children=v;}
    addEventListener(t,fn){this.handlers[t]=fn;}setAttribute(k,v){this[k]=v;}
    cloneNode(){return new El(this.id);}replaceWith(e){els.set(this.id,e);}
    getContext(){return {fillRect(){},drawImage(){}};}
    click(){downloads.push(this.download);}
    checkValidity(){return true;}scrollIntoView(){}
    fire(t){return this.handlers[t]({preventDefault(){}});}
  }
  const el=id=>{if(!els.has(id))els.set(id,new El(id));return els.get(id);};
  const doc={getElementById:el,createElement:()=>new El(),createTextNode:s=>s};
  const scene=[{name:'Assembled model',kind:'assembled',parts:2,dimensionsMm:[120,40,40],colors:['#FFFFFF','#AA4400']},
    {name:'Plate 1',kind:'plate',parts:1,dimensionsMm:[40,40,40],colors:['#FFFFFF'],plateMm:[180,180,180]},
    {name:'Plate 2',kind:'plate',parts:1,dimensionsMm:[40,40,40],colors:['#AA4400'],plateMm:[180,180,180]}];
  const res=(data,binary=false)=>({ok:true,json:async()=>data,arrayBuffer:async()=>new ArrayBuffer(32)});
  const fetch=async(route,options)=>{
    calls.push({route,options});
    if(route==='/api/session')return res({authorized:false,csrf:'fixture'});
    if(route.includes('/api/print/info'))return res({projects:[]});
    if(route.includes('/api/print/assembly-info'))return res({revisions});
    if(route.includes('/api/print/assembly-inspect'))return res({pairs:[{id:'1-2',lower:1,upper:2}]});
    if(route.includes('/api/print/assembly-build')){
      const b=JSON.parse(options.body);
      revisions.unshift({revision:revisions.length+1,parent:b.parent,settings:b,joints:b.joints});
      return res({revisions});
    }
    if(route.includes('/api/print/assembly-preview')||route.includes('/api/print/assembly-download'))return res({},true);
    if(route.includes('/api/print/preview')||route.includes('/api/print/generate')||route.includes('/api/print/coupon'))return res({},true);
    throw Error('Unexpected '+route);
  };
  const context=vm.createContext({document:doc,fetch,Blob,TextDecoder,URL:{createObjectURL:()=> 'blob:test',revokeObjectURL(){}},setTimeout:fn=>fn(),setInterval:()=>0,Date,console,
    window:{ModelPreview:{scenes:()=>scene,open:async(c,raw,i,plate)=>{renders.push({i,plate});return {dispose(){},zoomIn(){},zoomOut(){},reset(){}};}}},location:{reload(){}}});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../web/app.js'),'utf8'),context);
  await new Promise(r=>setImmediate(r));
  vm.runInContext("csrf='fixture'; modelKey='fixture';modelReady=true; printKnown=true;",context);
  Object.assign(el('printMode'),{value:'no-ams'});el('printPrinter').value='a1-mini';el('printSize').value='120';el('printColors').value='4';el('pinDiameter').value='4';el('pinLength').value='8';
  vm.runInContext('syncPrint()',context);
  assert.equal(el('previewPrint').disabled,false);
  await el('previewPrint').fire('click');
  assert.equal(el('printPreviewBox').hidden,false);assert.equal(el('printScene').children.length,3);
  assert.equal(renders[0].i,0);
  el('printScene').value='2';await el('printScene').fire('change');
  assert.deepEqual(renders[1],{i:2,plate:true});
  assert.match(el('printSceneInfo').textContent,/180 × 180 × 180/);
  await el('makePrint').fire('click');assert.match(downloads[0],/no-ams-candidate.zip/);
  assert.equal(JSON.parse(calls.find(x=>x.route.includes('/api/print/generate')).options.body).sizeMm,120);
  el('printSize').value='100';el('printSize').fire('input');assert.equal(el('printPreviewBox').hidden,true);
  await el('couponPrint').fire('click');assert.match(downloads[1],/connector-fit-coupon.3mf/);
  el('cutEnabled').checked=true;el('cutHeight').value='73';el('cutTop').value='#b87333';el('cutBottom').value='#f1eadb';el('cutEnabled').fire('input');
  await el('findJoints').fire('click');
  el('jointPair').value='1-2';el('jointPair').fire('change');
  el('stageJoint').fire('click');assert.equal(el('saveAssembly').disabled,false);
  await el('saveAssembly').fire('click');el('assemblyRevision').value='1';
  await el('previewAssembly').fire('click');assert.match(el('printStatus').textContent,/revision 1/);
  await el('downloadAssembly').fire('click');assert.match(downloads[2],/assembly-r1.zip/);
  assert.equal(revisions[0].settings.manufacturing.height,73);
  el('cutEnabled').checked=false;el('cutEnabled').fire('input');
  await el('editAssembly').fire('click');assert.equal(el('cutEnabled').checked,true);assert.equal(Number(el('cutHeight').value),73);el('jointPair').value='1-2';el('jointPair').fire('change');
  assert.equal(Number(el('jointClearance').value),.4);
  el('jointClearance').value='.5';el('stageJoint').fire('click');await el('saveAssembly').fire('click');
  assert.equal(revisions[0].revision,2);assert.equal(revisions[0].parent,1);
  assert.equal(revisions[0].joints[0].clearance,.5);assert.equal(revisions[1].joints[0].clearance,.4);
  el('printMode').value='ams';el('printMode').fire('change');assert.equal(el('assemblyPlan').hidden,true);
});
