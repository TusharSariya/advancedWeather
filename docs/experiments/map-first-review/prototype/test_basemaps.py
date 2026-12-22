"""Read-only asset route integrity and failure checks using synthetic bytes."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
import urllib.request
import urllib.error
spec = importlib.util.spec_from_file_location('prototype', Path(__file__).with_name('server.py'))
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

class Assets(unittest.TestCase):
    def test_integrity_expiry_missing(self):
        with tempfile.TemporaryDirectory() as d:
            server.BASEMAP_DIR = Path(d)
            payload = b'{"features":[]}'
            (Path(d)/'map.json').write_bytes(payload)
            manifest = {'expires': time.time()+60, 'files': {'map.json': hashlib.sha256(payload).hexdigest()}}
            def save():
                (Path(d)/'manifest.json').write_text(json.dumps(manifest))
            save()
            http = server.PrototypeServer(('127.0.0.1', 0), server.Handler)
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            base = f'http://127.0.0.1:{http.server_port}'
            try:
                with urllib.request.urlopen(base+'/map.json') as response:
                    self.assertEqual(response.read(), payload)
                for route in ('satellite.png','../manifest.json'):
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        urllib.request.urlopen(base+'/'+route)
                    error.exception.close()
                (Path(d)/'map.json').write_bytes(b'changed')
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(base+'/map.json')
                error.exception.close()
                (Path(d)/'map.json').write_bytes(payload)
                manifest['expires'] = 0
                save()
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(base+'/map.json')
                error.exception.close()
            finally:
                http.shutdown()
                http.server_close()
                thread.join()

if __name__ == '__main__':
    unittest.main()
