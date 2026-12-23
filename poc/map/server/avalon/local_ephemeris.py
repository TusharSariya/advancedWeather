"""Read-only local-state Horizons 2-week ephemeris & SWPC OVATION loader (RC-1 / #888).

Loads pre-fetched, $0-cost public provider JSON files from a local state directory
(default: ``~/.local/state/advancedWeather/m6-horizons-2w/``) into
``EventAdapter`` plugins registered by ``default_event_index()``.

Design guarantees:
- **Zero outbound network calls:** Strictly read-only local filesystem access.
  Missing, disabled, corrupt, or expired files are skipped or surfaced honestly
  as ``expired``/``stale`` — never fabricated and never replaced with fixtures.
- **ADR 0001:** All joins and window intersections use UTC; observing nights and
  display metadata use ``America/St_Johns`` with explicit
  ``crosses_local_midnight`` flags. ``release_utc`` (omitted by Horizons and
  SWPC OVATION JSONs -> ``None``), ``received_utc`` (``_fetched_utc`` or file
  mtime), ``valid_start_utc``/``valid_end_utc``, and policy ``expires_utc`` are
  stored separately.
- **ADR 0002:** ``evidence_kind="retained"``; explicit provider attribution and
  ``probability_claim_status`` (``"none"`` for ephemerides,
  ``"uncalibrated-withheld"`` for OVATION); no raw provider payloads or private
  coordinates leaked into API responses.
- **Header-driven CSV parsing:** Handles the full 16-column NASA/JPL Horizons
  CSV output (including ``APmag`` and ``Illu%``) without hardcoded column
  indices, preserving ``n.a.`` rows as gaps rather than interpolating across them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo

from .aurora_adapter import (
    DEFAULT_CADENCE_MINUTES as OVATION_CADENCE_MINUTES,
    EMISSION_HEIGHTS_KM,
    NOAA_ATTRIBUTION,
    PROBABILITY_CLAIM_STATUS as OVATION_PROBABILITY_CLAIM_STATUS,
    PROVIDER_METRIC as OVATION_PROVIDER_METRIC,
    PROVIDER_METRIC_MEANING as OVATION_PROVIDER_METRIC_MEANING,
    compute_viewing_sectors,
    ovation_reading_from_raw,
)
from .event_geometry import FRAME, PUBLIC_SITES, ObserverSite
from .event_index import (
    CoverageSpan,
    EventEdition,
    EventIndexError,
    SkyPoint,
    _compass_label,
    _format_utc,
    _norm_utc,
    _parse_rfc3339,
)
from .observing_plan import DISPLAY_TIMEZONE, to_st_johns_display
from .planets_moon_adapter import ASTRONOMICAL_TWILIGHT_DEG


ENV_EPHEMERIS_DIR = "ADVANCED_WEATHER_EPHEMERIS_DIR"
ENV_DISABLE_LOCAL_EPHEMERIS = "ADVANCED_WEATHER_DISABLE_LOCAL_EPHEMERIS"
DEFAULT_LOCAL_EPHEMERIS_DIR = Path.home() / ".local" / "state" / "advancedWeather" / "m6-horizons-2w"

LOCAL_HORIZONS_PROVIDER_ID = "local-horizons-2w"
LOCAL_OVATION_PROVIDER_ID = "local-swpc-ovation"
LOCAL_EPHEMERIS_VERSION = "avalon-local-ephemeris/v1"

HORIZONS_TARGETS: dict[str, tuple[str, str]] = {
    "sun": ("10", "Sun"),
    "moon": ("301", "Moon"),
    "jupiter": ("599", "Jupiter"),
    "saturn": ("699", "Saturn"),
    "mars": ("499", "Mars"),
    "venus": ("299", "Venus"),
}
PLANET_TARGETS: tuple[str, ...] = ("jupiter", "saturn", "mars", "venus")

MIN_PLANET_ALTITUDE_DEG = 10.0
DARKNESS_SUN_MAX_ALT_DEG = ASTRONOMICAL_TWILIGHT_DEG  # -18.0 deg astronomical darkness
FULL_MOON_ILLUMINATION_PCT = 99.0
OVATION_EXPIRY_TTL_MINUTES = 30
OVATION_NORTH_LAT_MIN = 52
OVATION_NORTH_LAT_MAX = 57
OVATION_NORTH_LON_HALF_WIDTH_DEG = 7

_LOCAL_TZ = ZoneInfo(DISPLAY_TIMEZONE)
_OVATION_FILENAME = "swpc-ovation-live.json"
_EPS = 1e-9


def _signed_angle_diff(target_deg: float, ref_deg: float) -> float:
    return ((target_deg - ref_deg + 180.0) % 360.0) - 180.0


def _observing_night_date(dt_utc: datetime) -> str:
    """Assign a UTC timestamp to its evening observing-night date in America/St_Johns.

    Times before local noon belong to the night that started the previous evening.
    """
    local_dt = dt_utc.astimezone(_LOCAL_TZ)
    night_date = local_dt.date() if local_dt.hour >= 12 else (local_dt.date() - timedelta(days=1))
    return night_date.isoformat()


def _parse_optional_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    text = raw.strip()
    if text.lower() in ("", "n.a.", "na", "null", "none"):
        return None
    try:
        val = float(text)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def _file_mtime_utc(path: Path) -> str:
    return _format_utc(datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc))


def _resolve_received_utc(doc: Mapping[str, Any], path: Path) -> str:
    for key in ("_fetched_utc", "received_utc"):
        raw = doc.get(key)
        if type(raw) is str and raw.strip():
            try:
                return _norm_utc(raw.strip(), key)
            except EventIndexError:
                pass
    return _file_mtime_utc(path)


def _parse_step_seconds(text: str) -> int:
    match = re.search(
        r"Step-size\s*:\s*(\d+)\s*(minute|minutes|min|m|hour|hours|hr|h|second|seconds|sec|s)\b",
        text,
        re.I,
    )
    if not match:
        return 3600
    amount = int(match.group(1))
    unit = match.group(2).lower()
    if unit.startswith("h"):
        return amount * 3600
    if unit.startswith("m"):
        return amount * 60
    return amount


def _parse_header_time(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text)
    if not match:
        return None
    raw = match.group(1).split(".")[0]
    fmt = "%Y-%b-%d %H:%M:%S" if raw.count(":") == 2 else "%Y-%b-%d %H:%M"
    try:
        dt = datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return _format_utc(dt)


def resolve_local_ephemeris_dir(ephemeris_dir: str | Path | None = None) -> Path | None:
    """Resolve the local-state ephemeris directory strictly without side effects.

    Precedence:
    1. Explicit ``ephemeris_dir`` (if provided, must exist as a directory; never
       falls back to the default directory if absent).
    2. Disabled when ``ADVANCED_WEATHER_DISABLE_LOCAL_EPHEMERIS == "1"``.
    3. ``ADVANCED_WEATHER_EPHEMERIS_DIR`` environment variable (if set, must
       exist as a directory; never falls back to the default directory).
    4. ``~/.local/state/advancedWeather/m6-horizons-2w`` only if it exists.
    """
    if ephemeris_dir is not None:
        candidate = Path(ephemeris_dir)
        return candidate if candidate.is_dir() else None
    if os.environ.get(ENV_DISABLE_LOCAL_EPHEMERIS) == "1":
        return None
    env_dir = os.environ.get(ENV_EPHEMERIS_DIR)
    if env_dir:
        candidate = Path(env_dir)
        return candidate if candidate.is_dir() else None
    return DEFAULT_LOCAL_EPHEMERIS_DIR if DEFAULT_LOCAL_EPHEMERIS_DIR.is_dir() else None


@dataclass(frozen=True)
class _HorizonsRow:
    dt: datetime
    valid_utc: str
    azimuth_deg: float
    altitude_deg: float
    apparent_mag: float | None
    illumination_pct: float | None


@dataclass(frozen=True)
class _HorizonsTable:
    target_id: str
    site_id: str
    rows: dict[datetime, _HorizonsRow]
    valid_start_utc: str
    valid_end_utc: str
    received_utc: str
    expires_utc: str
    cadence_seconds: int
    model: str
    source_version: str
    earth_orientation: str | None
    content_sha256: str | None
    missing_rows: tuple[str, ...]


def parse_horizons_csv_document(
    document: Mapping[str, Any],
    *,
    site_id: str,
    target_id: str,
    received_utc: str,
    raw_bytes: bytes | None = None,
    registered_sites: Mapping[str, ObserverSite] = PUBLIC_SITES,
) -> _HorizonsTable:
    """Parse a NASA/JPL Horizons API JSON response with header-driven CSV columns."""
    if site_id not in registered_sites:
        raise EventIndexError("unknown_site", f"Unknown public site '{site_id}'.")
    if target_id not in HORIZONS_TARGETS:
        raise EventIndexError("unknown_target", f"Unsupported Horizons target '{target_id}'.")
    if not isinstance(document, Mapping):
        raise EventIndexError("invalid_horizons_document", "Horizons document must be a JSON object.")

    site = registered_sites[site_id]
    naif_id, _label = HORIZONS_TARGETS[target_id]
    response = document.get("response") if isinstance(document.get("response"), Mapping) else document
    if response.get("error"):
        raise EventIndexError("horizons_error", "Horizons response contains an error.")
    sig = response.get("signature")
    if not isinstance(sig, Mapping) or sig.get("source") != "NASA/JPL Horizons API" or not sig.get("version"):
        raise EventIndexError("invalid_horizons_signature", "Missing or invalid NASA/JPL Horizons API signature.")
    text = response.get("result")
    if type(text) is not str or not text.strip():
        raise EventIndexError("missing_horizons_result", "Horizons response omits result text.")

    target_pat = rf"Target body name:\s*[^\n]*\(\s*{re.escape(naif_id)}\s*\)"
    if not re.search(target_pat, text):
        raise EventIndexError("horizons_target_mismatch", f"Horizons target does not match NAIF ID {naif_id}.")

    geo_match = re.search(r"Center geodetic\s*:\s*([-+0-9.]+),\s*([-+0-9.]+),\s*([-+0-9.]+)", text)
    if not geo_match:
        raise EventIndexError("horizons_missing_site", "Horizons response omits Center geodetic coordinates.")
    resp_lon, resp_lat, resp_h_km = map(float, geo_match.groups())
    if (
        abs(_signed_angle_diff(resp_lon, site.longitude_deg)) > 1e-4
        or abs(resp_lat - site.latitude_deg) > 1e-4
        or abs(resp_h_km - (site.height_m / 1000.0)) > 1e-3
    ):
        raise EventIndexError(
            "horizons_site_mismatch",
            f"Horizons observer coordinates do not match public site '{site_id}'.",
        )

    if not re.search(r"Atmos refraction:\s*NO\s*\(AIRLESS\)", text):
        raise EventIndexError("horizons_convention_mismatch", "Horizons table must use AIRLESS convention.")
    if text.count("$$SOE") != 1 or text.count("$$EOE") != 1:
        raise EventIndexError("horizons_missing_markers", "Horizons response must contain one $$SOE and one $$EOE.")

    header_block, rest = text.split("$$SOE", 1)
    body = rest.split("$$EOE", 1)[0]

    header_lines = [line for line in header_block.splitlines() if "Date__(UT)__HR:MN" in line]
    if not header_lines:
        raise EventIndexError("horizons_missing_header", "Horizons CSV header line missing.")
    cols = [col.strip() for col in header_lines[-1].split(",")]
    idx_az = next((i for i, c in enumerate(cols) if c in ("Azi_(a-app)", "Azimuth_(a-app)")), None)
    idx_el = next((i for i, c in enumerate(cols) if c in ("Elev_(a-app)", "Elevation_(a-app)")), None)
    if idx_az is None or idx_el is None:
        raise EventIndexError(
            "horizons_convention_mismatch",
            "Horizons CSV header must include apparent azimuth and elevation columns.",
        )
    idx_mag = next((i for i, c in enumerate(cols) if c == "APmag"), None)
    idx_illu = next((i for i, c in enumerate(cols) if c == "Illu%"), None)

    step_s = _parse_step_seconds(header_block)
    model_match = re.search(r"Target body name:.*?\{source:\s*([^}]+)\}", header_block)
    model = model_match.group(1).strip() if model_match else "unknown"
    eop_match = re.search(r"EOP file\s*:\s*(\S+)", header_block)
    eop_str = eop_match.group(1).strip() if eop_match else None

    rows: dict[datetime, _HorizonsRow] = {}
    missing_rows: list[str] = []
    min_col = max(idx_az, idx_el) + 1
    for fields in csv.reader(io.StringIO(body)):
        if not fields or not any(cell.strip() for cell in fields):
            continue
        if len(fields) < min_col:
            raise EventIndexError("horizons_malformed_row", "Horizons CSV row has fewer columns than header.")
        raw_time = fields[0].strip()
        try:
            dt = datetime.strptime(raw_time, "%Y-%b-%d %H:%M").replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise EventIndexError("horizons_invalid_timestamp", f"Unparseable Horizons timestamp '{raw_time}'.") from exc
        if dt in rows:
            raise EventIndexError("duplicate_timestamp", f"Duplicate Horizons timestamp '{raw_time}'.")
        ts = _format_utc(dt)
        az = _parse_optional_float(fields[idx_az])
        alt = _parse_optional_float(fields[idx_el])
        if az is None or alt is None:
            missing_rows.append(ts)
            continue
        if not (0.0 <= az < 360.0) or not (-90.0 <= alt <= 90.0):
            raise EventIndexError("horizons_angle_out_of_range", f"Angle out of bounds at '{ts}'.")
        mag = _parse_optional_float(fields[idx_mag]) if idx_mag is not None and idx_mag < len(fields) else None
        illu = _parse_optional_float(fields[idx_illu]) if idx_illu is not None and idx_illu < len(fields) else None
        rows[dt] = _HorizonsRow(
            dt=dt,
            valid_utc=ts,
            azimuth_deg=az,
            altitude_deg=alt,
            apparent_mag=mag,
            illumination_pct=illu,
        )

    if not rows:
        raise EventIndexError("horizons_empty_table", "Horizons table contains no valid rows.")

    ordered_dts = sorted(rows.keys())
    v_start = _parse_header_time(
        header_block,
        r"Start time\s*:\s*A\.D\.\s*(\d{4}-[A-Za-z]{3}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?)\s*UT",
    ) or _format_utc(ordered_dts[0])
    v_end = _parse_header_time(
        header_block,
        r"Stop\s+time\s*:\s*A\.D\.\s*(\d{4}-[A-Za-z]{3}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?)\s*UT",
    ) or _format_utc(ordered_dts[-1])
    norm_received = _norm_utc(received_utc, "received_utc")
    digest = hashlib.sha256(raw_bytes).hexdigest() if raw_bytes is not None else None

    return _HorizonsTable(
        target_id=target_id,
        site_id=site_id,
        rows=rows,
        valid_start_utc=v_start,
        valid_end_utc=v_end,
        received_utc=norm_received,
        expires_utc=v_end,
        cadence_seconds=step_s,
        model=model,
        source_version=str(sig["version"]),
        earth_orientation=eop_str,
        content_sha256=digest,
        missing_rows=tuple(missing_rows),
    )


def _contiguous_runs(dts: Sequence[datetime], cadence_seconds: int) -> list[list[datetime]]:
    if not dts:
        return []
    ordered = sorted(dts)
    runs: list[list[datetime]] = [[ordered[0]]]
    for prev_dt, curr_dt in zip(ordered, ordered[1:]):
        if (curr_dt - prev_dt).total_seconds() <= cadence_seconds + _EPS:
            runs[-1].append(curr_dt)
        else:
            runs.append([curr_dt])
    return runs


def _expand_single_sample_span(
    start_dt: datetime,
    end_dt: datetime,
    cadence_seconds: int,
    table_start_dt: datetime,
    table_end_dt: datetime,
) -> tuple[datetime, datetime, bool]:
    """Expand a single-sample cadence hit (start_dt == end_dt) to one cadence bin.

    Expands forward to ``[t, min(t + cadence, table_end)]``. If ``t`` sits at
    the table end so forward expansion cannot produce a positive span, falls
    back backward to ``[max(t - cadence, table_start), t]``. Returns
    ``(span_start, span_end, expanded)`` where ``expanded`` is True only when
    the span was widened beyond a single instant.
    """
    if end_dt > start_dt or cadence_seconds <= 0:
        return start_dt, end_dt, False
    step = timedelta(seconds=cadence_seconds)
    fwd_end = min(start_dt + step, table_end_dt)
    if fwd_end > start_dt:
        return start_dt, fwd_end, True
    bwd_start = max(start_dt - step, table_start_dt)
    if bwd_start < start_dt:
        return bwd_start, start_dt, True
    return start_dt, end_dt, False


def _window_summary(start_dt: datetime, end_dt: datetime, **extra: Any) -> dict[str, Any]:
    s_utc = _format_utc(start_dt)
    e_utc = _format_utc(end_dt)
    s_loc = to_st_johns_display(s_utc)
    e_loc = to_st_johns_display(e_utc)
    return {
        "start_utc": s_utc,
        "end_utc": e_utc,
        "duration_seconds": round((end_dt - start_dt).total_seconds(), 3),
        "start_local": s_loc,
        "end_local": e_loc,
        "crosses_local_midnight": s_loc["local_date"] != e_loc["local_date"],
        **extra,
    }


def _load_horizons_tables(ephemeris_dir: Path) -> dict[tuple[str, str], _HorizonsTable]:
    tables: dict[tuple[str, str], _HorizonsTable] = {}
    for target_id in HORIZONS_TARGETS:
        for site_id in PUBLIC_SITES:
            candidates = sorted(ephemeris_dir.glob(f"horizons-{target_id}-{site_id}-*.json"))
            if not candidates:
                continue
            parsed_candidates: list[tuple[tuple[str, str], _HorizonsTable]] = []
            for path in candidates:
                try:
                    raw = path.read_bytes()
                    doc = json.loads(raw.decode("utf-8"))
                    if not isinstance(doc, Mapping):
                        continue
                    rec_utc = _resolve_received_utc(doc, path)
                    table = parse_horizons_csv_document(
                        doc,
                        site_id=site_id,
                        target_id=target_id,
                        received_utc=rec_utc,
                        raw_bytes=raw,
                    )
                    parsed_candidates.append(((table.received_utc, path.name), table))
                except (OSError, UnicodeDecodeError, ValueError, EventIndexError):
                    continue
            if parsed_candidates:
                parsed_candidates.sort(key=lambda item: item[0])
                tables[(target_id, site_id)] = parsed_candidates[-1][1]
    return tables


def _build_local_horizons_data(
    tables: Mapping[tuple[str, str], _HorizonsTable],
    *,
    provider_id: str,
) -> tuple[list[EventEdition], list[CoverageSpan]]:
    if not tables:
        return [], []

    editions: list[EventEdition] = []
    spans: list[CoverageSpan] = []

    available_sites = sorted({site_id for _tgt, site_id in tables})
    # Determine coverage per category strictly from available tables.
    planet_tables = [t for (tgt, _sid), t in tables.items() if tgt in PLANET_TARGETS]
    sun_moon_tables = [t for (tgt, _sid), t in tables.items() if tgt in ("sun", "moon")]

    if planet_tables:
        p_sites = sorted({t.site_id for t in planet_tables})
        p_start = min(t.valid_start_utc for t in planet_tables)
        p_end = max(t.valid_end_utc for t in planet_tables)
        p_rec = max(t.received_utc for t in planet_tables)
        p_exp = min(t.expires_utc for t in planet_tables)
        spans.append(
            CoverageSpan(
                provider_id=provider_id,
                categories=("planets",),
                start_utc=p_start,
                end_utc=p_end,
                site_ids=tuple(p_sites),
                evidence_kind="retained",
                received_utc=p_rec,
                expires_utc=p_exp,
                note=(
                    "Local 2-week NASA/JPL Horizons planetary cache; computed AIRLESS "
                    "ephemeris with policy expiry at table end."
                ),
            )
        )

    if sun_moon_tables:
        sm_sites = sorted({t.site_id for t in sun_moon_tables})
        sm_start = min(t.valid_start_utc for t in sun_moon_tables)
        sm_end = max(t.valid_end_utc for t in sun_moon_tables)
        sm_rec = max(t.received_utc for t in sun_moon_tables)
        sm_exp = min(t.expires_utc for t in sun_moon_tables)
        spans.append(
            CoverageSpan(
                provider_id=provider_id,
                categories=("moon_dark_sky",),
                start_utc=sm_start,
                end_utc=sm_end,
                site_ids=tuple(sm_sites),
                evidence_kind="retained",
                received_utc=sm_rec,
                expires_utc=sm_exp,
                note=(
                    "Local 2-week NASA/JPL Horizons Sun/Moon cache; computed AIRLESS "
                    "ephemeris with policy expiry at table end."
                ),
            )
        )

    # 1. Per-night planetary visibility windows (alt >= 10 deg during astronomical darkness sun_alt <= -18 deg).
    for target_id in PLANET_TARGETS:
        _naif, display_name = HORIZONS_TARGETS[target_id]
        by_night: dict[str, dict[str, list[_HorizonsRow]]] = {}
        target_tables_by_site: dict[str, _HorizonsTable] = {}
        for site_id in available_sites:
            p_tbl = tables.get((target_id, site_id))
            s_tbl = tables.get(("sun", site_id))
            if p_tbl is None or s_tbl is None:
                continue
            target_tables_by_site[site_id] = p_tbl
            for dt, p_row in sorted(p_tbl.rows.items()):
                s_row = s_tbl.rows.get(dt)
                if s_row is None:
                    continue
                if s_row.altitude_deg <= DARKNESS_SUN_MAX_ALT_DEG and p_row.altitude_deg >= MIN_PLANET_ALTITUDE_DEG:
                    night = _observing_night_date(dt)
                    by_night.setdefault(night, {}).setdefault(site_id, []).append(p_row)

        for night in sorted(by_night):
            site_rows_map = by_night[night]
            site_meta: dict[str, Any] = {}
            tracks: dict[str, tuple[SkyPoint, ...]] = {}
            used_tables: list[_HorizonsTable] = []
            all_dts: list[datetime] = []
            all_window_starts: list[datetime] = []
            all_window_ends: list[datetime] = []
            overall_peak_alt = -91.0
            overall_peak_mag: float | None = None

            for site_id in sorted(site_rows_map):
                rows = sorted(site_rows_map[site_id], key=lambda r: r.dt)
                p_tbl = target_tables_by_site[site_id]
                s_tbl = tables[("sun", site_id)]
                used_tables.extend([p_tbl, s_tbl])
                dts = [r.dt for r in rows]
                all_dts.extend(dts)
                run_cadence_s = max(p_tbl.cadence_seconds, s_tbl.cadence_seconds)
                tbl_start_dt = max(
                    _parse_rfc3339(p_tbl.valid_start_utc, "valid_start_utc"),
                    _parse_rfc3339(s_tbl.valid_start_utc, "valid_start_utc"),
                )
                tbl_end_dt = min(
                    _parse_rfc3339(p_tbl.valid_end_utc, "valid_end_utc"),
                    _parse_rfc3339(s_tbl.valid_end_utc, "valid_end_utc"),
                )
                runs = _contiguous_runs(dts, run_cadence_s)
                windows = []
                for run in runs:
                    run_rows = [p_tbl.rows[dt] for dt in run]
                    peak_r = max(run_rows, key=lambda r: r.altitude_deg)
                    w_start, w_end, win_expanded = _expand_single_sample_span(
                        run[0], run[-1], run_cadence_s, tbl_start_dt, tbl_end_dt
                    )
                    all_window_starts.append(w_start)
                    all_window_ends.append(w_end)
                    windows.append(
                        _window_summary(
                            w_start,
                            w_end,
                            sample_count=len(run),
                            cadence_seconds=run_cadence_s,
                            single_sample_cadence_expanded=win_expanded,
                            peak_utc=peak_r.valid_utc,
                            peak_local=to_st_johns_display(peak_r.valid_utc),
                            peak_altitude_deg=round(peak_r.altitude_deg, 3),
                            peak_azimuth_deg=round(peak_r.azimuth_deg, 3),
                            peak_compass=_compass_label(peak_r.azimuth_deg),
                            apparent_mag=round(peak_r.apparent_mag, 3) if peak_r.apparent_mag is not None else None,
                        )
                    )
                peak = max(rows, key=lambda r: r.altitude_deg)
                if peak.altitude_deg > overall_peak_alt:
                    overall_peak_alt = peak.altitude_deg
                    overall_peak_mag = peak.apparent_mag
                tracks[site_id] = tuple(SkyPoint(r.valid_utc, r.azimuth_deg, r.altitude_deg) for r in rows)
                site_meta[site_id] = {
                    "windows": windows,
                    "peak_utc": peak.valid_utc,
                    "peak_local": to_st_johns_display(peak.valid_utc),
                    "peak_altitude_deg": round(peak.altitude_deg, 3),
                    "peak_azimuth_deg": round(peak.azimuth_deg, 3),
                    "peak_compass": _compass_label(peak.azimuth_deg),
                    "apparent_mag": round(peak.apparent_mag, 3) if peak.apparent_mag is not None else None,
                    "illumination_pct": round(peak.illumination_pct, 3) if peak.illumination_pct is not None else None,
                    "sample_count": len(rows),
                    "missing_row_count": len(p_tbl.missing_rows),
                }

            ev_cadence_s = max(t.cadence_seconds for t in used_tables)
            raw_v_start_dt = min(all_dts)
            raw_v_end_dt = max(all_dts)
            v_start_dt = min(all_window_starts)
            v_end_dt = max(all_window_ends)
            event_single_expanded = (raw_v_start_dt == raw_v_end_dt) and (v_end_dt > v_start_dt)
            v_start = _format_utc(v_start_dt)
            v_end = _format_utc(v_end_dt)
            rec_utc = max(t.received_utc for t in used_tables)
            exp_utc = min(t.expires_utc for t in used_tables)
            models = sorted({t.model for t in target_tables_by_site.values()})
            src_ver = target_tables_by_site[sorted(site_rows_map)[0]].source_version
            mag_label = f", mag {overall_peak_mag:+.2f}" if overall_peak_mag is not None else ""
            editions.append(
                EventEdition(
                    event_id=f"{LOCAL_HORIZONS_PROVIDER_ID}-{target_id}-{night}",
                    title=f"{display_name} ({night} night, peak {overall_peak_alt:.1f} deg{mag_label})",
                    summary=(
                        f"{display_name} reaches >= {MIN_PLANET_ALTITUDE_DEG:.0f} deg during "
                        f"astronomical darkness (Sun <= {DARKNESS_SUN_MAX_ALT_DEG:.0f} deg) "
                        f"over eastern Newfoundland."
                    ),
                    category="planets",
                    provider_id=provider_id,
                    provider_edition="/".join(models),
                    revision=f"{src_ver}/{'+'.join(models)}",
                    revision_seq=1,
                    release_utc=None,
                    received_utc=rec_utc,
                    valid_start_utc=v_start,
                    valid_end_utc=v_end,
                    expires_utc=exp_utc,
                    evidence_kind="retained",
                    target_id=target_id,
                    tags=(target_id, "planets", "horizons", "retained", night),
                    site_ids=tuple(sorted(site_rows_map)),
                    attribution="NASA/JPL Horizons",
                    attribution_note=(
                        "Computed topocentric AIRLESS ephemeris from local 2-week Horizons cache; "
                        f"policy expiry at table end ({exp_utc}). "
                        "Not a weather forecast or trip-success probability."
                    ),
                    sky_tracks=tracks,
                    metadata={
                        "adapter_version": LOCAL_EPHEMERIS_VERSION,
                        "display_timezone": DISPLAY_TIMEZONE,
                        "night_date": night,
                        "convention": FRAME,
                        "darkness_sun_max_alt_deg": DARKNESS_SUN_MAX_ALT_DEG,
                        "min_altitude_deg": MIN_PLANET_ALTITUDE_DEG,
                        "peak_altitude_deg": round(overall_peak_alt, 3),
                        "apparent_mag": round(overall_peak_mag, 3) if overall_peak_mag is not None else None,
                        "sites": site_meta,
                        "source_digests": {
                            sid: target_tables_by_site[sid].content_sha256 for sid in sorted(site_rows_map)
                        },
                        "cadence_seconds": ev_cadence_s,
                        "single_sample_cadence_expanded": event_single_expanded,
                        "interpolation_across_gaps": False,
                        "probability_claim_status": "none",
                    },
                )
            )

    # 2. Per-night astronomical darkness, moonless dark-sky sub-windows & Moon phase metadata.
    dark_by_night: dict[str, dict[str, list[datetime]]] = {}
    for site_id in available_sites:
        s_tbl = tables.get(("sun", site_id))
        if s_tbl is None:
            continue
        for dt, s_row in sorted(s_tbl.rows.items()):
            if s_row.altitude_deg <= DARKNESS_SUN_MAX_ALT_DEG:
                night = _observing_night_date(dt)
                dark_by_night.setdefault(night, {}).setdefault(site_id, []).append(dt)

    for night in sorted(dark_by_night):
        site_dts_map = dark_by_night[night]
        site_meta = {}
        tracks = {}
        moon_bearings_by_site: dict[str, list[dict[str, Any]]] = {}
        used_tables = []
        all_dts = []
        all_dark_starts: list[datetime] = []
        all_dark_ends: list[datetime] = []
        any_full_moon = False
        max_illu_overall: float | None = None
        any_moonless = False

        for site_id in sorted(site_dts_map):
            s_tbl = tables[("sun", site_id)]
            m_tbl = tables.get(("moon", site_id))
            used_tables.append(s_tbl)
            if m_tbl is not None:
                used_tables.append(m_tbl)
            dark_dts = sorted(site_dts_map[site_id])
            all_dts.extend(dark_dts)
            cadence_s = max(s_tbl.cadence_seconds, m_tbl.cadence_seconds if m_tbl else s_tbl.cadence_seconds)
            tbl_start_dt = _parse_rfc3339(s_tbl.valid_start_utc, "valid_start_utc")
            tbl_end_dt = _parse_rfc3339(s_tbl.valid_end_utc, "valid_end_utc")
            if m_tbl is not None:
                tbl_start_dt = max(tbl_start_dt, _parse_rfc3339(m_tbl.valid_start_utc, "valid_start_utc"))
                tbl_end_dt = min(tbl_end_dt, _parse_rfc3339(m_tbl.valid_end_utc, "valid_end_utc"))
            dark_windows = []
            for run in _contiguous_runs(dark_dts, cadence_s):
                w_start, w_end, win_expanded = _expand_single_sample_span(
                    run[0], run[-1], cadence_s, tbl_start_dt, tbl_end_dt
                )
                all_dark_starts.append(w_start)
                all_dark_ends.append(w_end)
                dark_windows.append(
                    _window_summary(
                        w_start,
                        w_end,
                        sample_count=len(run),
                        cadence_seconds=cadence_s,
                        single_sample_cadence_expanded=win_expanded,
                    )
                )

            # Sky target for dark-sky observing is overhead zenith (90 deg alt, 0 deg az)
            # at each astronomical-darkness sample so terrain horizon evaluation reflects
            # overhead sky visibility rather than flagging a below-horizon Moon as obstructed.
            tracks[site_id] = tuple(SkyPoint(_format_utc(dt), 0.0, 90.0) for dt in dark_dts)

            moonless_dts: list[datetime] = []
            moonlit_dts: list[datetime] = []
            illu_rows: list[_HorizonsRow] = []
            moon_bearings: list[dict[str, Any]] = []
            if m_tbl is not None:
                for dt in dark_dts:
                    m_row = m_tbl.rows.get(dt)
                    if m_row is None:
                        continue
                    moon_bearings.append({
                        "valid_utc": m_row.valid_utc,
                        "local": to_st_johns_display(m_row.valid_utc),
                        "azimuth_deg": round(m_row.azimuth_deg, 3),
                        "compass": _compass_label(m_row.azimuth_deg),
                        "altitude_deg": round(m_row.altitude_deg, 3),
                        "illumination_pct": (
                            round(m_row.illumination_pct, 3) if m_row.illumination_pct is not None else None
                        ),
                    })
                    if m_row.illumination_pct is not None:
                        illu_rows.append(m_row)
                    if m_row.altitude_deg < 0.0:
                        moonless_dts.append(dt)
                    else:
                        moonlit_dts.append(dt)
                moon_bearings_by_site[site_id] = moon_bearings

            moonless_windows = []
            for run in _contiguous_runs(moonless_dts, cadence_s):
                w_start, w_end, win_expanded = _expand_single_sample_span(
                    run[0], run[-1], cadence_s, tbl_start_dt, tbl_end_dt
                )
                moonless_windows.append(
                    _window_summary(
                        w_start,
                        w_end,
                        sample_count=len(run),
                        cadence_seconds=cadence_s,
                        single_sample_cadence_expanded=win_expanded,
                        window_kind="moonless_astronomical_darkness",
                    )
                )
            moonlit_windows = []
            for run in _contiguous_runs(moonlit_dts, cadence_s):
                w_start, w_end, win_expanded = _expand_single_sample_span(
                    run[0], run[-1], cadence_s, tbl_start_dt, tbl_end_dt
                )
                moonlit_windows.append(
                    _window_summary(
                        w_start,
                        w_end,
                        sample_count=len(run),
                        cadence_seconds=cadence_s,
                        single_sample_cadence_expanded=win_expanded,
                        window_kind="moonlit_astronomical_darkness",
                    )
                )
            if moonless_windows:
                any_moonless = True

            moon_meta: dict[str, Any]
            if illu_rows:
                peak_illu = max(illu_rows, key=lambda r: r.illumination_pct or -1.0)
                min_illu = min(illu_rows, key=lambda r: r.illumination_pct or 101.0)
                is_full = (peak_illu.illumination_pct or 0.0) >= FULL_MOON_ILLUMINATION_PCT
                if is_full:
                    any_full_moon = True
                if max_illu_overall is None or (peak_illu.illumination_pct or 0.0) > max_illu_overall:
                    max_illu_overall = peak_illu.illumination_pct
                moon_meta = {
                    "status": "available",
                    "min_illumination_pct": round(min_illu.illumination_pct, 3),
                    "max_illumination_pct": round(peak_illu.illumination_pct, 3),
                    "peak_illumination_utc": peak_illu.valid_utc,
                    "peak_illumination_local": to_st_johns_display(peak_illu.valid_utc),
                    "is_full_moon_night": is_full,
                }
            else:
                moon_meta = {"status": "unavailable", "is_full_moon_night": None}

            site_meta[site_id] = {
                "astronomical_dark_windows": dark_windows,
                "moonless_dark_windows": moonless_windows,
                "moonlit_dark_windows": moonlit_windows,
                "moon_illumination": moon_meta,
                "dark_sample_count": len(dark_dts),
                "moonless_sample_count": len(moonless_dts),
                "missing_sun_rows": len(s_tbl.missing_rows),
                "missing_moon_rows": len(m_tbl.missing_rows) if m_tbl is not None else None,
            }

        ev_cadence_s = max(t.cadence_seconds for t in used_tables)
        raw_v_start_dt = min(all_dts)
        raw_v_end_dt = max(all_dts)
        v_start_dt = min(all_dark_starts)
        v_end_dt = max(all_dark_ends)
        event_single_expanded = (raw_v_start_dt == raw_v_end_dt) and (v_end_dt > v_start_dt)
        v_start = _format_utc(v_start_dt)
        v_end = _format_utc(v_end_dt)
        rec_utc = max(t.received_utc for t in used_tables)
        exp_utc = min(t.expires_utc for t in used_tables)
        models = sorted({t.model for t in used_tables})
        src_ver = used_tables[0].source_version
        if any_full_moon:
            phase_tag = f"Full Moon ({max_illu_overall:.1f}%)"
        elif max_illu_overall is not None:
            phase_tag = f"Moon max {max_illu_overall:.1f}%"
        else:
            phase_tag = "Moon data unavailable"
        moonless_tag = "moonless window" if any_moonless else "no moonless window"
        editions.append(
            EventEdition(
                event_id=f"{LOCAL_HORIZONS_PROVIDER_ID}-dark-sky-{night}",
                title=f"Dark-sky & Moon ({night} night — {phase_tag}, {moonless_tag})",
                summary=(
                    f"Astronomical darkness (Sun <= {DARKNESS_SUN_MAX_ALT_DEG:.0f} deg) "
                    f"intersected with Moon altitude and illumination from local Horizons cache."
                ),
                category="moon_dark_sky",
                provider_id=provider_id,
                provider_edition="/".join(models),
                revision=f"{src_ver}/{'+'.join(models)}",
                revision_seq=1,
                release_utc=None,
                received_utc=rec_utc,
                valid_start_utc=v_start,
                valid_end_utc=v_end,
                expires_utc=exp_utc,
                evidence_kind="retained",
                target_id="dark-sky",
                tags=("dark-sky", "moon", "moon_dark_sky", "horizons", "retained", night)
                + (("full-moon",) if any_full_moon else ())
                + (("moonless",) if any_moonless else ()),
                site_ids=tuple(sorted(site_dts_map)),
                attribution="NASA/JPL Horizons",
                attribution_note=(
                    "Computed topocentric AIRLESS ephemeris from local 2-week Horizons cache; "
                    f"policy expiry at table end ({exp_utc}). "
                    "Not a weather forecast or trip-success probability."
                ),
                sky_tracks=tracks,
                metadata={
                    "adapter_version": LOCAL_EPHEMERIS_VERSION,
                    "display_timezone": DISPLAY_TIMEZONE,
                    "night_date": night,
                    "convention": FRAME,
                    "darkness_sun_max_alt_deg": DARKNESS_SUN_MAX_ALT_DEG,
                    "has_moonless_window": any_moonless,
                    "is_full_moon_night": any_full_moon,
                    "max_moon_illumination_pct": (
                        round(max_illu_overall, 3) if max_illu_overall is not None else None
                    ),
                    "sites": site_meta,
                    "moon_bearings_by_site": moon_bearings_by_site,
                    "sky_target_kind": "overhead_zenith",
                    "cadence_seconds": ev_cadence_s,
                    "single_sample_cadence_expanded": event_single_expanded,
                    "interpolation_across_gaps": False,
                    "probability_claim_status": "none",
                },
            )
        )

    return editions, spans


class LocalHorizonsAdapter:
    """Read-only EventAdapter exposing local 2-week Horizons planets & dark-sky windows."""

    categories = ("planets", "moon_dark_sky")
    evidence_kind = "retained"

    def __init__(
        self,
        ephemeris_dir: Path,
        *,
        provider_id: str = LOCAL_HORIZONS_PROVIDER_ID,
    ) -> None:
        self.provider_id = provider_id
        self.ephemeris_dir = Path(ephemeris_dir)
        tables = _load_horizons_tables(self.ephemeris_dir)
        self._editions, self._coverage = _build_local_horizons_data(tables, provider_id=provider_id)

    @property
    def has_data(self) -> bool:
        return bool(self._editions)

    def coverage(self) -> Sequence[CoverageSpan]:
        return list(self._coverage)

    def editions(
        self,
        *,
        start_utc: str,
        end_utc: str,
        decision_cutoff_utc: str,
        site_ids: tuple[str, ...],
        plan_kind: str,
        as_of_utc: str,
    ) -> Sequence[EventEdition]:
        return list(self._editions)


def _load_local_ovation_record(
    path: Path,
    *,
    provider_id: str,
) -> tuple[EventEdition, CoverageSpan] | None:
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(doc, Mapping):
        return None

    obs_raw = doc.get("Observation Time")
    fcst_raw = doc.get("Forecast Time")
    coords_raw = doc.get("coordinates")
    if type(obs_raw) is not str or type(fcst_raw) is not str or not isinstance(coords_raw, list):
        return None
    try:
        obs_utc = _norm_utc(obs_raw, "Observation Time")
        fcst_utc = _norm_utc(fcst_raw, "Forecast Time")
        obs_dt = _parse_rfc3339(obs_utc, "Observation Time")
        fcst_dt = _parse_rfc3339(fcst_utc, "Forecast Time")
    except EventIndexError:
        return None
    if fcst_dt < obs_dt:
        return None

    received_utc = _resolve_received_utc(doc, path)
    expires_utc = _format_utc(fcst_dt + timedelta(minutes=OVATION_EXPIRY_TTL_MINUTES))

    # Build lookup map without ever retaining raw coordinates in output metadata.
    grid: dict[tuple[int, int], float] = {}
    for entry in coords_raw:
        if not isinstance(entry, (list, tuple)) or len(entry) != 3:
            continue
        lon_v, lat_v, prob_v = entry
        if (
            type(lon_v) is bool
            or type(lat_v) is bool
            or type(prob_v) is bool
            or type(lon_v) not in (int, float)
            or type(lat_v) not in (int, float)
            or type(prob_v) not in (int, float)
        ):
            continue
        if not (math.isfinite(lon_v) and math.isfinite(lat_v) and math.isfinite(prob_v)):
            continue
        lon_i = int(round(lon_v)) % 360
        lat_i = int(round(lat_v))
        if -90 <= lat_i <= 90:
            grid[(lon_i, lat_i)] = prob_v

    if not grid:
        return None

    site_meta: dict[str, Any] = {}
    sky_tracks: dict[str, tuple[SkyPoint, ...]] = {}
    for site_id in sorted(PUBLIC_SITES):
        site = PUBLIC_SITES[site_id]
        site_lon_i = int(round(site.longitude_deg % 360.0)) % 360
        site_lat_i = int(round(site.latitude_deg))
        raw_overhead = grid.get((site_lon_i, site_lat_i))
        overhead = ovation_reading_from_raw(
            site_id,
            raw_overhead,
            cell_latitude_deg=float(site_lat_i) if raw_overhead is not None else None,
            cell_native_longitude_deg=float(site_lon_i) if raw_overhead is not None else None,
        )

        # Northern-sky horizon band (52-57 N within +/-7 deg longitude of site).
        north_candidates: list[tuple[float, int, int]] = []
        for lat_i in range(OVATION_NORTH_LAT_MIN, OVATION_NORTH_LAT_MAX + 1):
            for dl in range(-OVATION_NORTH_LON_HALF_WIDTH_DEG, OVATION_NORTH_LON_HALF_WIDTH_DEG + 1):
                lon_i = (site_lon_i + dl) % 360
                val = grid.get((lon_i, lat_i))
                if val is not None and 0.0 <= val <= 100.0:
                    north_candidates.append((val, lat_i, lon_i))

        if north_candidates:
            max_val, max_lat, max_lon = max(
                north_candidates,
                key=lambda item: (
                    item[0],
                    -abs(_signed_angle_diff(float(item[2]), float(site_lon_i))),
                    -item[1],
                ),
            )
            north_reading = ovation_reading_from_raw(
                site_id,
                max_val,
                cell_latitude_deg=float(max_lat),
                cell_native_longitude_deg=float(max_lon),
            )
            sectors = compute_viewing_sectors(
                site,
                float(max_lat),
                float(max_lon),
                heights_km=EMISSION_HEIGHTS_KM,
            )
            if sectors and sectors[0]["azimuth_deg"] is not None:
                sky_tracks[site_id] = (
                    SkyPoint(fcst_utc, float(sectors[0]["azimuth_deg"]) % 360.0, float(sectors[0]["altitude_deg"])),
                )
        else:
            north_reading = ovation_reading_from_raw(site_id, None, reason="missing_northern_sky_cells")
            sectors = []

        site_meta[site_id] = {
            "overhead": overhead.to_dict(),
            "northern_sky_52_57n": {
                **north_reading.to_dict(),
                "latitude_band_deg": [OVATION_NORTH_LAT_MIN, OVATION_NORTH_LAT_MAX],
                "viewing_sectors": sectors,
            },
            "probability_claim_status": OVATION_PROBABILITY_CLAIM_STATUS,
            "observing_outcomes": {"visual": "unknown", "camera": "unknown", "telescope": "unknown"},
        }

    # Include compact label summary; never leak coordinates.
    sj_over = site_meta["st-johns"]["overhead"]["ovation_probability_pct"]
    sj_north = site_meta["st-johns"]["northern_sky_52_57n"]["ovation_probability_pct"]
    tag = obs_dt.strftime("%Y%m%dT%H%MZ")
    edition_id = f"ovation-{tag}"
    attribution_note = (
        f"{OVATION_PROVIDER_METRIC_MEANING} "
        f"Policy expiry TTL: Forecast Time + {OVATION_EXPIRY_TTL_MINUTES} min ({expires_utc})."
    )
    edition = EventEdition(
        event_id=f"{provider_id}-{tag}",
        title=(
            f"NOAA SWPC OVATION aurora snapshot (St. John's {sj_over}% overhead, "
            f"{sj_north}% N sky 52-57N)"
        ),
        summary=(
            f"OVATION model grid observed {obs_utc}, forecast target {fcst_utc} "
            f"({to_st_johns_display(fcst_utc)['iso']})."
        ),
        category="aurora",
        provider_id=provider_id,
        provider_edition=edition_id,
        revision=tag,
        revision_seq=1,
        release_utc=None,
        received_utc=received_utc,
        valid_start_utc=obs_utc,
        valid_end_utc=fcst_utc,
        expires_utc=expires_utc,
        evidence_kind="retained",
        target_id="aurora-oval",
        tags=("aurora", "ovation", "swpc", "retained"),
        site_ids=tuple(sorted(PUBLIC_SITES)),
        attribution=NOAA_ATTRIBUTION,
        attribution_note=attribution_note,
        sky_tracks=sky_tracks,
        metadata={
            "adapter_version": LOCAL_EPHEMERIS_VERSION,
            "display_timezone": DISPLAY_TIMEZONE,
            "observation_utc": obs_utc,
            "observation_local": to_st_johns_display(obs_utc),
            "forecast_target_utc": fcst_utc,
            "forecast_target_local": to_st_johns_display(fcst_utc),
            "cadence_minutes": OVATION_CADENCE_MINUTES,
            "expiry_ttl_minutes": OVATION_EXPIRY_TTL_MINUTES,
            "driver_mode": "unknown",
            "quality": None,
            "provider_metric": OVATION_PROVIDER_METRIC,
            "provider_metric_meaning": OVATION_PROVIDER_METRIC_MEANING,
            "probability_claim_status": OVATION_PROBABILITY_CLAIM_STATUS,
            "sites": site_meta,
            "northern_sky_band_deg": [OVATION_NORTH_LAT_MIN, OVATION_NORTH_LAT_MAX],
        },
    )
    span = CoverageSpan(
        provider_id=provider_id,
        categories=("aurora",),
        start_utc=obs_utc,
        end_utc=fcst_utc,
        site_ids=tuple(sorted(PUBLIC_SITES)),
        evidence_kind="retained",
        received_utc=received_utc,
        expires_utc=expires_utc,
        note=(
            "Local NOAA SWPC OVATION snapshot; policy expiry TTL "
            f"Forecast Time + {OVATION_EXPIRY_TTL_MINUTES} min."
        ),
    )
    return edition, span


class LocalOvationAdapter:
    """Read-only EventAdapter exposing a local ``swpc-ovation-live.json`` snapshot."""

    categories = ("aurora",)
    evidence_kind = "retained"

    def __init__(
        self,
        ephemeris_dir: Path,
        *,
        provider_id: str = LOCAL_OVATION_PROVIDER_ID,
    ) -> None:
        self.provider_id = provider_id
        self.ephemeris_dir = Path(ephemeris_dir)
        loaded = _load_local_ovation_record(self.ephemeris_dir / _OVATION_FILENAME, provider_id=provider_id)
        if loaded is None:
            self._editions: list[EventEdition] = []
            self._coverage: list[CoverageSpan] = []
        else:
            ed, span = loaded
            self._editions = [ed]
            self._coverage = [span]

    @property
    def has_data(self) -> bool:
        return bool(self._editions)

    def coverage(self) -> Sequence[CoverageSpan]:
        return list(self._coverage)

    def editions(
        self,
        *,
        start_utc: str,
        end_utc: str,
        decision_cutoff_utc: str,
        site_ids: tuple[str, ...],
        plan_kind: str,
        as_of_utc: str,
    ) -> Sequence[EventEdition]:
        return list(self._editions)


def load_local_ephemeris_adapters(
    *,
    ephemeris_dir: str | Path | None = None,
) -> list[LocalHorizonsAdapter | LocalOvationAdapter]:
    """Load available read-only local-state Horizons & OVATION adapters (zero network)."""
    resolved = resolve_local_ephemeris_dir(ephemeris_dir)
    if resolved is None:
        return []
    adapters: list[LocalHorizonsAdapter | LocalOvationAdapter] = []
    horizons = LocalHorizonsAdapter(resolved)
    if horizons.has_data:
        adapters.append(horizons)
    ovation = LocalOvationAdapter(resolved)
    if ovation.has_data:
        adapters.append(ovation)
    return adapters
