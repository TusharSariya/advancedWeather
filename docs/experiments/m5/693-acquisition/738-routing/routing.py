"""Acquire one public edition, build the private graph and replay its two public legs."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys


NAME = "newfoundland-and-labrador-261201.osm.pbf"
URL = f"https://download.geofabrik.de/north-america/canada/newfoundland-and-labrador/{NAME}"
SOURCE_BYTES = 259808008
SOURCE_MD5 = "d119203a771a107891ce3c42f1dae109"
SOURCE_SHA256 = "4a8020f157828e6c77eeccc2808606b5648ecceebafc9bd55c2f4272ab9a6711"
IMAGE = ("ghcr.io/project-osrm/osrm-backend"
         "@sha256:733da1be48587358a417750655cc4748bbae9af60e3ace610db68d4febe038d8")
CAR_SHA256 = "9809a111a8fc8c465c2d6ef3208938a2a7c35fab0d3cda407ffa7ff187a96477"
MANIFEST = "manifest.json"
SITES = ("St. John's", "Whitbourne")
POINTS = ("-52.71,47.56", "-53.55,47.42")
PAIRS = ((0, 1), (1, 0))
MAX_SNAP_M = 1500
MAX_SOURCE_BYTES = 512 * 1024**2


def digest(path, algorithm="sha256"):
    with path.open("rb") as file:
        checksum = hashlib.new(algorithm)
        for block in iter(lambda: file.read(1024**2), b""):
            checksum.update(block)
        return checksum.hexdigest()


def verify_source(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing source file")
    if path.stat().st_size != SOURCE_BYTES or digest(path) != SOURCE_SHA256:
        raise ValueError("Source bytes do not match the pinned edition")
    if digest(path, "md5") != SOURCE_MD5:
        raise ValueError("Source bytes do not match the provider checksum")


def download(url, path, limit):
    output = subprocess.check_output(
        ["curl", "-q", "--proto", "=https", "--fail", "--silent", "--show-error",
         "--max-time", "1200", "--max-filesize", str(limit),
         "--output", str(path), "--write-out", "%{http_code}", url],
        text=True,
    )
    if output != "200":
        raise ValueError(f"Unexpected source HTTP status {output}")


def acquire(workspace):
    source = workspace / NAME
    if source.exists():
        raise ValueError("Source already exists, use a fresh private directory to acquire")
    sidecar = workspace / f"{NAME}.md5"
    partial = workspace / "download" / NAME
    partial.parent.mkdir()
    try:
        download(URL + ".md5", sidecar, 1024)
        if sidecar.read_text().split() != [SOURCE_MD5, NAME]:
            raise ValueError("Provider checksum changed")
        download(URL, partial, MAX_SOURCE_BYTES - sidecar.stat().st_size)
        received = datetime.now(timezone.utc).isoformat()
        verify_source(partial)
        partial.rename(source)
    finally:
        partial.unlink(missing_ok=True)
        partial.parent.rmdir()
    print(json.dumps({"source_url": URL, "first_complete_receipt_utc": received,
                      "requests": 2, "download_bytes": SOURCE_BYTES + sidecar.stat().st_size}))


def run_container(graph, script, args=(), mode="ro", capture=False):
    # The CLI cannot pull an absent image. The container can reach only its own loopback.
    cmd = ["docker", "run", "--rm", "--pull", "never", "--network", "none",
           "--platform", "linux/arm64", "-v", f"{graph}:/work:{mode}",
           "--entrypoint", "/bin/sh", IMAGE, "-ec", script, "sh", *args]
    return subprocess.run(cmd, check=True, text=True, capture_output=capture, timeout=1800)


def graph_files(graph):
    files = {}
    for path in sorted(graph.glob("*.osrm.*")):
        if path.is_symlink() or not path.is_file():
            raise ValueError("Unexpected graph file type")
        files[path.name] = digest(path)
    if not files:
        raise ValueError("Missing graph files")
    return files


def build(workspace):
    source = workspace / NAME
    verify_source(source)
    graph = workspace / "graph"
    graph.mkdir()
    input_path = graph / "region.osm.pbf"
    input_path.hardlink_to(source)
    try:
        run_container(graph, """
            test "$(sha256sum /opt/car.lua | cut -d' ' -f1)" = "$1"
            osrm-extract --threads 2 --profile /opt/car.lua --data_version osmosis /work/region.osm.pbf
            osrm-partition --threads 2 /work/region.osrm
            osrm-customize --threads 2 /work/region.osrm
        """, (CAR_SHA256,), mode="rw")
    finally:
        input_path.unlink()
    manifest = {"source_sha256": SOURCE_SHA256, "engine": IMAGE, "algorithm": "MLD",
                "car_sha256": CAR_SHA256, "files": graph_files(graph)}
    (graph / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")


def verify_graph(graph):
    path = graph / MANIFEST
    if graph.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError("Missing graph manifest")
    manifest = json.loads(path.read_text())
    if not isinstance(manifest, dict) or any(manifest.get(key) != value for key, value in (
        ("source_sha256", SOURCE_SHA256), ("engine", IMAGE),
        ("algorithm", "MLD"), ("car_sha256", CAR_SHA256),
    )):
        raise ValueError("Unsupported graph provenance")
    if manifest.get("files") != graph_files(graph):
        raise ValueError("Missing or changed graph file")


def pair_path(service, points, options):
    return f"/{service}/v1/driving/{';'.join(points)}?radiuses=1500;1500&{options}"


def read_responses(graph):
    table = pair_path("table", POINTS, "annotations=duration,distance")
    routes = [pair_path("route", (POINTS[i], POINTS[j]),
                       "overview=false&steps=false&alternatives=false") for i, j in PAIRS]
    result = run_container(graph, """
        osrm-routed --algorithm MLD --threads 2 --ip 127.0.0.1 /work/region.osrm >&2 &
        server=$!
        trap 'kill "$server" 2>/dev/null || true' EXIT
        for attempt in $(seq 1 60); do
            if table=$(wget -q -Y off -T 2 -O - "http://127.0.0.1:5000$1"); then break; fi
            kill -0 "$server" || exit 1
            sleep 1
        done
        test -n "$table"
        printf '%s\n' "$table"
        shift
        for path do
            wget -q -Y off -T 10 -O - "http://127.0.0.1:5000$path"
            printf '\n'
        done
    """, (table, *routes), capture=True)
    records = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    if len(records) != 3:
        raise ValueError("Expected a table and two directed routes")
    return records


def metric(value, *, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("Metric is missing, unreachable or unsupported")
    if positive and value == 0:
        raise ValueError("A directed leg must have a positive metric")
    return value


def summarize(table, outbound, inbound):
    if any(record.get("code") != "Ok" for record in (table, outbound, inbound)):
        raise ValueError("OSRM did not return a complete directed comparison")
    durations = table["durations"]
    distances = table["distances"]
    for matrix in (durations, distances):
        if len(matrix) != 2 or any(len(row) != 2 for row in matrix):
            raise ValueError("Unsupported table dimensions")
        if any(metric(matrix[index][index]) != 0 for index in range(2)):
            raise ValueError("Expected zero diagonal for identity cells")

    source_clock = table.get("data_version")
    legs = []
    for (i, j), reply in zip(PAIRS, (outbound, inbound)):
        if reply.get("data_version") != source_clock:
            raise ValueError("OSRM responses use different source versions")
        route, = reply["routes"]
        snaps = []
        for point, table_point in zip(reply["waypoints"],
                                      (table["sources"][i], table["destinations"][j]), strict=True):
            offset = metric(point["distance"])
            if offset > MAX_SNAP_M or point["location"] != table_point["location"]:
                raise ValueError("Route/table snap exceeded radius or differed")
            snaps.append(offset)
        if len(snaps) != 2:
            raise ValueError("Expected two snaps")
        legs.append({"origin": SITES[i], "destination": SITES[j],
                     "route_duration_s": metric(route["duration"], positive=True),
                     "route_distance_m": metric(route["distance"], positive=True),
                     "table_duration_s": metric(durations[i][j], positive=True),
                     "table_distance_m": metric(distances[i][j], positive=True),
                     "snap_offsets_m": snaps})
    return {"source_edition": NAME,
            "attribution": "© OpenStreetMap contributors (https://www.openstreetmap.org/copyright)",
            "pbf_replication_utc": source_clock, "legs": legs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("acquire", "build", "replay"))
    parser.add_argument("workspace", type=Path, help="existing private directory outside Git")
    args = parser.parse_args()
    workspace = args.workspace.resolve(strict=True)
    if (not workspace.is_dir() or workspace.stat().st_mode & 0o077
            or any((parent / ".git").exists() for parent in (workspace, *workspace.parents))):
        raise ValueError("Use a private, existing directory outside Git (mode 0700)")
    if args.action == "acquire":
        acquire(workspace)
    elif args.action == "build":
        build(workspace)
    else:
        graph = workspace / "graph"
        verify_graph(graph)
        print(json.dumps(summarize(*read_responses(graph)), indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError, KeyError, TypeError) as error:
        print(f"Routing reference unavailable: {error}", file=sys.stderr)
        sys.exit(1)
