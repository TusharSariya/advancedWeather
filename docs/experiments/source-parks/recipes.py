"""Local analyst record reader. No network behavior."""
import json
from datetime import datetime

def instant(value):
    if value is None:
        return None
    if not isinstance(value, str) or not value.endswith('Z'):
        raise ValueError('UTC instant required')
    return datetime.fromisoformat(value.replace('Z', '+00:00'))

def read(path):
    records = json.loads(path.read_text())
    for r in records:
        for key in ('facility', 'statement', 'evidence', 'revision'):
            if not isinstance(r[key], str) or not r[key]:
                raise ValueError(key)
        if r['kind'] not in ('designation', 'hours', 'closure'):
            raise ValueError('kind')
        if r['allowed'] is not None and type(r['allowed']) is not bool:
            raise ValueError('allowed')
        for key in ('published', 'received', 'start', 'end'):
            instant(r[key])
    return records

def decide(records, facility, cutoff, visit):
    eligible = [r for r in records if r['facility'] == facility and r['received'] is not None and instant(r['received']) <= instant(cutoff) and r['start'] is not None and r['end'] is not None and instant(r['start']) <= instant(visit) < instant(r['end'])]
    if any(r['kind'] == 'closure' for r in eligible):
        return 'excluded'
    if any(r['kind'] == 'hours' and r['allowed'] is True for r in eligible):
        return 'eligible'
    return 'unknown'
