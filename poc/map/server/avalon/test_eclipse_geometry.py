import json
import sqlite3
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from .eclipse_geometry import LunarPhases, MoonTrack, SolarTrack, TimedAngle, eclipse_sky
from .event_geometry import FRAME, EventSpec, PUBLIC_SITES, Provenance, sky_track, utc


NOW = utc('2026-12-23T03:00:00Z')
START = '2026-12-24T17:58:00Z'
END = '2026-12-24T18:06:00Z'
CUTOFF = '2026-12-23T01:00:00Z'
SAMPLE_TIMES = (START, '2026-12-24T17:59:00Z',
                *(f'2026-12-24T18:{minute:02d}:00Z' for minute in range(7)))


def provenance(support, cadence=None):
    return Provenance('simulation', 'synthetic', 'UTC', FRAME, None, ('fixture',),
                      support, START, END, cadence, 'fixture bounds', None, None,
                      '2026-12-22T00:00:00Z', '2026-12-22T00:01:00Z', None, 'synthetic')


def solar_fixture(site, partial=False):
    values = (.875, .625, .375, .125, .0625, .125, .375, .625, .875)
    if partial:
        values = (.875, .625, .375, .25, .1875, .25, .375, .625, .875)
    return SolarTrack('synthetic-solar', site, .25, .375,
                      tuple(TimedAngle(instant, value) for instant, value in zip(SAMPLE_TIMES, values)),
                      1, provenance('solar-disc-linear', 60))


def moon_fixture(site, crossing=False):
    values = (-4, -4, -4, -2, -1, 1, 2, 3, 4) if crossing else (-4,) * len(SAMPLE_TIMES)
    return MoonTrack(site, tuple(TimedAngle(instant, value)
                                 for instant, value in zip(SAMPLE_TIMES, values)),
                     .2, provenance('lunar-altitude-linear', 60))


def lunar_fixture():
    return LunarPhases('synthetic-lunar', {
        'penumbral': (SAMPLE_TIMES[1], SAMPLE_TIMES[-2]),
        'partial': (SAMPLE_TIMES[2], SAMPLE_TIMES[-3]),
        'total': (SAMPLE_TIMES[3], SAMPLE_TIMES[-4]),
    }, 1, provenance('lunar-phase-contacts'))


class EclipseGeometryTest(unittest.TestCase):
    def setUp(self):
        self.site = PUBLIC_SITES['st-johns']
        self.solar = solar_fixture(self.site)
        self.sun_spec = EventSpec('sun', self.site, CUTOFF, START, END)
        self.moon_spec = replace(self.sun_spec, target='moon')

    def test_two_towns_and_full_central_support_at_event_cadence(self):
        event = eclipse_sky(self.sun_spec, NOW, solar=self.solar)
        self.assertEqual(event['contacts'], {'C1': SAMPLE_TIMES[1], 'C2': SAMPLE_TIMES[3],
                                             'C3': SAMPLE_TIMES[5], 'C4': SAMPLE_TIMES[7]})
        self.assertEqual(event['central_type'], 'total')
        self.assertEqual(event['maximum_obscuration_fraction'], 1)
        self.assertEqual(event['support']['central']['duration_seconds'], 120)
        self.assertTrue(event['support']['full_c2_c3'])
        self.assertEqual([p['duration_seconds'] for p in event['support']['partial']], [120, 120])
        clipped = eclipse_sky(replace(self.sun_spec, setup_utc=SAMPLE_TIMES[3]), NOW, solar=self.solar)
        self.assertFalse(clipped['support']['full_c2_c3'])
        self.assertEqual(clipped['support']['central']['duration_seconds'], 120)

        other = PUBLIC_SITES['whitbourne']
        partial = eclipse_sky(replace(self.sun_spec, site=other), NOW, solar=solar_fixture(other, True))
        self.assertEqual(partial['status'], 'partial-only')
        self.assertEqual(partial['contacts'], {'C1': SAMPLE_TIMES[1], 'C4': SAMPLE_TIMES[7]})
        self.assertEqual(partial['support']['central'], None)
        self.assertIsNone(partial['central_type'])
        # Independently integrated the overlap using vertical strips across the Sun.
        self.assertAlmostEqual(partial['maximum_obscuration_fraction'], 0.8935734382833541,
                               delta=1e-8)

    def test_annular_and_fractional_contacts(self):
        annular = eclipse_sky(self.sun_spec, NOW,
                              solar=replace(self.solar, sun_radius_deg=.375, moon_radius_deg=.25))
        self.assertEqual(annular['central_type'], 'annular')
        self.assertAlmostEqual(annular['maximum_obscuration_fraction'], 4 / 9)
        values = tuple(replace(row, degrees=.1) if i in (3, 5) else row
                       for i, row in enumerate(self.solar.separation))
        shifted = eclipse_sky(self.sun_spec, NOW, solar=replace(self.solar, separation=values))
        self.assertEqual(shifted['contacts']['C2'], '2026-12-24T18:00:54.545455Z')
        self.assertEqual(shifted['contacts']['C3'], '2026-12-24T18:03:05.454545Z')

    def test_elevation_and_sldem_latitude(self):
        mismatch = replace(self.solar, site=replace(self.site, height_m=51))
        result = eclipse_sky(self.sun_spec, NOW, solar=mismatch)
        self.assertEqual(result['reason'], 'observer-position-elevation-or-datum-mismatch')
        for lat in (-65, 65):
            grazing = replace(self.solar, grazing=True, lunar_latitude_range_deg=(lat, lat),
                              limb_model='SLDEM2015', limb_latitude_range_deg=(-90, 90),
                              limb_geometry_verified=True)
            result = eclipse_sky(self.sun_spec, NOW, solar=grazing)
            self.assertEqual(result['status'], 'unresolved')
            self.assertIsNone(result['contacts'])
            self.assertFalse(result['support'])
            self.assertEqual(result['reason'], 'lunar-limb-latitude-outside-coverage')
        in_range = replace(grazing, lunar_latitude_range_deg=(-60, 60), limb_geometry_verified=False)
        self.assertEqual(eclipse_sky(self.sun_spec, NOW, solar=in_range)['reason'],
                         'lunar-limb-geometry-unverified')

    def test_solar_source_eligibility_and_incomplete_cadence(self):
        no_midpoint = replace(self.solar, separation=self.solar.separation[:4] + self.solar.separation[5:])
        late = replace(self.solar, provenance=replace(self.solar.provenance, complete_receipt_utc=END))
        invalid_support = replace(self.solar, provenance=replace(self.solar.provenance, support='centerline'))
        for source in (None, no_midpoint, late, invalid_support):
            with self.subTest(source=source):
                event = eclipse_sky(self.sun_spec, NOW, solar=source)
                self.assertEqual(event['status'], 'unresolved')
                self.assertIsNone(event['contacts'])

    def test_lunar_phase_wholly_below_and_crossing_at_other_town(self):
        phases = lunar_fixture()
        below = eclipse_sky(self.moon_spec, NOW, lunar=phases, moon=moon_fixture(self.site))
        self.assertEqual(below['status'], 'below-horizon')
        for phase in below['phases'].values():
            self.assertEqual(phase['mathematical_horizon'], 'below-horizon')
            self.assertEqual(phase['above_horizon_intervals'], [])
        other = PUBLIC_SITES['whitbourne']
        crossing = eclipse_sky(replace(self.moon_spec, site=other), NOW,
                               lunar=phases, moon=moon_fixture(other, crossing=True))
        self.assertEqual(crossing['mathematical_horizon'], 'crosses-horizon')
        self.assertEqual(crossing['phases']['total']['above_horizon_intervals'],
                         [{'start_utc': '2026-12-24T18:02:36Z', 'end_utc': '2026-12-24T18:02:59Z',
                           'duration_seconds': 23}])

    def test_lunar_missing_temporal_support_and_uncertainty(self):
        phases = lunar_fixture()
        moon = moon_fixture(self.site)
        truncated = replace(moon, altitude=moon.altitude[2:])
        track = tuple(replace(row, degrees=-.1) for row in moon.altitude)
        for lunar, local, expected in ((None, moon, 'lunar-phase-times-unavailable'),
                                       (phases, truncated, 'full-lunar-phase-altitude-support-unverified'),
                                       (phases, replace(moon, altitude=track), 'phase-horizon-status-within-uncertainty'),
                                       (phases, replace(moon, provenance=replace(moon.provenance, support='exact-samples')),
                                        'unsupported-source-geometry')):
            with self.subTest(expected=expected):
                result = eclipse_sky(self.moon_spec, NOW, lunar=lunar, moon=local)
                self.assertEqual(result['status'], 'unresolved')
                self.assertEqual(result['reason'], expected)


def immutable_campaign_connection():
    from m4.cache import CAMPAIGN_CACHE

    connect = sqlite3.connect

    def immutable(database, *args, **kwargs):
        if database == f'file:{CAMPAIGN_CACHE}?mode=ro':
            database = Path(CAMPAIGN_CACHE).as_uri() + '?mode=ro&immutable=1'
        return connect(database, *args, **kwargs)

    return patch('m4.sky.retained.sqlite3.connect', side_effect=immutable)


def trace(include_retained):
    simulated, retained = {}, {}
    for site_id, site in PUBLIC_SITES.items():
        spec = EventSpec('sun', site, CUTOFF, START, END)
        simulated[site_id] = {
            'solar': eclipse_sky(spec, NOW, solar=solar_fixture(site, site_id == 'whitbourne')),
            'lunar': eclipse_sky(replace(spec, target='moon'), NOW, lunar=lunar_fixture(),
                                 moon=moon_fixture(site, site_id == 'whitbourne')),
        }
        if include_retained:
            spec = EventSpec('moon', site, CUTOFF, '2026-12-23T00:00:00Z', '2026-12-23T03:00:00Z')
            with immutable_campaign_connection():
                positions = sky_track(spec, CUTOFF, 'replay', NOW)
            eclipse = eclipse_sky(spec, NOW)
            if not positions['replay_eligible']:
                raise ValueError(f'Qualified retained Moon track unavailable for {site_id}')
            retained[site_id] = {
                'receipt_utc': positions['source_receipt_utc'],
                'source': positions['provenance']['source'],
                'selected': next(row for row in positions['points'] if row['valid_utc'] == CUTOFF),
                'position_support': positions['provenance']['support'],
                'eclipse_status': eclipse['status'],
                'eclipse_reason': eclipse['reason'],
            }
    return dict(simulated=simulated, retained=retained)


if __name__ == '__main__':
    if sys.argv[1:] in (['--trace'], ['--trace-retained']):
        print(json.dumps(trace(sys.argv[1] == '--trace-retained'), indent=2))
    else:
        unittest.main()
