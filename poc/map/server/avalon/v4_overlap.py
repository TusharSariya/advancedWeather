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


@dataclass(frozen=True)
class ReconciledOverlap:
    candidates: tuple[MaskMasses, ...]
    residual: Fraction
    reconciled: bool
    mode: str
    violation_kind: str
    projected_tuples: tuple[tuple[tuple[Fraction, Fraction, Fraction], Fraction], ...]


@dataclass(frozen=True)
class ReconciledColumnBounds:
    minimum: ColumnExtremum
    maximum: ColumnExtremum
    residual: Fraction
    reconciled: bool
    mode: str
    violation_kind: str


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


def union_residual(layer_fractions: Sequence[Number], union_fraction: Number) -> tuple[Fraction, str]:
    """Return exact union-violation residual and violation kind without modifying inputs."""
    covers = _numbers(layer_fractions, 3)
    union = _number(union_fraction)
    if any(not 0 <= cover <= 1 for cover in (*covers, union)):
        raise ValueError("cloud fractions must lie within [0, 1]")
    lower = max(covers)
    upper = min(Fraction(1), sum(covers))
    if union < lower:
        return lower - union, "total_below_max_layer"
    if union > upper:
        return union - upper, "total_above_sum_layers"
    return Fraction(0), "none"


def reconciled_overlap_candidates(
    layer_fractions: Sequence[Number],
    union_fraction: Number,
    *,
    max_residual: Number = Fraction(1, 10),
) -> ReconciledOverlap:
    """Return sound outer-envelope overlap laws within ``max_residual``.

    When exact union holds, delegates unchanged to ``overlap_candidates`` with
    ``mode="exact"``, ``reconciled=False``, and ``residual=0``.

    When ``0 < residual <= max_residual``, returns the union of exact overlap
    vertices across both minimal reconciliation directions:
      (a) projecting ``T`` onto ``[max(L,M,H), min(1, L+M+H)]`` with original
          layers ``(L, M, H)``, and
      (b) minimally adjusting the violating layer(s) to match ``T`` (clamping
          layers along ``t -> min(c, t)`` including breakpoints when ``T < max``,
          or placing the deficit ``T - (L+M+H)`` onto each layer individually
          when ``T > sum`` — the extreme vertices of the minimal-L1 2-simplex).

    Gross violations with ``residual > max_residual`` or invalid values raise
    ``ValueError``.
    """
    covers = _numbers(layer_fractions, 3)
    union = _number(union_fraction)
    limit = _number(max_residual)
    if not Fraction(0) <= limit <= Fraction(1):
        raise ValueError("max_residual must lie within [0, 1]")
    residual, violation_kind = union_residual(covers, union)
    if residual == 0:
        return ReconciledOverlap(
            candidates=overlap_candidates(covers, union),
            residual=Fraction(0),
            reconciled=False,
            mode="exact",
            violation_kind="none",
            projected_tuples=((covers, union),),
        )
    if residual > limit:
        raise ValueError(
            f"cloud fractions exceed max reconciliation residual ({float(residual):.6f} > {float(limit):.6f})"
        )

    projected: dict[tuple[tuple[Fraction, Fraction, Fraction], Fraction], None] = {}
    if violation_kind == "total_below_max_layer":
        lo_union = max(covers)
        # Include T, lo_union, and intermediate layer breakpoints so the entire
        # piecewise-linear clamping path t -> (min(L,t), min(M,t), min(H,t), t)
        # is exactly bracketed by its vertices.
        break_ts = sorted({union, lo_union, *(c for c in covers if union < c < lo_union)})
        for target_t in break_ts:
            clamped = tuple(min(c, target_t) for c in covers)
            projected[(clamped, target_t)] = None
    else:
        layer_sum = sum(covers)
        deficit = union - layer_sum
        # (a) Project total down to L + M + H with original layers.
        projected[(covers, layer_sum)] = None
        # (b) Extreme vertices of the minimal-L1 2-simplex raising layers to sum to T.
        # Since c_i + deficit = T - sum_{j != i} c_j <= T <= 1, each vertex stays in [0, 1].
        for idx in range(3):
            adjusted = list(covers)
            adjusted[idx] = covers[idx] + deficit
            projected[(tuple(adjusted), union)] = None

    merged: dict[MaskMasses, None] = {}
    for proj_covers, proj_union in projected:
        for law in overlap_candidates(proj_covers, proj_union):
            merged[law] = None
    return ReconciledOverlap(
        candidates=tuple(merged),
        residual=residual,
        reconciled=True,
        mode="envelope",
        violation_kind=violation_kind,
        projected_tuples=tuple(projected),
    )


def reconciled_column_score_bounds(
    layer_fractions: Sequence[Number],
    union_fraction: Number,
    scores: Sequence[Number],
    *,
    max_residual: Number = Fraction(1, 10),
) -> ReconciledColumnBounds:
    """Return sound outer-envelope score bounds for eight fixed mask scores."""
    weights = _numbers(scores, 8)
    reconciled = reconciled_overlap_candidates(
        layer_fractions, union_fraction, max_residual=max_residual
    )
    extrema = [
        ColumnExtremum(sum(weight * mass for weight, mass in zip(weights, masses)), masses)
        for masses in reconciled.candidates
    ]
    return ReconciledColumnBounds(
        minimum=min(extrema, key=lambda extremum: extremum.value),
        maximum=max(extrema, key=lambda extremum: extremum.value),
        residual=reconciled.residual,
        reconciled=reconciled.reconciled,
        mode=reconciled.mode,
        violation_kind=reconciled.violation_kind,
    )
