"""Offline integration tests with generated synthetic bytes and a stub web build."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from poc.map.scene.generate import generate
from poc.map.server.app import create_app


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory()
        generate(cls.fixture.name)

    @classmethod
    def tearDownClass(cls):
        cls.fixture.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        for source in Path(self.fixture.name).iterdir():
            (self.directory / source.name).write_bytes(source.read_bytes())
        self.client = TestClient(create_app(self.directory, api_only=True))

    def test_all_manifest_urls(self):
        with patch('socket.create_connection', side_effect=AssertionError('network')):
            response = self.client.get('/api/v1/scenes/newfoundland-evening')
            self.assertEqual(response.content, (self.directory / 'manifest.json').read_bytes())
            manifest = response.json()
            for frame in manifest['frames']:
                response = self.client.get(frame['url'])
                self.assertEqual(response.status_code, 200)
                self.assertEqual(len(response.content), 131072)
                self.assertEqual(response.headers['content-type'], 'application/octet-stream')
                self.assertEqual(response.headers['x-scene-id'], manifest['scene_id'])
                self.assertEqual(response.headers['x-frame-index'], str(frame['index']))
                self.assertEqual(response.headers['x-valid-utc'], frame['valid_utc'])
                self.assertEqual(response.headers['etag'], f'"{frame["sha256"]}"')
                self.assertEqual(hashlib.sha256(response.content).hexdigest(), frame['sha256'])
                if frame['index'] == 6:
                    body = response.content
                    self.assertEqual([body[198*256+234], body[65536+198*256+234]], [80, 1])
                    self.assertEqual([body[204*256+209], body[65536+204*256+209]], [20, 0])
                    self.assertEqual([body[1], body[2]], [0, 255])

    def test_errors_and_static(self):
        (self.directory / 'index.html').write_text('<h1>Stub</h1>')
        client = TestClient(create_app(self.directory, web_dir=self.directory))
        self.assertEqual(client.get('/').text, '<h1>Stub</h1>')
        self.assertEqual(self.client.get('/').status_code, 404)
        for path in ['/missing', '/api/missing', '/api/v1/scenes/unknown',
                     '/api/v1/scenes/newfoundland-evening-v1/frames/-1',
                     '/api/v1/scenes/newfoundland-evening-v1/frames/19',
                     '/api/v1/scenes/newfoundland-evening-v1/frames/%2e%2e%2fmanifest.json',
                     '/%2e%2e%2foutside']:
            response = client.get(path)
            self.assertEqual(response.status_code, 404, path)
            self.assertEqual(response.json(), {'error': {'code': 'NOT_FOUND'}})

    def test_missing_and_corrupt(self):
        path = self.directory / '6.bin'
        original = path.read_bytes()
        path.unlink()
        url = '/api/v1/scenes/newfoundland-evening-v1/frames/6'
        self.assertEqual(self.client.get(url).json()['error']['code'], 'FRAME_UNAVAILABLE')
        for body in [original[:-1], bytes([101])+original[1:], original[:65536]+bytes([2])+original[65537:], bytes([99])+original[1:]]:
            path.write_bytes(body)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()['error']['code'], 'INVALID_FRAME')

    def test_invalid_manifest(self):
        path = self.directory / 'manifest.json'
        original = json.loads(path.read_text())
        original['frames'][0]['url'] = '../../private'
        for raw in ['{', json.dumps(original)]:
            path.write_text(raw)
            response = self.client.get('/api/v1/scenes/newfoundland-evening')
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {'error': {'code': 'INVALID_MANIFEST'}})


if __name__ == '__main__':
    unittest.main()
