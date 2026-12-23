"""Offline exposure replay over dated, bounded piecewise-linear margins."""

from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from fractions import Fraction
from itertools import pairwise


class Outcome(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"


def _utc(instant: datetime) -> datetime:
    if not isinstance(instant, datetime) or instant.utcoffset() is None:
        raise ValueError("expected a dated timestamp with an explicit offset")
    return instant.astimezone(timezone.utc)


def _number(value: int | float | Fraction) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float, Fraction)):
        raise ValueError("expected a finite number")
    try:
        return Fraction(str(value)) if isinstance(value, float) else Fraction(value)
    except ValueError as error:
        raise ValueError("expected a finite number") from error


def _offset(origin: datetime, instant: datetime) -> Fraction:
    elapsed = _utc(instant) - origin
    return Fraction(elapsed.days * 86400 + elapsed.seconds) + Fraction(
        elapsed.microseconds, 1_000_000
    )


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime

    def __post_init__(self):
        object.__setattr__(self, "start", _utc(self.start))
        object.__setattr__(self, "end", _utc(self.end))
        if self.end <= self.start:
            raise ValueError("window must have positive duration")

    @property
    def seconds(self) -> Fraction:
        return _offset(self.start, self.end)


@dataclass(frozen=True)
class Margin:
    """Bounds relative to a passing threshold of zero."""

    lower: Fraction
    upper: Fraction

    def __post_init__(self):
        object.__setattr__(self, "lower", _number(self.lower))
        object.__setattr__(self, "upper", _number(self.upper))
        if self.lower > self.upper:
            raise ValueError("margin lower bound exceeds upper bound")


@dataclass(frozen=True)
class Segment:
    """Bounds interpolate linearly over the window. Omit unsupported segments."""

    window: Window
    start_margin: Margin
    end_margin: Margin

    def __post_init__(self):
        if not isinstance(self.window, Window) or not all(
            isinstance(margin, Margin) for margin in (self.start_margin, self.end_margin)
        ):
            raise ValueError("expected a window and two margin bounds")


@dataclass(frozen=True)
class Interval:
    """Exact second offsets from the result's UTC origin."""

    start: Fraction
    end: Fraction
    outcome: Outcome


@dataclass(frozen=True)
class Clearance:
    window: Window
    intervals: tuple[Interval, ...]
    contacts: tuple[tuple[Fraction, Outcome], ...]


def _bounds(lower: Fraction, upper: Fraction) -> Outcome:
    if lower >= 0:
        return Outcome.PASS
    if upper < 0:
        return Outcome.FAIL
    return Outcome.UNKNOWN


def _joint(outcomes) -> Outcome:
    states = set(outcomes)
    if Outcome.FAIL in states:
        return Outcome.FAIL
    return Outcome.UNKNOWN if Outcome.UNKNOWN in states else Outcome.PASS


def _partition(window: Window, path, contacts):
    starts = []
    spans = []
    splits = {Fraction(0), window.seconds, *contacts}
    previous_end = window.start
    for segment in path:
        if not isinstance(segment, Segment):
            raise ValueError("expected margin segments")
        start, end = segment.window.start, segment.window.end
        if start < previous_end or end > window.end:
            raise ValueError("segments must be ordered, disjoint and inside the event")
        previous_end = end

        a, b = _offset(window.start, start), _offset(window.start, end)
        starts.append(a)
        spans.append((a, b, segment))
        splits.update((a, b))
        for at_start, at_end in (
            (segment.start_margin.lower, segment.end_margin.lower),
            (segment.start_margin.upper, segment.end_margin.upper),
        ):
            if at_start * at_end < 0:
                splits.add(a - at_start * (b - a) / (at_end - at_start))

    def outcome(t):
        index = bisect_right(starts, t) - 1
        if index < 0:
            return Outcome.UNKNOWN
        a, b, segment = spans[index]
        if t >= b:
            return Outcome.UNKNOWN
        fraction = (t - a) / (b - a)
        return _bounds(
            segment.start_margin.lower * (1 - fraction) + segment.end_margin.lower * fraction,
            segment.start_margin.upper * (1 - fraction) + segment.end_margin.upper * fraction,
        )

    return splits, outcome


def clearance(window: Window, paths, *, contacts=()) -> Clearance:
    """Evaluate one coherent path or compute clearance common to all supplied paths."""
    if not isinstance(window, Window):
        raise ValueError("expected an event window")
    contact_offsets = tuple(_offset(window.start, time) for time in contacts)
    if tuple(sorted(set(contact_offsets))) != contact_offsets or any(
        not 0 <= contact < window.seconds for contact in contact_offsets
    ):
        raise ValueError("contacts must be strictly ordered inside the event")
    partitions = tuple(_partition(window, path, contact_offsets) for path in paths)
    if not partitions:
        raise ValueError("expected at least one path")
    cuts = sorted(set().union(*(splits for splits, _ in partitions)))

    def at(t):
        return _joint(outcome(t) for _, outcome in partitions)

    return Clearance(
        window,
        tuple(Interval(a, b, at((a + b) / 2)) for a, b in pairwise(cuts)),
        tuple((t, at(t)) for t in contact_offsets),
    )


@dataclass(frozen=True)
class Session:
    window: Window
    setup_seconds: Fraction = Fraction(0)
    pack_up_seconds: Fraction = Fraction(0)

    def __post_init__(self):
        if not isinstance(self.window, Window):
            raise ValueError("expected a session window")
        for name in ("setup_seconds", "pack_up_seconds"):
            value = _number(getattr(self, name))
            if value < 0:
                raise ValueError("overheads must be nonnegative")
            object.__setattr__(self, name, value)


def _usable(clear: Clearance, session: Session):
    if session.window.start < clear.window.start or session.window.end > clear.window.end:
        raise ValueError("session must be inside the event window")
    start = _offset(clear.window.start, session.window.start) + session.setup_seconds
    end = _offset(clear.window.start, session.window.end) - session.pack_up_seconds
    return start, end


def _duration(seconds):
    duration = _number(seconds)
    if duration <= 0:
        raise ValueError("exposure duration must be positive")
    return duration


def _longest(clear, start, end, allowed):
    if start >= end or any(state not in allowed for _, state in clear.contacts):
        return Fraction(0)
    runs = []
    for span in clear.intervals:
        lo, hi = max(start, span.start), min(end, span.end)
        if lo >= hi or span.outcome not in allowed:
            continue
        if runs and runs[-1][1] == lo:
            runs[-1] = (runs[-1][0], hi)
        else:
            runs.append((lo, hi))
    return max(
        (
            hi - lo for lo, hi in runs
            if all(lo <= instant <= hi for instant, _ in clear.contacts)
        ),
        default=Fraction(0),
    )


@dataclass(frozen=True)
class RecordingResult:
    guaranteed_seconds: Fraction
    possible_seconds: Fraction
    outcome: Outcome


def score_recording(clear: Clearance, session: Session, duration_seconds) -> RecordingResult:
    """Bound uninterrupted runs that cover every required contact."""
    duration = _duration(duration_seconds)
    start, end = _usable(clear, session)
    guaranteed = _longest(clear, start, end, {Outcome.PASS})
    possible = _longest(clear, start, end, {Outcome.PASS, Outcome.UNKNOWN})
    outcome = _bounds(guaranteed - duration, possible - duration)
    return RecordingResult(guaranteed, possible, outcome)


@dataclass(frozen=True)
class Observation:
    """One measured signal, with actual receipt and an exclusive expiry."""

    value: str
    observed: datetime
    received: datetime
    expires: datetime

    def __post_init__(self):
        for name in ("observed", "received", "expires"):
            object.__setattr__(self, name, _utc(getattr(self, name)))
        if not isinstance(self.value, str) or not self.value or not (
            self.observed <= self.received and self.observed < self.expires
        ):
            raise ValueError("invalid observation")


@dataclass(frozen=True)
class Trigger:
    """Check one signal at predeclared times and optionally use a fallback start."""

    checks: tuple[datetime, ...]
    value: str
    delay_seconds: Fraction = Fraction(0)
    fallback: datetime | None = None

    def __post_init__(self):
        checks = tuple(_utc(instant) for instant in self.checks)
        if not checks or checks != tuple(sorted(set(checks))):
            raise ValueError("expected strictly ordered check times")
        object.__setattr__(self, "checks", checks)
        delay = _number(self.delay_seconds)
        if delay < 0 or not isinstance(self.value, str) or not self.value:
            raise ValueError("invalid trigger signal or delay")
        object.__setattr__(self, "delay_seconds", delay)
        if self.fallback is not None:
            fallback = _utc(self.fallback)
            if fallback < checks[-1]:
                raise ValueError("fallback cannot start before the final check")
            object.__setattr__(self, "fallback", fallback)


@dataclass(frozen=True)
class ExposureChoice:
    """A fixed or triggered start and the history actually consulted, in UTC."""

    origin: datetime
    start: Fraction | None
    reason: str
    checks: tuple[tuple[datetime, Observation | None], ...] = ()


def choose_exposure(window: Window, policy: datetime | Trigger, observations=()) -> ExposureChoice:
    """Make the timing decision without any clearance path or future signal."""
    if isinstance(policy, datetime):
        return ExposureChoice(window.start, _offset(window.start, policy), "fixed")
    if not isinstance(policy, Trigger):
        raise ValueError("expected a fixed start or trigger policy")
    records = tuple(observations)
    if any(not isinstance(record, Observation) for record in records):
        raise ValueError("expected observations")
    identities = {(record.observed, record.received) for record in records}
    if len(identities) != len(records):
        raise ValueError("duplicate observation timestamps")

    history = []
    for instant in policy.checks:
        # A newer available observation supersedes an older one even if stale.
        record = max(
            (record for record in records if record.received <= instant),
            key=lambda record: (record.observed, record.received),
            default=None,
        )
        if record is not None and instant >= record.expires:
            record = None
        history.append((instant, record))
        if record is not None and record.value == policy.value:
            start = _offset(window.start, instant) + policy.delay_seconds
            return ExposureChoice(window.start, start, "triggered", tuple(history))
    if policy.fallback is None:
        return ExposureChoice(window.start, None, "no usable trigger", tuple(history))
    start = _offset(window.start, policy.fallback)
    return ExposureChoice(window.start, start, "fallback", tuple(history))


def score_exposure(
    clear: Clearance, session: Session, duration_seconds, choice: ExposureChoice
) -> Outcome:
    """Score only the selected interval, with setup, packing and contacts."""
    duration = _duration(duration_seconds)
    ready, stop = _usable(clear, session)
    if choice.origin != clear.window.start:
        raise ValueError("choice and clearance must have the same UTC origin")
    if choice.start is None:
        return Outcome.FAIL
    start, end = choice.start, choice.start + duration
    if start < ready or end > stop:
        return Outcome.FAIL
    states = [
        span.outcome for span in clear.intervals if span.start < end and start < span.end
    ]
    for instant, outcome in clear.contacts:
        states.append(outcome if start <= instant <= end else Outcome.FAIL)
    return _joint(states)
