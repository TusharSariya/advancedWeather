import hashlib,json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from poc.map.server.app import create_app
class Assets(unittest.TestCase):
 def test_integrity_expiry_missing(self):
  with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',{'WEATHER_BASEMAP_DIR':folder}):
   p=Path(folder);data=b'{"features":[]}'
   (p/'map.json').write_bytes(data)
   manifest={'expires':time.time()+60,'files':{'map.json':hashlib.sha256(data).hexdigest()}}
   (p/'manifest.json').write_text(json.dumps(manifest))
   c=TestClient(create_app());self.assertEqual(c.get('/map.json').content,data)
   self.assertEqual(c.get('/satellite.png').status_code,404)
   (p/'map.json').write_bytes(b'changed');self.assertEqual(c.get('/map.json').status_code,404)
   (p/'map.json').write_bytes(data);manifest['expires']=0
   (p/'manifest.json').write_text(json.dumps(manifest));self.assertEqual(c.get('/map.json').status_code,404)
