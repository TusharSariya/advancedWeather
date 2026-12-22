"""Derive a labelled same-date synthetic scenario; never relabel geometry."""
import json
from datetime import datetime, timedelta
from pathlib import Path
from poc.map.server.m3.seeing import qualify
from poc.map.server.m3.aurora import evaluate
from poc.map.server.m3.trajectory import position
root = Path(__file__).resolve().parents[4]
p = root / 'docs/experiments/m3'
optics = json.loads((p/'seeing/fixture.json').read_text())
# Translate every optical timestamp equally: preserve source/receipt/validity offsets.
shift = datetime.fromisoformat('2026-12-23T01:30:00+00:00') - datetime.fromisoformat(optics['validAt'].replace('Z', '+00:00'))
def shifted(value):
    return (datetime.fromisoformat(value.replace('Z', '+00:00')) + shift).isoformat().replace('+00:00', 'Z')
for record in optics['records']:
    for key in ['issueUtc', 'completeReceiptUtc', 'validFromUtc', 'validUntilUtc']:
        record[key] = shifted(record[key])
cutoff = shifted(optics['cutoff'])
# Retain #386 long-point's issue-to-target one hour and target-to-readiness 70 min.
aurora_record = dict(observed='2026-12-23T00:30:00Z', issued='2026-12-23T00:30:00Z', received='2026-12-23T00:30:00Z', target='2026-12-23T01:30:00Z', mode='solar_wind', quality='good', valid_end=None, id='synthetic-oval')
result = {'synthetic': True, 'cutoff': cutoff, 'optics': {}, 'aurora': {}, 'track': {'rows': []}, 'instants': {}}
for delay, at in [('ready', '2026-12-23T01:30:00Z'), ('delayed', '2026-12-23T02:40:00Z')]:
    result['instants'][delay] = at
    result['optics'][delay] = {}
    for method in ['visual', 'camera', 'telescope']:
        result['optics'][delay][method] = {}
        for mode in ['fixture', 'unsupported']:
            records = [dict(r) for r in optics['records']]
            if mode == 'unsupported':
                records[1]['source'] = 'unverified-feed'
            result['optics'][delay][method][mode] = [qualify(r, cutoff, at, method) for r in records]
    option = dict(id=delay, setupCompleteUtc=at)
    result['aurora'][delay] = {'record': aurora_record, 'result': evaluate(aurora_record, cutoff, option)}
    for site in ['stjohns', 'whitbourne']:
        result['track']['rows'].append(position(site, at))
(root/'poc/map/web/src/extensions/m3-observing/evidence.json').write_text(json.dumps(result, indent=2)+'\n')
