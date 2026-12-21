"""Deterministic synthetic replay. Imports upstream experiments read-only."""
import contextlib
import csv
import importlib.util
import io
import json
import socket
import math
import hashlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
T = datetime(2027, 1, 10, tzinfo=timezone.utc)
SITES = {'home': (47.56, -52.71), 'away': (47.42, -53.55)}

def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    m = importlib.util.module_from_spec(spec)
    with contextlib.redirect_stdout(io.StringIO()):
        spec.loader.exec_module(m)
    return m

rules = module('rules', '19-event-windows/proof.py')
horizon = module('horizon', '21-horizon-mask/prototype.py')
access = module('access', '32-access-evidence/check.py')
snapshot = module('snapshot', '16-snapshot-time/proof.py')
paired = module('paired', '34-paired-outcomes/check.py')
coarse = module('coarse', '21-horizon-mask/coarse.py')
routing = module('routing','33-trip-options/routing.py')

def at(minutes):
    return (T + timedelta(minutes=minutes)).isoformat()

def ensemble():
    reader = module('reader', '15-ensemble-reader/reader.py')
    with TemporaryDirectory() as temp:
        path = Path(temp)/'ensemble'
        reader.fixture(path)
        # Reader decision is December 20 10:00, shifted to January 10 00:00.
        original_cutoff = reader.BASE + timedelta(hours=10)
        shift = T - original_cutoff
        rows = reader.Reader(path).read(sites=SITES, as_of=original_cutoff,
            valid_hours=[original_cutoff + timedelta(hours=h) for h in (1,2)], byte_limit=1000000)
    for row in rows:
        row['original_times'] = {k:row[k] for k in ('run','release','available','valid')}
        for k in row['original_times']:
            row[k] = (datetime.fromisoformat(row[k])+shift).isoformat()
        row['received'] = row['available']
    validate(rows)
    return rows

def validate(rows):
    expected = {(s,m,v,q) for s in SITES for m in range(64) for v in (at(60),at(120))
                for q in ('total_cloud_cover','low_cloud_cover','temperature_2m')}
    if any(type(r['sample']) is not int for r in rows):
        raise ValueError('integer member IDs required')
    keys = [(r['site'],r['sample'],r['valid'],r['quantity']) for r in rows]
    if len(keys)!=len(expected) or set(keys)!=expected:
        raise ValueError('site, member, date or quantity mismatch')
    shift = T - datetime(2026,12,20,10,tzinfo=timezone.utc)
    for r in rows:
        if tuple(r['requested']) != SITES[r['site']] or r['units'] != ('K' if r['quantity']=='temperature_2m' else '1'):
            raise ValueError('coordinates or units mismatch')
        selected = [48.0,307.0] if r['site']=='home' else [47.0,306.0]
        if r['selected'] != selected or r['provider']!='synthetic-wn3':
            raise ValueError('provider or selected grid mismatch')
        if r['missing'] is not (r['value'] is None):
            raise ValueError('explicit missingness required')
        if r['value'] is not None and (isinstance(r['value'],bool) or not isinstance(r['value'],(int,float)) or not math.isfinite(r['value'])):
            raise ValueError('finite value required')
        if r['value'] is not None and r['units']=='1' and not 0<=r['value']<=1:
            raise ValueError('cloud fraction domain')
        if not isinstance(r.get('original_times'),dict) or set(r['original_times'])!={'run','release','available','valid'}:
            raise ValueError('complete original timestamps required')
        for k,v in r['original_times'].items():
            original=datetime.fromisoformat(v)
            if original.utcoffset()!=timedelta(0) or (original+shift).isoformat()!=r[k]:
                raise ValueError('clock mapping mismatch')
        run=datetime.fromisoformat(r['run'])
        release=datetime.fromisoformat(r['release'])
        received=datetime.fromisoformat(r['received'])
        if r['available']!=r['received'] or not run<=release<=received<=T:
            raise ValueError('unavailable ensemble')
        if r['run']!=at(-240) or r['release']!=at(-180) or r['received']!=at(-120):
            raise ValueError('incoherent run provenance')
        if (datetime.fromisoformat(r['valid'])-run).total_seconds()!=r['lead']*3600:
            raise ValueError('lead mismatch')


def option(name, delay=0, deadline=270, state='open', missing=False):
    away = name!='home'
    depart = 15 if name=='later' else 0
    ready = depart + (75+delay if away else 0) + 15
    end = deadline -10 -(75 if away else 0)
    record = access.BASE | dict(available=T, expires=T+timedelta(days=1),
        arrival=T+timedelta(minutes=ready-15), exit=T+timedelta(minutes=max(ready,end)+10),
        gate=T+timedelta(days=1), permission=None if state=='unknown' else True, closed=state=='closed')
    status = access.decide(record,T)
    tracks = list(csv.DictReader((ROOT/'18-jupiter-track/tracks.csv').open()))
    site = 'whitbourne' if away else 'stjohns'
    selected = [r for r in tracks if r['site']==site and at(90)<=r['utc']<=at(120)]
    if len(selected)!=2: raise ValueError('track coverage')
    visibility = [horizon.intersect(horizon.mask(float(r['azimuth_deg']),missing=missing),float(r['elevation_deg'])) for r in selected]
    # Bounded synthetic assumption between the two half-hour ephemeris samples.
    known = all(v=='clear' for v in visibility)
    fixture=json.loads((ROOT/'33-trip-options/fixture.json').read_text())
    route=next(o for o in fixture['options'] if o['id']==name)
    scenario=fixture['scenarios'][0]
    scenario['drive_delay']=delay
    scenario['access']['away' if away else 'home']=('open' if status=='ACCESS_VERIFIED' else 'closed' if status=='ACCESS_CLOSED' else 'unknown')
    scenario['visible']['away' if away else 'home']=scenario['visible']['away' if away else 'home'] if known else None
    routed=routing.evaluate(route,scenario,at(0).replace('+00:00','Z'),at(deadline).replace('+00:00','Z'))
    intervals=[[datetime.fromisoformat(a.replace('Z','+00:00')),datetime.fromisoformat(b.replace('Z','+00:00'))] for a,b in routed['usable_intervals']]
    if routed['success'] is not None:
        assert routed['success']==rules.duration([[(a-T).total_seconds(),(b-T).total_seconds()] for a,b in intervals],[0,86400],600,True)
    return dict(option=name,site=site,departure=routed['depart_utc'],ready=routed['ready_utc'],latest_end=routed['latest_end_utc'],
        usable_intervals=routed['usable_intervals'],usable_minutes=None if routed['success'] is None else routed['usable_minutes'],
        success=routed['success'],access=status,reason=routed['reason'],
        evidence='synthetic',track_samples=selected,horizon_results=visibility,
        coarse_terrain_context=[coarse.compare(
            json.loads((ROOT/'21-horizon-mask/coarse-profiles.json').read_text())[site],
            sample) for sample in selected])

def travel_gain(options):
    by_id = {row['option']: row['usable_minutes'] for row in options}
    if by_id['now'] is None or by_id['home'] is None:
        return None
    return by_id['now'] - by_id['home']


def summary(result):
    zone = ZoneInfo(result['timezone'])

    def local(value):
        return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(zone).strftime('%H:%M')

    def describe(label, row):
        ready = local(row['ready'])
        spans = ', '.join(f"{local(a)}–{local(b)}" for a, b in row['usable_intervals'])
        minutes = row['usable_minutes']
        if row['access'] == 'ACCESS_CLOSED':
            outcome = 'Ineligible because access is closed.'
        elif row['success'] is None:
            outcome = ('Sightline evidence is unknown. Confirmation is needed.'
                       if 'unknown' in row['horizon_results'] else
                       'Access is unknown. Confirmation is needed.')
        else:
            goal = 'Goal passes' if row['success'] else 'Goal fails'
            duration = f'{minutes:g}'
            window = f' during {spans}' if spans else ''
            outcome = f'{duration} usable minutes{window}. {goal}.'
        return f'{label} — setup complete at {ready}. {outcome}'

    option_names = {'home': 'Stay home', 'now': 'Leave immediately', 'later': 'Leave 15 minutes later'}
    case_names = {
        'drive_delay': 'Additional 15-minute drive delay',
        'early_return': 'Return by 23:25',
        'closed': 'Confirmed closure',
        'unknown': 'Unknown access',
        'missing_sightline': 'Missing sightline evidence',
    }
    lines = ['Synthetic Jupiter comparison. Times are local to Newfoundland on January 9, 2027.']
    lines.extend(describe(option_names[r['option']], r) for r in result['options'])
    gain = result['travel_gain_minutes']
    lines.append('Travel benefit is unknown.' if gain is None else
                 f'Leaving immediately adds {gain:g} usable minutes compared with home.')
    lines.extend(describe(case_names[name], row) for name, row in result['cases'].items())
    counts = result['scoring']['counts']
    lines.append(f"Separate synthetic scoring has {counts['away']} away successes, "
                 f"{counts['home']} home successes, {counts['rescues']} rescues "
                 f"and {counts['losses']} losses.")
    lines.append('Coarse terrain margins do not establish local clearance. Actual obstructions and access remain unverified. No measured forecast skill.')
    return '\n'.join(lines)


def run():
    manifest = json.loads((HERE/'manifest.json').read_text())
    for name, digest in manifest['sha256'].items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest() != digest:
            raise ValueError('input revision mismatch: '+name)
    with patch.object(socket.socket, 'connect', side_effect=RuntimeError('offline only')):
        rows = ensemble()
        records = json.loads((ROOT/'16-snapshot-time/examples.json').read_text())
        selection = snapshot.select(records, at(0))
        scenarios = list(csv.DictReader((ROOT/'34-paired-outcomes/paired.csv').open()))
        options = [option(n) for n in ('home', 'now', 'later')]
        cases = dict(
            drive_delay=option('now', delay=15),
            early_return=option('now', deadline=175),
            closed=option('now', state='closed'),
            unknown=option('now', state='unknown'),
            missing_sightline=option('now', missing=True))
        predicates = dict(
            both=lambda a,h: a and h, rescues=lambda a,h: a and not h,
            losses=lambda a,h: h and not a, neither=lambda a,h: not a and not h,
            away=lambda a,h: a, home=lambda a,h: h)
        counts = {name: sum(int(r['weight']) for r in scenarios
                            if predicate(int(r['away']), int(r['home'])))
                  for name, predicate in predicates.items()}
        return dict(
            synthetic=True, decision_utc=at(0), timezone='America/St_Johns',
            clock_adapter=('December 20 10:00 UTC maps to January 10 00:00 UTC; '
                           'every timestamp shifted equally'),
            ensemble=rows, forecast_selection=selection,
            conditions=('Independent synthetic clear interval 01:30–01:50 UTC. '
                        'Ensemble fractions do not establish minute visibility.'),
            options=options, cases=cases,
            scoring=dict(independent_of_ensemble=True, scenarios=scenarios, counts=counts),
            travel_gain_minutes=travel_gain(options))


if __name__ == '__main__':
    result = run()
    print(summary(result), file=sys.stderr)
    print(json.dumps(result, sort_keys=True, indent=2))
