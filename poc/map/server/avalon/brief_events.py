"""Resolve brief geometry from qualified, replay-available event support."""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from math import isfinite, sqrt

from .event_geometry import FRAME, EventSpec, ObserverSite, Provenance, available, stamp, utc


@dataclass(frozen=True)
class ShadowSite:
    site: ObserverSite
    along_track_km: float
    cross_track_km: float


@dataclass(frozen=True)
class ShadowPrediction:
    event_id: str
    center_utc: str
    radius_km: float
    speed_km_per_second: float
    sites: tuple[ShadowSite, ...]
    timing_uncertainty_seconds: float
    provenance: Provenance


@dataclass(frozen=True)
class ShadowDisplacement:
    realization_id: str
    along_track_km: float
    cross_track_km: float


@dataclass(frozen=True)
class PassSample:
    valid_utc: str
    altitude_deg: float
    sunlight_clearance_deg: float


@dataclass(frozen=True)
class PropagatedPass:
    target: str
    site: ObserverSite
    element_epoch_utc: str
    max_element_age_seconds: float
    timing_uncertainty_seconds: float
    samples: tuple[PassSample, ...]
    provenance: Provenance


def _support_gap(spec, provenance, support, now):
    if provenance.support != support:
        return 'unsupported-event-timing'
    gap = available(spec, provenance, now)
    if gap:
        return gap
    if not (utc(provenance.valid_start_utc) <= utc(spec.start_utc)
            < utc(spec.end_utc) <= utc(provenance.valid_end_utc)):
        return 'event-window-outside-source-validity'
    return None


def _interval(start, end):
    return {
        'start_utc': stamp(start), 'end_utc': stamp(end),
        'duration_seconds': (end - start).total_seconds(),
    }


def occultation(specs: tuple[EventSpec, EventSpec], prediction: ShadowPrediction | None,
                displacement: ShadowDisplacement, now: datetime, *, max_timing_error_seconds: float):
    """Resolve a linear circular shadow for two sites with a single joint draw."""
    if (not isinstance(displacement, ShadowDisplacement) or not displacement.realization_id
            or not all(isfinite(value) for value in (displacement.along_track_km, displacement.cross_track_km))):
        raise ValueError('A realization requires one shared along-track and cross-track displacement')
    first, second = specs
    sites = (first.site, second.site)
    if (first.site.id == second.site.id or not first.target
            or (first.target, utc(first.start_utc), utc(first.end_utc), utc(first.cutoff_utc))
            != (second.target, utc(second.start_utc), utc(second.end_utc), utc(second.cutoff_utc))):
        raise ValueError('Joint timing requires two distinct sites, one event, one window and one cutoff')
    if not isfinite(max_timing_error_seconds) or max_timing_error_seconds <= 0:
        raise ValueError('Maximum timing error must be positive and finite')

    result = dict(event_id=first.target, realization=asdict(displacement), status='unresolved',
                  reason=None, sites={}, provenance=asdict(prediction.provenance) if prediction else None,
                  timing_uncertainty_seconds=prediction.timing_uncertainty_seconds if prediction else None)
    if prediction is None:
        return dict(result, reason='local-shadow-prediction-unavailable')
    offsets = {row.site: row for row in prediction.sites}
    if prediction.event_id != first.target or len(offsets) != len(prediction.sites) or not all(site in offsets for site in sites):
        return dict(result, reason='shadow-event-or-observer-mismatch')
    gap = _support_gap(first, prediction.provenance, 'linear-circular-shadow', now)
    if gap:
        return dict(result, reason=gap)
    uncertainty = prediction.timing_uncertainty_seconds
    if not 0 < uncertainty <= max_timing_error_seconds:
        return dict(result, reason='insufficient-timing-precision')
    radius, speed = prediction.radius_km, prediction.speed_km_per_second
    if not all(isfinite(value) and value > 0 for value in (radius, speed)):
        return dict(result, reason='invalid-shadow-geometry')

    center = utc(prediction.center_utc)
    resolved_sites = {}
    for spec in specs:
        offset = offsets[spec.site]
        cross = abs(offset.cross_track_km - displacement.cross_track_km)
        along = offset.along_track_km - displacement.along_track_km
        if not isfinite(along) or not isfinite(cross):
            return dict(result, reason='invalid-shadow-geometry')
        site_result = dict(status='unresolved', reason=None, contacts=None, interval=None, usable=False)
        if cross > radius:
            site_result = dict(site_result, status='outside-modeled-shadow')
        elif cross == radius:
            site_result = dict(site_result, reason='grazing-contact-unresolved')
        else:
            half_chord = radius * sqrt(1 - (cross / radius)**2)
            ingress_offset = (along - half_chord) / speed
            egress_offset = (along + half_chord) / speed
            window_start = (utc(spec.start_utc) - center).total_seconds()
            window_end = (utc(spec.end_utc) - center).total_seconds()
            if not window_start <= ingress_offset <= egress_offset <= window_end:
                site_result = dict(site_result, reason='contacts-outside-event-window')
            elif egress_offset - ingress_offset <= max(1e-6, 2 * uncertainty):
                site_result = dict(site_result, reason='insufficient-timing-precision')
            else:
                ingress = center + timedelta(seconds=ingress_offset)
                egress = center + timedelta(seconds=egress_offset)
                setup = utc(spec.setup_utc or spec.start_utc)
                site_result = dict(site_result, status='resolved',
                                   contacts={'ingress_utc': stamp(ingress), 'egress_utc': stamp(egress)},
                                   interval=_interval(ingress, egress), usable=setup <= ingress)
        resolved_sites[spec.site.id] = site_result
    status = 'unresolved' if any(row['status'] == 'unresolved' for row in resolved_sites.values()) else 'resolved'
    return dict(result, status=status, sites=resolved_sites)


def _positive_intervals(track):
    """Return intervals of strictly positive geometric clearance, bounded by roots."""
    intervals = []
    for (start, a), (end, b) in zip(track, track[1:]):
        if a <= 0 and b <= 0:
            continue
        if a < 0:
            start += (end - start) * (-a / (b - a))
        elif b < 0:
            end = start + (end - start) * (a / (a - b))
        if intervals and a > 0 and intervals[-1][1] == start:
            intervals[-1] = (intervals[-1][0], end)
        elif start < end:
            intervals.append((start, end))
    return intervals


def illuminated_pass(spec: EventSpec, source: PropagatedPass | None, now: datetime, *,
                     max_timing_error_seconds: float):
    """Resolve an airless, mathematical-horizon pass from a qualified propagated track."""
    if not isfinite(max_timing_error_seconds) or max_timing_error_seconds <= 0:
        raise ValueError('Maximum timing error must be positive and finite')
    record = dict(target=spec.target, site=spec.site.id, status='unresolved', reason=None,
                  stale_data_reasons=[], rise_utc=None, culmination_utc=None, set_utc=None,
                  illuminated_intervals=None, usable_intervals=None, element_epoch_utc=None,
                  max_element_age_seconds=None, provenance=None, timing_uncertainty_seconds=None)
    if source is None:
        return dict(record, reason='local-pass-geometry-unavailable')
    epoch = utc(source.element_epoch_utc)
    record.update(element_epoch_utc=stamp(epoch), provenance=asdict(source.provenance),
                  timing_uncertainty_seconds=source.timing_uncertainty_seconds)
    if (source.target, source.site) != (spec.target, spec.site) or source.provenance.frame != FRAME:
        return dict(record, reason='pass-target-observer-or-frame-mismatch')
    if not isfinite(source.max_element_age_seconds) or source.max_element_age_seconds <= 0:
        return dict(record, reason='element-age-limit-unverified')
    record['max_element_age_seconds'] = source.max_element_age_seconds
    start, end = utc(spec.start_utc), utc(spec.end_utc)
    gaps = []
    if start < epoch:
        gaps.append('event-window-starts-before-element-epoch')
    if (end - epoch).total_seconds() > source.max_element_age_seconds:
        gaps.append('event-window-exceeds-element-age-limit')
    if gaps:
        return dict(record, reason='stale-or-inapplicable-elements', stale_data_reasons=gaps)
    gap = _support_gap(spec, source.provenance, 'piecewise-linear-pass', now)
    if gap:
        return dict(record, reason=gap)
    cadence = source.provenance.cadence_seconds
    uncertainty = source.timing_uncertainty_seconds
    if (cadence is None or not 0 < cadence <= max_timing_error_seconds
            or not 0 < uncertainty <= max_timing_error_seconds):
        return dict(record, reason='insufficient-timing-precision')

    samples = tuple((utc(row.valid_utc), row) for row in source.samples)
    if len(samples) < 3 or samples[0][0] != start or samples[-1][0] != end:
        return dict(record, reason='event-window-not-bracketed')
    if any(not 0 < (b[0] - a[0]).total_seconds() <= cadence for a, b in zip(samples, samples[1:])):
        return dict(record, reason='insufficient-timing-precision')
    if any(not (-90 <= row.altitude_deg <= 90 and -180 <= row.sunlight_clearance_deg <= 180)
           for _, row in samples):
        return dict(record, reason='invalid-pass-geometry')

    altitude = tuple((instant, row.altitude_deg) for instant, row in samples)
    passes = _positive_intervals(altitude)
    if altitude[0][1] >= 0 or altitude[-1][1] >= 0 or len(passes) != 1:
        return dict(record, reason='single-complete-pass-unverified')
    rise, setting = passes[0]
    peak = max(value for _, value in altitude)
    peaks = [instant for instant, value in altitude if value == peak]
    if len(peaks) != 1:
        return dict(record, reason='culmination-unresolved')
    sunlit = _positive_intervals(tuple((instant, row.sunlight_clearance_deg) for instant, row in samples))
    illumination = [(max(rise, a), min(setting, b)) for a, b in sunlit if a < setting and b > rise]
    if any((b - a).total_seconds() <= 2 * uncertainty for a, b in [passes[0], *illumination]):
        return dict(record, reason='insufficient-timing-precision')
    setup = utc(spec.setup_utc or spec.start_utc)
    return dict(record, status='resolved', rise_utc=stamp(rise), culmination_utc=stamp(peaks[0]),
                set_utc=stamp(setting), illuminated_intervals=[_interval(a, b) for a, b in illumination],
                usable_intervals=[_interval(max(a, setup), b) for a, b in illumination if b > setup])
