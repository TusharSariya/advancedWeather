import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from m3.packages import PackageStore, PackageError, canonical
from m3.members import read_paths

FIXTURE = Path(__file__).resolve().parents[5] / 'docs/experiments/m3/members/fixture.json'


class MembersTest(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads(FIXTURE.read_text())
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = PackageStore(self.temp.name)

    def publish(self, fixture=None):
        return [self.store.put(p['identity'], p['manifest'],
                {'rows.json': canonical(p['rows']).encode()})['id']
                for p in (fixture or self.fixture)['packages']]

    def read(self, ids):
        f = self.fixture
        return read_paths(PackageStore(self.temp.name), ids, f['expected'], f['sites'], f['leads'], f['decision'])

    def test_reopen_shuffled_identity_and_ranking(self):
        with patch('socket.socket', side_effect=AssertionError('offline only')):
            result = self.read(list(reversed(self.publish())))
        self.assertEqual([result[k] for k in ('expected', 'present', 'complete')], [2, 2, 2])
        for key, path in result['paths'].items():
            by_site = {site: [r['score'] for r in path['rows'] if r['site'] == site] for site in self.fixture['sites']}
            self.assertEqual(by_site['st_johns'], [9, 8, 7] if key[2] == 'a' else [1, 2, 3])
            self.assertEqual(by_site['whitbourne'], [1, 2, 3] if key[2] == 'a' else [9, 8, 7])
            self.assertEqual([r['lead'] for r in path['rows']], [1, 2, 3, 1, 2, 3])
            self.assertTrue(path['rows'][0]['local_valid_at'].endswith('-03:30'))

    def test_missing_cell_and_absent_member(self):
        self.fixture['packages'][0]['rows'].pop(0)
        ids = self.publish()
        result = self.read(ids)
        self.assertEqual((result['present'], result['complete']), (2, 1))
        self.assertEqual(sum(len(p['missing']) for p in result['paths'].values()), 1)
        result = self.read(ids[:1])
        self.assertEqual((result['expected'], result['present'], result['complete']), (2, 1, 0))

    def test_duplicate_cell_and_path(self):
        f = copy.deepcopy(self.fixture)
        f['packages'][0]['rows'].append(f['packages'][0]['rows'][0])
        with self.assertRaisesRegex(PackageError, 'Duplicate'):
            self.read(self.publish(f))
        ids = [p['id'] for p in self.store.catalogue()]
        # Path duplication is tested with a fresh valid store.
        self.store.delete(ids[0])
        self.store.delete(ids[1])
        ids = self.publish()
        with self.assertRaisesRegex(PackageError, 'duplicate member'):
            self.read(ids + ids[:1])

    def test_package_corruption_and_late_receipt(self):
        ids = self.publish()
        package = self.store.get(ids[0])
        blob = self.store.blobs / package['objects']['rows.json']['sha256']
        blob.chmod(0o644)
        blob.write_bytes(b'corrupt')
        with self.assertRaises(PackageError):
            self.read(ids)
        self.fixture['decision'] = '2030-01-01T00:00:00Z'
        with self.assertRaisesRegex(PackageError, 'unavailable'):
            self.read(ids[1:])
