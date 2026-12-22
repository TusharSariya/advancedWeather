"""Reproduce a bundled offline projection of retained public anchor evidence."""
import importlib.util
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[5]
def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT/path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result

def export():
    horizon = module('horizon', 'poc/map/server/m3/horizon/__init__.py')
    coarse = module('coarse', 'docs/experiments/21-horizon-mask/coarse.py')
    profiles = json.loads((ROOT/'docs/experiments/21-horizon-mask/coarse-profiles.json').read_text())
    records = []
    for site, coordinates in horizon.SITES.items():
        record = horizon.site_evidence(site, *coordinates)
        record['bearings'] = [[a,h] for a,h in sorted(coarse.normalized(profiles[site], site).items())]
        records.append(record)
    return records
if __name__ == '__main__':
    (ROOT/'poc/map/web/src/extensions/m4-terrain/evidence.json').write_text(json.dumps(export(), indent=2)+'\n')
