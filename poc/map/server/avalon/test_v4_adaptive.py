"""Synthetic admission, commitment and same-stop comparisons for #747."""

from dataclasses import replace
from fractions import Fraction as F
import json
from pathlib import Path
from unittest import TestCase

from .recheck_history import replay_decision
from .v4_adaptive import AdaptiveCase, Continuation, Recheck, Stop, replay_adaptive
from .v4_margins import Burden, Prices
from .v4_worlds import PolicyOutcome, Unknown, World, WorldKey, join_worlds


EXPERIMENTS = Path(__file__).resolve().parents[4] / "docs" / "experiments" / "avalon-recheck"
AT = "2027-01-11T00:35:00Z"
HOME_AT = "2027-01-11T02:00:00Z"
SIGNALS = ("LL", "LH", "HL", "HH", "red", "blue")
STOP = Stop("fixture stop", "2027-01-11T00:00:00Z", "2027-01-11T00:29:00Z",
            AT, HOME_AT, "branch-cloud", "cloud-initial", {s: s for s in SIGNALS}, "abort")


def history(signal, *, late=False):
    fixture = json.loads((EXPERIMENTS / "histories" / "simulated.json").read_text())
    initial, revision = fixture["records"][:2]
    revision["snapshotId"] = signal
    if late:
        revision["parentReceipts"][-1] = "2027-01-10T21:06:00-03:30"
    return replay_decision(
        [initial, revision], cutoff=AT, feeds=[STOP.feed],
        **{key: fixture[key] for key in ("arrival", "setup", "end")},
    ).history


def make_case(rows, *, domains=None, approach=0, returning=0):
    worlds, outcomes, burdens, rechecks = [], [], {}, {}
    for index, (signal, weight, a, b, direct) in enumerate(rows):
        # The latent scenario label is deliberately unrelated to the received signal.
        key = WorldKey("initial", "shared-site", "member", str(index), "hidden")
        worlds.append(World(key, weight))
        for action, quality in (("home", 0), ("direct", direct), ("A", a), ("B", b), ("abort", 0)):
            outcomes.append(PolicyOutcome(key, action, quality))
        for policy in ("home", "direct"):
            burdens[key, policy] = Burden(0)
        rechecks[key] = Recheck(
            history(signal) if isinstance(signal, str) else signal, approach,
            {action: Continuation(0, returning, HOME_AT) for action in ("A", "B", "abort")},
        )
    joined = join_worlds("initial", ("home", "direct", "A", "B", "abort"), worlds,
                         outcomes, {"member": 1}, domains or {})
    return AdaptiveCase(joined, burdens, rechecks)


def rule(default, **signals):
    return {"absent": "abort", "stale": "abort", "uninformative": default, **signals}


def replay(cases, *, rules=None, prices=Prices(1), **kwargs):
    return replay_adaptive(
        cases, stop=STOP, fixed=("A", "B", "abort"), originals=("home", "direct"),
        rules=rules or {"adaptive": rule("A", LH="B")}, home="home", prices=prices, **kwargs,
    )


def margin(evaluation, left, right):
    pair = evaluation.margins.comparisons[left, right].utility
    return pair.low.value, pair.high.value


class AdaptiveTest(TestCase):
    def test_calibration_same_stop_and_original_costs(self):
        fixture = json.loads((EXPERIMENTS / "switching" / "tables.json").read_text())
        cases = {
            name: make_case([
                (signal, F(1, 4 * len(outcomes)), int(a), int(b), int(a))
                for signal, outcomes in rows.items() for a, b in outcomes
            ])
            for name, rows in fixture["calibration"].items()
        }
        result = replay(cases, prices=Prices(1, wait=1))
        for name, gain, net in (("I", F(0), F("-.10")), ("II", F(".25"), F(".15"))):
            evaluation = result.by_case[name]
            self.assertEqual(evaluation.original.best_ids, ("direct",))
            self.assertEqual(evaluation.same_stop.best_ids, ("A", "B"))
            self.assertEqual(margin(evaluation, "adaptive", "A"), (gain, gain))
            self.assertEqual(margin(evaluation, "adaptive", "direct"), (net, net))
        self.assertEqual(margin(result.pooled, "adaptive", "direct"), (F("-.10"), F(".15")))
        self.assertEqual(result.pooled.margins.status, "abstain")

    def test_commitment_vs_conditional_replanning(self):
        cases = {
            "red model": make_case([("red", F(1, 2), 1, F(".4"), 0), ("blue", F(1, 2), 0, F(".4"), 0)]),
            "blue model": make_case([("red", F(1, 2), 0, F(".4"), 0), ("blue", F(1, 2), 1, F(".4"), 0)]),
        }
        result = replay(cases, rules={
            "commit": rule("A", red="A", blue="A"),
            "replan": rule("B", red="B", blue="B"),
            "red only": rule("B", red="A"),
            "blue only": rule("B", blue="A"),
        })
        # At either colour the adverse model gives risky A zero and B 0.4.
        for signal in ("red", "blue"):
            conditional = {"A": [], "B": []}
            for name, table in result.cases.items():
                for world in table.worlds.worlds:
                    if result.choices[name][world.key, "commit"].signal == signal:
                        for action, values in conditional.items():
                            values.append(world.qualities[table.worlds.policies.index(action)])
            self.assertEqual(min(conditional["A"]), 0)
            self.assertEqual(min(conditional["B"]), F(".4"))
        worst = result.pooled.margins.expected
        self.assertEqual(worst["commit"]["quality"].low.value, F(".5"))
        self.assertEqual(worst["replan"]["quality"].low.value, F(".4"))
        self.assertEqual(worst["red only"]["quality"].low.value, F(".2"))
        self.assertEqual(worst["blue only"]["quality"].low.value, F(".2"))
        self.assertEqual(result.pooled.margins.status, "abstain")

    def test_equal_histories_and_unknowns_never_trigger_oracle_choice(self):
        case = make_case([
            ("LH", F(1, 2), 1, 0, 0),
            ("LH", F(1, 2), 0, Unknown("shared"), 0),
        ], domains={"shared": (0, 1)})
        result = replay({"same": case})
        choices = result.choices["same"]
        selected = [choice.action for (_, policy), choice in choices.items() if policy == "adaptive"]
        self.assertEqual(selected, ["B", "B"])
        self.assertEqual(margin(result.pooled, "adaptive", "B"), (0, 0))
        self.assertEqual(result.cases["same"].worlds.unknown_weight("adaptive"), F(1, 2))

    def test_late_absent_and_unsupported_take_costed_return(self):
        late = history("LH", late=True)
        self.assertEqual(late, history("red", late=True))
        case = make_case([(late, F(1, 3), 1, 1, 0), (None, F(1, 3), 1, 1, 0),
                          ("LH", F(1, 3), 1, 1, 0)], approach=F(1, 4), returning=F(1, 2))
        last = list(case.rechecks)[-1]
        row = case.rechecks[last]
        case.rechecks[last] = replace(row, continuations={k: v for k, v in row.continuations.items() if k != "B"})
        result = replay({"outage": case}, prices=Prices(1, drive=1, wait=1))
        choices = result.choices["outage"]
        self.assertEqual(
            [(choice.signal, choice.action) for (_, policy), choice in choices.items() if policy == "adaptive"],
            [("stale", "abort"), ("absent", "abort"), ("LH", "abort")],
        )
        expanded = result.cases["outage"]
        self.assertTrue(all(expanded.burdens[key, "adaptive"] == Burden(F(3, 4), F(1, 10))
                            for key in case.rechecks))
        self.assertEqual(margin(result.pooled, "adaptive", "home"), (F("-.85"), F("-.85")))

    def test_malformed_rule_route_clock_and_history_are_rejected(self):
        case = make_case([("LH", 1, 0, 1, 0)])
        with self.assertRaisesRegex(ValueError, "including stale"):
            replay({"bad rule": case}, rules={"adaptive": {"LH": "B"}})
        key, row = next(iter(case.rechecks.items()))
        for changed in (
            replace(row, approach_drive=True),
            replace(row, continuations={"B": row.continuations["B"]}),
            replace(row, continuations={"abort": Continuation(0, 0, "2027-01-11T02:01:00Z")}),
            replace(row, continuations={"abort": Continuation(0, -1, HOME_AT)}),
            replace(row, history=replace(row.history, cutoff="2027-01-11T00:36:00Z")),
            replace(row, history="retrospective audit"),
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                replay({"bad": replace(case, rechecks={key: changed})})
