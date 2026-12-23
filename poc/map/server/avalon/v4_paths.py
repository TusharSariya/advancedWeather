"""Synthetic regional mask fields derived from already pinned member values."""

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from fractions import Fraction
from hashlib import sha256
from itertools import accumulate
import json
from math import ceil, floor

from .timeline_index import stamp, utc
from .v4_overlap import MaskMasses, Number, _number, _numbers, overlap_candidates


@dataclass(frozen=True)
class CloudFrame:
    valid: str
    # Low, middle, high and total. None marks an unavailable input.
    fractions: tuple[Number | None, ...]
    common_union: bool = False


@dataclass(frozen=True)
class Footprint:
    name: str
    # Projected bounds in km, west/south included and east/north excluded.
    bounds: tuple[Number, Number, Number, Number]
    frames: tuple[CloudFrame, ...]


@dataclass(frozen=True)
class PinnedMember:
    source: str
    run: str
    revision: str
    member: str | int
    mass: Number
    footprints: tuple[Footprint, ...]


@dataclass(frozen=True)
class PathModel:
    kind: str
    width_km: Number = 1
    velocity_km_s: tuple[Number, Number] = (0, 0)
    # An exact unit normal in the projected plane, for strips only.
    strip_normal: tuple[Number, Number] = (1, 0)


def _time(value):
    if not isinstance(value, str):
        raise ValueError("expected an offset-aware valid time")
    return stamp(value)


def _seconds(delta):
    return Fraction(delta // timedelta(microseconds=1), 1_000_000)


def _size(value):
    value = _number(value)
    if value <= 0:
        raise ValueError("expected a positive width")
    return value


def _mask_law(frame):
    if not isinstance(frame, CloudFrame) or type(frame.common_union) is not bool:
        raise ValueError("expected a cloud frame with an explicit support flag")
    if not isinstance(frame.fractions, tuple) or len(frame.fractions) != 4:
        raise ValueError("expected four cloud fractions or missing values")
    fractions = tuple(None if value is None else _number(value) for value in frame.fractions)
    if any(value is not None and not 0 <= value <= 1 for value in fractions):
        raise ValueError("cloud fractions must lie within [0, 1]")
    if not frame.common_union or None in fractions:
        return None
    low, middle, high, union = fractions
    layers = low, middle, high
    if not max(layers) <= union <= sum(layers):
        return None

    candidates = overlap_candidates(layers, union)
    triple = (min(row[7] for row in candidates) + max(row[7] for row in candidates)) / 2
    excess = sum(layers) - union
    minima = [max(0, excess - triple - layer) for layer in layers]
    extra = (excess - 2 * triple - sum(minima)) / 3
    masses = [Fraction(0)] * 8
    masses[0], masses[7] = 1 - union, triple
    for bit, cover, minimum in zip((1, 2, 4), layers, minima):
        masses[7 ^ bit] = minimum + extra
        masses[bit] = cover - excess + triple + masses[7 ^ bit]
    return tuple(masses)


@dataclass(frozen=True)
class _Support:
    bounds: tuple[Fraction, ...]
    times: tuple[Fraction, ...]
    laws: tuple[MaskMasses | None, ...]

    def contains(self, point):
        west, south, east, north = self.bounds
        x, y = point
        return west <= x < east and south <= y < north

    def law(self, time):
        index = bisect_left(self.times, time)
        if index < len(self.times) and self.times[index] == time:
            return self.laws[index]
        if index == 0 or index == len(self.times):
            return None
        start, end = self.times[index - 1:index + 1]
        before, after = self.laws[index - 1:index + 1]
        if end - start != 3600 or before is None or after is None:
            return None
        fraction = (time - start) / (end - start)
        return tuple(a + fraction * (b - a) for a, b in zip(before, after))


def _supports(parent, origin):
    supports = {}
    if not isinstance(parent.footprints, tuple):
        raise ValueError("expected a tuple of pinned footprints")
    for footprint in parent.footprints:
        if (not isinstance(footprint, Footprint) or not isinstance(footprint.name, str)
                or not footprint.name or footprint.name in supports):
            raise ValueError("expected unique footprint names")
        bounds = _numbers(footprint.bounds, 4)
        west, south, east, north = bounds
        if west >= east or south >= north:
            raise ValueError("expected positive footprint dimensions")
        for existing in supports.values():
            w, s, e, n = existing.bounds
            if max(west, w) < min(east, e) and max(south, s) < min(north, n):
                raise ValueError("expected disjoint footprints")
        if not isinstance(footprint.frames, tuple):
            raise ValueError("expected a tuple of pinned cloud frames")
        laws = tuple(_mask_law(frame) for frame in footprint.frames)
        times = tuple(_seconds(_time(frame.valid) - origin) for frame in footprint.frames)
        if (any(time < 0 for time in times)
                or any(b <= a for a, b in zip(times, times[1:]))):
            raise ValueError("expected increasing valid times at or after initialization")
        supports[footprint.name] = _Support(bounds, times, laws)
    return supports


def _rank(key):
    payload = json.dumps(key, separators=(",", ":")).encode("ascii")
    return Fraction(int.from_bytes(sha256(payload).digest(), "big"), 2**256)


class RegionalPath:
    """One draw shared by all ray and site queries for a pinned parent."""

    def __init__(self, parent, origin, supports, model, seed, replicate, mass):
        self.parent = parent
        self.model = model
        self.replicate = replicate
        self.mass = mass
        self._origin = origin
        self._supports = supports
        self._key = (seed, parent.source, utc(origin), parent.revision, parent.member, replicate)
        dimensions = 1 if model.kind == "strips" else 2
        self._offset = tuple(_rank((*self._key, "offset", axis)) for axis in range(dimensions))

    def _grid(self, time, point):
        x, y = (value - speed * time for value, speed in zip(point, self.model.velocity_km_s))
        if self.model.kind == "strips":
            nx, ny = self.model.strip_normal
            axes = (x * nx + y * ny,)
        else:
            axes = x, y
        return tuple(axis / self.model.width_km + shift for axis, shift in zip(axes, self._offset))

    def _tile_rank(self, grid):
        return _rank((*self._key, "tile", *(floor(axis) for axis in grid)))

    def mask_at(self, footprint, valid, point):
        """Return an eight-mask index, or None for unavailable support."""
        support = self._supports.get(footprint)
        time = _seconds(_time(valid) - self._origin)
        point = _numbers(point, 2)
        if support is None or not support.contains(point):
            return None
        masses = support.law(time)
        if masses is None:
            return None
        rank = self._tile_rank(self._grid(time, point))
        return next(mask for mask, upper in enumerate(accumulate(masses)) if rank < upper)

    def clear_window(self, footprint, start, end, start_point, end_point):
        """Test mask zero along a straight segment for a closed time window.

        Return 'pass', 'fail', or 'unknown'. An uncovered segment is unknown.
        This predicate concerns only synthetic cloud masks.
        """
        a, b = (_seconds(_time(valid) - self._origin) for valid in (start, end))
        if a >= b:
            raise ValueError("expected a positive time window")
        first, last = _numbers(start_point, 2), _numbers(end_point, 2)
        support = self._supports.get(footprint)
        if support is None or not (support.contains(first) and support.contains(last)):
            return "unknown"

        left, right = self._grid(a, first), self._grid(b, last)

        def grid(time):
            return tuple(x + (time - a) / (b - a) * (y - x) for x, y in zip(left, right))

        splits = {a, b, *(time for time in support.times if a < time < b)}
        for x, y in zip(left, right):
            lo, hi = sorted((x, y))
            if ceil(hi) - floor(lo) > 10_000:
                # Bound the reference implementation's work on extreme geometry.
                return "unknown"
            for edge in range(floor(lo) + 1, ceil(hi)):
                splits.add(a + (b - a) * (edge - x) / (y - x))

        times = sorted(splits)
        laws = {time: support.law(time) for time in times}
        unknown = False
        for time, law in laws.items():
            if law is None:
                unknown = True
            elif self._tile_rank(grid(time)) >= law[0]:
                return "fail"
        for start, end in zip(times, times[1:]):
            midpoint = (start + end) / 2
            law = support.law(midpoint)
            if law is None:
                unknown = True
                continue
            rank = self._tile_rank(grid(midpoint))
            # Between splits the tile rank is constant and mass varies linearly.
            # At a split the actual endpoint tile was tested separately above.
            if rank >= law[0] or rank > min(laws[start][0], laws[end][0]):
                return "fail"
        return "unknown" if unknown else "pass"


def build_paths(members, model, *, seed, replicates):
    """Subdivide one pinned run's member masses for one structural model."""
    if type(seed) is not int or type(replicates) is not int or replicates <= 0:
        raise ValueError("expected an integer seed and positive replicate count")
    if not isinstance(model, PathModel) or model.kind not in ("stationary", "advected", "strips"):
        raise ValueError("expected a stationary, advected or strip model")
    velocity = _numbers(model.velocity_km_s, 2)
    normal = _numbers(model.strip_normal, 2)
    if (model.kind == "stationary" and any(velocity)
            or model.kind != "strips" and normal != (1, 0)
            or sum(v * v for v in normal) != 1):
        raise ValueError("invalid motion or strip orientation")
    model = PathModel(model.kind, _size(model.width_km), velocity, normal)

    if not isinstance(members, Sequence) or isinstance(members, (str, bytes)):
        raise ValueError("expected a sequence of pinned members")
    prepared = []
    roster = set()
    pin = None
    for parent in members:
        if (not isinstance(parent, PinnedMember)
                or any(not isinstance(value, str) or not value for value in (parent.source, parent.revision))
                or type(parent.member) not in (int, str) or parent.member == ""):
            raise ValueError("expected pinned source, revision and member identity")
        origin = _time(parent.run)
        identity = parent.source, origin, parent.revision
        if (pin is not None and identity != pin) or parent.member in roster:
            raise ValueError("expected distinct members from one pinned source and run")
        pin = identity
        roster.add(parent.member)
        mass = _number(parent.mass)
        if not 0 < mass <= 1:
            raise ValueError("expected positive parent masses")
        prepared.append((parent, origin, _supports(parent, origin), mass))
    if not 0 < sum(row[3] for row in prepared) <= 1:
        raise ValueError("expected a parent mass subtotal in (0, 1]")
    return tuple(
        RegionalPath(parent, origin, supports, model, seed, replicate, mass / replicates)
        for parent, origin, supports, mass in prepared
        for replicate in range(replicates)
    )


def axis_survival(clear_fraction, distance_km, width_km):
    """Exact idealized survival for uniform offset, constant cover and axial motion."""
    clear, distance, width = _number(clear_fraction), _number(distance_km), _size(width_km)
    if not 0 <= clear <= 1 or distance < 0:
        raise ValueError("expected a clear fraction and nonnegative distance")
    whole = floor(distance / width)
    remainder = distance / width - whole
    return clear**(whole + 1) * (1 - remainder + remainder * clear)
