"""Synthetic tests for the separation of integration and numerical error."""

from dataclasses import replace
from fractions import Fraction as F
from unittest import TestCase

from .test_v4_margins import fixture
from .v4_benchmarks import error_bounds, gap_phase, rare_fog
from .v4_error import FIXED_SUITE, PayoffRange, SamplingPlan, evaluate_exact, evaluate_sample
from .v4_margins import Burden, MassRange, Prices


EARLY = ("opening", "lower-late-weight", "drive", "home")
LATE = ("opening", "upper-late-weight", "drive", "home")
RANGES = (
    PayoffRange(EARLY, F("-1.08"), F(".92")),
    PayoffRange(EARLY[:2] + ("home", "drive"), F("-.92"), F("1.08")),
    PayoffRange(LATE, F("-1.08"), F(".92")),
    PayoffRange(LATE[:2] + ("home", "drive"), F("-.92"), F("1.08")),
)


class ErrorTest(TestCase):
    def test_exact_opening_keeps_witness_and_numerical_allowance(self):
        case, (_, late) = fixture(
            {"home": (1, 0), "drive": (0, 1)}, burdens={"drive": (Burden(1),) * 2},
        )
        cases = {"opening": replace(case, mass_ranges=(MassRange((late,), F(".6"), F(".8")),))}
        options = {"home": "home", "prices": Prices(1, drive=F(".08"))}
        exact = evaluate_exact(cases, **options)
        paired = exact.margins.comparisons["drive", "home"].utility
        self.assertEqual([paired.low.value, paired.high.value], gap_phase()["final"]["conditional_margin"])
        self.assertEqual(dict(paired.low.witness.weights)[late], F(".6"))
        self.assertEqual(exact.margins.winner, "drive")
        self.assertEqual(exact.simulation_allowance, 0)
        self.assertEqual(exact.numerical_allowance, 0)

        uncertain = evaluate_exact(cases, **options, numerical_error=F(".12"))
        self.assertEqual(uncertain.numerical_allowance, F(".12"))
        self.assertEqual(uncertain.simulation_allowance, 0)
        self.assertIsNone(uncertain.margins.winner)
        self.assertEqual(uncertain.margins.comparisons["drive", "home"].utility.low.value, F(".12"))

        unresolved = evaluate_exact(cases, **options, unresolved=("wait",))
        self.assertIsNone(unresolved.margins.winner)

    def test_four_comparisons_swallow_the_opening_lead(self):
        plan = SamplingPlan(RANGES, 500, F(".05"), FIXED_SUITE)
        early_payoff, late_payoff = gap_phase()["final"]["full_margin"]
        rows = (
            {EARLY: lower, RANGES[1].key: -lower, LATE: upper, RANGES[3].key: -upper}
            for lower, upper in (
                (late_payoff if i < 300 else early_payoff, late_payoff if i < 400 else early_payoff)
                for i in range(500)
            )
        )
        margins = evaluate_sample(plan, rows)
        first = margins[EARLY]
        benchmark = error_bounds()
        self.assertEqual(first.mean, benchmark["lower_lead"])
        self.assertAlmostEqual(float(first.simulation_allowance), benchmark["allowance"])
        self.assertEqual(round(float(first.simulation_allowance), 4), .1324)
        self.assertEqual(first.numerical_allowance, 0)
        self.assertLess(first.adjusted_lower, 0)
        self.assertEqual(margins[LATE].mean, F(".52"))
        self.assertGreater(margins[LATE].adjusted_lower, 0)
        self.assertEqual(margins[RANGES[1].key].mean, -first.mean)

    def test_rare_fog_identical_scores_and_separate_errors(self):
        fog = rare_fog()
        comparison = PayoffRange(EARLY, fog["no_fog_gain"] - 1, fog["no_fog_gain"])
        constant = PayoffRange(LATE, F(".1"), F(".1"))
        plan = SamplingPlan((comparison, constant), 512, F(".05"), FIXED_SUITE)
        rows = ({EARLY: fog["no_fog_gain"], LATE: F(".1")} for _ in range(512))
        margins = evaluate_sample(plan, rows, numerical_error=F(".01"))
        self.assertEqual(margins[EARLY].mean, F(".0005"))
        self.assertLess(margins[EARLY].adjusted_lower, fog["exact_gain"])
        self.assertEqual(margins[EARLY].numerical_allowance, F(".01"))
        self.assertEqual(margins[LATE].simulation_allowance, 0)
        self.assertEqual(margins[LATE].adjusted_lower, F(".09"))

    def test_rejects_adaptive_and_malformed_plans(self):
        valid = SamplingPlan(RANGES, 500, F(".05"), FIXED_SUITE)
        for update in (
            {"sampling_design": "adaptive"}, {"sampling_design": "dependent-members"},
            {"sampling_design": "whole-suite-unverified"}, {"replications": 0},
            {"replications": True}, {"alpha": 1}, {"alpha": 0}, {"alpha": float("nan")},
            {"comparisons": ()}, {"comparisons": (RANGES[0], RANGES[0])},
            {"comparisons": list(RANGES)},
        ):
            with self.subTest(update=update), self.assertRaises(ValueError):
                replace(valid, **update)
        for key, lower, upper in (
            (EARLY, 1, 0), (EARLY, True, 1), (EARLY, 0, float("inf")),
            (("", "v", "drive", "home"), 0, 1), (("case", "v", "home", "home"), 0, 1),
        ):
            with self.subTest(key=key, lower=lower, upper=upper), self.assertRaises(ValueError):
                PayoffRange(key, lower, upper)

    def test_rejects_partial_excess_and_invalid_replicates(self):
        plan = SamplingPlan((RANGES[0],), 1, F(".05"), FIXED_SUITE)
        for rows in (
            (), (None,), ({},), ({EARLY: 0, LATE: 0},), ({EARLY: 1},),
            ({EARLY: True},), ({EARLY: float("nan")},), ({EARLY: 0}, {EARLY: 0}), None,
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                evaluate_sample(plan, rows)
        with self.assertRaises(ValueError):
            evaluate_sample(plan, ({EARLY: 0},), numerical_error=-1)
