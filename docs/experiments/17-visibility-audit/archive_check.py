"""Offline consistency checks, not a fresh archive retrieval."""
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent

def classify(record):
    if record['status']=='not_checked':
        return 'unknown'
    if record['status']!='absent_in_returned_reports':
        return 'unknown'
    times=record['returned_report_utc']
    if record['gap_utc'] in times:
        return 'contradiction'
    if not any(t<record['gap_utc'] for t in times) or not any(t>record['gap_utc'] for t in times):
        return 'unknown'
    return 'archive_absence_only'

def main():
    if not __debug__: raise RuntimeError('run without optimization')
    audit=json.loads((HERE/'fresh-derived.json').read_text())
    evidence=json.loads((HERE/'archive-check-2026-12-21.json').read_text())
    records=evidence['records']
    expected={(r['climate_id'],t) for r in audit if r['climate_id'] in ('8403505','8401703') for t in r['missing_utc']}
    actual={(r['climate_id'],r['gap_utc']) for r in records}
    assert len(records)==len(actual)==3 and actual==expected
    assert [classify(r) for r in records]==['archive_absence_only','archive_absence_only','unknown']
    for r in records:
        assert r['visibility_at_gap']=={'state':'unknown'}
        assert r['historical_receipt']=={'state':'unknown'}
        assert r['field_observation_verified'] is False
    first=records[0]
    assert classify(dict(first,returned_report_utc=[]))=='unknown'
    assert classify(dict(first,returned_report_utc=[first['gap_utc']]))=='contradiction'
    assert classify(dict(first,status='not_checked'))=='unknown'
    assert classify(dict(first,returned_report_utc=[t for t in first['returned_report_utc'] if t<first['gap_utc']]))=='unknown'
    print('PASS three merged gaps; two archive absences, one unchecked; no imputed labels')

if __name__=='__main__': main()
