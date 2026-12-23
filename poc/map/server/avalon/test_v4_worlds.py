"""Offline synthetic checks of paired world completeness and shared unknowns."""

from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
from unittest import TestCase

from .v4_worlds import PolicyOutcome, Unknown, World, WorldKey, join_worlds


class WorldJoinTest(TestCase):
    def setUp(self):
        self.keys = (
            WorldKey("run", "coast", "m1", "1", "red"),
            WorldKey("run", "inland", "m1", "2", "blue"),
            WorldKey("run", "inland", "m2", "1", "stale"),
            WorldKey("run", "coast", "m2", "2", "absent"),
        )
        self.worlds = tuple(World(key, weight) for key, weight in zip(
            self.keys, (0.4, 0.3, 0.2, 0.1),
        ))
        qualities = ((0.2, 0.8), (0.9, 0.5), (0.6, Unknown("x")), (Unknown("u"), Unknown("u")))
        self.outcomes = tuple(
            PolicyOutcome(key, policy, value)
            for key, pair in zip(self.keys, qualities)
            for policy, value in zip(("home", "drive"), pair)
        )
        self.members = {"m1": 0.7, "m2": 0.3}
        self.domains = {"x": (0, Decimal("0.70"), 1), "u": (0, 1)}

    def join(self, **overrides):
        arguments = {
            "snapshot": "run",
            "policies": ("home", "drive"),
            "worlds": self.worlds,
            "outcomes": tuple(reversed(self.outcomes)),
            "member_weights": self.members,
            "domains": self.domains,
        }
        return join_worlds(**(arguments | overrides))

    def test_published_fixture_preserves_missing_mass_and_recovers_tie(self):
        joined = self.join()
        self.assertEqual(joined.unknown_weight("home"), Fraction(1, 10))
        self.assertEqual(joined.unknown_weight("drive"), Fraction(3, 10))
        self.assertEqual(joined.unknown_weight("home", "drive"), Fraction(3, 10))
        self.assertEqual(joined.unknown_weight(), Fraction(3, 10))

        results = {}
        for completion in joined.completions():
            self.assertEqual(tuple(world.key for world in completion.worlds), self.keys)
            self.assertEqual(sum(world.weight for world in completion.worlds), 1)
            margin = -Fraction(8, 100)
            for world in completion.worlds:
                home, drive = world.qualities
                margin += world.weight * (drive - home - Fraction(1, 2) * max(0, home - drive))
            x, u = dict(completion.assignment)["x"], dict(completion.assignment)["u"]
            self.assertEqual(completion.worlds[-1].qualities, (u, u))
            results[x, u] = margin

        self.assertEqual(len(results), 6)
        for u in (0, 1):
            self.assertEqual(results[0, u], Fraction(-20, 100))
            self.assertEqual(results[Fraction(7, 10), u], 0)
            self.assertEqual(results[1, u], Fraction(6, 100))

    def test_shared_id_across_different_worlds_and_compatible_cases(self):
        # x applies at two sites and in two members. Only equal x and u are compatible.
        outcomes = (replace(self.outcomes[0], quality=Unknown("x")), *self.outcomes[1:])
        joined = self.join(outcomes=outcomes, compatible=({"x": 0, "u": 0}, {"x": 1, "u": 1}))
        cases = tuple(joined.completions())
        self.assertEqual(len(cases), 2)
        for value, case in enumerate(cases):
            self.assertEqual(case.worlds[0].qualities[0], value)
            self.assertEqual(case.worlds[2].qualities[1], value)
            self.assertEqual(case.worlds[3].qualities, (value, value))

    def test_complete_table_needs_no_unknowns(self):
        outcomes = tuple(replace(outcome, quality=0) for outcome in self.outcomes)
        case, = tuple(self.join(outcomes=outcomes, domains={}).completions())
        self.assertEqual(case.assignment, ())
        self.assertEqual(tuple(world.qualities for world in case.worlds), ((0, 0),) * 4)

    def test_every_key_component_must_match(self):
        for field in ("snapshot", "site", "member", "latent_draw", "signal"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                bad = replace(self.outcomes[0], key=replace(self.keys[0], **{field: "wrong"}))
                self.join(outcomes=(bad, *self.outcomes[1:]))
        with self.assertRaisesRegex(ValueError, "different snapshot"):
            mixed = (replace(self.worlds[0], key=replace(self.keys[0], snapshot="old")), *self.worlds[1:])
            self.join(worlds=mixed)

    def test_rejects_incomplete_or_reallocated_mass(self):
        for worlds in (
            self.worlds[:-1],
            (replace(self.worlds[0], weight=0.3), *self.worlds[1:3], replace(self.worlds[3], weight=0.2)),
        ):
            with self.subTest(worlds=worlds), self.assertRaisesRegex(ValueError, "member weights"):
                self.join(worlds=worlds)
        with self.assertRaisesRegex(ValueError, "sum to one"):
            self.join(member_weights={"m1": 0.7, "m2": 0.2})

    def test_rejects_missing_duplicate_and_malformed_inputs(self):
        cases = (
            {"worlds": (*self.worlds, self.worlds[0])},
            {"outcomes": (*self.outcomes, self.outcomes[0])},
            {"outcomes": self.outcomes[:-1]},
            {"outcomes": (replace(self.outcomes[0], policy=[]), *self.outcomes[1:])},
            {"outcomes": (replace(self.outcomes[0], quality=None), *self.outcomes[1:])},
            {"policies": ("home", "drive", "wait")},
            {"policies": "home"},
            {"domains": {"u": (0, 1)}},
            {"domains": self.domains | {"u": ()}},
            {"domains": self.domains | {"u": (2,)}},
            {"domains": self.domains | {"u": (float("nan"),)}},
            {"domains": self.domains | {"u": (True,)}},
            {"compatible": ()},
            {"compatible": ({"u": 1},)},
            {"compatible": ({"x": 0.5, "u": 1},)},
        )
        for overrides in cases:
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                self.join(**overrides)
