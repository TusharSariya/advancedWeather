"""Join fixed-weight policy outcomes and enumerate finite joint completions."""

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from itertools import product


Number = int | float | Decimal | Fraction


@dataclass(frozen=True)
class WorldKey:
    snapshot: str
    site: str
    member: str
    latent_draw: str
    signal: str


@dataclass(frozen=True)
class World:
    key: WorldKey
    weight: Number


@dataclass(frozen=True)
class Unknown:
    name: str


@dataclass(frozen=True)
class PolicyOutcome:
    key: WorldKey
    policy: str
    quality: Number | Unknown


@dataclass(frozen=True)
class JoinedWorld:
    key: WorldKey
    weight: Fraction
    qualities: tuple[Fraction | Unknown, ...]


@dataclass(frozen=True)
class CompletedWorld:
    key: WorldKey
    weight: Fraction
    qualities: tuple[Fraction, ...]


@dataclass(frozen=True)
class Completion:
    assignment: tuple[tuple[str, Fraction], ...]
    worlds: tuple[CompletedWorld, ...]


@dataclass(frozen=True)
class JointWorlds:
    policies: tuple[str, ...]
    worlds: tuple[JoinedWorld, ...]
    _domains: tuple[tuple[str, tuple[Fraction, ...]], ...]
    _compatible: tuple[tuple[Fraction, ...], ...] | None

    def unknown_weight(self, *policies: str) -> Fraction:
        """Count each unknown row once across selected policies, defaulting to all."""
        indexes = tuple(self.policies.index(policy) for policy in policies or self.policies)
        unknown_weights = (
            world.weight for world in self.worlds
            if any(isinstance(world.qualities[index], Unknown) for index in indexes)
        )
        return sum(unknown_weights, Fraction(0))

    def completions(self) -> Iterator[Completion]:
        """Yield complete worlds in domain order or in the supplied case order."""
        names = tuple(name for name, _ in self._domains)
        cases: Iterable[tuple[Fraction, ...]]
        if self._compatible is None:
            cases = product(*(domain for _, domain in self._domains))
        else:
            cases = self._compatible
        for case in cases:
            assignment = tuple(zip(names, case))
            resolved = dict(assignment)
            worlds = []
            for world in self.worlds:
                qualities = tuple(
                    resolved[quality.name] if isinstance(quality, Unknown) else quality
                    for quality in world.qualities
                )
                worlds.append(CompletedWorld(world.key, world.weight, qualities))
            yield Completion(assignment, tuple(worlds))


def _identifier(value) -> bool:
    return isinstance(value, str) and bool(value) and value == value.strip()


def _rows(values, label):
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes, bytearray, memoryview)):
        raise ValueError(f"{label} must be a sequence")
    return values


def _fraction(value: Number) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, Fraction)):
        raise ValueError("weights and qualities must be finite numbers in [0, 1]")
    try:
        result = Fraction(str(value)) if isinstance(value, float) else Fraction(value)
    except (ValueError, OverflowError) as error:
        raise ValueError("weights and qualities must be finite numbers in [0, 1]") from error
    if not 0 <= result <= 1:
        raise ValueError("weights and qualities must be in [0, 1]")
    return result


def _check_key(key: WorldKey, snapshot: str) -> None:
    if not isinstance(key, WorldKey) or not all(_identifier(value) for value in (
        key.snapshot, key.site, key.member, key.latent_draw, key.signal,
    )):
        raise ValueError("world key requires snapshot, site, member, latent draw and signal IDs")
    if key.snapshot != snapshot:
        raise ValueError("world key belongs to a different snapshot")


def join_worlds(
    snapshot: str,
    policies: Sequence[str],
    worlds: Sequence[World],
    outcomes: Sequence[PolicyOutcome],
    member_weights: Mapping[str, Number],
    domains: Mapping[str, Sequence[Number]],
    *,
    compatible: Sequence[Mapping[str, Number]] | None = None,
) -> JointWorlds:
    """Validate one snapshot's world table and its total coverage by each policy.

    Unknown names are shared across every row and policy in this table.
    Without an explicit compatible table, the supplied domains vary
    independently. Each explicit case must assign every named unknown.
    """
    if not _identifier(snapshot):
        raise ValueError("snapshot ID is required")
    policy_ids = tuple(_rows(policies, "policies"))
    if (
        not policy_ids or not all(map(_identifier, policy_ids))
        or len(set(policy_ids)) != len(policy_ids)
    ):
        raise ValueError("expected unique nonempty policy IDs")
    if not isinstance(member_weights, Mapping) or not all(map(_identifier, member_weights)):
        raise ValueError("member weights must be keyed by member ID")
    expected = {member: _fraction(weight) for member, weight in member_weights.items()}
    if sum(expected.values()) != 1:
        raise ValueError("declared member weights must sum to one")

    weights = {}
    actual = {}
    for world in _rows(worlds, "worlds"):
        if not isinstance(world, World):
            raise ValueError("expected World rows")
        _check_key(world.key, snapshot)
        if world.key in weights:
            raise ValueError("duplicate world key")
        weight = _fraction(world.weight)
        weights[world.key] = weight
        actual[world.key.member] = actual.get(world.key.member, Fraction(0)) + weight
    if actual != expected:
        raise ValueError("world weights must match declared member weights")

    by_world = {key: {} for key in weights}
    names = {}
    for outcome in _rows(outcomes, "outcomes"):
        if not isinstance(outcome, PolicyOutcome):
            raise ValueError("expected PolicyOutcome rows")
        _check_key(outcome.key, snapshot)
        if (
            not _identifier(outcome.policy) or outcome.policy not in policy_ids
            or outcome.key not in by_world
        ):
            raise ValueError("outcome has an undeclared policy or world key")
        row = by_world[outcome.key]
        if outcome.policy in row:
            raise ValueError("duplicate policy outcome for world")
        quality = outcome.quality
        if isinstance(quality, Unknown):
            if not _identifier(quality.name):
                raise ValueError("unknown outcome requires an ID")
            names[quality.name] = None
        else:
            quality = _fraction(quality)
        row[outcome.policy] = quality
    if any(len(row) != len(policy_ids) for row in by_world.values()):
        raise ValueError("world is missing an outcome for a declared policy")

    if not isinstance(domains, Mapping) or domains.keys() != names.keys():
        raise ValueError("supply one domain per unknown ID")
    allowed = {}
    for name, values in domains.items():
        domain = tuple(dict.fromkeys(_fraction(value) for value in _rows(values, "domain")))
        if not domain:
            raise ValueError("unknown domain must be nonempty")
        allowed[name] = domain

    cases = None
    if compatible is not None:
        cases = {}
        for case in _rows(compatible, "compatible assignments"):
            if not isinstance(case, Mapping) or case.keys() != allowed.keys():
                raise ValueError("compatible assignment must cover every unknown ID")
            values = tuple(_fraction(case[name]) for name in allowed)
            if any(value not in domain for value, domain in zip(values, allowed.values())):
                raise ValueError("compatible assignment is outside an unknown domain")
            cases[values] = None
        if not cases:
            raise ValueError("no compatible assignments")

    joined = tuple(
        JoinedWorld(key, weight, tuple(by_world[key][policy] for policy in policy_ids))
        for key, weight in weights.items()
    )
    return JointWorlds(
        policy_ids, joined, tuple(allowed.items()), None if cases is None else tuple(cases),
    )
