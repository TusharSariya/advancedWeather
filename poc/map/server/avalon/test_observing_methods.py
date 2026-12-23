"""Reproduce method traces using synthetic optics and resolved cloud segments."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import math
import unittest

from .observing_methods import (
    Background, Bounds, ExposureSegment, RADIANCE_UNIT, Sample, Seeing, combine_background,
    evaluate_camera, evaluate_telescope, evaluate_visual,
)
from .path_extinction import PathIdentity, integrate_path
from .ray_geometry import Segment


START = datetime(2026, 12, 23, 1, 30, tzinfo=timezone.utc)
MID = START + timedelta(seconds=2)
END = MID + timedelta(seconds=2)
IDENTITY = PathIdentity('synthetic-site', START, 'synthetic-scenario')
BAND = 'synthetic-band-a'
SKY = Background('sky-1', 'sky', BAND, RADIANCE_UNIT, Bounds(2, 2))
SMOKE = Background('plume-1', 'smoke', BAND, RADIANCE_UNIT, Bounds(3, 3))


def sample(at=START, *, depth=0, masked=False):
    path = integrate_path(
        replace(IDENTITY, valid_time_utc=at),
        (Segment('bank', 0, 1000, ('low',) if depth else (), ('high',) if masked else ()),),
        {('bank', 'low'): depth},
    )
    return Sample(
        path, True, BAND, (SKY, SMOKE, SMOKE),
        target_excess_radiance=Bounds(3, 3),
        unattenuated_target_electrons_per_second=Bounds(10, 10),
        seeing=Seeing(BAND, 'arcsec', Bounds(0.8, 1.2), qualified=True),
        wind_m_per_s=Bounds(2, 4),
        dew_margin_c=Bounds(1, 3),
    )


def camera(first, second, *, cadence=2, min_signal=20, max_charge=90):
    return evaluate_camera(
        IDENTITY, END, (ExposureSegment(START, MID, first), ExposureSegment(MID, END, second)),
        band=BAND, max_support_seconds=cadence, detector_response=2,
        min_signal_electrons=min_signal, max_charge_electrons=max_charge,
    )


def measure(trace, criterion):
    return next(check for check in trace.checks if check.criterion == criterion)


class ObservingMethodsTest(unittest.TestCase):
    def test_opaque_bank_fails_all_methods_even_over_clear_terrain(self):
        opaque = sample(depth=1000)
        self.assertTrue(opaque.terrain_clear)
        self.assertTrue(opaque.path.intersects_cloud)
        self.assertEqual(opaque.path.transmission, 0)
        traces = (
            evaluate_visual(opaque, min_contrast=0.2),
            camera(opaque, sample(MID, depth=1000)),
            evaluate_telescope(opaque, min_contrast=0.2, max_blur_arcsec=2),
        )
        self.assertEqual([(trace.status, trace.limiting_reason) for trace in traces],
                         [('fail', 'opaque_cloud_path')] * 3)

    def test_linear_band_matched_background_and_single_cloud_attenuation(self):
        input_sample = sample(depth=math.log(2))
        self.assertEqual(combine_background(input_sample), (Bounds(5, 5), 'background_combined'))
        visual = evaluate_visual(input_sample, min_contrast=0.2)
        self.assertEqual(visual.status, 'pass')
        self.assertEqual(measure(visual, 'contrast').bounds, Bounds(0.3, 0.3))
        trace = camera(input_sample, sample(MID, depth=math.log(2)))
        self.assertEqual(trace.status, 'pass')
        self.assertEqual(measure(trace, 'signal').bounds, Bounds(20, 20))
        self.assertEqual(measure(trace, 'charge').bounds, Bounds(60, 60))

    def test_visual_pass_camera_gap_and_unqualified_telescope(self):
        unresolved = replace(sample(), seeing=replace(sample().seeing, qualified=False))
        visual = evaluate_visual(unresolved, min_contrast=0.2)
        exposure = camera(unresolved, None)
        scope = evaluate_telescope(unresolved, min_contrast=0.2, max_blur_arcsec=2)
        self.assertEqual(visual.status, 'pass')
        self.assertEqual(measure(visual, 'contrast').bounds, Bounds(0.6, 0.6))
        self.assertEqual((exposure.status, exposure.limiting_reason),
                         ('unknown', 'missing_exposure_coverage'))
        self.assertIsNone(exposure.exposure[1].sample)
        self.assertEqual((exposure.exposure[1].start_utc, exposure.exposure[1].end_utc), (MID, END))
        self.assertIsNone(measure(exposure, 'signal').bounds)
        self.assertEqual((scope.status, scope.limiting_reason), ('unknown', 'blur_unknown'))
        self.assertIsNone(measure(scope, 'blur').bounds)

    def test_incompatible_masked_and_conflicting_backgrounds_stay_unknown(self):
        fixtures = (
            (replace(SMOKE, band='unmatched'), 'incompatible_background'),
            (replace(SMOKE, unit='unknown'), 'incompatible_background'),
            (replace(SMOKE, radiance=None), 'unqualified_background'),
            (replace(SMOKE, radiance=Bounds(4, 4)), 'conflicting_background_contribution'),
        )
        for contribution, reason in fixtures:
            with self.subTest(reason=reason):
                masked = replace(sample(), backgrounds=(SKY, SMOKE, contribution))
                trace = evaluate_visual(masked, min_contrast=0.2)
                self.assertEqual((trace.status, trace.limiting_reason), ('unknown', reason))
        self.assertEqual(evaluate_visual(sample(masked=True), min_contrast=0.2).limiting_reason,
                         'cloud_transmission_unknown')

    def test_thresholds_keep_uncertainty_and_expose_environment_separately(self):
        glare = Background('nearby-lamp', 'glare', BAND, RADIANCE_UNIT, Bounds(1, 2))
        input_sample = replace(sample(), backgrounds=(SKY, SMOKE, glare))
        trace = evaluate_visual(input_sample, min_contrast=0.45)
        self.assertEqual((trace.status, trace.limiting_reason), ('unknown', 'contrast_straddles_limit'))
        self.assertEqual(measure(trace, 'contrast').bounds, Bounds(3 / 7, 0.5))
        self.assertEqual(trace.sample.glare, (glare,))
        self.assertEqual(trace.sample.wind_m_per_s, Bounds(2, 4))
        self.assertEqual(trace.sample.dew_margin_c, Bounds(1, 3))
        scope = evaluate_telescope(input_sample, min_contrast=0.2, max_blur_arcsec=0.5)
        self.assertEqual((scope.status, scope.limiting_reason), ('fail', 'blur_outside_limit'))
        clear_scope = evaluate_telescope(input_sample, min_contrast=0.2, max_blur_arcsec=1.2)
        self.assertEqual(clear_scope.status, 'pass')
        raw = replace(input_sample, seeing=replace(input_sample.seeing, unit='index'))
        self.assertEqual(evaluate_telescope(raw, min_contrast=0.2, max_blur_arcsec=2).status,
                         'unknown')

    def test_camera_checks_cadence_signal_and_equipment_independently(self):
        first, second = sample(), sample(MID)
        cadence = camera(first, second, cadence=1)
        self.assertEqual((cadence.status, cadence.limiting_reason), ('unknown', 'cadence_exceeded'))
        signal = camera(first, second, min_signal=50)
        self.assertEqual((signal.status, signal.limiting_reason), ('fail', 'signal_outside_limit'))
        charge = camera(first, second, max_charge=79)
        self.assertEqual((charge.status, charge.limiting_reason), ('fail', 'charge_outside_limit'))
        self.assertEqual(measure(charge, 'charge').bounds, Bounds(80, 80))
        self.assertEqual(camera(first, second, max_charge=80).status, 'pass')

    def test_omitted_coverage_and_wrong_scenario_are_detected(self):
        kwargs = dict(band=BAND, max_support_seconds=2, detector_response=2,
                      min_signal_electrons=20, max_charge_electrons=90)
        trace = evaluate_camera(IDENTITY, END, (ExposureSegment(MID, END, sample(MID)),), **kwargs)
        self.assertEqual((trace.status, trace.limiting_reason),
                         ('unknown', 'missing_exposure_coverage'))
        other = sample(MID)
        other = replace(other, path=replace(other.path,
                        identity=replace(other.path.identity, scenario_id='other-scenario')))
        with self.assertRaisesRegex(ValueError, 'site, scenario and segment start'):
            camera(sample(), other)
