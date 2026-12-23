"""Synthetic integration of geometry adapters, dated episodes and optical response."""

from dataclasses import replace
from datetime import timedelta
from math import log, sqrt
from socket import socket
import unittest
from unittest.mock import patch

from .event_geometry import EventSpec, PUBLIC_SITES, TransitTiming, stamp, utc
from .observing_methods import Bounds, ExposureSegment
from .test_aurora_geometry import CUTOFF as AURORA_CUTOFF, ORIGINAL, TARGET as AURORA_TARGET
from .test_brief_events import DRAW, OCCULT_SPECS, PASS, PASS_SPEC, SHADOW, provenance
from .test_eclipse_geometry import CUTOFF, END, START, lunar_fixture, moon_fixture, solar_fixture
from .test_object_geometry import COMET, FIELD, MID, RADIANT, RECEIPT
from .test_observing_methods import BAND, measure, sample
from .v4_detection import (
    Aurora, Camera, Episode, Lunar, Object, Occultation, Planet, Satellite, Solar,
    Telescope, Visual, count_detections, detect,
)
from .v4_exposures import Margin, Outcome, Segment, Window, clearance

SITE = PUBLIC_SITES['st-johns']
VISUAL = Visual(.2)
CAMERA = Camera(BAND, 4, 2, 20, 90, 2, 3)
TELESCOPE = Telescope(.2, 2)


def window(start, end=None):
    start = utc(start)
    return Window(start, utc(end) if end else start + timedelta(seconds=4))


def episode(spec, time, component, *, scenario='fixture', depth=log(2)):
    observations = sample(time.start, depth=depth)
    path = replace(observations.path, identity=replace(
        observations.path.identity, site_id=spec.site.id, scenario_id=scenario,
    ), provider_cover_fraction=.9)
    return Episode(time, scenario, spec.site.id, spec.target, component,
                   (ExposureSegment(time.start, time.end, replace(observations, path=path)),))


def clear(spec, support=None, contacts=()):
    event = window(spec.start_utc, spec.end_utc)
    margin = Margin(1, 1)
    spans = (Segment(event, margin, margin),) if support is None else support
    return clearance(event, (spans,), contacts=contacts)


def replay(spec, goal, capture, equipment=VISUAL, path=None):
    return detect(spec, goal, capture, equipment, path or clear(spec), now=utc(spec.cutoff_utc))


class DetectionTest(unittest.TestCase):
    def setUp(self):
        offline = patch.object(socket, 'connect', side_effect=AssertionError('offline fixture'))
        offline.start()
        self.addCleanup(offline.stop)

    def test_planet_and_transit_require_independent_timing(self):
        spec = EventSpec('jupiter', SITE, RECEIPT, '2027-01-10T00:00:00Z', '2027-01-10T03:00:00Z')
        capture = episode(spec, window('2027-01-10T01:00:00Z'), 'shadow')
        p = provenance('transit-contacts', spec.start_utc, spec.end_utc, 'topocentric')
        timing = TransitTiming(spec.target, SITE, 'shadow', 'shadow', '2027-01-10T00:59:30Z',
                               '2027-01-10T01:00:30Z', p)
        # Move the comparison cutoff after the synthetic receipt.
        spec = replace(spec, cutoff_utc='2027-01-10T00:00:00Z')
        goal = Planet('shadow', 'shadow', timing, .5)
        self.assertEqual(replay(spec, goal, capture, TELESCOPE).outcome, Outcome.PASS)
        for unsupported in (replace(goal, timing=None), replace(goal, timing_error_seconds=None),
                            replace(goal, timing=replace(timing, kind='feature')),
                            replace(goal, timing=replace(timing, provenance=replace(
                                p, complete_receipt_utc='2027-01-10T00:00:01Z')))):
            self.assertEqual(replay(spec, unsupported, capture).outcome, Outcome.UNKNOWN)

        exact = replace(p, support='exact-samples', cadence_seconds=1800)
        def retained_fixture(spec, instant, source_window):
            point = {'valid_utc': stamp(instant), 'azimuth_deg': 100, 'altitude_deg': 40}
            return point, exact, p.complete_receipt_utc

        adapter = 'poc.map.server.avalon.event_geometry.retained_position'
        with patch(adapter, side_effect=retained_fixture):
            result = replay(spec, Planet('belt'), replace(capture, component='belt'), TELESCOPE)
        self.assertEqual(result.outcome, Outcome.PASS)
        self.assertEqual(result.geometry['provenance']['evidence'], 'synthetic')

    def test_solar_protection_and_polar_limb_are_separate(self):
        spec = EventSpec('sun', SITE, CUTOFF, START, END)
        capture = episode(spec, window('2026-12-24T18:02:00Z'), 'total')
        track = solar_fixture(SITE)
        self.assertEqual(replay(spec, Solar(track, 'total', True), capture).outcome, Outcome.PASS)
        unsafe = replay(spec, Solar(track, 'total'), capture)
        self.assertEqual((unsafe.outcome, unsafe.reason), (Outcome.UNKNOWN, 'solar-protection-unsupported'))
        self.assertEqual(unsafe.method_traces, ())
        with self.assertRaises(ValueError):
            replay(spec, Planet('total'), capture, TELESCOPE)
        polar = replace(track, grazing=True, lunar_latitude_range_deg=(75, 80),
                        limb_latitude_range_deg=(-60, 60), limb_model='SLDEM2015')
        missing = replay(spec, Solar(polar, 'total', True), capture)
        self.assertEqual((missing.outcome, missing.reason),
                         (Outcome.UNKNOWN, 'lunar-limb-latitude-outside-coverage'))
        self.assertIsNone(missing.geometry['contacts'])

    def test_lunar_phase_uses_selected_horizon_and_separate_brightness(self):
        spec = EventSpec('moon', SITE, CUTOFF, START, END)
        moon = moon_fixture(SITE, crossing=True)
        capture = episode(spec, window('2026-12-24T18:03:00Z'), 'partial')
        goal = Lunar(lunar_fixture(), moon, 'partial')
        self.assertEqual(replay(spec, goal, capture).outcome, Outcome.PASS)
        below = replace(goal, moon=moon_fixture(SITE))
        self.assertEqual(replay(spec, below, capture).outcome, Outcome.FAIL)
        row = capture.segments[0]
        no_brightness = replace(capture, segments=(replace(
            row, sample=replace(row.sample, target_excess_radiance=None)),))
        result = replay(spec, goal, no_brightness)
        self.assertEqual((result.outcome, result.reason), (Outcome.UNKNOWN, 'contrast_unknown'))

    def test_aurora_episode_validity_expiry_and_zero_lead(self):
        spec = EventSpec('aurora', SITE, AURORA_CUTOFF, AURORA_TARGET, '2027-01-10T23:10:00Z')
        good = replace(ORIGINAL, valid_end_utc='2027-01-10T23:00:00Z')
        capture = episode(spec, window('2027-01-10T22:30:00Z'), '110 km')
        self.assertEqual(replay(spec, Aurora((good,), 110), capture).outcome, Outcome.PASS)
        late = replace(capture, window=window('2027-01-10T23:00:00Z'), segments=())
        result = replay(spec, Aurora((good,), 110), late)
        self.assertEqual((result.outcome, result.reason), (Outcome.UNKNOWN, 'expired-before-setup'))
        too_short = replace(good, edition=replace(good.edition, expires_utc='2027-01-10T22:30:02Z'))
        result = replay(spec, Aurora((too_short,), 110), capture)
        self.assertEqual(result.reason, 'aurora-expires-during-episode')
        kp = replace(ORIGINAL, valid_start_utc=ORIGINAL.observed_utc, mode='kp')
        result = replay(spec, Aurora((kp,), 110), capture)
        self.assertEqual((result.outcome, result.reason), (Outcome.UNKNOWN, 'zero-lead'))

    def test_object_classes_require_feature_optics(self):
        for obj, component in ((FIELD, 'field'), (RADIANT, 'track'), (COMET, 'tail'), (COMET, 'coma')):
            with self.subTest(component=component):
                spec = EventSpec(obj.identity.id, SITE, RECEIPT, MID, obj.provenance.valid_end_utc)
                capture = episode(spec, window(MID), component)
                self.assertEqual(replay(spec, Object(obj, component), capture).outcome, Outcome.PASS)
                unsupported = replace(obj, provenance=replace(obj.provenance, support='unqualified'))
                self.assertEqual(replay(spec, Object(unsupported, component), capture).outcome,
                                 Outcome.UNKNOWN)
                with self.assertRaises(ValueError):
                    replay(spec, Object(obj, component), replace(capture, component='unmatched'))

    def test_occultation_and_satellite_subframe_support(self):
        spec, other = OCCULT_SPECS
        capture = episode(spec, window('2027-01-10T01:21:02Z', '2027-01-10T01:21:09Z'),
                          'contacts', scenario=DRAW.realization_id)
        goal = Occultation(other, SHADOW, DRAW, 1)
        result = replay(spec, goal, capture)
        self.assertEqual(result.outcome, Outcome.PASS)
        self.assertTrue(result.geometry['sites'][other.site.id]['contacts'])
        marginal = episode(spec, window('2027-01-10T01:21:03Z', '2027-01-10T01:21:09Z'),
                           'contacts', scenario=DRAW.realization_id)
        self.assertEqual(replay(spec, goal, marginal).outcome, Outcome.UNKNOWN)
        outside = replace(DRAW, cross_track_km=20)
        self.assertEqual(replay(spec, replace(goal, displacement=outside), capture).outcome,
                         Outcome.FAIL)
        goal = Satellite(PASS, 10)
        sunlit = episode(PASS_SPEC, window('2027-01-10T01:21:00Z'), 'trail')
        shaded = episode(PASS_SPEC, window('2027-01-10T01:20:45Z'), 'trail')
        self.assertEqual(replay(PASS_SPEC, goal, sunlit).outcome, Outcome.PASS)
        self.assertEqual(replay(PASS_SPEC, goal, shaded).outcome, Outcome.FAIL)

    def test_mode_response_counts_transmission_and_background_once(self):
        spec = EventSpec(FIELD.identity.id, SITE, RECEIPT, MID, FIELD.provenance.valid_end_utc)
        goal = Object(FIELD, 'field')
        capture = episode(spec, window(MID), 'field')
        visual = replay(spec, goal, capture)
        camera = replay(spec, goal, capture, CAMERA)
        self.assertEqual(measure(visual.method_traces[0], 'contrast').bounds, Bounds(.3, .3))
        self.assertEqual(measure(camera.method_traces[0], 'signal').bounds, Bounds(20, 20))
        self.assertEqual(measure(camera.method_traces[0], 'charge').bounds, Bounds(60, 60))
        self.assertEqual(camera.snr, Bounds(20 / sqrt(69), 20 / sqrt(69)))
        for mode in (VISUAL, CAMERA, TELESCOPE):
            self.assertEqual(replay(spec, goal, capture, mode).outcome, Outcome.PASS)
        self.assertEqual(replay(spec, goal, capture, replace(CAMERA, min_snr=3)).outcome, Outcome.FAIL)
        segment = capture.segments[0]
        no_seeing = replace(capture, segments=(replace(segment, sample=replace(segment.sample, seeing=None)),))
        result = replay(spec, goal, no_seeing, TELESCOPE)
        self.assertEqual((result.outcome, result.reason), (Outcome.UNKNOWN, 'blur_unknown'))
        self.assertEqual(replay(spec, goal, no_seeing).outcome, Outcome.PASS)

    def test_masked_clearance_contacts_and_optical_gaps(self):
        spec = EventSpec(FIELD.identity.id, SITE, RECEIPT, MID, FIELD.provenance.valid_end_utc)
        goal = Object(FIELD, 'field')
        capture = episode(spec, window(MID), 'field')
        missing = replay(spec, goal, capture, path=clear(spec, (), (capture.window.start,)))
        self.assertEqual(missing.outcome, Outcome.UNKNOWN)
        contact = capture.window.end + timedelta(seconds=1)
        miss = replay(spec, goal, capture, path=clear(spec, contacts=(contact,)))
        self.assertEqual(miss.outcome, Outcome.FAIL)
        for mode in (VISUAL, CAMERA, TELESCOPE):
            masked = replace(capture, segments=(replace(capture.segments[0], sample=None),))
            self.assertEqual(replay(spec, goal, masked, mode).outcome, Outcome.UNKNOWN)

    def test_collection_tracks_or_frames_preserve_unknown(self):
        for obj, component in ((RADIANT, 'track'), (FIELD, 'field')):
            with self.subTest(component=component):
                goal = Object(obj, component)
                spec = EventSpec(obj.identity.id, SITE, RECEIPT, MID, obj.provenance.valid_end_utc)
                first = episode(spec, window(MID), component)
                second = episode(spec, Window(first.window.end, first.window.end + timedelta(seconds=4)),
                                 component)
                passed = replay(spec, goal, first, CAMERA)
                unknown = replay(spec, goal, replace(second, segments=()), CAMERA)
                rows = (passed, unknown)
                self.assertEqual(count_detections(rows, 1, complete=True), Outcome.PASS)
                self.assertEqual(count_detections(rows, 2, complete=True), Outcome.UNKNOWN)
                self.assertEqual(count_detections(rows, 3, complete=True), Outcome.FAIL)
                self.assertEqual(count_detections(rows, 3, complete=False), Outcome.UNKNOWN)
                with self.assertRaises(ValueError):
                    count_detections((passed, passed), 2, complete=True)

    def test_rejects_identity_overlap_mode_and_threshold_mismatch(self):
        spec = EventSpec(FIELD.identity.id, SITE, RECEIPT, MID, FIELD.provenance.valid_end_utc)
        goal = Object(FIELD, 'field')
        capture = episode(spec, window(MID), 'field')
        for invalid in (replace(capture, target='wrong'), replace(capture, site_id='wrong'),
                        replace(capture, scenario_id='wrong'),
                        replace(capture, segments=capture.segments * 2)):
            with self.assertRaises(ValueError):
                replay(spec, goal, invalid)
        for mode in (replace(CAMERA, min_snr=float('nan')), replace(CAMERA, band='wrong'),
                     replace(TELESCOPE, max_blur_arcsec=0)):
            with self.assertRaises(ValueError):
                replay(spec, goal, capture, mode)


if __name__ == '__main__':
    unittest.main()
