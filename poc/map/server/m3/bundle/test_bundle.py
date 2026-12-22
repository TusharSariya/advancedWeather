import json
from pathlib import Path
import tempfile
import unittest
from ..packages import PackageStore, PackageError, canonical, digest
from . import export_bundle, restore_bundle

class BundleTests(unittest.TestCase):
    def test_roundtrip_and_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            store = PackageStore(root / 'source')
            identity = dict(provider='fixture', run='2026-01-01T00:00:00Z', leads=[1], field='cloud_total', level='surface', member='deterministic', grid='fixture', revision='1')
            package = store.put(identity, {'synthetic': True, 'rights': {'retention_permitted': True}, 'expires_at': None}, {'frame.json': b'[1,2]'})
            export_bundle(store, package['id'], root / 'bundle')
            target = PackageStore(root / 'target')
            self.assertEqual(package, restore_bundle(root / 'bundle', target))
            self.assertEqual(package, restore_bundle(root / 'bundle', target))
            indexpath = root / 'bundle/bundle.json'
            original = indexpath.read_text()
            blob = root / 'bundle/objects' / package['objects']['frame.json']['sha256']
            blob.write_bytes(b'changed')
            with self.assertRaises(PackageError): restore_bundle(root / 'bundle', target)
            blob.unlink()
            with self.assertRaises(PackageError): restore_bundle(root / 'bundle', target)
            blob.symlink_to(root / 'outside')
            with self.assertRaises(PackageError): restore_bundle(root / 'bundle', target)
            blob.unlink(); blob.write_bytes(b'[1,2]')
            for mutation in ('expired', 'path', 'hash', 'permission'):
                index = json.loads(original)
                r = index['receipt']
                if mutation == 'expired': r['manifest']['expires_at'] = '2000-01-01T00:00:00Z'
                if mutation == 'permission': r['manifest']['rights']['retention_permitted'] = False
                if mutation == 'path': r['objects']['../bad'] = r['objects'].pop('frame.json')
                if mutation != 'hash': r['id'] = digest(canonical({k:v for k,v in r.items() if k != 'id'}).encode())
                else: r['created_at'] = 'changed'
                indexpath.write_text(canonical(index))
                with self.assertRaises(PackageError): restore_bundle(root / 'bundle', target)
