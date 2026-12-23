"""Versioned local event geometry and the retained Horizons position adapter."""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite

from m4.sky import sample


VERSION = 'event-spec/v1'
FRAME = 'true-north-clockwise;topocentric;AIRLESS'


def utc(value: str) -> datetime:
    instant = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if instant.tzinfo is None:
        raise ValueError('Time zone offset required')
    return instant.astimezone(timezone.utc)


def stamp(instant: datetime) -> str:
    return instant.isoformat().replace('+00:00', 'Z')


@dataclass(frozen=True)
class ObserverSite:
    id: str
    latitude_deg: float
    longitude_deg: float
    height_m: float
    height_datum: str


# The source queries are fixed to these illustrative town anchors.
PUBLIC_SITES = {
    'st-johns': ObserverSite('st-johns', 47.56, -52.71, 50, 'WGS84 ellipsoid'),
    'whitbourne': ObserverSite('whitbourne', 47.42, -53.55, 50, 'WGS84 ellipsoid'),
}


@dataclass(frozen=True)
class EventSpec:
    target: str
    site: ObserverSite
    cutoff_utc: str
    start_utc: str
    end_utc: str
    setup_utc: str | None = None
    version: str = VERSION

    def __post_init__(self):
        if self.version != VERSION or not self.target:
            raise ValueError('Invalid event spec')
        start, end = utc(self.start_utc), utc(self.end_utc)
        utc(self.cutoff_utc)
        if start > end or (self.setup_utc is not None and utc(self.setup_utc) > end):
            raise ValueError('Invalid event interval or setup')


@dataclass(frozen=True)
class Provenance:
    source: str
    evidence: str
    native_time_scale: str
    frame: str
    earth_orientation: str | None
    revisions: tuple[str, ...]
    support: str
    valid_start_utc: str
    valid_end_utc: str
    cadence_seconds: int | None
    uncertainty: str | None
    phases: tuple[str, ...] | None
    masks: tuple[str, ...] | None
    release_utc: str | None
    complete_receipt_utc: str | None
    expires_utc: str | None
    content_sha256: str


def available(spec: EventSpec, provenance: Provenance, now: datetime) -> str | None:
    """Return the replay availability gap, if any."""
    cutoff = min(utc(spec.cutoff_utc), now)
    if provenance.expires_utc and utc(provenance.expires_utc) <= now:
        return 'Retained source has expired.'
    if not provenance.complete_receipt_utc or utc(provenance.complete_receipt_utc) > cutoff:
        return 'Complete receipt by the cutoff is unverified.'
    if provenance.release_utc and utc(provenance.release_utc) > cutoff:
        return 'Source release is after the cutoff.'
    return None


@dataclass(frozen=True)
class TransitTiming:
    target: str
    site: ObserverSite
    kind: str
    feature: str
    ingress_utc: str
    egress_utc: str
    provenance: Provenance


def eligible_transit(spec: EventSpec, kind: str, timing: TransitTiming | None,
                     now: datetime) -> TransitTiming | None:
    """Use only independent, site-matched contacts for the requested event kind."""
    if (kind not in ('feature', 'shadow') or timing is None
            or (timing.target, timing.site, timing.kind) != (spec.target, spec.site, kind)
            or not timing.feature or timing.provenance.support != 'transit-contacts'
            or not timing.provenance.uncertainty or available(spec, timing.provenance, now)):
        return None
    ingress, egress = utc(timing.ingress_utc), utc(timing.egress_utc)
    start = max(utc(spec.start_utc), utc(spec.setup_utc or spec.start_utc))
    if (start <= ingress < egress <= utc(spec.end_utc)
            and utc(timing.provenance.valid_start_utc) <= ingress
            and egress <= utc(timing.provenance.valid_end_utc)):
        return timing
    return None


@dataclass(frozen=True)
class SourceWindow:
    start: str
    end: str
    cadence: int
    earth_orientation: str | None = None

    def instants(self, start: datetime, end: datetime):
        current = utc(self.start)
        stop = min(utc(self.end), end)
        while current <= stop:
            if current >= start:
                yield current
            current += timedelta(seconds=self.cadence)


JANUARY = SourceWindow('2027-01-10T00:00:00Z', '2027-01-10T05:00:00Z', 1800,
                       'eop.261218.p270316; predicted for these dates')
DECEMBER = SourceWindow('2026-12-23T00:00:00Z', '2026-12-23T03:00:00Z', 3600)
WINDOWS = {'jupiter': JANUARY, 'sun': DECEMBER, 'moon': DECEMBER}


def retained_position(spec: EventSpec, instant: datetime, window: SourceWindow):
    try:
        value = sample(spec.site.id, stamp(instant), spec.target)
    except (ValueError, KeyError, TypeError, IndexError, OSError):
        return None
    record = value.get('record')
    if record is None:
        return None
    if (record['site'], record['target'], record['validUTC'], record['convention'],
        record['assumedElevationM'], record['cadenceSeconds']) != (
            spec.site.id, spec.target, stamp(instant), FRAME, spec.site.height_m, window.cadence):
        return None
    azimuth, altitude = record['azimuthDeg'], record['altitudeDeg']
    if not (0 <= azimuth < 360 and -90 <= altitude <= 90):
        return None
    expiry = value.get('expires')
    if expiry is not None and (not isfinite(expiry) or spec.target == 'jupiter'):
        return None
    expires = stamp(datetime.fromtimestamp(expiry, timezone.utc)) if expiry is not None else None
    # The bundled receipt documents acquisition. Its source does not establish
    # complete availability for historical replay.
    receipt = record['receivedUTC'] if expires is not None else None
    provenance = Provenance(
        source=record['attribution'], evidence=record['evidence'],
        native_time_scale='UTC output from Horizons UT request (internal TDB)',
        frame=FRAME, earth_orientation=window.earth_orientation,
        revisions=(record['sourceVersion'], record['model']), support='exact-samples',
        valid_start_utc=window.start, valid_end_utc=window.end, cadence_seconds=window.cadence,
        uncertainty=None, phases=None, masks=None, release_utc=record['releaseUTC'],
        complete_receipt_utc=receipt, expires_utc=expires, content_sha256=value['contentSHA256'],
    )
    point = {'valid_utc': stamp(instant), 'azimuth_deg': azimuth, 'altitude_deg': altitude}
    return point, provenance, record['receivedUTC']


def sky_track(spec: EventSpec, selected_utc: str, mode: str, now: datetime | None = None):
    """Give only this target/site/interval, with explicit eligibility evidence."""
    if spec.site != PUBLIC_SITES.get(spec.site.id) or spec.target not in WINDOWS or mode not in ('reference', 'replay'):
        raise ValueError('Unknown site, target or mode')
    selected = utc(selected_utc)
    start, end = utc(spec.start_utc), utc(spec.end_utc)
    if not start <= selected <= end or end - start > timedelta(days=1):
        raise ValueError('Selected instant must be in a window of at most one day')
    now = datetime.now(timezone.utc) if now is None else now
    response = {
        'spec': asdict(spec), 'mode': mode, 'selected_utc': stamp(selected),
        'status': 'unavailable', 'reason': None, 'points': [], 'provenance': None,
        'source_receipt_utc': None, 'replay_eligible': False, 'replay_gap': None,
        'transits': {'feature': None, 'shadow': None},
    }
    window = WINDOWS[spec.target]
    instants = list(window.instants(start, end))
    if selected not in instants:
        return dict(response, reason='No exact sample for the selected date and time.')
    result = retained_position(spec, selected, window)
    if result is None:
        return dict(response, reason='Retained source missing, expired or invalid.')
    chosen, provenance, source_receipt = result
    if provenance.expires_utc and utc(provenance.expires_utc) <= now:
        return dict(response, reason='Retained source has expired.')
    gap = available(spec, provenance, now)
    if spec.setup_utc is not None and selected < utc(spec.setup_utc):
        gap = 'Selected instant is before setup is complete.'
    evidence = dict(provenance=asdict(provenance), source_receipt_utc=source_receipt, replay_gap=gap)
    if mode == 'replay' and gap:
        return dict(response, **evidence, reason=gap)
    points = []
    for instant in instants:
        if mode == 'replay' and spec.setup_utc and instant < utc(spec.setup_utc):
            continue
        row = result if instant == selected else retained_position(spec, instant, window)
        if row is not None and row[1] == provenance:
            points.append(chosen if instant == selected else row[0])
    return dict(response, **evidence, status='ready', points=points, replay_eligible=gap is None)
