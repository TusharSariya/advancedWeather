"""Verify the loopback inspector serves only qualified indexed tiles."""
import hashlib
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from poc.map.server.app import create_app


class PointInspectorRoutes(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        env = patch.dict(os.environ, {'AVALON_POINT_EVIDENCE_DIR': directory.name})
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(create_app())
        self.base = '/avalon/point-evidence'
        self.payload = b'{"example":"synthetic"}'
        self.tile = self.path / 'sample.json'
        self.tile.write_bytes(self.payload)
        self.entry = dict(id='sample', product='hrdem', edition='retained', snapshot='avalon-point-replay',
                          expires=time.time() + 3600, sha256=hashlib.sha256(self.payload).hexdigest(),
                          footprint=[[-52, 46], [-51, 46], [-51, 47], [-52, 47]])
        self.manifest()

    def manifest(self):
        (self.path / 'manifest.json').write_text(json.dumps(dict(version=1, tiles=[self.entry])))

    def test_manifest_and_tile(self):
        reply = self.client.get(self.base + '/manifest')
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.headers['cache-control'], 'no-store')
        self.assertEqual(reply.json()['tiles'], [{key: value for key, value in self.entry.items()
                                                  if key != 'expires'}])
        reply = self.client.get(self.base + '/tile/sample')
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.content, self.payload)

    def test_rejects_query_unknown_key_tampering_cross_site_and_missing_pack(self):
        self.assertEqual(self.client.get(self.base + '/manifest?position=example').status_code, 404)
        self.assertEqual(self.client.get(self.base + '/tile/sample?time=example').status_code, 404)
        self.assertEqual(self.client.get(self.base + '/tile/unindexed').status_code, 404)
        self.assertEqual(self.client.get(self.base + '/tile/sample', headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)
        self.tile.write_bytes(b'{}')
        self.assertEqual(self.client.get(self.base + '/tile/sample').status_code, 404)
        self.tile.unlink()
        self.assertEqual(self.client.get(self.base + '/tile/sample').status_code, 404)
        with patch.dict(os.environ, {'AVALON_POINT_EVIDENCE_DIR': ''}):
            self.assertEqual(self.client.get(self.base + '/manifest').status_code, 404)

    def test_expires_manifest_entries_and_tile_access(self):
        self.entry['expires'] = time.time() - 1
        self.manifest()
        self.assertEqual(self.client.get(self.base + '/manifest').json()['tiles'], [])
        self.assertEqual(self.client.get(self.base + '/tile/sample').status_code, 404)
