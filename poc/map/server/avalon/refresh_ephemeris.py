"""Manual CLI helper to refresh local $0 Horizons 2-week ephemeris & SWPC OVATION cache.

NEVER invoked automatically during server startup, ``default_event_index()``, or tests.
Run manually when refreshing ``~/.local/state/advancedWeather/m6-horizons-2w/``:

    python3 -m poc.map.server.avalon.refresh_ephemeris --dry-run
    python3 -m poc.map.server.avalon.refresh_ephemeris --days 14
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from typing import Sequence
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .event_geometry import PUBLIC_SITES
from .local_ephemeris import DEFAULT_LOCAL_EPHEMERIS_DIR, HORIZONS_TARGETS


HORIZONS_API_URL = "https://ssd.jpl.nasa.gov/api/horizons.api"
SWPC_OVATION_URL = "https://services.swpc.noaa.gov/json/ovation_aurora_latest.json"
USER_AGENT = "advancedWeather-refresh-ephemeris/1.0 (local manual CLI)"
_DIR_MODE = 0o700
_FILE_MODE = 0o600
_TIMEOUT_S = 30


def build_horizons_url(
    target_id: str,
    site_id: str,
    start_dt: datetime,
    stop_dt: datetime,
    *,
    step_size: str = "60m",
) -> str:
    """Construct the free NASA/JPL Horizons API GET URL for a public site."""
    naif_id, _label = HORIZONS_TARGETS[target_id]
    site = PUBLIC_SITES[site_id]
    lon_e = site.longitude_deg % 360.0
    alt_km = site.height_m / 1000.0
    params = {
        "format": "json",
        "COMMAND": f"'{naif_id}'",
        "OBJ_DATA": "'NO'",
        "MAKE_EPHEM": "'YES'",
        "EPHEM_TYPE": "'OBSERVER'",
        "CENTER": "'coord@399'",
        "COORD_TYPE": "'GEODETIC'",
        "SITE_COORD": f"'{lon_e:.4f},{site.latitude_deg:.4f},{alt_km:.3f}'",
        "START_TIME": f"'{start_dt.strftime('%Y-%m-%d %H:%M')}'",
        "STOP_TIME": f"'{stop_dt.strftime('%Y-%m-%d %H:%M')}'",
        "STEP_SIZE": f"'{step_size}'",
        "QUANTITIES": "'1,4,9,10,20,23,24'",
        "CSV_FORMAT": "'YES'",
        "REF_SYSTEM": "'ICRF'",
        "ANG_FORMAT": "'DEG'",
        "APPARENT": "'AIRLESS'",
    }
    return f"{HORIZONS_API_URL}?{urlencode(params)}"


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, _DIR_MODE)
    tmp = path.with_suffix(path.suffix + ".tmp")
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, _FILE_MODE)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.chmod(tmp, _FILE_MODE)
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _fetch_json(url: str) -> dict:
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urlopen(req, timeout=_TIMEOUT_S) as resp:  # noqa: S310 (manual CLI only)
        raw = resp.read()
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object from {url}")
    data["_fetched_utc"] = datetime.now(timezone.utc).isoformat()
    return data


def _parse_start(value: str | None) -> datetime:
    if value is None:
        now = datetime.now(timezone.utc)
        return now.replace(minute=0, second=0, microsecond=0)
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("--start-utc must include timezone offset or Z")
    return dt.astimezone(timezone.utc)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Manually refresh free ($0) 14-day NASA/JPL Horizons & NOAA SWPC OVATION cache."
    )
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_LOCAL_EPHEMERIS_DIR)
    parser.add_argument("--start-utc", default=None, help="RFC3339 UTC start (defaults to current hour).")
    parser.add_argument("--days", type=int, default=14, help="Forecast window length in days (default: 14).")
    parser.add_argument("--step-size", default="60m", help="Horizons STEP_SIZE (default: 60m).")
    parser.add_argument("--skip-horizons", action="store_true")
    parser.add_argument("--skip-ovation", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Print target paths/URLs without making requests.")
    args = parser.parse_args(argv)

    if args.days < 1 or args.days > 31:
        raise ValueError("--days must be between 1 and 31")

    start_dt = _parse_start(args.start_utc)
    stop_dt = start_dt + timedelta(days=args.days)
    date_tag = f"{start_dt.strftime('%Y%m%d')}-{stop_dt.strftime('%Y%m%d')}"
    out_dir: Path = args.out_dir

    if not args.skip_horizons:
        for target_id in HORIZONS_TARGETS:
            for site_id in sorted(PUBLIC_SITES):
                url = build_horizons_url(target_id, site_id, start_dt, stop_dt, step_size=args.step_size)
                dest = out_dir / f"horizons-{target_id}-{site_id}-{date_tag}.json"
                if args.dry_run:
                    print(f"[DRY-RUN] {dest} <- {url}")
                    continue
                payload = _fetch_json(url)
                _atomic_write_json(dest, payload)
                print(f"[SAVED] {dest}")

    if not args.skip_ovation:
        dest = out_dir / "swpc-ovation-live.json"
        if args.dry_run:
            print(f"[DRY-RUN] {dest} <- {SWPC_OVATION_URL}")
        else:
            payload = _fetch_json(SWPC_OVATION_URL)
            _atomic_write_json(dest, payload)
            print(f"[SAVED] {dest}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
