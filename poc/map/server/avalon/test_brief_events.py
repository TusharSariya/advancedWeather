from dataclasses import asdict, replace
from datetime import timedelta
import json
import sys
import unittest

from poc.map.server.avalon.brief_events import (
    PassSample, PropagatedPass, ShadowDisplacement, ShadowPrediction, ShadowSite,
    illuminated_pass, occultation,
)
from poc.map.server.avalon.event_geometry import FRAME, EventSpec, PUBLIC_SITES, Provenance, stamp, utc


START = '2027-01-10T01:00:00Z'
END = '2027-01-10T02:00:00Z'
CUTOFF = '2027-01-10T00:30:00Z'
NOW = utc(CUTOFF)
SITES = tuple(PUBLIC_SITES.values())
OCCULT_SPECS = tuple(EventSpec('synthetic-star', site, CUTOFF, START, END) for site in SITES)
PASS_SPEC = EventSpec('synthetic-100123', SITES[0], CUTOFF, '2027-01-10T01:20:00Z', '2027-01-10T01:22:00Z')


def provenance(support, start, end, frame, cadence=None):
    return Provenance('simulated geometry', 'synthetic', 'UTC', frame, None, ('fixture-v1',),
                      support, start, end, cadence, 'Declared synthetic timing error', None, None,
                      '2027-01-09T23:00:00Z', '2027-01-10T00:00:00Z', None, 'synthetic')


SHADOW = ShadowPrediction(
    OCCULT_SPECS[0].target, '2027-01-10T01:21:05.500000Z', 5, 2,
    (ShadowSite(SITES[0], 8, 2), ShadowSite(SITES[1], 12, 5)), 0.25,
    provenance('linear-circular-shadow', START, END, 'synthetic local along/cross track'),
)
DRAW = ShadowDisplacement('synthetic-world-01', 8, 2)
PASS = PropagatedPass(
    PASS_SPEC.target, PASS_SPEC.site, '2027-01-09T12:00:00Z', 86400, 1,
    tuple(PassSample(stamp(utc(PASS_SPEC.start_utc) + timedelta(seconds=t)),
                     45 - abs(t - 60), max(35 - t, t - 55))
          for t in range(0, 121, 10)),
    provenance('piecewise-linear-pass', PASS_SPEC.start_utc, PASS_SPEC.end_utc, FRAME, 10),
)


def shadow_replay(prediction=SHADOW, displacement=DRAW, specs=OCCULT_SPECS):
    return occultation(specs, prediction, displacement, NOW, max_timing_error_seconds=1)


def pass_replay(source=PASS, spec=PASS_SPEC):
    return illuminated_pass(spec, source, NOW, max_timing_error_seconds=10)


def trace():
    return {
        'weather_frame_times_utc': [START, END],
        'simulated': {
            'occultation': shadow_replay(),
            'illuminated_pass': pass_replay(),
            'coarse_occultation': shadow_replay(replace(SHADOW, timing_uncertainty_seconds=60)),
            'stale_pass': pass_replay(replace(PASS, element_epoch_utc='2027-01-08T12:00:00Z')),
        },
        'retained': {
            'occultation': shadow_replay(None),
            'illuminated_pass': pass_replay(None),
        },
    }


class BriefEventsTest(unittest.TestCase):
    def test_five_seconds_between_weather_frames_and_two_site_realization(self):
        result = shadow_replay()
        self.assertEqual(result['realization'], asdict(DRAW))
        first, second = result['sites'].values()
        self.assertEqual(result['status'], 'resolved')
        self.assertEqual(first['contacts'], {
            'ingress_utc': '2027-01-10T01:21:03Z', 'egress_utc': '2027-01-10T01:21:08Z',
        })
        self.assertEqual(first['interval']['duration_seconds'], 5)
        self.assertEqual(second['interval']['duration_seconds'], 4)
        self.assertEqual(second['contacts'], {
            'ingress_utc': '2027-01-10T01:21:05.500000Z', 'egress_utc': '2027-01-10T01:21:09.500000Z',
        })
        shifted = shadow_replay(displacement=replace(DRAW, along_track_km=10, cross_track_km=3))
        for site, original in result['sites'].items():
            midpoint = lambda row: utc(row['contacts']['ingress_utc']) + timedelta(
                seconds=row['interval']['duration_seconds'] / 2)
            self.assertEqual(midpoint(shifted['sites'][site]) - midpoint(original), timedelta(seconds=-1))
        self.assertLess(shifted['sites'][SITES[0].id]['interval']['duration_seconds'], 5)
        self.assertGreater(shifted['sites'][SITES[1].id]['interval']['duration_seconds'], 4)

    def test_reject_per_site_draw_and_mismatched_window(self):
        per_site = {SITES[0].id: DRAW, SITES[1].id: replace(DRAW, cross_track_km=3)}
        with self.assertRaisesRegex(ValueError, 'shared along-track and cross-track'):
            shadow_replay(displacement=per_site)
        with self.assertRaisesRegex(ValueError, 'one cutoff'):
            shadow_replay(specs=(OCCULT_SPECS[0], replace(OCCULT_SPECS[1], cutoff_utc=START)))

    def test_coarse_weather_is_unresolved(self):
        prediction = replace(SHADOW, provenance=replace(SHADOW.provenance, support='weather-frames'))
        self.assertEqual(shadow_replay(prediction)['reason'], 'unsupported-event-timing')
        prediction = replace(SHADOW, timing_uncertainty_seconds=60)
        self.assertEqual(shadow_replay(prediction)['reason'], 'insufficient-timing-precision')
        self.assertEqual(shadow_replay(prediction)['sites'], {})
        self.assertEqual(shadow_replay()['sites'][SITES[0].id]['status'], 'resolved')

    def test_weather_free_shadow_outside_grazing_and_setup(self):
        outside = shadow_replay(displacement=replace(DRAW, cross_track_km=-1))
        self.assertEqual(outside['sites'][SITES[1].id]['status'], 'outside-modeled-shadow')
        grazing = shadow_replay(displacement=replace(DRAW, cross_track_km=0))
        self.assertEqual(grazing['sites'][SITES[1].id]['reason'], 'grazing-contact-unresolved')
        setup = replace(OCCULT_SPECS[0], setup_utc='2027-01-10T01:21:03.000001Z')
        result = shadow_replay(specs=(setup, OCCULT_SPECS[1]))
        self.assertFalse(result['sites'][SITES[0].id]['usable'])
        self.assertTrue(result['sites'][SITES[1].id]['usable'])

    def test_pass_resolves_contacts_and_clips_illumination(self):
        result = pass_replay()
        self.assertEqual(result['status'], 'resolved')
        self.assertEqual(result['element_epoch_utc'], PASS.element_epoch_utc)
        self.assertEqual(result['rise_utc'], '2027-01-10T01:20:15Z')
        self.assertEqual(result['culmination_utc'], '2027-01-10T01:21:00Z')
        self.assertEqual(result['set_utc'], '2027-01-10T01:21:45Z')
        intervals = result['illuminated_intervals']
        self.assertEqual([(row['start_utc'], row['end_utc'], row['duration_seconds']) for row in intervals], [
            (result['rise_utc'], '2027-01-10T01:20:35Z', 20),
            ('2027-01-10T01:20:55Z', result['set_utc'], 50),
        ])
        setup = '2027-01-10T01:21:10Z'
        usable = pass_replay(spec=replace(PASS_SPEC, setup_utc=setup))['usable_intervals']
        self.assertEqual(usable, [{'start_utc': setup, 'end_utc': result['set_utc'], 'duration_seconds': 35}])

    def test_stale_elements_retain_epoch_and_withhold_pass(self):
        stale = '2027-01-08T12:00:00Z'
        result = pass_replay(replace(PASS, element_epoch_utc=stale))
        self.assertEqual(result['stale_data_reasons'], ['event-window-exceeds-element-age-limit'])
        self.assertEqual(result['element_epoch_utc'], stale)
        self.assertIsNone(result['rise_utc'])
        self.assertIsNone(result['illuminated_intervals'])
        before_epoch = pass_replay(replace(PASS, element_epoch_utc=PASS_SPEC.end_utc))
        self.assertEqual(before_epoch['stale_data_reasons'], ['event-window-starts-before-element-epoch'])

    def test_pass_rejects_coarse_gapped_unbracketed_and_ambiguous_inputs(self):
        cases = (
            (replace(PASS, provenance=replace(PASS.provenance, cadence_seconds=30)), 'insufficient-timing-precision'),
            (replace(PASS, samples=PASS.samples[:3] + PASS.samples[4:]), 'insufficient-timing-precision'),
            (replace(PASS, samples=PASS.samples[1:]), 'event-window-not-bracketed'),
            (replace(PASS, samples=PASS.samples[:7] + (replace(PASS.samples[7], altitude_deg=45),)
                     + PASS.samples[8:]), 'culmination-unresolved'),
            (replace(PASS, samples=(replace(PASS.samples[0], altitude_deg=1),) + PASS.samples[1:]),
             'single-complete-pass-unverified'),
        )
        for source, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(pass_replay(source)['reason'], reason)

    def test_pass_distinguishes_known_dark_from_unavailable_illumination(self):
        dark = tuple(replace(row, sunlight_clearance_deg=-1) for row in PASS.samples)
        self.assertEqual(pass_replay(replace(PASS, samples=dark))['illuminated_intervals'], [])
        self.assertIsNone(pass_replay(None)['illuminated_intervals'])

    def test_receipt_release_and_expiry(self):
        cases = (
            ('complete_receipt_utc', None, 'Complete receipt by the cutoff is unverified.'),
            ('complete_receipt_utc', START, 'Complete receipt by the cutoff is unverified.'),
            ('release_utc', START, 'Source release is after the cutoff.'),
            ('expires_utc', CUTOFF, 'Retained source has expired.'),
        )
        for field, value, reason in cases:
            with self.subTest(field=field, value=value):
                self.assertEqual(shadow_replay(replace(SHADOW, provenance=replace(
                    SHADOW.provenance, **{field: value})))['reason'], reason)
                self.assertEqual(pass_replay(replace(PASS, provenance=replace(
                    PASS.provenance, **{field: value})))['reason'], reason)

    def test_observer_target_and_missing_inputs(self):
        self.assertEqual(shadow_replay(replace(SHADOW, sites=SHADOW.sites[:1]))['reason'],
                         'shadow-event-or-observer-mismatch')
        self.assertEqual(pass_replay(replace(PASS, site=SITES[1]))['reason'],
                         'pass-target-observer-or-frame-mismatch')
        self.assertEqual(shadow_replay(None)['reason'], 'local-shadow-prediction-unavailable')
        self.assertEqual(pass_replay(None)['reason'], 'local-pass-geometry-unavailable')


if __name__ == '__main__':
    if '--trace' in sys.argv:
        print(json.dumps(trace(), indent=2))
    else:
        unittest.main()
