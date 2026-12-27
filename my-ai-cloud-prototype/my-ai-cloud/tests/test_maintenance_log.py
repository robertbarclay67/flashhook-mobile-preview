import unittest
import tempfile
from pathlib import Path
import maintenance_log as log

class Journal(unittest.TestCase):
    def test_bounded_redacted_events(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            for i in range(65):log.record(home,'test','a'*40)
            log.record(home,'ready','private path')
            log.record(home,'unknown secret')
            rows=log.recent(home)
            self.assertEqual(len(rows),60)
            self.assertEqual(rows[-1]['revision'],'')
            self.assertEqual(rows[0]['revision'],'a'*12)
            self.assertNotIn('private',str(rows))

    def test_corruption_does_not_block_service(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            (home/'maintenance-events.json').write_text('{')
            log.record(home,'failed')
            self.assertIsNone(log.recent(home))
