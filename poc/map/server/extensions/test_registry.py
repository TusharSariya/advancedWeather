"""Synthetic router discovery and optional failure conformance."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from poc.map.server.extensions import register_extensions

class RegistryTests(unittest.TestCase):
    def test_discovery_isolation_and_read_only(self):
        router = APIRouter()
        @router.get('/sample')
        def sample():
            return {'simulated': True}
        write_router = APIRouter()
        @write_router.post('/write')
        def write():
            return {}
        paths = []
        for name in ['good', 'broken', 'write']:
            path = SimpleNamespace(name=name, is_dir=lambda: True)
            paths.append(path)
        class FakePath:
            def __init__(self, name): self.name = name
            def is_dir(self): return True
            def __truediv__(self, other): return self
            def is_file(self): return True
            def __lt__(self, other): return self.name < other.name
        modules = {'good': SimpleNamespace(VERSION=1, router=router),
                   'write': SimpleNamespace(VERSION=1, router=write_router)}
        def load(name):
            if name.endswith('.broken'): raise ImportError('synthetic failure')
            return modules[name.rsplit('.', 1)[1]]
        app = FastAPI()
        with patch('pathlib.Path.iterdir', return_value=[FakePath(p.name) for p in paths]), patch('importlib.import_module', side_effect=load):
            register_extensions(app)
        client = TestClient(app)
        self.assertEqual(client.get('/api/extensions/v1').json()['features'], [{'id': 'good', 'version': 1}])
        self.assertEqual(client.get('/api/extensions/v1/good/sample').json(), {'simulated': True})
        self.assertEqual(client.post('/api/extensions/v1/write/write').status_code, 404)
