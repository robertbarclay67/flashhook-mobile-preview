"""One opt-in Bambu Studio plate. Inputs are solids, never a remote project.

Uses BambuStudio/src/BambuStudio.cpp (load_assemble_plate_list, merge_or_add_object)
and src/CLIUtils.hpp. The laptop constructs the assembly manifest. Studio assigns
one-based filaments to volumes, merges them first and arranges the *whole*
object with the wipe tower. No-AMS receives one already translated solid.
"""
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib

import bambu_slice as b
from bambu_slice import MiB, SliceError, _check

MAPPING = 'Studio did not preserve every solid and PLA color on one plate. Check the project on the laptop.'
MOTION = 'Cannot verify each color in the sliced model paths. Check the plate and Studio version on the laptop.'
OUTPUT = 'plate.gcode.3mf'


def _geometry(raw, size):
    _check(isinstance(raw, bytes) and 284 <= len(raw) <= 84 + 50*150000
           and raw[:80] == b'FlashHook geometry candidate'.ljust(80, b'\0')
           and 84 + 50*struct.unpack_from('<I', raw, 80)[0] == len(raw), b.GEOMETRY)
    lo, hi = [size]*3, [0]*3
    vertices, edges = {}, set()
    volume = 0.
    for face in struct.iter_unpack('<12fH', memoryview(raw)[84:]):
        _check(face[:3] == (0, 0, 0) and not face[-1]
               and all(0 <= v <= size+.001 for v in face[3:12]), b.GEOMETRY)
        p, q, r = face[3:6], face[6:9], face[9:12]
        for k in range(3):
            lo[k] = min(lo[k], p[k], q[k], r[k])
            hi[k] = max(hi[k], p[k], q[k], r[k])
        u = [y-x for x,y in zip(p,q)]
        v = [y-x for x,y in zip(p,r)]
        normal = (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])
        _check(sum(t*t for t in normal) >= 1e-20, b.GEOMETRY)
        volume += sum(a*c for a,c in zip(p, normal))
        a, c, d = (vertices.setdefault(point, len(vertices)) for point in (p,q,r))
        for edge in ((a,c), (c,d), (d,a)):
            _check(edge not in edges, b.GEOMETRY)
            edges.add(edge)
    _check(volume > 0 and all((y,x) in edges for x,y in edges), b.GEOMETRY)
    return lo, hi


def _validate(task, parts):
    _check(isinstance(task, dict) and isinstance(task.get('id'), str)
           and re.fullmatch('[a-f0-9]{32}', task['id']) and type(task.get('sizeMm')) is int
           and task.get('printer') in ('x1c', 'a1-mini')
           and 10 <= task['sizeMm'] <= {'x1c':245,'a1-mini':170}[task['printer']]
           and isinstance(parts, list)
           and ((task.get('mode') == 'ams' and 2 <= len(parts) <= 16)
                or (task.get('mode') == 'no-ams' and len(parts) == 1)), b.GEOMETRY)
    colors, bounds, slots = [], [], []
    _check(sum(len(raw) - 84 for _,raw in parts) <= 50*150000, b.GEOMETRY)
    for color, raw in parts:
        _check(isinstance(color, str) and re.fullmatch('#[0-9a-fA-F]{6}', color), b.GEOMETRY)
        if color.upper() not in colors:
            colors.append(color.upper())
        slots.append(colors.index(color.upper())+1)
        bounds.append(_geometry(raw, task['sizeMm']))
    _check(len(parts) == 1 or 2 <= len(colors) <= 4, b.GEOMETRY)
    _check(all(min(lo[k] for lo,hi in bounds) < .001 for k in range(3))
           and (len(parts) == 1 or abs(max(max(hi) for lo,hi in bounds)-task['sizeMm']) < .001),
           b.GEOMETRY)
    return colors, slots, [[(a+c)/2 for a,c in zip(lo,hi)] for lo,hi in bounds]


def _command(work, exe, configs, parts, colors, slots):
    for key in ('machine', 'process'):
        (work/(key+'.json')).write_text(json.dumps(configs[key]), encoding='utf8')
    filament = dict(configs['filament'])
    filament.setdefault('filament_is_support', ['0'])
    _check(filament['filament_is_support'] == ['0'], b.SETTINGS)
    presets, objects = [], []
    for i in range(1,len(colors)+1):
        presets.append(f'pla{i}.json')
        (work/presets[-1]).write_text(json.dumps(filament), encoding='utf8')
    for i, (_, raw) in enumerate(parts, 1):
        filename = f'part{i}.stl'
        (work/filename).write_bytes(raw)
        objects.append(dict(path=filename, count=1, filaments=[slots[i-1]], assemble_index=[1]))
    args = [str(exe), '--arrange', '1', '--curr-bed-type', b.BED,
            '--load-settings', 'machine.json;process.json', '--load-filaments', ';'.join(presets),
            '--filament-colour', ';'.join(colors), '--slice', '0', '--debug', '1', '--export-3mf', OUTPUT]
    if len(parts) == 1:
        return args + ['part1.stl']
    plate = dict(plate_name='Assembly', need_arrange=True, objects=objects)
    (work/'assembly.json').write_text(json.dumps(dict(plates=[plate])), encoding='utf8')
    return args + ['--load-assemble-list', 'assembly.json']


def _metadata(archive, printer, colors, slots, centers, faces):
    names = archive.namelist()
    _check(len(names) <= 512 and len(set(names)) == len(names)
           and [n for n in names if n.lower().endswith('.gcode')] == ['Metadata/plate_1.gcode']
           and sum(i.file_size for i in archive.infolist()) <= 384*MiB
           and all(i.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                   and '\\' not in i.filename and ':' not in i.filename and not i.filename.startswith('/')
                   and '..' not in i.filename.split('/') for i in archive.infolist()))
    def read(key):
        info = archive.getinfo('Metadata/'+key+'.config')
        _check(0 < info.file_size <= 4*MiB)
        data = archive.read(info)
        _check(b'<!' not in data and b'\0' not in data)
        return data
    cfg = json.loads(read('project_settings'))
    model, quality, material, _ = b.PRINTERS[printer]
    count = len(colors)
    _check(cfg['printer_settings_id'] == model+' 0.4 nozzle'
           and cfg['print_settings_id'] == quality and not cfg.get('post_process')
           and cfg['nozzle_diameter'] == ['0.4'] and float(cfg['layer_height']) == .2
           and cfg['curr_bed_type'] == b.BED and cfg['filament_settings_id'] == [material]*count
           and cfg['filament_type'] == ['PLA']*count
           and [v.upper() for v in cfg['filament_colour']] == colors, MAPPING)
    # Verify one assembled object and the actual exported volume assignments.
    objects = ET.fromstring(read('model_settings')).findall('object')
    _check(len(objects) == 1 and len(objects[0].findall('part')) == len(slots), MAPPING)
    shifts, seen = [], set()
    for part in objects[0].findall('part'):
        meta = {m.get('key'):m.get('value') for m in part.findall('metadata')}
        source = re.fullmatch(r'part([1-9][0-9]?)\.stl', meta.get('source_file',''))
        _check(source, MAPPING)
        i = int(source[1]) - 1
        _check(part.get('subtype') == 'normal_part' and 0 <= i < len(slots) and i not in seen
               and meta.get('extruder', '1' if count == 1 else '') == str(slots[i])
               and part.find('mesh_stat').get('face_count') == str(faces[i])
               and all(part.find('mesh_stat').get(flag, '0') == '0' for flag in
                       ('edges_fixed','degenerate_facets','facets_removed','facets_reversed','backwards_edges')), MAPPING)
        seen.add(i)
        # A common translation is allowed. Independently centered parts would
        # lose their relative positions and can overlap on the sliced plate.
        matrix = [float(n) for n in meta['matrix'].split()]
        _check(len(matrix) == 16 and [n for j,n in enumerate(matrix) if j not in (3,7,11)]
               == [1,0,0, 0,1,0, 0,0,1, 0,0,0,1], MAPPING)
        shifts.append([matrix[4*k+3]-centers[i][k] for k in range(3)])
    _check(all(math.dist(x, shifts[0]) < .01 for x in shifts), MAPPING)
    plates = ET.fromstring(read('slice_info')).findall('plate')
    _check(len(plates) == 1 and len(plates[0].findall('object')) == 1
           and plates[0].find('object').get('skipped') == 'false'
           and all(m.get('value') in ('0','false') for m in plates[0].findall("metadata[@key='outside']")),
           MAPPING)
    materials = sorted(plates[0].findall('filament'), key=lambda m: int(m.get('id')))
    _check(len(materials) == count, MAPPING)
    grams = []
    for i, m in enumerate(materials):
        weight = float(m.get('used_g'))
        _check(m.get('id') == str(i+1) and m.get('color').upper() == colors[i]
               and m.get('type') == 'PLA' and 0 < weight < 100000
               and m.get('used_for_object','1') in ('1','true'), MAPPING)
        grams.append(weight)
    return grams


def _raster(strokes, bed):
    n = 512
    pixels = bytearray(b'\x55\x65\x78' * n * n)
    budget = 2_000_000
    for color, lines in strokes:
        ink = bytes.fromhex(color[1:])
        for line in lines:
            x, y, u, v = (round(a*(n-3)/bed)+1 for a in line)
            length = max(1, abs(u-x), abs(v-y))
            budget -= length
            _check(budget >= 0)
            for j in range(length+1):
                offset = 3*((n-1-round(y+(v-y)*j/length))*n+round(x+(u-x)*j/length))
                pixels[offset:offset+3] = ink
    def chunk(key, data):
        return struct.pack('>I',len(data))+key+data+struct.pack('>I', zlib.crc32(key+data))
    scan = b''.join(b'\0'+pixels[i:i+n*3] for i in range(0,len(pixels),n*3))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',n,n,8,2,0,0,0))
            +chunk(b'IDAT',zlib.compress(scan))+chunk(b'IEND',b''))


# Studio's change macros move outside the bed. Track modal XY/E and tool
# through them, but never count flushing or tower paths as a model color.
_EVENT = re.compile(br'(?m)^[ \t]*(?:T\d+\b[^\n]*|; (?:WIPE_TOWER_(?:START|END)|'
                    br'V?FLUSH_(?:START|END)|FilamentChangeGCode(?:Start|End))\r?$)')
_LAYER = re.compile(br'(?m)^; (CHANGE_LAYER|MACHINE_END_GCODE_START)\r?$')
_LABEL = re.compile(br'(?m)^; layer num/total_layer_count: (\d+)/(\d+)\r?$')


def _paths(data, colors, bed, count):
    change = []
    for event in _LAYER.finditer(data):
        _check(len(change) <= count, MOTION)
        change.append(event)
    _check(len(change) == count+1 and change[-1][1] == b'MACHINE_END_GCODE_START'
           and all(m[1] == b'CHANGE_LAYER' for m in change[:-1]), MOTION)
    head = data[:change[0].start()]
    _check(head.count(b'; MACHINE_START_GCODE_END') == 1 and len(head) <= 2*MiB, MOTION)
    tools = [int(v) for v in re.findall(br'(?m)^[ \t]*T(\d+)\b', head) if int(v) < 255]
    tool = tools[-1] if tools else (0 if len(colors) == 1 else None)
    state, _ = b._motion(head, (None, None, 0., False, True), False)
    deadline = time.monotonic()+180
    seen, frames, milestones = set(), {}, {1}
    wanted = {(count*k+3)//4 for k in range(1,5)}
    for i in range(1,count+1):
        left, right = change[i-1].start(), change[i].start()
        _check(right-left <= 8*MiB and time.monotonic() <= deadline, MOTION)
        layer = data[left:right]
        _check(_LABEL.findall(layer) == [(str(i).encode(), str(count).encode())]
               and not re.search(br'(?m)^[ \t]*(?:G20|G28|M1020)\b',layer), MOTION)
        pending, strokes, pos = set(), [], 0
        def advance(block):
            nonlocal state
            state, lines = b._motion(block, state, not pending)
            if lines:
                _check(tool in range(len(colors)) and all(-.01 <= x <= bed+.01 for line in lines for x in line), MOTION)
                strokes.append((colors[tool],lines))
                if tool not in seen:
                    milestones.add(i)
                    seen.add(tool)
        for event in _EVENT.finditer(layer):
            advance(layer[pos:event.start()])
            pos = event.end()
            token = event[0].strip()
            if token.startswith(b'T'):
                value = int(re.match(br'T(\d+)',token)[1])
                if value not in (1000,1100):
                    _check(value in range(len(colors)), MOTION)
                    tool = value
            elif token.endswith((b'START', b'Start')):
                _check(token[:-5] not in pending, MOTION)
                pending.add(token[:-5])
            else:
                _check(token[:-3] in pending, MOTION)
                pending.remove(token[:-3])
        advance(layer[pos:])
        _check(not pending and (i != 1 or sum(len(lines) for _,lines in strokes) >= 3), MOTION)
        if (i in wanted or i in milestones) and strokes:
            frames[i] = _raster(strokes, bed)
    _check(len(seen) == len(colors) and 1 in frames, MOTION)
    png = frames.pop(1)
    samples = {}
    total = len(png)
    for i in sorted(frames,key=lambda i:(i not in milestones,-i)):
        if len(samples) < 4 and total+len(frames[i]) <= 768*1024:
            samples[i] = frames[i]
            total += len(frames[i])
    return png, dict(sorted(samples.items()))


def _inspect(path, printer, colors, slots, centers, faces):
    _check(b._regular(path, 128*MiB))
    with path.open('rb') as fp:
        digest = hashlib.file_digest(fp, 'sha256').hexdigest()
        fp.seek(0)
        with zipfile.ZipFile(fp) as z:
            grams = _metadata(z, printer, colors, slots, centers, faces)
            info = z.getinfo('Metadata/plate_1.gcode')
            _check(info.file_size <= 192*MiB and z.testzip() is None)
            data = z.read(info)
    header = data[:65536]
    def field(pattern):
        values = re.findall(pattern, header, re.I)
        _check(len(values) == 1)
        return values[0].decode('ascii').strip()
    version = field(rb'; generated by Bambu ?Studio\s+([0-9.]{3,24})')
    count = int(field(rb'; total layer number:[ \t]*(\d{1,5})\s*\r?\n'))
    duration = field(rb'total estimated time:[ \t]*([0-9dhms ]{1,50})\r?\n')
    _check(1 <= count <= 50000 and duration)
    png, samples = _paths(data, colors, b.PRINTERS[printer][3], count)
    stats = dict(layers=count, version=version, time=duration, sha256=digest,
                 filament=f'{sum(grams):.2f} g', preview='First layer · model paths by filament')
    return stats, png, samples


def run(folder: Path, task: dict, parts: list[tuple[str,bytes]]):
    """Handle one digest-checked transfer, never resume or overwrite a job."""
    try:
        colors, slots, centers = _validate(task, parts)
        exe = b._studio()
        configs = b._profiles(exe, task['printer'])
        root = Path(folder)
        root.mkdir(parents=True,exist_ok=True)
        _check(root.is_absolute() and root.resolve(strict=True) == root
               and shutil.disk_usage(root).free >= 1024*MiB,
               'Check the local worker folder and free at least 1 GiB on the laptop.')
        work = root/task['id']
        work.mkdir(exist_ok=False)
        args = _command(work, exe, configs, parts, colors, slots)
        result = subprocess.run(args,cwd=work,shell=False,timeout=600,
                                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        _check(result.returncode == 0,
               'Studio could not slice this plate. Check assembly support, profile and purge tower clearance.')
        return _inspect(work/OUTPUT, task['printer'], colors, slots, centers, [(len(raw)-84)//50 for _,raw in parts])
    except SliceError:
        raise
    except FileExistsError:
        raise SliceError('This plate already has a local folder. Review it before retrying.') from None
    except subprocess.TimeoutExpired:
        raise SliceError('Studio exceeded ten minutes. Inspect the plate on the laptop.') from None
    except Exception:
        raise SliceError(b.SLICE) from None
