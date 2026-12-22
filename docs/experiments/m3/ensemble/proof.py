"""#380 synthetic fallback demonstration; standard library, no network."""
import copy
import json
from pathlib import Path
import platform
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / 'poc/map/server')]
from poc.map.server.m3.statistics import normalize
from m3.members import read_paths
from m3.packages import PackageStore, canonical


class CountingTransport:
    def __init__(self):
        self.attempts = 0

    def request(self, *args, **kwargs):
        self.attempts += 1
        raise AssertionError('transport disabled')


def demonstrate(case, hold, transport):
    # No access decision is authorized. This explicit hold applies even if
    # local coverage is complete, and does not invoke the supplied transport.
    assert hold in ('unknown price', 'Requester Pays', 'missing permissions', 'incomplete paths')
    summaries = json.loads((ROOT / 'docs/experiments/m3/statistics/synthetic.json').read_text())
    fixture = json.loads((ROOT / 'docs/experiments/m3/members/fixture.json').read_text())
    summary = None if case == 'unavailable' else normalize(summaries, '2027-01-09T12:00:00Z', '2027-01-10T00:00:00Z')
    packages = copy.deepcopy(fixture['packages']) if case in ('complete', 'partial') else []
    if case == 'partial':
        packages[0]['rows'].pop(0)
    payload_bytes = 0
    with tempfile.TemporaryDirectory() as directory:
        store = PackageStore(directory)
        ids = []
        for package in packages:
            payload = canonical(package['rows']).encode()
            payload_bytes += len(payload)
            ids.append(store.put(package['identity'], package['manifest'], {'rows.json': payload})['id'])
        paths = read_paths(store, ids[::-1], fixture['expected'], fixture['sites'], fixture['leads'], fixture['decision'])
    rows = [row for path in paths['paths'].values() for row in path['rows']]
    missing = sum(len(path['missing']) for path in paths['paths'].values()) + len(paths['absent']) * 6
    assert (len(rows), missing, paths['complete']) == {'summary-only': (0, 12, 0), 'complete': (12, 0, 2), 'partial': (11, 1, 1), 'unavailable': (0, 12, 0)}[case]
    if summary:
        assert not summary['fullMemberCapability']
        assert all('member' not in row for row in summary['records'])
    assert transport.attempts == 0
    return dict(case=case, cost_hold=hold, summary_records=len(summary['records']) if summary else 0,
                member_rows=len(rows), missing_member_cells=missing, complete_paths=paths['complete'],
                local_member_payload_bytes=payload_bytes, attempted_network_calls=transport.attempts,
                remote_byte_estimate=None, distribution=None)


def main():
    transport = CountingTransport()
    with patch('socket.socket', side_effect=transport.request), patch('socket.create_connection', side_effect=transport.request):
        results = [demonstrate(case, hold, transport)
                   for case in ('summary-only', 'complete', 'partial', 'unavailable')
                   for hold in ('unknown price', 'Requester Pays', 'missing permissions', 'incomplete paths')]
    assert transport.attempts == 0
    print(json.dumps(dict(synthetic=True, python=platform.python_version(), cases=results,
                         attempted_network_calls=transport.attempts, external_bytes=0, spend_usd=0), indent=2))


if __name__ == '__main__':
    main()
