"""Opt-in local Bambu Studio slicer. No printer, shell or network client.

Only accepts the small binary STL emitted by print_exports.stl. Studio receives
local stock presets and fixed filenames, never a project, script, path or
command line from another device. Keep the sliced archive local for review.
"""
import hashlib
import io
import time
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import zipfile
import zlib

PRINTERS = {
    'x1c': ('Bambu Lab X1 Carbon', '0.20mm Standard @BBL X1C', 'Generic PLA', 256),
    'a1-mini': ('Bambu Lab A1 mini', '0.20mm Standard @BBL A1M', 'Generic PLA @BBL A1M', 180),
}
BED = 'Textured PEI Plate'
MiB = 1024 * 1024
SETTINGS = 'Check the bundled 0.4 mm, Standard 0.20 mm and Generic PLA profiles in Bambu Studio.'
GEOMETRY = 'Check the model digest, size and solid geometry before sending a fresh copy.'
SLICE = 'Studio did not return a verifiable single sliced plate. Inspect the model and profiles on the laptop.'


class SliceError(Exception):
    """Short messages safe to display without disclosing local files."""


def _check(ok, message=SLICE):
    if not ok:
        raise SliceError(message)


def _studio():
    if os.name == 'nt':
        try:
            from gpu_windows import _executable
            return _executable('bambu')  # Windows known folder, no reparse points
        except (OSError, RuntimeError):
            pass
    raise SliceError('Install Bambu Studio for Windows in its standard Program Files location on the laptop.')


def _regular(path, limit):
    return (path.is_file() and path.resolve(strict=True) == path
            and not (getattr(path.stat(), 'st_file_attributes', 0) & 0x400)
            and 0 < path.stat().st_size <= limit)


def _preset(root, kind, name, parents=()):
    # Studio CLI needs full presets, not the leaves used by the GUI.
    # https://github.com/bambulab/BambuStudio/wiki/Command-Line-Usage
    _check(isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9 _@.()-]{1,120}', name)
           and name not in parents and len(parents) < 10, SETTINGS)
    path = root / kind / (name + '.json')
    _check(_regular(path, MiB), SETTINGS)
    leaf = json.loads(path.read_text(encoding='utf-8-sig'))
    _check(leaf['name'] == name and leaf.get('type', kind) == kind
           and leaf.get('from', 'system') == 'system', SETTINGS)
    chain = parents + (name,)
    parent = leaf.pop('inherits', '')
    output = _preset(root, kind, parent, chain) if parent else {}
    templates = leaf.pop('include', [])
    _check(isinstance(templates, list) and len(templates) <= 16, SETTINGS)
    for template in templates:
        output.update(_preset(root, kind, template, chain))
    output.update(leaf)
    _check(not output.get('post_process'), SETTINGS)
    return output


def _profiles(exe, printer):
    try:
        root = exe.parent / 'resources' / 'profiles' / 'BBL'
        model, quality, material, _ = PRINTERS[printer]
        device = model + ' 0.4 nozzle'
        machine = _preset(root, 'machine', device)
        process = _preset(root, 'process', quality)
        filament = _preset(root, 'filament', material)
        _check(machine['printer_model'] == model and machine['nozzle_diameter'] == ['0.4']
               and machine['machine_start_gcode'] and machine['machine_end_gcode']
               and float(process['layer_height']) == 0.2 and filament['filament_type'] == ['PLA']
               and all(device in d['compatible_printers'] for d in (process, filament)), SETTINGS)
        machine['printer_settings_id'] = device
        machine.setdefault('nozzle_volume_type', ['Standard'])
        process['print_settings_id'] = quality
        filament['filament_settings_id'] = [material]
        filament.setdefault('filament_self_index', ['1'])
        _check(machine['nozzle_volume_type'] == ['Standard'], SETTINGS)
        for kind, d in [('machine', machine), ('process', process), ('filament', filament)]:
            _check(d['type'] == kind and d['from'] == 'system', SETTINGS)
        return dict(machine=machine, process=process, filament=filament)
    except (OSError, LookupError, TypeError, ValueError, RecursionError, RuntimeError):
        raise SliceError(SETTINGS) from None


def detect():
    try:
        exe = _studio()
    except SliceError as e:
        return dict(ready=False, message=str(e), printers=[])
    printers = []
    for printer in PRINTERS:
        try:
            _profiles(exe, printer)
            printers.append(printer)
        except SliceError:
            continue
    return dict(ready=bool(printers), printers=printers,
                message='Bambu Studio profiles found. Preview only.' if printers else SETTINGS)


def _validate(task, raw):
    _check(isinstance(task, dict) and isinstance(task.get('id'), str)
           and re.fullmatch('[a-f0-9]{32}', task['id']) and isinstance(task.get('printer'), str)
           and task['printer'] in PRINTERS and type(task.get('sizeMm')) is int, GEOMETRY)
    size = task['sizeMm']
    _check(10 <= size <= {'x1c': 245, 'a1-mini': 170}[task['printer']] and isinstance(raw, bytes)
           and 284 <= len(raw) <= 84 + 50 * 150000 and (len(raw) - 84) % 50 == 0
           and raw[:80] == b'FlashHook geometry candidate'.ljust(80, b'\0')
           and struct.unpack_from('<I', raw, 80)[0] == (len(raw) - 84) // 50
           and hashlib.sha256(raw).hexdigest() == task.get('sha256'), GEOMETRY)
    extent = 0
    for face in struct.iter_unpack('<12fH', memoryview(raw)[84:]):
        coords = face[3:12]
        _check(face[:3] == (0, 0, 0) and face[-1] == 0
               and all(0 <= v <= size + .001 for v in coords)
               and len({coords[:3], coords[3:6], coords[6:]}) == 3, GEOMETRY)
        extent = max(extent, *coords)
    _check(abs(extent - size) < .001, GEOMETRY)


def _raster(points, bed):
    """Draw a layer of actual extrusion centerlines on a square plate."""
    n = 512
    b = bytearray(b'\x0d\x1b\x2d' * n * n)
    for i in range(n):
        for j in range(0, n, n//8):
            for off in (i*n+j, j*n+i):
                b[off*3:off*3+3] = b'\x24\x36\x4c'
    def pixel(x):
        _check(-.01 <= x <= bed+.01)
        return round(x*(n-3)/bed)+1
    budget = 2_000_000
    for x0, y0, x1, y1 in points:
        x, y, u, v = map(pixel, (x0, y0, x1, y1))
        length = max(1, abs(u-x), abs(v-y))
        budget -= length
        _check(budget >= 0)
        for j in range(length+1):
            off = 3*((n-1-round(y+(v-y)*j/length))*n+round(x+(u-x)*j/length))
            b[off:off+3] = b'\x87\xf3\xcc'
    def chunk(key, data):
        return struct.pack('>I', len(data))+key+data+struct.pack('>I', zlib.crc32(key+data))
    scan = b''.join(b'\0'+b[i:i+n*3] for i in range(0, len(b), n*3))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR', struct.pack('>IIBBBBB', n, n, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(scan)) + chunk(b'IEND', b''))


def _arc(op, x, y, u, v, words):
    _check('I' in words or 'J' in words)
    cx, cy = x+words.get('I', 0), y+words.get('J', 0)
    r = math.hypot(x-cx, y-cy)
    _check(0 < r <= 5000 and abs(math.hypot(u-cx, v-cy)-r) < .1)
    start = math.atan2(y-cy, x-cx)
    sign = -1 if op == b'G2' else 1
    span = sign * (((math.atan2(v-cy, u-cx)-start)*sign) % math.tau or math.tau)
    steps = max(1, math.ceil(abs(span)*r/.4))
    _check(steps < 4096)
    for i in range(1, steps+1):
        a = start + span*i/steps
        nx, ny = cx + r*math.cos(a), cy + r*math.sin(a)
        yield x, y, nx, ny
        x, y = nx, ny


def _motion(block, state, draw):
    x, y, e, relative, relative_e = state
    lines = []
    for line in io.BytesIO(block):
        args = line.partition(b';')[0].split()
        if not args:
            continue
        op = args[0]
        if op in (b'G90', b'G91'):
            relative = op == b'G91'
        if op in (b'M82', b'M83'):
            relative_e = op == b'M83'
        if op not in (b'G0', b'G1', b'G2', b'G3', b'G92'):
            continue
        words = {chr(s[0]): float(s[1:]) for s in args[1:] if s[0] in b'XYEIJ' and len(s)>1}
        _check(all(math.isfinite(num) for num in words.values()))
        if op == b'G92':
            x, y, e = words.get('X', x), words.get('Y', y), words.get('E', e)
            continue
        if relative:
            u = x + words.get('X', 0) if x is not None else None
            v = y + words.get('Y', 0) if y is not None else None
        else:
            u, v = words.get('X', x), words.get('Y', y)
        amount = words.get('E', 0) if relative_e else words.get('E', e) - e
        e += amount
        if draw and amount > 0 and ('X' in words or 'Y' in words):
            _check(None not in (x, y, u, v))
            if op in (b'G2', b'G3'):
                lines.extend(_arc(op, x, y, u, v, words))
            elif (x, y) != (u, v):
                lines.append((x, y, u, v))
            _check(len(lines) <= 100000)
        x, y = u, v
    return (x, y, e, relative, relative_e), lines


def _paths(data):
    # Parse modal state through the purge sequence but never draw those moves.
    sections = re.split(br'(?m)^; CHANGE_LAYER\r?$', data, maxsplit=1)
    _check(len(sections) == 2)
    header, layer = sections
    layer = re.split(br'(?m)^; (?:CHANGE_LAYER|MACHINE_END_GCODE_START)\r?$', layer, maxsplit=1)[0]
    state, _ = _motion(header, (None, None, 0., False, True), False)
    _, lines = _motion(layer, state, True)
    _check(len(lines) >= 3)
    return lines


def _check_plate(z, printer):
    model, quality, material, bed = PRINTERS[printer]
    names = z.namelist()
    _check(len(names) <= 512 and len(set(names)) == len(names)
           and [n for n in names if n.lower().endswith('.gcode')] == ['Metadata/plate_1.gcode']
           and sum(i.file_size for i in z.infolist()) <= 384*MiB
           and z.getinfo('Metadata/project_settings.config').file_size <= 4*MiB)
    cfg = json.loads(z.read('Metadata/project_settings.config'))
    _check(cfg['printer_settings_id'] == model+' 0.4 nozzle'
           and cfg['print_settings_id'] == quality
           and cfg['filament_settings_id'] == [material] and cfg['filament_type'] == ['PLA']
           and cfg['nozzle_diameter'] == ['0.4'] and float(cfg['layer_height']) == .2
           and cfg['curr_bed_type'] == BED, 'Slice settings differ from the requested plate. Check Studio on the laptop.')


def _inspect(path, printer):
    bed = PRINTERS[printer][3]
    _check(_regular(path, 128*MiB))
    with zipfile.ZipFile(path) as z:
        _check_plate(z, printer)
        with z.open('Metadata/plate_1.gcode') as f:
            start = f.read(4*MiB)
            # Read to EOF to verify the CRC without unbounded memory use.
            while f.read(MiB):
                pass
    header = start[:65536]
    def field(pattern):
        m = re.search(pattern, header, re.I)
        return m[1].decode('ascii').strip() if m else ''
    version = field(rb'; generated by Bambu ?Studio\s+([0-9.]{3,24})') or 'Unknown'
    layers = int(field(rb'; total layer number:\s*(\d{1,6})\s*\r?\n') or 0)
    duration = field(rb'total estimated time:[ \t]*([0-9dhms ]{1,50})\r?\n') or 'Unavailable'
    grams = field(rb'; total filament weight \[g\]\s*:\s*([0-9.]{1,15})\s*\r?\n')
    _check(1 <= layers <= 50000 and (start.count(b'; CHANGE_LAYER') >= 2
                                   or layers == 1 and b'; MACHINE_END_GCODE_START' in start))
    png = _raster(_paths(start), bed)
    with path.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    stats = dict(layers=layers, version=version, time=duration,
                 filament=grams+' g' if grams else 'Unavailable',
                 preview='First layer · extrusion paths', sha256=digest)
    return stats, png


def run(folder: Path, task: dict, raw: bytes):
    """Consume exactly one request. Never replace a previous run or start a print."""
    try:
        _validate(task, raw)
        exe = _studio()
        configs = _profiles(exe, task['printer'])
        root = Path(folder)
        root.mkdir(parents=True, exist_ok=True)
        _check(root.is_absolute() and root.resolve(strict=True) == root
               and shutil.disk_usage(root).free >= 1024*MiB,
               'Check the local Windows worker folder and free at least 1 GiB on the laptop.')
        work = root / task['id']
        work.mkdir(exist_ok=False)
        for key, cfg in configs.items():
            (work/(key+'.json')).write_text(json.dumps(cfg), encoding='utf-8')
        (work/'model.stl').write_bytes(raw)
        args = [str(exe), '--arrange', '1', '--curr-bed-type', BED,
                '--load-settings', 'machine.json;process.json', '--load-filaments', 'filament.json',
                '--slice', '0', '--debug', '1', '--export-3mf', 'plate.gcode.3mf', 'model.stl']
        result = subprocess.run(args, cwd=work, shell=False, timeout=600,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _check(result.returncode == 0, 'Bambu Studio failed to slice. Check Studio, profiles and the STL on the laptop.')
        return _inspect(work/'plate.gcode.3mf', task['printer'])
    except SliceError:
        raise
    except FileExistsError:
        raise SliceError('This slice already has a laptop folder. Review the existing result before retrying.') from None
    except subprocess.TimeoutExpired:
        raise SliceError('The Studio slicing process exceeded ten minutes. Review this job on the laptop.') from None
    except Exception:
        raise SliceError(SLICE) from None


def sample_layers(path: Path, printer: str, count: int, sha256: str) -> dict[int, bytes]:
    """Optional, one-based quarterly samples. Never approximate a layer number.

    The header and the two independent layer markers must all agree. For
    stock absolute XY and relative extrusion we only need the last position
    before each sampled layer. Modal programs require a full state walk, so
    they have a smaller size limit. Failure leaves the original review intact.
    """
    try:
        deadline = time.monotonic() + 10
        _check(type(count) is int and 2 <= count <= 50000 and printer in PRINTERS)
        _check(_regular(path, 32*MiB))
        with path.open('rb') as f:
            blob = f.read(32*MiB + 1)
        _check(len(blob) <= 32*MiB and hashlib.sha256(blob).hexdigest() == sha256)
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            _check_plate(z, printer)
            info = z.getinfo('Metadata/plate_1.gcode')
            _check(info.file_size <= 48*MiB and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED))
            data = z.read(info)
        del blob
        start = b'; MACHINE_START_GCODE_END'
        end = b'; MACHINE_END_GCODE_START'
        change = b'; CHANGE_LAYER'
        label = b'; layer num/total_layer_count:'
        _check(data.count(start) == data.count(end) == 1)
        first, last = data.index(start), data.index(end)
        _check(0 < first < last and first < MiB
               and data.count(change, first, last) == data.count(label, first, last) == count)
        totals = re.findall(br'(?m)^; total layer number:[ \t]*(\d{1,5})\r?$', data[:first])
        _check(len(totals) == 1 and int(totals[0]) == count)
        marker = re.compile(br'(?m)^; CHANGE_LAYER\r?$')
        positions = [m.start() for m in marker.finditer(data, first, last)]
        _check(len(positions) == count and first < positions[0] < MiB and positions[-1] < last)
        positions.append(last)
        _check(data[last-1] == 10 and data[first-1] == 10)
        _check(not any(data.find(k, first, last) >= 0 for k in
                       (b'WIPE_TOWER_START', b'FLUSH_START', b'NOZZLE_CHANGE_START', b'\nG28', b'\nG20')))
        state, _ = _motion(data[:positions[0]], (None, None, 0., False, True), False)
        quick = (not state[3] and state[4] and data.find(b'M82', first, last) < 0
                 and data.find(b'G91', first, last) < 0)
        _check(quick or len(data) <= 8*MiB)
        wanted = {(count*k + 3)//4 for k in range(1, 5)} - {1}
        result = {}
        for i in range(1, count+1):
            left, right = positions[i-1], positions[i]
            _check(right-left <= 2*MiB and time.monotonic() < deadline)
            expected = b'\n' + label + b' %d/%d' % (i, count)
            offset = data.find(expected, left, right)
            _check(offset >= 0 and data[offset+len(expected):offset+len(expected)+1] in (b'\r', b'\n'))
            if quick:
                if i not in wanted:
                    continue
                # G90 + M83 means all prior extrusion amounts are irrelevant.
                # Recover both XY axes from nearby full lines or omit samples.
                tail = data[max(first, left-16384):left].partition(b'\n')[2]
                state, _ = _motion(tail, (None, None, 0., False, True), False)
            state, paths = _motion(data[left:right], state, i in wanted)
            if i in wanted:
                _check(len(paths) >= 3)
                png = _raster(paths, PRINTERS[printer][3])
                _check(len(png) <= 512*1024 and time.monotonic() < deadline)
                result[i] = png
        return result
    except Exception:
        return {}
