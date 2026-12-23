"""Bounded field, radiant and comet inputs for the Avalon sky adapter."""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from math import atan2, cos, degrees, hypot, isfinite, radians, sin, sqrt

from m3.trajectory import orbit

from .event_geometry import EventSpec, Provenance, available, stamp, utc


EQUATORIAL = 'mean equatorial J2000 degrees'
ECLIPTIC = 'heliocentric mean ecliptic J2000 AU'
HORIZONTAL = 'approximate geometric airless altitude; true azimuth clockwise from north'
J2000 = utc('2000-01-01T12:00:00Z')


@dataclass(frozen=True)
class Identity:
    id: str
    name: str
    aliases: tuple[str, ...] = ()

    def matches(self, text: str) -> bool:
        return text.strip().casefold() in {
            value.casefold() for value in (self.id, self.name, *self.aliases)
        }


@dataclass(frozen=True)
class Field:
    identity: Identity
    provenance: Provenance
    epoch_utc: str
    ra_deg: float
    dec_deg: float
    major_diameter_deg: float
    minor_diameter_deg: float
    position_angle_deg: float
    magnitude_band: str | None = None
    integrated_magnitude: float | None = None


@dataclass(frozen=True)
class Radiant:
    identity: Identity
    provenance: Provenance
    epoch_utc: str
    ra_deg: float
    dec_deg: float
    ra_drift_deg_per_day: float
    dec_drift_deg_per_day: float
    peak_start_utc: str
    peak_end_utc: str
    ideal_zenithal_hourly_rate: float | None = None


@dataclass(frozen=True)
class Comet:
    identity: Identity
    provenance: Provenance
    epoch_utc: str | None
    semimajor_axis_au: float
    eccentricity: float
    inclination_deg: float
    ascending_node_deg: float
    argument_of_perihelion_deg: float
    mean_anomaly_deg: float
    earth_longitude_at_epoch_deg: float
    absolute_magnitude_parameter: float | None = None


def _days(instant: datetime, epoch: datetime) -> float:
    return (instant - epoch).total_seconds() / 86400


def _vector(ra: float, dec: float) -> tuple[float, float, float]:
    ra, dec = radians(ra), radians(dec)
    return cos(dec) * cos(ra), cos(dec) * sin(ra), sin(dec)


def _comet_vector(record: Comet, days: float) -> tuple[float, float, float]:
    """Two-body elliptic propagation with a circular Earth control orbit."""
    earth_motion = 360 / 365.256
    comet_motion = earth_motion / record.semimajor_axis_au ** 1.5
    x, y, z = orbit(
        record.ascending_node_deg, record.inclination_deg,
        record.argument_of_perihelion_deg, record.semimajor_axis_au,
        record.eccentricity, record.mean_anomaly_deg + comet_motion * days,
    )
    earth = radians(record.earth_longitude_at_epoch_deg + earth_motion * days)
    x, y = x - cos(earth), y - sin(earth)
    tilt = radians(23.4392911)
    return x, y * cos(tilt) - z * sin(tilt), y * sin(tilt) + z * cos(tilt)


def _horizontal(site, instant, vector, *, finite_distance):
    # Mean sidereal angle using UTC as UT1. J2000 axes are treated as mean of date.
    theta = radians((280.46061837 + 360.98564736629 * _days(instant, J2000)
                     + site.longitude_deg) % 360)
    lat = radians(site.latitude_deg)
    x, y, z = vector
    meridian = x * cos(theta) + y * sin(theta)
    east = -x * sin(theta) + y * cos(theta)
    if finite_distance:
        au_m = 149_597_870_700
        eccentricity_squared = 6.69437999014e-3
        radius = 6_378_137 / sqrt(1 - eccentricity_squared * sin(lat) ** 2)
        meridian -= (radius + site.height_m) * cos(lat) / au_m
        z -= (radius * (1 - eccentricity_squared) + site.height_m) * sin(lat) / au_m
    north = z * cos(lat) - meridian * sin(lat)
    up = z * sin(lat) + meridian * cos(lat)
    return {
        'azimuth_deg': degrees(atan2(east, north)) % 360,
        'altitude_deg': degrees(atan2(up, hypot(east, north))),
    }


def _coordinates(record, instant, epoch, start, end):
    """Return an equatorial vector, model label and class-specific context."""
    elapsed = _days(instant, epoch)
    if isinstance(record, Comet):
        angles = (record.inclination_deg, record.ascending_node_deg,
                  record.argument_of_perihelion_deg, record.mean_anomaly_deg,
                  record.earth_longitude_at_epoch_deg)
        if (record.provenance.frame != ECLIPTIC or record.provenance.evidence != 'simulation'
                or not 0.1 <= record.semimajor_axis_au <= 100
                or not 0 <= record.eccentricity <= 0.8 or not all(map(isfinite, angles))):
            raise ValueError('Comet orbit is outside the synthetic solver domain.')
        return _comet_vector(record, elapsed), 'two-body ellipse; circular Earth', {
            'absolute_magnitude_parameter': record.absolute_magnitude_parameter,
        }
    if record.provenance.frame != EQUATORIAL:
        raise ValueError('Unsupported equatorial frame.')
    ra, dec = record.ra_deg, record.dec_deg
    if isinstance(record, Radiant):
        peak_start, peak_end = utc(record.peak_start_utc), utc(record.peak_end_utc)
        if not start <= peak_start <= peak_end <= end:
            raise ValueError('Peak uncertainty lies outside activity support.')
        ra += record.ra_drift_deg_per_day * elapsed
        dec += record.dec_drift_deg_per_day * elapsed
        model = 'linear RA and declination drift per UTC day'
        context = {
            'peak_utc_interval': [stamp(peak_start), stamp(peak_end)],
            'ideal_zenithal_hourly_rate': record.ideal_zenithal_hourly_rate,
        }
    else:
        if (not 0 < record.minor_diameter_deg <= record.major_diameter_deg <= 180
                or not 0 <= record.position_angle_deg < 180):
            raise ValueError('Field extent or position angle is unavailable or invalid.')
        model = 'fixed field within declared support'
        context = {
            'major_diameter_deg': record.major_diameter_deg,
            'minor_diameter_deg': record.minor_diameter_deg,
            'position_angle_east_of_north_deg': record.position_angle_deg,
            'integrated_magnitude': record.integrated_magnitude,
            'magnitude_band': record.magnitude_band,
        }
    if not isfinite(ra) or not -90 <= dec <= 90:
        raise ValueError('Invalid equatorial direction.')
    context.update(ra_deg=ra % 360, dec_deg=dec)
    return _vector(ra, dec), model, context


def object_position(spec: EventSpec, selected_utc: str, records: tuple[Field | Radiant | Comet, ...],
                    mode: str, now: datetime | None = None) -> dict:
    """Provide one dated row in the sky adapter shape or an explicit coverage gap."""
    if mode not in ('reference', 'replay'):
        raise ValueError('Unknown sky mode.')
    instant = utc(selected_utc)
    now = datetime.now(timezone.utc) if now is None else now
    response = {
        'spec': asdict(spec), 'selected_utc': stamp(instant), 'mode': mode,
        'status': 'unavailable', 'points': [], 'reason': None, 'identity': None,
        'provenance': None, 'replay_eligible': False, 'replay_gap': None,
        'source_receipt_utc': None, 'transits': {'feature': None, 'shadow': None},
    }
    # Prefer a canonical ID over name and alias matches, and reject duplicate solutions.
    matches = [row for row in records if row.identity.id.casefold() == spec.target.strip().casefold()]
    if not matches:
        matches = [row for row in records if row.identity.matches(spec.target)]
    if len(matches) != 1:
        return dict(response, reason='Disambiguate the target.' if matches else 'No matching target.',
                    candidates=sorted({row.identity.id for row in matches}))

    record = matches[0]
    p = record.provenance
    response.update(identity=asdict(record.identity), provenance=asdict(p),
                    source_receipt_utc=p.complete_receipt_utc)
    try:
        if not record.epoch_utc:
            raise ValueError('Coordinate or orbit epoch is missing.')
        epoch = utc(record.epoch_utc)
        start, end = utc(p.valid_start_utc), utc(p.valid_end_utc)
        if not utc(spec.start_utc) <= instant <= utc(spec.end_utc) or not start <= instant <= end:
            raise ValueError('Selected instant is outside supported coverage.')
        if isinstance(record, Comet) and not start <= epoch <= end:
            raise ValueError('Orbit epoch is outside supported coverage.')
        if p.native_time_scale != 'UTC':
            raise ValueError('Epoch and model time scale must be normalized to UTC.')
        if p.expires_utc and utc(p.expires_utc) <= now:
            raise ValueError('Retained source has expired.')
        gap = available(spec, p, now)
        if spec.setup_utc and instant < utc(spec.setup_utc):
            gap = 'Selected instant is before setup is complete.'
        if mode == 'replay' and gap:
            return dict(response, reason=gap, replay_gap=gap)
        site = spec.site
        if (site.height_datum != 'WGS84 ellipsoid' or not isfinite(site.height_m)
                or not -90 <= site.latitude_deg <= 90 or not -180 <= site.longitude_deg <= 180):
            raise ValueError('Unsupported observer coordinates or height datum.')
        vector, model, context = _coordinates(record, instant, epoch, start, end)
        if hypot(*vector) < 1e-9:
            raise ValueError('Direction is unresolved at the observer.')
        point = dict(valid_utc=stamp(instant), **_horizontal(
            site, instant, vector, finite_distance=isinstance(record, Comet)))
        point.update(frame=HORIZONTAL)
        return dict(response, status='ready', points=[point], model=model,
                    kind=type(record).__name__.lower(), context=context,
                    epoch_utc=stamp(epoch), replay_eligible=gap is None, replay_gap=gap)
    except ValueError as error:
        return dict(response, reason=str(error))
