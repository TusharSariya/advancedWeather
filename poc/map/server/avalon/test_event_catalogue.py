"""Combined adapter evidence used by the Avalon Sky inspector."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from .aurora_geometry import Cell, Edition, Forecast
from .event_catalogue import AURORA_RETAINED, EVENT_CLASSES, event_record
from .event_geometry import PUBLIC_SITES, utc
from .routes import register


EXAMPLES = {
    'jupiter': ('2027-01-10T02:30Z', '2026-12-23T01:00Z'),
    'solar-eclipse': ('2026-12-24T18:02Z', '2026-12-23T01:00Z'),
    'lunar-eclipse': ('2026-12-24T18:02Z', '2026-12-23T01:00Z'),
    'aurora': ('2027-01-10T22:00Z', '2027-01-10T21:00Z'),
    'field': ('2027-01-11T00:00Z', '2027-01-09T21:00Z'),
    'radiant': ('2027-01-11T00:00Z', '2027-01-09T21:00Z'),
    'comet': ('2027-01-11T00:00Z', '2027-01-09T21:00Z'),
    'occultation': ('2027-01-10T01:21Z', '2027-01-10T00:30Z'),
    'illuminated-pass': ('2027-01-10T01:21Z', '2027-01-10T00:30Z'),
}


def example(event, site='st-johns', evidence='simulation', **overrides):
    selected, cutoff = EXAMPLES[event]
    inputs = dict(selected=selected, cutoff=cutoff, now=utc('2026-12-23T03:00:00Z'))
    inputs.update(overrides)
    return event_record(site, event, evidence, **inputs)


class EventCatalogueTest(unittest.TestCase):
    def test_jupiter_two_towns_and_date_change(self):
        for site, expected in (('st-johns', '108.1'), ('whitbourne', '107.3')):
            record = example('jupiter', site, 'retained')
            self.assertEqual(record['event_class'], 'planet')
            data = record['geometry']
            selected = next(point for point in data['points'] if point['valid_utc'] == record['selected_utc'])
            self.assertEqual(f"{selected['azimuth_deg']:.1f}", expected)
            self.assertEqual(data['transits'], {'feature': None, 'shadow': None})
            self.assertFalse(data['replay_eligible'])
            missing = example('jupiter', site, 'retained', selected='2026-12-23T01:00Z')
            self.assertEqual(missing['geometry']['points'], [])

    def test_eclipse_contacts_are_site_specific(self):
        first = example('solar-eclipse')['geometry']
        self.assertEqual(first['support']['central']['duration_seconds'], 120)
        other = example('solar-eclipse', 'whitbourne')['geometry']
        self.assertEqual(other['status'], 'partial-only')
        self.assertEqual(set(other['contacts']), {'C1', 'C4'})
        first = example('lunar-eclipse')['geometry']
        self.assertEqual(first['status'], 'below-horizon')
        other = example('lunar-eclipse', 'whitbourne')['geometry']
        self.assertEqual(other['phases']['total']['above_horizon_intervals'][0]['duration_seconds'], 23)

    def test_separate_aurora_revisions_and_height_scenarios(self):
        early = example('aurora')['geometry']
        self.assertTrue(early['forecast_at_setup'])
        self.assertEqual([round(ray['altitude_deg'], 2) for ray in early['sectors']], [5.70, 12.55, 14.72])
        saved = example('aurora', setup='2027-01-10T23:10Z')['geometry']
        self.assertEqual(saved['status'], 'expired-before-setup')
        self.assertEqual(saved['minutes_from_setup_to_target'], -70)
        self.assertFalse(saved['forecast_at_setup'])
        self.assertEqual(saved['sectors'], [])
        self.assertEqual(saved['forecast']['edition']['revision'], 'first')
        reassessed = example('aurora', cutoff='2027-01-10T21:10Z', setup='2027-01-10T23:10Z')['geometry']
        self.assertTrue(reassessed['forecast_at_setup'])
        self.assertEqual(reassessed['forecast']['edition']['revision'], 'late')
        superseded = example('aurora', cutoff='2027-01-10T21:10Z')['geometry']
        self.assertEqual(superseded['status'], 'target-after-setup')
        self.assertEqual(superseded['sectors'], [])

    def test_retained_native_zero_and_unverified_forecast(self):
        zero = Forecast(PUBLIC_SITES['st-johns'],
                        Edition('swpc-ovation', 'test-zero', 'fixture', '2026-12-22T15:09Z'),
                        '2026-12-22T15:03Z', AURORA_RETAINED, cell=Cell(48, 307, 0))
        for forecast, status in (
            (zero, 'unverified-forecast'),
            (replace(zero, edition=replace(zero.edition, expires_utc='2026-12-23T03:00Z')), 'unavailable'),
            (replace(zero, edition=replace(zero.edition, complete_receipt_utc='2026-12-22T15:11Z')), 'unavailable'),
            (replace(zero, site=PUBLIC_SITES['whitbourne']), 'unavailable'),
            (None, 'unavailable'),
        ):
            with self.subTest(status=status, forecast=forecast):
                with patch('poc.map.server.avalon.event_catalogue.retained_town_forecast', return_value=forecast):
                    data = example('aurora', evidence='retained', selected=AURORA_RETAINED,
                                   cutoff='2026-12-22T15:10Z')['geometry']
                self.assertEqual(data['status'], status)
                self.assertFalse(data['forecast_at_setup'])
                if status == 'unverified-forecast':
                    self.assertEqual(data['forecast']['cell']['native_intensity'], 0)
                else:
                    self.assertIsNone(data['forecast'])
                    self.assertEqual(data['sectors'], [])

    def test_objects_resolve_and_reject_late_cutoff_receipt(self):
        for event, key, expected in (('field', 'major_diameter_deg', 1.2),
                                     ('radiant', 'ra_deg', 21), ('comet', 'absolute_magnitude_parameter', 9)):
            with self.subTest(event=event):
                first = example(event)['geometry']
                other = example(event, 'whitbourne')['geometry']
                self.assertEqual(first['identity'], other['identity'])
                self.assertEqual(first['context'][key], expected)
                self.assertNotEqual(first['points'], other['points'])
                late = example(event, cutoff='2027-01-09T20:59Z')['geometry']
                self.assertEqual(late['points'], [])
                self.assertIn('receipt', late['reason'])

    def test_brief_events_keep_fractional_times_and_site_masks(self):
        shadow = example('occultation')['geometry']
        self.assertEqual(shadow, example('occultation', 'whitbourne')['geometry'])
        self.assertEqual(shadow['sites']['st-johns']['interval']['duration_seconds'], 5)
        self.assertEqual(shadow['sites']['whitbourne']['contacts']['ingress_utc'],
                         '2027-01-10T01:21:05.500000Z')
        flyby = example('illuminated-pass')['geometry']
        self.assertEqual([i['duration_seconds'] for i in flyby['illuminated_intervals']], [20, 50])
        wrong_site = example('illuminated-pass', 'whitbourne')
        self.assertEqual(wrong_site['reason'], 'pass-target-observer-or-frame-mismatch')
        self.assertIsNone(wrong_site['geometry']['rise_utc'])

    def test_loopback_route_matches_shared_geometry_and_rejects_coordinates(self):
        app = FastAPI()
        register(app)
        client = TestClient(app)
        endpoint = '/avalon/events'
        for event, (selected, cutoff) in EXAMPLES.items():
            params = dict(site='st-johns', event=event, selected=selected, cutoff=cutoff,
                          evidence='retained' if event == 'jupiter' else 'simulation')
            with self.subTest(event=event):
                result = client.get(endpoint, params=params)
                self.assertEqual(result.status_code, 200, result.text)
                self.assertEqual(result.headers['cache-control'], 'no-store')
                expected = example(event, evidence=params['evidence'])
                self.assertEqual(result.json(), jsonable_encoder(expected))
        self.assertEqual(client.get(endpoint, params={**params, 'latitude': '47'}).status_code, 400)
        self.assertEqual(client.get(endpoint, params={**params, 'site': 'device'}).status_code, 400)
        self.assertEqual(client.get(endpoint, params={**params, 'selected': '2027-01-10T01:21'}).status_code, 400)
        self.assertEqual(client.get(endpoint, params=[*params.items(), ('site', 'whitbourne')]).status_code, 400)
        self.assertEqual(client.get(endpoint, params=params, headers={'sec-fetch-site': 'cross-site'}).status_code, 403)
        self.assertEqual(client.get('/event_inspector.mjs').headers['content-type'].split(';')[0], 'text/javascript')

    def test_explicit_source_gaps_and_invalid_input(self):
        self.assertEqual(len(set(EVENT_CLASSES.values())), 8)
        for event in set(EXAMPLES) - {'jupiter', 'aurora'}:
            self.assertIsNone(example(event, evidence='retained', cutoff='2026-12-23T01:00Z')['geometry'])
        with self.assertRaises(KeyError):
            example('field', 'private-site')
        with self.assertRaises(ValueError):
            example('field', evidence='unknown')
        with self.assertRaises(ValueError):
            example('field', cutoff='2027-02-01T00:00Z')


if __name__ == '__main__':
    unittest.main()
