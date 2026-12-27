const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),test=require('node:test');
test('phone review requires explicit approval, survives refresh and clears after selection',async()=>{
  const elements={},posts=[];
  class E {
    constructor(){this.children=[]}
    append(el){this.children.push(el)}
    replaceChildren(...els){this.children=els}
    addEventListener(name,fn){this[name]=fn}
    setAttribute(k,v){this[k]=v}
    getContext(){return {drawImage(){}}}
    showModal(){this.open=true}
    close(){this.open=false}
  }
  const $=id=>elements[id]??=new E();
  const code=fs.readFileSync(path.join(__dirname,'../web/app.js'),'utf8');
  const ctx=vm.createContext({$,document:{createElement:()=>new E()},Blob,atob,createImageBitmap:async()=>({width:100,height:100,close(){}}),
    snapshot:{nodes:[{id:'gpu',transport:'local'}]},formatTime:String,attempt:async fn=>fn(),refresh:async()=>{},
    api:async(path,body)=>{
      assert.equal(path,'/api/cloud/references');
      if(body.action==='list')return {ticket:'one',jobId:'job',images:['AQ==','Ag==']};
      posts.push(body);
    }});
  vm.runInContext(code.slice(code.indexOf('function button('),code.indexOf('function formatTime('))+code.slice(code.indexOf('let choiceView='),code.indexOf('function render()')),ctx);
  const w={id:'boat',tasks:{asset:{state:'awaiting_selection',nodeId:'gpu',jobId:'job'}}};
  ctx.updateChoices(w);
  await $('loadChoices').click();
  const card=$('choices').children[1];
  card.children[0].click();
  assert.ok($('zoomChoice').open);
  assert.ok($('approveChoice').disabled);
  card.children[1].click();
  ctx.updateChoices(w);
  assert.equal(posts.length,0);
  await Promise.all([$('approveChoice').click(),$('approveChoice').click()]);
  assert.equal(posts.length,1);
  assert.equal(posts[0].index,1);
  assert.equal(posts[0].approved,true);
  w.tasks.asset.state='generating_shape';
  ctx.updateChoices(w);
  assert.ok($('choicePanel').hidden);
  assert.equal($('choices').children.length,0);
  assert.equal($('zoomChoice').open,false);
});
