import copy
import tempfile
import unittest
from unittest.mock import patch
from ..packages import PackageStore, PackageError
from . import CutoffStore, CutoffError

IDENTITY = dict(provider='synthetic', run='2027-01-09T23:00:00Z', leads=[2], field='cloud_total', level='surface', member='deterministic', grid='fixture')
MANIFEST = dict(schemaVersion=1, source='synthetic', synthetic=True, rights={'retention_permitted': True}, expires_at=None,
                issueUtc='2027-01-09T23:00:00Z', releaseUtc=None, fullReceiptUtc='2027-01-09T23:55:00Z',
                frames=[dict(validUtc='2027-01-10T01:00:00Z', file='002.json', sha256='a'*64)])

class CutoffTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.packages = PackageStore(temp.name)
        self.store = CutoffStore(self.packages)

    def put(self, revision='1', **changes):
        return self.packages.put(dict(IDENTITY, revision=revision), dict(copy.deepcopy(MANIFEST), **changes), {'002.json': b'[]'})

    def freeze(self, minute='00', revision='1'):
        return self.store.freeze('2027-01-10T00:'+minute+':00Z', revision, IDENTITY)

    def test_late_correction_restart_and_no_duplicate_payload(self):
        with patch('socket.socket', side_effect=AssertionError('network forbidden')):
            first = self.put()
            original = self.freeze()
            correction = self.put('2', fullReceiptUtc='2027-01-10T00:10:00Z')
            self.assertEqual(self.freeze('15')['selected']['packageId'], correction['id'])
            self.store = CutoffStore(PackageStore(self.packages.root))
            self.assertEqual(self.freeze(), original)
            self.assertEqual(self.store.reopen('2027-01-10T00:00:00Z', '1')['selected']['packageId'], first['id'])
            self.assertEqual(len(list(self.packages.blobs.iterdir())), 1)
            fresh = self.freeze(revision='2')
            self.assertEqual(fresh['selected']['packageId'], first['id'])
            self.assertEqual(fresh['excluded'][0]['reason'], 'received after cutoff')

    def test_unknown_publication_with_observed_receipt(self):
        p = self.put(issueUtc=None, releaseUtc=None)
        self.assertEqual(self.freeze()['selected']['packageId'], p['id'])
        self.assertIsNone(self.packages.get(p['id'])['manifest']['issueUtc'])
        self.packages.delete(p['id'])
        self.put('2', issueUtc=None, releaseUtc=None, fullReceiptUtc='2027-01-09T22:59:00Z')
        result = self.freeze(revision='2')
        self.assertIsNone(result['selected'])
        self.assertEqual(result['excluded'][0]['reason'], 'invalid timing order')

    def test_unknown_partial_mixed_and_tie(self):
        for changes, reason in [({'fullReceiptUtc': None}, 'unknown complete receipt'),
                                ({'frames': []}, 'incomplete run'),
                                ({'frames': [dict(MANIFEST['frames'][0], revision='other')]}, 'mixed-version rows')]:
            p = self.put(**changes)
            result = self.freeze(revision=reason)
            self.assertIsNone(result['selected'])
            self.assertEqual(result['excluded'][0]['reason'], reason)
            self.packages.delete(p['id'])
        self.put('1')
        self.put('2')
        result = self.freeze()
        self.assertIsNone(result['selected'])
        self.assertEqual({x['reason'] for x in result['excluded']}, {'unresolvable timing tie'})

    def test_integrity_missing_and_expiry(self):
        p = self.put()
        self.freeze()
        blob = self.packages.blobs / p['objects']['002.json']['sha256']
        blob.chmod(0o644)
        blob.write_bytes(b'corrupt')
        with self.assertRaises(PackageError):
            self.store.reopen('2027-01-10T00:00:00Z', '1')
        blob.write_bytes(b'[]')
        with patch.object(PackageStore, '_policy', side_effect=PackageError('expired retention')):
            with self.assertRaises(PackageError):
                self.freeze()
        self.packages.delete(p['id'])
        with self.assertRaises(PackageError):
            self.freeze()

    def test_decision_integrity_and_selector_conflict(self):
        import sqlite3
        self.put()
        self.freeze()
        with self.assertRaises(CutoffError):
            self.store.freeze('2027-01-10T00:00:00Z', '1', dict(IDENTITY, field='other'))
        with sqlite3.connect(self.store.path) as db:
            db.execute("UPDATE decisions SET body='{}'")
        with self.assertRaises(CutoffError):
            self.freeze()

if __name__ == '__main__':
    unittest.main()
