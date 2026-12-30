"""Repack saved FlashHook print candidates after a pre-claim cancellation.

The caller checks the stored download digest before recovery and each original
plate input digest afterwards. Never accept a user-supplied archive here.
"""
import io
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib

import plate_codec
from color_solids import MAX_PARTS
from print_exports import CORE, MAT, MAX_FILE, MAX_TRIANGLES, stl


def _check(ok):
    if not ok:
        raise ValueError('Unexpected saved print candidate.')


def _member(raw, bundle=False):
    # Read only the known member, in memory. No extraction or relationship lookup.
    _check(22 <= len(raw) <= MAX_FILE)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        if bundle:
            _check(4 <= len(names) <= MAX_PARTS + 2 and names[0] == 'assembled-reference.3mf'
                   and names[-1] == 'READ-ME.txt')
            for i, name in enumerate(names[1:-1], 1):
                _check(re.fullmatch(rf'part-{i:03d}-[A-F0-9]{{6}}\.3mf', name))
            target = names[0]
        else:
            _check(names == ['[Content_Types].xml', '_rels/.rels', '3D/3dmodel.model'])
            target = names[-1]
        entry = z.getinfo(target)
        _check(entry.compress_type == zipfile.ZIP_DEFLATED and 0 < entry.file_size <= MAX_FILE)
        return z.read(entry)


def _parts(raw):
    # color_solids._model writes the assembled, untransformed meshes in plate
    # order at the same six-decimal precision as the original rounded vertices.
    xml = _member(raw)
    _check(xml.startswith(b"<?xml version='1.0' encoding='utf-8'?>"))
    _check(xml.isascii() and b'\0' not in xml and b'<!' not in xml and b'&' not in xml)
    _check(xml.count(b'<') <= 4 * MAX_TRIANGLES + 512)
    root = ET.fromstring(xml)
    core, mat = '{' + CORE + '}', '{' + MAT + '}'
    _check(root.tag == core + 'model' and root.get('unit') == 'millimeter')
    resources, build = root
    _check(resources.tag == core + 'resources' and build.tag == core + 'build')
    palette, *objects, assembly = resources
    _check(palette.tag == mat + 'colorgroup' and palette.get('id') == '1' and 2 <= len(palette) <= 4)
    _check(2 <= len(objects) <= MAX_PARTS and assembly.tag == core + 'object')
    _check(assembly.get('name') == 'Color assembly' and assembly.get('id') == str(len(objects) + 2))
    item, = build
    _check(item.tag == core + 'item' and item.attrib == {'objectid': assembly.get('id')})
    components, = assembly
    _check(components.tag == core + 'components' and len(components) == len(objects))
    count = 0
    for i, obj in enumerate(objects, 2):
        _check(obj.tag == core + 'object' and obj.get('id') == str(i) and obj.get('pid') == '1')
        _check(components[i-2].tag == core + 'component' and components[i-2].attrib == {'objectid': str(i)})
        index = int(obj.attrib['pindex'])
        _check(0 <= index < len(palette) and palette[index].tag == mat + 'color')
        color = palette[index].attrib['color']
        _check(re.fullmatch(r'#[A-F0-9]{6}FF', color))
        mesh, = obj
        points, triangles = mesh
        _check(mesh.tag == core + 'mesh' and points.tag == core + 'vertices' and triangles.tag == core + 'triangles')
        count += len(triangles)
        _check(4 <= len(points) <= 3 * len(triangles) and 4 <= len(triangles) <= count <= MAX_TRIANGLES)
        _check(all(v.tag == core + 'vertex' for v in points) and all(t.tag == core + 'triangle' for t in triangles))
        vs = [tuple(float(v.attrib[k]) for k in 'xyz') for v in points]
        ts = [tuple(int(t.attrib[k]) for k in ('v1', 'v2', 'v3')) for t in triangles]
        _check(all(0 <= x <= 256 for p in vs for x in p))
        _check(all(0 <= j < len(vs) for tri in ts for j in tri))
        yield color[:7], vs, ts


def recover(mode, raw):
    """Return only the ordered slicer inputs for the requested version."""
    _check(isinstance(raw, bytes))
    if mode == 'stl':
        _check(284 <= len(raw) <= plate_codec.LIMIT and raw[:80] == b'FlashHook geometry candidate'.ljust(80, b'\0'))
        count = int.from_bytes(raw[80:84], 'little')
        _check(count <= MAX_TRIANGLES and len(raw) == 84 + count * 50)
        return [raw]
    _check(mode in ('ams', 'no-ams'))
    try:
        if mode == 'ams':
            group = [(p[0], stl([p])) for p in _parts(raw)]
            return [plate_codec.encode(group)]
        # Use the original coordinates for the same per-part translation as
        # preparation. The laid-out catalog has already moved these objects.
        from print_batch import _plate
        return [plate_codec.encode(_plate(p)) for p in _parts(_member(raw, bundle=True))]
    except (LookupError, OverflowError, ET.ParseError,
            zipfile.BadZipFile, RuntimeError, zlib.error, OSError) as exc:
        raise ValueError('Invalid saved print candidate.') from exc
