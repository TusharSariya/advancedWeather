"""Offline fixtures for exact finite v4 paired utility comparisons."""

from dataclasses import replace
from fractions import Fraction as F
from unittest import TestCase

from .v4_benchmarks import regret
from .v4_margins import Burden, Case, MassRange, Prices, compare_margins
from .v4_worlds import PolicyOutcome, Unknown, World, WorldKey, join_worlds


def fixture(qualities, *, weights=None, members=None, domains=None, compatible=None, burdens=None):
    policies = tuple(qualities)
    count = len(qualities["home"])
    keys = tuple(WorldKey("run", "site", (members or ("m",) * count)[i], str(i), "signal")
                 for i in range(count))
    worlds = tuple(World(key, weight) for key, weight in zip(keys, weights or (F(1, count),) * count))
    member_weights = {key.member: sum(world.weight for world in worlds if world.key.member == key.member)
                      for key in keys}
    outcomes = tuple(PolicyOutcome(key, policy, values[i])
                     for policy, values in qualities.items() for i, key in enumerate(keys))
    joined = join_worlds("run", policies, worlds, outcomes, member_weights, domains or {},
                         compatible=compatible)
    burdens = burdens or {}
    travel = {(key, policy): burdens.get(policy, (Burden(0),) * count)[i]
              for policy in policies for i, key in enumerate(keys)}
    return Case(joined, travel), keys


class MarginTest(TestCase):
    def test_benchmark_shared_cancellation_and_tie(self):
        case, _ = fixture(
            {"home": (F(".2"), F(".9"), F(".6"), Unknown("u")),
             "drive": (F(".8"), F(".5"), Unknown("x"), Unknown("u"))},
            weights=tuple(map(F, (".4", ".3", ".2", ".1"))), members=("a", "a", "b", "b"),
            domains={"x": (0, F(".70"), 1), "u": (0, 1)},
            burdens={"drive": (Burden(1),) * 4},
        )
        prices = Prices(1, drive=F(".08"), regret=F(".5"))
        report = compare_margins({"regret": case}, home="home", prices=prices)
        drive = report.comparisons["drive", "home"]
        self.assertEqual([drive.utility.low.value, drive.utility.high.value], regret()["bounds"])
        self.assertEqual(dict(drive.utility.low.witness.completion)["x"], 0)
        self.assertEqual(dict(drive.utility.high.witness.completion)["x"], 1)
        self.assertEqual(dict(drive.tie_at_vertex.completion)["x"], F(".70"))
        self.assertEqual(case.worlds.unknown_weight(), F(".30"))
        self.assertEqual(drive.quality_gain.low.value, F(".24"))
        self.assertEqual(drive.quality_loss.high.value, F(".24"))
        for u in (0, 1):
            tied, _ = fixture(
                {"home": (F(".2"), F(".9"), F(".6"), u),
                 "drive": (F(".8"), F(".5"), F(".7"), u)},
                weights=tuple(map(F, (".4", ".3", ".2", ".1"))),
                burdens={"drive": (Burden(1),) * 4},
            )
            result = compare_margins({"tie": tied}, home="home", prices=prices)
            self.assertEqual(result.comparisons["drive", "home"].utility.low.value, 0)
            self.assertIsNone(result.winner)

    def test_variable_weights_and_joint_frequency_limits(self):
        case, (early, late, fixed) = fixture(
            {"home": (1, 0, 0), "drive": (0, 1, 0)},
            weights=(F(".4"), F(".4"), F(".2")), members=("a", "a", "b"),
            burdens={"drive": (Burden(1),) * 3},
        )
        # Cross-member frequency consumes 0.20 of its limit in member b.
        case = replace(case, mass_ranges=(MassRange((late, fixed), F(".70"), F(".85")),))
        report = compare_margins({"moving-gap": case}, home="home", prices=Prices(1, drive=F(".08")))
        margin = report.comparisons["drive", "home"].utility
        self.assertEqual((margin.low.value, margin.high.value), (F(".12"), F(".42")))
        self.assertEqual(dict(margin.low.witness.weights), {early: F(".30"), late: F(".50"), fixed: F(".20")})
        self.assertEqual(dict(margin.high.witness.weights)[late], F(".65"))
        self.assertEqual(report.winner, "drive")

    def test_active_equalities_and_zero_weight_worlds(self):
        case, (a, b, missing) = fixture(
            {"home": (0, 0, 0), "drive": (1, 0, 1)},
            weights=(F(".5"), F(".5"), 0), members=("m", "m", "zero"),
            burdens={"drive": (Burden(2), Burden(1), Burden(100))},
        )
        case = replace(case, mass_ranges=(MassRange((a,), 0, 0),))
        result = compare_margins({"fixed": case}, home="home", prices=Prices(1))
        self.assertEqual(result.comparisons["drive", "home"].utility.low.value, 0)
        self.assertEqual(dict(result.comparisons["drive", "home"].tie_at_vertex.weights),
                         {a: 0, b: 1, missing: 0})
        self.assertEqual(result.maximum_drive["drive"].value, 1)

    def test_unpriced_frontier_and_all_prices(self):
        case, _ = fixture(
            {"home": (F(".6"),), "drive": (F(".8"),), "wait": (F(".4"),)},
            burdens={"drive": (Burden(2, 1),), "wait": (Burden(1, 2),)},
        )
        result = compare_margins({"trade": case}, home="home", preferred_drive=1)
        self.assertEqual(result.status, "trade-offs")
        self.assertEqual(result.frontier, ("drive", "home"))
        self.assertIsNone(result.winner)
        self.assertIsNone(result.comparisons["drive", "home"].utility)
        trade = result.comparisons["drive", "home"].components
        self.assertEqual([trade[name].low.value for name in ("quality", "drive", "excess", "wait")],
                         [F(".2"), 2, 1, 1])
        result = compare_margins(
            {"trade": case}, home="home",
            prices=Prices(1, drive=F(".01"), excess=F(".05"), wait=F(".04"), regret=F(".5")),
        )
        self.assertEqual(result.comparisons["drive", "home"].utility.low.value, F(".09"))
        self.assertEqual(result.comparisons["wait", "home"].utility.low.value, F("-.39"))
        self.assertEqual(result.winner, "drive")
        self.assertEqual(result.limiting_rival, "home")

    def test_hurdle_error_and_unresolved_alternative_are_separate(self):
        case, _ = fixture({"home": (F(".2"),), "drive": (F(".5"),), "wait": (F(".4"),)})
        options = {"home": "home", "prices": Prices(1), "error_allowance": F(".05")}
        result = compare_margins({"opening": case}, **options, switch_hurdle=F(".26"))
        self.assertEqual((result.winner, result.limiting_rival, result.adjusted_margin),
                         ("drive", "wait", F(".05")))
        self.assertFalse(result.clears_switch_hurdle)
        self.assertTrue(compare_margins(
            {"opening": case}, **options, switch_hurdle=F(".25"),
        ).clears_switch_hurdle)
        result = compare_margins({"opening": case}, **(options | {"error_allowance": F(".10")}))
        self.assertEqual(result.status, "abstain")
        result = compare_margins({"opening": case}, **options, unresolved=("detour",))
        self.assertIsNone(result.winner)
        self.assertIn("detour", result.reason)

    def test_structural_cases_and_compatibility(self):
        case, _ = fixture({"home": (Unknown("u"),), "drive": (Unknown("x"),)},
                          domains={"u": (0, 1), "x": (0, 1)},
                          compatible=({"u": 0, "x": 0}, {"u": 1, "x": 1}))
        flipped, _ = fixture({"home": (1,), "drive": (0,)})
        report = compare_margins({"coupled": case, "other": flipped}, home="home", prices=Prices(0))
        pair = report.comparisons["drive", "home"].utility
        self.assertEqual((pair.low.value, pair.high.value), (-1, 0))
        self.assertEqual((pair.low.witness.case, pair.high.witness.case), ("other", "coupled"))
        self.assertIsNone(report.winner)

    def test_inconsistent_constraints_and_empty_cases_abstain(self):
        case, (a, b) = fixture({"home": (0, 0), "drive": (1, 1)})
        bad = replace(case, mass_ranges=(MassRange((a,), F(".6"), 1), MassRange((b,), F(".6"), 1)))
        result = compare_margins({"valid": case, "bad": bad}, home="home", prices=Prices(0))
        self.assertEqual(result.status, "abstain")
        self.assertIn("inconsistent", result.reason)
        self.assertIsNone(result.winner)
        self.assertEqual(compare_margins({}, home="home").status, "abstain")

    def test_large_variable_weight_library_abstains_at_reference_budget(self):
        case, _ = fixture({"home": (0,) * 12, "drive": (1,) * 12})
        case = replace(case, mass_ranges=())
        result = compare_margins({"large": case}, home="home", prices=Prices(0))
        self.assertEqual(result.status, "abstain")
        self.assertIn("budget", result.reason)
        self.assertIsNone(result.winner)

    def test_rejects_invalid_inputs(self):
        case, (a, b) = fixture({"home": (0, 0), "drive": (1, 1)})
        for constraints in ((MassRange((a, a), 0, 1),), (MassRange((b,), 1, 0),),
                            (MassRange(("a",), 0, 1),)):
            with self.subTest(constraints=constraints), self.assertRaises(ValueError):
                compare_margins({"invalid": replace(case, mass_ranges=constraints)}, home="home")
        with self.assertRaises(ValueError):
            compare_margins({"invalid": replace(case, burdens={})}, home="home")
        with self.assertRaises(ValueError):
            compare_margins({"invalid": case}, home="home", prices=Prices(0, drive=float("nan")))
        with self.assertRaises(ValueError):
            compare_margins({"invalid": case}, home="home", switch_hurdle=True)
