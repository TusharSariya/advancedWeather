"""Exact three-layer overlap on common support with total cover as the union."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction


Number = int | float | Decimal | Fraction
# Mask indices are bit sets: low = 1, middle = 2, high = 4.
MaskMasses = tuple[Fraction, ...]
_LAYER_BITS = (1, 2, 4)
_ALL_LAYERS = 7


@dataclass(frozen=True)
class ColumnExtremum:
    value: Fraction
    masses: MaskMasses


@dataclass(frozen=True)
class ColumnBounds:
    minimum: ColumnExtremum
    maximum: ColumnExtremum


def _number(value: Number) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, Fraction)):
        raise ValueError("expected a finite number")
    try:
        # Use the reported decimal value for float inputs.
        return Fraction(str(value)) if isinstance(value, float) else Fraction(value)
    except (ValueError, OverflowError) as error:
        raise ValueError("expected a finite number") from error


def _numbers(values: Sequence[Number], size: int) -> tuple[Fraction, ...]:
    if (
        not isinstance(values, Sequence)
        or isinstance(values, (str, bytes, bytearray, memoryview))
        or len(values) != size
    ):
        raise ValueError(f"expected a sequence of {size} numbers")
    return tuple(_number(value) for value in values)


def overlap_candidates(
    layer_fractions: Sequence[Number], union_fraction: Number
) -> tuple[MaskMasses, ...]:
    """Return unique feasible endpoint and breakpoint laws in mask order.

    The caller supplies low, middle and high fractions on the same support
    and a total fraction that means their union. Invalid fractions raise
    ValueError. The candidates include every feasible vertex.
    """
    covers = _numbers(layer_fractions, 3)
    union = _number(union_fraction)
    if any(not 0 <= cover <= 1 for cover in (*covers, union)):
        raise ValueError("cloud fractions must lie within [0, 1]")
    total = sum(covers)
    if not max(covers) <= union <= total:
        raise ValueError("cloud fractions are incompatible with the union")

    excess = total - union
    lower = max(Fraction(0), excess - union)
    upper = min(*covers, excess / 2)
    triple_candidates = {lower, upper}
    for cover in covers:
        breakpoint = excess - cover
        if lower <= breakpoint <= upper:
            triple_candidates.add(breakpoint)

    candidates = {}
    for triple in sorted(triple_candidates):
        pair_minima = [max(Fraction(0), excess - triple - cover) for cover in covers]
        residual = excess - 2 * triple - sum(pair_minima)
        # Each pair is indexed by the one layer missing from it.
        for residual_pair in range(3):
            pair_masses = pair_minima.copy()
            pair_masses[residual_pair] += residual
            masses = [Fraction(0)] * 8
            masses[0] = 1 - union
            masses[_ALL_LAYERS] = triple
            for bit, cover, pair_mass in zip(_LAYER_BITS, covers, pair_masses):
                masses[_ALL_LAYERS ^ bit] = pair_mass
                masses[bit] = cover - excess + triple + pair_mass
            candidates[tuple(masses)] = None
    return tuple(candidates)


def column_score_bounds(
    layer_fractions: Sequence[Number], union_fraction: Number, scores: Sequence[Number]
) -> ColumnBounds:
    """Return the exact minimum and maximum for eight fixed mask scores."""
    weights = _numbers(scores, 8)
    extrema = [
        ColumnExtremum(sum(weight * mass for weight, mass in zip(weights, masses)), masses)
        for masses in overlap_candidates(layer_fractions, union_fraction)
    ]
    return ColumnBounds(
        min(extrema, key=lambda extremum: extremum.value),
        max(extrema, key=lambda extremum: extremum.value),
    )
