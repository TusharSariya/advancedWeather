"""Offline aurora readiness and scenario directions for an Avalon sky view."""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from math import atan2, cos, degrees, isfinite, pi, radians, sin
import sqlite3
from zoneinfo import ZoneInfo

from m4.aurora import Reader, evidence
from m4.aurora.guidance import SOURCES, bulletins

from .event_geometry import FRAME, PUBLIC_SITES, ObserverSite, stamp, utc


HEIGHTS_KM = (110, 200, 230)
EARTH_RADIUS_KM = 6371
COMPASS = ('N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW')
LOCAL_ZONE = ZoneInfo('America/St_Johns')
ATTRIBUTION = 'NOAA/NWS Space Weather Prediction Center'
STREAM_FIELDS = {
    'mag': ('bt', 'bz_gsm'),
    'wind': ('proton_speed', 'proton_density', 'proton_temperature'),
}


@dataclass(frozen=True)
class Edition:
    source: str
    revision: str
    evidence: str
    complete_receipt_utc: str | None
    release_utc: str | None = None
    expires_utc: str | None = None
    source_receipt_utc: str | None = None
    attribution: str | None = None


@dataclass(frozen=True)
class Cell:
    latitude_deg: float
    native_longitude_deg: float
    native_intensity: float

    def __post_init__(self):
        if not (-90 <= self.latitude_deg <= 90 and 0 <= self.native_longitude_deg < 360
                and 0 <= self.native_intensity <= 100):
            raise ValueError('Invalid native OVATION cell')


@dataclass(frozen=True)
class Forecast:
    site: ObserverSite
    edition: Edition
    observed_utc: str
    valid_start_utc: str
    valid_end_utc: str | None = None
    mode: str = 'unknown'
    quality: str | None = None
    cell: Cell | None = None


def altitude_deg(surface_distance_km: float, height_km: float) -> float:
    """Airless altitude for an observer on the surface of the reference sphere."""
    if (not 0 <= surface_distance_km <= pi * EARTH_RADIUS_KM
            or not isfinite(height_km) or height_km <= 0):
        raise ValueError('Invalid great-circle distance or emission height')
    angle = surface_distance_km / EARTH_RADIUS_KM
    shell = EARTH_RADIUS_KM + height_km
    return degrees(atan2(height_km - 2 * shell * sin(angle / 2)**2, shell * sin(angle)))


def sectors(site: ObserverSite, cell: Cell) -> list[dict]:
    """Project the cell centre at each height, with compass bins for labelling."""
    lat0, lat = radians(site.latitude_deg), radians(cell.latitude_deg)
    delta_lon = radians((cell.native_longitude_deg - site.longitude_deg + 180) % 360 - 180)
    east = cos(lat) * sin(delta_lon)
    north = cos(lat0) * sin(lat) - sin(lat0) * cos(lat) * cos(delta_lon)
    horizontal = (east**2 + north**2)**0.5
    dot = sin(lat0) * sin(lat) + cos(lat0) * cos(lat) * cos(delta_lon)
    distance = EARTH_RADIUS_KM * atan2(horizontal, dot)
    bearing = degrees(atan2(east, north)) % 360 if horizontal > 1e-12 else None
    index = int((bearing + 22.5) // 45) % 8 if bearing is not None else None
    return [
        dict(height_km=height, label=f'{height} km emission scenario', frame=FRAME,
             azimuth_deg=bearing, altitude_deg=altitude_deg(distance, height),
             compass_sector=COMPASS[index] if index is not None else None,
             compass_bounds_deg=[(index * 45 - 22.5) % 360, (index * 45 + 22.5) % 360]
             if index is not None else None, uncertainty_deg=None)
        for height in HEIGHTS_KM
    ]


def _available(edition: Edition, cutoff: datetime, now: datetime) -> bool:
    if edition.complete_receipt_utc is None:
        return False
    receipt = utc(edition.complete_receipt_utc)
    return (
        receipt <= cutoff
        and (edition.release_utc is None or utc(edition.release_utc) <= receipt)
        and (edition.expires_utc is None or utc(edition.expires_utc) > now)
    )


def readiness(site: ObserverSite, cutoff_utc: str, setup_utc: str,
              forecasts: list[Forecast], *, now: datetime | None = None) -> dict:
    """Select one site's latest available edition and classify time at setup."""
    cutoff, setup = utc(cutoff_utc), utc(setup_utc)
    now = datetime.now(timezone.utc) if now is None else now
    if not cutoff <= min(setup, now):
        raise ValueError('Cutoff must precede setup and be at or before read time')
    eligible = [row for row in forecasts if row.site == site
                and _available(row.edition, cutoff, now)
                and utc(row.observed_utc) <= utc(row.edition.complete_receipt_utc)]
    if len({row.edition.source for row in eligible}) > 1:
        raise ValueError('Compare different forecast products separately')
    view = dict(site=asdict(site), cutoff_utc=stamp(cutoff), setup_utc=stamp(setup),
                setup_local=setup.astimezone(LOCAL_ZONE).isoformat(), status='unavailable',
                forecast_at_setup=False, contemporaneous_at_setup=False,
                minutes_from_setup_to_target=None, forecast=None, sectors=[],
                local_visibility='unknown')
    if not eligible:
        return view
    latest = max(utc(row.edition.complete_receipt_utc) for row in eligible)
    selected = [row for row in eligible if utc(row.edition.complete_receipt_utc) == latest]
    forecast = selected[0]
    if any(row != forecast for row in selected):
        return dict(view, status='ambiguous-edition')
    start = utc(forecast.valid_start_utc)
    end = utc(forecast.valid_end_utc) if forecast.valid_end_utc else None
    observed = utc(forecast.observed_utc)
    issue = utc(forecast.edition.release_utc) if forecast.edition.release_utc else None
    if (start < observed or (end is not None and end <= start)
            or (issue is not None and observed > issue)
            or (forecast.mode == 'kp' and (start != observed or end is not None))):
        return dict(view, status='invalid-time-support')
    covers = start <= setup < end if end is not None else setup == start
    view.update(forecast=asdict(forecast),
                minutes_from_setup_to_target=(start - setup).total_seconds() / 60)
    if forecast.cell is not None:
        view['sectors'] = sectors(site, forecast.cell)
        view['sector_basis'] = ('Native cell centre, spherical sea-level observer, no refraction; '
                                'compass bins label direction only; angular uncertainty unknown')
    if forecast.mode == 'kp':
        return dict(view, status='zero-lead', contemporaneous_at_setup=covers)
    if setup > start and (end is None or setup >= end):
        return dict(view, status='expired-before-setup')
    if setup < start:
        return dict(view, status='target-after-setup')
    if (forecast.mode != 'solar_wind' or forecast.quality not in ('good', 'provisional')
            or issue is None):
        return dict(view, status='unverified-forecast')
    return dict(view, status='documented-at-setup', forecast_at_setup=covers)


class ImmutableReader(Reader):
    """Use the existing validated cache reads without loading or writing journals."""

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path.as_uri() + '?mode=ro&immutable=1', uri=True)
        try:
            yield db
        finally:
            db.close()


def retained_town_forecast(cache: Reader, site_id: str, target_utc: str,
                           cutoff_utc: str, *, now: datetime) -> Forecast | None:
    """Read an exact retained native point for either public illustrative town."""
    site = PUBLIC_SITES[site_id]
    row = evidence(cache, stamp(utc(target_utc)), cutoff_utc, cutoff_utc, 'visual',
                   now=now.timestamp())['rows'][0]
    if row['status'] != 'supporting evidence':
        return None
    town = {'st-johns': 'St. John’s', 'whitbourne': 'Whitbourne'}[site_id]
    cell = next(point for point in row['anchors'] if point['site'] == town)
    edition = Edition(
        'swpc-ovation', row['digest'], 'retained model grid', row['receipt'], row['release'],
        stamp(datetime.fromtimestamp(row['retentionExpires'], timezone.utc)),
        source_receipt_utc=row['originalReceipt'], attribution=ATTRIBUTION,
    )
    return Forecast(site, edition, row['observationUtc'], row['valid'],
                    cell=Cell(cell['latitude'], cell['longitude'], cell['nativeIntensity']))


def _latest_stream(payload: bytes, cutoff: datetime, fields: tuple[str, ...]) -> dict | None:
    """Keep one latest non-duplicate active observation for this individual stream."""
    unique = {}
    duplicates = set()
    for row in json.loads(payload):
        if row.get('active') is not True:
            continue
        try:
            when = utc(row['time_tag'])
        except ValueError:
            when = utc(row['time_tag'] + 'Z')  # Native products use UTC without an offset.
        source = row['source']
        if not isinstance(source, str) or not source:
            raise ValueError('Invalid active spacecraft identity')
        if when > cutoff:
            continue
        key = (when, source)
        if key in unique or key in duplicates:
            unique.pop(key, None)
            duplicates.add(key)
            continue
        unique[key] = row
    if not unique:
        return None
    latest = max(when for when, _ in unique)
    samples = [(key, row) for key, row in unique.items() if key[0] == latest]
    if len(samples) != 1:
        return None
    (_, source), row = samples[0]
    values = {name: row.get(name) for name in fields}
    if any(value is not None and (type(value) not in (int, float) or not isfinite(value))
           for value in values.values()):
        raise ValueError('Invalid native measurement')
    return dict(observed_utc=stamp(latest), active_source=source, native_values=values,
                native_quality={k: v for k, v in row.items()
                                if k.endswith('_flag') or k == 'overall_quality'})


def retained_context(cache: Reader, partition_utc: str, cutoff_utc: str,
                     setup_utc: str, *, now: datetime) -> dict:
    """Keep outlook and upstream observations independent of the town forecast."""
    cutoff, setup = utc(cutoff_utc), utc(setup_utc)
    if not cutoff <= min(setup, now):
        raise ValueError('Cutoff must precede setup and be at or before read time')
    products = {}
    for kind, source in SOURCES.items():
        rows = cache.versions(source=source, region='global', valid=partition_utc,
                              cutoff=cutoff_utc, now=now.timestamp())
        product = dict(status='unavailable')
        if rows:
            row = rows[0]
            metadata = dict(source=source, revision=row['digest'],
                            complete_receipt_utc=row['receipt'], attribution=ATTRIBUTION)
            try:
                if kind in ('mag', 'wind'):
                    sample = _latest_stream(row['payload'], min(cutoff, utc(row['receipt'])), STREAM_FIELDS[kind])
                    if sample:
                        product = dict(status='upstream observation', **metadata, **sample)
                else:
                    issue, bins = bulletins(row['payload'].decode('ascii'), kind)
                    if utc(issue) <= utc(row['receipt']):
                        selected = next((b for b in bins if utc(b['start']) <= setup < utc(b['end'])), None)
                        product = dict(status='geomagnetic outlook', **metadata,
                                       release_utc=issue, selected_bin=selected)
            except (ValueError, TypeError, KeyError, IndexError, AttributeError):
                product = dict(status='invalid retained product', **metadata)
        products[kind] = product
    return dict(outlook={kind: products[kind] for kind in ('threeDay', 'outlook')},
                upstream_observations={kind: products[kind] for kind in ('mag', 'wind')},
                local_observation={'status': 'unavailable'})
