"""Compare synthetic upper-cloud branches over a pinned forecast, offline."""

import json
from pathlib import Path

from m3.motion import measure
from m3.scans import utc


def matcher_input(scan, navigation):
    if scan is None:
        return None
    size = navigation["size"]
    cloud = {tuple(cell) for cell in scan["upper_cloud_cells"]}
    masked = {tuple(cell) for cell in scan["unusable_acm_cells"]}
    return {
        "evidence": "synthetic",
        "projection": navigation["projection"],
        "id": scan["id"],
        "valid_at": scan["acquired_at"],
        "issued_at": scan["released_at"],
        "received_at": scan["received_at"],
        "mask": [[int((x, y) in cloud) for x in range(size)] for y in range(size)],
        "quality": [[int((x, y) in masked) for x in range(size)] for y in range(size)],
    }


def replay(fixture, scans, *, expires_at=None):
    cutoff = utc(fixture["cutoff"])
    valid = utc(fixture["valid_at"])
    expiry = utc(expires_at or fixture["update_expires_at"])
    if fixture["evidence"] != "synthetic" or valid <= cutoff:
        raise ValueError("requires a synthetic fixture and a future comparison")
    navigation = fixture["navigation"]
    weights = fixture["assumed_weights"]
    baseline = fixture["unchanged"]
    unique = {}
    gap = None
    for scan in scans:
        if unique.setdefault(scan["id"], scan) != scan:
            gap = "conflicting_scene_identity"

    ordered = sorted(unique.values(), key=lambda scan: utc(scan["acquired_at"]))
    if len(ordered) > 2:
        raise ValueError("fixture expects one predefined scene pair")
    first, second = [matcher_input(scan, navigation) for scan in (ordered + [None, None])[:2]]
    result = measure(first, second, fixture["cutoff"])
    if gap is None:
        if cutoff >= expiry or valid >= expiry:
            gap = "expired_update"
        elif result["status"] == "withheld":
            gap = result["reason"]
        elif (valid - utc(second["valid_at"])).total_seconds() != result["elapsed_seconds"]:
            gap = "unsupported_horizon"

    branches = {name: baseline for name in weights}
    ledger = {}
    displacement = None
    if gap is None:
        dx, dy = result["dx_cells"], result["dy_cells"]
        displacement = {"dx": dx, "dy": dy, "interval_seconds": result["elapsed_seconds"],
                        "support_cells": result["support_pixels"]}
        for name, (shift_x, shift_y) in {"motion": (dx, dy), "persistence": (0, 0)}.items():
            values = []
            for (x, y), original in zip(fixture["cells"], baseline, strict=True):
                px, py = x - shift_x, y - shift_y
                upper = None
                if (0 <= px < navigation["size"] and 0 <= py < navigation["size"]
                        and second["quality"][py][px] == 0):
                    upper = bool(second["mask"][py][px])
                values.append({
                    **original,
                    "upper_cloud": upper,
                    "lower_observation": None,
                    "lower_update_gap": "upper_cloud_occlusion" if upper else "no_lower_layer_evidence",
                })
            branches[name] = values
        for scan, used_by in zip(ordered, (["motion"], ["motion", "persistence"]), strict=True):
            acquired = utc(scan["acquired_at"])
            ledger[scan["id"]] = {
                "used_by": used_by,
                "acquired_at": scan["acquired_at"],
                "released_at": scan["released_at"],
                "received_at": scan["received_at"],
                "age_at_cutoff_seconds": int((cutoff - acquired).total_seconds()),
                "age_at_valid_seconds": int((valid - acquired).total_seconds()),
            }

    return {
        "evidence": fixture["evidence"],
        "cutoff": fixture["cutoff"],
        "valid_at": fixture["valid_at"],
        "expires_at": expiry.isoformat(),
        "navigation": navigation,
        "upper_height_km_assumed": fixture["upper_height_km"],
        "quality": {"ACM": "synthetic DQF 0 usable, 1 masked", "C13": "absent", "HT": "absent"},
        "cells": fixture["cells"],
        "gap": gap,
        "displacement_cells": displacement,
        "assumed_weights": weights,
        "effective_weights": weights if gap is None else {"motion": 0, "persistence": 0, "unchanged": 1},
        "branches": branches,
        "observations": ledger,
    }


if __name__ == "__main__":
    fixture = json.loads(Path(__file__).with_name("fixture.json").read_text())
    first, second = fixture["scans"]
    print(json.dumps({
        "paired": replay(fixture, [first, second]),
        "duplicate_pair_matches": replay(fixture, [first, second, second]) == replay(fixture, [first, second]),
        "missing_scan": replay(fixture, [second]),
        "expired_update": replay(fixture, [first, second], expires_at=fixture["valid_at"]),
    }, indent=2, sort_keys=True))
