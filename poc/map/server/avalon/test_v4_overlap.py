"""Offline synthetic checks for exact common-support overlap."""

from decimal import Decimal
from fractions import Fraction
from itertools import combinations, product
from unittest import TestCase

from .v4_overlap import (
    column_score_bounds,
    overlap_candidates,
    reconciled_column_score_bounds,
    reconciled_overlap_candidates,
    union_residual,
)


def _inverse(matrix):
    """Invert a square matrix by row elimination, or return None if singular."""
    size = len(matrix)
    augmented = [
        [Fraction(value) for value in row]
        + [Fraction(index == col) for col in range(size)]
        for index, row in enumerate(matrix)
    ]
    for col in range(size):
        pivot = next((row for row in range(col, size) if augmented[row][col]), None)
        if pivot is None:
            return None
        augmented[col], augmented[pivot] = augmented[pivot], augmented[col]
        divisor = augmented[col][col]
        augmented[col] = [value / divisor for value in augmented[col]]
        for row in range(size):
            if row != col:
                factor = augmented[row][col]
                augmented[row] = [
                    value - factor * pivot_value
                    for value, pivot_value in zip(augmented[row], augmented[col])
                ]
    return [row[size:] for row in augmented]


class OverlapTest(TestCase):
    def test_complete_tenths_grid_against_independent_lp_vertices(self):
        # Fix clear at 1 - union. The other seven masses satisfy four
        # equalities: their sum is the union, and the three marginals agree.
        # Each LP vertex has a basis of four independent mask columns, with
        # nonbasis masses set to zero. Degenerate bases can repeat a vertex.
        columns = {
            mask: (1, *(int(bool(mask & bit)) for bit in (1, 2, 4)))
            for mask in range(1, 8)
        }
        bases = []
        for masks in combinations(columns, 4):
            inverse = _inverse(list(zip(*(columns[mask] for mask in masks))))
            if inverse is not None:
                bases.append((masks, inverse))
        self.assertEqual(len(bases), 29)

        compatible_count = vertex_count = candidate_count = 0
        for low, middle, high, union in product(range(11), repeat=4):
            if not max(low, middle, high) <= union <= low + middle + high:
                continue
            compatible_count += 1
            covers = tuple(Fraction(value, 10) for value in (low, middle, high))
            total = Fraction(union, 10)
            vertices = set()
            for masks, inverse in bases:
                solution = [
                    sum(coefficient * value for coefficient, value in zip(row, (union, low, middle, high)))
                    for row in inverse
                ]
                if min(solution) < 0:
                    continue
                masses = [1 - total] + [Fraction(0)] * 7
                for mask, value in zip(masks, solution):
                    masses[mask] = value / 10
                vertices.add(tuple(masses))
            self.assertTrue(vertices, covers + (total,))
            vertex_count += len(vertices)

            candidates = overlap_candidates(covers, total)
            unique = set(candidates)
            self.assertEqual(len(candidates), len(unique))
            self.assertTrue(vertices <= unique, (covers, total, vertices - unique))
            candidate_count += len(candidates)
            for masses in candidates:
                self.assertGreaterEqual(min(masses), 0)
                self.assertEqual(sum(masses), 1)
                self.assertEqual(masses[0], 1 - total)
                for bit, cover in zip((1, 2, 4), covers):
                    self.assertEqual(sum(mass for mask, mass in enumerate(masses) if mask & bit), cover)

        self.assertEqual(compatible_count, 3641)
        self.assertEqual(vertex_count, 11801)
        self.assertEqual(candidate_count, 12761)

    def test_breakpoint_changes_the_comparison(self):
        scores = (1, 1, 0, 0, 0, 0, 0, 0)
        bounds = column_score_bounds((.4, .5, .5), .8, scores)
        self.assertEqual(bounds.minimum.value, Fraction(1, 5))
        self.assertEqual(bounds.maximum.value, Fraction(1, 2))
        self.assertEqual(bounds.maximum.masses[7], Fraction(1, 10))
        self.assertEqual(bounds.maximum.masses, tuple(
            Fraction(value, 10) for value in (2, 3, 0, 0, 0, 0, 4, 1)
        ))

        # Reference values for the endpoint and midpoint of the allowed triple
        # interval. At fixed t the largest low-only mass leaves the least
        # possible mass on low+middle and low+high.
        clear = Fraction(1, 5)
        low, middle, high = (Fraction(4, 10), Fraction(1, 2), Fraction(1, 2))
        excess = Fraction(3, 5)
        for triple, expected in zip(
            (Fraction(0), Fraction(3, 20), Fraction(3, 10)),
            (Fraction(2, 5), Fraction(9, 20), Fraction(3, 10)),
        ):
            low_only = low - triple - max(0, excess - triple - middle) - max(0, excess - triple - high)
            self.assertEqual(clear + low_only, expected)
            self.assertLess(expected, Fraction(47, 100))
        self.assertGreater(bounds.maximum.value, Fraction(47, 100))

    def test_signed_scores_and_a_nearly_disjoint_pair(self):
        epsilon = Fraction(1, 2**32)
        bounds = column_score_bounds(
            (Decimal("0.25"), Fraction(1, 4), 0), Fraction(1, 2) - epsilon,
            (0, 0, 0, -2, 0, 0, 0, 0),
        )
        self.assertEqual(bounds.minimum, bounds.maximum)
        self.assertEqual(bounds.minimum.value, -2 * epsilon)
        self.assertEqual(bounds.minimum.masses[3], epsilon)
        self.assertEqual(overlap_candidates((.1, .2, 0), .3)[0][3], 0)

    def test_rejects_infeasible_and_malformed_inputs(self):
        for covers, union in (
            ((.4, .1, .2), .3),
            ((.4, .1, .2), .8),
            ((-.1, .1, .2), .2),
            ((.4, .1, 1.1), 1),
            ((0, 0, 0), -.1),
            ((1, 1, 1), 1.1),
            ((.1, .2), .2),
            ((.1, .2, .3, .4), .4),
            ((.1, float("nan"), .3), .4),
            ((.1, True, .3), .4),
            ((.1, ".2", .3), .4),
            ((.1, .2, .3), Decimal("Infinity")),
            ((.1, .2, .3), None),
            (None, .4),
            (bytes(3), 0),
        ):
            with self.subTest(covers=covers, union=union), self.assertRaises(ValueError):
                overlap_candidates(covers, union)
        for scores in ((), (1,) * 9, (0,) * 7 + (float("inf"),), (0,) * 7 + (None,)):
            with self.subTest(scores=scores), self.assertRaises(ValueError):
                column_score_bounds((0, 0, 0), 0, scores)


class ReconciledOverlapTest(TestCase):
    def test_exact_tuples_delegate_unchanged(self):
        cases = (
            ((0, 0, 0), 0),
            ((Fraction(1, 10), Fraction(2, 10), Fraction(3, 10)), Fraction(4, 10)),
            ((0.4, 0.5, 0.5), 0.8),
        )
        scores = (1, 1, 0, -1, 0, 0, Fraction(1, 2), 0)
        for covers, union in cases:
            with self.subTest(covers=covers, union=union):
                exact_laws = overlap_candidates(covers, union)
                reconciled = reconciled_overlap_candidates(covers, union)
                self.assertEqual(reconciled.candidates, exact_laws)
                self.assertEqual(reconciled.residual, Fraction(0))
                self.assertFalse(reconciled.reconciled)
                self.assertEqual(reconciled.mode, "exact")
                self.assertEqual(reconciled.violation_kind, "none")

                exact_bounds = column_score_bounds(covers, union, scores)
                rec_bounds = reconciled_column_score_bounds(covers, union, scores)
                self.assertEqual(rec_bounds.minimum, exact_bounds.minimum)
                self.assertEqual(rec_bounds.maximum, exact_bounds.maximum)
                self.assertEqual(rec_bounds.residual, Fraction(0))
                self.assertFalse(rec_bounds.reconciled)
                self.assertEqual(rec_bounds.mode, "exact")
                self.assertEqual(rec_bounds.violation_kind, "none")

    def test_clear_sky_total_above_sum_layers_outer_envelope(self):
        # Real WeatherNext 3 near-zero residual example from #886:
        # L=0, M=0.0007, H=0, T=0.0067 -> residual = 0.0060.
        covers = (Decimal("0"), Decimal("0.0007"), Decimal("0"))
        union = Decimal("0.0067")
        residual, kind = union_residual(covers, union)
        self.assertEqual(residual, Fraction(6, 1000))
        self.assertEqual(kind, "total_above_sum_layers")

        clear_scores = (1, 0, 0, 0, 0, 0, 0, 0)
        bounds = reconciled_column_score_bounds(covers, union, clear_scores)
        self.assertTrue(bounds.reconciled)
        self.assertEqual(bounds.mode, "envelope")
        self.assertEqual(bounds.violation_kind, "total_above_sum_layers")
        self.assertEqual(bounds.residual, Fraction(6, 1000))
        # Outer envelope covers both projecting T -> L+M+H (clear=0.9993)
        # and raising a layer to match T (clear=0.9933).
        self.assertEqual(bounds.minimum.value, Fraction(9933, 10000))
        self.assertEqual(bounds.maximum.value, Fraction(9993, 10000))

        # Every minimal-L1 3-simplex point stays inside the envelope across
        # single-mask indicators and mixed signed score vectors.
        rec = reconciled_overlap_candidates(covers, union)
        self.assertEqual(len(rec.projected_tuples), 4)
        score_vectors = [
            tuple(int(i == k) for i in range(8)) for k in range(8)
        ] + [(1, 1, 0, 0, 0, 0, 0, 0), (1, 0, 0, -1, 1, 0, 0, -2)]
        l_f, m_f, h_f = (Fraction(v) for v in covers)
        t_f = Fraction(union)
        interior_points = [
            ((l_f + Fraction(2, 1000), m_f + Fraction(1, 1000), h_f + Fraction(1, 1000)), t_f - Fraction(2, 1000)),
            ((l_f + Fraction(3, 1000), m_f + Fraction(3, 1000), h_f), t_f),
            ((l_f, m_f, h_f + Fraction(3, 1000)), t_f - Fraction(3, 1000)),
        ]
        for sv in score_vectors:
            env = reconciled_column_score_bounds(covers, union, sv)
            for proj_covers, proj_union in interior_points:
                pt = column_score_bounds(proj_covers, proj_union, sv)
                self.assertGreaterEqual(pt.minimum.value, env.minimum.value)
                self.assertLessEqual(pt.maximum.value, env.maximum.value)

    def test_total_below_max_layer_includes_breakpoints(self):
        covers = (Fraction(5, 10), Fraction(45, 100), Fraction(2, 10))
        union = Fraction(4, 10)
        residual, kind = union_residual(covers, union)
        self.assertEqual(residual, Fraction(1, 10))
        self.assertEqual(kind, "total_below_max_layer")

        rec = reconciled_overlap_candidates(covers, union, max_residual=Fraction(1, 10))
        self.assertTrue(rec.reconciled)
        self.assertEqual(rec.mode, "envelope")
        self.assertEqual(rec.violation_kind, "total_below_max_layer")
        # Breakpoints at t = 0.40, 0.45 (where M stops clamping), and 0.50.
        self.assertEqual(len(rec.projected_tuples), 3)
        self.assertIn(((Fraction(45, 100), Fraction(45, 100), Fraction(2, 10)), Fraction(45, 100)), rec.projected_tuples)

        # Interior points along the clamping path stay inside the envelope.
        clear_scores = (1, 0, 0, 0, 0, 0, 0, 0)
        env_clear = reconciled_column_score_bounds(covers, union, clear_scores)
        self.assertEqual(env_clear.minimum.value, Fraction(5, 10))
        self.assertEqual(env_clear.maximum.value, Fraction(6, 10))
        low_only = (0, 1, 0, 0, 0, 0, 0, 0)
        env_low = reconciled_column_score_bounds(covers, union, low_only)
        for target_t in (Fraction(42, 100), Fraction(45, 100), Fraction(47, 100)):
            clamped = tuple(min(c, target_t) for c in covers)
            pt = column_score_bounds(clamped, target_t, low_only)
            self.assertGreaterEqual(pt.minimum.value, env_low.minimum.value)
            self.assertLessEqual(pt.maximum.value, env_low.maximum.value)

    def test_residual_cap_boundary_and_zero_tolerance(self):
        # residual == max_residual succeeds.
        covers = (Fraction(0), Fraction(0), Fraction(0))
        union = Fraction(1, 10)
        rec = reconciled_overlap_candidates(covers, union, max_residual=Fraction(1, 10))
        self.assertTrue(rec.reconciled)
        self.assertEqual(rec.residual, Fraction(1, 10))

        # max_residual=0 accepts exact tuples and rejects any positive residual.
        exact = reconciled_overlap_candidates((0.1, 0.2, 0.3), 0.4, max_residual=0)
        self.assertFalse(exact.reconciled)
        self.assertEqual(exact.mode, "exact")
        with self.assertRaises(ValueError):
            reconciled_overlap_candidates((0, 0, 0), Fraction(1, 10000), max_residual=0)

    def test_rejects_gross_violations_and_invalid_inputs(self):
        # Gross violations above max_residual must raise ValueError.
        for covers, union, cap in (
            ((0.0, 0.0, 0.0), 0.1001, Fraction(1, 10)),
            ((0.5, 0.1, 0.1), 0.39, Fraction(1, 10)),
            ((0.1, 0.1, 0.1), 0.9, Fraction(1, 10)),
            ((0.8, 0.8, 0.8), 0.2, Fraction(1, 10)),
            # Out-of-range, NaN, Inf, bool, string.
            ((-0.01, 0.0, 0.0), 0.0, Fraction(1, 10)),
            ((0.0, 0.0, 1.01), 1.0, Fraction(1, 10)),
            ((0.0, 0.0, 0.0), -0.01, Fraction(1, 10)),
            ((0.0, 0.0, 0.0), 1.01, Fraction(1, 10)),
            ((float("nan"), 0.0, 0.0), 0.0, Fraction(1, 10)),
            ((0.0, float("inf"), 0.0), 0.0, Fraction(1, 10)),
            ((True, 0.0, 0.0), 0.0, Fraction(1, 10)),
            (("0.1", 0.0, 0.0), 0.1, Fraction(1, 10)),
            # Invalid max_residual values.
            ((0.0, 0.0, 0.0), 0.0, -0.01),
            ((0.0, 0.0, 0.0), 0.0, 1.01),
            ((0.0, 0.0, 0.0), 0.0, float("nan")),
            ((0.0, 0.0, 0.0), 0.0, True),
        ):
            with self.subTest(covers=covers, union=union, cap=cap), self.assertRaises(ValueError):
                reconciled_overlap_candidates(covers, union, max_residual=cap)
        with self.assertRaises(ValueError):
            reconciled_column_score_bounds((0, 0, 0), 0.01, (1,) * 7)
        with self.assertRaises(ValueError):
            union_residual((-0.1, 0.0, 0.0), 0.0)
        with self.assertRaises(ValueError):
            union_residual((0.0, 0.0, 0.0), 1.1)
