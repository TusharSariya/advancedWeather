"""Evaluate declared observing criteria using qualified directional evidence."""

from dataclasses import dataclass
from datetime import datetime, timedelta
import math
from typing import Literal

from .path_extinction import PathExtinction, PathIdentity


Status = Literal['pass', 'fail', 'unknown']
RADIANCE_UNIT = 'W m^-2 sr^-1'


@dataclass(frozen=True)
class Bounds:
    """Inclusive bounds in the unit declared by the containing field."""

    lower: float
    upper: float

    def __post_init__(self):
        if not (math.isfinite(self.lower) and math.isfinite(self.upper)
                and self.lower <= self.upper):
            raise ValueError('Bounds must be finite and ordered')

    def __mul__(self, other):
        products = (self.lower * other.lower, self.lower * other.upper,
                    self.upper * other.lower, self.upper * other.upper)
        return Bounds(min(products), max(products))


@dataclass(frozen=True)
class Background:
    contribution_id: str
    kind: Literal['sky', 'smoke', 'glare']
    band: str
    unit: str
    radiance: Bounds | None


@dataclass(frozen=True)
class Seeing:
    band: str
    unit: str
    blur: Bounds | None
    qualified: bool


@dataclass(frozen=True)
class Sample:
    path: PathExtinction
    terrain_clear: bool | None
    band: str
    backgrounds: tuple[Background, ...] | None
    target_excess_radiance: Bounds | None = None
    unattenuated_target_electrons_per_second: Bounds | None = None
    seeing: Seeing | None = None
    wind_m_per_s: Bounds | None = None
    dew_margin_c: Bounds | None = None

    @property
    def glare(self):
        if self.backgrounds is None:
            return None
        return tuple(component for component in self.backgrounds if component.kind == 'glare')


@dataclass(frozen=True)
class ExposureSegment:
    """Caller-qualified coverage of the half-open interval; None marks missing support."""

    start_utc: datetime
    end_utc: datetime
    sample: Sample | None


@dataclass(frozen=True)
class Check:
    criterion: str
    status: Status
    reason: str
    bounds: Bounds | None = None
    unit: str | None = None
    limit: float | None = None


@dataclass(frozen=True)
class MethodTrace:
    method: str
    identity: PathIdentity
    status: Status
    limiting_reason: str
    checks: tuple[Check, ...]
    sample: Sample | None = None
    exposure: tuple[ExposureSegment, ...] = ()
    exposure_window: tuple[datetime, datetime] | None = None


def _sum_bounds(values):
    values = tuple(values)
    return Bounds(math.fsum(value.lower for value in values),
                  math.fsum(value.upper for value in values))


def combine_background(sample: Sample) -> tuple[Bounds | None, str]:
    """Add distinct, observer-level, band-integrated radiance contributions."""
    if sample.backgrounds is None:
        return None, 'missing_background'
    unique = {}
    for component in sample.backgrounds:
        if component.band != sample.band or component.unit != RADIANCE_UNIT:
            return None, 'incompatible_background'
        if component.radiance is None or component.radiance.lower < 0:
            return None, 'unqualified_background'
        if unique.setdefault(component.contribution_id, component) != component:
            return None, 'conflicting_background_contribution'
    return _sum_bounds(component.radiance for component in unique.values()), 'background_combined'


def _sightline(sample):
    transmission = Bounds(*sample.path.transmission_bounds)
    if sample.terrain_clear is False:
        return Check('sightline', 'fail', 'terrain_blocked', transmission, '1')
    if sample.path.transmission == 0:
        return Check('sightline', 'fail', 'opaque_cloud_path', transmission, '1')
    if sample.terrain_clear is None:
        return Check('sightline', 'unknown', 'terrain_unknown', transmission, '1')
    if sample.path.transmission is None:
        return Check('sightline', 'unknown', 'cloud_transmission_unknown', transmission, '1')
    return Check('sightline', 'pass', 'sightline_supported', transmission, '1')


def _limit(criterion, bounds, unit, limit, *, maximum=False):
    if not math.isfinite(limit) or limit <= 0:
        raise ValueError('Method limits must be finite and positive')
    if bounds is None:
        return Check(criterion, 'unknown', f'{criterion}_unknown', unit=unit, limit=limit)
    passes = bounds.upper <= limit if maximum else bounds.lower >= limit
    fails = bounds.lower > limit if maximum else bounds.upper < limit
    if passes:
        return Check(criterion, 'pass', f'{criterion}_met', bounds, unit, limit)
    if fails:
        return Check(criterion, 'fail', f'{criterion}_outside_limit', bounds, unit, limit)
    return Check(criterion, 'unknown', f'{criterion}_straddles_limit', bounds, unit, limit)


def _contrast_checks(sample, minimum):
    background, reason = combine_background(sample)
    background_check = Check('background', 'pass' if background is not None else 'unknown',
                             reason, background, RADIANCE_UNIT)
    sightline = _sightline(sample)
    contrast = None
    target = sample.target_excess_radiance
    if (sightline.status == 'pass' and target is not None and target.lower >= 0
            and background is not None and background.lower > 0):
        attenuated = target * sightline.bounds
        contrast = Bounds(attenuated.lower / background.upper, attenuated.upper / background.lower)
    return (sightline, background_check, _limit('contrast', contrast, '1', minimum))


def _trace(method, identity, checks, **evidence):
    for status in ('fail', 'unknown'):
        for check in checks:
            if check.status == status:
                return MethodTrace(method, identity, status, check.reason, tuple(checks), **evidence)
    return MethodTrace(method, identity, 'pass', 'criteria_met', tuple(checks), **evidence)


def evaluate_visual(sample: Sample, *, min_contrast: float) -> MethodTrace:
    """Check Weber contrast at the sample's UTC instant and declared eye band."""
    checks = _contrast_checks(sample, min_contrast)
    return _trace('visual', sample.path.identity, checks, sample=sample)


def evaluate_telescope(sample: Sample, *, min_contrast: float, max_blur_arcsec: float) -> MethodTrace:
    """Check target contrast and independently qualified angular blur in the same band."""
    seeing = sample.seeing
    blur = None
    if (seeing is not None and seeing.qualified and seeing.band == sample.band
            and seeing.unit == 'arcsec' and seeing.blur is not None and seeing.blur.lower >= 0):
        blur = seeing.blur
    checks = (*_contrast_checks(sample, min_contrast),
              _limit('blur', blur, 'arcsec', max_blur_arcsec, maximum=True))
    return _trace('telescope', sample.path.identity, checks, sample=sample)


def evaluate_camera(
    start: PathIdentity,
    end_utc: datetime,
    segments: tuple[ExposureSegment, ...],
    *,
    band: str,
    max_support_seconds: float,
    detector_response: float,
    min_signal_electrons: float,
    max_charge_electrons: float,
) -> MethodTrace:
    """Check continuity and electron counts for a single uninterrupted exposure.

    Detector response is electrons/s per unit of observer-level radiance in the
    exposure band. The charge limit refers to the same declared measurement area
    as the input target count rate and calibrated background response.
    """
    if (end_utc.utcoffset() != timedelta(0) or end_utc <= start.valid_time_utc
            or not math.isfinite(max_support_seconds) or max_support_seconds <= 0
            or not math.isfinite(detector_response) or detector_response <= 0):
        raise ValueError('Require a nonempty UTC exposure and positive cadence and detector response')

    checks = []
    signal = []
    charge = []
    cursor = start.valid_time_utc
    for segment in segments:
        if (segment.start_utc.utcoffset() != timedelta(0)
                or segment.end_utc.utcoffset() != timedelta(0)
                or not cursor <= segment.start_utc < segment.end_utc <= end_utc):
            raise ValueError('Exposure segments must be ordered, nonoverlapping and inside the UTC window')
        if cursor < segment.start_utc:
            checks.append(Check('continuity', 'unknown', 'missing_exposure_coverage'))
        cursor = segment.end_utc
        duration = (segment.end_utc - segment.start_utc).total_seconds()
        sample = segment.sample
        if sample is None:
            checks.append(Check('continuity', 'unknown', 'missing_exposure_coverage'))
            continue
        if sample.path.identity != PathIdentity(start.site_id, segment.start_utc, start.scenario_id):
            raise ValueError('Exposure sample must match site, scenario and segment start')
        if duration > max_support_seconds:
            checks.append(Check('continuity', 'unknown', 'cadence_exceeded',
                                Bounds(duration, duration), 's', max_support_seconds))
            continue
        if sample.band != band:
            checks.append(Check('continuity', 'unknown', 'incompatible_detector_band'))
            continue
        sightline = _sightline(sample)
        checks.append(sightline)
        target = sample.unattenuated_target_electrons_per_second
        if sightline.status != 'pass' or target is None or target.lower < 0:
            continue
        target_count = target * sightline.bounds * Bounds(duration, duration)
        signal.append(target_count)
        background, reason = combine_background(sample)
        checks.append(Check('background', 'pass' if background is not None else 'unknown',
                            reason, background, RADIANCE_UNIT))
        if background is not None:
            response = duration * detector_response
            charge.append(_sum_bounds((target_count, background * Bounds(response, response))))

    if cursor < end_utc:
        checks.append(Check('continuity', 'unknown', 'missing_exposure_coverage'))
    covered = bool(segments) and all(check.status != 'unknown' for check in checks
                               if check.criterion in ('continuity', 'sightline'))
    checks.extend((
        _limit('signal', _sum_bounds(signal) if covered and len(signal) == len(segments) else None,
               'electrons', min_signal_electrons),
        _limit('charge', _sum_bounds(charge) if covered and len(charge) == len(segments) else None,
               'electrons', max_charge_electrons, maximum=True),
    ))
    return _trace('camera', start, checks, exposure=segments, exposure_window=(start.valid_time_utc, end_utc))
