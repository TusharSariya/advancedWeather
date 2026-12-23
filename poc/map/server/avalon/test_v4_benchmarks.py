"""Expected results for the independent public v4 synthetic examples."""

from fractions import Fraction as F
import json
import subprocess
import sys
from unittest import TestCase

from . import v4_benchmarks as benchmarks


class BenchmarkTest(TestCase):
    def test_optics_reverse_the_column_ranking(self):
        cases = benchmarks.overlap()
        self.assertEqual(cases["equal_depth"]["bounds"], [F(1, 4), F(5, 8)])
        self.assertEqual(cases["only_low_passes"]["bounds"], [F(1, 4), F(1, 2)])
        self.assertEqual(cases["only_low_passes"]["symmetric_trials"], [F(1, 4), F(5, 16), F(3, 8)])
        self.assertEqual(cases["low_middle_overlap"]["bounds"], [F(1, 2), F(3, 4)])
        self.assertEqual(min(cases["low_middle_overlap"]["symmetric_trials"]), F(5, 8))
        self.assertEqual(cases["interior_breakpoint"]["bounds"], [F(".20"), F(".50")])
        self.assertEqual(cases["interior_breakpoint"]["witnesses"][1][7], F(".10"))
        self.assertEqual(cases["interior_breakpoint"]["endpoint_and_midpoint_maxima"], [F(".4"), F(".45"), F(".3")])
        for case in cases.values():
            self.assertLess(case["bounds"][0], case["home"])
            self.assertLess(case["home"], case["bounds"][1])
        self.assertGreater(
            cases["only_low_passes"]["home"], max(cases["only_low_passes"]["symmetric_trials"])
        )
        self.assertGreater(
            cases["interior_breakpoint"]["home"],
            max(cases["interior_breakpoint"]["endpoint_and_midpoint_maxima"]),
        )

    def test_overlap_precision_distinguishes_decimal_from_stored_float(self):
        case = benchmarks.overlap_precision()
        self.assertEqual(case["exact_pair"], F(1, 2**32))
        self.assertAlmostEqual(case["superseded_bisection_pair"] * 1e17, 2.77555756)
        self.assertEqual(case["decimal_pair"], 0)
        self.assertEqual(case["stored_binary64_pair"], F(1, 2**55))
        self.assertEqual(case["compatible_tenths_cases"], 3641)
        self.assertLess(case["conditional_law_max_tenths_error"], 1e-12)

    def test_same_hourly_cover_admits_opposite_windows(self):
        cases = benchmarks.gap_phase()
        case = cases["final"]
        self.assertEqual(case["usable_minutes"], [[12, 0], [0, 12]])
        self.assertEqual(case["hourly_cloud_cover"], [F(".8")] * 2)
        self.assertEqual(case["cloudy_endpoints"], [True] * 2)
        self.assertEqual(case["full_margin"], [F("-1.08"), F(".92")])
        self.assertEqual(case["conditional_margin"], [F(".12"), F(".52")])
        self.assertEqual(case["tie_weight"], F(".54"))
        self.assertGreater(case["switch_hurdle"], case["conditional_margin"][0])
        self.assertEqual(case["lower_margins_with_allowances"], [F(".02"), 0])
        self.assertEqual(case["minutes_after_center_shifts"], [10, 9])
        self.assertEqual(cases["round_two_shorter_strip"], {
            "usable_minutes": [[11, 0], [0, 11]],
            "hourly_cloud_cover": [F(49, 60)] * 2,
            "cloudy_endpoints": [True] * 2,
        })

    def test_motion_and_shared_geometry(self):
        case = benchmarks.motion()
        self.assertEqual(case["inland_1km"], F(".2097152"))
        self.assertEqual(case["inland_12km"], F(".72"))
        self.assertLess(case["inland_1km"], case["home_stationary"])
        self.assertLess(case["home_stationary"], case["inland_12km"])
        self.assertEqual(benchmarks.moving_tile_survival(.6, 1000, 0), F(".60"))
        self.assertEqual(case["same_centroid_hit"], F(".75"))
        self.assertEqual(case["same_centroid_disagreement"], F(".5"))
        self.assertEqual(case["collapsed_centroid_disagreement"], 0)
        self.assertEqual(case["strip_mean_depth"], 1)
        self.assertEqual(case["full_depth_per_hit"], F("1.5"))
        self.assertAlmostEqual(case["strip_mean_transmission"], .500, places=3)
        self.assertAlmostEqual(case["full_depth_per_hit_transmission"], .352, places=3)
        self.assertEqual(case["zenith_hit"], F(".9"))
        self.assertAlmostEqual(case["superseded_zenith_hit"], .206, places=3)
        self.assertAlmostEqual(case["superseded_half_layers_hit"], .684, places=3)
        self.assertAlmostEqual(case["ou_one_correlation_time_survival"], .120, places=3)

    def test_subsecond_ridge_and_frozen_exposure(self):
        case = benchmarks.ridge_timing()
        self.assertTrue(case["integer_samples_all_pass"])
        self.assertEqual(case["blocked_seconds_per_path"], [F(".2")] * 2)
        self.assertEqual(case["contact_pass"], [False, True])
        self.assertEqual(case["longest_recordings_seconds"], [F("899.4"), F("900.4")])
        self.assertEqual(case["recording_pass"], [True] * 2)
        self.assertEqual(case["common_longest_seconds"], F("599.8"))
        self.assertEqual(case["fixed_start_zero_pass"], [False, True])
        self.assertEqual(case["best_fixed_pass_mass"], F(".5"))
        self.assertEqual(case["stitched_seconds"], 1200)

    def test_rare_fog_conceals_a_reversal_within_fixed_draws(self):
        case = benchmarks.rare_fog()
        self.assertEqual(case["exact_gain"], F("-.0005"))
        self.assertEqual(case["no_fog_gain"], F(".0005"))
        self.assertEqual(case["model_gain_bounds"], [F("-.0005"), F(".0003")])
        self.assertAlmostEqual(case["one_batch_miss_mass"], .599, places=3)
        self.assertAlmostEqual(case["two_independent_batches_miss_mass"], .359, places=3)
        self.assertAlmostEqual(case["upper_fog_mass_zero_cases"], .00583, places=5)
        self.assertLess(case["no_fog_gain"], case["upper_fog_mass_zero_cases"])

    def test_identical_calibration_and_joint_brier_allow_opposite_waiting_choices(self):
        models = benchmarks.update_dependence()
        for model in models:
            self.assertTrue(model["calibrated_at_each_site_and_level"])
            self.assertEqual(model["outcome_masses"], [F(1, 4)] * 4)
            self.assertEqual(model["marginal_brier"], [F(3, 16)] * 2)
            self.assertEqual(model["joint_brier"], F(33, 64))
            self.assertEqual(model["fixed_values"], [F(".5")] * 2)
        self.assertEqual([model["information_gain"] for model in models], [0, F(".25")])
        self.assertEqual([model["net_waiting_gain"] for model in models], [F("-.10"), F(".15")])

    def test_regret_uses_paired_unknowns(self):
        case = benchmarks.regret()
        self.assertTrue(case["shared_unknown_cancels"])
        self.assertEqual(case["bounds"], [F("-.20"), F(".06")])
        self.assertEqual(case["fair_binary_bounds"], [F("-.225"), F(".06")])
        self.assertEqual(case["at_quality_point_seven"], 0)
        self.assertEqual(case["without_regret_at_point_four"], 0)
        self.assertEqual(case["bounds_with_higher_cost"], [F("-.27"), F("-.01")])

    def test_handoff_respects_the_committed_rule(self):
        case = benchmarks.handoff()
        self.assertEqual(case["committed_maximin"], "risky")
        self.assertEqual(case["payoffs"]["risky"], [F(".5")] * 2)
        self.assertEqual(case["payoffs"]["red_only"], [F(".7"), F(".2")])
        self.assertEqual(case["payoffs"]["blue_only"], [F(".2"), F(".7")])
        self.assertEqual(case["reoptimization_payoffs"], [F(".4")] * 2)
        self.assertEqual(case["strict_pairwise_winners"], [])

    def test_simultaneous_error_swallows_the_small_lead(self):
        case = benchmarks.error_bounds()
        self.assertEqual(case["lower_lead"], F(".12"))
        self.assertAlmostEqual(case["allowance"], .1324, places=4)
        self.assertLess(case["adjusted_lower_lead"], 0)

    def test_synthetic_flags_distinguish_quality_and_algorithm(self):
        flags = benchmarks.cod_flags()
        self.assertEqual([(row["day"], row["night"], row["good"]) for row in flags.values()],
                         [(False, True, True), (True, False, True), (False, True, False)])
        self.assertTrue(all(not row["accepted_by_zero_only"] for row in flags.values()))

    def test_rejects_malformed_model_inputs(self):
        for args in (
            (True, 1, 1), ("0.8", 1, 1), (float("nan"), 1, 1), (1.1, 1, 1),
            (.8, 0, 1), (.8, -1, 1), (.8, 1, -1), (.8, 1, float("inf")),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                benchmarks.moving_tile_survival(*args)
        for args in (
            (0, 2, .05, 500), (True, 2, .05, 500), (4, -2, .05, 500),
            (4, 2, 0, 500), (4, 2, 1, 500), (4, 2, .05, 0),
            (4, 2, .05, 2.5), (4, 2, None, 500), (4, float("nan"), .05, 500),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                benchmarks.simultaneous_allowance(*args)

    def test_cli_emits_deterministic_replay(self):
        command = [sys.executable, "-B", "-m", benchmarks.__name__]
        first = subprocess.check_output(command)
        self.assertEqual(first, subprocess.check_output(command))
        replay = json.loads(first)
        self.assertEqual(replay["evidence"], "synthetic")
        self.assertEqual(replay["gap_phase"]["final"]["tie_weight"], "27/50")
