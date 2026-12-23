"""Offline integration audit for the local Avalon Trip v4 API and browser."""

import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
from fractions import Fraction
import ipaddress
import json
import os
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
import sqlite3
import stat
import sys
from time import perf_counter
from urllib.parse import unquote, urlsplit

from .v4_benchmarks import error_bounds, gap_phase


ENDPOINT = "/avalon/trip-v4"


def _check(condition, message):
    if not condition:
        raise RuntimeError(message)


@contextmanager
def local_guard():
    """Protect every opened store and reject attempted non-loopback networking."""
    original_connect, original_chmod = sqlite3.connect, os.chmod
    opened, blocked = {}, Counter()
    active = True

    def signature(path):
        for suffix in ("-wal", "-shm", "-journal"):
            _check(not path.with_name(path.name + suffix).exists(), "SQLite store needs checkpointing")
        info = path.stat()
        return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    def connect(database, *args, **kwargs):
        raw = os.fsdecode(database)
        if raw.startswith("file:"):
            uri = urlsplit(raw)
            _check(not uri.netloc, "Only local SQLite stores are allowed")
            raw = unquote(uri.path)
        path = Path(raw).resolve()
        if path not in opened:
            try:
                opened[path] = signature(path)
            except FileNotFoundError:
                # Production readers may use the absence of an optional store.
                opened[path] = None
        kwargs["uri"] = True
        return original_connect(path.as_uri() + "?mode=ro&immutable=1", *args, **kwargs)

    def unchanged_mode(path, mode, *args, **kwargs):
        _check(stat.S_IMODE(os.stat(path).st_mode) == mode, "File mode change blocked")

    def loopback_only(event, args):
        if not active or event not in ("socket.getaddrinfo", "socket.connect", "socket.sendto"):
            return
        address = args[0] if event == "socket.getaddrinfo" else args[1]
        host = address[0] if isinstance(address, tuple) else address
        try:
            allowed = host is None or ipaddress.ip_address(host).is_loopback
        except (TypeError, ValueError):
            allowed = False
        if not allowed:
            blocked[event] += 1
            raise RuntimeError("Non-loopback network attempt blocked")

    sys.addaudithook(loopback_only)
    sqlite3.connect, os.chmod = connect, unchanged_mode
    try:
        yield opened, blocked
    finally:
        active = False
        sqlite3.connect, os.chmod = original_connect, original_chmod
        for path, before in opened.items():
            _check(not path.exists() if before is None else signature(path) == before,
                   "Retained SQLite store changed")
        _check(not blocked, "Replay attempted outbound networking")


def default_settings():
    return {
        "version": 1,
        "timing": {"mode": "continuous", "minimumContinuousSeconds": 600,
                   "maxOutboundDriveSeconds": 3600},
        "preferences": {"preferredDriveHours": 1, "switchHurdle": .15,
                        "prices": {"drive": .08, "excess": 0, "wait": 0, "regret": 0},
                        "legacySensitivity": {"strictness": 1, "goalMinutes": 20, "delayWeight": 0}},
        "assumptions": {"pathModels": ["stationary", "advected", "advected-wide", "strips"]},
    }


def opening_parity(result):
    """Compare the real Trip response against the independent opening oracle."""
    opening = result["opening"]
    oracle = gap_phase()["final"]

    def drive_home(case):
        return next(row for row in opening[case]["comparisons"]
                    if (row["candidate"], row["rival"]) == ("drive", "home"))

    for key, expected in (("unknown", "full_margin"), ("bounded", "conditional_margin")):
        _check(drive_home(key)["utility"] == list(map(float, oracle[expected])),
               f"Opening {key} margin disagrees with benchmark")
    for phase, observed_minutes in zip(("early", "late"), oracle["usable_minutes"], strict=True):
        for plan, minutes in zip(("home", "drive"), observed_minutes, strict=True):
            _check(opening["paths"][phase][plan]["quality"] == [int(minutes >= 10)] * 2,
                   "Opening path outcome disagrees with benchmark")
    _check(opening["unknown"]["reversals"][0]["massAtTie"] == float(oracle["tie_weight"])
           and opening["unknown"]["winner"] is None, "Opening tie or abstention disagrees")
    _check(opening["bounded"]["winner"] == "drive" and not opening["bounded"]["clearsSwitchHurdle"],
           "Conditional winner or switch hurdle disagrees")
    control = opening["samplingControl"]
    _check(abs(control["samplingAllowance"] - error_bounds()["allowance"]) < 1e-12
           and drive_home("samplingControl")["adjustedLower"] < 0 and control["winner"] is None,
           "Sampling control disagrees with benchmark")
    return {"unknownMargin": drive_home("unknown")["utility"],
            "conditionalMargin": drive_home("bounded")["utility"],
            "tieWeight": float(oracle["tie_weight"]), "samplingAllowance": control["samplingAllowance"]}


def stop_parity(result):
    expected = {
        "received": ("opening-update", "continue", 1.0, .1),
        "late": ("stale", "return", .4, .1),
        "absent": ("absent", "return", .4, .1),
        "uninformative": ("uninformative", "return", .4, .1),
    }
    rows = result["adaptive"]["choices"]
    for phase in ("early", "late"):
        actual = {row["history"]: tuple(row[field] for field in ("signal", "action", "driveHours", "waitHours"))
                  for row in rows if row["opening"] == phase}
        _check(actual == expected, "Adaptive stop actions or burdens disagree with the fixture")
    _check(len(rows) == 8, "Expected eight distinct adaptive paths")
    return {history: data[1] for history, data in expected.items()}


def retained_parity(result):
    """Read both towns directly and independently tally exact-union compatibility."""
    from m4.wn3.expanded import ALIASES, ExpandedIndex
    from .v4_cloud_inputs import CLOUD_FIELDS

    _check(result["status"] == "available", "The required retained Trip pin is unavailable or expired")
    with ExpandedIndex() as index:
        pins = [row for row in index.snapshots() if row["available_leads"] == list(range(1, 361))]
        _check(len(pins) == 1, "Expected one eligible full retained revision")
        pin = pins[0]
        run = datetime.fromisoformat(pin["run"])
        cells = tuple(cell["id"] for cell in pin["cells"])
        towns = tuple(cell["alias"] for cell in pin["cells"])
        _check(towns == ALIASES == tuple(result["anchors"]), "Retained town order disagrees")
        arguments = dict(run=pin["run"], revision=pin["revision"], cell_ids=cells, fields=CLOUD_FIELDS,
                         start=(run + timedelta(hours=17)).isoformat(),
                         end=(run + timedelta(hours=18)).isoformat())
        _check(all(result[key] == datetime.fromisoformat(value).isoformat() for key, value in
                   (("run", pin["run"]), ("cutoff", pin["receipt"]), ("start", arguments["start"]),
                    ("end", arguments["end"]), ("expires", pin["expires"]))), "Trip used another pin or time window")
        fresh = index.query(cutoff=pin["receipt"], **arguments)
        early = index.query(cutoff=pin["run"], **arguments)
        missing = index.query(cutoff=pin["receipt"], **dict(arguments, revision="0" * 64))

    _check(fresh["counts"]["present"] == 1024 and set(fresh["units"].values()) == {"1"},
           "Expected four native fractions per member, lead and town")
    eligible, paired = Counter(), 0
    for member in fresh["values"]:
        compatible = []
        for hour in member:
            for town, values in zip(towns, zip(*hour, strict=True), strict=True):
                *layers, total = map(lambda value: Fraction(str(value)), values)
                ok = all(0 <= value <= 1 for value in (*layers, total)) and max(layers) <= total <= sum(layers)
                compatible.append(ok)
                eligible[town] += ok
        paired += all(compatible)
    for data, reason in ((early, "late_parent"), (missing, "revision_not_indexed")):
        _check(data["counts"]["present"] == 0 and
               {gap for draw in data["gap_reasons"] for hour in draw for field in hour for gap in field} == {reason},
               "Unavailable inputs supplied unexpected evidence")
    decision = result["decision"]
    support = decision["support"]
    _check(result["members"] == len(fresh["members"]) == 64 and paired == 36
           and support["pairedInputMass"] == paired / 64 and support["pairedMissingMass"] == (64 - paired) / 64
           and support["frames"]["eligible"] == sum(eligible.values())
           and support["frames"]["impossible"] == 256 - sum(eligible.values()), "Native coverage disagrees with Trip")
    _check(set(decision["cases"]) == set(default_settings()["assumptions"]["pathModels"])
           and all(case["missingMass"] == 1 for case in decision["cases"].values())
           and decision["winner"] is None and decision["policies"]["real-trip"] == "unresolved",
           "Trip promoted coverage to an event outcome or lost a hypothesis")
    return {"nativeValues": 1024, "eligibleByTown": dict(eligible), "pairedMembers": paired,
            "earlyPresent": 0, "missingPresent": 0, "eventMissingMass": 1}


def invalid_requests(client, encoded):
    headers = {"content-type": "application/json"}
    cases = (
        (ENDPOINT, b'{"version":1,"version":1}', headers, 400),
        (ENDPOINT, b'{"version":1,"latitude":47}', headers, 400),
        (ENDPOINT, encoded.replace(b'"version": 1', b'"version": true'), headers, 400),
        (ENDPOINT + "?gps=fixture", encoded, headers, 400),
        (ENDPOINT, encoded, headers | {"origin": "https://example.invalid"}, 403),
        (ENDPOINT, b"x" * 2050, headers, 413),
    )
    for path, content, supplied_headers, expected in cases:
        response = client.post(path, content=content, headers=supplied_headers)
        _check(response.status_code == expected, "Malformed Trip request received the wrong status")
        yield len(content), len(response.content)


def peak_rss_bytes():
    value = getrusage(RUSAGE_SELF).ru_maxrss
    return value if sys.platform == "darwin" else value * 1024


def verify(app, *, require_retained, repeats):
    from fastapi.testclient import TestClient

    timings, traffic = [], []
    encoded = json.dumps(default_settings()).encode()
    with TestClient(app) as client:
        first = None
        for _ in range(repeats + 1):
            start = perf_counter()
            response = client.post(ENDPOINT, content=encoded, headers={"content-type": "application/json"})
            timings.append(round((perf_counter() - start) * 1000, 2))
            traffic.append((len(encoded), len(response.content)))
            _check(response.is_success and response.headers.get("cache-control") == "no-store",
                   "Trip request failed or permitted caching")
            if first is None:
                first = response.content
            _check(response.content == first, "Cold and warm Trip responses disagree")
        data = json.loads(first)
        traffic.extend(invalid_requests(client, encoded))

    retained = data["retained"]
    details = retained_parity(retained) if require_retained or retained["status"] == "available" else {"status": "unavailable"}
    return {"opening": opening_parity(data), "stopActions": stop_parity(data), "retained": details,
            "coldMs": timings[0], "warmMs": timings[1:], "peakRssBytes": peak_rss_bytes(),
            "apiRequests": len(traffic), "requestBodyBytes": sum(n for n, _ in traffic),
            "responseBodyBytes": sum(n for _, n in traffic), "providerRequests": 0, "providerBytes": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-retained", action="store_true")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--serve", type=int, metavar="PORT")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    with local_guard() as (stores, blocked):
        from poc.map.server.app import create_app

        app = create_app()
        if args.serve is not None:
            import uvicorn

            uvicorn.run(app, host="127.0.0.1", port=args.serve, access_log=False)
            summary = {"peakRssBytes": peak_rss_bytes(), "providerRequests": 0, "providerBytes": 0}
        else:
            summary = verify(app, require_retained=args.require_retained, repeats=args.repeats)
    print(json.dumps(dict(summary, immutableStores=sum(value is not None for value in stores.values()),
                          blockedNetworkAttempts=sum(blocked.values())), sort_keys=True))


if __name__ == "__main__":
    main()
