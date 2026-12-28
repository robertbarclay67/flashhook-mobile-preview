'use strict';
// Local, dependency-free static GLB viewer. No CDN, external URI, or engine calls.
window.ModelPreview = (() => {
  const fail = message => { throw new Error(message || 'Unsupported GLB geometry. Re-export as an uncompressed GLB.'); };
  const identity = () => [1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1];
  const mul = (a,b) => Array.from({length:16},(_,i)=>[0,1,2,3].reduce((s,k)=>s+a[k*4+i%4]*b[Math.floor(i/4)*4+k],0));
  const transform = (m,x,y,z,w=1) => [m[0]*x+m[4]*y+m[8]*z+m[12]*w,m[1]*x+m[5]*y+m[9]*z+m[13]*w,m[2]*x+m[6]*y+m[10]*z+m[14]*w];
  const cross = (a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  function matrix(n) {
    if(n.matrix) {if(n.matrix.length!==16||!n.matrix.every(Number.isFinite)) fail();return n.matrix;}
    const [x,y,z,w]=n.rotation||[0,0,0,1], [a,b,c]=n.scale||[1,1,1], [u,v,t]=n.translation||[0,0,0];
    return [(1-2*y*y-2*z*z)*a,(2*x*y+2*z*w)*a,(2*x*z-2*y*w)*a,0,
      (2*x*y-2*z*w)*b,(1-2*x*x-2*z*z)*b,(2*y*z+2*x*w)*b,0,
      (2*x*z+2*y*w)*c,(2*y*z-2*x*w)*c,(1-2*x*x-2*y*y)*c,0,u,v,t,1];
  }
  function document(raw) {
    const d=new DataView(raw);
    if(raw.byteLength<28||raw.byteLength>32*1024*1024||d.getUint32(0,true)!==0x46546c67||d.getUint32(4,true)!==2||d.getUint32(8,true)!==raw.byteLength)fail('Invalid GLB container.');
    const j=d.getUint32(12,true), end=20+j;
    if(j>2*1024*1024||end+8>raw.byteLength||d.getUint32(16,true)!==0x4e4f534a||d.getUint32(end+4,true)!==0x004e4942||end+8+d.getUint32(end,true)!==raw.byteLength)fail();
    const g=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(new Uint8Array(raw,20,j)));
    if(g.asset?.version!=='2.0'||g.extensionsRequired?.length||g.buffers?.length!==1||JSON.stringify(g).includes('"uri"'))fail('External or compressed GLB content is not supported.');
    return {g,bin:new DataView(raw,end+8,d.getUint32(end,true))};
  }
  function scenes(raw) {
    const {g}=document(raw);
    if(g.extras?.flashhookPrintPreview!==true||!Array.isArray(g.scenes)||!g.scenes.length||g.scenes.length>129)fail('Invalid print preview scenes.');
    return g.scenes.map(s=>({name:s.name,...s.extras}));
  }
  function parse(raw,sceneIndex,partOnly=false) {
    const {g,bin}=document(raw);
    function view(i) {
      const v=g.bufferViews?.[i], start=v?.byteOffset||0;
      if(!v||v.buffer!==0||!Number.isSafeInteger(start)||!Number.isSafeInteger(v.byteLength)||start<0||v.byteLength<0||start+v.byteLength>bin.byteLength)fail();
      return {v,start};
    }
    function accessor(i, types) {
      const a=g.accessors?.[i];
      if(!a||a.sparse||!types.includes(a.type)||!Number.isSafeInteger(a.count)||a.count<1||a.count>3000000)fail();
      const n={SCALAR:1,VEC2:2,VEC3:3,VEC4:4}[a.type], format={5121:[1,'getUint8',255],5123:[2,'getUint16',65535],5125:[4,'getUint32',4294967295],5126:[4,'getFloat32',1]}[a.componentType];
      if(!format)fail();
      const [size,get,max]=format,{v,start}=view(a.bufferView),offset=a.byteOffset||0,stride=v.byteStride||size*n;
      if(!Number.isSafeInteger(offset)||!Number.isSafeInteger(stride)||offset<0||stride<size*n||offset+(a.count-1)*stride+size*n>v.byteLength)fail();
      const out=a.type==='SCALAR'?new Uint32Array(a.count):new Float32Array(a.count*n);
      if(a.type==='SCALAR'&&(a.componentType===5126||a.normalized))fail();
      if(a.type!=='SCALAR'&&a.componentType!==5126&&!a.normalized)fail();
      for(let k=0;k<a.count;k++)for(let c=0;c<n;c++){
        const value=bin[get](start+offset+k*stride+c*size,true)/(a.normalized?max:1);
        if(!Number.isFinite(value))fail();out[k*n+c]=value;
      }
      return {out,n,count:a.count};
    }
    let total=0, totalIndices=0, visits=0;const parts=[],lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
    function walk(index,parent,ancestors) {
      if(++visits>1024||ancestors.length>64||ancestors.includes(index))fail();
      const node=g.nodes?.[index];if(!node)fail();
      const m=mul(parent,matrix(node));
      if(!m.every(Number.isFinite)||node.skin!==undefined||node.weights)fail('Skinned or morph-target models need a static GLB export.');
      if(node.mesh!==undefined){
        const mesh=g.meshes?.[node.mesh];if(!mesh||mesh.weights)fail();
        for(const p of mesh.primitives){
          if(parts.length>=(g.extras?.flashhookPrintPreview===true?130:128)||(p.mode!==undefined&&p.mode!==4)||p.targets||p.extensions?.KHR_draco_mesh_compression)fail();
          const pos=accessor(p.attributes.POSITION,['VEC3']);
          if((total+=pos.count)>1000000)fail('Model exceeds the mobile preview geometry limit.');
          const norm=p.attributes.NORMAL===undefined?null:accessor(p.attributes.NORMAL,['VEC3']);
          const uv=p.attributes.TEXCOORD_0===undefined?null:accessor(p.attributes.TEXCOORD_0,['VEC2']);
          const col=p.attributes.COLOR_0===undefined?null:accessor(p.attributes.COLOR_0,['VEC3','VEC4']);
          if([norm,uv,col].some(a=>a&&a.count!==pos.count))fail();
          const normals=norm?.out||new Float32Array(pos.count*3);
          const cx=cross(m.slice(4,7),m.slice(8,11)),cy=cross(m.slice(8,11),m.slice(0,3)),cz=cross(m.slice(0,3),m.slice(4,7));
          const det=m[0]*cx[0]+m[1]*cx[1]+m[2]*cx[2];
          if(Math.abs(det)<1e-18)fail();
          for(let i=0;i<pos.count;i++){
            const k=i*3,q=transform(m,...pos.out.subarray(k,k+3));
            q.forEach((v,c)=>{if(!Number.isFinite(v)||Math.abs(v)>1e12)fail();lo[c]=Math.min(lo[c],v);hi[c]=Math.max(hi[c],v);pos.out[k+c]=v;});
            if(norm){const [x,y,z]=normals.subarray(k,k+3);for(let c=0;c<3;c++)normals[k+c]=(cx[c]*x+cy[c]*y+cz[c]*z)/det;}
          }
          const indices=p.indices===undefined?Uint32Array.from({length:pos.count},(_,i)=>i):accessor(p.indices,['SCALAR']).out;
          if(indices.length%3||indices.some(i=>i>=pos.count)||(totalIndices+=indices.length)>3000000)fail();
          const material=g.materials?.[p.material]||{}, base=material.pbrMetallicRoughness||{};
          const color=base.baseColorFactor||[1,1,1,1];
          if(color.length!==4||!color.every(v=>Number.isFinite(v)&&v>=0&&v<=1))fail();
          const texture=base.baseColorTexture;
          if(texture&&(!uv||(texture.texCoord||0)!==0||texture.extensions))fail('This texture mapping is unsupported. Re-export with standard UV0 textures.');
          const colors=new Float32Array(pos.count*4).fill(1);
          if(col)for(let i=0;i<pos.count;i++)for(let c=0;c<col.n;c++)colors[i*4+c]=col.out[i*col.n+c];
          parts.push({pos:pos.out,normals,uv:uv?.out||new Float32Array(pos.count*2),colors,indices,color,texture:texture?.index,
            masked:material.alphaMode==='MASK',cutoff:material.alphaCutoff??0.5,blend:material.alphaMode==='BLEND'});
        }
      }
      for(const child of node.children||[])walk(child,m,[...ancestors,index]);
    }
    const scene=g.scenes?.[sceneIndex??g.scene??0],roots=scene?.nodes;
    if(!Array.isArray(roots))fail();
    // A generated single-part plate has exactly three nodes in bed, grid, part order.
    // Fit the mesh itself without modifying the file or the plate view.
    if(partOnly&&(g.extras?.flashhookPrintPreview!==true||scene.extras?.kind!=='plate'||
        scene.extras.parts!==1||roots.length!==3))fail('Use Show plate to view this model.');
    (partOnly?roots.slice(-1):roots).forEach(i=>walk(i,identity(),[]));
    if(!parts.length)fail('No visible static triangle mesh was found.');
    const center=lo.map((v,i)=>(v+hi[i])/2),scale=Math.max(...hi.map((v,i)=>v-lo[i]));
    if(!(scale>0))fail();
    for(const p of parts)for(let i=0;i<p.pos.length;i++)p.pos[i]=(p.pos[i]-center[i%3])/scale*2;
    const image=i=>{const t=g.textures?.[i],im=g.images?.[t?.source];if(!im||!['image/png','image/jpeg'].includes(im.mimeType))fail();const {v,start}=view(im.bufferView);return new Blob([new Uint8Array(raw,bin.byteOffset+start,v.byteLength)],{type:im.mimeType});};
    return {parts,image,total,totalIndices};
  }
  async function open(canvas,raw,sceneIndex,plate=false,partOnly=false) {
    const model=parse(raw,sceneIndex,partOnly), gl=canvas.getContext('webgl2',{alpha:false,antialias:true});
    if(!gl)fail('WebGL 2 is unavailable on this device. Download the model to view it in a 3D application.');
    const resources=[], listeners=[];let disposed=false, observer, yaw=.55,pitch=plate ? .90 : .27,zoom=1;
    const own=(kind,obj)=>{resources.push([kind,obj]);return obj;};
    const dispose=()=>{if(disposed)return;disposed=true;observer?.disconnect();for(const [target,type,fn] of listeners)target.removeEventListener(type,fn);for(const [kind,obj] of resources)gl['delete'+kind](obj);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);};
    const on=(target,type,fn,options)=>{target.addEventListener(type,fn,options);listeners.push([target,type,fn]);};
    function shader(type,source){const s=own('Shader',gl.createShader(type));gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))fail('Device could not initialize the model viewer.');return s;}
    try{
      const program=own('Program',gl.createProgram());
      gl.attachShader(program,shader(gl.VERTEX_SHADER,`#version 300 es
      in vec3 p;in vec3 n;in vec2 uv;in vec4 vc;uniform mat4 camera;out vec3 P;out vec3 N;out vec2 UV;out vec4 C;
      void main(){P=p;N=n;UV=uv;C=vc;gl_Position=camera*vec4(p,1.);}`));
      gl.attachShader(program,shader(gl.FRAGMENT_SHADER,`#version 300 es
      precision highp float;in vec3 P;in vec3 N;in vec2 UV;in vec4 C;uniform vec4 color;uniform sampler2D tex;uniform float cutoff;out vec4 outColor;
      void main(){vec4 t=texture(tex,UV);vec3 normal=length(N)>0.00001?normalize(N):normalize(cross(dFdx(P),dFdy(P)));if(!gl_FrontFacing)normal=-normal;
      vec4 base=vec4(pow(t.rgb,vec3(2.2)),t.a)*color*C;if(base.a<cutoff)discard;
      float light=.45+.55*max(dot(normal,normalize(vec3(.5,.9,.7))),0.);outColor=vec4(pow(max(base.rgb*light,vec3(0.)),vec3(1./2.2)),base.a);}`));
      gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))fail('Device could not initialize the model viewer.');
      gl.useProgram(program);
      const un=name=>gl.getUniformLocation(program,name);
      const textureCache=new Map();
      const white=own('Texture',gl.createTexture());gl.bindTexture(gl.TEXTURE_2D,white);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array([255,255,255,255]));gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
      let pixels=0;
      async function texture(i){
        if(i===undefined)return white;
        if(textureCache.has(i))return textureCache.get(i);
        const bmp=await createImageBitmap(model.image(i),{colorSpaceConversion:'none',premultiplyAlpha:'none'});
        try{
          if(bmp.width>4096||bmp.height>4096||(pixels+=bmp.width*bmp.height)>16777216)fail('Texture exceeds mobile preview limits.');
          const t=own('Texture',gl.createTexture());gl.bindTexture(gl.TEXTURE_2D,t);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,bmp);
          gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);gl.generateMipmap(gl.TEXTURE_2D);
          textureCache.set(i,t);return t;
        }finally{bmp.close();}
      }
      const draws=[];
      for(const part of model.parts){
        const tex=await texture(part.texture),vao=own('VertexArray',gl.createVertexArray());gl.bindVertexArray(vao);
        for(const [name,array,size] of [['p',part.pos,3],['n',part.normals,3],['uv',part.uv,2],['vc',part.colors,4]]){
          const b=own('Buffer',gl.createBuffer()),loc=gl.getAttribLocation(program,name);gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,array,gl.STATIC_DRAW);gl.enableVertexAttribArray(loc);gl.vertexAttribPointer(loc,size,gl.FLOAT,false,0,0);
        }
        const b=own('Buffer',gl.createBuffer());gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,b);gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,part.indices,gl.STATIC_DRAW);
        draws.push({vao,tex,count:part.indices.length,color:part.color,blend:part.blend,cutoff:part.masked?part.cutoff:0});
      }
      function draw(){
        if(disposed||gl.isContextLost())return;
        const ratio=Math.min(window.devicePixelRatio||1,2),w=Math.max(1,Math.min(1600,Math.round(canvas.clientWidth*ratio))),h=Math.max(1,Math.min(1200,Math.round(canvas.clientHeight*ratio)));
        if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
        const a=w/h,s=zoom*.70,x=Math.cos(yaw),z=Math.sin(yaw),c=Math.cos(pitch),d=Math.sin(pitch);
        const camera=[x*s/Math.max(a,1),-z*d*s/Math.max(1,1/a),-z*c*.25,0,0,c*s/Math.max(1,1/a),-d*.25,0,z*s/Math.max(a,1),x*d*s/Math.max(1,1/a),x*c*.25,0,0,0,0,1];
        gl.viewport(0,0,w,h);gl.clearColor(.055,.077,.10,1);gl.enable(gl.DEPTH_TEST);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.useProgram(program);gl.uniformMatrix4fv(un('camera'),false,camera);
        for(const part of draws){gl.bindVertexArray(part.vao);gl.bindTexture(gl.TEXTURE_2D,part.tex);gl.uniform4fv(un('color'),part.color);gl.uniform1f(un('cutoff'),part.cutoff);if(part.blend){gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);}else gl.disable(gl.BLEND);gl.drawElements(gl.TRIANGLES,part.count,gl.UNSIGNED_INT,0);}
      }
      const clamp=(v,min,max)=>Math.max(min,Math.min(max,v));
      const adjust=(dx,dy)=>{yaw+=dx;pitch=clamp(pitch+dy,-1.5,1.5);draw();};
      const scaleBy=f=>{zoom=clamp(zoom*f,.35,4);draw();};
      const points=new Map(),distance=()=>{const [a,b]=points.values();return Math.hypot(a[0]-b[0],a[1]-b[1]);};
      on(canvas,'pointerdown',e=>{if(points.size>=2)return;canvas.setPointerCapture(e.pointerId);points.set(e.pointerId,[e.clientX,e.clientY]);});
      on(canvas,'pointermove',e=>{if(!points.has(e.pointerId))return;const old=points.get(e.pointerId),before=points.size===2?distance():0;points.set(e.pointerId,[e.clientX,e.clientY]);if(points.size===2){if(before>0)scaleBy(distance()/before);}else adjust((e.clientX-old[0])*.009,(e.clientY-old[1])*.009);});
      for(const evt of ['pointerup','pointercancel','lostpointercapture'])on(canvas,evt,e=>points.delete(e.pointerId));
      on(canvas,'wheel',e=>{e.preventDefault();scaleBy(Math.exp(-e.deltaY*.001));},{passive:false});
      on(canvas,'keydown',e=>{if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','+','-','0'].includes(e.key)){e.preventDefault();if(e.key==='+')scaleBy(1.2);else if(e.key==='-')scaleBy(1/1.2);else if(e.key==='0'){yaw=.55;pitch=plate ? .90 : .27;zoom=1;draw();}else adjust(e.key==='ArrowLeft'?-.2:e.key==='ArrowRight'?.2:0,e.key==='ArrowUp'?-.2:e.key==='ArrowDown'?.2:0);}});
      observer=new ResizeObserver(draw);observer.observe(canvas);draw();
      return {dispose,zoomIn:()=>scaleBy(1.2),zoomOut:()=>scaleBy(1/1.2),reset:()=>{yaw=.55;pitch=plate ? .90 : .27;zoom=1;draw();}};
    }catch(e){dispose();throw e;}
  }
  return {open,parse,scenes};
})();
