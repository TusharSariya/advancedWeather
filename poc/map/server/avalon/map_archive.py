"""Read-only Avalon map frames, timeline and point profiles from the NL archive (#963).

The sources come from the source registry. Catalogues are opened ``mode=ro``
*without* ``immutable=1``: the map reads while a refresh writes, and only a
normal read-only connection sees a consistent snapshot then. Every row goes
through ``NLArchive``'s digest and blob checks. A failure is reported as
unavailable with a reason; it is never turned into a value.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import re
import sqlite3
import threading

import numpy as np

from .nl_archive import (
    _GRID_SELECT_COLS,
    CATALOGS_DIRNAME,
    LEGACY_CATALOG_NAME,
    NLArchive,
    NLArchiveError,
    _EmptyReadProxy,
    archive_exists,
    resolve_archive_dir,
)
from .source_registry import DEFAULT_REGISTRY, FORECAST_KINDS

# Map layer field -> archive field, and the multiplier for each accepted unit.
_PERCENT = {"%": 1.0, "1": 100.0}
FIELDS = {
    "cloud": ("total_cloud_cover", "Total cloud", _PERCENT, "%"),
    "low": ("low_cloud_cover", "Low cloud", _PERCENT, "%"),
    "mid": ("medium_cloud_cover", "Middle cloud", _PERCENT, "%"),
    "high": ("high_cloud_cover", "High cloud", _PERCENT, "%"),
    "temperature": ("temperature_2m", "Temperature", {"K": 1.0}, "K"),
    "humidity": ("relative_humidity_2m", "Humidity", {"%": 1.0}, "%"),
    "wind": ("wind_speed_10m", "Wind", {"m s**-1": 1.0, "m/s": 1.0}, "m/s"),
}
# The two ids the page already used before the registry drove the menu.
_MAP_IDS = {"eccc-hrdps": "hr", "weathernext-3": "wn"}
_WN3 = "weathernext-3"
_SITES = {"stjohns": (47.56, -52.71), "whitbourne": (47.42, -53.55)}
# Grids above this size are cropped to the Avalon area before drawing.
_MAX_CELLS = 6000
_CROP = (46.55, 48.25, -54.45, -52.55)  # south, north, west, east
_PAST_HOURS = 48
_MAX_PROFILE_HOURS = 31 * 24
_AVERAGE = re.compile(r"(\d+)-(\d+) (hour|day) ave")
_READ_ERRORS = (NLArchiveError, sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError)


class _Unavailable(Exception):
    pass


class _Reader(NLArchive):
    """``NLArchive`` that reads alongside a writer. Writes stay refused."""

    @contextmanager
    def _read_conn(self, source=None):
        if self.layout != "legacy" and source is None:
            raise ValueError("The map reader reads one source at a time.")
        path = self.db_path if self.layout == "legacy" else self._source_db_path(source)
        if not path.is_file():
            yield _EmptyReadProxy()
            return
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5.0)
        try:
            yield db
        finally:
            db.close()


def _utc(text):
    value = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Timezone required")
    return value.astimezone(timezone.utc)


def _z(value):
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _number(value):
    return round(float(value), 4) if math.isfinite(value) else None


class _Cache(OrderedDict):
    def __init__(self, limit):
        super().__init__()
        self.limit = limit
        self.lock = threading.Lock()

    def lookup(self, key):
        with self.lock:
            if key in self:
                self.move_to_end(key)
                return self[key]
        return None

    def store(self, key, value):
        with self.lock:
            self[key] = value
            self.move_to_end(key)
            while len(self) > self.limit:
                self.popitem(last=False)
        return value


class MapArchive:
    """Map views of the archive's forecast sources."""

    def __init__(self, archive_dir=None, *, registry=None, now_fn=None):
        self.archive_dir = resolve_archive_dir(archive_dir)
        self.registry = registry if registry is not None else DEFAULT_REGISTRY
        self._now = now_fn or (lambda: datetime.now(timezone.utc))
        self.sources = {}
        for definition in self.registry:
            if definition.kind not in FORECAST_KINDS:
                continue
            source = definition.archive_sources[0]
            model = _MAP_IDS.get(source) or definition.backfill_id or definition.id
            self.sources[model] = definition
        self._indexes = _Cache(64)
        self._slices = _Cache(1500)
        self._grids = _Cache(16)
        self._shapes = _Cache(64)
        self._archive_lock = threading.Lock()
        self._archive_state = None

    # -- files -------------------------------------------------------------

    def _catalog(self, source):
        legacy = self.archive_dir / LEGACY_CATALOG_NAME
        own = self.archive_dir / CATALOGS_DIRNAME / f"{source}.sqlite"
        return own if own.is_file() or not legacy.is_file() else legacy

    def _signature(self, source):
        path = self._catalog(source)
        parts = [path.name]
        for candidate in (path, path.with_name(path.name + "-wal")):
            try:
                stat = candidate.stat()
            except OSError:
                parts.append(None)
                continue
            # An empty WAL holds nothing; its appearance is not a change.
            parts.append((stat.st_ino, stat.st_size, stat.st_mtime_ns) if stat.st_size else None)
        return tuple(parts)

    def revision(self):
        """Changes whenever a forecast source's catalogue changes."""
        state = [self._signature(d.archive_sources[0]) for d in self.sources.values()]
        return hashlib.sha256(repr(state).encode()).hexdigest()[:16]

    def _archive(self):
        if not archive_exists(self.archive_dir):
            raise _Unavailable("No local archive yet.")
        state = ((self.archive_dir / CATALOGS_DIRNAME).is_dir(),
                 (self.archive_dir / LEGACY_CATALOG_NAME).is_file())
        with self._archive_lock:
            if self._archive_state is None or self._archive_state[0] != state:
                self._archive_state = state, _Reader(self.archive_dir, read_only=True)
            return self._archive_state[1]

    # -- index -------------------------------------------------------------

    def _fields(self, source):
        """``{archive field: (last valid, newest run)}`` for one source."""
        signature = self._signature(source)
        key = ("fields", source)
        cached = self._indexes.lookup(key)
        if cached and cached[0] == signature:
            return cached[1]
        with self._archive()._read_conn(source) as db:
            rows = db.execute(
                "SELECT field, MAX(valid_utc), MAX(run_utc) FROM grid_slices WHERE source=? GROUP BY field",
                (source,),
            ).fetchall()
        found = {name: (last, run) for name, last, run in rows}
        self._indexes.store(key, (signature, found))
        return found

    def _runs(self, source, field):
        """Runs newest first: ``(run, [valid], {valid: row})``."""
        signature = self._signature(source)
        key = (source, field)
        cached = self._indexes.lookup(key)
        if cached and cached[0] == signature:
            return cached[1]
        with self._archive()._read_conn(source) as db:
            rows = db.execute(
                """
                SELECT slice_id, run_utc, revision, release_utc, received_utc, valid_utc,
                       record_sha256, blob_relpath,
                       CASE WHEN json_valid(extra_meta_json)
                            THEN json_extract(extra_meta_json, '$.idx_descriptor') END,
                       CASE WHEN json_valid(extra_meta_json)
                            THEN json_extract(extra_meta_json, '$.is_all_nan') END
                FROM grid_slices WHERE source=? AND field=?
                """,
                (source, field),
            ).fetchall()
        best = {}
        for row in rows:
            if row[9]:  # flagged by the ingestor: no cell has a value
                continue
            slot = (row[1], row[5])
            order = (row[1], row[2], row[3], row[4], row[0])
            if slot not in best or order > best[slot][0]:
                best[slot] = order, row
        grouped = {}
        for (run, valid), (_, row) in best.items():
            average = _AVERAGE.search(row[8] or "")
            hours = 0
            if average:
                hours = (int(average[2]) - int(average[1])) * (24 if average[3] == "day" else 1)
            grouped.setdefault(run, {})[_utc(valid)] = (row[0], row[6], row[7], hours)
        runs = [(run, sorted(steps), steps) for run, steps in sorted(grouped.items(), reverse=True)]
        self._indexes.store(key, (signature, runs))
        return runs

    @staticmethod
    def _step(times, steps, asked):
        """The valid time to show for ``asked`` in one run, or ``None``. Never interpolates."""
        place = bisect_left(times, asked)
        # An average stands for its whole window and nothing outside it.
        if place < len(times):
            valid = times[place]
            hours = steps[valid][3]
            if valid == asked or (hours and valid - timedelta(hours=hours) < asked):
                return valid
        if not 0 < place < len(times):
            return None
        near = place - 1 if asked - times[place - 1] <= times[place] - asked else place
        if steps[times[near]][3]:
            return None
        spacing = min(abs(times[near] - times[other])
                      for other in (near - 1, near + 1) if 0 <= other < len(times))
        return times[near] if abs(asked - times[near]) <= spacing / 2 else None

    def _select(self, runs, asked, label):
        for run, times, steps in runs:
            valid = self._step(times, steps, asked)
            if valid is not None:
                return run, valid, steps[valid]
        if not runs:
            raise _Unavailable(f"The archive has no {label} data.")
        first = min(times[0] for _, times, _ in runs)
        last = max(times[-1] for _, times, _ in runs)
        if asked > last:
            raise _Unavailable(f"Past the last {label} step, {_z(last)}.")
        if asked < first:
            raise _Unavailable(f"Before the first {label} step, {_z(first)}.")
        raise _Unavailable(f"No {label} step at or near this time.")

    # -- slices and geometry -----------------------------------------------

    def _geometry(self, archive, record, meta, shape):
        """Return ``(grid_version, crop window)`` and cache the drawn cells."""
        entity = record.extra_meta.get("grid_geometry_entity_id")
        external = "lat_axis" not in meta and "lat_grid" not in meta
        source_key = entity if external else json.dumps(
            [meta.get("lat_axis"), meta.get("lon_axis"), meta.get("lat_grid"), meta.get("lon_grid")])
        key = (record.source, shape, hashlib.sha256(str(source_key).encode()).hexdigest())
        known = self._shapes.lookup(key)
        if known and self._grids.lookup(known[0]) is not None:
            return known
        if external:
            found = archive.query_json_as_of(
                record.source, "hrdps_grid_geometry", entity, "1970-01-01T00:00:00Z", "2100-01-01T00:00:00Z",
                # Fixed coordinates, shared across runs, not forecast content: no availability test.
                decision_cutoff_utc="9999-12-31T00:00:00Z", mode="any", latest_per_valid=False,
            ) if entity else []
            if not found:
                raise _Unavailable("The stored grid geometry is missing.")
            meta = found[-1].data
        if "lat_axis" in meta:
            lon, lat = np.meshgrid(np.asarray(meta["lon_axis"], float), np.asarray(meta["lat_axis"], float))
        else:
            lat, lon = np.asarray(meta["lat_grid"], float), np.asarray(meta["lon_grid"], float)
        lon = np.where(lon > 180, lon - 360, lon)
        if lat.shape != shape or lon.shape != shape or min(shape) < 2:
            raise _Unavailable("The stored grid does not match its values.")
        rows, cols = slice(0, shape[0]), slice(0, shape[1])
        if lat.size > _MAX_CELLS:
            south, north, west, east = _CROP
            inside = np.nonzero((lat >= south) & (lat <= north) & (lon >= west) & (lon <= east))
            if not inside[0].size:
                raise _Unavailable("The stored grid does not cover the Avalon.")
            rows = slice(int(inside[0].min()), int(inside[0].max()) + 1)
            cols = slice(int(inside[1].min()), int(inside[1].max()) + 1)

        def corners(centres):
            padded = np.pad(centres, 1, mode="reflect", reflect_type="odd")
            return (padded[:-1, :-1] + padded[:-1, 1:] + padded[1:, :-1] + padded[1:, 1:]) / 4

        corner_lat, corner_lon = corners(lat), corners(lon)
        cells = []
        for r in range(rows.start, rows.stop):
            for c in range(cols.start, cols.stop):
                cells.append(dict(
                    index=r * shape[1] + c, lon=round(float(lon[r, c]), 5), lat=round(float(lat[r, c]), 5),
                    corners=[[round(float(corner_lon[i, j]), 5), round(float(corner_lat[i, j]), 5)]
                             for i, j in ((r, c), (r, c + 1), (r + 1, c + 1), (r + 1, c))]))
        version = "archive-" + hashlib.sha256(json.dumps(cells).encode()).hexdigest()[:20]
        positions = {cell["index"]: i for i, cell in enumerate(cells)}
        sites = {}
        limit = max(float(np.abs(np.diff(lat, axis=0)).max()), float(np.abs(np.diff(lon, axis=1)).max()))
        for name, (site_lat, site_lon) in _SITES.items():
            scale = math.cos(math.radians(site_lat))
            distance = np.hypot(lat - site_lat, (lon - site_lon) * scale)
            r, c = np.unravel_index(int(np.argmin(distance)), shape)
            index = int(r) * shape[1] + int(c)
            if distance[r, c] <= limit and index in positions:
                sites[name] = index
        self._grids.store(version, dict(gridVersion=version, cells=cells, sites=sites, positions=positions))
        return self._shapes.store(key, (version, (rows, cols)))

    def grid(self, version):
        grid = self._grids.lookup(version)
        return None if grid is None else dict(gridVersion=version, cells=grid["cells"])

    def _slice(self, source, field, row):
        """Member mean on the drawn cells of one stored slice, verified."""
        slice_id, record_sha, blob_relpath, _ = row
        try:
            stat = (self.archive_dir / blob_relpath).stat()
        except OSError:
            raise _Unavailable("Stored file failed its integrity check: a blob is missing.") from None
        # The stat makes a changed file on disk be verified again.
        key = (source, field, slice_id, record_sha, stat.st_mtime_ns, stat.st_size, stat.st_ino)
        cached = self._slices.lookup(key)
        if cached is not None and self._grids.lookup(cached["gridVersion"]) is not None:
            return cached
        archive = self._archive()
        with archive._read_conn(source) as db:
            full = db.execute(
                f"SELECT {_GRID_SELECT_COLS} FROM grid_slices WHERE slice_id=? AND source=?",
                (slice_id, source),
            ).fetchone()
        if full is None:
            raise _Unavailable("The stored record is gone; try again.")
        record, meta = archive._row_to_grid_record(full, now_dt=self._now(), include_array=True)
        array = np.asarray(record.array, dtype=np.float64)
        if array.ndim not in (2, 3):
            raise _Unavailable("The stored array has an unsupported shape.")
        version, window = self._geometry(archive, record, meta, array.shape[-2:])
        cropped = array[..., window[0], window[1]]
        members = None
        if cropped.ndim == 3:
            finite = np.isfinite(cropped)
            count = finite.sum(axis=0)
            total = np.where(finite, cropped, 0).sum(axis=0)
            values = np.divide(total, count, out=np.full(count.shape, np.nan), where=count > 0)
            present = count[count > 0]
            members = (int(present.min()), int(present.max())) if present.size else (0, 0)
        else:
            values = np.where(np.isfinite(cropped), cropped, np.nan)
        return self._slices.store(key, dict(
            values=values.ravel(), members=members, gridVersion=version, units=record.units,
            run=record.run_utc, stepValid=record.valid_utc, release=record.release_utc,
            receipt=record.received_utc, expiresUtc=record.expires_utc,
            attribution=record.provider_attribution, licence=record.licence))

    # -- answers -----------------------------------------------------------

    def _resolve(self, model, field):
        definition = self.sources.get(model)
        if definition is None or field not in FIELDS:
            raise _Unavailable("Unknown source or field.")
        source = definition.archive_sources[0]
        archive_field, title, units, _ = FIELDS[field]
        fields = self._fields(source)
        if fields and archive_field not in fields:
            raise _Unavailable(f"{definition.label} has no {title} in the archive.")
        return definition, source, archive_field, units

    def _reading(self, definition, source, archive_field, units, asked):
        run, valid, row = self._select(self._runs(source, archive_field), asked, definition.label)
        data = self._slice(source, archive_field, row)
        factor = units.get(data["units"])
        if factor is None:
            raise _Unavailable(f"Unsupported stored unit '{data['units']}'.")
        return data, data["values"] * factor, row[3]

    def _describe(self, definition, data, asked, window_hours):
        members = None
        if data["members"] is not None:
            low, high = data["members"]
            expected = definition.member_count or high
            members = dict(expected=expected, min=low, max=high)
            count = str(high) if low == high else f"{low} to {high}"
            if not (low == high == expected):
                count += f" of {expected}"
            statistic = f"mean of {count} members"
        else:
            statistic = "deterministic"
        step = _utc(data["stepValid"])
        out = dict(statistic=statistic, members=members, sourceUnits=data["units"])
        if window_hours:
            out["statistic"] += f", {window_hours}-hour average"
            out["windowStart"] = _z(step - timedelta(hours=window_hours))
        licence, disclaimer = data["licence"], None
        now = self._now()
        if definition.archive_sources[0] == _WN3:
            from .nl_wn3_ingest import classify_adr0003_tier
            from .source_registry import _WN3_DISCLAIMER
            licence = classify_adr0003_tier(
                valid_utc=data["stepValid"], now_utc=_z(now), received_utc=data["receipt"])[1]
            disclaimer = _WN3_DISCLAIMER
        expires = data["expiresUtc"]
        out.update(
            licence=licence,
            licenceShort=" ".join(re.sub(r"https?://\S+", "", licence).split()).replace(" ;", ";"),
            disclaimer=disclaimer,
            expired=bool(expires and _utc(expires) <= now and step >= now),
        )
        return out

    def frame(self, model, field, valid):
        base = dict(model=model, field=field, valid=valid, store="archive")
        try:
            asked = _utc(valid)
            definition, source, archive_field, units = self._resolve(model, field)
            data, values, window_hours = self._reading(definition, source, archive_field, units, asked)
            missing = int(np.count_nonzero(~np.isfinite(values)))
            if missing == values.size:
                raise _Unavailable(f"{definition.label} has no values at this step: all cells are missing.")
            grid = self._grids.lookup(data["gridVersion"])
            return dict(
                base, **self._describe(definition, data, asked, window_hours),
                label=definition.label, source=data["attribution"], attribution=data["attribution"],
                units=FIELDS[field][3], run=data["run"], initialization=data["run"],
                stepValid=data["stepValid"], release=data["release"], receipt=data["receipt"],
                gridVersion=data["gridVersion"], sites=grid["sites"], missingCells=missing,
                values=[_number(v) for v in values],
            )
        except _Unavailable as reason:
            return dict(base, why=str(reason))
        except sqlite3.OperationalError:
            return dict(base, why="The archive is busy or cannot be read; try again.")
        except _READ_ERRORS:
            return dict(base, why="Stored file failed its integrity check.")

    def profile(self, model, field, start, end, *, grid_version=None, cell_id=None):
        """Hourly readings at the two public towns, or at one cell of ``grid_version``."""
        first, last = _utc(start), _utc(end)
        if not timedelta(0) <= last - first <= timedelta(hours=_MAX_PROFILE_HOURS):
            raise ValueError("Unsupported profile window.")
        point = None
        if grid_version is not None:
            grid = self._grids.lookup(grid_version)
            if grid is None or cell_id not in grid["positions"]:
                raise ValueError("Unknown grid cell.")
            cell = grid["cells"][grid["positions"][cell_id]]
            point = cell["lon"], cell["lat"]
        now = self._now()
        expires = now.timestamp() + 600
        try:
            resolved = self._resolve(model, field)
        except (_Unavailable, *_READ_ERRORS):
            resolved = None
        frames = []
        for hour in range(int((last - first) // timedelta(hours=1)) + 1):
            asked = first + timedelta(hours=hour)
            frame = dict(valid=_z(asked), status="missing_frame")
            frames.append(frame)
            empty = dict(value=None) if point else dict(values=[None, None])
            frame.update(empty)
            if resolved is None:
                continue
            try:
                data, values, window_hours = self._reading(*resolved, asked)
                grid = self._grids.lookup(data["gridVersion"])
                if point:
                    position = grid["positions"].get(cell_id)
                    here = None if position is None else grid["cells"][position]
                    if here is None or (here["lon"], here["lat"]) != point:
                        frame["status"] = "identity_mismatch"
                        continue
                    frame["value"] = _number(values[position])
                    found = frame["value"] is not None
                else:
                    frame["values"] = [
                        _number(values[grid["positions"][grid["sites"][name]]]) if name in grid["sites"] else None
                        for name in _SITES]
                    found = any(v is not None for v in frame["values"])
                frame.update(
                    self._describe(resolved[0], data, asked, window_hours),
                    status="available" if found else "masked_cell", gridVersion=grid_version or data["gridVersion"],
                    units=FIELDS[field][3], run=data["run"], initialization=data["run"],
                    stepValid=data["stepValid"], receipt=data["receipt"], source=data["attribution"],
                    expires=expires)
            except (_Unavailable, *_READ_ERRORS):
                continue
        out = dict(model=model, field=field, expires=expires, frames=frames)
        if point:
            out.update(gridVersion=grid_version, cellId=cell_id)
        return out

    def catalogue(self):
        """Every registered forecast source, the fields it holds and the time window."""
        anchor = self._now().replace(minute=0, second=0, microsecond=0)
        sources, last_valid = [], []
        available = False
        for model, definition in self.sources.items():
            source = definition.archive_sources[0]
            entry = dict(id=model, label=definition.label, kind=definition.kind,
                         memberCount=definition.member_count, status="empty", hasData=False)
            found = {}
            try:
                found = self._fields(source)
            except _Unavailable:
                pass
            except _READ_ERRORS:
                entry["status"] = "unreadable"
            fields = [key for key, spec in FIELDS.items() if spec[0] in found]
            if found:
                available = True
                entry.update(status="ready", hasData=True,
                             lastValid=max(found[FIELDS[k][0]][0] for k in fields) if fields else None)
                if entry["lastValid"]:
                    last_valid.append(_utc(entry["lastValid"]))
            else:
                fields = [k for k, spec in FIELDS.items() if spec[0] == definition.primary_field]
            entry["fields"] = fields
            sources.append(entry)
        end = max([anchor, *last_valid])
        return dict(available=available, revision=self.revision(), sources=sources,
                    anchor=_z(anchor), start=_z(anchor - timedelta(hours=_PAST_HOURS)), end=_z(end))
