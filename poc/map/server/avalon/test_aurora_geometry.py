"""Deterministic readiness checks and optional read-only retained replay."""
from dataclasses import replace
from datetime import datetime, timezone
import json
import socket
import sys
import unittest
from unittest.mock import patch

from m4.cache import CAMPAIGN_CACHE

from .aurora_geometry import (
    Cell, Edition, Forecast, HEIGHTS_KM, ImmutableReader, _latest_stream,
    altitude_deg, readiness, retained_context, retained_town_forecast, sectors,
)
from .event_geometry import PUBLIC_SITES, utc


SITE = PUBLIC_SITES['st-johns']
CUTOFF = '2027-01-10T21:00:00Z'
TARGET = '2027-01-10T22:00:00Z'
READY_LATE = '2027-01-10T23:10:00Z'
RECEIVED_LATE = '2027-01-10T21:10:00Z'
NOW = utc('2027-01-10T21:15:00Z')
ORIGINAL = Forecast(
    SITE, Edition('simulated-oval', 'first', 'simulation', CUTOFF,
                  release_utc='2027-01-10T20:58:00Z'),
    '2027-01-10T20:50:00Z', TARGET,
    mode='solar_wind', quality='good', cell=Cell(53, 307, 40),
)
UPDATE = replace(ORIGINAL, edition=replace(ORIGINAL.edition, revision='late', complete_receipt_utc=RECEIVED_LATE),
                 valid_start_utc=READY_LATE)


def view(setup, *editions, cutoff=CUTOFF):
    return readiness(SITE, cutoff, setup, list(editions), now=NOW)


def simulated_replay():
    return dict(departure=view(READY_LATE, UPDATE, ORIGINAL),
                reassessment=view(READY_LATE, ORIGINAL, UPDATE, cutoff=RECEIVED_LATE))


def retained_replay():
    cache = ImmutableReader(CAMPAIGN_CACHE)
    cutoff = '2026-12-22T15:10:00Z'
    target = '2026-12-22T16:25:00Z'
    now = datetime.now(timezone.utc)
    with patch.object(socket.socket, 'connect', side_effect=AssertionError('offline replay')):
        views = {}
        for site_id, site in PUBLIC_SITES.items():
            forecast = retained_town_forecast(cache, site_id, target, cutoff, now=now)
            views[site_id] = readiness(site, cutoff, target, [forecast] if forecast else [], now=now)
        context = retained_context(cache, '2026-12-22T00:00:00Z', '2026-12-22T17:30:00Z',
                                   '2026-12-22T17:45:00Z', now=now)
    return dict(evidence='local retained model and upstream/context products', read_utc=now.isoformat(),
                public_towns=views, context=context)


class AuroraGeometryTests(unittest.TestCase):
    def test_height_scenarios_on_sphere(self):
        self.assertEqual([f'{altitude_deg(700, h):.2f}' for h in HEIGHTS_KM],
                         ['5.70', '12.55', '14.72'])
        ray = sectors(SITE, Cell(SITE.latitude_deg, SITE.longitude_deg % 360, 0))[0]
        self.assertEqual(ray['altitude_deg'], 90)
        self.assertIsNone(ray['azimuth_deg'])
        self.assertIsNone(ray['compass_sector'])
        self.assertIsNone(ray['uncertainty_deg'])
        with self.assertRaises(ValueError):
            altitude_deg(-1, 200)

    def test_instant_expired_with_late_revision_excluded(self):
        saved = view(READY_LATE, ORIGINAL)
        replay = simulated_replay()
        self.assertEqual(replay['departure'], saved)
        self.assertEqual(saved['status'], 'expired-before-setup')
        self.assertEqual(saved['minutes_from_setup_to_target'], -70)
        self.assertFalse(saved['forecast_at_setup'])
        self.assertEqual(saved['setup_local'], '2027-01-10T19:40:00-03:30')
        self.assertEqual(view(TARGET, ORIGINAL)['status'], 'documented-at-setup')
        self.assertEqual(view('2027-01-10T21:30:00Z', ORIGINAL)['status'], 'target-after-setup')
        self.assertTrue(replay['reassessment']['forecast_at_setup'])
        self.assertEqual(replay['reassessment']['forecast']['edition']['revision'], 'late')

    def test_documented_half_open_interval_and_kp_fallback(self):
        interval = replace(ORIGINAL, valid_end_utc=READY_LATE)
        self.assertTrue(view('2027-01-10T18:00:00-05:00', interval)['forecast_at_setup'])
        self.assertFalse(view(READY_LATE, interval)['forecast_at_setup'])
        fallback = replace(ORIGINAL, observed_utc=CUTOFF, valid_start_utc=CUTOFF,
                           edition=replace(ORIGINAL.edition, release_utc=CUTOFF), mode='kp')
        self.assertTrue(view(CUTOFF, fallback)['contemporaneous_at_setup'])
        self.assertFalse(view(CUTOFF, fallback)['forecast_at_setup'])
        self.assertFalse(view(TARGET, fallback)['contemporaneous_at_setup'])
        self.assertEqual(view(TARGET, replace(fallback, valid_start_utc=TARGET))['status'],
                         'invalid-time-support')

    def test_unknown_mode_missing_receipt_expiry_and_site_mismatch(self):
        for forecast in (replace(ORIGINAL, mode='unknown'), replace(ORIGINAL, quality=None),
                         replace(ORIGINAL, edition=replace(ORIGINAL.edition, release_utc=None))):
            self.assertEqual(view(TARGET, forecast)['status'], 'unverified-forecast')
        for forecast in (
            replace(ORIGINAL, edition=replace(ORIGINAL.edition, complete_receipt_utc=None)),
            replace(ORIGINAL, edition=replace(ORIGINAL.edition, expires_utc=NOW.isoformat())),
            replace(ORIGINAL, site=PUBLIC_SITES['whitbourne']),
        ):
            masked = view(TARGET, forecast)
            self.assertEqual(masked['status'], 'unavailable')
            self.assertIsNone(masked['forecast'])
            self.assertEqual(masked['sectors'], [])
        self.assertEqual(view(TARGET, ORIGINAL, replace(ORIGINAL, cell=None))['status'],
                         'ambiguous-edition')
        with self.assertRaises(ValueError):
            view(TARGET, ORIGINAL, cutoff=TARGET)

    def test_active_stream_keeps_native_flags_without_a_pair(self):
        rows = [
            dict(time_tag='2027-01-10T20:50:00', source='MAG', active=True, max_data_flag=1),
            dict(time_tag='2027-01-10T20:51:00', source='OTHER', active=False),
            dict(time_tag='2027-01-10T20:54:00', source='MAG', active=True, max_data_flag=3),
            dict(time_tag='2027-01-10T20:54:00', source='MAG', active=True, max_data_flag=4),
            dict(time_tag='2027-01-10T21:01:00', source='LATE', active=True),
        ]
        result = _latest_stream(json.dumps(rows).encode(), utc(CUTOFF), ('bt',))
        self.assertEqual(result, dict(observed_utc='2027-01-10T20:50:00Z', active_source='MAG',
                                      native_quality={'max_data_flag': 1}, native_values={'bt': None}))


if __name__ == '__main__':
    if '--retained' in sys.argv:
        print(json.dumps(retained_replay(), indent=2, ensure_ascii=False))
    elif '--simulation' in sys.argv:
        print(json.dumps(simulated_replay()))
    else:
        unittest.main()
