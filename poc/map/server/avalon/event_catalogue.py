"""Shared dated geometry for the Sky inspector and downstream consumers."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from math import degrees
import sqlite3

from m4.cache import CAMPAIGN_CACHE, CacheError

from .aurora_geometry import (
    EARTH_RADIUS_KM, Cell, Edition, Forecast, ImmutableReader, readiness,
    retained_town_forecast,
)
from .brief_events import (
    PassSample, PropagatedPass, ShadowDisplacement, ShadowPrediction, ShadowSite,
    illuminated_pass, occultation,
)
from .eclipse_geometry import LunarPhases, MoonTrack, SolarTrack, TimedAngle, eclipse_sky
from .event_geometry import FRAME, EventSpec, PUBLIC_SITES, Provenance, sky_track, stamp, utc
from .object_geometry import ECLIPTIC, EQUATORIAL, Comet, Field, Identity, Radiant, object_position


VERSION = 'avalon-event-catalogue/v1'
EVENT_CLASSES = {
    'jupiter': 'planet',
    'solar-eclipse': 'eclipse', 'lunar-eclipse': 'eclipse',
    'aurora': 'aurora', 'field': 'field', 'radiant': 'radiant', 'comet': 'comet',
    'occultation': 'occultation', 'illuminated-pass': 'illuminated-pass',
}
EVENT_CATEGORY_MAP = {
    'jupiter': 'planets',
    'solar-eclipse': 'eclipse',
    'lunar-eclipse': 'eclipse',
    'aurora': 'aurora',
    'field': 'deep_sky',
    'radiant': 'meteor_shower',
    'comet': 'comet',
    'occultation': 'occultation',
    'illuminated-pass': 'satellite_pass',
}


def event_category(event: str) -> str:
    """Map a legacy catalogue event key to its canonical M6.2 index category."""
    return EVENT_CATEGORY_MAP[event]
RETAINED_GAPS = {
    'solar-eclipse': 'Site-matched solar contacts and lunar limb coverage are unavailable.',
    'lunar-eclipse': 'Lunar phase contacts and a qualified local altitude track are unavailable.',
    'field': 'A qualified catalogue edition is unavailable.',
    'radiant': 'A qualified radiant and activity edition is unavailable.',
    'comet': 'A qualified dated orbit and reference ephemeris are unavailable.',
    'occultation': 'A qualified star and site-matched shadow prediction are unavailable.',
    'illuminated-pass': 'A qualified element set and illuminated pass track are unavailable.',
}

# All records constructed below are invented adapter inputs, linked to the
# originating experiments in the report. They have a fixed simulated clock.
SIMULATION_READ_UTC = '2027-01-10T21:15:00Z'
ECLIPSE_START, ECLIPSE_END = '2026-12-24T17:58:00Z', '2026-12-24T18:06:00Z'
OBJECT_START, OBJECT_END = '2027-01-10T00:00:00Z', '2027-01-12T00:00:00Z'
OCCULT_START, OCCULT_END = '2027-01-10T01:00:00Z', '2027-01-10T02:00:00Z'
PASS_START, PASS_END = '2027-01-10T01:20:00Z', '2027-01-10T01:22:00Z'
AURORA_FIRST, AURORA_UPDATE = '2027-01-10T22:00:00Z', '2027-01-10T23:10:00Z'
AURORA_RETAINED = '2026-12-22T16:25:00Z'


def _fixture_provenance(issue, support, start, end, receipt, *, frame=FRAME, cadence=None,
                        uncertainty='Declared synthetic bounds'):
    return Provenance(
        f'Invented #{issue} input', 'simulation', 'UTC', frame, None, ('fixture-v1',),
        support, start, end, cadence, uncertainty, None, None, None, receipt, None, '',
    )


def _eclipse(spec, now):
    start = utc(spec.start_utc)
    times = tuple(stamp(start + timedelta(minutes=i)) for i in range(9))
    receipt = '2026-12-22T00:01:00Z'
    whitbourne = spec.site.id == 'whitbourne'
    if spec.target == 'sun':
        separations = (.875, .625, .375, .125, .0625, .125, .375, .625, .875)
        if whitbourne:
            separations = (.875, .625, .375, .25, .1875, .25, .375, .625, .875)
        source = SolarTrack(
            'synthetic-solar', spec.site, .25, .375,
            tuple(TimedAngle(t, v) for t, v in zip(times, separations)), 1,
            _fixture_provenance(709, 'solar-disc-linear', ECLIPSE_START, ECLIPSE_END,
                                receipt, cadence=60),
        )
        return eclipse_sky(spec, now, solar=source)
    phases = LunarPhases(
        'synthetic-lunar',
        {'penumbral': (times[1], times[7]), 'partial': (times[2], times[6]),
         'total': (times[3], times[5])},
        1, _fixture_provenance(709, 'lunar-phase-contacts', ECLIPSE_START, ECLIPSE_END, receipt),
    )
    altitudes = (-4, -4, -4, -2, -1, 1, 2, 3, 4) if whitbourne else (-4,) * 9
    moon = MoonTrack(
        spec.site, tuple(TimedAngle(t, v) for t, v in zip(times, altitudes)), .2,
        _fixture_provenance(709, 'lunar-altitude-linear', ECLIPSE_START, ECLIPSE_END,
                            receipt, cadence=60),
    )
    return eclipse_sky(spec, now, lunar=phases, moon=moon)


def _objects():
    def source(support, frame=EQUATORIAL):
        return _fixture_provenance(711, support, OBJECT_START, OBJECT_END, '2027-01-09T21:00:00Z',
                                   frame=frame, uncertainty='Synthetic pointing uncertainty ±0.5°')
    return {
        'field': Field(Identity('fixture-field', 'Example field'), source('fixed-field'),
                       OBJECT_START, 20, 50, 1.2, .6, 35, 'V', 8),
        'radiant': Radiant(Identity('fixture-shower', 'Example radiant'), source('activity-window'),
                           OBJECT_START, 20, 50, 1, 0, '2027-01-10T18:00:00Z',
                           '2027-01-11T06:00:00Z', 25),
        'comet': Comet(Identity('fixture-comet', 'Example comet'), source('orbit-window', ECLIPTIC),
                       OBJECT_START, 2, .1, 10, 64, 40, 15, 102, 9),
    }


OBJECTS = _objects()


def _occultation(spec, now):
    first, second = PUBLIC_SITES.values()
    source = ShadowPrediction(
        'synthetic-star', '2027-01-10T01:21:05.500000Z', 5, 2,
        (ShadowSite(first, 8, 2), ShadowSite(second, 12, 5)), .25,
        _fixture_provenance(712, 'linear-circular-shadow', OCCULT_START, OCCULT_END,
                            '2027-01-10T00:00:00Z', frame='synthetic local along/cross track'),
    )
    specs = tuple(replace(spec, site=site) for site in (first, second))
    return occultation(specs, source, ShadowDisplacement('synthetic-world-01', 8, 2),
                       now, max_timing_error_seconds=1)


def _pass(spec, now):
    source = PropagatedPass(
        'synthetic-100123', PUBLIC_SITES['st-johns'], '2027-01-09T12:00:00Z', 86400, 1,
        tuple(PassSample(stamp(utc(PASS_START) + timedelta(seconds=t)),
                         45 - abs(t - 60), max(35 - t, t - 55)) for t in range(0, 121, 10)),
        _fixture_provenance(712, 'piecewise-linear-pass', PASS_START, PASS_END,
                            '2027-01-10T00:00:00Z', cadence=10),
    )
    return illuminated_pass(spec, source, now, max_timing_error_seconds=10)


def _aurora(site, selected, cutoff, setup, simulation, now):
    setup = setup or selected
    if simulation:
        # Place the cell on the observer's meridian, exactly 700 km north on the model sphere.
        cell = Cell(site.latitude_deg + degrees(700 / EARTH_RADIUS_KM), site.longitude_deg % 360, 40)
        first = Forecast(site, Edition('simulated-oval', 'first', 'simulation',
                                       '2027-01-10T21:00:00Z', '2027-01-10T20:58:00Z'),
                         '2027-01-10T20:50:00Z', AURORA_FIRST, mode='solar_wind', quality='good', cell=cell)
        update = replace(first, edition=replace(first.edition, revision='late',
                                               complete_receipt_utc='2027-01-10T21:10:00Z'),
                         valid_start_utc=AURORA_UPDATE)
        forecasts = [first, update]
    else:
        try:
            forecasts = [row] if (row := retained_town_forecast(
                ImmutableReader(CAMPAIGN_CACHE), site.id, selected, cutoff, now=now)) else []
        except (OSError, sqlite3.Error, CacheError, ValueError, KeyError, StopIteration):
            forecasts = []
    result = readiness(site, cutoff, setup, forecasts, now=now)
    # Reference rays remain in the underlying readiness adapter. The shared
    # dated record excludes them when its adopted edition has no setup coverage.
    if result['status'] not in ('documented-at-setup', 'unverified-forecast') and not result['contemporaneous_at_setup']:
        result['sectors'] = []
    if result['status'] == 'unavailable':
        result['reason'] = 'No qualified edition for this target, site and cutoff.'
    return result


def event_record(site_id, event, evidence, selected, cutoff, setup=None, *, now=None):
    """Return the same dated record for Sky, direction and Trip using public site IDs."""
    site = PUBLIC_SITES[site_id]
    event_class = EVENT_CLASSES[event]
    if evidence not in ('simulation', 'retained'):
        raise ValueError('Unknown event evidence selection')
    selected, cutoff = stamp(utc(selected)), stamp(utc(cutoff))
    setup = stamp(utc(setup)) if setup else None
    simulation = evidence == 'simulation'
    read_time = utc(SIMULATION_READ_UTC) if simulation else (now or datetime.now(timezone.utc))
    if utc(cutoff) > min(utc(selected), read_time):
        raise ValueError('Cutoff must be at or before the selected instant and read time')
    if setup and utc(setup) < utc(cutoff):
        raise ValueError('Setup must be at or after the decision cutoff')
    result = dict(version=VERSION, event_class=event_class, event=event, evidence=evidence,
                  site=site_id, selected_utc=selected, cutoff_utc=cutoff, setup_utc=setup,
                  geometry=None, status='unavailable', reason=None)
    if simulation and event == 'jupiter':
        return dict(result, reason='No simulated Jupiter reference is configured.')
    if not simulation and event in RETAINED_GAPS:
        return dict(result, reason=RETAINED_GAPS[event])

    if event == 'aurora':
        start, end = (AURORA_FIRST, AURORA_UPDATE) if simulation else (AURORA_RETAINED, AURORA_RETAINED)
        if not utc(start) <= utc(selected) <= utc(end):
            return dict(result, reason='Selected instant is outside aurora catalogue coverage.')
        geometry = _aurora(site, selected, cutoff, setup, simulation, read_time)
    elif event == 'jupiter':
        day = utc(selected).date().isoformat()
        start, end = day + 'T00:00:00Z', day + 'T23:59:59Z'
        # The bundled record is a dated reference. Keep legacy eligible replay
        # and the separately evaluated Sun and Moon in /avalon/sky.
        spec = EventSpec(event, site, cutoff, start, end)
        geometry = sky_track(spec, selected, 'reference', read_time)
    else:
        if event_class == 'eclipse':
            target = 'sun' if event == 'solar-eclipse' else 'moon'
            start, end = ECLIPSE_START, ECLIPSE_END
        elif event in OBJECTS:
            target = OBJECTS[event].identity.id
            start, end = OBJECT_START, OBJECT_END
        elif event == 'occultation':
            target, start, end = 'synthetic-star', OCCULT_START, OCCULT_END
        else:
            target, start, end = 'synthetic-100123', PASS_START, PASS_END
        if not utc(start) <= utc(selected) <= utc(end):
            return dict(result, reason='Selected instant is outside the simulated event window.')
        if setup and utc(setup) > utc(end):
            return dict(result, reason='Setup completes after the event window.')
        spec = EventSpec(target, site, cutoff, start, end, setup)
        if event_class == 'eclipse':
            geometry = _eclipse(spec, read_time)
        elif event in OBJECTS:
            geometry = object_position(spec, selected, (OBJECTS[event],), 'replay', read_time)
        elif event == 'occultation':
            geometry = _occultation(spec, read_time)
        else:
            geometry = _pass(spec, read_time)
    return dict(result, geometry=geometry, status=geometry['status'], reason=geometry.get('reason'))
