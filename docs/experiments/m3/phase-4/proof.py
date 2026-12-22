"""#358 combined local-only proof; no provider access."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location('fallback', ROOT / 'docs/experiments/m3/ensemble/proof.py')
fallback = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fallback)


def read(fixture):
    with tempfile.TemporaryDirectory() as directory:
        store = fallback.PackageStore(directory)
        ids = [store.put(p['identity'], p['manifest'], {'rows.json': fallback.canonical(p['rows']).encode()})['id'] for p in fixture['packages']]
        return fallback.read_paths(store, ids[::-1], fixture['expected'], fixture['sites'], fixture['leads'], fixture['decision'])


def main():
    transport = fallback.CountingTransport()
    with patch('socket.socket', side_effect=transport.request), patch('socket.create_connection', side_effect=transport.request):
        cases = [fallback.demonstrate(case, hold, transport)
                 for case in ('summary-only', 'complete', 'partial', 'unavailable')
                 for hold in ('unknown price', 'Requester Pays', 'missing permissions', 'incomplete paths')]
        fixture = json.loads((ROOT / 'docs/experiments/m3/members/fixture.json').read_text())
        original = read(fixture)
        shuffled = copy.deepcopy(fixture)
        for package in shuffled['packages']:
            rows = package['rows']
            town = [r for r in rows if r['site'] == 'whitbourne'][::-1]
            package['rows'] = [r for r in rows if r['site'] != 'whitbourne'] + town
        reordered = read(shuffled)
        assert {k: p['rows'] for k, p in reordered['paths'].items()} == {k: p['rows'] for k, p in original['paths'].items()}
        assert reordered['complete'] == original['complete'] == 2
        rankings = {}
        for key, path in original['paths'].items():
            scores = {site: [r['score'] for r in path['rows'] if r['site'] == site] for site in fixture['sites']}
            assert scores['st_johns'] == ([9, 8, 7] if key[2] == 'a' else [1, 2, 3])
            assert scores['whitbourne'] == ([1, 2, 3] if key[2] == 'a' else [9, 8, 7])
            rankings[key[2]] = scores
        removed = copy.deepcopy(fixture)
        removed['packages'].pop()
        missing = read(removed)
        assert (missing['expected'], missing['present'], missing['complete'], len(missing['absent'])) == (2, 1, 1, 1)
        assert transport.attempts == 0
    print(json.dumps(dict(synthetic=True, rankings=rankings, town_reorder_equal=True,
                         removed_member=dict(expected=2, present=1, complete=1, absent=1),
                         fallback_cases=cases, attempted_network_calls=transport.attempts,
                         external_bytes=0, spend_usd=0, distribution=None), indent=2))


if __name__ == '__main__':
    main()
