"""Repeatable blind-socket revisions for bounded convex, horizontal mating solids."""
import hashlib
import io
import math
import time
import zipfile
from collections import defaultdict
from common import Problem, canonical, strict_json
from print_exports import prepare, pack_3mf, PRINTERS, MAX_FILE, bad
from print_previews import scenes_for_parts
from connectors import N

EPS=1e-5
WALL=1.2
MAX_REVISIONS=10
MAX_STORAGE=512*1024*1024


def sub(a,b):return tuple(x-y for x,y in zip(a,b))
def cross(a,b):return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
def dot(a,b):return sum(x*y for x,y in zip(a,b))
def cross2(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
def area(poly):return sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(poly,poly[1:]+poly[:1]))/2
def range3(v):return [min(p[i] for p in v) for i in range(3)],[max(p[i] for p in v) for i in range(3)]


def convex(part):
    _,vs,ts=part
    # Explicit bounded convexity check, not inferred from a bounding box.
    if len(vs)*len(ts)>2_000_000:return None
    planes=[]
    for a,b,c in ts:
        n=cross(sub(vs[b],vs[a]),sub(vs[c],vs[a]));length=math.sqrt(dot(n,n))
        if length<EPS*EPS:return None
        n=tuple(v/length for v in n);d=dot(n,vs[a])
        if any(dot(n,p)>d+EPS for p in vs):return None
        planes.append((n,d))
    return planes


def cap(part,top):
    _,vs,ts=part
    z=(max if top else min)(p[2] for p in vs)
    face=[i for i,t in enumerate(ts) if all(abs(vs[j][2]-z)<EPS for j in t)]
    if not face:return None
    edges=defaultdict(list)
    for i in face:
        a,b,c=ts[i]
        for x,y in ((a,b),(b,c),(c,a)):edges[min(x,y),max(x,y)].append((x,y))
    boundary=[v[0] for v in edges.values() if len(v)==1]
    if len(boundary)<3:return None
    successor={a:b for a,b in boundary}
    if len(successor)!=len(boundary):return None
    start=boundary[0][0];loop=[start];cur=start
    for _ in range(len(boundary)):
        cur=successor.get(cur)
        if cur==start:break
        if cur is None or cur in loop:return None
        loop.append(cur)
    if cur!=start or len(loop)!=len(boundary):return None
    xy=[vs[i][:2] for i in loop]
    if area(xy)<0:loop.reverse();xy.reverse()
    if area(xy)<EPS or any(cross2(xy[i-1],xy[i],xy[(i+1)%len(xy)])<-EPS for i in range(len(xy))):return None
    return {'z':z,'faces':set(face),'loop':loop,'xy':xy,'top':top}


def overlap(a,b):
    result=list(a)
    for x,y in zip(b,b[1:]+b[:1]):
        old=result;result=[]
        if not old:break
        for p,q in zip(old,old[1:]+old[:1]):
            dp,dq=cross2(x,y,p),cross2(x,y,q)
            if dp>=0:result.append(p)
            if (dp>=0)!=(dq>=0):
                t=dp/(dp-dq);result.append(tuple(p[i]+t*(q[i]-p[i]) for i in range(2)))
    return result


def mating(parts):
    if len(parts)>24:bad('Automatic joint preparation supports at most 24 separate convex parts. Prepare a smaller assembly in CAD.')
    meta=[]
    for p in parts:
        planes=convex(p)
        meta.append({'planes':planes,'bottom':cap(p,False) if planes else None,'top':cap(p,True) if planes else None})
    pairs={}
    for low,l in enumerate(meta):
        for high,h in enumerate(meta):
            a,b=l['top'],h['bottom']
            if low==high or not a or not b or abs(a['z']-b['z'])>EPS:continue
            poly=overlap(a['xy'],b['xy'])
            if len(poly)<3 or area(poly)<1:continue
            center=tuple(sum(p[k] for p in poly)/len(poly) for k in (0,1))
            pairs[f'{low+1}-{high+1}']={'lower':low,'upper':high,'center':center,'z':a['z']}
    return meta,pairs


def numeric(v,minimum,maximum,name):
    if type(v) not in (int,float) or not math.isfinite(v) or not minimum<=v<=maximum:bad(f'{name} must be {minimum}–{maximum} mm.')
    return round(float(v),3)


def joint_params(data):
    if not isinstance(data,dict):bad('Invalid joint parameters.')
    return {'pair':data.get('pair'),'diameter':numeric(data.get('diameter'),3,8,'Pin diameter'),
            'length':numeric(data.get('length'),6,16,'Pin length'),
            'clearance':numeric(data.get('clearance'),.10,.80,'Diametral clearance'),
            'endClearance':numeric(data.get('endClearance'),.15,1,'Socket end clearance')}


def socket_check(planes,face,center,radius,depth):
    z=face['z'];end=z-depth if face['top'] else z+depth
    for n,d in planes:
        # Only the mating cap plane is excluded. For a cylinder, the
        # maximum over the whole disk is analytic, not a finite point sample.
        if abs(abs(n[2])-1)<EPS and abs(n[0])+abs(n[1])<EPS and abs(d-n[2]*z)<EPS:continue
        extent=dot(n,(center[0],center[1],z))+radius*math.hypot(n[0],n[1])
        extent=max(extent,dot(n,(center[0],center[1],end))+radius*math.hypot(n[0],n[1]))
        if extent>d-WALL+EPS:bad('Joint does not leave 1.2 mm nominal wall/end stock in both convex parts. Reduce pin diameter or length, or prepare a different joint in CAD.')


def socket(part,face,center,radius,depth):
    color,base_vertices,base_faces=part
    vs=list(base_vertices);ts=[t for i,t in enumerate(base_faces) if i not in face['faces']]
    z=face['z'];end=z-depth if face['top'] else z+depth
    start=len(vs)
    for height in (z,end):
        vs.extend((center[0]+radius*math.cos(2*math.pi*i/N),center[1]+radius*math.sin(2*math.pi*i/N),height) for i in range(N))
    centerid=len(vs);vs.append((center[0],center[1],end))
    # Angular zipper between the original convex cap boundary and new
    # inner polygon. Original side edges are unchanged (no T-junctions).
    def angle(i):return math.atan2(vs[i][1]-center[1],vs[i][0]-center[0])%(2*math.pi)
    outer=sorted(face['loop'],key=angle)
    # Begin with the outer vertex immediately clockwise of the first inner vertex.
    outer=outer[-1:]+outer[:-1]
    inner=sorted(range(start,start+N),key=angle)
    a=b=0;new=[]
    def nextangle(loop,i):
        return angle(loop[(i+1)%len(loop)])+(2*math.pi if loop is inner and i+1>=len(loop) else 0)
    while a<len(outer) or b<len(inner):
        oi=outer[a%len(outer)];ii=inner[b%len(inner)]
        if b==len(inner) or (a<len(outer) and ((angle(outer[a])- (2*math.pi if a==0 else 0) + nextangle(outer,a))/2)<=nextangle(inner,b)):
            new.append((oi,outer[(a+1)%len(outer)],ii));a+=1
        else:
            new.append((oi,inner[(b+1)%len(inner)],ii));b+=1
    for i in range(N):
        j=(i+1)%N
        new.extend([(start+i,start+j,start+N+j),(start+i,start+N+j,start+N+i),
                    (centerid,start+N+i,start+N+j)])
    if not face['top']:new=[(a,c,b) for a,b,c in new]
    ts.extend(new)
    # Remap unused cap vertices; verify all generated cap triangles have
    # correct oriented area and the complete edited part has directed edges.
    if any(cross2(vs[a],vs[b],vs[c])*(1 if face['top'] else -1)<=EPS*EPS for a,b,c in new[:len(outer)+len(inner)]):
        bad('Socket triangulation did not produce a valid planar annulus. Use a CAD joint for this seam.')
    used=sorted({i for t in ts for i in t});mapping={old:i for i,old in enumerate(used)}
    return color,[vs[i] for i in used],[tuple(mapping[i] for i in t) for t in ts]


def validate_mesh(part):
    _,vs,ts=part;edges=defaultdict(list);vol=0
    for a,b,c in ts:
        if len({a,b,c})!=3 or math.sqrt(dot(cross(sub(vs[b],vs[a]),sub(vs[c],vs[a])),cross(sub(vs[b],vs[a]),sub(vs[c],vs[a]))))<EPS*EPS:bad('Connector generated a degenerate face.')
        vol+=dot(vs[a],cross(vs[b],vs[c]))
        for x,y in ((a,b),(b,c),(c,a)):edges[min(x,y),max(x,y)].append(x<y)
    if vol<=EPS or any(len(e)!=2 or e[0]==e[1] for e in edges.values()):bad('Connector generated invalid closed mesh; previous revision preserved.')


def discover(raw,settings):
    if 'manufacturing' in settings:
        from manufacturing import split
        parts,dims=split(raw,settings)
        return {'parts':[{'part':i+1,'color':p[0]} for i,p in enumerate(parts)],
                'pairs':[{'id':'1-2','lower':1,'upper':2,'centerMm':[dims[0]/2,dims[1]/2]}]}
    parts,dims=prepare(raw,'no-ams',settings.get('printer'),settings.get('sizeMm'),settings.get('colors'))
    _,pairs=mating(parts)
    return {'parts':[{'part':i+1,'color':p[0]} for i,p in enumerate(parts)],
            'pairs':[{'id':key,'lower':p['lower']+1,'upper':p['upper']+1,'centerMm':[round(v,3) for v in p['center']]} for key,p in pairs.items()]}


def dowel(diameter,length):
    """A nominal cylindrical pin with a small 0.3 mm lead-in at both tips."""
    r=diameter/2
    lead=.3
    vs=[(radius*math.cos(2*math.pi*i/N),radius*math.sin(2*math.pi*i/N),z)
        for radius,z in ((r-lead,0),(r,lead),(r,length-lead),(r-lead,length)) for i in range(N)]
    vs.extend([(0,0,0),(0,0,length)])
    ts=[]
    for i in range(N):
        j=(i+1)%N
        for k in range(3):
            a=k*N+i;b=k*N+j
            ts.extend([(a,b,b+N),(a,b+N,a+N)])
        ts.extend([(4*N,j,i),(4*N+1,3*N+i,3*N+j)])
    return '#D5DDE1',vs,ts


def engineer(raw,settings,joints):
    if 'manufacturing' in settings:
        from manufacturing import split
        if not isinstance(joints,list) or len(joints)!=1:
            bad('Stage one joint for the selected cut.')
        joint=joint_params(joints[0])
        if joint['pair']!='1-2':bad('Invalid cut interface.')
        parts,dims=split(raw,settings,joint)
        return parts,dims,[joint],2
    parts,dims=prepare(raw,'no-ams',settings.get('printer'),settings.get('sizeMm'),settings.get('colors'))
    meta,pairs=mating(parts)
    if not isinstance(joints,list) or not 1<=len(joints)<=12:bad('Choose one to twelve compatible interfaces.')
    plans=[joint_params(j) for j in joints];used=set();ops=defaultdict(list);pins=[]
    for j in plans:
        if not isinstance(j['pair'],str) or j['pair'] not in pairs:bad('This interface is not a supported pair of touching convex flat faces.')
        p=pairs[j['pair']];radius=(j['diameter']+j['clearance'])/2;depth=j['length']/2+j['endClearance']
        for part,side in ((p['lower'],'top'),(p['upper'],'bottom')):
            if (part,side) in used:bad('Only one joint per mating cap is supported in this version.')
            used.add((part,side));face=meta[part][side]
            socket_check(meta[part]['planes'],face,p['center'],radius,depth)
            ops[part].append((side,p['center'],radius,depth))
        color,vs,ts=dowel(j['diameter'],j['length'])
        x,y=p['center'];z=p['z']-j['length']/2
        pins.append((color,[(a+x,b+y,c+z) for a,b,c in vs],ts))
    revised=list(parts)
    for i,actions in ops.items():
        lo,hi=range3(parts[i][1])
        if len(actions)>1 and sum(v[3] for v in actions)>hi[2]-lo[2]-WALL:bad('Opposing blind sockets leave insufficient stock between them.')
        for side,center,radius,depth in actions:
            face=cap(revised[i],side=='top')
            if not face:bad('Could not reconstruct the original mating cap.')
            revised[i]=socket(revised[i],face,center,radius,depth)
        validate_mesh(revised[i])
    for p in pins:validate_mesh(p)
    return revised+pins,dims,plans,len(parts)


def archive(parts,plans,count,settings):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('assembled-reference.3mf',pack_3mf(parts))
        for i,part in enumerate(parts,1):
            name=f'part-{i:02d}' if i<=count else f'dowel-{i-count:02d}'
            z.writestr(name+'.3mf',pack_3mf([part],separate=True))
        z.writestr('joint-parameters.json',canonical(plans))
        z.writestr('print-settings.json',canonical(settings))
        z.writestr('ASSEMBLY.txt','Print parts independently at 100% scale. Pins have a 0.3 mm lead-in at both tips. Dry fit dowels and blind sockets before gluing. Nominal geometry checks do not verify printed fit, orientation or support requirements. Reopen the same assembly revision to resize or replace joints.\n'+'\n'.join(f"Dowel {i+1}, joint {j['pair']}: pin {j['diameter']} x {j['length']} mm; bore {j['diameter']+j['clearance']:.3f} mm; each depth {j['length']/2+j['endClearance']:.3f} mm" for i,j in enumerate(plans)))
    return buf.getvalue()


class Assemblies:
    def __init__(self,previews):
        self.previews=previews;self.store=previews.store
        with self.store.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS assemblies (workflow TEXT NOT NULL,job TEXT NOT NULL,revision INTEGER NOT NULL,parent INTEGER,source_hash TEXT NOT NULL,settings TEXT NOT NULL,joints TEXT NOT NULL,created REAL NOT NULL,bundle BLOB NOT NULL,preview BLOB NOT NULL,PRIMARY KEY(workflow,job,revision))')

    def info(self,wid):
        job=self.previews.job(wid)
        with self.store.connection() as db:
            return {'revisions':[{'revision':r[0],'parent':r[1],'settings':strict_json(r[2]),'joints':strict_json(r[3]),'created':r[4]} for r in db.execute('SELECT revision,parent,settings,joints,created FROM assemblies WHERE workflow=? AND job=? ORDER BY revision DESC',(wid,job))]}

    def inspect(self,wid,settings):
        return discover(self.previews.read(wid),settings)

    def build(self,wid,data):
        job=self.previews.job(wid);raw=self.previews.read(wid);digest=hashlib.sha256(raw).hexdigest()
        settings={k:data.get(k) for k in ('printer','sizeMm','colors')}
        if 'manufacturing' in data:settings['manufacturing']=data['manufacturing']
        parent=data.get('parent');expected=data.get('expectedHead')
        if type(expected) is not int or expected<0 or (parent is not None and (type(parent) is not int or parent<1)):bad('Invalid assembly revision selection.')
        parts,dims,joints,count=engineer(raw,settings,data.get('joints'))
        bundle=archive(parts,joints,count,settings);preview=scenes_for_parts(parts,dims,'no-ams',settings['printer'],[f'Part {i+1}' if i<count else f'Dowel {i-count+1}' for i in range(len(parts))])
        if max(len(bundle),len(preview))>MAX_FILE:bad('Assembly files exceed the bounded download size.')
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            rows=list(db.execute('SELECT revision,source_hash FROM assemblies WHERE workflow=? AND job=? ORDER BY revision DESC',(wid,job)))
            head=rows[0][0] if rows else 0
            if head!=expected:raise Problem(409,'Assembly history changed. Refresh before saving a new revision.')
            if len(rows)>=MAX_REVISIONS:raise Problem(409,'Ten assembly revisions retained; export and archive this project before more revisions.')
            if parent is not None and not any(r[0]==parent and r[1]==digest for r in rows):raise Problem(409,'Prior revision does not match this original asset.')
            total=db.execute('SELECT coalesce(sum(length(bundle)+length(preview)),0) FROM assemblies').fetchone()[0]
            if total+len(bundle)+len(preview)>MAX_STORAGE:raise Problem(409,'Assembly storage limit reached; preserve existing revisions and archive the state.')
            revision=head+1
            db.execute('INSERT INTO assemblies VALUES(?,?,?,?,?,?,?,?,?,?)',(wid,job,revision,parent,digest,canonical(settings),canonical(joints),time.time(),bundle,preview))
        return self.info(wid)

    def read(self,wid,revision,kind):
        job=self.previews.job(wid)
        if type(revision) is not int or revision<1 or kind not in ('bundle','preview'):bad('Invalid assembly revision.')
        with self.store.connection() as db:
            row=db.execute('SELECT '+kind+' FROM assemblies WHERE workflow=? AND job=? AND revision=?',(wid,job,revision)).fetchone()
        if not row:raise Problem(404,'Assembly revision not found.')
        return row[0]
