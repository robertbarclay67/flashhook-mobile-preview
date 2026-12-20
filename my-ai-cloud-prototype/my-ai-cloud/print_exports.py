"""Private print candidates from explicit static GLB geometry, not a slicer."""
import io
import math
import struct
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import PurePosixPath

from common import Problem, strict_json
from previews import validate_glb

MAX_FILE = 32*1024*1024
MAX_TRIANGLES = 150000
CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
MAT = "http://schemas.microsoft.com/3dmanufacturing/material/2015/02"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
ET.register_namespace('', CORE)
ET.register_namespace('m', MAT)

PRINTERS = {"x1c": (256,256,256), "a1": (256,256,256), "a1-mini": (180,180,180)}
MODES = {"ams", "no-ams", "single", "stl"}


def bad(message="Unsupported static GLB geometry. Prepare the model in a 3D editor first."):
    raise Problem(400, message)


def mul(a,b):
    return tuple(sum(a[k*4+i%4]*b[i//4*4+k] for k in range(4)) for i in range(16))


I = (1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1)


def matrix(node):
    if 'matrix' in node:
        m = node['matrix']
        if len(m)!=16 or not all(math.isfinite(x) for x in m) or tuple(m[3::4])!=(0,0,0,1):
            bad()
        return m
    x,y,z,w=node.get('rotation',(0,0,0,1))
    a,b,c=node.get('scale',(1,1,1))
    u,v,t=node.get('translation',(0,0,0))
    if abs(x*x+y*y+z*z+w*w-1)>1e-4:
        bad()
    return ((1-2*y*y-2*z*z)*a,(2*x*y+2*z*w)*a,(2*x*z-2*y*w)*a,0,
            (2*x*y-2*z*w)*b,(1-2*x*x-2*z*z)*b,(2*y*z+2*x*w)*b,0,
            (2*x*z+2*y*w)*c,(2*y*z-2*x*w)*c,(1-2*x*x-2*y*y)*c,0,u,v,t,1)


def srgb(value):
    return round(255*(12.92*value if value <= .0031308 else 1.055*value**(1/2.4)-.055))


def meshes(raw, colored):
    validate_glb(raw)
    try:
        j=struct.unpack_from('<I',raw,12)[0]
        g=strict_json(raw[20:20+j]); binary=memoryview(raw)[28+j:]; groups=defaultdict(list)
        if g.get('extensionsRequired') or g.get('extensionsUsed'):
            bad("This export uses glTF extensions. Re-export as standard uncompressed static geometry.")
        def access(i,typ):
            a=g['accessors'][i]; v=g['bufferViews'][a['bufferView']]
            fmt={5121:'B',5123:'H',5125:'I',5126:'f'}[a['componentType']]
            if a['type']!=typ or a.get('sparse') or a.get('normalized') or v['buffer']!=0:bad()
            if (typ=='VEC3' and fmt!='f') or (typ=='SCALAR' and fmt=='f'):bad()
            count=a['count']; n=3 if typ=='VEC3' else 1
            size=struct.calcsize('<'+fmt*n);base=v.get('byteOffset',0); off=a.get('byteOffset',0);stride=v.get('byteStride',size)
            if not all(type(x) is int for x in (count,base,off,stride,v['byteLength'])) or not 0<count<=MAX_TRIANGLES*3 or min(base,off)<0 or stride<size or base+v['byteLength']>len(binary) or off+(count-1)*stride+size>v['byteLength']:bad()
            return [struct.unpack_from('<'+fmt*n,binary,base+off+k*stride) for k in range(count)]
        visits=0; faces=0; vertices=0
        def walk(idx,parent,anc):
            nonlocal visits,faces,vertices
            visits+=1
            if visits>1024 or len(anc)>64 or idx in anc:bad()
            node=g['nodes'][idx];m=mul(parent,matrix(node))
            if not all(math.isfinite(x) for x in m) or 'skin' in node or node.get('weights'):bad()
            det=(m[0]*(m[5]*m[10]-m[6]*m[9])-m[4]*(m[1]*m[10]-m[2]*m[9])+m[8]*(m[1]*m[6]-m[2]*m[5]))
            if abs(det)<1e-18:bad()
            if 'mesh' in node:
                mesh=g['meshes'][node['mesh']]
                if mesh.get('weights'):bad()
                for p in mesh['primitives']:
                    if p.get('mode',4)!=4 or p.get('targets') or p.get('extensions'):bad()
                    attrs=p['attributes'];pos=access(attrs['POSITION'],'VEC3')
                    vertices+=len(pos)
                    if vertices>MAX_TRIANGLES*3:bad("Geometry exceeds the bounded print-candidate limit.")
                    ind=[t[0] for t in access(p['indices'],'SCALAR')] if 'indices' in p else list(range(len(pos)))
                    if len(ind)%3 or any(i>=len(pos) for i in ind):bad()
                    faces+=len(ind)//3
                    if faces>MAX_TRIANGLES:bad("Model exceeds 150,000 triangles. Simplify a copy before print preparation.")
                    color="#C0C0C0"
                    if colored:
                        mat=g['materials'][p['material']] if 'material' in p else {}
                        base=mat.get('pbrMetallicRoughness',{})
                        if 'baseColorTexture' in base or 'COLOR_0' in attrs or mat.get('alphaMode','OPAQUE')!='OPAQUE':
                            bad("The GLB uses texture/vertex colors or transparency, not solid color parts. Prepare genuine color-separated solids or attach a Bambu Studio project. Single-color export is still available if the mesh passes checks.")
                        rgba=base.get('baseColorFactor',[1,1,1,1])
                        if len(rgba)!=4 or not all(math.isfinite(v) and 0<=v<=1 for v in rgba) or rgba[3]!=1:bad()
                        color="#"+''.join(f'{srgb(v):02X}' for v in rgba[:3])
                    world=[]
                    for x,y,z in pos:
                        px=m[0]*x+m[4]*y+m[8]*z+m[12]
                        py=m[1]*x+m[5]*y+m[9]*z+m[13]
                        pz=m[2]*x+m[6]*y+m[10]*z+m[14]
                        if not all(math.isfinite(v) and abs(v)<1e12 for v in (px,py,pz)):bad()
                        world.append((px,-pz,py)) # glTF Y-up -> print Z-up
                    for k in range(0,len(ind),3):
                        a,b,c=(world[ind[k+l]] for l in range(3))
                        groups[color].append((a,c,b) if det<0 else (a,b,c))
            for child in node.get('children',[]):walk(child,m,anc+(idx,))
        for root in g['scenes'][g.get('scene',0)]['nodes']:walk(root,I,())
        if not groups:bad()
        return groups
    except Problem:raise
    except (KeyError,IndexError,TypeError,ValueError,struct.error,OverflowError,RecursionError):bad()


def solid_parts(groups, size_mm, bed):
    """Exact coordinate welding, edge adjacency and positive oriented volume.
    Does NOT certify self-intersection, wall thickness, clearance or overhangs.
    """
    coords=[p for fs in groups.values() for f in fs for p in f]
    lo=[min(p[k] for p in coords) for k in range(3)]
    hi=[max(p[k] for p in coords) for k in range(3)]
    span=[hi[k]-lo[k] for k in range(3)]
    if max(span)<=0:bad("Mesh has no volume.")
    s=size_mm/max(span)
    dims=[v*s for v in span]
    if any(v>limit for v,limit in zip(dims,bed)):bad("The assembled size exceeds the selected printer's nominal build volume. Reduce the size.")
    parts=[]
    for color,faces in groups.items():
        vs=[];lut={};tris=[];edges=defaultdict(list)
        for face in faces:
            t=[]
            for p in face:
                q=tuple(round((p[k]-lo[k])*s,6) for k in range(3))
                if q not in lut:lut[q]=len(vs);vs.append(q)
                t.append(lut[q])
            a,b,c=t
            u=[vs[b][k]-vs[a][k] for k in range(3)];v=[vs[c][k]-vs[a][k] for k in range(3)]
            cross=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
            if len(set(t))!=3 or sum(x*x for x in cross)<1e-20:bad("Degenerate triangle found; repair geometry before exporting.")
            n=len(tris);tris.append(tuple(t))
            for x,y in ((a,b),(b,c),(c,a)):
                e=(min(x,y),max(x,y));edges[e].append((n,x<y))
                if len(edges[e])>2:bad("Non-manifold edges found; repair or split the geometry in a modeling application.")
        neighbors=[[] for _ in tris]
        for entries in edges.values():
            if len(entries)!=2 or entries[0][1]==entries[1][1]:
                bad("Open or inconsistently oriented color-region mesh. No artificial solid or color separation was created.")
            a,b=(x[0] for x in entries);neighbors[a].append(b);neighbors[b].append(a)
        seen=set()
        for root in range(len(tris)):
            if root in seen:continue
            comp=[];stack=[root];seen.add(root)
            while stack:
                i=stack.pop();comp.append(tris[i])
                for j in neighbors[i]:
                    if j not in seen:seen.add(j);stack.append(j)
            volume6=0
            ref=vs[comp[0][0]]
            for a,b,c in comp:
                x,y,z=([vs[i][k]-ref[k] for k in range(3)] for i in (a,b,c))
                volume6+=x[0]*(y[1]*z[2]-y[2]*z[1])+x[1]*(y[2]*z[0]-y[0]*z[2])+x[2]*(y[0]*z[1]-y[1]*z[0])
            if volume6<=1e-9:bad("Inward or zero-volume shell. Repair geometry before exporting.")
            used=sorted(set(i for t in comp for i in t)); remap={i:j for j,i in enumerate(used)}
            parts.append((color,[vs[i] for i in used],[tuple(remap[i] for i in t) for t in comp]))
            if len(parts)>128:bad("Too many disconnected shells for this candidate exporter.")
    return parts,dims


def pack_3mf(parts, separate=False, names=None):
    root=ET.Element(f'{{{CORE}}}model',{'unit':'millimeter','xml:lang':'en-US'})
    resources=ET.SubElement(root,f'{{{CORE}}}resources')
    colors=list(dict.fromkeys(p[0] for p in parts))
    mats=ET.SubElement(resources,f'{{{MAT}}}colorgroup',id='1')
    for color in colors:ET.SubElement(mats,f'{{{MAT}}}color',color=color+'FF')
    build=ET.SubElement(root,f'{{{CORE}}}build')
    for n,(color,vs,ts) in enumerate(parts,2):
        obj=ET.SubElement(resources,f'{{{CORE}}}object',id=str(n),type='model',name=names[n-2] if names else f'Part {n-1} {color}',pid='1',pindex=str(colors.index(color)))
        mesh=ET.SubElement(obj,f'{{{CORE}}}mesh')
        vertices=ET.SubElement(mesh,f'{{{CORE}}}vertices')
        off=[min(p[k] for p in vs) if separate else 0 for k in range(3)]
        for p in vs:ET.SubElement(vertices,f'{{{CORE}}}vertex',**{axis:f'{p[k]-off[k]:.6f}' for k,axis in enumerate('xyz')})
        triangles=ET.SubElement(mesh,f'{{{CORE}}}triangles')
        for a,b,c in ts:ET.SubElement(triangles,f'{{{CORE}}}triangle',v1=str(a),v2=str(b),v3=str(c))
        ET.SubElement(build,f'{{{CORE}}}item',objectid=str(n))
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml',f'<Types xmlns="{CT}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr('_rels/.rels',f'<Relationships xmlns="{REL}"><Relationship Id="r1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel" Target="/3D/3dmodel.model"/></Relationships>')
        z.writestr('3D/3dmodel.model',ET.tostring(root,encoding='utf-8',xml_declaration=True))
    return output.getvalue()


def stl(parts):
    out=io.BytesIO();out.write(b'FlashHook geometry candidate'.ljust(80,b'\0'))
    out.write(struct.pack('<I',sum(len(ts) for _,_,ts in parts)))
    for _,vs,ts in parts:
        for a,b,c in ts:out.write(struct.pack('<12fH',0,0,0,*vs[a],*vs[b],*vs[c],0))
    return out.getvalue()


def prepare(raw, mode, printer, size, color_limit):
    if not isinstance(mode,str) or mode not in MODES or not isinstance(printer,str) or printer not in PRINTERS or type(size) not in (int,float) or not math.isfinite(size) or not 10<=size<=256 or type(color_limit) is not int or not 1<=color_limit<=16:
        bad("Select a supported printer, size (10–256 mm), mode and color limit (1–16).")
    colored=mode in ('ams','no-ams')
    groups=meshes(raw,colored)
    if colored and (len(groups)<2 or len(groups)>color_limit):
        bad("The source does not contain the selected number of distinct solid colors (at least two, within your limit). Prepare colored solid parts first.")
    return solid_parts(groups,size,PRINTERS[printer])


def generate(raw, mode, printer, size, color_limit):
    parts,dims=prepare(raw,mode,printer,size,color_limit)
    return export_parts(parts,mode,dims)


def export_parts(parts,mode,dims):
    if mode=='stl':return stl(parts),'model/stl','stl'
    if mode!='no-ams':return pack_3mf(parts),'model/3mf','3mf'
    # Each independently closed shell is placed at its own origin. The assembled
    # original relative locations remain in the reference model, never a claim
    # of engineered joints or designed build-plate arrangements.
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('assembled-reference.3mf',pack_3mf(parts))
        listing=[]
        for n,part in enumerate(parts,1):
            color=part[0][1:];name=f'part-{n:03d}-{color}.3mf'
            z.writestr(name,pack_3mf([part],separate=True));listing.append(name)
        z.writestr('READ-ME.txt','NO-AMS CANDIDATE — individually closed shells, not engineered joints.\nOpen each part separately in Bambu Studio, place on its own plate (or arrange same-color parts together), choose filament, check orientation/supports, slice, and inspect. Assembled reference retains relative positions. No G-code or printer settings. Check fit, intersections, wall thickness and assembly before printing.\nAssembled size mm: '+str([round(v,2) for v in dims])+'\n'+'\n'.join(listing))
    result=out.getvalue()
    if len(result)>MAX_FILE:bad("Candidate archive exceeds download limit.")
    return result,'application/zip','zip'

NATIVE_MODES = {'ams','no-ams','manual','single'}


def validate_native(raw):
    """Recognize an owner-supplied unsliced Bambu project, not validate slicing."""
    try:
        if not 22<=len(raw)<=MAX_FILE:raise ValueError()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            entries=z.infolist()
            if len(entries)>1024 or sum(e.file_size for e in entries)>192*1024*1024:raise ValueError()
            seen=set()
            for e in entries:
                path=PurePosixPath(e.filename)
                if (path.is_absolute() or '..' in path.parts or '\\' in e.filename or ':' in e.filename
                    or any(ord(c)<32 for c in e.filename) or e.filename.casefold() in seen or e.flag_bits&1
                    or (e.external_attr>>16)&0o170000==0o120000
                    or e.filename.lower().endswith(('.gcode','.bgcode','.exe','.dll','.bat','.cmd','.ps1','.js','.html'))):
                    raise ValueError()
                seen.add(e.filename.casefold())
            required={'[Content_Types].xml','_rels/.rels','3D/3dmodel.model','Metadata/model_settings.config','Metadata/project_settings.config'}
            if not required.issubset(z.namelist()):raise ValueError()
            # Validate XML without extracting or following relationships. Reject
            # DTDs/entity declarations even in metadata/model files.
            for e in entries:
                if e.filename.lower().endswith(('.model','.rels','.xml')) or e.filename=='Metadata/model_settings.config':
                    if e.file_size>32*1024*1024:raise ValueError()
                    doc=z.read(e)
                    # XML can be UTF-16; reject NUL to avoid obscuring declarations.
                    if b'\0' in doc or b'<!DOCTYPE' in doc.upper() or b'<!ENTITY' in doc.upper():raise ValueError()
                    root=ET.fromstring(doc)
                    if e.filename=='3D/3dmodel.model' and root.tag!=f'{{{CORE}}}model':raise ValueError()
                    if e.filename.endswith('.rels') and any(r.attrib.get('TargetMode','').lower()=='external' or ':' in r.attrib.get('Target','') or r.attrib.get('Target','').startswith('//') for r in root):raise ValueError()
            settings=z.getinfo('Metadata/project_settings.config')
            if settings.file_size>2*1024*1024 or not isinstance(strict_json(z.read(settings)),dict):raise ValueError()
    except (ValueError,KeyError,zipfile.BadZipFile,ET.ParseError,RuntimeError,NotImplementedError,OSError,RecursionError):
        bad("Attach an unsliced Bambu Studio .3mf project with local geometry and project/model settings. G-code, external relationships and unsafe archives are not accepted.")


class PrintProjects:
    def __init__(self, previews):
        self.previews=previews
        self.store=previews.store
        with self.store.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS print_projects (workflow TEXT NOT NULL, job TEXT NOT NULL, mode TEXT NOT NULL, data BLOB NOT NULL, PRIMARY KEY(workflow,mode))')

    def info(self,wid):
        job=self.previews.job(wid)
        with self.store.connection() as db:
            return {'projects':[{'mode':r[0],'bytes':r[1]} for r in db.execute('SELECT mode,length(data) FROM print_projects WHERE workflow=? AND job=? ORDER BY mode',(wid,job))]}

    def attach(self,wid,mode,raw):
        job=self.previews.job(wid)
        if mode not in NATIVE_MODES:bad()
        validate_native(raw)
        with self.store.connection() as db:
            if not db.execute('INSERT OR IGNORE INTO print_projects VALUES (?,?,?,?)',(wid,job,mode,raw)).rowcount:
                raise Problem(409,'An owner-attached project already exists for this print mode; it was preserved.')
        return self.info(wid)

    def read(self,wid,mode):
        job=self.previews.job(wid)
        if mode not in NATIVE_MODES:bad()
        with self.store.connection() as db:
            row=db.execute('SELECT data FROM print_projects WHERE workflow=? AND job=? AND mode=?',(wid,job,mode)).fetchone()
        if not row:raise Problem(404,'No Bambu Studio project attached for this mode.')
        return row[0]
