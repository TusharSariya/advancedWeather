"""Combined #361 proof. Real retained bytes stay in disposable private stores."""
import copy
from datetime import timedelta
import json
from pathlib import Path
import shutil
import sys
import tempfile
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from poc.map.server.m3.packages import PackageStore, PackageError
from poc.map.server.m3.cutoff import CutoffStore
from poc.map.server.m3.bundle import export_bundle, restore_bundle
from poc.map.server.m3.audit import snapshot, differences, network_guard
from poc.map.server.m3.stations import normalize, partition
from poc.map.server.m3.schema import utc


def run():
    with network_guard() as attempts, tempfile.TemporaryDirectory(prefix='m3-phase7-') as tmp:
        root = Path(tmp).resolve()
        shutil.copytree(Path.home() / '.advancedWeather/m3', root / 'source')
        source = PackageStore(root / 'source')
        real = [p for p in source.catalogue() if p['manifest'].get('synthetic') is False]
        if len(real) != 1:
            raise ValueError('Expected exactly one retained real capture')
        p = source.get(real[0]['id'])
        cutoff = p['manifest']['fullReceiptUtc']
        def at(minutes):
            return (utc(cutoff) + timedelta(minutes=minutes)).isoformat().replace('+00:00', 'Z')
        selector = {k: v for k, v in p['identity'].items() if k != 'revision'}
        ledger = CutoffStore(source)
        frozen = ledger.freeze(cutoff, 'phase7', selector)
        assert frozen['selected']['packageId'] == p['id']
        manifest = copy.deepcopy(p['manifest'])
        manifest.update(synthetic=True, fullReceiptUtc=at(10))
        correction = source.put({**p['identity'], 'revision': 'phase7-synthetic-correction'}, manifest, p['files'])
        assert ledger.reopen(cutoff, 'phase7') == frozen
        fresh = ledger.freeze(cutoff, 'phase7-after-append', selector)
        assert fresh['selected'] == frozen['selected']
        assert fresh['excluded'] == [{'packageId': correction['id'], 'reason': 'received after cutoff'}]
        later = ledger.freeze(at(15), 'phase7-later', selector)
        assert later['selected']['packageId'] == correction['id']

        fixture = json.loads((Path(__file__).parent.parent / 'stations/synthetic.json').read_text())
        row = fixture['rows'][1]
        row.update(observationUtc=at(1), fullReceiptUtc=at(2))
        gap = copy.deepcopy(row)
        gap.update(reportPresent=False, fullReceiptUtc=None)
        for field in gap['fields'].values():
            field['value'] = None
        evidence = partition([normalize(r, (47.56, -52.71)) for r in (row, gap)], cutoff)
        assert evidence['departureInputs'] == []
        assert len(evidence['laterOrUnknownStationEvidence']) == 2
        assert evidence['laterOrUnknownStationEvidence'][1]['fields']['visibility']['state'] == 'no_report'
        assert ledger.reopen(cutoff, 'phase7') == frozen

        export_bundle(source, frozen['selected']['packageId'], root / 'bundle')
        for name in ('restore-a', 'restore-b'):
            target = PackageStore(root / name)
            restored = restore_bundle(root / 'bundle', target)
            assert restored == p
            assert differences(snapshot(p), snapshot(restored)) == []
            replay = CutoffStore(target).freeze(cutoff, 'phase7', selector)
            assert replay['selected'] == frozen['selected']
        town_values = sum(len(f['towns']) for f in snapshot(p)['frames'])
        assert town_values == 8
        frame = p['manifest']['frames'][0]['file']
        (root / 'bundle/objects' / p['objects'][frame]['sha256']).unlink()
        try:
            restore_bundle(root / 'bundle', PackageStore(root / 'missing'))
        except PackageError:
            missing_rejected = True
        else:
            raise AssertionError('Missing object accepted')
        assert not attempts
        return dict(restores=2, exactReceiptAndBytes=True, townValues=town_values,
                    earlierDecisionUnchanged=True, correctionDelayMinutes=10,
                    laterDecisionSelectsCorrection=True, stationDepartureInputs=0,
                    laterOrUnknownStationRows=2, missingReportState='no_report',
                    missingForecastObjectRejected=missing_rejected,
                    retainedObjectBytes=sum(o['size'] for o in p['objects'].values()),
                    cutoffUtc=cutoff, cutoffLocal=utc(cutoff).astimezone(ZoneInfo('America/St_Johns')).isoformat(),
                    networkAttempts=len(attempts), externalBytes=0, cost=0)


if __name__ == '__main__':
    print(json.dumps(run(), sort_keys=True, indent=2))
