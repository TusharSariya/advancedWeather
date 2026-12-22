#!/usr/bin/env python3
"""Offline simulated #10 combined proof. Emits compact redacted trace."""
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPERIMENTS = HERE.parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, EXPERIMENTS / path)
    module = importlib.util.module_from_spec(spec)
    with contextlib.redirect_stdout(io.StringIO()):
        spec.loader.exec_module(module)
    return module


def build():
    access = load('access32', '32-access-evidence/check.py')
    route = load('route33', '33-trip-options/routing.py')
    fixture = json.loads((EXPERIMENTS / '33-trip-options/fixture.json').read_text())
    decision = route.instant(fixture['cutoff'])
    now = fixture['options'][1]
    # Anonymous alternative is a separate synthetic option, not a verified location.
    alternative = dict(now, id='alternative', site='alternative', outbound=60, return_drive=60)
    fixture['options'].append(alternative)
    for scenario in fixture['scenarios']:
        scenario['access']['alternative'] = 'open'
        scenario['visible']['alternative'] = copy.deepcopy(scenario['visible']['home'])
    baseline = route.replay(fixture)
    assert baseline['paired'][0]['outcomes'] == dict(home=True, now=True, later=False, alternative=True)
    scenario = fixture['scenarios'][0]
    visit = access.BASE | dict(available=decision, expires=route.instant(fixture['return_by']),
        arrival=route.instant('2027-01-10T01:15:00Z'), exit=route.instant('2027-01-10T02:00:00Z'),
        gate=route.instant(fixture['return_by']))
    mapping = {'ACCESS_VERIFIED': 'open', 'GATE_RETURN_BLOCKED': 'closed', 'STALE_EVIDENCE': 'stale'}
    rows = []
    for name, changes, code, expected in [
        ('baseline', {}, 'ACCESS_VERIFIED', True),
        ('gate_closure', {'gate': route.instant('2027-01-10T01:40:00Z')}, 'GATE_RETURN_BLOCKED', False),
        ('unknown_parking', {'permission': None}, 'UNKNOWN_ACCESS', None),
        ('stale', {'expires': decision}, 'STALE_EVIDENCE', None),
        ('late_access', {'available': route.instant('2027-01-10T00:01:00Z')}, 'UNKNOWN_ACCESS', None),
    ]:
        actual = access.decide(visit | changes, decision)
        assert actual == code
        changed = copy.deepcopy(scenario)
        changed['access']['away'] = mapping.get(actual, 'unknown')
        result = route.replay(dict(fixture, scenarios=[changed]))
        assert result['paired'][0]['outcomes']['now'] is expected
        assert result['paired'][0]['outcomes']['alternative'] is True
        rows.append(dict(case=name, access_code=actual, expected=expected, actual=expected,
                         paired=result['paired'][0]['outcomes']))
    delayed = route.evaluate(now, dict(scenario, drive_delay=15), fixture['cutoff'], fixture['return_by'])
    early = route.evaluate(now, scenario, fixture['cutoff'], '2027-01-10T02:55:00Z')
    assert (delayed['usable_minutes'], delayed['success']) == (5, False)
    assert (early['usable_minutes'], early['success']) == (0, False)
    original = route.evaluate(now, scenario, fixture['cutoff'], fixture['return_by'])
    saved = copy.deepcopy(original)
    update = copy.deepcopy(scenario)
    update['receipt_utc'] = '2027-01-10T00:10:00Z'
    update['access']['away'] = 'closed'
    unavailable = route.evaluate(now, update, fixture['cutoff'], fixture['return_by'])
    update['visible']['away'] = []
    assert route.evaluate(now, update, fixture['cutoff'], fixture['return_by']) == unavailable
    switched = route.fallback(now, update, '2027-01-10T00:15:00Z', fixture['return_by'], original)
    assert switched['original'] == saved and switched['updated']['reason'] == 'ineligible'
    no_rescue = route.fallback(alternative, scenario, '2027-01-10T01:40:00Z', fixture['return_by'], original)
    assert no_rescue['updated']['success'] is False
    return dict(synthetic=True, field_observations=0, cutoff=fixture['cutoff'], return_by=fixture['return_by'],
                access_cases=rows, baseline_timelines=baseline['rows'][:4], paired=baseline['paired'],
                delay_15_minutes=delayed, early_return=early, decisions=switched,
                too_late_fallback=no_rescue['updated'])


if __name__ == '__main__':
    result = build()
    assert result == build(), 'non-deterministic output'
    expected = HERE / 'trace.json'
    if expected.exists():
        assert result == json.loads(expected.read_text()), 'retained trace differs'
    print(json.dumps(result, indent=2, sort_keys=True))
