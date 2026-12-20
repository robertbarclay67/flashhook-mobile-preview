"""Parametric calibration parts only. Never modifies or drills imported meshes."""
import math
from print_exports import pack_3mf, bad

CLEARANCES = (.20,.30,.40,.50) # diametral clearance in mm
N = 64


def cylinder(diameter,height,offset=0):
    r=diameter/2
    vs=[(offset+r*math.cos(2*math.pi*i/N),r*math.sin(2*math.pi*i/N),z) for z in (0,height) for i in range(N)]
    vs.extend([(offset,0,0),(offset,0,height)])
    ts=[]
    for i in range(N):
        j=(i+1)%N
        ts.extend([(i,j,j+N),(i,j+N,i+N),(2*N,j,i),(2*N+1,i+N,j+N)])
    return '#D5DDE1',vs,ts


def ring(bore,height,offset):
    # 2.4 mm radial nominal wall around the calibrated bore, not a minimum
    # structural wall claim for a future model joint.
    inner=bore/2;outer=inner+2.4
    vs=[(offset+r*math.cos(2*math.pi*i/N),r*math.sin(2*math.pi*i/N),z)
        for r,z in ((outer,0),(outer,height),(inner,0),(inner,height)) for i in range(N)]
    ts=[]
    for i in range(N):
        j=(i+1)%N
        ts.extend([(i,j,j+N),(i,j+N,i+N),            # outer
                   (i+2*N,j+3*N,j+2*N),(i+2*N,i+3*N,j+3*N), # inner
                   (i,j+2*N,j),(i,i+2*N,j+2*N),   # bottom
                   (i+N,j+N,j+3*N),(i+N,j+3*N,i+3*N)]) # top
    return '#D5DDE1',vs,ts


def coupon_parts(diameter,length):
    if type(diameter) not in (int,float) or type(length) not in (int,float) or not math.isfinite(diameter) or not math.isfinite(length) or not 3<=diameter<=8 or not 6<=length<=16:
        bad('Choose a pin diameter of 3–8 mm and length of 6–16 mm.')
    parts=[cylinder(diameter,length)]
    spacing=diameter+7
    for i,c in enumerate(CLEARANCES,1):
        parts.append(ring(diameter+c,min(length,6),i*spacing))
    # Translate entire calibration plate inside positive X/Y coordinates.
    low=[min(v[k] for _,vs,_ in parts for v in vs) for k in (0,1)]
    return [(color,[(x-low[0]+2,y-low[1]+2,z) for x,y,z in vs],ts) for color,vs,ts in parts]


def coupon(diameter,length):
    names=['Peg — nominal diameter']+[f'Socket — +{c:.2f} mm diameter clearance' for c in CLEARANCES]
    return pack_3mf(coupon_parts(diameter,length),names=names)
