"""100% offline unit & integration tests for NOAA GEFS v12 ingestor and V4 adapter (M7.3.2 / #906).

All tests run under an active ``sys.addaudithook`` zero-network guard using
synthetic fixtures and (for real GRIB2 decoding tests) in-memory GRIB2 messages
created from ``eccodes`` samples.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fractions import Fraction
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import eccodes  # type: ignore[import-untyped]
import numpy as np

from .nl_archive import NLArchive, NL_ISLAND_BBOX
from .nl_gefs_ingest import (
    GEFS_CLOUD_FIELDS,
    GEFS_MEMBER_COUNT,
    GEFS_MEMBERS,
    GEFS_SOURCE_ID,
    SCORE_ROLE_CLEAR_SKY_ONLY,
    SCORE_ROLE_TOTAL_CLOUD_ONLY,
    DecodedGribField,
    FetchResponse,
    GEFSIngestError,
    GEFSSiteCoord,
    build_gefs_urls,
    build_v4_scenarios_from_gefs_archive,
    crop_to_nl_bbox,
    decode_grib2_message,
    ingest_gefs_run_lead,
    main as gefs_cli_main,
    parse_grib_idx,
    select_idx_entries,
    sync_once,
)
from .observing_plan import PLAN_SCHEMA_VERSION, build_observing_plan
from .v4_event_success import resolve_event_success_payload
from .v4_live_adapter import build_live_v4_request
from .v4_live_decision import resolve_live_decision_payload
from .v4_live_scenarios import SCENARIOS_SCHEMA_VERSION
from .wn3_refresh import MEMBER_LABELS


# Zero-network audit hook toggled strictly during test execution.
_BLOCK_NETWORK = False
_NET_EVENTS = frozenset(
    {
        "socket.connect",
        "socket.connect_ex",
        "socket.bind",
        "socket.sendto",
        "socket.sendmsg",
        "socket.getaddrinfo",
        "urllib.Request",
        "http.client.connect",
    }
)


def _zero_network_hook(event: str, args: tuple) -> None:
    if _BLOCK_NETWORK and event in _NET_EVENTS:
        raise RuntimeError(f"Zero-network guard blocked audit event: {event} {args!r}")


sys.addaudithook(_zero_network_hook)


RUN_18Z = "2026-12-20T18:00:00Z"
RUN_12Z = "2026-12-20T12:00:00Z"
T01_UTC = "2026-12-21T01:00:00Z"  # Lead 7 from 18Z
T02_UTC = "2026-12-21T02:00:00Z"  # Lead 8 from 18Z
RECEIVED_UTC = "2026-12-20T22:15:00Z"
LATE_RECEIVED_UTC = "2026-12-21T00:30:00Z"
CUTOFF_UTC = "2026-12-20T23:00:00Z"
NOW_UTC = "2026-12-20T23:00:00Z"
FAKE_SHA = "b" * 64

# Public synthetic NL anchor pair (St. John's and Gander — Island of Newfoundland).
ST_JOHNS = GEFSSiteCoord(site_id="st-johns", lat=47.56, lon=-52.71)
GANDER = GEFSSiteCoord(site_id="gander", lat=48.95, lon=-54.61)
NL_SITES = (ST_JOHNS, GANDER)

# Small regular grid covering 0..360 lon including NL (-59.5..-52.5 => 300.5..307.5) and extra outside cells.
SYNTH_LATS = np.array([53.0, 51.0, 49.0, 47.5, 46.5, 45.0], dtype=np.float64)  # Descending N->S like GEFS
SYNTH_LONS_360 = np.array([299.0, 300.5, 303.0, 305.5, 307.5, 309.0], dtype=np.float64)  # 0..360


SAMPLE_IDX = """\
1:0:d=2026122018:TMP:2 m above ground:6 hour fcst:
2:100:d=2026122018:RH:2 m above ground:6 hour fcst:
3:250:d=2026122018:TCDC:entire atmosphere:0-6 hour ave fcst:
4:400:d=2026122018:LCDC:low cloud layer:0-6 hour ave fcst:
5:550:d=2026122018:MCDC:middle cloud layer:0-6 hour ave fcst:
6:700:d=2026122018:HCDC:high cloud layer:0-6 hour ave fcst:
7.1:850:d=2026122018:UGRD:10 m above ground:6 hour fcst:
7.2:850:d=2026122018:VGRD:10 m above ground:6 hour fcst:
8:1000:d=2026122018:PRMSL:mean sea level:6 hour fcst:
"""

SAMPLE_IDX_TCDC_ONLY = """\
1:0:d=2026122018:TMP:2 m above ground:6 hour fcst:
2:100:d=2026122018:TCDC:entire atmosphere:0-6 hour ave fcst:
3:250:d=2026122018:UGRD:10 m above ground:6 hour fcst:
"""


def _make_live_request(
    *,
    sites: list[str] | None = None,
    cutoff_utc: str = CUTOFF_UTC,
    evidence_kind: str = "provider",
    plan_kind: str = "live",
) -> dict:
    candidate_sites = sites or ["st-johns", "gander"]
    raw_plan = {
        "schema_version": PLAN_SCHEMA_VERSION,
        "plan_id": "plan-m732-gefs-test",
        "plan_kind": plan_kind,
        "replay_ref": None,
        "event": {
            "event_id": "evt-m732-001",
            "event_class": "planet",
            "target_id": "jupiter",
            "evidence_kind": evidence_kind,
            "provider": {
                "source_id": "horizons",
                "edition": "gefs-test-1",
                "release_utc": RUN_18Z,
                "receipt_utc": RECEIVED_UTC,
                "expires_utc": "2026-12-27T00:00:00Z",
                "content_sha256": FAKE_SHA,
            },
        },
        "observer": {
            "origin_ref": {
                "kind": "public-site",
                "id": "st-johns",
                "label": "St. John's",
                "private_coordinates_redacted": True,
            },
            "candidate_site_ids": candidate_sites,
            "map_pin_ref": None,
            "display_timezone": "America/St_Johns",
        },
        "observing_mode": {
            "method": "visual",
            "timing_mode": "continuous",
            "minimum_continuous_seconds": 600,
            "scheduled_exposure_seconds": None,
            "band": "visible",
            "path_models": ["stationary"],
        },
        "interval": {
            "start_utc": T01_UTC,
            "end_utc": T02_UTC,
            "display_timezone": "America/St_Johns",
        },
        "decision_cutoff": {"cutoff_utc": cutoff_utc},
        "constraints": {
            "setup_minutes": 10,
            "pack_up_minutes": 10,
            "cooldown_minutes": 0,
            "max_outbound_drive_seconds": 14400,
            "preferred_round_trip_drive_hours": 8,
            "return_deadline_utc": "2026-12-22T06:00:00Z",
            "darkness_preference": "astronomical",
            "min_horizon_clearance_deg": 0,
            "switch_hurdle": 0.15,
            "prices": {"drive": 0.08, "excess": 0, "wait": 0, "regret": 0},
            "legacy_sensitivity": {"strictness": 1, "goal_minutes": 20, "delay_weight": 0},
        },
        "evidence_state": {
            "silent_fallback_permitted": False,
            "probability_claim_status": "uncalibrated-withheld",
        },
    }
    plan = build_observing_plan(raw_plan, now_utc=NOW_UTC)
    return build_live_v4_request(plan, now_utc=NOW_UTC)


def _encode_synthetic_grib2(
    values_2d: np.ndarray,
    *,
    lat1: float = 53.0,
    lat2: float = 45.0,
    lon1: float = 300.0,
    lon2: float = 308.0,
    missing_mask: np.ndarray | None = None,
) -> bytes:
    """Create a real in-memory GRIB2 message using eccodes' sample template."""
    nj, ni = values_2d.shape
    gid = eccodes.codes_grib_new_from_samples("regular_ll_sfc_grib2")
    try:
        eccodes.codes_set(gid, "Ni", ni)
        eccodes.codes_set(gid, "Nj", nj)
        eccodes.codes_set(gid, "latitudeOfFirstGridPointInDegrees", lat1)
        eccodes.codes_set(gid, "latitudeOfLastGridPointInDegrees", lat2)
        eccodes.codes_set(gid, "longitudeOfFirstGridPointInDegrees", lon1)
        eccodes.codes_set(gid, "longitudeOfLastGridPointInDegrees", lon2)
        eccodes.codes_set(gid, "iDirectionIncrementInDegrees", abs(lon2 - lon1) / max(1, ni - 1))
        eccodes.codes_set(gid, "jDirectionIncrementInDegrees", abs(lat1 - lat2) / max(1, nj - 1))
        eccodes.codes_set(gid, "iScansNegatively", 0)
        eccodes.codes_set(gid, "jScansPositively", 0)
        data = values_2d.astype(np.float64).copy()
        if missing_mask is not None and np.any(missing_mask):
            eccodes.codes_set(gid, "bitmapPresent", 1)
            eccodes.codes_set(gid, "missingValue", 9999.0)
            data[missing_mask] = 9999.0
        eccodes.codes_set_values(gid, data.ravel())
        return bytes(eccodes.codes_get_message(gid))
    finally:
        eccodes.codes_release(gid)


def _make_fake_fetch_and_decoder(
    *,
    idx_text: str = SAMPLE_IDX,
    missing_members_404: set[str] | None = None,
    missing_field_members: dict[str, set[str]] | None = None,
    value_fn=None,
    last_modified: str | None = "Sun, 20 Dec 2026 22:00:00 GMT",
):
    """Build deterministic in-memory fetch_fn and decoder_fn tracking every request."""
    missing_404 = missing_members_404 or set()
    missing_fm = missing_field_members or {}
    requests_log: list[tuple[str, dict[str, str]]] = []
    # Map range header -> field_name for synthetic payload encoding.
    entries = parse_grib_idx(idx_text)
    range_to_field = {
        e.range_header: (
            "total_cloud_cover" if e.variable == "TCDC"
            else "low_cloud_cover" if e.variable == "LCDC"
            else "medium_cloud_cover" if e.variable == "MCDC"
            else "high_cloud_cover" if e.variable == "HCDC"
            else "temperature_2m" if e.variable == "TMP"
            else "relative_humidity_2m" if e.variable == "RH"
            else "u_wind_10m" if e.variable == "UGRD"
            else "v_wind_10m" if e.variable == "VGRD"
            else e.variable
        )
        for e in entries
    }

    def _fetch(url: str, headers: dict[str, str]) -> FetchResponse:
        requests_log.append((url, dict(headers)))
        member = next((m for m in GEFS_MEMBERS if f"/{m}." in url), "unknown")
        if member in missing_404:
            return FetchResponse(status_code=404, content=b"Not Found", headers={})
        resp_headers = {"Last-Modified": last_modified} if last_modified else {}
        if url.endswith(".idx"):
            # Optionally remove a field line for a specific member.
            filtered_lines = []
            for line in idx_text.splitlines():
                drop = False
                for fname, mset in missing_fm.items():
                    gvar = {"total_cloud_cover": ":TCDC:", "low_cloud_cover": ":LCDC:",
                            "medium_cloud_cover": ":MCDC:", "high_cloud_cover": ":HCDC:"}.get(fname, "")
                    if member in mset and gvar and gvar in line:
                        drop = True
                if not drop:
                    filtered_lines.append(line)
            return FetchResponse(status_code=200, content="\n".join(filtered_lines).encode("utf-8"), headers=resp_headers)

        rng = headers.get("Range")
        if not rng:
            raise AssertionError(f"Full GRIB file download attempted without Range header: {url}")
        field_name = range_to_field.get(rng, "unknown")
        payload = json.dumps({"member": member, "field": field_name, "range": rng}).encode("utf-8")
        return FetchResponse(status_code=206, content=payload, headers=resp_headers)

    def _decode(raw: bytes) -> DecodedGribField:
        meta = json.loads(raw.decode("utf-8"))
        m_name = meta["member"]
        m_idx = GEFS_MEMBERS.index(m_name)
        f_name = meta["field"]
        if value_fn is not None:
            arr = value_fn(m_idx, f_name, SYNTH_LATS, SYNTH_LONS_360)
        else:
            arr = np.full((SYNTH_LATS.size, SYNTH_LONS_360.size), float(m_idx), dtype=np.float32)
        units = "K" if f_name == "temperature_2m" else ("m/s" if "wind" in f_name else "%")
        return DecodedGribField(
            values=np.asarray(arr, dtype=np.float32),
            lat_axis=SYNTH_LATS.copy(),
            lon_axis=SYNTH_LONS_360.copy(),
            units=units,
            short_name=f_name,
        )

    return _fetch, _decode, requests_log


def _populate_gefs_archive(
    archive: NLArchive,
    *,
    member_site_clouds: dict[tuple[int, str], tuple[float, float, float, float] | float | None],
    valid_utcs: tuple[str, ...] = (T01_UTC, T02_UTC),
    run_utc: str = RUN_18Z,
    received_utc: str = RECEIVED_UTC,
    total_only: bool = False,
    evidence_kind: str = "provider",
    snapshot_role: str = "both",
    revision: str = "r1",
    units: str = "%",
) -> None:
    """Write deterministic 31-member GEFS slices directly into NLArchive."""
    lats = np.array([47.56, 48.95], dtype=np.float64)
    lons = np.array([-54.61, -52.71], dtype=np.float64)
    # Row 0, Col 1 -> (47.56, -52.71) St. John's
    # Row 1, Col 0 -> (48.95, -54.61) Gander
    fields = ("total_cloud_cover",) if total_only else GEFS_CLOUD_FIELDS
    for v_utc in valid_utcs:
        for fi, fname in enumerate(fields):
            arr = np.full((GEFS_MEMBER_COUNT, 2, 2), np.nan, dtype=np.float32)
            for m in range(GEFS_MEMBER_COUNT):
                for site_id, (r, c) in (("st-johns", (0, 1)), ("gander", (1, 0))):
                    entry = member_site_clouds.get((m, site_id))
                    if entry is None:
                        continue
                    if isinstance(entry, tuple):
                        t_val, l_val, m_val, h_val = entry
                        val = {"total_cloud_cover": t_val, "low_cloud_cover": l_val,
                               "medium_cloud_cover": m_val, "high_cloud_cover": h_val}[fname]
                    else:
                        if fname == "total_cloud_cover":
                            val = entry
                        else:
                            val = np.nan
                    arr[m, r, c] = np.float32(val)
            archive.put_grid_slice(
                source=GEFS_SOURCE_ID,
                field=fname,
                array=arr,
                run_utc=run_utc,
                release_utc=received_utc,
                received_utc=received_utc,
                valid_utc=v_utc,
                expires_utc="2026-12-22T06:00:00Z",
                revision=revision,
                snapshot_role=snapshot_role,
                evidence_kind=evidence_kind,
                tier="live",
                grid_id="nl-gefs-pgrb2sp25",
                units=units,
                provider_attribution="NOAA/NWS GEFS v12",
                licence="U.S. Government Public Domain / NOAA NODD",
                grid_meta={"bbox": dict(NL_ISLAND_BBOX), "crs": "EPSG:4326",
                           "lat_axis": lats.tolist(), "lon_axis": lons.tolist()},
                extra_meta={"member_index_convention": "0=gec00,1..30=gep01..gep30"},
                dtype="float32",
                member_ids=list(range(GEFS_MEMBER_COUNT)),
            )


class TestNLGEFSIngestOffline(unittest.TestCase):
    def setUp(self) -> None:
        global _BLOCK_NETWORK
        _BLOCK_NETWORK = True
        self._tmp = tempfile.TemporaryDirectory()
        self.archive_dir = Path(self._tmp.name) / "nl-archive"

    def tearDown(self) -> None:
        global _BLOCK_NETWORK
        _BLOCK_NETWORK = False
        self._tmp.cleanup()

    def test_build_gefs_urls_and_validation(self) -> None:
        run_dt = datetime(2026, 12, 20, 18, 0, 0, tzinfo=timezone.utc)
        grib_url, idx_url = build_gefs_urls(run_dt, 6, "gec00", grid="pgrb2sp25")
        self.assertEqual(
            grib_url,
            "https://noaa-gefs-pds.s3.amazonaws.com/gefs.20261220/18/atmos/pgrb2sp25/gec00.t18z.pgrb2s.0p25.f006",
        )
        self.assertEqual(idx_url, grib_url + ".idx")

        g_ap5, _ = build_gefs_urls(run_dt, 246, "gep30", grid="pgrb2ap5")
        self.assertTrue(g_ap5.endswith("pgrb2ap5/gep30.t18z.pgrb2a.0p50.f246"))

        g_bp5, _ = build_gefs_urls(run_dt, 384, "gep01", grid="pgrb2bp5")
        self.assertTrue(g_bp5.endswith("pgrb2bp5/gep01.t18z.pgrb2b.0p50.f384"))

        with self.assertRaises(GEFSIngestError):
            build_gefs_urls(run_dt, 385, "gec00")
        with self.assertRaises(GEFSIngestError):
            build_gefs_urls(run_dt, 6, "gep31")
        with self.assertRaises(GEFSIngestError):
            build_gefs_urls(datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc), 6, "gec00")

    def test_parse_grib_idx_exact_ranges_and_final_open_ended(self) -> None:
        entries = parse_grib_idx(SAMPLE_IDX)
        self.assertEqual(len(entries), 9)
        self.assertEqual(entries[0].range_header, "bytes=0-99")
        self.assertEqual(entries[2].variable, "TCDC")
        self.assertEqual(entries[2].range_header, "bytes=250-399")
        self.assertEqual(entries[3].range_header, "bytes=400-549")
        # Sub-messages sharing byte offset 850 stop at byte 999 (start of msg 8 - 1).
        self.assertEqual(entries[6].range_header, "bytes=850-999")
        self.assertEqual(entries[7].range_header, "bytes=850-999")
        # Final message MUST use open-ended Range header.
        self.assertIsNone(entries[-1].end_byte)
        self.assertEqual(entries[-1].range_header, "bytes=1000-")

        selected = select_idx_entries(
            entries,
            ("total_cloud_cover", "low_cloud_cover", "medium_cloud_cover", "high_cloud_cover", "u_wind_10m"),
        )
        self.assertEqual(set(selected.keys()), {
            "total_cloud_cover", "low_cloud_cover", "medium_cloud_cover", "high_cloud_cover", "u_wind_10m"
        })
        self.assertEqual(selected["high_cloud_cover"].range_header, "bytes=700-849")

        # pgrb2sp25-style idx omitting LCDC/MCDC/HCDC selects only TCDC cleanly.
        tcdc_only = select_idx_entries(parse_grib_idx(SAMPLE_IDX_TCDC_ONLY), GEFS_CLOUD_FIELDS)
        self.assertEqual(list(tcdc_only.keys()), ["total_cloud_cover"])

        with self.assertRaises(GEFSIngestError):
            parse_grib_idx("")
        with self.assertRaises(GEFSIngestError):
            parse_grib_idx("1:500:d=2026122018:TMP:2 m:anl:\n2:200:d=2026122018:RH:2 m:anl:\n")
        with self.assertRaises(GEFSIngestError):
            parse_grib_idx("bad line")

    def test_real_eccodes_decode_and_nl_crop_with_360_lon_and_bitmap(self) -> None:
        raw = np.arange(30, dtype=np.float32).reshape((5, 6))  # lat 53..45 (5), lon 300..310 (6)
        missing_mask = np.zeros_like(raw, dtype=bool)
        missing_mask[2, 2] = True
        msg_bytes = _encode_synthetic_grib2(
            raw, lat1=53.0, lat2=45.0, lon1=300.0, lon2=310.0, missing_mask=missing_mask
        )
        decoded = decode_grib2_message(msg_bytes)
        self.assertEqual(decoded.values.shape, (5, 6))
        self.assertEqual(decoded.missing_count, 1)
        self.assertTrue(np.isnan(decoded.values[2, 2]))

        cropped, lat_c, lon_c = crop_to_nl_bbox(decoded.values, decoded.lat_axis, decoded.lon_axis)
        # Ascending axes inside NL_ISLAND_BBOX (46.5..51.7, -59.5..-52.5).
        self.assertTrue(np.all(np.diff(lat_c) > 0))
        self.assertTrue(np.all(np.diff(lon_c) > 0))
        self.assertTrue(np.all((lat_c >= NL_ISLAND_BBOX["lat_min"] - 1e-6) & (lat_c <= NL_ISLAND_BBOX["lat_max"] + 1e-6)))
        self.assertTrue(np.all((lon_c >= NL_ISLAND_BBOX["lon_min"] - 1e-6) & (lon_c <= NL_ISLAND_BBOX["lon_max"] + 1e-6)))
        self.assertGreater(cropped.size, 0)
        # Out-of-bbox region raises empty_crop.
        with self.assertRaises(GEFSIngestError):
            crop_to_nl_bbox(np.zeros((2, 2), dtype=np.float32), np.array([10.0, 12.0]), np.array([20.0, 22.0]))

    def test_31_member_ingest_missing_nan_and_dual_retention_causal_isolation(self) -> None:
        fetch_fn, decode_fn, req_log = _make_fake_fetch_and_decoder(
            missing_members_404={"gep07"},
            missing_field_members={"low_cloud_cover": {"gep19"}},
            value_fn=lambda m_idx, fname, lats, lons: np.full(
                (lats.size, lons.size), float(m_idx + 10) if fname == "total_cloud_cover" else float(m_idx), dtype=np.float32
            ),
        )
        with NLArchive(self.archive_dir) as archive:
            res_18z = ingest_gefs_run_lead(
                archive,
                RUN_18Z,
                7,  # T01_UTC
                fields=GEFS_CLOUD_FIELDS,
                fetch_fn=fetch_fn,
                decoder_fn=decode_fn,
                now_utc=NOW_UTC,
                received_utc=RECEIVED_UTC,
            )
            self.assertEqual(res_18z["snapshot_role"], "both")
            self.assertEqual(res_18z["slices_written"], 4)
            self.assertFalse(res_18z["full_file_downloaded"])
            # Every non-.idx GET MUST have an explicit HTTP Range header.
            grib_reqs = [(u, h) for u, h in req_log if not u.endswith(".idx")]
            self.assertTrue(all("Range" in h and h["Range"].startswith("bytes=") for _, h in grib_reqs))

            # Verify (31, H, W) tensor and exact NaN preservation for missing members.
            dep_tcdc = archive.get_departure_18z(GEFS_SOURCE_ID, "total_cloud_cover", T01_UTC)
            assert dep_tcdc is not None and dep_tcdc.array is not None
            self.assertEqual(dep_tcdc.array.shape[0], GEFS_MEMBER_COUNT)
            self.assertEqual(dep_tcdc.member_ids, tuple(range(GEFS_MEMBER_COUNT)))
            self.assertTrue(np.isnan(dep_tcdc.array[7]).all())  # gep07 HTTP 404
            self.assertAlmostEqual(float(dep_tcdc.array[0, 0, 0]), 10.0)  # gec00 = index 0
            self.assertAlmostEqual(float(dep_tcdc.array[30, 0, 0]), 40.0)  # gep30 = index 30
            self.assertEqual(dep_tcdc.extra_meta["missing_member_ids"], [7])
            self.assertFalse(dep_tcdc.extra_meta["renormalization_applied"])
            self.assertFalse(dep_tcdc.extra_meta["ensemble_mean_substituted"])

            dep_lcdc = archive.get_departure_18z(GEFS_SOURCE_ID, "low_cloud_cover", T01_UTC)
            assert dep_lcdc is not None and dep_lcdc.array is not None
            self.assertTrue(np.isnan(dep_lcdc.array[7]).all())
            self.assertTrue(np.isnan(dep_lcdc.array[19]).all())  # gep19 missing LCDC in .idx
            self.assertEqual(sorted(dep_lcdc.extra_meta["missing_member_ids"]), [7, 19])

            # Later 12Z-style update arriving AFTER CUTOFF_UTC updates latest_valid
            # without altering departure_18z or leaking into causal query at CUTOFF_UTC.
            fetch_late, decode_late, _ = _make_fake_fetch_and_decoder(
                value_fn=lambda m_idx, fname, lats, lons: np.full((lats.size, lons.size), 99.0, dtype=np.float32)
            )
            ingest_gefs_run_lead(
                archive,
                RUN_12Z,
                13,  # Also T01_UTC
                fields=("total_cloud_cover",),
                fetch_fn=fetch_late,
                decoder_fn=decode_late,
                snapshot_role="latest_valid",
                now_utc=LATE_RECEIVED_UTC,
                received_utc=LATE_RECEIVED_UTC,
            )
            causal = archive.query_grid_as_of(
                GEFS_SOURCE_ID, "total_cloud_cover", T01_UTC, T01_UTC, decision_cutoff_utc=CUTOFF_UTC
            )
            self.assertEqual(len(causal), 1)
            self.assertEqual(causal[0].run_utc, RUN_18Z)
            dep_still = archive.get_departure_18z(GEFS_SOURCE_ID, "total_cloud_cover", T01_UTC)
            assert dep_still is not None
            self.assertEqual(dep_still.run_utc, RUN_18Z)

    def test_sync_once_resumable_and_byte_budget_and_cli_dry_run(self) -> None:
        fetch_fn, decode_fn, req_log = _make_fake_fetch_and_decoder()
        with NLArchive(self.archive_dir) as archive:
            first = sync_once(
                archive,
                run_utcs=[RUN_18Z],
                lead_hours=[7],
                fields=("total_cloud_cover",),
                fetch_fn=fetch_fn,
                decoder_fn=decode_fn,
                now_utc=NOW_UTC,
                received_utc=RECEIVED_UTC,
            )
            self.assertEqual(first["status"], "ok")
            self.assertEqual(first["slices_written"], 1)
            self.assertGreater(first["range_requests"], 0)
            req_log.clear()

            # Second pass skips cached (run, lead) with ZERO network calls.
            second = sync_once(
                archive,
                run_utcs=[RUN_18Z],
                lead_hours=[7],
                fields=("total_cloud_cover",),
                fetch_fn=fetch_fn,
                decoder_fn=decode_fn,
                now_utc=NOW_UTC,
                received_utc=RECEIVED_UTC,
            )
            self.assertEqual(second["status"], "ok")
            self.assertEqual(second["slices_skipped_cached"], 1)
            self.assertEqual(second["range_requests"], 0)
            self.assertEqual(len(req_log), 0)

            # Byte budget enforces cap without deleting prior slice.
            third = sync_once(
                archive,
                run_utcs=[RUN_18Z],
                lead_hours=[8],
                fields=("total_cloud_cover",),
                fetch_fn=fetch_fn,
                decoder_fn=decode_fn,
                max_bytes=50,
                now_utc=NOW_UTC,
                received_utc=RECEIVED_UTC,
            )
            self.assertTrue(third["budget_hit"])
            self.assertIsNotNone(archive.get_departure_18z(GEFS_SOURCE_ID, "total_cloud_cover", T01_UTC))

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = gefs_cli_main(["--dry-run", "--run-utc", RUN_18Z, "--leads", "0,3,6", "--grid", "pgrb2sp25"])
        self.assertEqual(rc, 0)
        cli_out = json.loads(buf.getvalue())
        self.assertTrue(cli_out["dry_run"])
        self.assertEqual(cli_out["member_count"], 31)
        self.assertFalse(cli_out["full_file_downloaded"])

        # Reports carry no archive path, catalog filename or private coordinate.
        for report in (first, second, third, cli_out):
            serialized = json.dumps(report, default=str)
            for forbidden in (str(self.archive_dir), ".sqlite", "catalogs/", "/Users/", "/home/", "47.5615", "52.7126"):
                self.assertNotIn(forbidden, serialized)

    def test_v4_adapter_total_cloud_only_mode(self) -> None:
        clouds = {
            (m, "st-johns"): 90.0 if m < 31 else 0.0
            for m in range(GEFS_MEMBER_COUNT)
        }
        clouds.update({(m, "gander"): 20.0 for m in range(GEFS_MEMBER_COUNT)})
        with NLArchive(self.archive_dir) as archive:
            _populate_gefs_archive(archive, member_site_clouds=clouds, total_only=True)
            req = _make_live_request()
            scn = build_v4_scenarios_from_gefs_archive(
                archive,
                live_request=req,
                sites=NL_SITES,
                valid_start_utc=T01_UTC,
                valid_end_utc=T02_UTC,
                decision_cutoff_utc=CUTOFF_UTC,
                now_utc=NOW_UTC,
            )
            self.assertEqual(scn["schema_version"], SCENARIOS_SCHEMA_VERSION)
            self.assertEqual(scn["score_role"], SCORE_ROLE_TOTAL_CLOUD_ONLY)
            self.assertEqual(scn["coverage"]["member_count"], 31)
            self.assertEqual(scn["coverage"]["paired_complete_members"], 31)
            self.assertEqual(scn["coverage"]["paired_input_mass"]["exact"], "1/1")
            self.assertEqual(scn["coverage"]["paired_missing_mass"]["exact"], "0/1")
            self.assertEqual(scn["coverage"]["total_mass"]["exact"], "1/1")
            self.assertFalse(scn["coverage"]["renormalization_applied"])
            self.assertEqual(scn["probability_claim_status"], "uncalibrated-withheld")
            self.assertEqual(scn["sites"]["st-johns"]["weather_coverage"]["score_bounds"]["lower_exact"], "1/10")
            self.assertEqual(scn["sites"]["gander"]["weather_coverage"]["score_bounds"]["lower_exact"], "4/5")

    def test_v4_adapter_incompatible_unit_and_late_receipt_excluded(self) -> None:
        # Incompatible unit ("K") must NEVER be treated as cloud fraction; stays missing.
        clouds = {(m, "st-johns"): 280.0 for m in range(GEFS_MEMBER_COUNT)}
        clouds.update({(m, "gander"): 280.0 for m in range(GEFS_MEMBER_COUNT)})
        with NLArchive(self.archive_dir / "badunit") as archive:
            _populate_gefs_archive(archive, member_site_clouds=clouds, total_only=True, units="K")
            scn = build_v4_scenarios_from_gefs_archive(
                archive,
                live_request=_make_live_request(),
                sites=NL_SITES,
                valid_start_utc=T01_UTC,
                valid_end_utc=T02_UTC,
                decision_cutoff_utc=CUTOFF_UTC,
                now_utc=NOW_UTC,
            )
            self.assertEqual(scn["coverage"]["paired_complete_members"], 0)
            self.assertEqual(scn["coverage"]["paired_missing_members"], 31)
            self.assertEqual(scn["coverage"]["paired_missing_mass"]["exact"], "1/1")
            self.assertEqual(scn["frames"][0]["reason"], "incompatible_unit")
            self.assertFalse(scn["coverage"]["renormalization_applied"])

        # Data received after decision_cutoff_utc must be excluded causally (ADR 0001).
        clouds_ok = {(m, "st-johns"): 10.0 for m in range(GEFS_MEMBER_COUNT)}
        clouds_ok.update({(m, "gander"): 10.0 for m in range(GEFS_MEMBER_COUNT)})
        with NLArchive(self.archive_dir / "late") as archive:
            _populate_gefs_archive(
                archive, member_site_clouds=clouds_ok, total_only=True, received_utc=LATE_RECEIVED_UTC
            )
            scn_late = build_v4_scenarios_from_gefs_archive(
                archive,
                live_request=_make_live_request(),
                sites=NL_SITES,
                valid_start_utc=T01_UTC,
                valid_end_utc=T02_UTC,
                decision_cutoff_utc=CUTOFF_UTC,
                now_utc=NOW_UTC,
            )
            self.assertEqual(scn_late["status"], "unavailable")
            self.assertEqual(scn_late["coverage"]["paired_complete_members"], 0)

    def test_v4_end_to_end_31_member_drive_stay_abstain(self) -> None:
        session = {
            "window_start_utc": T01_UTC,
            "window_end_utc": T02_UTC,
            "setup_seconds": 60,
            "pack_up_seconds": 60,
            "recording_duration_seconds": 1800,
            "visual_duration_seconds": 1800,
        }
        event_vis = {
            "event_class": "planets",
            "event_id": "evt-m732-e2e",
            "evidence_kind": "provider",
            "sites": {
                "st-johns": {"status": "available", "intervals": [{"start_utc": T01_UTC, "end_utc": T02_UTC}]},
                "gander": {"status": "available", "intervals": [{"start_utc": T01_UTC, "end_utc": T02_UTC}]},
            },
        }
        base_options = [
            {
                "policy_id": "home",
                "site_id": "st-johns",
                "kind": "stay",
                "outbound_seconds": 0,
                "return_seconds": 0,
                "setup_seconds": 60,
                "packup_seconds": 60,
                "access_status": "verified_open",
                "evidence_kind": "provider",
            },
            {
                "policy_id": "drive-gander",
                "site_id": "gander",
                "kind": "drive",
                "outbound_seconds": 1800,
                "return_seconds": 1800,
                "setup_seconds": 60,
                "packup_seconds": 60,
                "access_status": "verified_open",
                "evidence_kind": "provider",
            },
        ]

        # Scenario 1: Gander clear (all 31), St. John's overcast (all 31) => DRIVE wins!
        # Also test small residual envelope reconciliation (T=10, L=12, M=0, H=0 => residual 2% <= 10%).
        clouds_drive = {}
        for m in range(GEFS_MEMBER_COUNT):
            clouds_drive[(m, "st-johns")] = (100.0, 100.0, 0.0, 0.0)
            clouds_drive[(m, "gander")] = (10.0, 12.0, 0.0, 0.0)  # Triggers envelope reconciliation!
        with NLArchive(self.archive_dir / "drive") as archive:
            _populate_gefs_archive(archive, member_site_clouds=clouds_drive)
            scn = build_v4_scenarios_from_gefs_archive(
                archive,
                live_request=_make_live_request(),
                sites=NL_SITES,
                valid_start_utc=T01_UTC,
                valid_end_utc=T02_UTC,
                decision_cutoff_utc=CUTOFF_UTC,
                now_utc=NOW_UTC,
            )
            self.assertEqual(scn["score_role"], SCORE_ROLE_CLEAR_SKY_ONLY)
            self.assertGreater(scn["reconciled_frames_count"], 0)
            es = resolve_event_success_payload({
                "scenarios": scn,
                "event_visibility": event_vis,
                "session": session,
                "modes": ["continuous_recording"],
                "decision_cutoff_utc": CUTOFF_UTC,
                "as_of_utc": NOW_UTC,
                "plan_mode": "live_plan",
            })
            self.assertEqual(len(es["worlds"]), 31)
            self.assertEqual(es["worlds"][0]["weight"]["exact"], "1/31")
            self.assertEqual(es["worlds"][0]["member_label"], MEMBER_LABELS[0])
            self.assertEqual(es["worlds"][30]["member_label"], MEMBER_LABELS[30])
            self.assertEqual(es["sites"]["gander"]["modes"]["continuous_recording"]["mass"]["pass"]["exact"], "1/1")
            self.assertEqual(es["sites"]["st-johns"]["modes"]["continuous_recording"]["mass"]["fail"]["exact"], "1/1")
            dec = resolve_live_decision_payload({
                "decision_cutoff_utc": CUTOFF_UTC,
                "as_of_utc": NOW_UTC,
                "common_window": {"start_utc": T01_UTC, "end_utc": T02_UTC},
                "home_policy_id": "home",
                "options": base_options,
                "prices": {"preferred_drive_hours": 1, "drive": "0.08", "excess": 0, "wait": 0, "regret": 0},
                "switch_hurdle": "0.15",
                "path_models": ["stationary"],
                "require_all_path_models": False,
                "event_success": es,
                "mode": "continuous_recording",
                "evidence_kind": "provider",
                "plan_mode": "live_plan",
            })
            self.assertEqual(dec["action"], "drive")
            self.assertEqual(dec["recommended_site_id"], "gander")
            self.assertEqual(dec["probability_claim_status"], "uncalibrated-withheld")
            self.assertFalse(dec["silent_fallback_permitted"])

        # Scenario 2: St. John's clear (all 31), Gander overcast (all 31) => STAY wins!
        clouds_stay = {}
        for m in range(GEFS_MEMBER_COUNT):
            clouds_stay[(m, "st-johns")] = (0.0, 0.0, 0.0, 0.0)
            clouds_stay[(m, "gander")] = (100.0, 100.0, 0.0, 0.0)
        with NLArchive(self.archive_dir / "stay") as archive:
            _populate_gefs_archive(archive, member_site_clouds=clouds_stay)
            scn = build_v4_scenarios_from_gefs_archive(
                archive,
                live_request=_make_live_request(),
                sites=NL_SITES,
                valid_start_utc=T01_UTC,
                valid_end_utc=T02_UTC,
                decision_cutoff_utc=CUTOFF_UTC,
                now_utc=NOW_UTC,
            )
            es = resolve_event_success_payload({
                "scenarios": scn,
                "event_visibility": event_vis,
                "session": session,
                "modes": ["continuous_recording"],
                "decision_cutoff_utc": CUTOFF_UTC,
                "as_of_utc": NOW_UTC,
                "plan_mode": "live_plan",
            })
            dec = resolve_live_decision_payload({
                "decision_cutoff_utc": CUTOFF_UTC,
                "as_of_utc": NOW_UTC,
                "common_window": {"start_utc": T01_UTC, "end_utc": T02_UTC},
                "home_policy_id": "home",
                "options": base_options,
                "prices": {"preferred_drive_hours": 1, "drive": "0.08", "excess": 0, "wait": 0, "regret": 0},
                "switch_hurdle": "0.15",
                "path_models": ["stationary"],
                "require_all_path_models": False,
                "event_success": es,
                "mode": "continuous_recording",
                "evidence_kind": "provider",
                "plan_mode": "live_plan",
            })
            self.assertEqual(dec["action"], "stay")
            self.assertEqual(dec["recommended_site_id"], "st-johns")

        # Scenario 3: Missing members (3/31) + close split => ABSTAIN, zero renormalization!
        clouds_abstain = {}
        for m in range(GEFS_MEMBER_COUNT):
            if m in (2, 11, 25):
                clouds_abstain[(m, "st-johns")] = None
                clouds_abstain[(m, "gander")] = None
            elif m < 16:
                clouds_abstain[(m, "st-johns")] = (0.0, 0.0, 0.0, 0.0)
                clouds_abstain[(m, "gander")] = (100.0, 100.0, 0.0, 0.0)
            else:
                clouds_abstain[(m, "st-johns")] = (100.0, 100.0, 0.0, 0.0)
                clouds_abstain[(m, "gander")] = (0.0, 0.0, 0.0, 0.0)
        with NLArchive(self.archive_dir / "abstain") as archive:
            _populate_gefs_archive(archive, member_site_clouds=clouds_abstain)
            scn = build_v4_scenarios_from_gefs_archive(
                archive,
                live_request=_make_live_request(),
                sites=NL_SITES,
                valid_start_utc=T01_UTC,
                valid_end_utc=T02_UTC,
                decision_cutoff_utc=CUTOFF_UTC,
                now_utc=NOW_UTC,
            )
            self.assertEqual(scn["coverage"]["paired_complete_members"], 28)
            self.assertEqual(scn["coverage"]["paired_missing_members"], 3)
            self.assertEqual(scn["coverage"]["paired_input_mass"]["exact"], "28/31")
            self.assertEqual(scn["coverage"]["paired_missing_mass"]["exact"], "3/31")
            self.assertEqual(scn["coverage"]["total_mass"]["exact"], "1/1")
            self.assertFalse(scn["coverage"]["renormalization_applied"])
            es = resolve_event_success_payload({
                "scenarios": scn,
                "event_visibility": event_vis,
                "session": session,
                "modes": ["continuous_recording"],
                "decision_cutoff_utc": CUTOFF_UTC,
                "as_of_utc": NOW_UTC,
                "plan_mode": "live_plan",
            })
            self.assertEqual(
                es["sites"]["gander"]["modes"]["continuous_recording"]["mass"]["unknown"]["exact"],
                "3/31",
            )
            dec = resolve_live_decision_payload({
                "decision_cutoff_utc": CUTOFF_UTC,
                "as_of_utc": NOW_UTC,
                "common_window": {"start_utc": T01_UTC, "end_utc": T02_UTC},
                "home_policy_id": "home",
                "options": base_options,
                "prices": {"preferred_drive_hours": 1, "drive": "0.08", "excess": 0, "wait": 0, "regret": 0},
                "switch_hurdle": "0.15",
                "path_models": ["stationary"],
                "require_all_path_models": False,
                "event_success": es,
                "mode": "continuous_recording",
                "evidence_kind": "provider",
                "plan_mode": "live_plan",
            })
            self.assertEqual(dec["action"], "abstain")
            self.assertIsNone(dec["recommended_site_id"])


    def test_parallel_workers_match_serial_and_skip_archived_slices(self) -> None:
        import threading

        def _make_thread_safe_fetch_and_decode():
            base_fetch, base_decode, req_log = _make_fake_fetch_and_decoder(
                value_fn=lambda m_idx, f_name, lats, lons: np.full(
                    (lats.size, lons.size), float(m_idx) * 2.5, dtype=np.float32
                )
            )
            lock = threading.Lock()
            counter = {"n": 0}

            def _safe_fetch(url: str, headers: dict[str, str]) -> FetchResponse:
                with lock:
                    counter["n"] += 1
                    return base_fetch(url, headers)

            return _safe_fetch, base_decode, counter, req_log

        with NLArchive(self.archive_dir / "gefs-serial") as arc1, NLArchive(self.archive_dir / "gefs-par") as arc4:
            f1, d1, c1, _ = _make_thread_safe_fetch_and_decode()
            s1 = sync_once(
                arc1,
                run_utcs=(RUN_18Z,),
                lead_hours=(6, 12),
                fields=("total_cloud_cover",),
                fetch_fn=f1,
                decoder_fn=d1,
                now_utc=NOW_UTC,
                received_utc=RECEIVED_UTC,
                max_workers=1,
            )
            f4, d4, c4, _ = _make_thread_safe_fetch_and_decode()
            s4 = sync_once(
                arc4,
                run_utcs=(RUN_18Z,),
                lead_hours=(6, 12),
                fields=("total_cloud_cover",),
                fetch_fn=f4,
                decoder_fn=d4,
                now_utc=NOW_UTC,
                received_utc=RECEIVED_UTC,
                max_workers=4,
            )
            self.assertEqual(s1["status"], "ok")
            self.assertEqual(s4["status"], "ok")
            self.assertEqual(c1["n"], c4["n"])
            self.assertEqual(c4["n"], 2 * GEFS_MEMBER_COUNT * 2)  # 2 leads * 31 * (.idx + range)

            for lh in (6, 12):
                valid_s = (datetime.fromisoformat(RUN_18Z.replace("Z", "+00:00")) + timedelta(hours=lh)).strftime("%Y-%m-%dT%H:%M:%SZ")
                r1 = arc1.get_latest_valid(GEFS_SOURCE_ID, "total_cloud_cover", valid_s)
                r4 = arc4.get_latest_valid(GEFS_SOURCE_ID, "total_cloud_cover", valid_s)
                assert r1 is not None and r4 is not None and r1.array is not None and r4.array is not None
                np.testing.assert_array_equal(r1.array, r4.array)

            # Clear checkpoint cursor: already-archived slices must still skip with 0 HTTP calls!
            arc4.update_sync_checkpoint(GEFS_SOURCE_ID, cursor={"completed_run_leads": []}, status="partial")
            c4["n"] = 0
            s_resume = sync_once(
                arc4,
                run_utcs=(RUN_18Z,),
                lead_hours=(6, 12),
                fields=("total_cloud_cover",),
                fetch_fn=f4,
                decoder_fn=d4,
                now_utc=NOW_UTC,
                received_utc=RECEIVED_UTC,
                max_workers=4,
            )
            self.assertEqual(s_resume["status"], "ok")
            self.assertEqual(c4["n"], 0)
            self.assertEqual(s_resume["slices_skipped_cached"], 2)

            for bad_w in (0, -2, 33, True):
                with self.assertRaises(GEFSIngestError) as ctx:
                    ingest_gefs_run_lead(
                        arc4,
                        RUN_18Z,
                        6,
                        fields=("total_cloud_cover",),
                        fetch_fn=f4,
                        decoder_fn=d4,
                        now_utc=NOW_UTC,
                        received_utc=RECEIVED_UTC,
                        max_workers=bad_w,  # type: ignore[arg-type]
                    )
                self.assertEqual(ctx.exception.code, "invalid_max_workers")

    def test_existing_grid_keys_uses_public_api_only(self) -> None:
        import inspect
        from types import SimpleNamespace
        from avalon import nl_gefs_ingest
        from avalon.nl_gefs_ingest import _existing_grid_keys

        self.assertNotIn("_read_conn", inspect.getsource(nl_gefs_ingest))

        with NLArchive(self.archive_dir / "gefs_pub") as arc:
            arc.put_grid_slice(
                source=GEFS_SOURCE_ID,
                field="total_cloud_cover",
                array=np.full((2, 2), 50.0, dtype=np.float32),
                run_utc=RUN_18Z,
                release_utc=RUN_18Z,
                received_utc=RECEIVED_UTC,
                valid_utc=T01_UTC,
                revision="v1",
                units="%",
            )
            # Exposes the public lookup and nothing else, so any private access fails.
            public_only = SimpleNamespace(existing_grid_slices=arc.existing_grid_slices)
            keys = _existing_grid_keys(
                public_only, GEFS_SOURCE_ID, fields=("total_cloud_cover",), run_utc=RUN_18Z
            )
            self.assertEqual(keys, {("total_cloud_cover", RUN_18Z, T01_UTC)})
        self.assertEqual(_existing_grid_keys(object(), GEFS_SOURCE_ID), set())  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
