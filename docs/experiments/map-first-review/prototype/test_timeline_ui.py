"""The UTC HTTP boundary uses only local catalogue and frame adapters."""
import importlib.util
import json
from pathlib import Path
import sys
import threading
import types
import unittest
import urllib.request
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('timeline_server', Path(__file__).with_name('server.py'))
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

class TimelineHTTP(unittest.TestCase):
    def test_frames_catalogue_and_fail_closed(self):
        calls = []
        def frame(model, field, valid):
            calls.append((model, field, valid))
            return {'why': 'Missing extended frame'}
        native = {'cells': [], 'valid': '2026-12-23T01:00:00Z', 'receipt': '2026-12-23T02:00:00Z'}
        fixture = types.SimpleNamespace(catalogue=lambda: {'anchor': '2026-12-22T22:00:00Z', 'records': []}, grid_at=frame)
        with patch.object(server, 'legacy_catalogue', return_value=[]), patch.dict(sys.modules, {'range_cache': fixture}), patch.object(server, 'grid_at', return_value=native) as fallback:
            http = server.PrototypeServer(('127.0.0.1', 0), server.Handler)
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            def read(path):
                with urllib.request.urlopen(f'http://127.0.0.1:{http.server_port}'+path) as r:
                    return json.load(r)
            try:
                self.assertEqual(read('/timeline'), fixture.catalogue())
                self.assertEqual(read('/frame?model=wn&field=low&valid=2026-12-23T01:00:00Z'), native)
                self.assertEqual(calls, [('wn', 'low', native['valid'])])
                fallback.assert_called_once_with('wn', 'low', native['valid'])
                self.assertIn('why', read('/frame?model=other&field=cloud&valid=garbage'))
                self.assertIn('why', read('/frame?model=wn'))
                self.assertEqual(len(calls), 1)
            finally:
                http.shutdown()
                http.server_close()
                thread.join()
