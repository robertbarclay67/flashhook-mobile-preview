const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),test=require('node:test');
const context=vm.createContext({window:{},TextDecoder,Blob});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../web/model-preview.js'),'utf8'),context);
const parse=context.window.ModelPreview.parse;
function fixture(edit=()=>{}){
  const g={asset:{version:'2.0'},buffers:[{byteLength:36}],bufferViews:[{buffer:0,byteLength:36}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3'}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],nodes:[{mesh:0}],scenes:[{nodes:[0]}],scene:0};edit(g);
  const json=Buffer.from(JSON.stringify(g).padEnd(Math.ceil(JSON.stringify(g).length/4)*4,' '));
  const bin=Buffer.alloc(36);[0,0,0,1,0,0,0,1,0].forEach((v,i)=>bin.writeFloatLE(v,i*4));
  const h=Buffer.alloc(20);h.write('glTF');h.writeUInt32LE(2,4);h.writeUInt32LE(28+json.length+bin.length,8);h.writeUInt32LE(json.length,12);h.write('JSON',16);
  const b=Buffer.alloc(8);b.writeUInt32LE(bin.length);b.write('BIN',4);
  const result=Buffer.concat([h,json,b,bin]);return result.buffer.slice(result.byteOffset,result.byteOffset+result.byteLength);
}
test('static triangle positions, indices and object centering',()=>{
  const m=parse(fixture());assert.equal(m.total,3);assert.equal(m.totalIndices,3);
  assert.deepEqual(Array.from(m.parts[0].pos),[-1,-1,0,1,-1,0,-1,1,0]);assert.deepEqual(Array.from(m.parts[0].indices),[0,1,2]);
});
test('node transforms are applied before normalization',()=>{
  const m=parse(fixture(g=>g.nodes[0].scale=[2,1,1]));assert.deepEqual(Array.from(m.parts[0].pos),[-1,-.5,0,1,-.5,0,-1,.5,0]);
});
test('external URI, compressed content, cyclic graph and invalid accessor bounds are refused',()=>{
  for(const change of [g=>g.buffers[0].uri='https://example.test',g=>g.extensionsRequired=['KHR_draco_mesh_compression'],g=>g.nodes[0].children=[0],g=>g.accessors[0].count=4,g=>g.meshes[0].primitives[0].mode=1]){
    assert.throws(()=>parse(fixture(change)));
  }
});
test('print scene selection renders only the requested plate geometry',()=>{
  const raw=fixture(g=>{g.extras={flashhookPrintPreview:true};g.nodes.push({mesh:0,scale:[2,1,1]});
    g.scenes=[{name:'Assembled',nodes:[0],extras:{kind:'assembled'}},{name:'Plate 1',nodes:[1],extras:{kind:'plate'}}];});
  assert.equal(context.window.ModelPreview.scenes(raw)[1].name,'Plate 1');
  assert.deepEqual(Array.from(parse(raw,1).parts[0].pos),[-1,-.5,0,1,-.5,0,-1,.5,0]);
  assert.throws(()=>parse(raw,2));
});
