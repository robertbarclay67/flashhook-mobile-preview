const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const src=fs.readFileSync(__dirname+'/../web/app.js','utf8');
test('missing activity status stays unknown and does not imply running',()=>{
  const el=()=>({children:[],append(x){this.children.push(x)},replaceChildren(){this.children=[]}});
  const nodes={}, $=id=>nodes[id]??=el();
  const c=vm.createContext({$,document:{createElement:el}});
  vm.runInContext(src.slice(src.indexOf('function statusText'),src.indexOf('async function refresh')),c);
  for(const x of [undefined,null,42,' '])assert.equal(c.statusText(x),'Status unavailable');
  assert.equal(c.statusText('needs_attention'),'needs attention');
  c.renderActivity({nodes:[{id:'local',label:'Host'}],workflows:[{id:'1',brief:'Example',assetAttempts:[{nodeId:'local'}],tasks:{asset:{nodeId:'local',jobId:'x'},writing:{nodeId:'local',started:1}}}]});
  assert.match(JSON.stringify($('taskLog')),/Status unavailable/);
  assert.doesNotMatch(JSON.stringify($('deviceGrid')),/Status unavailable/);
  assert.match($('activityStamp').textContent,/Updated/);
});
