"""Resolve eclipses from independently timed, site-matched geometry."""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from math import acos, isfinite, pi, sqrt

from .event_geometry import FRAME, EventSpec, ObserverSite, Provenance, available, stamp, utc


@dataclass(frozen=True)
class TimedAngle:
    valid_utc: str
    degrees: float


@dataclass(frozen=True)
class SolarTrack:
    event_id: str
    site: ObserverSite
    sun_radius_deg: float
    moon_radius_deg: float
    separation: tuple[TimedAngle, ...]
    contact_uncertainty_seconds: float
    provenance: Provenance
    grazing: bool = False
    lunar_latitude_range_deg: tuple[float, float] | None = None
    limb_model: str | None = None
    limb_latitude_range_deg: tuple[float, float] | None = None
    limb_geometry_verified: bool = False


@dataclass(frozen=True)
class LunarPhases:
    event_id: str
    # Positive phase intervals only. A missing phase carries no coverage claim.
    intervals: dict[str, tuple[str, str]]
    contact_uncertainty_seconds: float
    provenance: Provenance


@dataclass(frozen=True)
class MoonTrack:
    site: ObserverSite
    altitude: tuple[TimedAngle, ...]
    altitude_uncertainty_deg: float
    provenance: Provenance


def _source_gap(spec, provenance, support, now):
    if provenance.support != support:
        return 'unsupported-source-geometry'
    return available(spec, provenance, now)


def _contains(provenance, start, end):
    return utc(provenance.valid_start_utc) <= start < end <= utc(provenance.valid_end_utc)


def _bounded_track(samples, provenance, lower, upper):
    """Require continuous piecewise-linear support at the declared event cadence."""
    cadence = provenance.cadence_seconds
    if len(samples) < 2 or cadence is None or not isfinite(cadence) or cadence <= 0:
        return ()
    track = tuple((utc(row.valid_utc), row.degrees) for row in samples)
    if not _contains(provenance, track[0][0], track[-1][0]):
        return ()
    if any(not lower <= value <= upper for _, value in track):
        return ()
    if any(not 0 < (b[0] - a[0]).total_seconds() <= cadence for a, b in zip(track, track[1:])):
        return ()
    return track


def _below(track, limit):
    """Positive-duration intervals where the linear track is strictly below a limit."""
    intervals = []
    for (t0, a), (t1, b) in zip(track, track[1:]):
        if a >= limit and b >= limit:
            continue
        if a >= limit:
            t0 = t0 + (t1 - t0) * ((limit - a) / (b - a))
        elif b >= limit:
            t1 = t0 + (t1 - t0) * ((limit - a) / (b - a))
        if t0 >= t1:
            continue
        if intervals and a < limit and intervals[-1][1] == t0:
            intervals[-1] = (intervals[-1][0], t1)
        else:
            intervals.append((t0, t1))
    return intervals


def _clip(track, start, end):
    def at(instant):
        for (t0, a), (t1, b) in zip(track, track[1:]):
            if t0 <= instant <= t1:
                return a + (b - a) * ((instant - t0) / (t1 - t0))
        raise ValueError('Time is outside track support')

    return ((start, at(start)), *((t, v) for t, v in track if start < t < end),
            (end, at(end)))


def _interval(start, end):
    return {'start_utc': stamp(start), 'end_utc': stamp(end),
            'duration_seconds': (end - start).total_seconds()}


def _obscuration(sun, moon, separation):
    """Area occulted as a fraction of the round solar disc."""
    if separation >= sun + moon:
        return 0.0
    if separation <= abs(sun - moon):
        return (min(sun, moon) / sun) ** 2
    a = (separation**2 + sun**2 - moon**2) / (2 * separation * sun)
    b = (separation**2 + moon**2 - sun**2) / (2 * separation * moon)
    radicand = ((sun + moon)**2 - separation**2) * (separation**2 - (sun - moon)**2)
    area = sun**2 * acos(max(-1, min(1, a))) + moon**2 * acos(max(-1, min(1, b))) - sqrt(radicand) / 2
    return area / (pi * sun**2)


def _limb_gap(source):
    if not source.grazing:
        return None
    needed, covered = source.lunar_latitude_range_deg, source.limb_latitude_range_deg
    if not source.limb_model or needed is None or covered is None:
        return 'lunar-limb-coverage-unverified'
    low, high = covered
    if source.limb_model.casefold() == 'sldem2015':
        low, high = max(low, -60), min(high, 60)
    if not -90 <= low <= needed[0] <= needed[1] <= high <= 90:
        return 'lunar-limb-latitude-outside-coverage'
    if not source.limb_geometry_verified:
        return 'lunar-limb-geometry-unverified'
    # Round discs cannot resolve individual grazing limb contacts.
    return 'grazing-limb-contacts-unsupported'


def _solar(spec, source, now):
    record = dict(event_id=None, status='unresolved', contacts=None, central_type=None,
                  support=None, maximum_obscuration_fraction=None,
                  contact_uncertainty_seconds=None, provenance=None, reason=None)
    if source is None:
        return dict(record, reason='local-solar-geometry-unavailable')
    if source.site != spec.site:
        return dict(record, reason='observer-position-elevation-or-datum-mismatch')
    if source.provenance.frame != FRAME:
        return dict(record, reason='topocentric-solar-geometry-unverified')
    gap = _source_gap(spec, source.provenance, 'solar-disc-linear', now)
    if gap:
        return dict(record, reason=gap)
    record.update(event_id=source.event_id, provenance=asdict(source.provenance))
    if not (0 < source.sun_radius_deg < 1 and 0 < source.moon_radius_deg < 1):
        return dict(record, reason='invalid-disc-radii')
    uncertainty = source.contact_uncertainty_seconds
    if not isfinite(uncertainty) or uncertainty < 0:
        return dict(record, reason='contact-uncertainty-unverified')
    track = _bounded_track(source.separation, source.provenance, 0, 180)
    if not track:
        return dict(record, reason='solar-track-support-incomplete')

    sun, moon = source.sun_radius_deg, source.moon_radius_deg
    t_min, minimum = min(track, key=lambda point: point[1])
    record['maximum_obscuration_fraction'] = _obscuration(sun, moon, minimum)
    record['maximum_obscuration_utc'] = stamp(t_min)
    record['limb_model'] = source.limb_model
    gap = _limb_gap(source)
    if gap:
        return dict(record, reason=gap)

    partial = _below(track, sun + moon)
    if not partial:
        reason = 'external-tangency-unresolved' if minimum == sun + moon else 'no-overlap-in-source-window'
        return dict(record, reason=reason)
    margin = timedelta(seconds=uncertainty)
    if len(partial) != 1 or not (
        track[0][0] < partial[0][0] - margin < partial[0][1] + margin < track[-1][0]
    ):
        return dict(record, reason='full-c1-c4-support-unverified')
    c1, c4 = partial[0]
    start, end = _usable_window(spec)
    if max(start, c1) >= min(end, c4):
        return dict(record, reason='solar-event-outside-usable-window')
    central = _below(track, abs(sun - moon))
    if len(central) > 1 or (not central and minimum == abs(sun - moon)):
        return dict(record, reason='central-tangency-or-multiple-intersections')
    eclipse = _interval(c1, c4)
    record.update(status='partial-only', contacts={'C1': stamp(c1), 'C4': stamp(c4)},
                  support={'eclipse': eclipse, 'partial': [eclipse],
                           'central': None, 'full_c2_c3': False},
                  contact_uncertainty_seconds=uncertainty)
    if central:
        c2, c3 = central[0]
        record['support'].update(partial=[_interval(c1, c2), _interval(c3, c4)],
                                 central=_interval(c2, c3),
                                 full_c2_c3=start <= c2 - margin and c3 + margin <= end)
        record['contacts'].update(C2=stamp(c2), C3=stamp(c3))
        record.update(status='central', central_type='total' if moon > sun else 'annular')
    return record


def _usable_window(spec):
    start = utc(spec.start_utc)
    if spec.setup_utc is not None:
        start = max(start, utc(spec.setup_utc))
    return start, utc(spec.end_utc)


def _lunar(spec, phases, moon, now):
    record = dict(event_id=None, status='unresolved', phases={},
                  mathematical_horizon='unresolved', reason=None, provenance=None,
                  moon_provenance=None, contact_uncertainty_seconds=None, altitude_uncertainty_deg=None)
    if phases is None:
        return dict(record, reason='lunar-phase-times-unavailable')
    gap = _source_gap(spec, phases.provenance, 'lunar-phase-contacts', now)
    if gap:
        return dict(record, reason=gap)
    uncertainty = phases.contact_uncertainty_seconds
    if not isfinite(uncertainty) or uncertainty < 0:
        return dict(record, reason='contact-uncertainty-unverified')
    record.update(event_id=phases.event_id, contact_uncertainty_seconds=uncertainty,
                  provenance=asdict(phases.provenance))
    bounds, prior = {}, None
    if set(phases.intervals) - {'penumbral', 'partial', 'total'}:
        return dict(record, reason='invalid-lunar-phase-intervals')
    for name in ('penumbral', 'partial', 'total'):
        if name not in phases.intervals:
            continue
        a, b = map(utc, phases.intervals[name])
        if not _contains(phases.provenance, a, b) or (prior and not prior[0] <= a < b <= prior[1]):
            return dict(record, reason='invalid-lunar-phase-intervals')
        bounds[name] = prior = (a, b)

    if not bounds:
        return dict(record, reason='lunar-phase-times-unavailable')
    start, end = _usable_window(spec)
    margin = timedelta(seconds=uncertainty)
    track = ()
    moon_gap = 'site-matched-lunar-altitude-unavailable'
    if moon is not None and moon.site == spec.site and moon.provenance.frame == FRAME:
        moon_gap = _source_gap(spec, moon.provenance, 'lunar-altitude-linear', now)
        if moon_gap is None and isfinite(moon.altitude_uncertainty_deg) and moon.altitude_uncertainty_deg >= 0:
            track = _bounded_track(moon.altitude, moon.provenance, -90, 90)
        if track:
            record.update(moon_provenance=asdict(moon.provenance),
                          altitude_uncertainty_deg=moon.altitude_uncertainty_deg)
        elif moon_gap is None:
            moon_gap = 'lunar-track-support-or-uncertainty-unverified'

    for name, (a, b) in bounds.items():
        phase = dict(phase=_interval(a, b), usable_window=None, above_horizon_intervals=[],
                     mathematical_horizon='unresolved', reason=moon_gap)
        record['phases'][name] = phase
        lo, hi = max(start, a), min(end, b)
        if lo >= hi:
            phase['reason'] = 'phase-outside-usable-window'
            continue
        phase['usable_window'] = _interval(lo, hi)
        if not track:
            continue
        # The horizon classification covers the whole phase and timing margin.
        if not track[0][0] <= a - margin < b + margin <= track[-1][0]:
            phase['reason'] = 'full-lunar-phase-altitude-support-unverified'
            continue
        error = moon.altitude_uncertainty_deg
        above = _below(tuple((t, -value) for t, value in track), -error)
        below = _below(track, -error)
        phase['above_horizon_intervals'] = [
            _interval(max(x, lo, a + margin), min(y, hi, b - margin)) for x, y in above
            if max(x, lo, a + margin) < min(y, hi, b - margin)
        ]
        phase_track = _clip(track, a - margin, b + margin)
        if all(value < -error for _, value in phase_track):
            phase.update(mathematical_horizon='below-horizon', reason=None)
        elif all(value > error for _, value in phase_track):
            phase.update(mathematical_horizon='above-horizon', reason=None)
        elif (any(x < b - margin and a + margin < y for x, y in above)
              and any(x < b - margin and a + margin < y for x, y in below)):
            phase.update(mathematical_horizon='crosses-horizon', reason=None)
        else:
            phase['reason'] = 'phase-horizon-status-within-uncertainty'

    relevant = [p for p in record['phases'].values() if p['usable_window'] is not None]
    if not relevant:
        return dict(record, reason='phase-outside-usable-window')
    outer = relevant[0]
    horizon = outer['mathematical_horizon']
    status = 'resolved' if horizon in ('above-horizon', 'crosses-horizon') else horizon
    return dict(record, status=status, mathematical_horizon=horizon, reason=outer['reason'])


def eclipse_sky(spec: EventSpec, now: datetime, *, solar: SolarTrack | None = None,
                lunar: LunarPhases | None = None, moon: MoonTrack | None = None):
    """Sky adapter result with event timing independent of weather frames."""
    if spec.target == 'sun':
        result = _solar(spec, solar, now)
    elif spec.target == 'moon':
        result = _lunar(spec, lunar, moon, now)
    else:
        raise ValueError('Eclipse geometry requires a Sun or Moon EventSpec')
    return {'spec': asdict(spec), 'kind': 'solar' if spec.target == 'sun' else 'lunar', **result}
