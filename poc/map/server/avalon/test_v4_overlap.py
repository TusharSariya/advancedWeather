"""Offline synthetic checks for exact common-support overlap."""

from decimal import Decimal
from fractions import Fraction
from itertools import combinations, product
from unittest import TestCase

from .v4_overlap import column_score_bounds, overlap_candidates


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
