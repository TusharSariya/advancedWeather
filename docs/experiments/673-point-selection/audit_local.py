"""Summarize the retained Avalon cache through fixed loopback GETs."""
import hashlib
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from check_fixtures import contains

BASE = "http://127.0.0.1:8864"
VALID = "2026-12-23T01:00:00Z"
EARLIER = "2026-12-22T23:00:00Z"
FIELDS = ("cloud", "low", "mid", "high", "wind", "humidity", "temperature", "precipitation")
POINTS = {
    "stjohns": (-52.71, 47.56),
    "whitbourne": (-53.55, 47.42),
    "interior": (-53.34, 47.38),
    "edge": (-53.35, 47.38),
    "outside": (-51.90, 47.50),
    "masked": (-54.50, 48.50),
}


def read(path):
    with urlopen(BASE + path, timeout=60) as response:
        return response.read()


def summarize(model, field, valid):
    query = urlencode(dict(model=model, field=field, valid=valid))
    frame = json.loads(read("/frame?" + query))
    if "why" in frame:
        print(" ", valid, frame["why"])
        return
    cells = frame["cells"]
    footprints = [c for c in cells if c.get("corners")]
    geometry = [[c["index"], c["lon"], c["lat"], c.get("corners")] for c in cells]
    digest = hashlib.sha256(json.dumps(geometry).encode()).hexdigest()[:12]
    print(" ", valid, frame.get("initialization"), frame.get("statistic"), frame.get("units"),
          "cells", len(cells), "footprints", len(footprints), "null", sum(c["value"] is None for c in cells),
          "geometry", digest, "sites", frame["sites"])
    print(" ", {name: [(c["index"], "masked" if c["value"] is None else "value")
                       for c in footprints if contains(point, c["corners"])]
                for name, point in POINTS.items()})


def main():
    timeline = json.loads(read("/timeline"))
    print("Timeline", timeline["start"], timeline["end"], "now", timeline["now"],
          timeline.get("why", ""))
    for model in ("hr", "wn"):
        for field in FIELDS:
            times = sorted({v for r in timeline["records"] if r["model"] == model and r["field"] == field
                            for v in r["cachedTimes"]})
            print(model, field, len(times), times[:1], times[-1:])
            for valid in dict.fromkeys([VALID, *times[-1:]] +
                                       ([EARLIER] if model == "wn" and field in ("temperature", "humidity") else [])):
                summarize(model, field, valid)
    for path in ("/map.json", "/satellite.json", "/satellite.png"):
        try:
            body = read(path)
            if path.endswith(".json"):
                data = json.loads(body)
                print(path, data["bounds"], len(data.get("features", [])))
            else:
                print(path, "PNG signature", body.startswith(b"\x89PNG\r\n\x1a\n"))
        except HTTPError as error:
            print(path, error.code)


if __name__ == "__main__":
    main()
