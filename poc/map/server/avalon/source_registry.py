"""One registry of the Island of Newfoundland archive sources (#941).

Backfill (``backfill_nl_year``), app refresh and point lookup (``sync_manager``)
and the backtest (``backtest_year``) iterate over ``DEFAULT_REGISTRY``; tests
pass their own ``SourceRegistry``. A forecast source is backtested only if its
definition carries a ``BacktestSpec``.

Adding a free ensemble takes one ``ensemble_source(...)`` entry and one ingestor
module in this package exposing ``sync_once(archive, *, start_utc, end_utc,
now_utc, ...)``, shaped like ``nl_gefs_ingest.sync_once``. See
``docs/data-sources/adding-an-avalon-source.md``.

Provider modules are imported only inside the functions below, so a source whose
module cannot be imported fails on its own. Ids, attribution and licence text are
therefore repeated here; ``test_source_registry`` checks them against the modules.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
import importlib
import math
import re
from typing import Any

from .nl_archive import ArchiveIntegrityError, ArchiveValidationError, NLArchive
from .observing_plan import PlanValidationError, _format_utc, parse_rfc3339_instant, to_st_johns_display

SOURCE_KINDS: tuple[str, ...] = ("deterministic", "ensemble", "custom")
FORECAST_KINDS: tuple[str, ...] = ("deterministic", "ensemble")
# Paid sources with an owner-approved spending gate. Every other billable
# definition is refused by backfill and refresh, whatever flags are passed.
APPROVED_BILLABLE_IDS: frozenset[str] = frozenset({"nl-wn3"})

_HORIZONS = "jpl-horizons"
_MRDEM = "nrcan-mrdem-30m"
_STJ = "nrcan-stj-mag"
_OVATION = "noaa-swpc-ovation"
_VIIRS = "nasa-viirs-vnp46a2"
_MODIS = "nasa-modis-mod10c1"
_GOES19 = "goes19-abi"
_ECCC = "eccc-climate-hourly"
_GHCNH = "noaa-ghcnh"
_HRDPS = "eccc-hrdps"
_GEFS = "noaa-gefs-v12"
_WN3 = "weathernext-3"
_ECMWF_IFS = "ecmwf-ifs-ens"
_ECMWF_AIFS = "ecmwf-aifs-ens"
_ECMWF_LICENCE = (
    "CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/; "
    "ECMWF Terms of Use (additional terms) https://apps.ecmwf.int/datasets/licences/general/"
)

_HRDPS_START_UTC = "2026-07-09T00:00:00Z"
_HRDPS_PRE_ARCHIVE_GAP = "hrdps_archive_starts_2026_07_09"
_WN3_DISCLAIMER = (
    "Experimental AI weather prediction; not an official Environment and Climate "
    "Change Canada forecast, watch, or warning."
)
_HORIZONS_INSPECT_TARGETS: tuple[str, ...] = ("sun", "moon", "jupiter", "saturn", "mars", "venus")


class RegistryError(ValueError):
    """Raised for duplicate or inconsistent source definitions."""


@dataclass(frozen=True)
class RefreshContext:
    """Inputs for one app-open refresh of one source."""

    now_utc: str
    include_billable: bool
    remaining_budget_usd: Decimal
    offline_mode: bool
    wn3_transport: Any | None
    gcp_project: str | None
    sanitize: Callable[[Any], str]


@dataclass(frozen=True)
class PointQuery:
    """One point lookup. ``lat``/``lon`` are ephemeral and never returned."""

    lat: float
    lon: float
    start_utc: str
    end_utc: str
    cutoff_utc: str
    now_utc: str
    valid_utc: str
    valid_dt: datetime
    anchor_id: str
    station_id: str


ReadFn = Callable[[NLArchive, PointQuery], dict[str, Any]]


def _no_extra(query: PointQuery) -> dict[str, Any]:
    return {}


@dataclass(frozen=True)
class PointReading:
    """One ``readings`` entry returned by point lookup.

    ``read=None`` selects the generic reader for a deterministic or ensemble
    source. ``extra`` is added to unavailable placeholders.
    """

    key: str
    gap: str
    source_id: str
    read: ReadFn | None = None
    extra: Callable[[PointQuery], dict[str, Any]] = _no_extra


@dataclass(frozen=True)
class AvailabilityDelay:
    """Assumed hours from a run's initialisation until this system could have had it.

    Used only by the backtest's research reconstruction (#947, ADR 0004), never by
    the strict backtest and never written to the archive. ``later_delay_hours`` is
    the pessimistic value the reconstruction also reports. A source without one of
    these is refused by the reconstruction.
    """

    delay_hours: int
    later_delay_hours: int
    basis: str
    references: tuple[str, ...]
    checked: str

    def __post_init__(self) -> None:
        if type(self.delay_hours) is not int or type(self.later_delay_hours) is not int \
                or not 0 < self.delay_hours < self.later_delay_hours:
            raise RegistryError("An availability delay needs 0 < delay_hours < later_delay_hours, in whole hours.")
        if not isinstance(self.references, tuple) or not self.references \
                or not all(isinstance(r, str) and r.startswith("https://") for r in self.references):
            raise RegistryError("An availability delay needs at least one https reference.")
        if not self.basis.strip() or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", self.checked):
            raise RegistryError("An availability delay needs a basis and the YYYY-MM-DD date it was checked.")


_DELAY_CHECKED = "2026-12-24"
_GEFS_DELAY = AvailabilityDelay(
    delay_hours=7,
    later_delay_hours=10,
    basis=(
        "NCEP's 30-day average completion of each GEFS cycle's ensemble forecasts is about 6 h 30 min after "
        "initialisation; rounded up. Early leads appear on the NOAA AWS bucket about 4 h after initialisation."
    ),
    references=(
        "https://www.nco.ncep.noaa.gov/pmb/nwprod/prodstat/",
        "https://noaa-gefs-pds.s3.amazonaws.com/index.html",
    ),
    checked=_DELAY_CHECKED,
)
_HRDPS_DELAY = AvailabilityDelay(
    delay_hours=5,
    later_delay_hours=7,
    basis=(
        "File times on the ECCC MSC Datamart on 2026-12-24 were 3 h 13 min to 3 h 29 min after initialisation "
        "(00, 06 and 12 UTC runs, leads 24 and 48); margin added. One day of observation, not a published schedule."
    ),
    references=("https://dd.weather.gc.ca/today/model_hrdps/continental/2.5km/",),
    checked=_DELAY_CHECKED,
)
_ECMWF_DELAY = AvailabilityDelay(
    delay_hours=10,
    later_delay_hours=13,
    basis=(
        "ECMWF states its open data is available 7 to 9 h after the start time. dynamical.org then processes it: "
        "its IFS ENS update starts at 08:05 UTC for the 00 UTC run and alarms at 8 h 40 min; AIFS ENS updates "
        "start 5 h 59 min after each run. 9 h plus 1 h of processing."
    ),
    references=(
        "https://github.com/ecmwf/ecmwf-opendata/blob/main/README.md",
        "https://github.com/dynamical-org/reformatters/blob/71ae5767e3c1a9e01a3f15652d010cb681c08426/"
        "src/reformatters/ecmwf/ifs_ens/forecast_15_day_0_25_degree/dynamical_dataset.py",
        "https://github.com/dynamical-org/reformatters/blob/71ae5767e3c1a9e01a3f15652d010cb681c08426/"
        "src/reformatters/ecmwf/aifs_ens/forecast/dynamical_dataset.py",
    ),
    checked=_DELAY_CHECKED,
)
_WN3_DELAY = AvailabilityDelay(
    delay_hours=9,
    later_delay_hours=12,
    basis=(
        "Google targets 7 h 45 min after initialisation on Cloud Storage for 6-hourly runs (+/- 15 min) and asks "
        "users to report delivery more than 60 min late; 9 h covers both."
    ),
    references=("https://developers.google.com/weathernext/guides/faq",),
    checked=_DELAY_CHECKED,
)


@dataclass(frozen=True)
class BacktestSpec:
    """How ``backtest_year`` evaluates one forecast source. Set exactly one function.

    Both functions must use only rows released and received by
    ``decision_cutoff_utc`` (ADR 0001), passing ``snapshot_role`` and ``mode`` on
    to the archive.

    ``scenarios`` (ensemble) has the keyword contract of
    ``nl_gefs_ingest.build_v4_scenarios_from_gefs_archive``: ``archive`` first,
    then ``live_request``, ``sites`` (``site_id``/``lat``/``lon`` mappings),
    ``valid_start_utc``, ``valid_end_utc``, ``decision_cutoff_utc``,
    ``viewing_direction``, ``source_id``, ``snapshot_role``, ``mode``,
    ``cloud_reconciliation``, ``max_union_residual`` and ``now_utc``.

    ``points`` (deterministic) takes ``archive`` first, then ``lat``, ``lon``,
    ``valid_start_utc``, ``valid_end_utc``, ``decision_cutoff_utc``,
    ``snapshot_role``, ``mode`` and ``now_utc``. It returns one mapping per valid
    hour with ``value`` (total cloud cover in percent, ``None`` if missing) and
    ``run_utc``.

    ``availability`` opts the source into the research reconstruction as well.

    ``open_sky_direction`` asks the backtest to pass its simulated open-sky
    ``viewing_direction`` instead of ``None``. ``report_order`` sorts reports;
    ties keep registry order.
    """

    model_id: str
    label: str
    scenarios: Callable[..., Mapping[str, Any]] | None = None
    points: Callable[..., list[Mapping[str, Any]]] | None = None
    min_lead_day: int = 1
    max_lead_day: int | None = None
    open_sky_direction: bool = False
    report_order: int = 100
    availability: AvailabilityDelay | None = None

    def __post_init__(self) -> None:
        def bad(problem: str) -> RegistryError:
            return RegistryError(f"Backtest model '{self.model_id}': {problem}")

        for name in ("model_id", "label"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise bad(f"'{name}' must be a non-empty string.")
        functions = [f for f in (self.scenarios, self.points) if f is not None]
        if len(functions) != 1 or not callable(functions[0]):
            raise bad("set exactly one callable, 'scenarios' or 'points'.")
        if type(self.min_lead_day) is not int or self.min_lead_day < 1:
            raise bad("'min_lead_day' must be a positive integer.")
        if self.max_lead_day is not None and (
            type(self.max_lead_day) is not int or self.max_lead_day < self.min_lead_day
        ):
            raise bad("'max_lead_day' must be an integer of at least 'min_lead_day'.")

    def covers(self, lead_day: int) -> bool:
        return lead_day >= self.min_lead_day and (self.max_lead_day is None or lead_day <= self.max_lead_day)


@dataclass(frozen=True)
class SourceDefinition:
    """Immutable description of one source group."""

    id: str
    label: str
    description: str
    cadence_seconds: int
    cadence_label: str
    archive_sources: tuple[str, ...]
    kind: str
    attribution: str
    licence: str
    refresh: Callable[[NLArchive, RefreshContext], Mapping[str, Any]]
    aliases: tuple[str, ...] = ()
    billable: bool = False
    member_count: int | None = None
    primary_field: str | None = None
    earliest_utc: str | None = None
    earliest_gap: str | None = None
    backfill_id: str | None = None
    backfill: Callable[[NLArchive, Mapping[str, Any]], Mapping[str, Any]] | None = None
    plan: Callable[[Mapping[str, Any]], dict[str, Any]] | None = None
    point_readings: tuple[PointReading, ...] = ()
    backtest: BacktestSpec | None = None

    def __post_init__(self) -> None:
        def bad(problem: str) -> RegistryError:
            return RegistryError(f"Source '{self.id}': {problem}")

        for name in ("id", "label", "description", "cadence_label", "attribution", "licence"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise bad(f"'{name}' must be a non-empty string.")
        for name in ("archive_sources", "aliases", "point_readings"):
            if not isinstance(getattr(self, name), tuple):
                raise bad(f"'{name}' must be a tuple.")
        if not self.archive_sources:
            raise bad("at least one archive source id is required.")
        if type(self.cadence_seconds) is not int or self.cadence_seconds < 0:
            raise bad("'cadence_seconds' must be a non-negative integer.")
        if type(self.billable) is not bool:
            raise bad("'billable' must be a boolean.")
        if self.kind not in SOURCE_KINDS:
            raise bad(f"'kind' must be one of {', '.join(SOURCE_KINDS)}.")
        if not callable(self.refresh):
            raise bad("'refresh' must be callable.")
        if (self.backfill_id is None) != (self.backfill is None):
            raise bad("'backfill_id' and 'backfill' must be set together.")
        if self.kind == "ensemble":
            if type(self.member_count) is not int or self.member_count < 2:
                raise bad("an ensemble needs a 'member_count' of at least 2.")
        elif self.member_count is not None:
            raise bad("only an ensemble has a 'member_count'.")
        if self.kind in FORECAST_KINDS:
            if not self.primary_field:
                raise bad("a forecast source needs a 'primary_field'.")
            if len(self.archive_sources) != 1 or len(self.point_readings) > 1:
                raise bad("a forecast source has one archive source and at most one point reading.")
        elif any(reading.read is None for reading in self.point_readings):
            raise bad("a custom point reading needs a 'read' function.")
        if self.backtest is not None:
            if self.kind not in FORECAST_KINDS:
                raise bad("only a forecast source can be backtested.")
            needed = "scenarios" if self.kind == "ensemble" else "points"
            if getattr(self.backtest, needed) is None:
                raise bad(f"the backtest of a {self.kind} source needs '{needed}'.")
        if self.earliest_utc is not None:
            try:
                parse_rfc3339_instant(self.earliest_utc, "earliest_utc")
            except PlanValidationError as exc:
                raise bad("'earliest_utc' must be an RFC 3339 UTC timestamp.") from exc
        elif self.earliest_gap is not None:
            raise bad("'earliest_gap' needs 'earliest_utc'.")

    def readings(self) -> tuple[PointReading, ...]:
        """Point readings, with the default one for a forecast source."""
        if self.point_readings or self.kind not in FORECAST_KINDS:
            return self.point_readings
        key = self.backfill_id or self.id
        return (PointReading(key, f"{key}_missing", self.archive_sources[0]),)

    def before_archive(self, valid_dt: datetime) -> bool:
        return self.earliest_utc is not None and valid_dt < parse_rfc3339_instant(self.earliest_utc, "earliest_utc")

    def paid_gate_missing(self) -> bool:
        return self.billable and self.id not in APPROVED_BILLABLE_IDS


@dataclass(frozen=True)
class SourceRegistry:
    """Ordered, immutable set of source definitions."""

    definitions: tuple[SourceDefinition, ...]
    _names: Mapping[str, SourceDefinition] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "definitions", tuple(self.definitions))
        names: dict[str, SourceDefinition] = {}
        backfill_ids: set[str] = set()
        archive_ids: set[str] = set()
        reading_keys: set[str] = set()
        model_ids: set[str] = set()

        def claim(seen: set[str], value: str, what: str) -> None:
            if value in seen:
                raise RegistryError(f"Duplicate {what} '{value}'.")
            seen.add(value)

        for definition in self.definitions:
            own: set[str] = set()
            for name in (definition.id, *definition.aliases):
                # An alias may not repeat the id or another alias.
                claim(own, name, "id or alias")
            if definition.backfill_id is not None:
                if definition.backfill_id == "all":
                    raise RegistryError("'all' is reserved and cannot be a backfill id.")
                claim(backfill_ids, definition.backfill_id, "backfill id")
                own.add(definition.backfill_id)
            for name in own:
                if name in names:
                    raise RegistryError(f"Duplicate id or alias '{name}'.")
                names[name] = definition
            for archive_source in definition.archive_sources:
                claim(archive_ids, archive_source, "archive source")
            for reading in definition.readings():
                claim(reading_keys, reading.key, "reading key")
            if definition.backtest is not None:
                claim(model_ids, definition.backtest.model_id, "backtest model id")
        object.__setattr__(self, "_names", names)

    def __iter__(self) -> Iterator[SourceDefinition]:
        return iter(self.definitions)

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(d.id for d in self.definitions)

    @property
    def backfill_ids(self) -> tuple[str, ...]:
        return tuple(d.backfill_id for d in self.definitions if d.backfill_id is not None)

    def backtest_sources(self) -> tuple[SourceDefinition, ...]:
        """Definitions with a backtest, in report order."""
        return tuple(sorted(
            (d for d in self.definitions if d.backtest is not None),
            key=lambda d: d.backtest.report_order,
        ))

    def get(self, source_id: str) -> SourceDefinition:
        definition = self._names.get(source_id)
        if definition is None or definition.id != source_id:
            raise KeyError(source_id)
        return definition

    def resolve(self, name: str) -> str | None:
        """Sync id for an id or alias; backfill-only names are not accepted."""
        definition = self._names.get(name)
        if definition is None or name not in (definition.id, *definition.aliases):
            return None
        return definition.id

    def by_backfill_id(self, backfill_id: str) -> SourceDefinition:
        for definition in self.definitions:
            if definition.backfill_id == backfill_id:
                return definition
        raise KeyError(backfill_id)


def _provider(module: str) -> Any:
    return importlib.import_module(f".{module}", __package__)


def _ingestor(
    ctx: Mapping[str, Any], backfill_id: str, module: str, function: str = "sync_once"
) -> Callable[..., Mapping[str, Any]]:
    """The caller's ingestor override, else the lazily imported ``function``."""
    override = (ctx.get("ingestors") or {}).get(backfill_id)
    return override if override is not None else getattr(_provider(module), function)


def _lookback(now_utc: str, hours: int) -> str:
    return _format_utc(parse_rfc3339_instant(now_utc, "now_utc") - timedelta(hours=hours))


def _catch_up_start(archive: NLArchive, source_id: str, start: str, floor: str) -> str:
    """``start``, moved back to the oldest checkpoint run that is not before ``floor``."""
    checkpoint = archive.get_sync_checkpoint(source_id)
    if checkpoint is None:
        return start
    held = checkpoint.last_run_utc
    runs = [start, *(run for run in (checkpoint.cursor or {}).get("incomplete_runs", ()) if run >= floor)]
    if held:
        runs.append(max(held, floor))
    return min(runs)


def _name_failure(raw: Mapping[str, Any]) -> Mapping[str, Any]:
    """Mark a pass that failed and wrote nothing, so older data cannot hide it."""
    errors = raw.get("errors")
    if not errors or raw.get("slices_written"):
        return raw
    first = errors[0]
    reason = f"{first.get('stage', 'sync')}:{first.get('code', 'error')}"
    return {**raw, "status": "error", "error": reason, "reason": reason}


def _window(start: str, end: str) -> dict[str, str]:
    return {"start_utc": start, "end_utc": end}


def _free_plan(**details: Any) -> dict[str, Any]:
    return {"status": "planned", "billable": False, "estimated_cost_usd": "0.000000", **details}


# -- OVATION and context ------------------------------------------------------

def _refresh_ovation(archive: NLArchive, ctx: RefreshContext) -> Mapping[str, Any]:
    return _provider("nl_context_ingest").sync_once(
        archive, sources=(_OVATION,), offline=False, now_utc=ctx.now_utc
    )


def _refresh_context(archive: NLArchive, ctx: RefreshContext) -> Mapping[str, Any]:
    return _provider("nl_context_ingest").sync_once(
        archive,
        sources=(_HORIZONS, _MRDEM, _STJ, _VIIRS, _MODIS),
        offline=False,
        now_utc=ctx.now_utc,
    )


def _backfill_context(archive: NLArchive, ctx: Mapping[str, Any]) -> Mapping[str, Any]:
    return _ingestor(ctx, "context", "nl_context_ingest")(
        archive,
        now_utc=str(ctx["now_utc"]),
        start_utc=str(ctx["start_utc"]),
        end_utc=str(ctx["context_end_utc"]),
        sources=ctx["context_sources"],
        dry_run=False,
        offline=False,
    )


def _plan_context(p: Mapping[str, Any]) -> dict[str, Any]:
    return _free_plan(
        sources=list(p["context_sources"]),
        window=_window(p["start_utc"], p["context_end_utc"]),
        note="Public $0 NASA/JPL Horizons & NOAA SWPC OVATION; MRDEM/VIIRS/MODIS require local/Earthdata config.",
    )


def _read_horizons(arc: NLArchive, q: PointQuery) -> dict[str, Any]:
    context = _provider("nl_context_ingest")
    targets: dict[str, Any] = {}
    for target in _HORIZONS_INSPECT_TARGETS:
        try:
            ephem = context.load_anchor_ephemeris(
                arc,
                q.anchor_id,
                target,
                q.start_utc,
                q.end_utc,
                decision_cutoff_utc=q.cutoff_utc,
                now_utc=q.now_utc,
            )
        except (context.ContextIngestError, ArchiveValidationError, ArchiveIntegrityError):
            continue
        if ephem["status"] == "available" and ephem["rows"]:
            targets[target] = ephem["rows"][-1]
    if not targets:
        return {
            "status": "unavailable",
            "source_id": _HORIZONS,
            "anchor_id": q.anchor_id,
            "reason": "no_archived_ephemeris",
        }
    return {
        "status": "available",
        "source_id": _HORIZONS,
        "anchor_id": q.anchor_id,
        "target_count": len(targets),
        "targets": targets,
    }


# -- truth ---------------------------------------------------------------------

def _refresh_truth(archive: NLArchive, ctx: RefreshContext) -> Mapping[str, Any]:
    return _provider("nl_truth_ingest").sync_once(
        archive,
        start_utc=_lookback(ctx.now_utc, 6),
        end_utc=ctx.now_utc,
        # Station obs first: slow GOES-19 granules must not delay them.
        sources=(_ECCC, _GOES19),
        now_utc=ctx.now_utc,
    )


def _backfill_truth(archive: NLArchive, ctx: Mapping[str, Any]) -> Mapping[str, Any]:
    return _ingestor(ctx, "truth", "nl_truth_ingest")(
        archive,
        start_utc=str(ctx["start_utc"]),
        end_utc=str(ctx["end_utc"]),
        sources=ctx["truth_sources"],
        station_ids=ctx["station_ids"],
        now_utc=str(ctx["now_utc"]),
        max_hours=ctx["goes_max_hours"],
        resume=bool(ctx["resume"]),
        max_workers=int(ctx["max_workers"]),
        night_only=bool(ctx["goes_night_only"]),
    )


def _plan_truth(p: Mapping[str, Any]) -> dict[str, Any]:
    return _free_plan(
        sources=list(p["truth_sources"]),
        stations=list(p["station_ids"]),
        goes_max_hours=p["goes_max_hours"],
        goes_night_only=p["goes_night_only"],
        max_workers=p["max_workers"],
        window=_window(p["start_utc"], p["end_utc"]),
        note="Public $0 NOAA GOES-19 ABI (requires netCDF4/h5py decoder) & ECCC Hourly Climate API.",
    )


def _read_goes(arc: NLArchive, q: PointQuery) -> dict[str, Any]:
    points: dict[str, dict[str, Any]] = {}
    for name in ("acm", "cod"):
        try:
            series = arc.extract_point_series(
                _GOES19,
                name,
                q.lat,
                q.lon,
                q.start_utc,
                q.end_utc,
                decision_cutoff_utc=q.cutoff_utc,
                mode="any",
                now_utc=q.now_utc,
            )["series"]
        except (ArchiveValidationError, ArchiveIntegrityError):
            continue
        if series:
            points[name] = series[-1]
    if not points:
        return {"status": "unavailable", "source_id": _GOES19, "reason": "no_archived_scene"}
    acm_pt, cod_pt = points.get("acm"), points.get("cod")
    ref = acm_pt or cod_pt
    assert ref is not None
    acm_labels = {0: "clear", 1: "probably_clear", 2: "probably_cloudy", 3: "cloudy"}
    acm_code: int | None = None
    acm_cat: str | None = None
    if acm_pt is not None and isinstance(acm_pt["values"], (int, float)) and math.isfinite(acm_pt["values"]):
        acm_code = int(round(acm_pt["values"]))
        acm_cat = acm_labels.get(acm_code)
    return {
        "status": "available",
        "source_id": _GOES19,
        "acm_code": acm_code,
        "acm_category": acm_cat,
        "cod_value": cod_pt["values"] if cod_pt is not None else None,
        "valid_utc": ref["valid_utc"],
        "valid_local": ref["valid_local"],
        "effective_tier": ref["effective_tier"],
        "freshness_status": ref["freshness_status"],
        "provider_attribution": ref["provider_attribution"],
        "licence": ref["licence"],
        "cell_index": ref["cell_index"],
    }


def _read_station(arc: NLArchive, q: PointQuery) -> dict[str, Any]:
    record_type = _provider("nl_truth_ingest").STATION_RECORD_TYPE
    for src in (_ECCC, _GHCNH):
        try:
            recs = arc.query_json_as_of(
                src,
                record_type,
                q.station_id,
                q.start_utc,
                q.end_utc,
                decision_cutoff_utc=q.cutoff_utc,
                mode="any",
                now_utc=q.now_utc,
                include_data=True,
                latest_per_valid=True,
            )
        except (ArchiveValidationError, ArchiveIntegrityError):
            continue
        if not recs:
            continue
        rec = recs[-1]
        data = rec.data if isinstance(rec.data, Mapping) else {}
        return {
            "status": "available",
            "source_id": src,
            "station_id": q.station_id,
            "valid_utc": rec.valid_utc,
            "valid_local": to_st_johns_display(rec.valid_utc),
            **{
                name: data.get(name)
                for name in (
                    "temperature_c",
                    "dew_point_c",
                    "relative_humidity_pct",
                    "wind_speed_kmh",
                    "wind_direction_deg",
                    "visibility_km",
                    "ceiling_m",
                    "cloud_category",
                    "cloud_oktas",
                    "weather_text",
                )
            },
            "effective_tier": rec.effective_tier,
            "freshness_status": rec.freshness_status,
            "provider_attribution": rec.provider_attribution,
            "licence": rec.licence,
        }
    return {
        "status": "unavailable",
        "source_id": _ECCC,
        "station_id": q.station_id,
        "reason": "no_archived_station_obs",
    }


# -- generic forecast readers ----------------------------------------------------

def _summarize_ensemble_values(values: list[float | None]) -> dict[str, Any]:
    finite = sorted(float(v) for v in values if v is not None and math.isfinite(float(v)))
    missing = len(values) - len(finite)
    if not finite:
        return {
            "min": None,
            "p10": None,
            "median": None,
            "p90": None,
            "max": None,
            "mean": None,
            "available_count": 0,
            "missing_count": missing,
        }

    def _pct(p: float) -> float:
        idx = (len(finite) - 1) * p
        lo = int(math.floor(idx))
        hi = int(math.ceil(idx))
        if lo == hi:
            return round(finite[lo], 4)
        frac = idx - lo
        return round(finite[lo] * (1.0 - frac) + finite[hi] * frac, 4)

    return {
        "min": round(finite[0], 4),
        "p10": _pct(0.10),
        "median": _pct(0.50),
        "p90": _pct(0.90),
        "max": round(finite[-1], 4),
        "mean": round(sum(finite) / len(finite), 4),
        "available_count": len(finite),
        "missing_count": missing,
    }


def read_forecast(definition: SourceDefinition, key: str, arc: NLArchive, q: PointQuery) -> dict[str, Any]:
    """Nearest-cell reading of a deterministic or ensemble source's primary field."""
    source_id = definition.archive_sources[0]
    ensemble = definition.kind == "ensemble"

    def unavailable(reason: str) -> dict[str, Any]:
        return {"status": "unavailable", "source_id": source_id, "reason": reason}

    try:
        series = arc.extract_point_series(
            source_id,
            definition.primary_field,
            q.lat,
            q.lon,
            q.start_utc,
            q.end_utc,
            decision_cutoff_utc=q.cutoff_utc,
            mode="any",
            now_utc=q.now_utc,
        )["series"]
        if not series:
            if definition.before_archive(q.valid_dt) and definition.earliest_gap:
                return unavailable(definition.earliest_gap)
            return unavailable("no_archived_slice")
        pt = series[-1]
        reading: dict[str, Any] = {"status": "available", "source_id": source_id, "field": definition.primary_field}
        if ensemble:
            raw = pt["values"]
            is_list = isinstance(raw, list)
            reading["member_count"] = pt["member_count"] if is_list else 1
            reading["expected_member_count"] = definition.member_count
            reading["summary"] = _summarize_ensemble_values(raw if is_list else [raw])
        else:
            reading["value"] = pt["values"]
        for name in (
            "units",
            "valid_utc",
            "valid_local",
            "run_utc",
            "release_utc",
            "received_utc",
            "effective_tier",
            "freshness_status",
            "provider_attribution",
            "licence",
            "cell_index",
        ):
            reading[name] = pt[name]
        return reading
    except (ArchiveValidationError, ArchiveIntegrityError):
        return unavailable("ensemble_lookup_unavailable" if ensemble else f"{key}_lookup_unavailable")


# -- HRDPS -----------------------------------------------------------------------

def _refresh_hrdps(archive: NLArchive, ctx: RefreshContext) -> Mapping[str, Any]:
    return _provider("nl_hrdps_ingest").sync_once(
        archive, start_utc=_lookback(ctx.now_utc, 24), end_utc=ctx.now_utc, now_utc=ctx.now_utc
    )


def _backfill_hrdps(archive: NLArchive, ctx: Mapping[str, Any]) -> Mapping[str, Any]:
    return _ingestor(ctx, "hrdps", "nl_hrdps_ingest")(
        archive,
        start_utc=str(ctx["start_utc"]),
        end_utc=str(ctx["end_utc"]),
        lead_hours=ctx["hrdps_leads"],
        now_utc=str(ctx["now_utc"]),
        max_runs=ctx["hrdps_max_runs"],
        caspar_dir=ctx["caspar_dir"],
        resume=bool(ctx["resume"]),
        max_workers=int(ctx["max_workers"]),
    )


def _plan_hrdps(p: Mapping[str, Any]) -> dict[str, Any]:
    hrdps = _provider("nl_hrdps_ingest")
    gaps = [g.to_dict() for g in hrdps.compute_coverage_gaps(p["start_utc"], p["end_utc"])]
    plan = _free_plan(
        source_id=_HRDPS,
        runs_in_window=len(hrdps.enumerate_synoptic_runs(p["start_utc"], p["end_utc"])),
        max_runs=p["hrdps_max_runs"],
        lead_hours=p["hrdps_leads"],
        caspar_dir_configured=p["caspar_dir"] is not None,
        hrdps_dynamical_start_utc=_HRDPS_START_UTC,
        coverage_gaps=gaps,
        window=_window(p["start_utc"], p["end_utc"]),
    )
    if gaps:
        plan["status"] = "planned_with_known_gap"
    return plan


def _backtest_hrdps(archive: NLArchive, *, lat: float, lon: float, valid_start_utc: str,
                    valid_end_utc: str, **kwargs: Any) -> list[Mapping[str, Any]]:
    series = _provider("nl_hrdps_ingest").load_hrdps_point_series(
        archive, lat, lon, valid_start_utc, valid_end_utc, fields=("total_cloud_cover",), **kwargs
    )
    return (series.get("fields") or {}).get("total_cloud_cover", {}).get("series") or []


# -- GEFS ------------------------------------------------------------------------

def _refresh_gefs(archive: NLArchive, ctx: RefreshContext) -> Mapping[str, Any]:
    return _provider("nl_gefs_ingest").sync_once(
        archive, start_utc=_lookback(ctx.now_utc, 24), end_utc=ctx.now_utc, now_utc=ctx.now_utc
    )


def _backfill_gefs(archive: NLArchive, ctx: Mapping[str, Any]) -> Mapping[str, Any]:
    return _ingestor(ctx, "gefs", "nl_gefs_ingest")(
        archive,
        start_utc=str(ctx["start_utc"]),
        end_utc=str(ctx["end_utc"]),
        cycle_hours=ctx["gefs_cycle_hours"],
        lead_hours=ctx["gefs_leads"],
        fields=ctx["gefs_fields"],
        grid=ctx["gefs_grid"],
        max_runs=ctx["gefs_max_runs"],
        now_utc=str(ctx["now_utc"]),
        resume=bool(ctx["resume"]),
        max_workers=int(ctx["max_workers"]),
    )


def _plan_gefs(p: Mapping[str, Any]) -> dict[str, Any]:
    return _free_plan(
        source_id=_GEFS,
        grid=p["gefs_grid"],
        fields=list(p["gefs_fields"]),
        cycle_hours=list(p["gefs_cycle_hours"]),
        lead_hours=list(p["gefs_leads"]),
        max_runs=p["gefs_max_runs"],
        full_file_downloaded=False,
        window=_window(p["start_utc"], p["end_utc"]),
    )


def _backtest_gefs(archive: NLArchive, **kwargs: Any) -> Mapping[str, Any]:
    return _provider("nl_gefs_ingest").build_v4_scenarios_from_gefs_archive(archive, **kwargs)


# -- WeatherNext 3 (billable) ----------------------------------------------------

def _refresh_wn3(archive: NLArchive, ctx: RefreshContext) -> Mapping[str, Any]:
    idle = {"slices_written": 0, "bytes_used": 0}
    if not ctx.include_billable:
        return {"status": "skipped_billable", **idle}
    if ctx.remaining_budget_usd <= Decimal("0"):
        return {"status": "skipped_budget", **idle}
    if ctx.offline_mode:
        return {"status": "offline", **idle}
    wn3 = _provider("nl_wn3_ingest")
    if ctx.wn3_transport is not None:
        return wn3.sync_once(
            archive,
            transport=ctx.wn3_transport,
            now_utc=ctx.now_utc,
            max_cost_usd=ctx.remaining_budget_usd,
            dry_run=False,
        )
    if not ctx.gcp_project:
        return {
            "status": "blocked",
            "reason": "gcp_project_required",
            "message": "Set gcp_project or ADVANCED_WEATHER_GCP_PROJECT for live WeatherNext 3 sync.",
            **idle,
        }
    try:
        project = wn3.validate_gcp_project(ctx.gcp_project)
        with wn3.GCSRangeTransport(gcp_project=project) as transport:
            return wn3.sync_once(
                archive,
                transport=transport,
                now_utc=ctx.now_utc,
                max_cost_usd=ctx.remaining_budget_usd,
                dry_run=False,
            )
    except wn3.WN3IngestError as exc:
        return {"status": "blocked", "reason": exc.code, "message": ctx.sanitize(exc.message), **idle}


def _backfill_wn3(archive: NLArchive, ctx: Mapping[str, Any]) -> Mapping[str, Any]:
    return _ingestor(ctx, "wn3", "nl_wn3_ingest")(
        archive,
        transport=ctx["wn3_transport"],
        now_utc=str(ctx["now_utc"]),
        days_back=int(ctx["wn3_days"]),
        include_latest_full=True,
        fields=ctx["wn3_fields_arg"],
        chunk_mode=str(ctx["wn3_chunk_mode"]),
        max_cost_usd=ctx["max_cost_dec"],
        max_workers=int(ctx["max_workers"]),
        resume=bool(ctx["resume"]),
    )


def _plan_wn3(p: Mapping[str, Any]) -> dict[str, Any]:
    quote = p["wn3_plan"]
    return {
        "status": p["wn3_gate"],
        "billable": True,
        "source_id": _WN3,
        "gcp_project_configured": p["gcp_project_configured"],
        "chunk_mode": p["wn3_chunk_mode"],
        "fields": list(quote["fields"]),
        **{
            name: quote[name]
            for name in (
                "run_count",
                "estimated_total_requests",
                "estimated_total_gib",
                "estimated_total_usd",
                "max_cost_usd",
                "within_budget",
            )
        },
        "disclaimer": _WN3_DISCLAIMER,
    }


def _read_wn3(arc: NLArchive, q: PointQuery) -> dict[str, Any]:
    reading = read_forecast(DEFAULT_REGISTRY.get("nl-wn3"), "weathernext_3", arc, q)
    reading["disclaimer"] = _WN3_DISCLAIMER
    tier, licence, expires, real_time = _provider("nl_wn3_ingest").classify_adr0003_tier(
        valid_utc=q.valid_utc,
        now_utc=q.now_utc,
        received_utc=reading.get("received_utc") or q.now_utc,
    )
    reading["adr0003_licence_tier"] = {
        "tier": tier,
        "licence": licence,
        "expires_utc": expires,
        "real_time_terms_apply": real_time,
    }
    return reading


def _backtest_wn3(
    archive: NLArchive,
    *,
    live_request: Mapping[str, Any],
    sites: tuple[Mapping[str, Any], ...],
    valid_start_utc: str,
    valid_end_utc: str,
    decision_cutoff_utc: str,
    source_id: str,
    **kwargs: Any,
) -> Mapping[str, Any]:
    """Adapt the WN3 builder, which reads its own source, to the registry contract."""
    wn3 = _provider("nl_wn3_ingest")
    points = tuple(wn3.NLSitePoint(s["site_id"], s["lat"], s["lon"]) for s in sites)
    return wn3.build_v4_scenarios_from_nl_wn3(
        archive, live_request, points, valid_start_utc, valid_end_utc, decision_cutoff_utc, **kwargs
    )


# -- generic registration ------------------------------------------------------

def ensemble_source(
    *,
    id: str,
    backfill_id: str,
    module: str,
    source_id: str,
    label: str,
    description: str,
    member_count: int,
    attribution: str,
    licence: str,
    cadence_seconds: int,
    cadence_label: str,
    primary_field: str = "total_cloud_cover",
    aliases: tuple[str, ...] | None = None,
    earliest_utc: str | None = None,
    billable: bool = False,
    backtest_scenarios: str | Callable[..., Mapping[str, Any]] | None = None,
    backtest_model_id: str | None = None,
    backtest_label: str | None = None,
    backtest_max_lead_day: int | None = None,
    backtest_availability: AvailabilityDelay | None = None,
    backfill_function: str = "sync_once",
    backfill_kwargs: Mapping[str, Any] | None = None,
    refresh_kwargs: Mapping[str, Any] | None = None,
    refresh_lookback_hours: int = 24,
    refresh_catch_up_days: int = 0,
) -> SourceDefinition:
    """Definition for an ensemble whose ingestor follows the GEFS ``sync_once``.

    The ingestor's own defaults choose cycles, leads and fields. ``module`` names
    a module in this package and is imported only when the source runs.

    ``backtest_scenarios`` opts the source into the backtest. It is the name of a
    scenario builder in ``module`` (imported only when used) or a callable; see
    ``BacktestSpec``. The model id defaults to ``<backfill_id>_<members>_v4``.

    ``backfill_kwargs`` and ``refresh_kwargs`` are fixed extra arguments for the
    ingestor, for example when one module serves several sources.
    ``backfill_function`` names the function backfill calls, with the
    ``sync_once`` arguments.

    A refresh covers the last ``refresh_lookback_hours``. With
    ``refresh_catch_up_days`` it reaches back further, up to that many days, to
    the newest run in the source's sync checkpoint (``last_run_utc``) and to any
    run its cursor lists in ``incomplete_runs``. Older gaps need a backfill.

    A result with ``errors`` and no written slice is reported as ``"error"``.
    """
    fixed_backfill = dict(backfill_kwargs or {})
    fixed_refresh = dict(refresh_kwargs or {})
    backtest_spec: BacktestSpec | None = None
    if backtest_scenarios is not None:
        builder = backtest_scenarios
        if isinstance(builder, str):
            def builder(archive: NLArchive, **kwargs: Any) -> Mapping[str, Any]:
                return getattr(_provider(module), backtest_scenarios)(archive, **kwargs)
        backtest_spec = BacktestSpec(
            model_id=backtest_model_id or f"{backfill_id}_{member_count}_v4",
            label=backtest_label or label,
            scenarios=builder,
            max_lead_day=backtest_max_lead_day,
            availability=backtest_availability,
        )
    elif (backtest_model_id, backtest_label, backtest_max_lead_day, backtest_availability) != (None,) * 4:
        raise RegistryError(f"Source '{id}': backtest options need 'backtest_scenarios'.")

    def backfill(archive: NLArchive, ctx: Mapping[str, Any]) -> Mapping[str, Any]:
        return _name_failure(_ingestor(ctx, backfill_id, module, backfill_function)(
            archive,
            start_utc=str(ctx["start_utc"]),
            end_utc=str(ctx["end_utc"]),
            now_utc=str(ctx["now_utc"]),
            resume=bool(ctx["resume"]),
            max_workers=int(ctx["max_workers"]),
            **fixed_backfill,
        ))

    def refresh(archive: NLArchive, ctx: RefreshContext) -> Mapping[str, Any]:
        start = _lookback(ctx.now_utc, refresh_lookback_hours)
        if refresh_catch_up_days:
            start = _catch_up_start(archive, source_id, start, _lookback(ctx.now_utc, 24 * refresh_catch_up_days))
        return _name_failure(_provider(module).sync_once(
            archive, start_utc=start, end_utc=ctx.now_utc, now_utc=ctx.now_utc, **fixed_refresh
        ))

    def plan(p: Mapping[str, Any]) -> dict[str, Any]:
        return _free_plan(**{**fixed_backfill, "source_id": source_id, "window": _window(p["start_utc"], p["end_utc"])})

    return SourceDefinition(
        id=id,
        label=label,
        description=description,
        cadence_seconds=cadence_seconds,
        cadence_label=cadence_label,
        archive_sources=(source_id,),
        aliases=(source_id,) if aliases is None else aliases,
        kind="ensemble",
        member_count=member_count,
        primary_field=primary_field,
        earliest_utc=earliest_utc,
        billable=billable,
        attribution=attribution,
        licence=licence,
        backfill_id=backfill_id,
        backfill=backfill,
        refresh=refresh,
        plan=plan,
        backtest=backtest_spec,
    )


# Order is the sync, status and backfill order.
DEFAULT_REGISTRY = SourceRegistry((
    SourceDefinition(
        id="noaa-ovation",
        label="OVATION",
        description="NOAA SWPC OVATION aurora oval (15 min cadence)",
        cadence_seconds=15 * 60,
        cadence_label="15 min",
        archive_sources=(_OVATION,),
        aliases=(_OVATION,),
        kind="custom",
        attribution="NOAA/NWS Space Weather Prediction Center",
        licence="U.S. Gov public domain (credit NOAA/SWPC, no implied endorsement)",
        refresh=_refresh_ovation,
    ),
    SourceDefinition(
        id="nl-context",
        label="NL Context",
        description="NL context layers: Horizons, MRDEM 30m, STJ, VIIRS, MODIS (24 h cadence)",
        cadence_seconds=24 * 60 * 60,
        cadence_label="24 h",
        archive_sources=(_HORIZONS, _MRDEM, _STJ, _VIIRS, _MODIS),
        aliases=(_HORIZONS, _MRDEM, _STJ, _VIIRS, _MODIS),
        kind="custom",
        attribution=(
            "NASA/JPL Horizons; NRCan / CanElevation Series (MRDEM 30 m); "
            "NRCan Canadian Magnetic Observatory System (STJ); NASA EOSDIS / LAADS DAAC (Black Marble VNP46A2); "
            "NASA NSIDC DAAC (MODIS/Terra Snow Cover MOD10C1 v007)"
        ),
        licence=(
            "Public NASA/JPL service; Open Government Licence - Canada; CC0 1.0 / U.S. Gov public domain; "
            "per-record licence applies"
        ),
        backfill_id="context",
        backfill=_backfill_context,
        refresh=_refresh_context,
        plan=_plan_context,
        point_readings=(
            PointReading("horizons", "horizons_missing", _HORIZONS, _read_horizons,
                         lambda q: {"anchor_id": q.anchor_id}),
        ),
    ),
    SourceDefinition(
        id="nl-truth",
        label="GOES / Stations",
        description="GOES-19 ABI cloud truth and ECCC/GHCNh station obs (30 min cadence)",
        cadence_seconds=30 * 60,
        cadence_label="30 min",
        archive_sources=(_GOES19, _ECCC, _GHCNH),
        aliases=(_GOES19, _ECCC, "eccc-stations", _GHCNH),
        kind="custom",
        attribution=(
            "NOAA GOES-19 ABI (NODD); Environment and Climate Change Canada (MSC GeoMet); "
            "NOAA NCEI Global Historical Climatology Network hourly (GHCNh)"
        ),
        licence="U.S. Government public domain (credit NOAA); Open Government Licence - Canada",
        backfill_id="truth",
        backfill=_backfill_truth,
        refresh=_refresh_truth,
        plan=_plan_truth,
        point_readings=(
            PointReading("goes19_truth", "goes19_missing", _GOES19, _read_goes),
            PointReading("station_obs", "station_obs_missing", _ECCC, _read_station,
                         lambda q: {"station_id": q.station_id}),
        ),
    ),
    SourceDefinition(
        id="nl-hrdps",
        label="HRDPS",
        description="ECCC HRDPS 2.5 km deterministic forecast (6 h cadence)",
        cadence_seconds=6 * 60 * 60,
        cadence_label="6 h",
        archive_sources=(_HRDPS,),
        aliases=(_HRDPS,),
        kind="deterministic",
        primary_field="total_cloud_cover",
        earliest_utc=_HRDPS_START_UTC,
        earliest_gap=_HRDPS_PRE_ARCHIVE_GAP,
        attribution="Environment and Climate Change Canada (HRDPS 2.5 km), directly or via dynamical.org",
        licence="Open Government Licence - Canada or CC BY 4.0; ECCC Data Servers End-use Licence v2.1",
        backfill_id="hrdps",
        backfill=_backfill_hrdps,
        refresh=_refresh_hrdps,
        plan=_plan_hrdps,
        backtest=BacktestSpec(
            model_id="hrdps_2p5km_det",
            label="ECCC HRDPS 2.5 km deterministic",
            points=_backtest_hrdps,
            availability=_HRDPS_DELAY,
            max_lead_day=3,
            report_order=30,
        ),
    ),
    SourceDefinition(
        id="nl-gefs",
        label="GEFS 31m",
        description="NOAA GEFS v12 31-member ensemble (6 h cadence)",
        cadence_seconds=6 * 60 * 60,
        cadence_label="6 h",
        archive_sources=(_GEFS,),
        aliases=(_GEFS, "noaa-gefs"),
        kind="ensemble",
        member_count=31,
        primary_field="total_cloud_cover",
        attribution="NOAA/NWS Global Ensemble Forecast System (GEFS) v12 via AWS Open Data (NODD)",
        licence="U.S. Government Public Domain (17 U.S.C. 105) / NOAA NODD",
        backfill_id="gefs",
        backfill=_backfill_gefs,
        refresh=_refresh_gefs,
        plan=_plan_gefs,
        backtest=BacktestSpec(
            model_id="gefs_31_v4",
            label="NOAA GEFS v12 31-member V4",
            scenarios=_backtest_gefs,
            availability=_GEFS_DELAY,
            report_order=10,
        ),
    ),
    ensemble_source(
        id="nl-ecmwf-ifs",
        backfill_id="ecmwf-ifs",
        module="nl_ecmwf_ingest",
        source_id=_ECMWF_IFS,
        label="ECMWF IFS 51m",
        description="ECMWF IFS ENS 51-member 0.25 degree via dynamical.org, 00 UTC run (6 h check)",
        member_count=51,
        attribution="ECMWF IFS ENS forecast data processed by dynamical.org from ECMWF Open Data.",
        licence=_ECMWF_LICENCE,
        cadence_seconds=6 * 60 * 60,
        cadence_label="6 h",
        backtest_scenarios="build_v4_scenarios_from_ecmwf_archive",
        backtest_availability=_ECMWF_DELAY,
        backtest_model_id="ecmwf_ifs_51_v4",
        backtest_label="ECMWF IFS ENS 51-member V4 (dynamical.org; CC-BY-4.0, ECMWF Terms of Use)",
        backfill_function="sync_backfill",
        backfill_kwargs={"source_id": _ECMWF_IFS, "cycle_hours": (0,)},
        refresh_kwargs={"source_id": _ECMWF_IFS},
        refresh_lookback_hours=48,
        refresh_catch_up_days=14,
    ),
    ensemble_source(
        id="nl-ecmwf-aifs",
        backfill_id="ecmwf-aifs",
        module="nl_ecmwf_ingest",
        source_id=_ECMWF_AIFS,
        label="ECMWF AIFS 51m",
        description="ECMWF AIFS ENS 51-member 0.25 degree via dynamical.org, four runs a day (6 h check)",
        member_count=51,
        attribution="ECMWF AIFS ENS forecast data processed by dynamical.org from ECMWF Open Data.",
        licence=_ECMWF_LICENCE,
        cadence_seconds=6 * 60 * 60,
        cadence_label="6 h",
        backtest_scenarios="build_v4_scenarios_from_ecmwf_archive",
        backtest_availability=_ECMWF_DELAY,
        backtest_model_id="ecmwf_aifs_51_v4",
        backtest_label="ECMWF AIFS ENS 51-member V4 (dynamical.org; CC-BY-4.0, ECMWF Terms of Use)",
        backfill_function="sync_backfill",
        backfill_kwargs={"source_id": _ECMWF_AIFS, "cycle_hours": (18,)},
        refresh_kwargs={"source_id": _ECMWF_AIFS},
        refresh_lookback_hours=48,
        refresh_catch_up_days=14,
    ),
    SourceDefinition(
        id="nl-wn3",
        label="WeatherNext 3",
        description="Google WeatherNext 3 64-member daily 18Z (24 h cadence, billable Requester Pays)",
        cadence_seconds=24 * 60 * 60,
        cadence_label="24 h (18Z)",
        archive_sources=(_WN3,),
        aliases=(_WN3,),
        billable=True,
        kind="ensemble",
        member_count=64,
        primary_field="total_cloud_cover",
        attribution="Google WeatherNext 3 (Google LLC)",
        licence=(
            "CC BY 4.0 for valid times at least 1 h old; newer values: private experimental use, no redistribution "
            "(GDM Real-Time Weather Forecasting Experimental Data Terms of Use)"
        ),
        backfill_id="wn3",
        backfill=_backfill_wn3,
        refresh=_refresh_wn3,
        plan=_plan_wn3,
        point_readings=(
            PointReading("weathernext_3", "wn3_missing", _WN3, _read_wn3,
                         lambda q: {"disclaimer": _WN3_DISCLAIMER}),
        ),
        backtest=BacktestSpec(
            model_id="wn3_64_v4",
            label="Google WeatherNext 3 64-member V4",
            scenarios=_backtest_wn3,
            availability=_WN3_DELAY,
            open_sky_direction=True,
            report_order=20,
        ),
    ),
))
