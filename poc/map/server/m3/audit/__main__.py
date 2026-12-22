"""Run against a private copy of the retained #391 input, never write the source."""
import copy
import json
from pathlib import Path
import platform
import shutil
import tempfile
from datetime import timedelta
from zoneinfo import ZoneInfo
from ..packages import PackageStore, canonical
from ..bundle import export_bundle, restore_bundle
from ..cutoff import CutoffStore
from ..schema import utc
from . import snapshot, differences, network_guard


def run():
    with network_guard() as attempts, tempfile.TemporaryDirectory(prefix='m3-audit-') as temp:
        root = Path(temp).resolve()
        shutil.copytree(Path.home() / '.advancedWeather/m3', root / 'source')
        source = PackageStore(root / 'source')
        candidates = [p for p in source.catalogue() if p['manifest'].get('synthetic') is False]
        if len(candidates) != 1:
            raise ValueError('Expected one retained real capture')
        p = source.get(candidates[0]['id'])
        cutoff = p['manifest']['fullReceiptUtc']
        selector = {k:v for k,v in p['identity'].items() if k != 'revision'}
        export_bundle(source, p['id'], root / 'bundle')
        runs = []
        stores = []
        for name in ('a', 'b'):
            store = PackageStore(root / name)
            restored = restore_bundle(root / 'bundle', store)
            selected = CutoffStore(store).freeze(cutoff, 'audit', selector)['selected']
            assert selected['packageId'] == p['id']
            runs.append(snapshot(restored)); stores.append(store)
        assert differences(*runs) == []
        late = copy.deepcopy(p['manifest'])
        late['synthetic'] = True
        late['fullReceiptUtc'] = (utc(cutoff) + timedelta(hours=1)).isoformat().replace('+00:00', 'Z')
        for revision in ('synthetic-late-observation', 'synthetic-late-correction'):
            stores[1].put({**p['identity'], 'revision': revision}, late, p['files'])
        fresh = CutoffStore(stores[1]).freeze(cutoff, 'audit-after-append', selector)
        assert fresh['selected']['packageId'] == p['id']
        assert len(fresh['excluded']) == 2
        assert all(x['reason'] == 'received after cutoff' for x in fresh['excluded']), fresh['excluded']
        failures = {}
        for change in ('unit', 'cell', 'receipt'):
            manifest = copy.deepcopy(p['manifest']); files = dict(p['files'])
            if change == 'unit': manifest['units'] = 'fraction'
            if change == 'cell':
                name = manifest['frames'][0]['file']; cells = json.loads(files[name])
                protected = set(manifest['frames'][0]['sites'].values())
                cells.pop(next(i for i,c in enumerate(cells) if c['index'] not in protected))
                files[name] = canonical(cells).encode()
            if change == 'receipt': manifest['fullReceiptUtc'] = late['fullReceiptUtc']
            store = PackageStore(root / change)
            altered = store.put(p['identity'], manifest, files)
            if change == 'receipt':
                decision = CutoffStore(store).freeze(cutoff, 'audit', selector)
                assert decision['selected'] is None
                failures[change] = decision['excluded'][0]['reason']
                assert failures[change] == 'received after cutoff'
            else:
                failures[change] = differences(runs[0], snapshot(altered))
                assert ('units' if change == 'unit' else 'indices') + ' integrity failure' in failures[change]
        assert not attempts
        return dict(python=platform.python_version(), cleanRunDifferences=[], failures=failures,
                    laterCandidatesExcluded=2, townValues=sum(len(f['towns']) for f in runs[0]['frames']),
                    retainedObjectBytes=sum(x['size'] for x in p['objects'].values()),
                    cutoffLocal=utc(cutoff).astimezone(ZoneInfo('America/St_Johns')).isoformat(),
                    networkAttempts=len(attempts), transferredBytes=0, cost=0)

if __name__ == '__main__':
    print(json.dumps(run(), sort_keys=True))
