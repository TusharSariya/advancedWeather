import unittest
from unittest.mock import patch
from poc.map.server.avalon.hr_full import grid_at,key,RUN
class FullRun(unittest.TestCase):
    def test_run_identity(self):
        k=key('wind',48)
        self.assertEqual(k.initialization,'2026-12-22T18:00:00+00:00')
        self.assertEqual(k.valid,'2026-12-24T18:00:00+00:00')
    def test_outside_run_and_unsupported(self):
        self.assertIsNone(grid_at('precipitation','2026-12-23T01:00:00Z'))
        self.assertIsNone(grid_at('wind','2026-12-24T19:00:00Z'))
        self.assertIn('why',grid_at('wind','2026-12-23T01:00:00'))
    def test_missing_projection(self):
        with patch('poc.map.server.avalon.hr_full.Reader') as r:
            r.return_value.get.return_value=None
            self.assertIn('why',grid_at('wind','2026-12-23T01:00:00Z'))
    def test_changed_parent_masks_projection(self):
        import json
        payload=dict(field='temperature',initialization=RUN.isoformat(),valid='2026-12-22T19:00:00+00:00',parentKeys=[key('temperature',1).__dict__],parentDigests=['expected'])
        with patch('poc.map.server.avalon.hr_full.Reader') as r:
            r.return_value.get.side_effect=[dict(payload=json.dumps(payload).encode()),dict(digest='changed')]
            self.assertEqual(grid_at('temperature','2026-12-22T19:00:00Z')['why'],'HRDPS source expired or changed')

    def test_corrupt_reader_is_authoritative(self):
        with patch('poc.map.server.avalon.hr_full.Reader') as r:
            r.return_value.get.side_effect=RuntimeError('corrupt')
            self.assertTrue(grid_at('wind','2026-12-23T01:00:00Z')['authoritative'])
