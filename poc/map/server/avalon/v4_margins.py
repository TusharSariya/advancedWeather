"""Exact finite paired utility replay for small synthetic world libraries."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from itertools import combinations, permutations
from math import comb

from .v4_worlds import JointWorlds, Number, WorldKey


F = Fraction
METRICS = ("quality", "drive", "excess", "wait", "regret")
MAX_BASES = 50_000


@dataclass(frozen=True)
class Burden:
    drive: Number  # Round-trip hours
    wait: Number = 0  # Deliberate wait hours, excluding time counted as driving


@dataclass(frozen=True)
class Prices:
    preferred_drive: Number
    drive: Number = 0
    excess: Number = 0
    wait: Number = 0
    regret: Number = 0


@dataclass(frozen=True)
class MassRange:
    worlds: tuple[WorldKey, ...]
    lower: Number
    upper: Number


@dataclass(frozen=True)
class Case:
    worlds: JointWorlds
    burdens: Mapping[tuple[WorldKey, str], Burden]
    # None retains every original weight. A tuple permits redistribution within members.
    mass_ranges: tuple[MassRange, ...] | None = None


@dataclass(frozen=True)
class Witness:
    case: str
    completion: tuple[tuple[str, Fraction], ...]
    weights: tuple[tuple[WorldKey, Fraction], ...]


@dataclass(frozen=True)
class Endpoint:
    value: Fraction
    witness: Witness


@dataclass
class Bounds:
    low: Endpoint
    high: Endpoint

    def record(self, value, witness):
        if value < self.low.value:
            self.low = Endpoint(value, witness)
        if value > self.high.value:
            self.high = Endpoint(value, witness)


@dataclass
class Comparison:
    components: dict[str, Bounds] = field(default_factory=dict)
    quality_gain: Bounds | None = None
    quality_loss: Bounds | None = None
    utility: Bounds | None = None
    tie_at_vertex: Witness | None = None


@dataclass
class Result:
    status: str
    frontier: tuple[str, ...] = ()
    comparisons: dict[tuple[str, str], Comparison] = field(default_factory=dict)
    expected: dict[str, dict[str, Bounds]] = field(default_factory=dict)
    maximum_drive: dict[str, Endpoint] = field(default_factory=dict)
    winner: str | None = None
    limiting_rival: str | None = None
    adjusted_margin: Fraction | None = None
    clears_switch_hurdle: bool | None = None
    reason: str | None = None


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, Fraction)):
        raise ValueError(f"{label} must be a finite nonnegative number")
    try:
        value = F(str(value)) if isinstance(value, float) else F(value)
    except (ValueError, OverflowError) as error:
        raise ValueError(f"{label} must be a finite nonnegative number") from error
    if value < 0:
        raise ValueError(f"{label} must be a finite nonnegative number")
    return value


def _id(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def _dot(left, right):
    return sum((a * b for a, b in zip(left, right)), F(0))


def _intersection(equations):
    """Solve one square active system by exact Gaussian elimination."""
    rows = [list(coefficients) + [rhs] for coefficients, rhs in equations]
    size = len(rows)
    for column in range(size):
        pivot = next((index for index in range(column, size) if rows[index][column]), None)
        if pivot is None:
            return None
        rows[column], rows[pivot] = rows[pivot], rows[column]
        scale = rows[column][column]
        rows[column] = [value / scale for value in rows[column]]
        for index, row in enumerate(rows):
            if index != column and row[column]:
                rows[index] = [a - row[column] * b for a, b in zip(row, rows[column])]
    return tuple(row[-1] for row in rows)


class _WeightBudget(Exception):
    pass


def _weights(worlds, ranges):
    baseline = tuple(world.weight for world in worlds)
    if ranges is None:
        return (baseline,)
    if not isinstance(ranges, tuple):
        raise ValueError("weight ranges must be a tuple")
    keys = tuple(world.key for world in worlds)
    limits = []
    for constraint in ranges:
        if (
            not isinstance(constraint, MassRange) or not isinstance(constraint.worlds, tuple)
            or not constraint.worlds or not all(isinstance(key, WorldKey) and key in keys
                                                for key in constraint.worlds)
            or len(set(constraint.worlds)) != len(constraint.worlds)
        ):
            raise ValueError("mass range needs unique declared world keys")
        lower = _number(constraint.lower, "lower mass")
        upper = _number(constraint.upper, "upper mass")
        if not lower <= upper <= 1:
            raise ValueError("mass range must satisfy 0 <= lower <= upper <= 1")
        limits.append((set(constraint.worlds), lower, upper))

    # Eliminate one weight per member via its exact fixed total.
    members = {}
    for index, key in enumerate(keys):
        members.setdefault(key.member, []).append(index)
    totals = {member: sum(baseline[index] for index in indexes)
              for member, indexes in members.items()}
    pivots = {member: indexes[-1] for member, indexes in members.items() if totals[member]}
    free = tuple(index for index, key in enumerate(keys)
                 if totals[key.member] and pivots[key.member] != index)
    dimension = len(free)
    offsets = tuple(totals[key.member] if pivots.get(key.member) == index else F(0)
                    for index, key in enumerate(keys))
    coefficients = tuple(
        tuple(F(int(index == other) - int(pivots.get(key.member) == index
                                         and keys[other].member == key.member))
              for other in free)
        for index, key in enumerate(keys)
    )
    inequalities = [({key}, F(0), F(1)) for key in keys] + limits
    halfspaces = {}
    for subset, lower, upper in inequalities:
        indexes = tuple(index for index, key in enumerate(keys) if key in subset)
        constant = sum(offsets[index] for index in indexes)
        vector = tuple(sum((coefficients[index][j] for index in indexes), F(0))
                       for j in range(dimension))
        for normal, rhs in ((vector, upper - constant),
                            (tuple(-value for value in vector), constant - lower)):
            if any(normal):
                halfspaces[normal] = min(rhs, halfspaces.get(normal, rhs))
            elif rhs < 0:
                return ()
    if comb(len(halfspaces), dimension) > MAX_BASES:
        raise _WeightBudget
    vertices = {}
    for active in combinations(halfspaces.items(), dimension):
        point = _intersection(active)
        if point is not None and all(_dot(normal, point) <= rhs for normal, rhs in halfspaces.items()):
            complete = tuple(offset + _dot(row, point) for offset, row in zip(offsets, coefficients))
            vertices[complete] = None
    return tuple(vertices)


def _record(bounds, name, value, witness):
    if name in bounds:
        bounds[name].record(value, witness)
    else:
        endpoint = Endpoint(value, witness)
        bounds[name] = Bounds(endpoint, endpoint)


def _extend(bounds, value, witness):
    if bounds is None:
        endpoint = Endpoint(value, witness)
        return Bounds(endpoint, endpoint)
    bounds.record(value, witness)
    return bounds


def _evaluate(result, label, case, burdens, weights, preferred, costs, home):
    policies = case.worlds.policies
    home_index = policies.index(home)
    keys = tuple(world.key for world in case.worlds.worlds)
    for completion in case.worlds.completions():
        rows = {policy: [] for policy in policies}
        for world in completion.worlds:
            home_quality = world.qualities[home_index]
            for policy, quality in zip(policies, world.qualities):
                drive, wait = burdens[world.key, policy]
                rows[policy].append((quality, drive, max(0, drive - preferred),
                                     wait, max(0, home_quality - quality)))
        for vertex in weights:
            witness = Witness(label, completion.assignment, tuple(zip(keys, vertex)))
            means = {}
            for policy, values in rows.items():
                means[policy] = tuple(_dot(vertex, column) for column in zip(*values))
                for metric, value in zip(METRICS, means[policy]):
                    _record(result.expected[policy], metric, value, witness)
                longest = max(row[1] for weight, row in zip(vertex, values) if weight > 0)
                if policy not in result.maximum_drive or longest > result.maximum_drive[policy].value:
                    result.maximum_drive[policy] = Endpoint(longest, witness)
            for pair, comparison in result.comparisons.items():
                left, right = pair
                delta = tuple(a - b for a, b in zip(means[left], means[right]))
                for metric, value in zip(METRICS, delta):
                    _record(comparison.components, metric, value, witness)
                quality_changes = tuple(a[0] - b[0] for a, b in zip(rows[left], rows[right]))
                gain = _dot(vertex, (max(0, change) for change in quality_changes))
                loss = _dot(vertex, (max(0, -change) for change in quality_changes))
                comparison.quality_gain = _extend(comparison.quality_gain, gain, witness)
                comparison.quality_loss = _extend(comparison.quality_loss, loss, witness)
                if costs is not None:
                    margin = delta[0] - _dot(costs, delta[1:])
                    comparison.utility = _extend(comparison.utility, margin, witness)
                    if margin == 0 and comparison.tie_at_vertex is None:
                        comparison.tie_at_vertex = witness


def _dominates(comparison):
    benefits = [comparison.components["quality"].low.value]
    benefits.extend(-comparison.components[metric].high.value for metric in METRICS[1:])
    return min(benefits) >= 0 and max(benefits) > 0


def compare_margins(
    cases: Mapping[str, Case], *, home: str, prices: Prices | None = None,
    preferred_drive: Number = 0, switch_hurdle: Number = 0, error_allowance: Number = 0,
    unresolved: tuple[str, ...] = (),
) -> Result:
    """Replay shared completions and common weights for every directed pair."""
    if not isinstance(cases, Mapping) or not _id(home) or not all(map(_id, cases)):
        raise ValueError("case and home IDs must be nonempty strings")
    if not isinstance(unresolved, tuple) or not all(map(_id, unresolved)):
        raise ValueError("unresolved alternatives must be a tuple of IDs")
    hurdle = _number(switch_hurdle, "switch hurdle")
    allowance = _number(error_allowance, "error allowance")
    preferred = _number(preferred_drive, "preferred drive")
    costs = None
    if prices is not None:
        if not isinstance(prices, Prices):
            raise ValueError("expected Prices")
        preferred = _number(prices.preferred_drive, "priced preferred drive")
        costs = tuple(_number(getattr(prices, metric), f"{metric} price") for metric in METRICS[1:])
    if not cases:
        return Result("abstain", reason="no declared cases")

    prepared = {}
    signature = None
    for label, case in cases.items():
        if not isinstance(case, Case) or not isinstance(case.worlds, JointWorlds):
            raise ValueError("expected a Case with joined worlds")
        policies = case.worlds.policies
        worlds = case.worlds.worlds
        if not worlds or home not in policies:
            raise ValueError("cases need joined worlds and the home policy")
        current = (frozenset(policies), worlds[0].key.snapshot)
        if signature is not None and signature != current:
            raise ValueError("all cases must cover the same snapshot and policies")
        signature = current
        required = {(world.key, policy) for world in worlds for policy in policies}
        if not isinstance(case.burdens, Mapping) or case.burdens.keys() != required:
            raise ValueError("burdens must cover every declared world and policy")
        burdens = {}
        for key, burden in case.burdens.items():
            if not isinstance(burden, Burden):
                raise ValueError("expected Burden for each policy-world pair")
            burdens[key] = (_number(burden.drive, "drive hours"), _number(burden.wait, "wait hours"))
        prepared[label] = (case, burdens)

    if set(unresolved) & set(policies):
        raise ValueError("unresolved alternatives overlap complete policies")
    result = Result(
        "trade-offs" if costs is None else "abstain",
        comparisons={pair: Comparison() for pair in permutations(sorted(policies), 2)},
        expected={policy: {} for policy in sorted(policies)},
    )
    for label, (case, burdens) in prepared.items():
        try:
            vertices = _weights(case.worlds.worlds, case.mass_ranges)
        except _WeightBudget:
            return Result("abstain", reason=f"weight enumeration budget exceeded in {label}")
        if not vertices:
            return Result("abstain", reason=f"inconsistent weight constraints in {label}")
        _evaluate(result, label, case, burdens, vertices, preferred, costs, home)

    result.frontier = tuple(policy for policy in result.expected if not any(
        right == policy and _dominates(comparison)
        for (_, right), comparison in result.comparisons.items()
    ))
    if unresolved:
        result.status = "abstain"
        result.reason = "unresolved alternatives: " + ", ".join(unresolved)
    elif costs is not None:
        for policy in result.expected:
            rivals = [(right, comparison.utility.low.value - allowance)
                      for (left, right), comparison in result.comparisons.items() if left == policy]
            if rivals:
                rival, margin = min(rivals, key=lambda entry: entry[1])
                if margin > 0:
                    result.status = "conditional-winner"
                    result.winner, result.limiting_rival, result.adjusted_margin = policy, rival, margin
                    if policy != home:
                        lower = result.comparisons[policy, home].utility.low.value - allowance
                        result.clears_switch_hurdle = lower >= hurdle
                    return result
        result.reason = "no strict positive adjusted margin against every rival"
    return result
