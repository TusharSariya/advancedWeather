"""Main-app routes for retained forecasts and optional local basemaps."""
import hashlib,json,math,os,re,sqlite3,time,threading
from contextlib import closing, contextmanager
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from starlette.concurrency import run_in_threadpool
from pathlib import Path
from fastapi import Request,HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse,JSONResponse,Response
ROOT=Path(__file__).parent
LOCK=threading.Lock()
REACHABILITY_FIXTURES = ROOT.parents[3] / 'docs/experiments/avalon-reachability'
ROAD_REFERENCE = ROOT.parents[3] / 'docs/experiments/m5/693-acquisition/738-routing/reference.json'
HEADERS={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}
DIRECTION_FIXTURE = (ROOT.parents[3]
                     / 'docs/experiments/directional-visibility/synthetic-replay.json')
DIRECTION_SCENARIOS = ('bank', 'masked-bank', 'late-receipt', 'retained')
DIRECTION_METHODS = ('visual', 'camera', 'telescope')


TRIP_FIXTURE = ROOT.parents[3] / 'docs/experiments/trip-preferences/fixture.json'
TRIP_CONTEXT_CUTOFF = '2026-12-22T23:30:00+00:00'
TRIP_CONTEXT_VALID = '2026-12-23T00:00:00+00:00'


def _trip_v4_settings(data):
    """Accept only the versioned observer settings, with no location or pin input."""
    from .v4_decision import _amount, _settings

    def record(value, fields):
        if type(value) is not dict or value.keys() != set(fields.split()):
            raise ValueError('Unexpected v4 Trip settings fields')

    record(data, 'version timing preferences assumptions')
    record(data['timing'], 'mode minimumContinuousSeconds maxOutboundDriveSeconds')
    prefs = data['preferences']
    record(prefs, 'preferredDriveHours prices switchHurdle legacySensitivity')
    if prefs['prices'] is not None:
        record(prefs['prices'], 'drive excess wait regret')
    record(prefs['legacySensitivity'], 'strictness goalMinutes delayWeight')
    for key, value in prefs['legacySensitivity'].items():
        _amount(value, positive=key == 'goalMinutes')
    record(data['assumptions'], 'pathModels')
    models = data['assumptions']['pathModels']
    if type(models) is not list or any(type(model) is not str for model in models):
        raise ValueError('Expected physical hypothesis IDs')
    _settings(data)
    return data


def _trip_v4_plans(event):
    from .v4_decision import Plan
    from .v4_exposures import Session, Window

    def at(minutes):
        return event.start + timedelta(minutes=minutes)

    return (
        Plan('home', 'st-johns', Session(Window(at(4), at(26)), 60, 60),
             at(4), at(60), 0, 0, access=True, exposure=at(9)),
        Plan('drive', 'whitbourne', Session(Window(at(34), at(56)), 60, 60),
             at(4), at(90), 1800, 1800, access=True, exposure=at(43)),
        Plan('delayed', 'whitbourne', Session(Window(at(44), at(59)), 60, 60),
             at(14), at(90), 1800, 1800, wait_seconds=600, access=True, exposure=at(47)),
    )


def _trip_v4_gap_worlds(event, cutoff, plans, settings):
    from fractions import Fraction
    from .event_geometry import EventSpec, Provenance, PUBLIC_SITES
    from .object_geometry import EQUATORIAL, Field, Identity
    from .observing_methods import Background, Bounds, ExposureSegment, RADIANCE_UNIT, Sample
    from .path_extinction import PathIdentity, integrate_path
    from .ray_geometry import Segment as RaySegment
    from .v4_decision import EventEvidence, ReplayWorld
    from .v4_detection import Episode, Object, Visual
    from .v4_exposures import Margin, Segment, Window

    def at(minutes):
        return event.start + timedelta(minutes=minutes)

    target, band = 'trip-opening-field', 'synthetic-visible'
    provenance = Provenance(
        'Avalon opening timing fixture', 'simulation', 'UTC', EQUATORIAL, None,
        ('v1',), 'fixed-field', event.start.isoformat(), event.end.isoformat(),
        None, None, None, None, None, cutoff.isoformat(), None, '',
    )
    field = Field(Identity(target, 'Example field', ()), provenance, event.start.isoformat(),
                  20, 50, 1.2, .6, 35, 'V', 8)
    duration = settings['timing']['minimumContinuousSeconds']
    for draw, first, last in (('early', 9, 21), ('late', 39, 51)):
        blackout, clear = Margin(-1, -1), Margin(1, 1)
        segments = (Segment(Window(at(0), at(first)), blackout, blackout),
                    Segment(Window(at(first), at(last)), clear, clear),
                    Segment(Window(at(last), at(60)), blackout, blackout))
        evidence = {}
        for plan in plans:
            spec = EventSpec(target, PUBLIC_SITES[plan.site], cutoff.isoformat(),
                             event.start.isoformat(), event.end.isoformat())
            first_usable = max(at(first), plan.session.window.start + timedelta(seconds=float(plan.session.setup_seconds)))
            starts = {first_usable, plan.exposure}
            episodes = []
            if 0 < duration <= (last - first) * 60:
                for start in sorted(starts):
                    end = start + timedelta(seconds=duration)
                    if end <= start or start < at(first) or end > at(last):
                        continue
                    path = integrate_path(PathIdentity(plan.site, start, draw),
                                          (RaySegment('fixture-clear-ray', 0, 1000, (), ()),), {})
                    optics = Sample(path, True, band,
                                    (Background('fixture-sky', 'sky', band, RADIANCE_UNIT, Bounds(5, 5)),),
                                    target_excess_radiance=Bounds(3, 3))
                    episodes.append(Episode(Window(start, end), draw, plan.site, target, 'field',
                                            (ExposureSegment(start, end, optics),)))
            evidence[plan.id] = EventEvidence(spec, Object(field, 'field'), Visual(.2), segments, tuple(episodes))
        yield ReplayWorld('fixture-member', draw, Fraction(1, 2), evidence)


def _trip_v4_sampling(compare, run_at_weight):
    """A deterministic fixed-suite allowance control using exact vertex means."""
    from fractions import Fraction
    from .v4_error import FIXED_SUITE, PayoffRange, SamplingPlan

    early, late = (compare(run_at_weight(w)) for w in (0, 1))
    if not early or not late or any(
        row['utility'] is None or row['utility'][0] != row['utility'][1]
        for rows in (early, late) for row in rows.values()
    ):
        return None
    payoffs, ranges = {}, []
    for pair, row in early.items():
        # Rebuild a symmetric enclosure in both directions, allowing for JSON output rounding.
        values = [Fraction(str(bound['utility'][0])) for bound in (row, late[pair])]
        for vertex, weight in (('lower', Fraction(3, 5)), ('upper', Fraction(4, 5))):
            key = ('stationary', vertex, *pair)
            # Round outward above the exact fixture vertex to stay inside the
            # reference check even for decimal prices with floating-point display rounding.
            rounded = values[0] * (1 - weight) + values[1] * weight
            pad = max(abs(v) for v in values) / 10**14
            payoffs[key] = rounded + pad
            ranges.append(PayoffRange(key, min(values) - pad, max(values) + pad))
    return SamplingPlan(tuple(ranges), 500, Fraction(1, 20), FIXED_SUITE), [payoffs] * 500


def _trip_v4_adaptive(worlds, plans, settings, request):
    """Evaluate the stop rule and feed every complete qualified branch into v4."""
    from fractions import Fraction as F
    from .recheck_history import replay_decision as history_at
    from .v4_adaptive import AdaptiveCase, Continuation, Recheck, Stop, replay_adaptive
    from .v4_decision import ReplayCase, ReplayWorld, replay_decision
    from .v4_margins import Burden, Prices
    from .v4_worlds import PolicyOutcome, Unknown, World, WorldKey, join_worlds

    home, drive, _ = plans
    cap = settings['timing']['maxOutboundDriveSeconds']
    originals = tuple(p for p in plans if p.outbound_seconds <= cap)
    original_ids = tuple(p.id for p in originals)
    if cap < 720:
        decision = replay_decision(**dict(request, plans=plans, scenarios={'stationary': ReplayCase(worlds, {'fixture-member': 1})}))
        return {'decision': decision, 'choices': [], 'stopGap': 'outbound-cap'}

    fixture_file = ROOT.parents[3] / 'docs/experiments/avalon-recheck/histories/simulated.json'
    fixture = json.loads(fixture_file.read_text())
    initial, update = fixture['records'][:2]
    stop = Stop('synthetic legal turnout', '2027-01-11T00:00:00+00:00',
                '2027-01-11T01:09:00+00:00', '2027-01-11T01:15:00+00:00',
                drive.return_deadline.isoformat(), 'branch-cloud', initial['snapshotId'],
                {update['snapshotId']: 'opening-update'}, 'return')
    fixed = ('return', 'continue') if drive in originals else ('return',)
    domain, original_burdens, rechecks, outcomes, keys = {}, {}, {}, [], {}
    weights = []
    histories_to_test = ('received', 'late', 'absent', 'uninformative')
    for draw in worlds:
        # Per-world detection supplies the qualities passed to the recheck evaluator.
        single = ReplayCase((replace(draw, mass=1),), {draw.member: 1})
        decision = replay_decision(**dict(request, plans=originals, scenarios={'stationary': single}))
        for qualifier in histories_to_test:
            key = WorldKey('synthetic-trip', 'joint', draw.member, f'{draw.draw}/{qualifier}', 'history')
            keys[key] = (draw, qualifier)
            weights.append(World(key, draw.mass / len(histories_to_test)))
            quality = {}
            for plan in originals:
                interval = decision['expected'][plan.id]['quality']
                if interval[0] == interval[1]:
                    quality[plan.id] = F(str(interval[0]))
                else:
                    name = f'{draw.draw}/{plan.id}'
                    domain[name] = (0, 1)
                    quality[plan.id] = Unknown(name)
                original_burdens[key, plan.id] = Burden(F(plan.outbound_seconds + plan.return_seconds, 3600),
                                                         F(plan.wait_seconds, 3600))
                outcomes.append(PolicyOutcome(key, plan.id, quality[plan.id]))
            histories = [initial, update]
            if qualifier == 'late':
                histories = [initial, dict(update, parentReceipts=[fixture['arrival']])]
            elif qualifier == 'uninformative':
                histories = [initial, dict(update, intervals={})]
            history = None if qualifier == 'absent' else history_at(
                histories, cutoff=stop.at, feeds=[stop.feed],
                **{key: fixture[key] for key in ('arrival', 'setup', 'end')},
            ).history
            continuations = {'return': Continuation(0, F(1, 5), '2027-01-11T01:27:00+00:00')}
            outcomes.append(PolicyOutcome(key, 'return', 0))
            if 'continue' in fixed:
                continuations['continue'] = Continuation(F(3, 10), F(1, 2),
                    (drive.session.window.end + timedelta(seconds=drive.return_seconds)).isoformat())
                outcomes.append(PolicyOutcome(key, 'continue', quality[drive.id]))
            rechecks[key] = Recheck(history, F(1, 5), continuations)

    joined = join_worlds('synthetic-trip', (*original_ids, *fixed), weights, outcomes,
                         {'fixture-member': 1}, domain)
    prefs = settings['preferences']
    prices = Prices(prefs['preferredDriveHours'], **(prefs['prices'] or {}))
    proceed = 'continue' if 'continue' in fixed else 'return'
    rule = {'opening-update': proceed, 'stale': 'return', 'absent': 'return', 'uninformative': 'return'}
    expanded = replay_adaptive({'stationary': AdaptiveCase(joined, original_burdens, rechecks)},
                               stop=stop, fixed=fixed, originals=original_ids,
                               rules={'recheck': rule}, home='home', prices=prices)
    table = expanded.cases['stationary']
    scenario, choices = [], []
    for row in table.worlds.worlds:
        draw, qualifier = keys[row.key]
        adaptive = {name: (quality, table.burdens[row.key, name])
                    for name, quality in zip(table.worlds.policies, row.qualities)}
        scenario.append(ReplayWorld(draw.member, row.key.latent_draw, row.weight, adaptive_outcomes=adaptive))
        choice = expanded.choices['stationary'][row.key, 'recheck']
        burden = adaptive['recheck'][1]
        choices.append({'opening': draw.draw, 'history': qualifier, 'signal': choice.signal,
                        'action': choice.action, 'driveHours': float(burden.drive),
                        'waitHours': float(burden.wait)})

    skeletons = dict(zip(('return', 'continue', 'recheck'), (home, drive, drive)))
    candidates = (*plans, *(replace(skeletons[name], id=name) for name in (*fixed, 'recheck')))
    candidates = tuple(replace(p, adaptive=True) if p.id in table.worlds.policies else p for p in candidates)
    decision = replay_decision(**dict(request, plans=candidates,
                               scenarios={'stationary': ReplayCase(tuple(scenario), {'fixture-member': 1}, domains=domain)}))
    return {'decision': decision, 'choices': choices, 'stopGap': None}


def _trip_v4_retained(settings):
    from fractions import Fraction as F
    from m4.wn3.expanded import ALIASES, ExpandedIndex
    from m4.wn3.trajectories import MEMBERS
    from .timeline_index import stamp
    from .v4_decision import NativeCloud, replay_decision
    from .v4_exposures import Window
    from .v4_paths import PathModel

    context = {'source': 'WeatherNext 3', 'anchors': list(ALIASES), 'status': 'unavailable'}
    try:
        with ExpandedIndex() as index:
            pin, = [row for row in index.snapshots() if row['available_leads'] == list(range(1, 361))]
            if tuple(cell['alias'] for cell in pin['cells']) != ALIASES:
                return context
            run, receipt, expires = map(stamp, (pin['run'], pin['receipt'], pin['expires']))
            event = Window(run + timedelta(hours=17), run + timedelta(hours=18))
            if receipt >= event.start or expires <= max(event.end, datetime.now(timezone.utc)):
                return context
            models = {
                'stationary': PathModel('stationary'), 'advected': PathModel('advected', 1, (F(1, 100), 0)),
                'advected-wide': PathModel('advected', 12, (F(1, 100), 0)),
                'strips': PathModel('strips', 1, (F(1, 100), 0)),
            }
            native = NativeCloud(index, tuple(cell['id'] for cell in pin['cells']), event,
                                 dict.fromkeys(MEMBERS, F(1, len(MEMBERS))), models, assume_cell_union=True)
            plans = _trip_v4_plans(event)
            real_trip = replace(plans[1], id='real-trip', access=None, adaptive=True)
            result = replay_decision(version=1, settings=settings, run=run, revision=pin['revision'],
                                     cutoff=receipt, event=event, plans=(*plans, real_trip), home='home', native=native)
            if result['support'].get('availability') or datetime.now(timezone.utc) >= expires:
                return context
            return dict(context, status='available', cutoff=receipt.isoformat(), run=run.isoformat(),
                        start=event.start.isoformat(), end=event.end.isoformat(),
                        expires=expires.isoformat(), members=len(MEMBERS), decision=result)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, sqlite3.Error):
        return context


def _trip_v4_replay(settings):
    from fractions import Fraction as F
    from .timeline_index import stamp
    from .v4_decision import ReplayCase, replay_decision
    from .v4_exposures import Window
    from .v4_margins import MassRange
    from .v4_worlds import WorldKey

    start = stamp('2027-01-11T01:00:00Z')
    cutoff = stamp('2027-01-11T00:00:00Z')
    run, revision = cutoff - timedelta(hours=1), 'synthetic-opening-v1'
    event = Window(start, start + timedelta(hours=1))
    plans = _trip_v4_plans(event)
    # This prescribed timing fixture is independent of the selected cloud-path hypotheses.
    demo_settings = dict(settings, assumptions={'pathModels': ['stationary']})
    worlds = tuple(_trip_v4_gap_worlds(event, cutoff, plans, demo_settings))
    late = WorldKey(f'{run.isoformat()}/{revision}', 'joint', 'fixture-member', 'late', 'absent')
    request = dict(version=1, settings=demo_settings, run=run, revision=revision,
                   cutoff=cutoff, event=event, home='home')

    def replay(lo, hi, sampling=None):
        case = ReplayCase(worlds, {'fixture-member': 1}, (MassRange((late,), lo, hi),), reversal_draw='late')
        return replay_decision(**request, plans=plans[:2], scenarios={'stationary': case}, sampling=sampling)

    def paired(result):
        return {(row['candidate'], row['rival']): row for row in result['comparisons']}

    lo, hi = F(3, 5), F(4, 5)
    sampling = _trip_v4_sampling(paired, lambda w: replay(w, w))
    return {
        'version': 1, 'opening': {'start': event.start.isoformat(), 'cutoff': cutoff.isoformat(),
                                  'lateBounds': [float(lo), float(hi)],
                                  'unknown': replay(0, 1), 'bounded': replay(lo, hi),
                                  'samplingControl': replay(lo, hi, sampling) if sampling is not None else None,
                                  'paths': {name: replay(w, w)['expected'] for name, w in (('early', 0), ('late', 1))}},
        'adaptive': _trip_v4_adaptive(worlds, plans, demo_settings, request),
        'retained': _trip_v4_retained(settings),
    }


def _trip_cloud_context():
    """Read one public-town provider sample without extending its time support."""
    from m4.cache import CAMPAIGN_CACHE, CacheError, Key
    from .cell_profile import _ImmutableDirectionReader
    from .range_cache import SOURCE, fingerprint

    missing = dict(status='unavailable', site='Whitbourne', valid=TRIP_CONTEXT_VALID,
                   cutoff=TRIP_CONTEXT_CUTOFF)
    try:
        version = fingerprint()
        if version[0] is None or version[1] is not None:
            return missing
        reader = _ImmutableDirectionReader(CAMPAIGN_CACHE)
        now = time.time()
        with reader.transaction() as db:
            keys = db.execute("""
                SELECT key FROM objects WHERE source=? AND valid=? AND receipt<=?
                AND json_extract(key, '$.member')='wn' AND json_extract(key, '$.field')='cloud'
                ORDER BY json_extract(key, '$.initialization') DESC, receipt DESC, key
            """, (SOURCE, TRIP_CONTEXT_VALID, TRIP_CONTEXT_CUTOFF)).fetchall()
            for (raw_key,) in keys:
                record = reader._get(db, Key(**json.loads(raw_key)), now, TRIP_CONTEXT_CUTOFF)
                if record is None:
                    continue
                frame = json.loads(record['payload'])
                parents = [reader._get(db, Key(**key), now, TRIP_CONTEXT_CUTOFF)
                           for key in frame['parentKeys']]
                if not parents or any(parent is None for parent in parents):
                    continue
                if (frame['valid'] != TRIP_CONTEXT_VALID or frame['units'] != '%'
                        or frame['source'] != 'WeatherNext 3' or frame['statistic'] != 'provider mean'
                        or frame['initialization'] != record['key']['initialization']
                        or datetime.fromisoformat(frame['receipt']) > datetime.fromisoformat(TRIP_CONTEXT_CUTOFF)
                        or frame['expires'] <= now):
                    continue
                cell_id = frame['sites']['whitbourne']
                cell = next(cell for cell in frame['cells'] if cell['index'] == cell_id)
                value = cell['value']
                if value is not None and (type(value) not in (int, float) or not 0 <= value <= 100):
                    return missing
                if fingerprint() != version:
                    return missing
                return dict(missing, status='masked' if value is None else 'available',
                            model=frame['source'], statistic=frame['statistic'], meaning='total cloud cover',
                            value=value, units=frame['units'], cellId=cell_id, lat=cell['lat'], lon=cell['lon'],
                            initialization=frame['initialization'], revision=record['key']['revision'],
                            release=record['key']['release'], receipt=frame['receipt'],
                            completeReceipt=record['receipt'], digest=record['digest'],
                            expires=min(frame['expires'], record['expires'], *(p['expires'] for p in parents)))
    except (OSError, ValueError, TypeError, KeyError, StopIteration, sqlite3.Error, CacheError):
        return missing
    return missing


RECHECK_FIXTURES = ROOT.parents[3] / 'docs/experiments/avalon-recheck'
RECHECK_HRDPS_PACKAGE = '73e0e457f4aa9f497cd4e3f749de454b17b6fc0346543a8c397181ff552c93a5'
RECHECK_HRDPS_VALID = '2026-12-23T01:00:00Z'
RECHECK_HRDPS_CUTOFF = '2026-12-22T10:14:37.210127Z'


def _recheck_histories():
    from copy import deepcopy
    from .recheck_history import replay_decision, utc, stamp

    fixture = json.loads((RECHECK_FIXTURES / 'histories/simulated.json').read_text())
    options = {k: fixture[k] for k in ('feeds', 'arrival', 'setup', 'end')}
    initial, recheck = fixture['cutoffs']
    records = fixture['records']
    late = deepcopy(records)
    receipt = '2027-01-10T21:06:00-03:30'
    late[1]['parentReceipts'][-1] = receipt
    departure = replay_decision(late, cutoff=initial, **options).history
    # The expiry case simulates a retention change at 21:00, after departure.
    expired = deepcopy(late)
    expired[0]['expires'] = '2027-01-10T21:00:00-03:30'
    early = deepcopy(records)
    early[1].update(issued='2027-01-10T20:31:00-03:30', published='2027-01-10T20:35:00-03:30',
                    receipt='2027-01-10T20:38:00-03:30',
                    parentReceipts=['2027-01-10T20:39:00-03:30'])
    if any(replay_decision(rows, cutoff=initial, **options).history != departure
           for rows in (records, early)):
        raise ValueError('Future receipt changed the departure history')
    home_recheck = '2027-01-10T20:40:00-03:30'
    cases = {}
    for name, rows in [('late', late), ('timely', records), ('expired', expired), ('early', early)]:
        result = replay_decision(rows, cutoff=recheck, **options)
        home_history = replay_decision(records if name == 'expired' else rows, cutoff=home_recheck, **options)
        cases[name] = dict(history=asdict(result.history), homeHistory=asdict(home_history.history),
                           exclusions=[asdict(row) for row in result.exclusions],
                           finalReceipt=utc(max(map(stamp, rows[1]['parentReceipts']))))
    return dict(departure=asdict(departure), cases=cases)


def _recheck_retained_cloud():
    """Qualify the original M3 walkthrough frame independently of Avalon layers."""
    try:
        from ..extensions.m3_packages import Reader, metadata, number, package, utc, SAFE_MISSING_REASONS
    except ImportError:
        from extensions.m3_packages import Reader, metadata, number, package, utc, SAFE_MISSING_REASONS

    class ImmutableReader(Reader):
        @contextmanager
        def _db(self):
            path = self.root / 'catalogue.sqlite3'
            if path.with_name(path.name + '-wal').exists():
                raise ValueError('Pending catalogue writes')
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
                yield db

    fixed = dict(validUtc=RECHECK_HRDPS_VALID, cutoffUtc=RECHECK_HRDPS_CUTOFF, source='HRDPS')
    try:
        p = package(ImmutableReader(), RECHECK_HRDPS_PACKAGE)
        provenance = metadata(p)
        m = p['manifest']
        if (provenance['synthetic'] or provenance['source'] != fixed['source']
                or provenance['field'] != 'cloud_total' or provenance['member'] != 'deterministic'
                or any(utc(provenance[k]) > utc(fixed['cutoffUtc']) for k in
                       ('issueUtc', 'releaseUtc', 'fullReceiptUtc') if provenance[k] is not None)):
            raise ValueError('Ineligible walkthrough package')
        frame = next(f for f in m['frames'] if f['validUtc'] == fixed['validUtc'])
        cells = json.loads(p['files'][frame['file']])
        samples = {}
        for site in ('stjohns', 'whitbourne'):
            matches = [c for c in cells if c['index'] == frame['sites'][site]]
            if len(matches) != 1:
                raise ValueError('Ambiguous native cell')
            c = matches[0]
            value = c['value']
            if (type(c['index']) is not int or c['index'] < 0
                    or not number(c['lat']) or not -90 <= c['lat'] <= 90
                    or not number(c['lon']) or not -180 <= c['lon'] <= 180
                    or (value is not None and (not number(value) or not 0 <= value <= 100))):
                raise ValueError('Invalid native cloud cell')
            reason = c.get('missingReason')
            samples[site] = dict(index=c['index'], lat=c['lat'], lon=c['lon'], value=value,
                                 masked=value is None, reason=None if value is not None else
                                 reason if isinstance(reason, str) and reason in SAFE_MISSING_REASONS
                                 else 'masked_cell')
        return dict(fixed, **{k: v for k, v in provenance.items() if k != 'source'},
                    status='available', attribution='Environment and Climate Change Canada',
                    expiresUtc=m.get('expires_at'), originalSha256=frame['sha256'], samples=samples)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, StopIteration):
        return dict(fixed, status='unavailable', reason='Walkthrough package missing, expired or invalid')


def _evidence_id(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _method_replay(snapshot, scenario, site, target, rows):
    for row in rows:
        for method in row['methods']:
            method['key'] = dict(snapshot=snapshot, scenario=scenario, site=site, target=target,
                                 instrument=method['method'], start_utc=row['valid_utc'],
                                 end_utc=method.pop('end_utc', row['valid_utc']))
    return dict(version='avalon-directional-replay/v1', snapshot=snapshot, scenario=scenario,
                site=site, target=target, rows=rows)


def _synthetic_direction_replay(scenario):
    from .event_geometry import PUBLIC_SITES, stamp, utc
    from .geometry import AIRLESS, horizon_trace
    from .observing_methods import (Background, Bounds, ExposureSegment, RADIANCE_UNIT, Sample,
                                    evaluate_camera, evaluate_telescope, evaluate_visual)
    from .path_extinction import PathIdentity, integrate_path
    from .ray_geometry import Cell, Layer, trace_ray

    fixture = json.loads(DIRECTION_FIXTURE.read_text())
    site = PUBLIC_SITES[fixture['site']]
    target = fixture['target']
    cells = tuple(Cell(c['cell_id'], tuple(tuple(x) for x in c['corners_deg']),
                       tuple(Layer(*layer) for layer in c['layers'])) for c in fixture['cells'])
    coefficient = fixture['bank_extinction_per_km']
    timing = {key: fixture[key] for key in
              ('release_utc', 'receipt_utc', 'complete_receipt_utc', 'cutoff_utc')}
    if scenario == 'late-receipt':
        timing['complete_receipt_utc'] = fixture['late_receipt_utc']
    rows = []
    optics = fixture['optics']
    band = optics['band']
    sky = Bounds(optics['background_radiance'], optics['background_radiance'])
    target_radiance = Bounds(optics['target_excess_radiance'], optics['target_excess_radiance'])
    target_rate = Bounds(optics['target_electrons_per_second'], optics['target_electrons_per_second'])
    for point in fixture['positions']:
        valid = point['valid_utc']
        start = utc(valid)
        effective_cutoff = min(start, utc(timing['cutoff_utc']))
        qualified = all(utc(timing[key]) <= effective_cutoff
                        for key in ('release_utc', 'receipt_utc', 'complete_receipt_utc'))
        position = dict(point, site=site.id, convention=AIRLESS, source='Synthetic Jupiter direction')
        terrain = horizon_trace(site, target, valid, position, {
            'site': asdict(site), 'valid_utc': valid, 'bearing_deg': point['azimuth_deg'],
            'convention': AIRLESS, 'bounds_deg': fixture['horizon_bounds_deg'],
            'gaps': [], 'source': 'Synthetic terrain',
        })
        identity = PathIdentity(site.id, start, scenario)

        def sightline(altitude):
            segments = trace_ray(lat_deg=site.latitude_deg, lon_deg=site.longitude_deg,
                                 observer_height_m=site.height_m, azimuth_deg=point['azimuth_deg'],
                                 elevation_deg=altitude, ceiling_m=fixture['ceiling_m'],
                                 radius_m=fixture['radius_m'], cells=cells)
            if not qualified:
                segments = tuple(replace(segment, cloud_layers=(), unknown_layers=(), grid_gap='after_cutoff')
                                 for segment in segments)
            elif scenario == 'masked-bank':
                segments = tuple(replace(segment, cloud_layers=(), unknown_layers=(), grid_gap='masked_cell')
                                 if segment.cell_id == 'bank' else segment for segment in segments)
            return integrate_path(identity, segments, {('bank', 'low'): coefficient})

        path = sightline(point['altitude_deg'])
        zenith = sightline(90)
        sample = Sample(path, terrain['status'] == 'clear', band,
                        (Background('sky', 'sky', band, RADIANCE_UNIT, sky),),
                        target_excess_radiance=target_radiance,
                        unattenuated_target_electrons_per_second=target_rate)
        mid = start + timedelta(seconds=optics['support_seconds'])
        end = start + timedelta(seconds=optics['exposure_seconds'])
        exposure = (ExposureSegment(start, mid, sample), ExposureSegment(mid, end, None))
        traces = (
            evaluate_visual(sample, min_contrast=optics['min_contrast']),
            evaluate_camera(identity, end, exposure, band=band,
                            max_support_seconds=optics['support_seconds'],
                            detector_response=optics['detector_response'],
                            min_signal_electrons=optics['min_signal_electrons'],
                            max_charge_electrons=optics['max_charge_electrons']),
            evaluate_telescope(sample, min_contrast=optics['min_contrast'],
                               max_blur_arcsec=optics['max_blur_arcsec']),
        )
        methods = [asdict(trace) for trace in traces]
        methods[1]['end_utc'] = stamp(end)
        rows.append(dict(valid_utc=valid, horizon=terrain, path=asdict(path), zenith=asdict(zenith),
                         methods=methods, cloud_context=None,
                         weather=dict(timing, model=fixture['model'], valid_utc=valid,
                                      effective_cutoff_utc=stamp(effective_cutoff),
                                      eligibility='available' if qualified else 'after_cutoff'),
                         loss_accounting='Direct cloud transmission already applied in method checks'))
    result = _method_replay(_evidence_id(fixture), scenario, site.id, target, rows)
    units = dict(slant_distance='m', altitude='deg', optical_depth='1', transmission='1',
                 extinction='km^-1')
    return dict(result, evidence_kind='simulation', units=units, declared_optics=optics,
                synthetic_grid=dict(radius_m=fixture['radius_m'], ceiling_m=fixture['ceiling_m'],
                                    cells=fixture['cells'], extinction_per_km={'bank/low': coefficient}))


def _retained_direction_replay():
    from .cell_profile import directional_profile
    from .event_geometry import EventSpec, PUBLIC_SITES, stamp, utc

    site, target = PUBLIC_SITES['whitbourne'], 'jupiter'
    valid, cutoff = '2026-12-23T06:00:00Z', '2026-12-23T01:00:00Z'
    context = directional_profile(EventSpec(target, site, cutoff, valid, valid), valid, 'reference')
    cloud = context['cloud']
    evidence = cloud['evidence'] or {}
    receipts = [evidence[key] for key in ('receipt', 'recordReceipt') if evidence.get(key)]
    complete_receipt = stamp(max(map(utc, receipts))) if evidence.get('recordReceipt') else None
    weather = dict(valid_utc=valid, model=cloud['model'], release_utc=evidence.get('release'),
                   receipt_utc=evidence.get('receipt'), complete_receipt_utc=complete_receipt,
                   cutoff_utc=cutoff, effective_cutoff_utc=context['effective_weather_cutoff_utc'],
                   eligibility=cloud['status'])
    gap = 'retained_directional_inputs_unavailable'
    row = dict(valid_utc=valid, horizon=context['horizon'], path=None, zenith=None,
               cloud_context=cloud, weather=weather, loss_accounting=None,
               support_gaps=['qualified_replay_position', 'qualified_terrain', 'cloud_layer_bounds',
                             'extinction', 'band_matched_background', 'exposure_continuity', 'seeing'],
               methods=[dict(method=method, status='unknown', limiting_reason=gap, checks=[])
                        for method in DIRECTION_METHODS])
    snapshot = _evidence_id(dict(position=context['horizon']['position'], cloud=cloud))
    result = _method_replay(snapshot, 'retained', site.id, target, [row])
    return dict(result, evidence_kind='retained-context',
                units=dict(surface_distance='m', total_cloud='%'))


SCENARIO_FIXTURES = ROOT.parents[3] / 'docs/experiments'
SCENARIO_CASES = ('baseline', 'summary', 'retained')
SCENARIO_POINTS = ('stjohns', 'whitbourne')
SCENARIO_FIELD = dict(meaning='cloud_cover', layer='total', units='1',
                      cadenceSeconds=3600, timeSupport='instant')
RETAINED_SCENARIO_CUTOFF = '2026-12-22T23:33:00Z'
RETAINED_SCENARIO_WINDOW = [f'2026-12-23T0{hour}:00:00Z' for hour in (1, 2, 3)]
SCENARIO_MODELS = {'wn3': 'WeatherNext 3', 'hrdps': 'HRDPS'}


def _scenario_run(source, revision, initialization, records, field, *, parents=()):
    """Record and parent eligibility will be checked again by build_manifest."""
    from .timeline_index import stamp, utc

    return dict(source=source, model=SCENARIO_MODELS[source], revision=revision,
                initialization=initialization,
                published=max((r['key']['release'] for r in records if r['key']['release']),
                              key=stamp, default=None),
                receipt=utc(max(stamp(r['receipt']) for r in records)),
                expires=utc(datetime.fromtimestamp(min(r['expires'] for r in records), timezone.utc)),
                ready=True, receiptVerified=True, fields=[field],
                parents=[dict(id=r['digest'], receipt=r['receipt'],
                              expires=utc(datetime.fromtimestamp(r['expires'], timezone.utc)),
                              receiptVerified=True) for r in [*records, *parents]])


def _scenario_field(statistic, tracks, grid, cells, steps, *, units):
    return dict(SCENARIO_FIELD, units=units, statistic=statistic, trackIds=tracks, gridVersion=grid,
                locations={point: dict(status='located', gridVersion=grid, cellId=cell['index'],
                                       center=[cell['lon'], cell['lat']]) for point, cell in cells.items()},
                steps=steps)


def _scenario_step(valid, samples):
    return dict(interval=[valid, valid], samples=samples)


def _synthetic_scenario_inputs(fixture, case):
    from .timeline_index import stamp, utc

    baseline = json.loads((SCENARIO_FIXTURES / 'm3/members/fixture.json').read_text())
    package = baseline['packages'][0]
    initialization = package['identity']['run']
    receipt = package['manifest']['complete_receipt_at']
    issued = package['manifest']['issued_at']
    times = [utc(stamp(initialization) + timedelta(hours=h)) for h in baseline['leads']]
    clock = '2030-01-01T05:00:00Z'
    mask = fixture['inland_mask']
    values = fixture['cloud_fraction_by_track_in_lead_order']
    sources = [('wn3', 'member', ['a', 'b']), ('hrdps', 'deterministic', ['deterministic'])]
    if case == 'summary':
        values = {'mean': [(a + b) / 2 for a, b in zip(values['a'], values['b'])]}
        sources = [('wn3', 'ensemble_mean', ['mean'])]
    sites = {'stjohns': baseline['sites']['st_johns'], 'whitbourne': baseline['sites']['whitbourne']}
    cells = {point: dict(index=i, lat=lat, lon=lon)
             for i, (point, (lat, lon)) in enumerate(sites.items())}
    catalogue = []
    for source, statistic, tracks in sources:
        grid = f'synthetic-{source}'
        steps = [
            _scenario_step(valid, {
                point: {
                    track: dict(value=values[track][i - 1], mask=mask['reason'] if
                                (point, track, i) == (mask['point'], mask['track'], mask['lead']) else None)
                    for track in tracks}
                for point in SCENARIO_POINTS})
            for i, valid in enumerate(times, 1)]
        record = dict(key={'release': issued}, receipt=receipt, digest=f'synthetic-{source}-record',
                      expires=stamp('2030-01-02T00:00:00Z').timestamp())
        catalogue.append(_scenario_run(source, package['identity']['revision'], initialization,
                                       [record], _scenario_field(statistic, tracks, grid, cells, steps, units='1')))
    return catalogue, times, baseline['decision'], clock


def _scenario_cells(cells, ids):
    selected = {}
    for point, index in ids.items():
        matches = [cell for cell in cells if cell['index'] == index]
        if len(matches) != 1:
            raise ValueError('Missing or ambiguous public-town cell')
        cell, = matches
        if any(type(cell[k]) not in (int, float) or not -limit <= cell[k] <= limit
               for k, limit in [('lat', 90), ('lon', 180)]):
            raise ValueError('Invalid public-town grid centre')
        selected[point] = cell
    return selected


def _cloud_sample(value, units):
    if value is None:
        return dict(value=None, mask='native_cell_unavailable')
    if type(value) not in (int, float) or not 0 <= value <= (100 if units == '%' else 1):
        raise ValueError('Invalid total cloud sample')
    return dict(value=value, mask=None)


def _retained_wn3_scenario(reader):
    from .timeline_index import stamp, utc
    from m4.cache import Key

    rows = reader.catalogue(source='wn3-display-461')
    if len(rows) != 1:
        raise ValueError('Missing or ambiguous WeatherNext projection')
    record = reader.get(Key(**rows[0]['key']))
    if record is None:
        raise ValueError('WeatherNext projection expired or unavailable at cutoff')
    data = json.loads(record['payload'])
    key = record['key']
    if (key['revision'], key['geometry'], key['member'], key['region']) != ('native-v1', 'grid', 'all', 'avalon'):
        raise ValueError('Unexpected WeatherNext projection identity')
    parents_by_digest = {r['digest']: r for r in reader.catalogue(source='wn3-native-460')}
    digests = data['digests']
    if not digests or len(set(digests)) != len(digests):
        raise ValueError('Invalid WeatherNext parent roster')
    parents = [reader.get(Key(**parents_by_digest[digest]['key'])) for digest in digests]
    if any(r is None or r['digest'] != digest for r, digest in zip(parents, digests)):
        raise ValueError('WeatherNext native parents expired, changed or unavailable at cutoff')
    init = stamp(key['initialization'])
    if stamp(data['initialization']) != init or data['members'] != list(range(64)) or data['leads'] != [25, 26, 27]:
        raise ValueError('Unexpected WeatherNext run, member roster or cadence')
    if (data['release'] != key['release'] or type(data['expires']) not in (float, int)
            or not math.isfinite(data['expires']) or data['expires'] <= reader.clock
            or stamp(data['receipt']) != max(stamp(r['receipt']) for r in parents)):
        raise ValueError('Inconsistent WeatherNext release or parent eligibility')
    record = dict(record, expires=min(record['expires'], data['expires']))
    tracks = [f'member-{m}' for m in data['members']]
    times = [utc(init + timedelta(hours=lead)) for lead in data['leads']]
    cells = _scenario_cells(data['cells'], dict(stjohns=252, whitbourne=295))
    cloud = data['fields']['total_cloud_cover']
    if len(cloud) != 64 or any(len(m) != 3 or any(len(h) != 546 for h in m) for m in cloud):
        raise ValueError('Unexpected WeatherNext native field shape')
    steps = [_scenario_step(valid, {
        point: {track: _cloud_sample(member[i][cell['index']], '1')
                for track, member in zip(tracks, cloud)}
        for point, cell in cells.items()}) for i, valid in enumerate(times)]
    field = _scenario_field('member', tracks, 'wn3-res-0p1-avalon-crop', cells, steps, units='1')
    return _scenario_run('wn3', record['digest'], key['initialization'], [record], field, parents=parents)


def _retained_hrdps_scenario(reader):
    from . import hr_full
    from m4.cache import Key

    steps, records, parents = [], [], []
    registered = None
    ids = dict(stjohns=2552475, whitbourne=2494042)
    digests = []
    for lead, valid in zip((7, 8, 9), RETAINED_SCENARIO_WINDOW):
        frame = hr_full.grid_at('cloud', valid, reader=reader)
        if frame is None or 'why' in frame:
            continue
        if (frame['units'] != '%' or frame['sites'] != ids or frame['statistic'] != 'deterministic'
                or frame['revision'] != '1' or frame['expires'] <= reader.clock):
            raise ValueError('Unexpected HRDPS field, revision or registration')
        cells = _scenario_cells(frame['cells'], ids)
        position = {point: {k: cell[k] for k in ('index', 'lat', 'lon')} for point, cell in cells.items()}
        if registered is not None and registered != position:
            raise ValueError('HRDPS grid centres changed within the run')
        registered = position
        steps.append(_scenario_step(valid, {
            point: {'deterministic': _cloud_sample(cell['value'], '%')} for point, cell in cells.items()}))
        keys = [hr_full.key('cloud', lead, hr_full.SOURCE), *(Key(**k) for k in frame['parentKeys'])]
        expected = [frame['digest'], *frame['parentDigests']]
        digests.extend(expected)
        for index, (key, digest) in enumerate(zip(keys, expected)):
            record = reader.get(key)
            if record is None or record['digest'] != digest:
                raise ValueError('HRDPS frame parent expired or changed')
            (parents if index else records).append(record)
    if not records:
        raise ValueError('No qualified B04 total-cloud frames at cutoff')
    # The fixed B04 run uses source revision 1 across its leads. Pin its
    # ordered projection and native parent digests as one comparison revision.
    revision = _evidence_id(digests)
    return _scenario_run('hrdps', revision, hr_full.RUN.isoformat(), records, _scenario_field(
        'deterministic', ['deterministic'], 'hrdps-continental-rotated-ll', registered, steps, units='%'), parents=parents)


def _retained_scenario_inputs(now):
    from m4.aurora import Reader
    from m4.cache import CAMPAIGN_CACHE

    class ImmutableCutoffReader(Reader):
        clock = now.timestamp()

        @contextmanager
        def transaction(self):
            with closing(sqlite3.connect(self.path.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
                db.execute('PRAGMA query_only=ON')
                yield db

        def get(self, key):
            return super().get(key, now=self.clock, cutoff=RETAINED_SCENARIO_CUTOFF)

    catalogue, reasons = [], {}
    reader = ImmutableCutoffReader(CAMPAIGN_CACHE)
    for source, read in [('wn3', _retained_wn3_scenario), ('hrdps', _retained_hrdps_scenario)]:
        try:
            catalogue.append(read(reader))
        except (OSError, sqlite3.Error, RuntimeError, ValueError, KeyError, IndexError, TypeError, OverflowError):
            reasons[source] = 'Missing, expired, invalid, or unavailable by the historical cutoff.'
    return catalogue, reasons


def _weather_scenario(case):
    from .scenario_inputs import build_manifest
    from .scenario_paths import build_paths
    from .timeline_index import stamp, utc

    fixture = json.loads((SCENARIO_FIXTURES / 'avalon/weather-scenarios/mixture/synthetic-cloud.json').read_text())
    reasons = {}
    if case == 'retained':
        now = datetime.now(timezone.utc)
        if now < stamp(RETAINED_SCENARIO_CUTOFF):
            raise HTTPException(409, 'Replay cutoff is later than the local cache clock')
        catalogue, reasons = _retained_scenario_inputs(now)
        times, cutoff, clock = RETAINED_SCENARIO_WINDOW, RETAINED_SCENARIO_CUTOFF, utc(now)
    else:
        catalogue, times, cutoff, clock = _synthetic_scenario_inputs(fixture, case)

    manifest = build_manifest(catalogue, sources=list(SCENARIO_MODELS), field=SCENARIO_FIELD,
                              points=SCENARIO_POINTS, valid_times=times, cutoff=cutoff, now=clock,
                              evidence='retained' if case == 'retained' else 'synthetic')
    paths = build_paths(manifest, assignments=fixture['assignments'], clear_at_or_below=fixture['clear_at_or_below'])
    for path in paths['paths']:
        # Family/weight are calculation assumptions and are excluded from identity.
        path['scenarioId'] = _evidence_id({k: v for k, v in path['identity'].items() if k != 'family'})
    if case == 'summary':
        reasons.update(wn3='Only the ensemble mean is supplied. Member identity and paths cannot be recovered.',
                       hrdps='No deterministic source was supplied for this simulation.')
    return dict(version='avalon-weather-scenarios/v1', case=case, manifest=manifest, calculation=paths,
                modelLabels=SCENARIO_MODELS, assumptions=fixture['assignments'], sourceReasons=reasons,
                sourceRequests=0)



POINT_EVIDENCE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
POINT_EVIDENCE_LIMIT = 1024 * 1024


def _bounded_evidence_read(path):
    with path.open('rb') as file:
        body = file.read(POINT_EVIDENCE_LIMIT + 1)
    if not body or len(body) > POINT_EVIDENCE_LIMIT:
        raise ValueError('Invalid point evidence file size')
    return body


def _point_evidence_pack():
    directory = os.environ.get('AVALON_POINT_EVIDENCE_DIR')
    if not directory:
        raise ValueError('Point evidence pack unavailable')
    folder = Path(directory).resolve()
    data = json.loads(_bounded_evidence_read(folder / 'manifest.json'))
    if data['version'] != 1 or not isinstance(data['tiles'], list) or len(data['tiles']) > 4096:
        raise ValueError('Invalid point evidence manifest')
    now = time.time()
    entries = {}
    for row in data['tiles']:
        tile_id = row['id']
        digest = row['sha256']
        expires = row['expires']
        if (not POINT_EVIDENCE_ID.fullmatch(tile_id) or tile_id in entries
                or not re.fullmatch(r'[0-9a-f]{64}', digest)
                or type(expires) not in (float, int) or not math.isfinite(expires)):
            raise ValueError('Invalid point evidence index')
        entries[tile_id] = row
    return folder, {key: row for key, row in entries.items() if row['expires'] > now}

def register(app):
    def guard(request):
        if request.url.hostname not in ('127.0.0.1','localhost','::1','testserver') or request.headers.get('sec-fetch-site')=='cross-site':raise HTTPException(403)
    @app.get('/avalon')
    def page(request:Request):
        guard(request)
        return FileResponse(ROOT/'index.html',headers=HEADERS)
    @app.get('/device_location.js')
    @app.get('/device_location.css')
    @app.get('/plan_binding.css')
    @app.get('/map_picker.js')
    @app.get('/profile_ui.js')
    @app.get('/profile_ui.css')
    @app.get('/plan_entry.css')
    @app.get('/site_alternatives.css')
    @app.get('/event_timeline_bridge.css')
    @app.get('/trip_decision_view.css')
    @app.get('/plan_persistence.css')
    @app.get('/nl_sync_island.css')
    @app.get('/map_archive.js')
    def asset(request:Request):
        guard(request)
        return FileResponse(ROOT/request.url.path[1:],headers=HEADERS)
    @app.get('/overlay/{name}')
    def overlay(request:Request,name:str):
        guard(request)
        if name not in {f'{part}.{ext}' for part in ('shell','layers','timeline','focus') for ext in ('css','js')}:raise HTTPException(404)
        return FileResponse(ROOT/'overlay'/name,headers=HEADERS)
    @app.get('/map.json')
    @app.get('/satellite.json')
    @app.get('/satellite.png')
    def basemap(request:Request):
        guard(request)
        directory=os.environ.get('WEATHER_BASEMAP_DIR') or str(Path.home()/'.local/share/advancedWeather/basemaps')
        if not directory:raise HTTPException(404)
        try:
            folder=Path(directory);name=request.url.path[1:]
            manifest=json.loads((folder/'manifest.json').read_text());body=(folder/name).read_bytes()
            expiry=manifest['expires']
            if not isinstance(expiry,(int,float)) or not math.isfinite(expiry) or expiry<=time.time() or hashlib.sha256(body).hexdigest()!=manifest['files'][name]:raise ValueError()
        except (OSError,ValueError,KeyError,TypeError):raise HTTPException(404)
        return Response(body,media_type='image/png' if name.endswith('.png') else 'application/json',headers=HEADERS)
    @app.get('/point_selection.mjs')
    def point_selection(request:Request):
        guard(request)
        return FileResponse(ROOT/'point_selection.mjs',media_type='text/javascript',headers=HEADERS)

    @app.get('/reachability.mjs')
    @app.get('/trip_windows.mjs')
    @app.get('/timed_paths.mjs')
    @app.get('/site_access.mjs')
    def reachability_asset(request: Request):
        guard(request)
        return FileResponse(ROOT / request.url.path[1:], media_type='text/javascript', headers=HEADERS)

    @app.get('/recheck_view.mjs')
    @app.get('/recheck_routes.mjs')
    @app.get('/recheck_policy.mjs')
    @app.get('/v4_trip.mjs')
    @app.get('/v4_settings.mjs')
    @app.get('/observing_plan.mjs')
    @app.get('/plan_binding.mjs')
    @app.get('/plan_entry.mjs')
    @app.get('/site_alternatives.mjs')
    @app.get('/event_timeline_bridge.mjs')
    @app.get('/trip_decision_view.mjs')
    @app.get('/plan_persistence.mjs')
    @app.get('/nl_sync_island.mjs')
    @app.get('/trip_view.mjs')
    @app.get('/trip_options.mjs')
    @app.get('/trip_limits.mjs')
    @app.get('/trip_quality.mjs')
    @app.get('/trip_ranking.mjs')
    def trip_asset(request: Request):
        guard(request)
        return FileResponse(ROOT / request.url.path[1:], media_type='text/javascript', headers=HEADERS)

    @app.get('/avalon/trip-preferences')
    def trip_preferences(request: Request):
        guard(request)
        if request.client is None or request.client.host not in ('127.0.0.1', '::1', 'testclient'):
            raise HTTPException(403)
        if request.query_params or request.headers.get('origin', str(request.base_url).rstrip('/')) != str(request.base_url).rstrip('/'):
            raise HTTPException(400, 'Unexpected trip replay inputs')
        try:
            fixture = json.loads(TRIP_FIXTURE.read_text())
            fixture['snapshotId'] = _evidence_id(fixture)
        except (OSError, ValueError, TypeError):
            return JSONResponse({'why': 'Trip preference replay unavailable'}, status_code=503, headers=HEADERS)
        return JSONResponse(dict(fixture, retainedCloud=_trip_cloud_context()), headers=HEADERS)

    @app.get('/avalon/recheck')
    def recheck(request: Request):
        guard(request)
        if request.client is None or request.client.host not in ('127.0.0.1', '::1', 'testclient'):
            raise HTTPException(403)
        if request.query_params or request.headers.get('origin', str(request.base_url).rstrip('/')) != str(request.base_url).rstrip('/'):
            raise HTTPException(400, 'Unexpected recheck replay inputs')
        try:
            routes = json.loads((RECHECK_FIXTURES / 'alternatives/fixture.json').read_text())
            access = json.loads((REACHABILITY_FIXTURES / 'access/simulated-access.json').read_text())['document']
            histories = _recheck_histories()
        except (OSError, ValueError, KeyError, TypeError):
            return JSONResponse({'why': 'Trip recheck replay unavailable'}, status_code=503, headers=HEADERS)
        return JSONResponse(dict(version='avalon-recheck/v1', routes=routes, access=access,
                                 histories=histories, retainedCloud=_recheck_retained_cloud()), headers=HEADERS)

    @app.get('/avalon/reachability')
    def reachability(request: Request):
        guard(request)
        if request.client is None or request.client.host not in ('127.0.0.1', '::1', 'testclient'):
            raise HTTPException(403)
        if request.query_params or request.headers.get('origin', str(request.base_url).rstrip('/')) != str(request.base_url).rstrip('/'):
            raise HTTPException(400, 'Unexpected reachability inputs')
        # Only fixed public evidence enters the route. Matching endpoints happens in Avalon.
        towns = {"St. John's": 'stjohns', 'Whitbourne': 'whitbourne'}
        try:
            windows = json.loads((REACHABILITY_FIXTURES / 'windows/fixture.json').read_text())
            access = json.loads((REACHABILITY_FIXTURES / 'access/simulated-access.json').read_text())['document']
            road = json.loads(ROAD_REFERENCE.read_text())
            for leg in road['legs']:
                origin, destination = towns[leg['origin']], towns[leg['destination']]
                leg.update({'id': f'738:{origin}:{destination}', 'from': origin, 'to': destination})
        except (OSError, ValueError, KeyError, TypeError):
            return JSONResponse({'why': 'Public reachability replay is unavailable'},
                                status_code=503, headers=HEADERS)
        return JSONResponse(dict(version='avalon-reachability/v1', windows=windows, access=access, road=road),
                            headers=HEADERS)

    @app.get('/point_inspector.mjs')
    @app.get('/point_evidence.mjs')
    @app.get('/terrain_samples.mjs')
    @app.get('/satellite_samples.mjs')
    @app.get('/lighting_samples.mjs')
    def point_evidence_asset(request: Request):
        guard(request)
        return FileResponse(ROOT / request.url.path[1:], media_type='text/javascript', headers=HEADERS)

    @app.get('/avalon/point-evidence/manifest')
    @app.get('/avalon/point-evidence/tile/{tile_id}')
    def point_evidence_file(request: Request, tile_id: str | None = None):
        guard(request)
        if request.url.query or (tile_id is not None and not POINT_EVIDENCE_ID.fullmatch(tile_id)):
            raise HTTPException(404)
        try:
            folder, entries = _point_evidence_pack()
            if tile_id is None:
                fields = ('id', 'product', 'edition', 'snapshot', 'footprint', 'sha256')
                tiles = [{field: row[field] for field in fields} for row in entries.values()]
                return JSONResponse(dict(version=1, tiles=tiles), headers=HEADERS)
            key = entries[tile_id]
            path = folder / (tile_id + '.json')
            if path.is_symlink():
                raise ValueError('Unexpected tile path')
            body = _bounded_evidence_read(path)
            if hashlib.sha256(body).hexdigest() != key['sha256'] or key['expires'] <= time.time():
                raise ValueError('Point evidence tile unavailable')
            return Response(body, media_type='application/json', headers=HEADERS)
        except (OSError, ValueError, KeyError, TypeError):
            raise HTTPException(404, 'Local point evidence unavailable')

    @app.get('/event_inspector.mjs')
    def event_inspector(request: Request):
        guard(request)
        return FileResponse(ROOT/'event_inspector.mjs', media_type='text/javascript', headers=HEADERS)

    @app.get('/avalon/events')
    def event_catalogue(request: Request):
        guard(request)
        from .event_catalogue import event_record

        parameters = request.query_params.multi_items()
        values = dict(parameters)
        required = {'site', 'event', 'evidence', 'selected', 'cutoff'}
        if (len(parameters) != len(values) or not required <= values.keys()
                or values.keys() - required - {'setup'}
                or any(not value or len(value) > 48 for value in values.values())):
            raise HTTPException(400, 'Invalid event request')
        try:
            result = event_record(values['site'], values['event'], values['evidence'],
                                  values['selected'], values['cutoff'], values.get('setup'))
        except (KeyError, ValueError, OverflowError):
            raise HTTPException(400, 'Invalid event request')
        return JSONResponse(result, headers=HEADERS)

    @app.get('/avalon/events/query')
    def event_index_get(request: Request):
        guard(request)
        origin = str(request.base_url).rstrip('/')
        if request.headers.get('origin', origin) != origin:
            raise HTTPException(403)
        from .event_index import EventIndexError, default_event_index, validate_query_payload

        multi_keys = {'category', 'categories', 'site_ids', 'evidence_kinds'}
        raw_payload = {}
        for key, value in request.query_params.multi_items():
            if len(value) > 256:
                return JSONResponse(
                    {'status': 'invalid', 'code': 'invalid_length', 'message': 'Query parameter exceeds length limit.'},
                    status_code=400, headers=HEADERS,
                )
            if key in multi_keys:
                raw_payload.setdefault(key, []).append(value)
            elif key in raw_payload:
                return JSONResponse(
                    {'status': 'invalid', 'code': 'duplicate_parameter', 'message': f"Duplicate parameter '{key}'."},
                    status_code=400, headers=HEADERS,
                )
            else:
                raw_payload[key] = value
        try:
            query = validate_query_payload(raw_payload)
            index = getattr(request.app.state, 'event_index', None) or default_event_index()
            result = index.query(query)
        except EventIndexError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )
        return JSONResponse(result, headers=HEADERS)

    @app.post('/avalon/events/query')
    async def event_index_post(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid event query request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate event query key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 8192:
                raise HTTPException(413, 'Event query request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse(
                {'status': 'invalid', 'code': 'malformed_json',
                 'message': 'Event query body must be valid JSON with unique keys.'},
                status_code=400, headers=HEADERS,
            )
        from .event_index import EventIndexError, default_event_index, validate_query_payload
        try:
            query = validate_query_payload(payload)
            index = getattr(request.app.state, 'event_index', None) or default_event_index()
            result = index.query(query)
        except EventIndexError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )
        return JSONResponse(result, headers=HEADERS)

    @app.get('/sky_view.mjs')
    def sky_view(request: Request):
        guard(request)
        return FileResponse(ROOT/'sky_view.mjs', media_type='text/javascript', headers=HEADERS)
    @app.get('/avalon/sky')
    def sky_track(request: Request, site: str, target: str, selected: str, cutoff: str,
                  start: str, end: str, mode: str, setup: str | None = None):
        guard(request)
        from .event_geometry import EventSpec, PUBLIC_SITES, sky_track as track, stamp, utc
        parameters = request.query_params.multi_items()
        if (len(parameters) != len(dict(parameters))
                or set(dict(parameters)) - {'site', 'target', 'selected', 'cutoff', 'start', 'end', 'mode', 'setup'}
                or any(len(value) > 48 for _, value in parameters)):
            raise HTTPException(400, 'Invalid sky request')
        try:
            spec = EventSpec(target, PUBLIC_SITES[site], stamp(utc(cutoff)), stamp(utc(start)),
                             stamp(utc(end)), stamp(utc(setup)) if setup is not None else None)
            result = track(spec, selected, mode)
        except (KeyError, ValueError, OverflowError):
            raise HTTPException(400, 'Invalid sky request')
        return JSONResponse(result, headers=HEADERS)
    @app.get('/direction_panel.mjs')
    def direction_panel(request: Request):
        guard(request)
        return FileResponse(ROOT/'direction_panel.mjs', media_type='text/javascript', headers=HEADERS)

    @app.get('/avalon/direction')
    def direction(request: Request, site: str, target: str, selected: str, cutoff: str,
                  mode: str, setup: str | None = None):
        guard(request)
        from .cell_profile import directional_profile
        from .event_geometry import EventSpec, PUBLIC_SITES, stamp, utc

        parameters = request.query_params.multi_items()
        if (len(parameters) != len(dict(parameters))
                or set(dict(parameters)) - {'site', 'target', 'selected', 'cutoff', 'mode', 'setup'}
                or any(len(value) > 48 for _, value in parameters)):
            raise HTTPException(400, 'Invalid direction request')
        try:
            valid = stamp(utc(selected))
            spec = EventSpec(target, PUBLIC_SITES[site], stamp(utc(cutoff)), valid, valid,
                             stamp(utc(setup)) if setup else None)
            result = directional_profile(spec, valid, mode)
        except (KeyError, ValueError, OverflowError):
            raise HTTPException(400, 'Invalid direction request')
        return JSONResponse(result, headers=HEADERS)

    @app.get('/scenario_view.mjs')
    def scenario_view(request: Request):
        guard(request)
        return FileResponse(ROOT/'scenario_view.mjs', media_type='text/javascript', headers=HEADERS)

    @app.get('/avalon/weather-scenarios')
    def weather_scenarios(request: Request, case: str):
        private_replay(request, allow_query=True)
        if request.query_params.multi_items() != [('case', case)] or case not in SCENARIO_CASES:
            raise HTTPException(400, 'Invalid weather scenario request')
        return JSONResponse(_weather_scenario(case), headers=HEADERS)

    @app.get('/avalon/directional-replay')
    def directional_replay(request: Request, scenario: str):
        guard(request)
        if (request.query_params.multi_items() != [('scenario', scenario)]
                or scenario not in DIRECTION_SCENARIOS):
            raise HTTPException(400, 'Invalid directional replay request')
        result = (_retained_direction_replay() if scenario == 'retained'
                  else _synthetic_direction_replay(scenario))
        return JSONResponse(jsonable_encoder(result), headers=HEADERS)

    @app.get('/geometry/{version}')
    def geometry(request:Request,version:str):
        guard(request)
        if request.query_params:raise HTTPException(404)
        from .geometry import geometry_at
        with LOCK:
            result=geometry_at(version)
        if result is None:raise HTTPException(404)
        return JSONResponse(result,headers=HEADERS)
    def map_archive(request: Request):
        guard(request)
        reader = getattr(request.app.state, 'map_archive', None)
        if reader is None:
            from .map_archive import MapArchive
            reader = request.app.state.map_archive = MapArchive()
        return reader

    @app.get('/avalon/map/catalogue')
    def map_catalogue(request: Request):
        return JSONResponse(map_archive(request).catalogue(), headers=HEADERS)

    @app.get('/avalon/map/revision')
    def map_revision(request: Request):
        return JSONResponse({'revision': map_archive(request).revision()}, headers=HEADERS)

    @app.get('/avalon/map/frame')
    def map_frame(request: Request, model: str = '', field: str = '', valid: str = ''):
        return JSONResponse(map_archive(request).frame(model, field, valid), headers=HEADERS)

    @app.get('/avalon/map/grid')
    def map_grid(request: Request, version: str = ''):
        grid = map_archive(request).grid(version)
        if grid is None:
            raise HTTPException(404)
        return JSONResponse(grid, headers=HEADERS)

    @app.get('/avalon/map/profile')
    def map_town_profile(request: Request, model: str = '', field: str = '', start: str = '', end: str = ''):
        reader = map_archive(request)
        try:
            return JSONResponse(reader.profile(model, field, start, end), headers=HEADERS)
        except ValueError:
            raise HTTPException(400, 'Invalid map profile request')

    @app.post('/avalon/map/profile')
    async def map_point_profile(request: Request):
        # The page sends a public grid cell, never its coordinates.
        reader = map_archive(request)
        try:
            body = bytearray()
            async for chunk in request.stream():
                body.extend(chunk)
                if len(body) > 4096:
                    raise ValueError
            data = json.loads(body)
            if set(data) != {'model', 'field', 'start', 'end', 'gridVersion', 'cellId'} or type(data['cellId']) is not int:
                raise ValueError
            value = await run_in_threadpool(
                lambda: reader.profile(data['model'], data['field'], data['start'], data['end'],
                                       grid_version=data['gridVersion'], cell_id=data['cellId']))
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(400, 'Invalid map profile request')
        return JSONResponse(value, headers=HEADERS)

    @app.get('/timeline')
    def timeline(request:Request):
        guard(request)
        from .timeline_index import build_index
        from .range_cache import ANCHOR
        from datetime import datetime,timezone
        now=datetime.now(timezone.utc).isoformat()
        try:
            from .range_cache import catalogue
            from .legacy import legacy_catalogue
            with LOCK:
                value=catalogue();value['records']=[{k:v for k,v in r.items() if k!='pointValues'} for r in value['records']];value['records'].extend(legacy_catalogue())
        except Exception:
            value=build_index([],anchor=ANCHOR,now=now,cutoff=now)
            value['why']='No readable retained forecasts. Open Explorer to use the illustrative scenes.'
        return JSONResponse(value,headers=HEADERS)
    def private_replay(request, *, allow_query=False):
        guard(request)
        if request.client is None or request.client.host not in ('127.0.0.1', '::1', 'testclient'):
            raise HTTPException(403)
        origin = str(request.base_url).rstrip('/')
        if request.headers.get('origin', origin) != origin:
            raise HTTPException(403)
        if request.query_params and not allow_query:
            raise HTTPException(400, 'Unexpected member replay parameters')

    @app.get('/observing_plan.schema.json')
    @app.get('/avalon/observing-plan/schema')
    def observing_plan_schema(request: Request):
        guard(request)
        if request.query_params:
            raise HTTPException(400, 'Unexpected schema query parameters')
        return FileResponse(ROOT / 'observing_plan.schema.json', media_type='application/json', headers=HEADERS)

    @app.get('/avalon/provider-cache/policy')
    def provider_cache_policy_status(request: Request):
        private_replay(request)
        from .provider_cache_policy import policy_summary
        return JSONResponse(policy_summary(), headers=HEADERS)

    @app.get('/avalon/wn3/refresh/status')
    def wn3_refresh_status(request: Request):
        private_replay(request)
        from .wn3_refresh import wn3_refresh_summary
        return JSONResponse(wn3_refresh_summary(), headers=HEADERS)

    @app.get('/avalon/hrdps/layers')
    def hrdps_layers_contract(request: Request):
        private_replay(request)
        from .hrdps_refresh import hrdps_contract_summary
        return JSONResponse(hrdps_contract_summary(), headers=HEADERS)

    def _get_sync_manager(request: Request):
        manager = getattr(request.app.state, 'sync_manager', None)
        if manager is None:
            from .sync_manager import SyncManager
            offline_env = os.environ.get('ADVANCED_WEATHER_OFFLINE') == '1'
            auto_sync_env = os.environ.get('ADVANCED_WEATHER_AUTO_SYNC') == '1' and not offline_env
            manager = SyncManager(
                auto_sync=auto_sync_env,
                offline_mode=(offline_env or not auto_sync_env),
            )
            request.app.state.sync_manager = manager
        return manager

    @app.get('/avalon/sync/status')
    def avalon_sync_status(request: Request):
        guard(request)
        if request.query_params:
            raise HTTPException(400, 'Unexpected sync status query parameters')
        manager = _get_sync_manager(request)
        return JSONResponse(manager.status(), headers=HEADERS)

    @app.post('/avalon/sync/refresh')
    async def avalon_sync_refresh(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid sync refresh request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate sync refresh key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 4096:
                raise HTTPException(413, 'Sync refresh request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse(
                {'status': 'invalid', 'code': 'malformed_json',
                 'message': 'Sync refresh body must be valid JSON with unique keys.'},
                status_code=400, headers=HEADERS,
            )
        if type(payload) is not dict:
            return JSONResponse(
                {'status': 'invalid', 'code': 'invalid_type',
                 'message': 'Request body must be a JSON object.'},
                status_code=400, headers=HEADERS,
            )
        allowed = {'sources', 'force', 'include_billable'}
        extra = sorted(set(payload.keys()) - allowed)
        if extra:
            return JSONResponse(
                {'status': 'invalid', 'code': 'unexpected_field',
                 'message': f"Unexpected field(s): {', '.join(extra)}."},
                status_code=400, headers=HEADERS,
            )
        from .sync_manager import SyncValidationError
        manager = _get_sync_manager(request)
        try:
            result = await run_in_threadpool(
                lambda: manager.trigger_refresh(
                    sources=payload.get('sources'),
                    force=payload.get('force', False),
                    include_billable=payload.get('include_billable', False),
                    background=True,
                )
            )
            return JSONResponse(result, headers=HEADERS)
        except SyncValidationError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )

    @app.post('/avalon/nl/inspect')
    async def avalon_nl_inspect(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid NL inspect request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate NL inspect key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 4096:
                raise HTTPException(413, 'NL inspect request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse(
                {'status': 'invalid', 'code': 'malformed_json',
                 'message': 'NL inspect body must be valid JSON with unique keys.'},
                status_code=400, headers=HEADERS,
            )
        from .nl_archive import ArchiveIntegrityError, ArchiveValidationError
        from .sync_manager import SyncValidationError
        manager = _get_sync_manager(request)
        try:
            result = await run_in_threadpool(manager.inspect_island_point, payload)
            return JSONResponse(result, headers=HEADERS)
        except (SyncValidationError, ArchiveValidationError) as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )
        except ArchiveIntegrityError as exc:
            return JSONResponse(
                {'status': 'unavailable', 'code': exc.code, 'message': exc.message},
                status_code=503, headers=HEADERS,
            )

    @app.post('/avalon/weather/check-schedule')
    async def weather_check_schedule(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid weather check schedule request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate weather check schedule key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 32768:
                raise HTTPException(413, 'Weather check schedule request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse(
                {'status': 'invalid', 'code': 'malformed_json',
                 'message': 'Weather check schedule body must be valid JSON with unique keys.'},
                status_code=400, headers=HEADERS,
            )
        from .weather_check_schedule import ScheduleValidationError, schedule_from_payload
        if type(payload) is not dict:
            return JSONResponse(
                {'status': 'invalid', 'code': 'invalid_type',
                 'message': 'Request body must be a JSON object.'},
                status_code=400, headers=HEADERS,
            )
        try:
            policy = getattr(request.app.state, 'provider_cache_policy', None)
            result = await run_in_threadpool(
                lambda: schedule_from_payload(payload, policy=policy)
            )
            return JSONResponse(result, headers=HEADERS)
        except ScheduleValidationError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )

    @app.post('/avalon/observing-plan/validate')
    async def observing_plan_validate(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid observing plan request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate observing plan key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 16384:
                raise HTTPException(413, 'Observing plan request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse({'status': 'invalid', 'code': 'malformed_json',
                                 'message': 'Observing plan body must be valid JSON with unique keys.'},
                                status_code=400, headers=HEADERS)
        from .observing_plan import PlanValidationError, build_observing_plan, evaluate_receipts
        if type(payload) is not dict:
            return JSONResponse({'status': 'invalid', 'code': 'invalid_type',
                                 'message': 'Request body must be a JSON object.'},
                                status_code=400, headers=HEADERS)
        try:
            if 'plan' in payload:
                allowed = {'plan', 'receipts', 'now_utc', 'previous_plan'}
                if set(payload.keys()) - allowed:
                    raise PlanValidationError('unexpected_field', 'Unexpected envelope field(s).')
                raw_plan = payload['plan']
                receipts = payload.get('receipts')
                now_utc = payload.get('now_utc')
                previous_plan = payload.get('previous_plan')
            else:
                raw_plan = payload
                receipts = None
                now_utc = None
                previous_plan = None
            plan = build_observing_plan(
                raw_plan,
                receipts=receipts,
                now_utc=now_utc,
                previous_plan=previous_plan,
            )
            receipt_audit = (evaluate_receipts(receipts, plan['decision_cutoff']['cutoff_utc'],
                                               plan['decision_cutoff']['as_of_utc'])
                             if receipts is not None else None)
            return JSONResponse(
                {'status': 'valid', 'plan': plan, 'receipt_audit': receipt_audit},
                headers=HEADERS,
            )
        except PlanValidationError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )

    @app.get('/avalon/sites/catalogue')
    def site_catalogue(request: Request):
        private_replay(request)
        from .site_shortlist import ShortlistValidationError, get_public_catalogue, load_site_catalogue

        configured = os.environ.get('AVALON_SITE_CATALOGUE_PATH')
        if configured:
            try:
                loaded = load_site_catalogue(configured)
                return JSONResponse(loaded, headers=HEADERS)
            except ShortlistValidationError as exc:
                return JSONResponse(
                    {
                        'evidence_status': 'unavailable',
                        'silent_fallback_permitted': False,
                        'unavailable_reasons': [exc.code],
                        'message': exc.message,
                    },
                    status_code=503,
                    headers=HEADERS,
                )
        return JSONResponse(get_public_catalogue(), headers=HEADERS)

    @app.post('/avalon/sites/shortlist')
    async def site_shortlist(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid site shortlist request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate site shortlist key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 65536:
                raise HTTPException(413, 'Site shortlist request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse(
                {'status': 'invalid', 'code': 'malformed_json',
                 'message': 'Site shortlist body must be valid JSON with unique keys.'},
                status_code=400, headers=HEADERS,
            )
        from .site_shortlist import ShortlistValidationError, build_site_shortlist
        if type(payload) is not dict:
            return JSONResponse(
                {'status': 'invalid', 'code': 'invalid_type',
                 'message': 'Request body must be a JSON object.'},
                status_code=400, headers=HEADERS,
            )
        configured = os.environ.get('AVALON_SITE_CATALOGUE_PATH')
        try:
            result = await run_in_threadpool(
                lambda: build_site_shortlist(payload, catalogue_path=configured or None)
            )
            return JSONResponse(result, headers=HEADERS)
        except ShortlistValidationError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )

    @app.post('/avalon/routes/round-trip')
    async def routes_round_trip(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid round-trip routing request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate routing request key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 131072:
                raise HTTPException(413, 'Round-trip routing request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse(
                {'status': 'invalid', 'code': 'malformed_json',
                 'message': 'Routing body must be valid JSON with unique keys.'},
                status_code=400, headers=HEADERS,
            )
        from .local_routing import RoutingValidationError, route_round_trip
        if type(payload) is not dict:
            return JSONResponse(
                {'status': 'invalid', 'code': 'invalid_type',
                 'message': 'Request body must be a JSON object.'},
                status_code=400, headers=HEADERS,
            )
        configured = os.environ.get('AVALON_OSRM_REFERENCE_PATH')
        try:
            result = await run_in_threadpool(
                lambda: route_round_trip(payload, reference_path=configured or None)
            )
            return JSONResponse(result, headers=HEADERS)
        except RoutingValidationError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )

    @app.post('/avalon/sites/viewing-direction')
    async def site_viewing_direction(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid viewing direction request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate viewing direction key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 262144:
                raise HTTPException(413, 'Viewing direction request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse(
                {'status': 'invalid', 'code': 'malformed_json',
                 'message': 'Viewing direction body must be valid JSON with unique keys.'},
                status_code=400, headers=HEADERS,
            )
        from .site_viewing_direction import ViewingDirectionError, evaluate_sites_viewing_direction
        if type(payload) is not dict:
            return JSONResponse(
                {'status': 'invalid', 'code': 'invalid_type',
                 'message': 'Request body must be a JSON object.'},
                status_code=400, headers=HEADERS,
            )
        try:
            result = await run_in_threadpool(evaluate_sites_viewing_direction, payload)
            return JSONResponse(result, headers=HEADERS)
        except ViewingDirectionError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )

    @app.post('/avalon/trip-v4')
    async def trip_v4(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid v4 Trip request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate v4 Trip input')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 2048:
                raise HTTPException(413, 'v4 Trip request too large')
            body.extend(chunk)
        try:
            settings = _trip_v4_settings(json.loads(body, object_pairs_hook=unique_record))
        except (ValueError, TypeError, RecursionError, OverflowError):
            raise HTTPException(400, 'Invalid v4 Trip settings')
        try:
            result = await run_in_threadpool(_trip_v4_replay, settings)
            return JSONResponse(result, headers=HEADERS)
        except (OverflowError, ValueError):
            return JSONResponse({'status': 'unavailable', 'why': 'v4 Trip comparison unavailable'},
                                status_code=422, headers=HEADERS)
        except (OSError, RuntimeError, sqlite3.Error):
            return JSONResponse({'status': 'unavailable', 'why': 'v4 Trip replay unavailable'},
                                status_code=503, headers=HEADERS)

    @app.post('/avalon/v4/live-request')
    async def v4_live_request(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid v4 live request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate v4 live request key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 32768:
                raise HTTPException(413, 'v4 live request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse(
                {'status': 'invalid', 'code': 'malformed_json',
                 'message': 'v4 live request body must be valid JSON with unique keys.'},
                status_code=400, headers=HEADERS,
            )
        from .event_index import default_event_index
        from .v4_live_adapter import LiveAdapterError, resolve_live_request_payload
        try:
            event_index = getattr(request.app.state, 'event_index', None) or default_event_index()
            weather_cache = getattr(request.app.state, 'provider_cache_policy', None)
            result = await run_in_threadpool(
                resolve_live_request_payload,
                payload,
                event_index=event_index,
                weather_cache=weather_cache,
            )
            return JSONResponse(result, headers=HEADERS)
        except LiveAdapterError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )

    @app.post('/avalon/v4/live-scenarios')
    async def v4_live_scenarios(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid v4 live scenarios request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate v4 live scenarios request key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 2 * 1024 * 1024:
                raise HTTPException(413, 'v4 live scenarios request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse(
                {'status': 'invalid', 'code': 'malformed_json',
                 'message': 'v4 live scenarios body must be valid JSON with unique keys.'},
                status_code=400, headers=HEADERS,
            )
        from .v4_live_scenarios import LiveScenarioError, resolve_live_scenarios_payload
        try:
            result = await run_in_threadpool(resolve_live_scenarios_payload, payload)
            return JSONResponse(result, headers=HEADERS)
        except LiveScenarioError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )

    @app.post('/avalon/v4/event-success')
    async def v4_event_success(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid v4 event success request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate v4 event success request key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 2 * 1024 * 1024:
                raise HTTPException(413, 'v4 event success request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse(
                {'status': 'invalid', 'code': 'malformed_json',
                 'message': 'v4 event success body must be valid JSON with unique keys.'},
                status_code=400, headers=HEADERS,
            )
        from .v4_event_success import EventSuccessError, resolve_event_success_payload
        try:
            result = await run_in_threadpool(resolve_event_success_payload, payload)
            return JSONResponse(result, headers=HEADERS)
        except EventSuccessError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )

    @app.post('/avalon/v4/live-decision')
    async def v4_live_decision(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid v4 live decision request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate v4 live decision request key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 2 * 1024 * 1024:
                raise HTTPException(413, 'v4 live decision request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse(
                {'status': 'invalid', 'code': 'malformed_json',
                 'message': 'v4 live decision body must be valid JSON with unique keys.'},
                status_code=400, headers=HEADERS,
            )
        from .v4_live_decision import LiveDecisionError, resolve_live_decision_payload
        try:
            result = await run_in_threadpool(resolve_live_decision_payload, payload)
            return JSONResponse(result, headers=HEADERS)
        except LiveDecisionError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )

    @app.post('/avalon/v4/recompute')
    async def v4_recompute(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid v4 recompute request')

        def unique_record(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('Duplicate v4 recompute request key')
            return result

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 2 * 1024 * 1024:
                raise HTTPException(413, 'v4 recompute request too large')
            body.extend(chunk)
        try:
            payload = json.loads(body, object_pairs_hook=unique_record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            return JSONResponse(
                {'status': 'invalid', 'code': 'malformed_json',
                 'message': 'v4 recompute body must be valid JSON with unique keys.'},
                status_code=400, headers=HEADERS,
            )
        from .v4_live_recompute import LiveRecomputeError, resolve_recompute_payload
        try:
            result = await run_in_threadpool(resolve_recompute_payload, payload)
            return JSONResponse(result, headers=HEADERS)
        except LiveRecomputeError as exc:
            return JSONResponse(
                {'status': 'invalid', 'code': exc.code, 'message': exc.message},
                status_code=400, headers=HEADERS,
            )

    @app.get('/avalon/members/coverage')
    def member_coverage(request: Request):
        private_replay(request)
        from .range_cache import member_coverage as coverage
        return JSONResponse(coverage(), headers=HEADERS)

    @app.post('/avalon/members/profile')
    async def member_profile(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid member replay request')
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 512:
                raise HTTPException(413, 'Member replay body too large')
            body.extend(chunk)
        from .cell_profile import InvalidCell, member_profile as profile
        try:
            data = json.loads(body)
            value = await run_in_threadpool(profile, data)
        except (InvalidCell, json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            raise HTTPException(400, 'Invalid member replay request')
        except (OSError, ValueError, RuntimeError, sqlite3.Error):
            return JSONResponse({'status': 'unavailable', 'why': 'Pinned member replay unavailable'},
                                status_code=503, headers=HEADERS)
        return JSONResponse(value, headers=HEADERS)

    @app.post('/profile')
    async def selected_profile(request: Request):
        guard(request)
        # Require loopback transport and same-origin browser requests. Requests
        # from local scripts may omit the Origin header.
        if request.client is None or request.client.host not in ('127.0.0.1', '::1', 'testclient'):
            raise HTTPException(403)
        if request.headers.get('origin', str(request.base_url).rstrip('/')) != str(request.base_url).rstrip('/'):
            raise HTTPException(403)
        if (request.query_params or request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid profile request')
        length = request.headers.get('content-length')
        if length is not None and (not length.isascii() or not length.isdecimal() or len(length) > 3 or int(length) > 256):
            raise HTTPException(413, 'Profile body too large')
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 256:
                raise HTTPException(413, 'Profile body too large')
            body.extend(chunk)
        try:
            data = json.loads(body)
            if type(data) is not dict or data.keys() != {'model', 'field', 'gridVersion', 'cellId'}:
                raise ValueError()
        except (ValueError, RecursionError):
            raise HTTPException(400, 'Invalid profile request')
        from .cell_profile import InvalidCell, SnapshotChanged, cell_profile
        try:
            value = await run_in_threadpool(cell_profile, data['model'], data['field'],
                                            data['gridVersion'], data['cellId'])
        except InvalidCell:
            raise HTTPException(400, 'Invalid grid selection')
        except (SnapshotChanged, OSError, RuntimeError, sqlite3.Error):
            return JSONResponse({'status': 'unavailable', 'why': 'Retained profile unavailable'},
                                status_code=503, headers=HEADERS)
        return JSONResponse(value, headers=HEADERS)

    @app.get('/frame')
    @app.get('/profile')
    def weather(request:Request,model:str='',field:str='',valid:str=''):
        guard(request)
        try:
            if model not in ('hr','wn') or field not in ('cloud','low','mid','high','wind','humidity','temperature','precipitation'):raise ValueError()
            from .legacy import grid_at as fallback
            with LOCK:
                if request.url.path=='/profile':
                    from .point_profile import profile
                    result=profile(model,field,fallback)
                else:
                    from .range_cache import grid_at
                    result=grid_at(model,field,valid)
                    if 'why' in result and not result.get('authoritative'):result=fallback(model,field,valid)
                    from .geometry import frame_grid_version
                    result=dict(result,gridVersion=frame_grid_version(model,field,result))
                return JSONResponse(result,headers=HEADERS)
        except Exception:return JSONResponse({'why':'Retained forecast unavailable'},headers=HEADERS)
