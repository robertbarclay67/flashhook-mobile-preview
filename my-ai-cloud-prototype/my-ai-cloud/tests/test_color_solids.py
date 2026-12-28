"""Synthetic meshes only. No provider, slicer, inventory or printer access."""
import importlib.util
import io
import unittest
import xml.etree.ElementTree as ET
import zipfile
from unittest.mock import patch

from assembly import validate_mesh
from color_solids import build, package, recipe
from common import Problem
from print_exports import CORE, MAT, prepare, stl
from print_previews import bounds, scenes_for_parts
from test_assembly import fixture as blocks
from test_manufacturing import tower
from test_print_exports import fixture as tetrahedra


PLAN = dict(method='bands', cuts=[35, 48, 83],
            colors=['#C32D2D', '#202020', '#F4F0EE', '#DCA326'])
TWO = dict(method='bands', cuts=[40], colors=['#A43311', '#eefca9'])
NATIVE = dict(method='native')
TAG = '{' + CORE + '}'


def read_model(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert set(z.namelist()) == {'[Content_Types].xml', '_rels/.rels', '3D/3dmodel.model'}
        return ET.fromstring(z.read('3D/3dmodel.model'))


class SettingsTests(unittest.TestCase):
    def test_missing_kernel_accepts_proven_separation_only(self):
        with patch.dict('sys.modules', {'manifold3d': None}):
            parts, dims, _ = build(blocks(), 'x1c', 150, NATIVE)
            self.assertEqual(len(parts), 2)
            self.assertEqual(dims, [75, 75, 150])
            with self.assertRaises(Problem):
                build(blocks(-1), 'x1c', 150, NATIVE)
            with self.assertRaises(Problem):
                build(tower(), 'x1c', 150, TWO)

    def test_validate_exact_method_and_palette(self):
        self.assertEqual(recipe(NATIVE), NATIVE)
        self.assertEqual(recipe(TWO)['colors'][1], '#EEFCA9')
        for invalid in (None, [], {}, dict(NATIVE, colors=[]), dict(TWO, joint=1),
                        dict(PLAN, joint=True), dict(TWO, cuts=[False]),
                        dict(TWO, colors=['#FF1122', '#ff1122']),
                        dict(TWO, colors=['#AA3344', '#00FF0/']), dict(TWO, cuts=[float('nan')]),
                        dict(PLAN, cuts=[10, 10, 90]), dict(PLAN, cuts=[10, 75, 50]),
                        dict(TWO, cuts=[1]), dict(TWO, cuts=[99]), dict(TWO, cuts=[]),
                        dict(PLAN, colors=PLAN['colors']+['#000001'], cuts=[10, 30, 55, 75])):
            with self.subTest(invalid=invalid), self.assertRaises(Problem):
                recipe(invalid)


@unittest.skipUnless(importlib.util.find_spec('manifold3d'), 'Install manufacturing-requirements.txt')
class SolidTests(unittest.TestCase):
    def test_four_bands_keep_orientation_dimensions_and_volume(self):
        import manifold3d as m
        import numpy as np

        def volume(p):
            return m.Manifold(m.Mesh64(np.asarray(p[1], dtype=np.float64),
                                       np.asarray(p[2], dtype=np.uint64))).volume()

        raw = tower()
        original, expected = prepare(raw, 'single', 'x1c', 150, 1)
        parts, dims, notes = build(raw, 'x1c', 150, PLAN)
        self.assertEqual([p[0] for p in parts], PLAN['colors'])
        self.assertEqual(expected, dims)
        self.assertEqual(dims, [75, 75, 150])
        self.assertEqual([bounds(p[1])[0][2] for p in parts], [0, 52.5, 72, 124.5])
        self.assertEqual([bounds(p[1])[1][2] for p in parts], [52.5, 72, 124.5, 150])
        self.assertAlmostEqual(sum(volume(p) for p in parts), volume(original[0]), places=4)
        for p in parts:
            validate_mesh(p)
        self.assertEqual(raw, tower())
        self.assertIn('omitted', ' '.join(notes))
        self.assertEqual(scenes_for_parts(parts, dims, 'no-ams', 'x1c')[:4], b'glTF')
        self.assertEqual(len(stl(parts)), 84 + sum(len(p[2])*50 for p in parts))

    def test_native_keeps_touching_shells_rejects_intersections(self):
        parts, dims, _ = build(blocks(), 'x1c', 150, NATIVE)
        self.assertEqual([p[0] for p in parts], ['#FFFFFF', '#AA4400'])
        self.assertEqual(dims, [75, 75, 150])
        with self.assertRaises(Problem) as refused:
            build(blocks(-1), 'x1c', 150, NATIVE)
        self.assertIn('overlap', refused.exception.message)

    def test_texture_requires_explicit_bands_and_preserves_every_component(self):
        raw = tetrahedra(texture=True)
        with self.assertRaises(Problem):
            build(raw, 'x1c', 150, NATIVE)
        parts, dims, _ = build(raw, 'x1c', 150, TWO)
        self.assertEqual([p[0] for p in parts], ['#A43311']*2 + ['#EEFCA9']*2)
        self.assertEqual(dims, [150, 50, 50])
        for p in parts:
            validate_mesh(p)

    def test_joint_stock_pin_dimensions_and_socket_end_clearance(self):
        parts, _, notes = build(tower(), 'x1c', 150, dict(TWO, joint=True))
        self.assertEqual(len(parts), 3)
        self.assertIn('pin', ' '.join(notes))
        lo, hi = bounds(parts[2][1])
        self.assertEqual([b-a for a, b in zip(lo, hi)], [4, 4, 8])
        self.assertTrue(any(v[2] == 55.7 for v in parts[0][1]))
        self.assertTrue(any(v[2] == 64.3 for v in parts[1][1]))
        with self.assertRaises(Problem):
            build(tower(), 'x1c', 20, dict(TWO, cuts=[95], joint=True))

    def test_refuse_bad_mesh_bed_fit_thin_slice_or_excess_geometry(self):
        for raw, size, plan in ((tower(), 150, NATIVE),
                                (tetrahedra(open_mesh=True), 150, TWO),
                                (tower(), 200, PLAN),
                                (tower(), 150, dict(PLAN, cuts=[10, 10.1, 70]))):
            with self.assertRaises(Problem):
                build(raw, 'a1-mini', size, plan)
        for name, limit in [('MAX_PARTS', 3), ('MAX_TRIANGLES', 14)]:
            with patch('color_solids.' + name, limit), self.assertRaises(Problem):
                build(tower(), 'x1c', 150, PLAN)

    def test_one_ams_build_with_color_components_and_bedded_no_ams_files(self):
        parts, dims, notes = build(tower(), 'x1c', 150, PLAN)
        ams = package(parts, dims, 'ams', notes)
        root = read_model(ams)
        self.assertEqual(root.get('unit'), 'millimeter')
        self.assertEqual([e.get('color') for e in root.iter('{'+MAT+'}color')],
                         [c+'FF' for c in PLAN['colors']])
        items = list(root.iter(TAG + 'item'))
        self.assertEqual(len(items), 1)
        objects = {o.get('id'): o for o in root.iter(TAG+'object')}
        assembly = objects[items[0].get('objectid')]
        components = [objects[c.get('objectid')] for c in assembly.iter(TAG+'component')]
        self.assertEqual([c.get('pindex') for c in components], ['0', '1', '2', '3'])
        for part, mesh in zip(parts, components):
            self.assertEqual([tuple(float(v.get(k)) for k in 'xyz') for v in mesh.iter(TAG+'vertex')], part[1])
        bundle = package(parts, dims, 'no-ams', notes)
        self.assertEqual(bundle, package(parts, dims, 'no-ams', notes))
        with zipfile.ZipFile(io.BytesIO(bundle)) as z:
            self.assertEqual(len(z.namelist()), 6)
            self.assertEqual(z.read('assembled-reference.3mf'), ams)
            self.assertIn(b'Surface textures', z.read('READ-ME.txt'))
            for i, part in enumerate(parts, 1):
                separate = read_model(z.read(f'part-{i:03d}-{part[0][1:]}.3mf'))
                self.assertEqual(len(list(separate.iter(TAG+'mesh'))), 1)
                positions = [tuple(float(v.get(k)) for k in 'xyz') for v in separate.iter(TAG+'vertex')]
                self.assertEqual(bounds(positions)[0], [0, 0, 0])
                lo, hi = bounds(part[1])
                self.assertEqual(bounds(positions)[1], [b-a for a, b in zip(lo, hi)])

    def test_archive_size_and_mode_are_bounded(self):
        parts, dims, notes = build(tower(), 'x1c', 150, TWO)
        with self.assertRaises(Problem):
            package(parts, dims, 'gcode', notes)
        with patch('color_solids.MAX_FILE', 100):
            for mode in ('ams', 'no-ams'):
                with self.assertRaises(Problem):
                    package(parts, dims, mode, notes)
