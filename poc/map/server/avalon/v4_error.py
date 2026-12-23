"""Integration error for exact libraries and fixed whole-suite simulations."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Context, Decimal, ROUND_CEILING
from fractions import Fraction

from .v4_margins import Case, Prices, Result, compare_margins
from .v4_worlds import Number


ComparisonKey = tuple[str, str, str, str]  # Case, vertex, candidate, rival
FIXED_SUITE = "fixed-independent-whole-suite"


def _finite(value: Number, label: str) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, Fraction)):
        raise ValueError(f"{label} must be a finite number")
    try:
        return Fraction(str(value)) if isinstance(value, float) else Fraction(value)
    except (ValueError, OverflowError) as error:
        raise ValueError(f"{label} must be a finite number") from error


def _nonnegative(value: Number, label: str) -> Fraction:
    number = _finite(value, label)
    if number < 0:
        raise ValueError(f"{label} must be nonnegative")
    return number


@dataclass(frozen=True)
class PayoffRange:
    key: ComparisonKey
    lower: Fraction
    upper: Fraction

    def __post_init__(self):
        key = self.key
        if (not isinstance(key, tuple) or len(key) != 4
                or any(not isinstance(part, str) or not part or part != part.strip() for part in key)
                or key[2] == key[3]):
            raise ValueError("expected case, vertex, candidate and distinct rival IDs")
        lower = _finite(self.lower, "lower payoff")
        upper = _finite(self.upper, "upper payoff")
        if lower > upper:
            raise ValueError("lower payoff exceeds upper payoff")
        object.__setattr__(self, "lower", lower)
        object.__setattr__(self, "upper", upper)


@dataclass(frozen=True)
class SamplingPlan:
    comparisons: tuple[PayoffRange, ...]
    replications: int
    alpha: Fraction
    sampling_design: str

    def __post_init__(self):
        if self.sampling_design != FIXED_SUITE:
            raise ValueError("sampling requires a fixed independent whole-suite design")
        if type(self.replications) is not int or self.replications <= 0:
            raise ValueError("expected a positive fixed replication count")
        alpha = _finite(self.alpha, "alpha")
        if not 0 < alpha < 1:
            raise ValueError("alpha must be strictly between zero and one")
        if (not isinstance(self.comparisons, tuple) or not self.comparisons
                or any(not isinstance(entry, PayoffRange) for entry in self.comparisons)):
            raise ValueError("expected a nonempty tuple of payoff ranges")
        if len({entry.key for entry in self.comparisons}) != len(self.comparisons):
            raise ValueError("comparison keys must be unique")
        object.__setattr__(self, "alpha", alpha)


@dataclass(frozen=True)
class LowerMargin:
    mean: Fraction
    simulation_allowance: Fraction
    numerical_allowance: Fraction

    @property
    def adjusted_lower(self) -> Fraction:
        return self.mean - self.simulation_allowance - self.numerical_allowance


@dataclass(frozen=True)
class ExactEvaluation:
    margins: Result
    numerical_allowance: Fraction
    simulation_allowance: Fraction = Fraction(0)


def evaluate_exact(
    cases: Mapping[str, Case], *, home: str, prices: Prices | None = None,
    preferred_drive: Number = 0, switch_hurdle: Number = 0, numerical_error: Number = 0,
    unresolved: tuple[str, ...] = (),
) -> ExactEvaluation:
    """Enumerate the #745 finite library and deduct any separately bounded numerical error."""
    numerical = _nonnegative(numerical_error, "numerical error")
    margins = compare_margins(
        cases, home=home, prices=prices, preferred_drive=preferred_drive,
        switch_hurdle=switch_hurdle, error_allowance=numerical, unresolved=unresolved,
    )
    return ExactEvaluation(margins, numerical)


def _simultaneous_factor(plan: SamplingPlan) -> Fraction:
    # Round the positive expression upward so a numerical rounding accident cannot create a lead.
    context = Context(prec=50, rounding=ROUND_CEILING)
    ratio = context.divide(
        Decimal(len(plan.comparisons) * plan.alpha.denominator), Decimal(plan.alpha.numerator),
    )
    log_ratio = context.next_plus(context.ln(ratio))
    variance_factor = context.divide(log_ratio, Decimal(2 * plan.replications))
    return Fraction(context.next_plus(context.sqrt(variance_factor)))


def evaluate_sample(
    plan: SamplingPlan, replicates: Iterable[Mapping[ComparisonKey, Number]], *,
    numerical_error: Number = 0,
) -> dict[ComparisonKey, LowerMargin]:
    """Bound all declared contrast means simultaneously at level 1 - alpha."""
    if not isinstance(plan, SamplingPlan):
        raise ValueError("expected a predeclared SamplingPlan")
    numerical = _nonnegative(numerical_error, "numerical error")
    if not isinstance(replicates, Iterable):
        raise ValueError("expected an iterable of whole-suite replicates")
    totals = {entry.key: Fraction(0) for entry in plan.comparisons}
    count = 0
    for count, row in enumerate(replicates, start=1):
        if count > plan.replications:
            raise ValueError("received more than the fixed replication count")
        if not isinstance(row, Mapping) or row.keys() != totals.keys():
            raise ValueError("each whole-suite replicate must cover exactly the declared comparisons")
        for entry in plan.comparisons:
            payoff = _finite(row[entry.key], "replicate payoff")
            if not entry.lower <= payoff <= entry.upper:
                raise ValueError("replicate payoff outside its fixed range")
            totals[entry.key] += payoff
    if count != plan.replications:
        raise ValueError("received fewer than the fixed replication count")
    factor = _simultaneous_factor(plan)
    return {
        entry.key: LowerMargin(
            totals[entry.key] / count, (entry.upper - entry.lower) * factor, numerical,
        )
        for entry in plan.comparisons
    }
