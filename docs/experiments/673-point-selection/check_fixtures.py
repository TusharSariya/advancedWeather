"""Executable selection contract examples. Standard library, no network."""
import json
import math
from datetime import datetime, timedelta
from pathlib import Path


def instant(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Missing time zone")
    return parsed


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def contains(point, corners, epsilon=1e-10):
    # The fixture uses small convex polygons in WGS84 [longitude, latitude].
    edges = list(zip(corners, corners[1:] + corners[:1]))
    x, y = point
    distances = [
        (c - a) * (y - b) - (d - b) * (x - a)
        for (a, b), (c, d) in edges
    ]
    return min(distances) >= -epsilon or max(distances) <= epsilon


def valid_polygon(corners):
    if not corners or len(corners) != 4 or len({tuple(p) for p in corners}) != 4:
        return False
    a, b, c, d = corners
    area = sum(x * v - u * y for (x, y), (u, v) in zip([a, b, c, d], [b, c, d, a]))
    return abs(area) > 1e-10


def sample(selection, query, frame):
    if frame["revision"] != selection["revision"]:
        return "superseded_selection"
    if any(frame[key] != query[key] for key in ("model", "field", "grid")):
        return "identity_mismatch"
    valid = instant(query["valid"])
    if instant(frame["valid"]) != valid:
        return "time_mismatch"
    if instant(frame["expires"]) <= instant(query["now"]):
        return "expired"
    receipts = [frame["receipt"], *frame.get("parentReceipts", [])]
    if max(map(instant, receipts)) > instant(query["asOf"]):
        return "after_cutoff"
    if query["field"] == "precipitation":
        interval = tuple(map(instant, frame.get("interval", [])))
        if interval != (valid - timedelta(hours=1), valid):
            return "invalid_interval"
    if "town" in frame:
        if (selection["origin"] != "preset" or selection.get("presetId") != frame["town"]):
            return "town_only"
        value = frame["townValue"]
        return [frame["town"], value] if finite(value) else "masked_cell"
    # Without an independently qualified footprint catalog, incomplete geometry
    # cannot prove that the apparent candidates are the complete set.
    if any(not valid_polygon(cell.get("corners")) for cell in frame["cells"]):
        return "missing_footprint"
    hits = [cell for cell in frame["cells"] if contains(selection["coordinates"], cell["corners"])]
    if not hits:
        return "outside_coverage"
    cell = min(hits, key=lambda hit: hit["id"])
    return [cell["id"], cell["value"]] if finite(cell["value"]) else "masked_cell"


def main():
    data = json.loads(Path(__file__).with_name("fixtures.json").read_text())
    for case in data["cases"]:
        selection = data["selection"] | case.get("selection", {})
        query = data["query"] | case.get("query", {})
        frame = data["frame"] | case.get("frame", {})
        cell_edits = case.get("cells", {})
        frame["cells"] = [cell | cell_edits.get(str(cell["id"]), {}) for cell in frame["cells"]]
        observed = sample(selection, query, frame)
        if observed != case["value"]:
            raise AssertionError(f'{case["name"]}: got {observed!r}, expected {case["value"]!r}')
    print(f'{len(data["cases"])} synthetic selection cases passed')


if __name__ == "__main__":
    main()
