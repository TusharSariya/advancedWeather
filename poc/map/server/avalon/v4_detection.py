"""Replay event-specific detection over qualified, already scheduled episodes."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite, sqrt

from .aurora_geometry import Forecast, HEIGHTS_KM, readiness
from .brief_events import (
    PropagatedPass, ShadowDisplacement, ShadowPrediction, illuminated_pass, occultation,
)
from .eclipse_geometry import LunarPhases, MoonTrack, SolarTrack, eclipse_sky
from .event_geometry import EventSpec, TransitTiming, eligible_transit, sky_track, stamp, utc
from .object_geometry import Comet, Field, Radiant, object_position
from .observing_methods import (
    Bounds, ExposureSegment, Sample, evaluate_camera, evaluate_telescope, evaluate_visual,
)
from .path_extinction import PathIdentity
from .v4_exposures import Clearance, Outcome, Session, Window, choose_exposure, score_exposure


@dataclass(frozen=True)
class Planet:
    feature: str
    transit_kind: str | None = None
    timing: TransitTiming | None = None
    timing_error_seconds: float | None = None


@dataclass(frozen=True)
class Solar:
    track: SolarTrack | None
    phase: str
    protection_supported: bool | None = None


@dataclass(frozen=True)
class Lunar:
    phases: LunarPhases | None
    moon: MoonTrack | None
    phase: str


@dataclass(frozen=True)
class Aurora:
    forecasts: tuple[Forecast, ...]
    height_km: int


@dataclass(frozen=True)
class Object:
    record: Field | Radiant | Comet
    component: str


@dataclass(frozen=True)
class Occultation:
    other_site: EventSpec
    prediction: ShadowPrediction | None
    displacement: ShadowDisplacement
    max_timing_error_seconds: float


@dataclass(frozen=True)
class Satellite:
    track: PropagatedPass | None
    max_timing_error_seconds: float


@dataclass(frozen=True)
class Visual:
    min_contrast: float


@dataclass(frozen=True)
class Telescope:
    min_contrast: float
    max_blur_arcsec: float


@dataclass(frozen=True)
class Camera:
    band: str
    max_support_seconds: float
    detector_response: float
    min_signal_electrons: float
    max_charge_electrons: float
    min_snr: float
    read_noise_electrons: float


@dataclass(frozen=True)
class Episode:
    """Preselected capture, with caller-qualified directional inputs for its feature."""

    window: Window
    scenario_id: str
    site_id: str
    target: str
    component: str
    segments: tuple[ExposureSegment, ...]


@dataclass(frozen=True)
class Detection:
    outcome: Outcome
    reason: str
    episode: Episode
    geometry: object
    mode: str
    method_traces: tuple
    snr: Bounds | None = None


def _interval(row, uncertainty=0):
    margin = timedelta(seconds=uncertainty)
    return utc(row['start_utc']) + margin, utc(row['end_utc']) - margin


def _supported(window, certain, possible, evidence):
    """Certain and possible intervals bound event availability."""
    if any(a <= window.start < window.end <= b for a, b in certain):
        return Outcome.PASS, 'event-supported', evidence
    if possible is not None and not any(a <= window.start < window.end <= b for a, b in possible):
        return Outcome.FAIL, 'episode-outside-event-support', evidence
    return Outcome.UNKNOWN, 'episode-event-support-uncertain', evidence


def _geometry(spec, goal, window, now):
    if isinstance(goal, Planet):
        if goal.transit_kind is not None:
            timing = eligible_transit(spec, goal.transit_kind, goal.timing, now)
            if timing is None or timing.feature != goal.feature:
                return Outcome.UNKNOWN, 'transit-contacts-unavailable', None
            if goal.timing_error_seconds is None:
                return Outcome.UNKNOWN, 'numeric-transit-timing-uncertainty-unavailable', timing
            row = {'start_utc': timing.ingress_utc, 'end_utc': timing.egress_utc}
            return _supported(window, [_interval(row, goal.timing_error_seconds)],
                              [_interval(row, -goal.timing_error_seconds)], timing)
        geometry = sky_track(spec, stamp(window.start), 'replay', now)
        ready = geometry['replay_eligible'] and geometry['status'] == 'ready'
        return (Outcome.PASS if ready else Outcome.UNKNOWN,
                'event-supported' if ready else geometry['reason'], geometry)

    if isinstance(goal, Solar):
        geometry = eclipse_sky(spec, now, solar=goal.track)
        if geometry['support'] is None:
            return Outcome.UNKNOWN, geometry['reason'], geometry
        rows = geometry['support']['partial'] if goal.phase == 'partial' else [
            geometry['support']['central']
        ]
        rows = [row for row in rows if row is not None]
        if goal.phase in ('total', 'annular') and geometry['central_type'] != goal.phase:
            rows = []
        error = geometry['contact_uncertainty_seconds']
        return _supported(window, [_interval(row, error) for row in rows],
                          [_interval(row, -error) for row in rows], geometry)

    if isinstance(goal, Lunar):
        geometry = eclipse_sky(spec, now, lunar=goal.phases, moon=goal.moon)
        phase = geometry['phases'].get(goal.phase)
        if not phase:
            return Outcome.UNKNOWN, geometry['reason'] or 'lunar-phase-unavailable', geometry
        error = geometry['contact_uncertainty_seconds']
        possible = [] if phase['mathematical_horizon'] == 'below-horizon' else [
            _interval(phase['phase'], -error)
        ]
        return _supported(window, [_interval(row) for row in phase['above_horizon_intervals']],
                          possible, geometry)

    if isinstance(goal, Aurora):
        geometry = readiness(spec.site, spec.cutoff_utc, stamp(window.start), list(goal.forecasts), now=now)
        forecast = geometry['forecast']
        if not geometry['forecast_at_setup'] or not forecast or forecast['valid_end_utc'] is None:
            return Outcome.UNKNOWN, geometry['status'], geometry
        if goal.height_km not in [ray['height_km'] for ray in geometry['sectors']
                                 if ray['azimuth_deg'] is not None]:
            return Outcome.UNKNOWN, 'emission-direction-unavailable', geometry
        end = min(utc(forecast['valid_end_utc']), utc(forecast['edition']['expires_utc'])
                  if forecast['edition']['expires_utc'] else window.end)
        if window.end > end:
            return Outcome.UNKNOWN, 'aurora-expires-during-episode', geometry
        return Outcome.PASS, 'event-supported', geometry

    if isinstance(goal, Object):
        record = goal.record
        points = tuple(object_position(spec, stamp(t), (record,), 'replay', now)
                       for t in (window.start, window.end))
        for point in points:
            if point['status'] != 'ready' or not point['replay_eligible']:
                return Outcome.UNKNOWN, point['reason'], points
        support = {Field: 'fixed-field', Radiant: 'activity-window', Comet: 'orbit-window'}
        if record.provenance.support != support[type(record)]:
            return Outcome.UNKNOWN, 'incompatible-object-support', points
        return Outcome.PASS, 'event-supported', points

    if isinstance(goal, Occultation):
        geometry = occultation((spec, goal.other_site), goal.prediction, goal.displacement, now,
                               max_timing_error_seconds=goal.max_timing_error_seconds)
        local = geometry['sites'].get(spec.site.id)
        if local is None or local['status'] == 'unresolved':
            reason = local['reason'] if local else geometry['reason']
            return Outcome.UNKNOWN, reason, geometry
        if local['status'] == 'outside-modeled-shadow':
            return Outcome.FAIL, local['status'], geometry
        error = geometry['timing_uncertainty_seconds']
        ingress_early, egress_late = _interval(local['interval'], -error)
        if window.start <= ingress_early and egress_late < window.end:
            return Outcome.PASS, 'event-supported', geometry
        ingress_late, egress_early = _interval(local['interval'], error)
        if window.start > ingress_late or egress_early >= window.end:
            return Outcome.FAIL, 'episode-misses-occultation-contacts', geometry
        return Outcome.UNKNOWN, 'episode-may-miss-occultation-contacts', geometry

    if isinstance(goal, Satellite):
        geometry = illuminated_pass(spec, goal.track, now,
                                    max_timing_error_seconds=goal.max_timing_error_seconds)
        if geometry['status'] != 'resolved':
            return Outcome.UNKNOWN, geometry['reason'], geometry
        error = geometry['timing_uncertainty_seconds']
        rows = geometry['illuminated_intervals']
        return _supported(window, [_interval(row, error) for row in rows],
                          [_interval(row, -error) for row in rows], geometry)

    raise ValueError('Unsupported event contract')


def _validate(spec, goal, episode, equipment, clear, now):
    event_window = Window(utc(spec.start_utc), utc(spec.end_utc))
    window = episode.window
    if (now.utcoffset() is None or utc(spec.cutoff_utc) > now or window.start < utc(spec.cutoff_utc)
            or clear.window != event_window or episode.target != spec.target or not episode.scenario_id
            or episode.site_id != spec.site.id
            or not event_window.start <= window.start < window.end <= event_window.end):
        raise ValueError('Incompatible event, episode, clearance or UTC cutoff')
    if spec.target.strip().casefold() == 'sun' and not isinstance(goal, Solar):
        raise ValueError('Solar observations require the solar protection gate')
    if isinstance(goal, Planet):
        if (spec.target != 'jupiter' or goal.transit_kind not in (None, 'feature', 'shadow')
                or not goal.feature):
            raise ValueError('Invalid planetary goal')
        error = goal.timing_error_seconds
        if error is not None and (isinstance(error, bool) or not isfinite(error) or error < 0):
            raise ValueError('Invalid transit timing uncertainty')
        component = goal.feature
    elif isinstance(goal, Solar):
        if (spec.target != 'sun' or goal.phase not in ('partial', 'central', 'total', 'annular')
                or (goal.protection_supported is not None and type(goal.protection_supported) is not bool)):
            raise ValueError('Invalid solar goal')
        component = goal.phase
    elif isinstance(goal, Lunar):
        if spec.target != 'moon' or goal.phase not in ('penumbral', 'partial', 'total'):
            raise ValueError('Invalid lunar goal')
        component = goal.phase
    elif isinstance(goal, Aurora):
        if spec.target != 'aurora' or goal.height_km not in HEIGHTS_KM:
            raise ValueError('Choose a declared aurora emission height')
        component = f'{goal.height_km} km'
    elif isinstance(goal, Object):
        supported = {Field: ('field',), Radiant: ('track',), Comet: ('coma', 'tail')}
        if goal.component not in supported.get(type(goal.record), ()):
            raise ValueError('Unsupported object component')
        component = goal.component
    elif isinstance(goal, Occultation):
        if goal.displacement.realization_id != episode.scenario_id:
            raise ValueError('Occultation and optical path must share the realization')
        component = 'contacts'
    elif isinstance(goal, Satellite):
        component = 'trail'
    else:
        raise ValueError('Unsupported event contract')
    if episode.component != component:
        raise ValueError('Optical inputs must describe the requested feature')

    if isinstance(equipment, Camera):
        required = (equipment.max_support_seconds, equipment.detector_response,
                    equipment.min_signal_electrons, equipment.max_charge_electrons, equipment.min_snr)
        if (not equipment.band or not isfinite(equipment.read_noise_electrons)
                or equipment.read_noise_electrons < 0):
            raise ValueError('Invalid detector band or read noise')
    elif isinstance(equipment, Telescope):
        required = (equipment.min_contrast, equipment.max_blur_arcsec)
    elif isinstance(equipment, Visual):
        required = (equipment.min_contrast,)
    else:
        raise ValueError('Unsupported observing mode')
    if any(isinstance(n, bool) or not isfinite(n) or n <= 0 for n in required):
        raise ValueError('Mode thresholds must be finite positive values')

    cursor = window.start
    band = equipment.band if isinstance(equipment, Camera) else None
    for segment in episode.segments:
        if (not isinstance(segment, ExposureSegment) or segment.start_utc.utcoffset() != timedelta(0)
                or segment.end_utc.utcoffset() != timedelta(0)
                or not cursor <= segment.start_utc < segment.end_utc <= window.end):
            raise ValueError('Optical segments must be UTC, disjoint and inside the episode')
        cursor = segment.end_utc
        sample = segment.sample
        if sample is None:
            continue
        if not isinstance(sample, Sample):
            raise ValueError('Expected directional optical samples')
        identity = PathIdentity(spec.site.id, segment.start_utc, episode.scenario_id)
        lower, upper = sample.path.transmission_bounds
        transmission = sample.path.transmission
        if (identity != sample.path.identity or not 0 <= lower <= upper <= 1
                or (transmission is not None and not lower == transmission == upper)):
            raise ValueError('Invalid directional transmission or path identity')
        if not sample.band or (band is not None and band != sample.band):
            raise ValueError('Optical response must use the declared observing band')
        band = sample.band


def _optics(spec, episode, equipment):
    if isinstance(equipment, Camera):
        identity = PathIdentity(spec.site.id, episode.window.start, episode.scenario_id)
        trace = evaluate_camera(
            identity, episode.window.end, episode.segments, band=equipment.band,
            max_support_seconds=equipment.max_support_seconds, detector_response=equipment.detector_response,
            min_signal_electrons=equipment.min_signal_electrons,
            max_charge_electrons=equipment.max_charge_electrons,
        )
        checks = {check.criterion: check.bounds for check in trace.checks}
        signal, charge = checks['signal'], checks['charge']
        snr = None
        status, reason = Outcome(trace.status), trace.limiting_reason
        if signal is not None and charge is not None:
            variance = equipment.read_noise_electrons**2
            # Charge includes the signal; independent interval endpoints only
            # form an enclosure and can make the resulting bounds loose.
            low_noise = sqrt(max(charge.lower, signal.lower) + variance)
            high_noise = sqrt(charge.upper + variance)
            snr = Bounds(signal.lower / high_noise if high_noise else 0,
                         min(signal.upper / low_noise, sqrt(signal.upper)) if low_noise
                         else sqrt(signal.upper))
        if status == Outcome.PASS:
            if snr is None or snr.lower < equipment.min_snr <= snr.upper:
                status, reason = Outcome.UNKNOWN, 'camera-snr-uncertain'
            elif snr.upper < equipment.min_snr:
                status, reason = Outcome.FAIL, 'camera-snr-below-limit'
        return status, reason, (trace,), snr

    traces = []
    cursor = episode.window.start
    missing = False
    for segment in episode.segments:
        missing |= cursor < segment.start_utc or segment.sample is None
        cursor = segment.end_utc
        if segment.sample is None:
            continue
        if isinstance(equipment, Telescope):
            trace = evaluate_telescope(segment.sample, min_contrast=equipment.min_contrast,
                                       max_blur_arcsec=equipment.max_blur_arcsec)
        else:
            trace = evaluate_visual(segment.sample, min_contrast=equipment.min_contrast)
        traces.append(trace)
    for status in (Outcome.FAIL, Outcome.UNKNOWN):
        for trace in traces:
            if trace.status == status:
                return status, trace.limiting_reason, tuple(traces), None
    if missing or cursor < episode.window.end:
        return Outcome.UNKNOWN, 'missing-optical-interval', tuple(traces), None
    return Outcome.PASS, 'criteria-met', tuple(traces), None


def detect(
    spec: EventSpec,
    goal: Planet | Solar | Lunar | Aurora | Object | Occultation | Satellite,
    episode: Episode,
    equipment: Visual | Telescope | Camera,
    clear: Clearance,
    *,
    now: datetime,
) -> Detection:
    """Score one preselected episode on one coherent path."""
    _validate(spec, goal, episode, equipment, clear, now)
    geometry_status, reason, evidence = _geometry(spec, goal, episode.window, now)
    mode = type(equipment).__name__.lower()
    if isinstance(goal, Solar) and goal.protection_supported is not True:
        return Detection(Outcome.UNKNOWN, 'solar-protection-unsupported', episode, evidence, mode, ())
    event = clear.window
    ready = max(event.start, utc(spec.setup_utc or spec.start_utc))
    clearance_status = Outcome.FAIL
    if ready < event.end:
        clearance_status = score_exposure(
            clear, Session(Window(ready, event.end)), episode.window.seconds,
            choose_exposure(event, episode.window.start),
        )
    status, optical_reason, traces, snr = _optics(spec, episode, equipment)
    results = ((geometry_status, reason), (clearance_status, 'episode-clearance-' + clearance_status.value),
               (status, optical_reason))
    for priority in (Outcome.FAIL, Outcome.UNKNOWN):
        for result, reason in results:
            if result == priority:
                return Detection(result, reason, episode, evidence, mode, traces, snr)
    return Detection(Outcome.PASS, 'criteria-met', episode, evidence, mode, traces, snr)


def count_detections(results: tuple[Detection, ...], required: int, *, complete: bool) -> Outcome:
    """Count predeclared distinct tracks or scheduled stack frames on one path."""
    if type(required) is not int or required <= 0 or type(complete) is not bool:
        raise ValueError('Supply a positive count and an explicit completeness flag')
    episodes = tuple(row.episode for row in results)
    identities = {(row.episode.site_id, row.episode.scenario_id, row.episode.target,
                   row.episode.component, row.mode) for row in results}
    ordered = sorted(episodes, key=lambda row: row.window.start)
    if len(identities) > 1 or any(a.window.end > b.window.start for a, b in zip(ordered, ordered[1:])):
        raise ValueError('Count disjoint episodes from one event component and realization')
    guaranteed = sum(row.outcome == Outcome.PASS for row in results)
    possible = sum(row.outcome != Outcome.FAIL for row in results)
    if guaranteed >= required:
        return Outcome.PASS
    if complete and possible < required:
        return Outcome.FAIL
    return Outcome.UNKNOWN
