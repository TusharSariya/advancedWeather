"""Recompute exact December geometry and pin retained package metadata, no fetch."""
import json
from pathlib import Path
from poc.map.server.m3.trajectory import position
from poc.map.server.extensions.m3_packages import Reader, package
root = Path(__file__).resolve().parents[4]
p = package(Reader(), '73e0e457f4aa9f497cd4e3f749de454b17b6fc0346543a8c397181ff552c93a5')
times = [f['validUtc'] for f in p['manifest']['frames']]
result = dict(packageId=p['id'], frames={f['validUtc']: f['sha256'] for f in p['manifest']['frames']}, geometry={s:{t:position(s,t) for t in times} for s in ['stjohns','whitbourne']})
(root/'poc/map/web/src/extensions/m3-options/evidence.json').write_text(json.dumps(result,indent=2)+'\n')
