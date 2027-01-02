"""Fixed local sample workflows for tool qualification, not execution grants.

Only built-in synthetic inputs, trusted fixed local executable locations,
temporary output, CPU-only operations, bounded timeouts. No arbitrary commands,
network fetches, app installation, user assets, printers, or remote dispatch.
"""
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import time

TESTS = {'openscad': 'cube-stl-v1', 'ffmpeg': 'lossless-video-v1'}
VERSION = re.compile(r'[vV]?[0-9][A-Za-z0-9.+:~_-]{0,79}\Z')
MAX_OUTPUT = 2 * 1024 * 1024


def executable(tool):
    """Resolve fixed locations only; never search PATH or use inventory strings."""
    if tool not in ('openscad', 'ffmpeg', 'ffprobe'):
        return None
    if os.name == 'nt':
        base = Path(os.environ.get('ProgramFiles', ''))
        if tool == 'openscad':
            candidates = [base/'OpenSCAD/openscad.com', base/'OpenSCAD/openscad.exe']
        else:
            name = tool + '.exe'
            candidates = [base/'ffmpeg/bin'/name, Path('C:/ffmpeg/bin')/name,
                          Path.home()/'scoop/apps/ffmpeg/current/bin'/name]
    elif sys.platform.startswith('linux'):
        candidates = [Path('/usr/bin')/tool, Path('/usr/local/bin')/tool]
    else:
        return None
    for p in candidates:
        try:
            if p.is_absolute() and not str(p).startswith('\\\\') and p.is_file():
                resolved = p.resolve(strict=True)
                if resolved.is_file() and resolved.is_absolute() and not str(resolved).startswith('\\\\'):
                    return resolved
        except (OSError, ValueError):
            pass
    return None


class Refused(Exception):
    """Fixed reason code, never raw app output."""


def _run(exe, args, work, seconds=20):
    env = dict(os.environ)
    for key in ('QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH','QT_QPA_PLATFORMTHEME',
                'OPENSCADPATH','FFREPORT','LD_PRELOAD','LD_LIBRARY_PATH','PYTHONPATH'):
        env.pop(key, None)
    env.update(LC_ALL='C', XDG_CONFIG_HOME=str(work/'config'),
               XDG_CACHE_HOME=str(work/'cache'), XDG_DATA_HOME=str(work/'data'),
               QT_QPA_PLATFORM='offscreen')
    if os.name == 'nt':
        env['APPDATA']=str(work/'config')
        env['LOCALAPPDATA']=str(work/'cache')
    try:
        # All arguments come from this module; outputs are private and never shared.
        with tempfile.TemporaryFile(dir=work) as log:
            result=subprocess.run([str(exe), *map(str,args)], cwd=work, env=env,
                                  stdin=subprocess.DEVNULL, stdout=log,
                                  stderr=subprocess.STDOUT, timeout=seconds,
                                  check=False, shell=False,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if result.returncode:raise Refused('process-failed')
            if log.tell()>65536:raise Refused('output-limit')
            log.seek(0)
            return log.read(65536).decode('utf-8','replace')
    except subprocess.TimeoutExpired:
        raise Refused('timeout') from None
    except OSError:
        raise Refused('launch-failed') from None


def _version(exe, tool, work):
    flag='--version' if tool=='openscad' else '-version'
    raw=_run(exe,[flag],work,8)
    pattern=r'(?im)^OpenSCAD version\s+(\S+)' if tool=='openscad' else r'(?im)^ffmpeg version\s+(\S+)'
    match=re.search(pattern,raw)
    value=match.group(1) if match else None
    if value and VERSION.fullmatch(value):return value
    raise Refused('version-unverified')


def _bounded(path, limit=MAX_OUTPUT):
    if not path.is_file() or path.is_symlink() or not 0<path.stat().st_size<=limit:
        raise Refused('missing-or-oversized-output')
    raw=path.read_bytes()
    if len(raw)>limit:raise Refused('output-limit')
    return raw


def validate_cube(raw):
    # ASCII and binary STL are both legitimate. No unbounded mesh libraries.
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_OUTPUT:
        raise Refused('invalid-mesh')
    if len(raw)>=84 and len(raw)==84+50*struct.unpack_from('<I',raw,80)[0]:
        tris=[tuple(struct.unpack_from('<3f',raw,84+i*50+12+j*12) for j in range(3))
              for i in range((len(raw)-84)//50)]
    else:
        try:
            coordinates=re.findall(r'(?im)^\s*vertex\s+(\S+)\s+(\S+)\s+(\S+)\s*$',raw.decode('ascii'))
            points=[tuple(map(float,p)) for p in coordinates]
        except (UnicodeError,ValueError):
            raise Refused('invalid-mesh') from None
        if len(points)%3:raise Refused('invalid-mesh')
        tris=[tuple(points[i:i+3]) for i in range(0,len(points),3)]
    if len(tris)!=12:raise Refused('unexpected-triangle-count')
    edges=Counter(); directed=Counter(); points=set(); volume=0.
    for a,b,c in tris:
        if any(not math.isfinite(x) or abs(x)>20.001 for p in (a,b,c) for x in p):
            raise Refused('invalid-mesh')
        if len({a,b,c})!=3:raise Refused('degenerate-triangle')
        points.update((a,b,c))
        for p,q in ((a,b),(b,c),(c,a)):
            edges[tuple(sorted((p,q)))]+=1
            directed[(p,q)]+=1
        cross=(b[1]*c[2]-b[2]*c[1],b[2]*c[0]-b[0]*c[2],b[0]*c[1]-b[1]*c[0])
        volume+=sum(a[i]*cross[i] for i in range(3))/6
    dimensions=[max(p[i] for p in points)-min(p[i] for p in points) for i in range(3)]
    if (len(points)!=8 or len(edges)!=18 or set(edges.values())!={2}
            or any(directed[(p,q)]!=directed[(q,p)] for p,q in edges)):
        raise Refused('nonmanifold-or-inconsistent-winding')
    if any(abs(d-20)>0.001 for d in dimensions) or abs(abs(volume)-8000)>0.1:
        raise Refused('unexpected-mesh-dimensions')
    return dict(dimensionsMm=[round(d,3) for d in dimensions],triangles=len(tris),
                volumeMm3=round(abs(volume),2),watertight=True)


def _openscad(exe, work):
    source=work/'cube.scad'; out=work/'cube.stl'
    source.write_text('cube([20,20,20]);\n',encoding='ascii')
    _run(exe,['-o',out.name,source.name],work)
    return validate_cube(_bounded(out))


def _ffmpeg(exe, work):
    # Original silent, eight-frame 64x48 color fixture, no asset or codec download.
    w,h,frames,fps=64,48,8,4
    raw=bytes((x*3+y*5+frame*17+c*61)%256
              for frame in range(frames) for y in range(h) for x in range(w) for c in range(3))
    source=work/'fixture.rgb'; encoded=work/'fixture.mkv'; decoded=work/'decoded.rgb'
    source.write_bytes(raw)
    common=['-hide_banner','-loglevel','error','-nostdin','-y','-protocol_whitelist','file,pipe']
    _run(exe,[*common,'-f','rawvideo','-pixel_format','rgb24','-video_size',f'{w}x{h}',
              '-framerate',str(fps),'-i',source.name,'-map','0:v:0','-an','-threads','1',
              '-c:v','ffv1','-pix_fmt','bgr0','-f','matroska',encoded.name],work)
    output=_bounded(encoded)
    _run(exe,[*common,'-threads','1','-i',encoded.name,'-map','0:v:0','-an','-threads','1',
              '-c:v','rawvideo','-pix_fmt','rgb24','-f','rawvideo',decoded.name],work)
    if _bounded(decoded)!=raw:raise Refused('decoded-frame-mismatch')
    return dict(width=w,height=h,frames=frames,fps=fps,codec='ffv1',container='matroska',
                encodedBytes=len(output),decodedExact=True)


def run(tool):
    if tool not in TESTS:raise ValueError('Unknown fixed qualification test.')
    result=dict(tool=tool,test=TESTS[tool],state='unavailable',reason='not-found',
                version=None,elapsedMs=0,metrics=None)
    start=time.monotonic()
    exe=executable(tool)
    if not exe:return result
    try:
        with tempfile.TemporaryDirectory(prefix='my-ai-cloud-qualification-') as tmp:
            work=Path(tmp)
            result['version']=_version(exe,tool,work)
            result['metrics']=(_openscad if tool=='openscad' else _ffmpeg)(exe,work)
            result.update(state='passed',reason=None)
    except Refused as exc:
        result.update(state='failed',reason=str(exc),metrics=None)
    except (OSError,ValueError,TypeError,struct.error):
        result.update(state='failed',reason='invalid-local-output',metrics=None)
    result['elapsedMs']=round((time.monotonic()-start)*1000)
    return result


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('tool',choices=tuple(TESTS)+('all',))
    args=p.parse_args()
    results=[run(t) for t in (TESTS if args.tool=='all' else (args.tool,))]
    print(json.dumps(dict(schema=1,platform=sys.platform,results=results),indent=2))
    sys.exit(0 if all(r['state']!='failed' for r in results) else 1)
