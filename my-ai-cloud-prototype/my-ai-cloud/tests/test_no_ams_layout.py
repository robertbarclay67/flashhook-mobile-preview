"""Check the actual downloadable 3MF using synthetic, offset solids."""
from copy import deepcopy
import io
from itertools import combinations
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile

from common import Problem
from no_ams_layout import GAP_MM, layout
from print_exports import CORE, MAT, MAX_FILE
from print_previews import bounds


def solid(color, origin, size):
    x, y, z = origin
    a, b, c = size
    return (color, [(x, y, z), (x + a, y, z), (x, y + b, z), (x, y, z + c)],
            [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)])


def unpack(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert sorted(archive.namelist()) == ['3D/3dmodel.model', '[Content_Types].xml', '_rels/.rels']
        assert all(x.date_time == (1980, 1, 1, 0, 0, 0) for x in archive.infolist())
        root = ET.fromstring(archive.read('3D/3dmodel.model'))
    assert root.get('unit') == 'millimeter'
    colors = [e.get('color') for e in root.iter(f'{{{MAT}}}color')]
    objects = {o.get('id'):o for o in root.iter(f'{{{CORE}}}object')}
    result = []
    for item in root.iter(f'{{{CORE}}}item'):
        assert not item.get('transform')
        obj = objects[item.get('objectid')]
        assert obj.get('pid') == '1'
        color = colors[int(obj.get('pindex'))]
        vertices = [tuple(float(v.get(k)) for k in 'xyz') for v in obj.iter(f'{{{CORE}}}vertex')]
        faces = [tuple(int(t.get(k)) for k in ('v1','v2','v3')) for t in obj.iter(f'{{{CORE}}}triangle')]
        result.append((obj.get('name'), color, vertices, faces))
    return result


class LayoutTests(unittest.TestCase):
    def test_editable_grounded_nonoverlapping_parts_preserve_color_order_scale_and_faces(self):
        parts = [solid('#FF0000', (-32, 8, -1), (35.4, 26.1, 17)),
                 solid('#101010', (10, 10, 23), (86.253347, 20, 3.05)),
                 solid('#FFFFFF', (0, 0, 100), (14.5, 42, 7)),
                 solid('#101010', (9, -11, 8), (5, 12, 3.333333))]
        original = deepcopy(parts)
        raw = layout(parts)
        self.assertEqual(parts, original)
        self.assertEqual(raw, layout(parts))
        self.assertLessEqual(len(raw), MAX_FILE)
        objects = unpack(raw)
        self.assertEqual(len(objects), len(parts))
        boxes = []
        for i, ((name, rgba, vs, fs), (color, vertices, faces)) in enumerate(zip(objects, parts), 1):
            self.assertEqual(name, f'Part {i:03d} {color}')
            self.assertEqual(rgba, color + 'FF')
            self.assertEqual(fs, faces)
            self.assertEqual(len(vs), len(vertices))
            before, _ = bounds(vertices)
            low, high = bounds(vs)
            self.assertEqual(low[2], 0)
            self.assertGreaterEqual(min(low), 0)
            for v, w in zip(vs, vertices):
                for k in range(3):
                    self.assertAlmostEqual(v[k] - low[k], w[k] - before[k], places=6)
            boxes.append((low, high))
        for (a, b), (c, d) in combinations(boxes, 2):
            self.assertTrue(any(max(c[k]-b[k], a[k]-d[k]) >= GAP_MM-1e-6 for k in (0, 1)))

    def test_catalog_exceeds_one_plate_without_shrinking_individual_parts(self):
        parts = [solid('#123ABC', (0, 0, i * 3), (210, 190, 3)) for i in range(4)]
        boxes = [bounds(row[2]) for row in unpack(layout(parts))]
        self.assertTrue(any(max(high) > 256 for _, high in boxes))
        for low, high in boxes:
            self.assertEqual([a-b for a,b in zip(high,low)], [210,190,3])

    def test_no_empty_or_oversize_download(self):
        with self.assertRaises(Problem):
            layout([])
        with patch('no_ams_layout.MAX_FILE', 10), self.assertRaises(Problem):
            layout([solid('#112233', (1, 2, 3), (4, 5, 6))])
