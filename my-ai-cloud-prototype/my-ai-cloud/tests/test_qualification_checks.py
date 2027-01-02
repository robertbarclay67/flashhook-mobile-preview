"""Qualification fixtures and optional real installed tools, never owner assets."""
import os
import unittest
from unittest.mock import patch
import qualification_checks as q

class QualificationChecks(unittest.TestCase):
    def test_unknown_tool_refused_before_launch(self):
        with patch.object(q,'executable') as resolve:
            for name in ('script','curl','python','../../../program',''):
                with self.assertRaises(ValueError):q.run(name)
            resolve.assert_not_called()

    def test_undetected_is_not_passed(self):
        with patch.object(q,'executable',return_value=None),patch.object(q,'_run') as run:
            self.assertEqual(q.run('ffmpeg')['state'],'unavailable')
            run.assert_not_called()

    def test_an_invalid_mesh_cannot_pass(self):
        for raw in (b'', b'not an STL', b'solid x\nvertex 0 0 0\nendsolid x'):
            with self.assertRaises(q.Refused):q.validate_cube(raw)

    @unittest.skipUnless(os.environ.get("MYAICLOUD_LIVE_QUALIFICATION")=="1","Live tools require explicit local opt-in")
    def test_actual_openscad_if_installed(self):
        if not q.executable('openscad'):self.skipTest('OpenSCAD not installed at fixed path')
        result=q.run('openscad')
        self.assertEqual(result['state'],'passed',result)
        self.assertEqual(result['metrics'],dict(dimensionsMm=[20.,20.,20.],triangles=12,
                                               volumeMm3=8000.,watertight=True))

    @unittest.skipUnless(os.environ.get("MYAICLOUD_LIVE_QUALIFICATION")=="1","Live tools require explicit local opt-in")
    def test_actual_ffmpeg_if_installed(self):
        if not q.executable('ffmpeg'):self.skipTest('FFmpeg not installed at fixed path')
        result=q.run('ffmpeg')
        self.assertEqual(result['state'],'passed',result)
        self.assertIs(result['metrics']['decodedExact'],True)
        self.assertEqual(result['metrics']['frames'],8)
