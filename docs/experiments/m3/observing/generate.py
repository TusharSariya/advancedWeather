"""Offline, deterministic presentation fixtures from retained qualification code."""
import json
from pathlib import Path
from poc.map.server.m3.seeing import qualify
from poc.map.server.m3.aurora import evaluate
root = Path(__file__).resolve().parents[4]
p = root / 'docs/experiments/m3'
optics = json.loads((p/'seeing/fixture.json').read_text())
aurora = json.loads((p/'aurora/synthetic.json').read_text())
result = {'optics': {}, 'aurora': {}, 'track': json.loads((p/'trajectory/track.json').read_text())}
for delay, at in [('ready', optics['validAt']), ('delayed', '2027-01-10T02:30:00Z')]:
    result['optics'][delay] = {}
    for method in ['visual', 'camera', 'telescope']:
        result['optics'][delay][method] = {}
        for mode in ['fixture', 'unsupported']:
            records = [dict(r) for r in optics['records']]
            if mode == 'unsupported':
                records[1]['source'] = 'unverified-feed'
            result['optics'][delay][method][mode] = [qualify(r, optics['cutoff'], at, method) for r in records]
for name in ['short-interval', 'expired-end']:
    case = next(c for c in aurora['cases'] if c['name'] == name)
    result['aurora'][name] = {'input': case, 'result': evaluate(case['record'], aurora['decisionUtc'], case['option'])}
(root/'poc/map/web/src/extensions/m3-observing/evidence.json').write_text(json.dumps(result, indent=2)+'\n')
