"""Offline tests for synthetic v4 regional weather paths."""

from dataclasses import replace
from fractions import Fraction
from unittest import TestCase

from .v4_overlap import overlap_candidates
from .v4_paths import (
    CloudFrame, Footprint, PathModel, PinnedMember, _mask_law, axis_survival, build_paths,
)


RUN = "2026-01-01T00:00:00Z"
START = "2026-01-01T01:00:00Z"
END = "2026-01-01T01:10:00Z"
NEXT = "2026-01-01T02:00:00Z"
LATER = "2026-01-01T03:00:00Z"
POINT = (0, 0)


def parent(clear=0.8):
    cloud = 1 - Fraction(str(clear))
    frames = tuple(CloudFrame(time, (cloud, 0, 0, cloud), True) for time in (START, NEXT))
    return PinnedMember("fixture", RUN, "one", 0, 1, (Footprint("region", (-20, -20, 20, 20), frames),))


def paths(model=PathModel("stationary"), *, members=None, replicates=1):
    return build_paths((parent(),) if members is None else members, model, seed=741, replicates=replicates)


def window(path):
    return path.clear_window("region", START, END, POINT, POINT)


class PathTests(TestCase):
    def test_axis_fixture_exact_and_seeded_survival(self):
        cases = (
            (parent(0.6), PathModel("stationary", 1), 0.6, 0, "0.60"),
            (parent(), PathModel("advected", 1, (0.01, 0)), 0.8, 6, "0.2097152"),
            (parent(), PathModel("advected", 12, (0.01, 0)), 0.8, 6, "0.72"),
            (parent(), PathModel("strips", 1, (0.01, 0), (0, 1)), 0.8, 0, "0.80"),
        )
        for member, model, clear, distance, expected in cases:
            with self.subTest(model=model):
                analytic = axis_survival(clear, distance, model.width_km)
                self.assertEqual(analytic, Fraction(expected))
                draws = paths(model, members=(member,), replicates=1000)
                survival = sum(draw.mass for draw in draws if window(draw) == "pass")
                self.assertLess(abs(survival - analytic), Fraction(1, 20))
                self.assertTrue(all(window(draw) != "unknown" for draw in draws[:10]))

    def test_reproducible_shared_ranks_and_exact_mass(self):
        frames = parent().footprints[0].frames
        footprints = (
            Footprint("region", (-20, -20, 2, 20), frames),
            Footprint("east", (2, -20, 20, 20), frames),
        )
        one = replace(parent(), mass=Fraction(2, 3), footprints=footprints)
        two = replace(one, member=7, mass=Fraction(1, 3))
        draw_model = PathModel("advected", 1, (0.01, 0))
        draws = paths(draw_model, members=(one, two), replicates=31)
        reordered = paths(draw_model, members=(two, one), replicates=31)
        for member in (one, two):
            children = [draw for draw in draws if draw.parent.member == member.member]
            self.assertEqual(sum(draw.mass for draw in children), member.mass)
            self.assertTrue(all(draw.parent is member for draw in children))
        one_signature, two_signature = [], []
        for draw, same in zip(draws, reordered[31:] + reordered[:31]):
            first = draw.mask_at("region", START, POINT)
            # Move 6 km east with the deck. This is a second site and UTC instant.
            self.assertEqual(first, draw.mask_at("east", END, (6, 0)))
            self.assertEqual(first, same.mask_at("region", START, POINT))
            (one_signature if draw.parent.member == 0 else two_signature).append(first)
        self.assertNotEqual(one_signature, two_signature)
        subtotal = paths(draw_model, members=(two,), replicates=3)
        self.assertEqual(sum(draw.mass for draw in subtotal), Fraction(1, 3))

    def test_strip_coherence_and_intervening_tile(self):
        strip_draws = paths(PathModel("strips", 1, (0, 0), (0, 1)), replicates=20)
        for draw in strip_draws:
            self.assertEqual(draw.mask_at("region", START, (-10, 0)),
                             draw.mask_at("region", START, (10, 0)))

        tile_draws = paths(PathModel("advected", 1, (0.01, 0)), replicates=30)
        self.assertTrue(any(
            draw.mask_at("region", START, POINT) == draw.mask_at("region", END, POINT) == 0
            and window(draw) == "fail"
            for draw in tile_draws
        ))

    def test_midpoint_law_and_hourly_interpolation(self):
        frame = CloudFrame(START, (0.4, 0.5, 0.5, 0.8), True)
        law = _mask_law(frame)
        self.assertEqual(sum(law), 1)
        self.assertEqual(law[0], Fraction(1, 5))
        for bit, fraction in zip((1, 2, 4), (Fraction(2, 5), Fraction(1, 2), Fraction(1, 2))):
            self.assertEqual(sum(mass for mask, mass in enumerate(law) if mask & bit), fraction)
        candidates = overlap_candidates(frame.fractions[:3], frame.fractions[3])
        self.assertEqual(law[7], (min(c[7] for c in candidates) + max(c[7] for c in candidates)) / 2)
        expected = ("1/5", "1/12", "2/15", "1/12", "2/15", "1/12", "2/15", "3/20")
        self.assertEqual(law, tuple(map(Fraction, expected)))

        clear = CloudFrame(START, (0, 0, 0, 0), True)
        cloudy = CloudFrame(NEXT, (1, 0, 0, 1), True)
        member = replace(parent(), footprints=(Footprint("region", (-1, -1, 1, 1), (clear, cloudy)),))
        for draw in paths(members=(member,), replicates=20):
            middle = "2026-01-01T01:30:00Z"
            mask = draw.mask_at("region", middle, POINT)
            self.assertIn(mask, (0, 1))
            self.assertEqual(draw.clear_window("region", START, middle, POINT, POINT),
                             "pass" if mask == 0 else "fail")
            self.assertEqual(draw.clear_window("region", START, NEXT, POINT, POINT), "fail")
        self.assertEqual({draw.mask_at("region", middle, POINT)
                          for draw in paths(members=(member,), replicates=20)}, {0, 1})

    def test_missing_support_cannot_certify_clearance(self):
        clear = CloudFrame(START, (0, 0, 0, 0), True)
        unsupported = (
            CloudFrame(NEXT, (0, None, 0, 0), True),
            CloudFrame(NEXT, (0, 0, 0, 0)),
            CloudFrame(NEXT, (0.8, 0.1, 0, 0.2), True),
            CloudFrame(LATER, (0, 0, 0, 0), True),
        )
        for second in unsupported:
            with self.subTest(frame=second):
                support = Footprint("region", (-1, -1, 1, 1), (clear, second))
                draw, = paths(members=(replace(parent(), footprints=(support,)),))
                self.assertEqual(draw.mask_at("region", START, POINT), 0)
                self.assertIsNone(draw.mask_at("region", END, POINT))
                self.assertEqual(window(draw), "unknown")
                self.assertIsNone(draw.mask_at("region", START, (5, 0)))
                self.assertIsNone(draw.mask_at("absent", START, POINT))
                self.assertEqual(draw.clear_window("region", START, END, POINT, (2, 0)), "unknown")

        support = Footprint("region", (-1, -1, 1, 1), (clear, unsupported[0], unsupported[-1]))
        draw, = paths(members=(replace(parent(), footprints=(support,)),))
        self.assertEqual(draw.mask_at("region", LATER, POINT), 0)
        self.assertEqual(draw.clear_window("region", START, LATER, POINT, POINT), "unknown")

    def test_malformed_inputs_rejected(self):
        base = parent()
        footprint, = base.footprints
        invalid_members = (
            (base, base),
            (replace(base, mass=0),),
            (replace(base, mass=0.6), replace(base, member=1, mass=0.5)),
            (replace(base, revision=""),),
            (replace(base, run="2026-01-01T00:00:00"),),
            (replace(base, footprints=(replace(footprint, frames=footprint.frames[::-1]),)),),
            (replace(base, footprints=(replace(footprint, bounds=(1, -1, -1, 1)),)),),
            (replace(base, footprints=(footprint, footprint)),),
            (replace(base, footprints=(footprint, replace(footprint, name="overlap"))),),
        )
        for members in invalid_members:
            with self.subTest(members=members), self.assertRaises(ValueError):
                paths(members=members)
        for values in ((0, 0), (0, False, 0, 0), (0, float("nan"), 0, 0), (0, -0.01, 0, 0)):
            bad = replace(footprint, frames=(CloudFrame(START, values, True),))
            with self.subTest(values=values), self.assertRaises(ValueError):
                paths(members=(replace(base, footprints=(bad,)),))
        for model in (PathModel("other"), PathModel("stationary", 0),
                      PathModel("stationary", 1, (0.01, 0)),
                      PathModel("strips", 1, (0, 0), (1, 1))):
            with self.subTest(model=model), self.assertRaises(ValueError):
                paths(model)
