"""Interactive candidate scenes and bounded, original embedded Bambu plate images."""
import io
import json
import math
import re
import struct
import zipfile

from print_exports import prepare, PRINTERS, bad, validate_native
from previews import validate_glb

MAX_IMAGE = 4*1024*1024
PNG = b'\x89PNG\r\n\x1a\n'
THUMB = re.compile(r'Metadata/(plate|top)_([1-9][0-9]{0,2})\.png')


def linear(hexcolor):
    rgb=[int(hexcolor[i:i+2],16)/255 for i in (1,3,5)]
    return [v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]+[1]


def bounds(vertices):
    return ([min(v[k] for v in vertices) for k in range(3)],
            [max(v[k] for v in vertices) for k in range(3)])


class Builder:
    def __init__(self):
        self.bin=bytearray()
        self.g={'asset':{'version':'2.0','generator':'FlashHook print candidate preview'},
                'buffers':[{}],'bufferViews':[],'accessors':[],'meshes':[],
                'materials':[],'nodes':[],'scenes':[],'scene':0,
                'extras':{'flashhookPrintPreview':True}}
        self.colors={}

    def data(self,values,fmt,count,typ,component):
        start=len(self.bin)
        self.bin.extend(struct.pack('<'+fmt*len(values),*values))
        view=len(self.g['bufferViews'])
        self.g['bufferViews'].append({'buffer':0,'byteOffset':start,'byteLength':len(self.bin)-start})
        idx=len(self.g['accessors']);self.g['accessors'].append({'bufferView':view,'componentType':component,'count':count,'type':typ})
        return idx

    def mesh(self,part):
        color,vs,ts=part
        if color not in self.colors:
            self.colors[color]=len(self.g['materials'])
            self.g['materials'].append({'pbrMetallicRoughness':{'baseColorFactor':linear(color),'metallicFactor':0,'roughnessFactor':.85}})
        # Convert exact millimeter print geometry back to glTF Y-up.
        p=self.data([a for x,y,z in vs for a in (x,z,-y)],'f',len(vs),'VEC3',5126)
        t=self.data([a for tri in ts for a in tri],'I',len(ts)*3,'SCALAR',5125)
        i=len(self.g['meshes'])
        self.g['meshes'].append({'primitives':[{'attributes':{'POSITION':p},'indices':t,'material':self.colors[color]}]})
        return i

    def node(self,mesh,translation=(0,0,0)):
        i=len(self.g['nodes']);x,y,z=translation
        self.g['nodes'].append({'mesh':mesh,'translation':[x,z,-y]})
        return i

    def scene(self,nodes,name,kind,parts,colors,dimensions,plate=None):
        ex={'kind':kind,'parts':parts,'colors':list(dict.fromkeys(colors)),
            'dimensionsMm':[round(v,2) for v in dimensions]}
        if plate:ex['plateMm']=list(plate)
        self.g['scenes'].append({'name':name,'nodes':nodes,'extras':ex})

    def finish(self):
        self.g['buffers'][0]['byteLength']=len(self.bin)
        j=json.dumps(self.g,separators=(',',':'),allow_nan=False).encode()
        j+=b' '*(-len(j)%4)
        raw=(struct.pack('<4sII',b'glTF',2,28+len(j)+len(self.bin))+
             struct.pack('<I4s',len(j),b'JSON')+j+
             struct.pack('<I4s',len(self.bin),b'BIN\0')+self.bin)
        validate_glb(raw)
        return raw


def plate_meshes(b,w,d):
    vs=[];ts=[]
    def quad(x0,y0,x1,y1,z):
        i=len(vs);vs.extend([(x0,y0,z),(x1,y0,z),(x1,y1,z),(x0,y1,z)])
        ts.extend([(i,i+1,i+2),(i,i+2,i+3)])
    quad(0,0,w,d,-.20)
    base=b.mesh(('#34424E',vs,ts))
    vs=[];ts=[]
    for x in range(0,int(w)+1,10):
        quad(max(0,x-.18),0,min(w,x+.18),d,-.10)
    for y in range(0,int(d)+1,10):
        quad(0,max(0,y-.18),w,min(d,y+.18),-.10)
    grid=b.mesh(('#768997',vs,ts))
    return base,grid


def candidate(raw,mode,printer,size,colors):
    # Same geometry preparation as generate(), including all refusals. No
    # regeneration, new solids or synthetic placeholder geometry.
    parts,dims=prepare(raw,mode,printer,size,colors)
    return scenes_for_parts(parts,dims,mode,printer)


def scenes_for_parts(parts,dims,mode,printer,names=None):
    plate=PRINTERS[printer]
    b=Builder()
    meshes=[b.mesh(p) for p in parts]
    palette=[p[0] for p in parts]
    b.scene([b.node(i) for i in meshes],'Assembled model','assembled',len(parts),palette,dims)
    base,grid=plate_meshes(b,*plate[:2])
    if mode=='no-ams':
        # Each prepared part file was normalized by its own minima. Show the
        # same orientation and dimensions, with a suggested centered placement.
        for i,(part,mesh) in enumerate(zip(parts,meshes),1):
            lo,hi=bounds(part[1]);dim=[hi[k]-lo[k] for k in range(3)]
            offset=((plate[0]-dim[0])/2-lo[0],(plate[1]-dim[1])/2-lo[1],-lo[2])
            b.scene([b.node(base),b.node(grid),b.node(mesh,offset)],
                    f'Plate {i} · {names[i-1] if names else f"Part {i}"} · {part[0]}','plate',1,[part[0]],dim,plate)
    else:
        offset=((plate[0]-dims[0])/2,(plate[1]-dims[1])/2,0)
        b.scene([b.node(base),b.node(grid)]+[b.node(m,offset) for m in meshes],
                'Plate 1 · assembled model','plate',len(parts),palette,dims,plate)
    return b.finish()


def thumbnails(raw,requested=None):
    """Extract only exact known Bambu image members, never XML paths or files."""
    validate_native(raw)
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            images=[]
            for info in z.infolist():
                m=THUMB.fullmatch(info.filename)
                if not m or not 33<=info.file_size<=MAX_IMAGE:continue
                with z.open(info) as f:header=f.read(33)
                if header[:16]!=PNG+b'\x00\x00\x00\x0dIHDR':continue
                w,h=struct.unpack_from('>II',header,16)
                if not 1<=w<=2048 or not 1<=h<=2048:continue
                images.append({'plate':int(m.group(2)),'view':m.group(1),'width':w,'height':h})
            images.sort(key=lambda o:(o['plate'],o['view']))
            if requested is None:
                return {'images':images[:256]}
            if not isinstance(requested,dict) or type(requested.get('plate')) is not int or requested.get('view') not in ('plate','top'):
                bad('Select an embedded plate image.')
            item=next((i for i in images[:256] if i['plate']==requested['plate'] and i['view']==requested['view']),None)
            if not item:bad('That embedded plate image is not available.')
            return z.read(f"Metadata/{item['view']}_{item['plate']}.png")
    except (zipfile.BadZipFile,RuntimeError,OSError,ValueError,struct.error):
        bad('Saved Bambu project has an unreadable plate image.')
