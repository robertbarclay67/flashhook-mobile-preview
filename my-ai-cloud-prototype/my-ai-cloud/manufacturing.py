"""Opt-in horizontal cut of a single closed source solid, in print millimeters."""
import math
import re
from print_exports import prepare, bad, MAX_TRIANGLES
from common import Problem


def split(raw, settings, joint=None):
    try:
        import manifold3d as m
        import numpy as np
    except ImportError:
        bad('Install manufacturing-requirements.txt in the coordinator Python environment and restart.')
    from assembly import validate_mesh, dowel
    recipe = settings.get('manufacturing')
    if not isinstance(recipe, dict) or set(recipe) != {'height', 'bottom', 'top'}:
        bad('Choose a cut height and two colors.')
    height = recipe['height']
    colors = [recipe['bottom'], recipe['top']]
    if type(height) not in (int, float) or not 5 <= height <= 95:
        bad('Choose a cut between 5 and 95 percent of height.')
    if not all(isinstance(c,str) and re.fullmatch('#[0-9a-fA-F]{6}',c) for c in colors):
        bad('Invalid filament color.')
    colors = [c.upper() for c in colors]
    parts,dims = prepare(raw,'single',settings.get('printer'),settings.get('sizeMm'),settings.get('colors'))
    if colors[0]==colors[1] or settings['colors']<2:
        bad('Choose two different colors and allow at least two filaments.')
    if len(parts)!=1:
        bad('This cut needs one connected solid. Try the original separate parts or repair a copy in CAD.')
    _,vertices,faces = parts[0]
    z = dims[2]*height/100
    x,y = dims[0]/2,dims[1]/2

    def check(body):
        if body.status()!=m.Error.NoError or body.is_empty() or body.volume()<=0 or len(body.decompose())!=1:
            bad('Cut would produce invalid or disconnected pieces. Move the cut or repair a copy.')
        return body

    try:
        source = check(m.Manifold(m.Mesh64(np.asarray(vertices,dtype=np.float64),np.asarray(faces,dtype=np.uint64))))
        upper,lower = source.split_by_plane((0,0,1),z)
        bodies = [check(lower),check(upper)]
        if not math.isclose(sum(b.volume() for b in bodies), source.volume(), rel_tol=1e-6):
            bad('The two volumes do not match the original solid.')
        if joint:
            r=(joint['diameter']+joint['clearance'])/2
            depth=joint['length']/2+joint['endClearance']
            stock=depth+1.2
            guard=m.Manifold.cylinder(2*stock,(r+1.2)/math.cos(math.pi/64),-1,64).translate((x,y,z-stock))
            outside=guard-source
            if outside.status()!=m.Error.NoError or not outside.is_empty():
                bad('Insufficient solid material at the center for this pin and 1.2 mm stock. Move the cut or shorten the pin.')
            tool=m.Manifold.cylinder(2*depth,r,-1,64).translate((x,y,z-depth))
            drilled=[check(b-tool) for b in bodies]
            for before,after in zip(bodies,drilled):
                if not math.isclose(before.volume()-after.volume(),tool.volume()/2,rel_tol=1e-5):
                    bad('Socket volume check failed.')
            bodies=drilled
        if sum(b.num_tri() for b in bodies)>MAX_TRIANGLES:
            bad('Prepared mesh exceeds the triangle limit. Simplify a copy.')
        result=[]
        for color,body in zip(colors,bodies):
            mesh=body.to_mesh64()
            part=(color,[tuple(round(v,6) for v in p) for p in mesh.vert_properties.tolist()],
                  [tuple(t) for t in mesh.tri_verts.tolist()])
            validate_mesh(part)
            result.append(part)
        if joint:
            _,vs,ts=dowel(joint['diameter'],joint['length'])
            pin=(colors[0],[(a+x,b+y,c+z-joint['length']/2) for a,b,c in vs],ts)
            validate_mesh(pin)
            result.append(pin)
        return result,dims
    except Problem:
        raise
    except (RuntimeError,ValueError,OverflowError,TypeError) as exc:
        raise Problem(400,'Solid cutting failed. Check the manufacturing dependencies or repair a copy of the mesh.') from exc
