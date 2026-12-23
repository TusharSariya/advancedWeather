from dataclasses import replace
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from poc.map.server.app import create_app
from poc.map.server.avalon.event_geometry import (
    EventSpec, JANUARY, PUBLIC_SITES, Provenance, TransitTiming,
    eligible_transit, sky_track, utc,
)


NOW = utc('2026-12-23T03:00:00Z')
JAN = EventSpec('jupiter', PUBLIC_SITES['st-johns'], '2026-12-23T01:00:00Z', JANUARY.start, JANUARY.end)
JAN_SELECTED = '2027-01-10T02:30:00Z'
DEC_SELECTED = '2026-12-23T01:00:00Z'
DEC = EventSpec('moon', JAN.site, DEC_SELECTED, '2026-12-23T00:00:00Z', '2026-12-23T03:00:00Z')
PATH = 'poc.map.server.avalon.event_geometry.sample'


def simulated_moon(site, valid, target):
    return {
        'expires': utc('2026-12-29T18:11:00Z').timestamp(), 'contentSHA256': 'synthetic',
        'record': {'site': site, 'validUTC': valid, 'target': target,
                   'azimuthDeg': 132, 'altitudeDeg': 63, 'evidence': 'synthetic',
                   'convention': 'true-north-clockwise;topocentric;AIRLESS',
                   'cadenceSeconds': 3600, 'assumedElevationM': 50, 'sourceVersion': 'fixture',
                   'attribution': 'simulation', 'model': 'fixture', 'releaseUTC': None,
                   'receivedUTC': '2026-12-22T18:11:00Z'},
    }


class EventGeometryTest(unittest.TestCase):
    def test_reference_angles(self):
        expected = {
            'st-johns': [(79.3, 9.0), (95.8, 24.1), (108.1, 34.1), (131.4, 47.3)],
            'whitbourne': [(78.7, 8.4), (95.1, 23.6), (107.3, 33.6), (130.3, 46.9)],
        }
        for site, angles in expected.items():
            spec = replace(JAN, site=PUBLIC_SITES[site])
            got = sky_track(spec, JAN_SELECTED, 'reference', NOW)
            self.assertEqual(len(got['points']), 11)
            self.assertFalse(got['replay_eligible'])
            self.assertEqual(got['transits'], {'feature': None, 'shadow': None})
            self.assertTrue(got['provenance']['earth_orientation'].startswith('eop.261218'))
            for point, (azimuth, altitude) in zip((got['points'][i] for i in (0, 3, 5, 8)), angles):
                with self.subTest(site=site, valid=point['valid_utc']):
                    self.assertAlmostEqual(point['azimuth_deg'], azimuth, delta=0.05 + 1e-9)
                    self.assertAlmostEqual(point['altitude_deg'], altitude, delta=0.05 + 1e-9)
            selected = got['points'][5]
            self.assertEqual(selected['valid_utc'], JAN_SELECTED)
            self.assertEqual(round(selected['azimuth_deg'], 1), angles[2][0])
            self.assertEqual(utc(selected['valid_utc']).astimezone(ZoneInfo('America/St_Johns'))
                             .strftime('%Y-%m-%d %H:%M'), '2027-01-09 23:00')

    def test_missing_selected_instant_and_wrong_site(self):
        for spec, selected in ((replace(DEC, target='jupiter'), DEC_SELECTED),
                               (JAN, '2027-01-10T02:45:00Z')):
            self.assertEqual(sky_track(spec, selected, 'reference', NOW)['points'], [])
        with self.assertRaises(ValueError):
            sky_track(replace(JAN, site=replace(JAN.site, height_datum='synthetic datum')), JAN_SELECTED, 'reference', NOW)
        self.assertEqual(sky_track(JAN, JAN_SELECTED, 'replay', NOW)['points'], [])

    @patch(PATH, side_effect=simulated_moon)
    def test_moon_replay_cannot_fill_jupiter_and_receipt_and_expiry(self, _):
        self.assertEqual(sky_track(replace(DEC, target='jupiter'), DEC_SELECTED, 'replay', NOW)['points'], [])
        moon = sky_track(DEC, DEC_SELECTED, 'replay', NOW)
        self.assertTrue(moon['replay_eligible'])
        self.assertEqual(len(moon['points']), 4)
        self.assertEqual(moon['provenance']['evidence'], 'synthetic')
        early = replace(DEC, cutoff_utc='2026-12-22T18:10:59Z')
        self.assertEqual(sky_track(early, DEC_SELECTED, 'replay', NOW)['points'], [])
        self.assertTrue(sky_track(early, DEC_SELECTED, 'reference', NOW)['points'])
        reported_expires = utc(moon['provenance']['expires_utc'])
        for mode in ('reference', 'replay'):
            expired = sky_track(DEC, DEC_SELECTED, mode, reported_expires)
            self.assertEqual(expired['points'], [])
        self.assertEqual(sky_track(replace(DEC, setup_utc='2026-12-23T02:00:00Z'), DEC_SELECTED, 'replay', NOW)['points'], [])
        after_setup = sky_track(replace(DEC, setup_utc=DEC_SELECTED), DEC_SELECTED, 'replay', NOW)
        self.assertEqual(len(after_setup['points']), 3)

    def test_transit_timing_requires_separate_support(self):
        provenance = Provenance(
            'simulated timings', 'synthetic', 'UTC', 'topocentric', None, ('fixture',),
            'transit-contacts', JAN.start_utc, JAN.end_utc, None, '±1 minute',
            ('ingress', 'egress'), None, None, '2026-12-22T18:00:00Z', None, 'synthetic',
        )
        timing = TransitTiming('jupiter', JAN.site, 'shadow', 'simulated shadow',
                               JAN_SELECTED, '2027-01-10T02:40:00Z', provenance)
        self.assertIs(eligible_transit(JAN, 'shadow', timing, NOW), timing)
        self.assertIsNone(eligible_transit(JAN, 'feature', timing, NOW))
        self.assertIsNone(eligible_transit(JAN, 'shadow', None, NOW))
        centre = replace(timing, provenance=replace(provenance, support='exact-samples'))
        self.assertIsNone(eligible_transit(JAN, 'shadow', centre, NOW))
        late = replace(timing, provenance=replace(provenance, release_utc='2026-12-23T02:00:00Z'))
        self.assertIsNone(eligible_transit(JAN, 'shadow', late, NOW))

    def test_loopback_route_and_fixed_sites(self):
        client = TestClient(create_app())
        params = {'site': JAN.site.id, 'target': JAN.target, 'mode': 'reference', 'selected': JAN_SELECTED,
                  'start': JAN.start_utc, 'end': JAN.end_utc, 'cutoff': JAN.cutoff_utc}
        reply = client.get('/avalon/sky', params=params)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()['spec']['version'], 'event-spec/v1')
        self.assertEqual(reply.headers['Cache-Control'], 'no-store')
        self.assertEqual(client.get('/avalon/sky', params={**params, 'lat': '42'}).status_code, 400)
        self.assertEqual(client.get('/avalon/sky', headers={'sec-fetch-site': 'cross-site'},
                                    params=params).status_code, 403)
        self.assertEqual(client.get('/sky_view.mjs').headers['content-type'].split(';')[0], 'text/javascript')


if __name__ == '__main__':
    unittest.main()
