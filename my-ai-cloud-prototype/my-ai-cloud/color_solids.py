"""Closed, scaled 3MF candidates from the existing GLB, never toolpaths.

Native mode keeps explicit solid materials. Bands are user-selected geometric
cuts along print Z, never a claim to recover surface paint from a texture.
"""
import io
import math
import re
import xml.etree.ElementTree as ET
import zipfile

from assembly import validate_mesh
from common import Problem
from manufacturing import split
from print_exports import CORE, MAX_FILE, MAX_TRIANGLES, bad, pack_3mf, prepare
from print_previews import bounds

MAX_PARTS = 16
PIN = dict(diameter=4, length=8, clearance=.30, endClearance=.30)


def recipe(settings):
    """Validate the complete recipe before starting any mesh work."""
    if settings == {'method': 'native'}:
        return settings.copy()
    if (not isinstance(settings, dict) or settings.get('method') != 'bands'
            or set(settings) - {'method', 'colors', 'cuts', 'joint'}):
        bad('Choose original solid colors or horizontal bands.')
    colors, cuts, joint = (settings.get('colors'), settings.get('cuts'), settings.get('joint', False))
    if (not isinstance(colors, list) or not 2 <= len(colors) <= 4
            or any(not isinstance(c, str) or not re.fullmatch('#[0-9a-fA-F]{6}', c) for c in colors)):
        bad('Choose two to four filament colors in #RRGGBB format.')
    colors = [c.upper() for c in colors]
    if len(set(colors)) != len(colors):
        bad('Choose a different color for each band.')
    if (not isinstance(cuts, list) or len(cuts) != len(colors) - 1
            or any(type(h) not in (float, int) or not 5 <= h <= 95 for h in cuts)
            or any(a >= b for a, b in zip(cuts, cuts[1:]))):
        bad('Choose ascending cuts from 5% to 95% of the model height, one between each pair of colors.')
    if type(joint) is not bool or (joint and len(cuts) != 1):
        bad('The optional alignment pin needs exactly two bands.')
    return dict(method='bands', colors=colors, cuts=cuts.copy(), joint=joint)


def _solid(part, m, np):
    _, vertices, triangles = part
    body = m.Manifold(m.Mesh64(np.asarray(vertices, dtype=np.float64),
                               np.asarray(triangles, dtype=np.uint64)))
    if (body.status() != m.Error.NoError or body.is_empty()
            or not math.isfinite(body.volume()) or body.volume() <= 0
            or body.num_tri() != len(triangles) or len(body.decompose()) != 1):
        bad('Each color part must be one closed, outward-facing solid. Repair a copy first.')
    return body


def _check(parts, m, np):
    """Check *exported precision*, including intersections across materials."""
    if not 1 <= len(parts) <= MAX_PARTS:
        bad('More than 16 separate parts. Move the cuts or prepare a simpler copy.')
    if sum(len(p[2]) for p in parts) > MAX_TRIANGLES:
        bad('Prepared solids exceed 150,000 triangles. Simplify a copy first.')
    bodies = []
    for part in parts:
        body = _solid(part, m, np)
        box = body.bounding_box()
        for prior in bodies:
            other = prior.bounding_box()
            if any(box[i+3] <= other[i] or other[i+3] <= box[i] for i in range(3)):
                continue
            overlap = prior ^ body
            if overlap.status() != m.Error.NoError or not overlap.is_empty():
                bad('Parts overlap or their separation is uncertain. Correct the source solids before printing.')
        bodies.append(body)
    return bodies


def _native_without_kernel(parts):
    """Conservative fallback for solids whose interiors are separated by axis planes."""
    if len(parts) > MAX_PARTS:
        bad('More than 16 separate parts. Prepare a simpler copy.')
    boxes = []
    for part in parts:
        validate_mesh(part)
        _, vertices, faces = part
        # prepare() checked all oriented edge pairs and volume. A single fan
        # at each vertex also rules out two surfaces pinched at that point.
        links = [{} for _ in vertices]
        for a, b, c in faces:
            links[a][b], links[b][c], links[c][a] = c, a, b
        for link in links:
            v = next(iter(link))
            while v in link:
                v = link.pop(v)
            if link:
                bad('A pinched vertex connects multiple surfaces. Repair a copy before printing.')
        lo, hi = bounds(vertices)
        for low, high in boxes:
            if all(hi[k] > low[k] and high[k] > lo[k] for k in range(3)):
                bad('Part bounds overlap. Install manufacturing-requirements.txt on the coordinator to verify separation.')
        boxes.append((lo, hi))


def _bands(source, dims, plan, m, np):
    heights = [0] + [dims[2] * p / 100 for p in plan['cuts']] + [dims[2]]
    if any(b - a < .8 for a, b in zip(heights, heights[1:])):
        bad('Make each horizontal band at least 0.8 mm tall at this scale.')
    original = _check(source, m, np)
    parts = []
    triangle_count = 0
    # A cabin, stack or rail can become a distinct component above a cut.
    # Keep every one in the same coordinate system, or decline the whole cut.
    remaining = original
    for i, color in enumerate(plan['colors']):
        level = heights[i+1]
        above = []
        before = len(parts)
        for solid in remaining:
            if i == len(plan['cuts']):
                lower = solid
            else:
                upper, lower = solid.split_by_plane((0, 0, 1), level)
                if not upper.is_empty():
                    above.append(upper)
            triangle_count += lower.num_tri()
            if triangle_count > MAX_TRIANGLES:
                bad('The cuts exceed 150,000 triangles. Simplify a copy or use fewer bands.')
            for piece in lower.decompose():
                if len(parts) >= MAX_PARTS:
                    bad('Cut creates more than 16 separate pieces. Move it away from small details.')
                mesh = piece.to_mesh64()
                part = (color,
                        [tuple(round(v, 6) for v in point) for point in mesh.vert_properties.tolist()],
                        [tuple(t) for t in mesh.tri_verts.tolist()])
                validate_mesh(part)
                parts.append(part)
        if len(parts) == before:
            bad('A chosen band contains no solid material. Move the cuts.')
        remaining = above
    final = _check(parts, m, np)
    if not math.isclose(sum(b.volume() for b in original), sum(b.volume() for b in final),
                        rel_tol=1e-6, abs_tol=1e-6):
        bad('The band volumes do not match the source. Move the cuts or repair a copy.')
    return parts


def build(raw, printer, size, settings):
    """Return (parts, dimensions, notes) without writing or changing the GLB."""
    plan = recipe(settings)
    try:
        import manifold3d as m
        import numpy as np
    except ImportError:
        if plan['method'] != 'native':
            bad('Install manufacturing-requirements.txt in the coordinator Python environment for horizontal cuts.')
        parts, dims = prepare(raw, 'ams', printer, size, 4)
        _native_without_kernel(parts)
        return parts, dims, ['Original flat material solids with non-overlapping bounding boxes.',
                             'Check orientation, supports, wall thickness and fit in Bambu Studio before printing.']
    try:
        if plan['method'] == 'native':
            parts, dims = prepare(raw, 'ams', printer, size, 4)
            _check(parts, m, np)
            notes = ['Original flat material colors from separate closed solids. Check how the parts meet.']
        else:
            notes = ['Horizontal bands follow print height. Surface textures and painted details are omitted.',
                     'Cuts from the bottom: ' + ', '.join(f'{p:g}%' for p in plan['cuts']) + '.']
            if plan['joint']:
                parts, dims = split(raw, dict(printer=printer, sizeMm=size, colors=2,
                    manufacturing=dict(height=plan['cuts'][0], bottom=plan['colors'][0],
                                       top=plan['colors'][1])), PIN)
                parts = [(c, [tuple(round(v, 6) for v in p) for p in vs], ts) for c, vs, ts in parts]
                _check(parts, m, np)
                notes.append('Part 3 is a 4 × 8 mm alignment pin. Dry-fit the two 4.3 mm diameter, 4.3 mm deep sockets before gluing.')
            else:
                source, dims = prepare(raw, 'single', printer, size, 1)
                parts = _bands(source, dims, plan, m, np)
        notes.append('Check orientation, overhangs, supports, wall thickness and fit in Bambu Studio before printing.')
        return parts, dims, notes
    except Problem:
        raise
    except (m.ManifoldError, ValueError, RuntimeError, OverflowError, TypeError, AttributeError) as exc:
        raise Problem(400, 'The solids could not be verified. Move the cuts or repair a copy of the GLB.') from exc


def _put(z, filename, data):
    # Fixed timestamps keep content hashes independent of when review was opened.
    z.writestr(zipfile.ZipInfo(filename), data, compress_type=zipfile.ZIP_DEFLATED)


def _model(parts, separate=False):
    """Group the AMS build into one 3MF assembly to preserve elevated pieces."""
    model = '3D/3dmodel.model'
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(pack_3mf(parts, separate=separate))) as source, zipfile.ZipFile(out, 'w') as z:
        for name in source.namelist():
            raw = source.read(name)
            if name == model and not separate:
                tag = '{' + CORE + '}'
                root = ET.fromstring(raw)
                build = root.find(tag + 'build')
                identity = str(len(parts) + 2)
                obj = ET.SubElement(root.find(tag + 'resources'), tag + 'object',
                                    id=identity, type='model', name='Color assembly')
                components = ET.SubElement(obj, tag + 'components')
                for item in build:
                    ET.SubElement(components, tag + 'component', objectid=item.attrib['objectid'])
                build.clear()
                ET.SubElement(build, tag + 'item', objectid=identity)
                raw = ET.tostring(root, encoding='utf-8', xml_declaration=True)
            _put(z, name, raw)
    return out.getvalue()


def package(parts, dims, mode, notes):
    """Package only verified geometry. No profile, executable G-code or slot selection."""
    if mode not in ('ams', 'no-ams'):
        bad('Choose AMS or No-AMS.')
    assembled = _model(parts)
    if mode == 'ams':
        result = assembled
    else:
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as z:
            _put(z, 'assembled-reference.3mf', assembled)
            lines = ['No-AMS parts at 100% scale. Use the assembly as a visual reference only.',
                     'Open each numbered file on its own plate. Match each color and confirm filament settings.',
                     'Check the mating surfaces before assembly. Use adhesive where needed.',
                     'Assembled dimensions in mm: ' + ' × '.join(f'{d:.2f}' for d in dims), *notes, '']
            for i, part in enumerate(parts, 1):
                filename = f'part-{i:03d}-{part[0][1:]}.3mf'
                _put(z, filename, _model([part], separate=True))
                lines.append(filename)
            _put(z, 'READ-ME.txt', '\n'.join(lines) + '\n')
        result = out.getvalue()
    if len(result) > MAX_FILE:
        bad('The 3MF package exceeds the download limit. Simplify a copy first.')
    return result
