"""Synthetic static-context availability proof; standard library, no network."""
import copy
import json
import runpy
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def instant(value):
    if value is None:
        return None
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.utcoffset() is None:
        raise ValueError('timezone required')
    return result

def select(records, cutoff):
    eligible = [r for r in records if r['received'] is not None
                and instant(r['received']) <= instant(cutoff) and r['complete']]
    return max(eligible, key=lambda r: instant(r['received'])) if eligible else None

def height(record):
    value = record['native'].get('height')
    if value is None:
        return {'metres': None, 'status': 'unknown', 'clear_horizon': False}
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError('invalid height')
    return {'metres': value, 'status': 'explicit', 'clear_horizon': False,
            'sources': record['native'].get('sources'), 'release': record['release']}

def fallback(records, cutoff, primary_status):
    if primary_status not in ('unavailable', 'over_quota'):
        raise ValueError('fixture models failed primary only')
    selected = select(records, cutoff)
    return {'route': 'cache' if selected else 'abstain', 'selected': selected}

def main():
    if not __debug__:
        raise RuntimeError('run without optimization')
    fixture = json.loads((ROOT / 'fixture.json').read_text())
    records = fixture['records']
    selected = select(records, fixture['decision'])
    result = height(selected)
    assert result['metres'] == 8 and result['release'] == 'synthetic-release-A'
    assert result['sources'][0]['dataset'] == 'Synthetic measured survey'
    assert selected['measurement_evidence'] == 'synthetic-survey-8m'
    assert select(records, '2027-01-10T00:10:00Z')['native']['height'] == 12
    assert select([records[1]], fixture['decision']) is None
    unknown = copy.deepcopy(records[0]); unknown['received'] = None
    assert select([unknown], fixture['decision']) is None and unknown['received'] is None
    incomplete = copy.deepcopy(records[0]); incomplete['complete'] = False
    assert select([incomplete], fixture['decision']) is None
    for absent in (None, 'missing'):
        sample = copy.deepcopy(records[0]); sample['native']['num_floors'] = 3
        sample['native'].pop('height', None)
        if absent is None:
            sample['native']['height'] = None
        assert height(sample) == {'metres': None, 'status': 'unknown', 'clear_horizon': False}
    for status in ('unavailable', 'over_quota'):
        assert fallback([records[0]], fixture['decision'], status)['selected']['native']['height'] == 8
        assert fallback([], fixture['decision'], status)['route'] == 'abstain'
    bad = copy.deepcopy(records[0]); bad['native']['height'] = '8 storeys'
    try:
        height(bad)
    except ValueError:
        pass
    else:
        raise AssertionError('unit failure accepted')
    runpy.run_path(str(ROOT / 'availability_check.py'))['check'](select, fixture)
    print('PASS measured source/release; floors/null/missing; late/unknown/incomplete; outage/quota cache and abstention; malformed height')

if __name__ == '__main__':
    main()
