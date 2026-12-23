# Newfoundland road graph and local OSRM reference

Issue [#738](https://github.com/TusharSariya/advancedWeather/issues/738) supplies a static driving reference to [#715](https://github.com/TusharSariya/advancedWeather/issues/715) under [#693](https://github.com/TusharSariya/advancedWeather/issues/693). The two illustrative public anchors come from the [#93 routing evidence](../../../source-osm-osrm/availability.md). Results are in [reference.json](reference.json).

## Source and rights

The Geofabrik Newfoundland and Labrador regional extract is the dated edition named `newfoundland-and-labrador-261201.osm.pbf`. The edition date is December 1, 2026. The canonical archive URL and adjacent MD5 sidecar were observed on the regional index. The PBF response carried `Last-Modified: Wed, 02 Dec 2026 00:57:43 GMT`. Actual receipt completed at `2026-12-23T03:14:34Z`. First provider publication remains unknown. Geofabrik clipping can differ from political boundaries. Successful snaps and routing establish coverage for the two tested town-scale points and the connection between them. Road-by-road completeness across Newfoundland and Labrador remains unverified. [Regional archive](https://download.geofabrik.de/north-america/canada/newfoundland-and-labrador/) · [Geofabrik technical documentation](https://download.geofabrik.de/technical.html)

- PBF size is **259,808,008 bytes**. The computed MD5 `d119203a771a107891ce3c42f1dae109` matches the provider sidecar. The retained SHA-256 is `4a8020f157828e6c77eeccc2808606b5648ecceebafc9bd55c2f4272ab9a6711`.
- Four direct source HTTP GETs returned **259,808,737 body bytes** in total. Two preliminary requests to the parent directory returned 329- and 325-byte HTTP 301 bodies. The two canonical URLs returned the 75-byte checksum and the PBF. The script uses canonical URLs directly and permits two calls with a combined hard ceiling of 512 MiB. No retries or redirects are enabled. Documentation and index lookups were separate from the payload transfer.
- Geofabrik describes its public download service as free. This run incurred **USD 0 in provider charges**, with local compute and storage supplied by the existing host. No account, billed access, hosted routing or scheduled refresh was used. The separate Docker tool image has 25,080,579 compressed layer bytes in its registry manifest, including layers already cached. A native-tool trial downloaded 4,883,768 release bytes and 10,887,276 source-archive bytes before the missing native runtime prompted the container approach. [Geofabrik download service](https://download.geofabrik.de/) · [OSRM release](https://github.com/Project-OSRM/osrm-backend/releases/tag/v6.0.0)
- Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/). Geofabrik distributed the regional snapshot. Keep this attribution with derived results. Public distribution of a derived database would require review of the ODbL obligations. The extract and graph stay in the private local directory.

## Rebuild and replay

Use Python 3.10 or later, curl for acquisition, and an existing Docker engine able to run `linux/arm64`. The build used the bundled `/opt/car.lua` in OSRM v6.0.0 and the MLD extract, partition and customize pipeline. The pinned image digest covers the engine and the full Lua profile tree. The build additionally checks the entry profile digest before extraction. [OSRM v6.0.0 backend instructions](https://github.com/Project-OSRM/osrm-backend/tree/v6.0.0) · [OSRM HTTP API](https://project-osrm.org/docs/v5.24.0/api/)

From the repository root, use a private directory outside the checkout. For offline replay of an existing graph, set `routing_workspace` to its retained directory and run only the last two commands. The image must already be cached. The initial pull and optional acquisition are the only networked operations below.

```sh
routing_script=docs/experiments/m5/693-acquisition/738-routing/routing.py
routing_workspace=$(mktemp -d /tmp/advancedweather-routing.XXXXXXXX)
docker pull ghcr.io/project-osrm/osrm-backend@sha256:733da1be48587358a417750655cc4748bbae9af60e3ace610db68d4febe038d8
python3 -B "$routing_script" acquire "$routing_workspace"
python3 -B "$routing_script" build "$routing_workspace"
python3 -B "$routing_script" replay "$routing_workspace" > "$routing_workspace/replay.json"
cmp docs/experiments/m5/693-acquisition/738-routing/reference.json "$routing_workspace/replay.json"
```

The build and replay use `--network none` and `--pull never`. Replay mounts the graph read-only, verifies its manifest and uses HTTP on loopback inside the disposable container. The manifest records the exact input, image, profile, graph algorithm and graph file digests. An interrupted build has no verified manifest and must be retried in a new private directory. If the archive disappears or its bytes differ, reuse requires the retained verified edition. A newer edition needs a separate recorded comparison.

## Results and #715 handoff

OSRM reported the PBF replication timestamp as `2026-12-01T20:58:13Z`, distinct from edition naming and actual receipt. Graph processing took about 35 seconds in the container with two threads. The extract step reported peak memory of 1,126,744,064 bytes. The private graph occupied about 90 MiB on disk.

| Public leg | Route duration | Route distance | Table duration | Table distance |
| --- | ---: | ---: | ---: | ---: |
| St. John's → Whitbourne | 4,179.7 s (69.66 min) | 89,819.2 m | 4,179.7 s | 89,819.2 m |
| Whitbourne → St. John's | 4,112.2 s (68.54 min) | 88,619.2 m | 4,112.2 s | 88,619.2 m |

The modeled outbound leg is 67.5 seconds and 1,200 m longer. Route and table agreed for both directions at the returned precision. The St. John's anchor snapped 11.6 m away and the Whitbourne anchor 491.2 m away, within the selected 1,500 m public-anchor search radius. Route durations begin and end at those graph snaps. The Whitbourne offset is material for evaluating any specific site access. Two offline replays produced the same summary byte for byte.

Use the results as road-network model durations and distances at the retained source edition. Future checks remain open for observed travel times, seasonal and temporary closures, public access, nighttime permission, vehicle constraints, ferry status and elapsed time including waits. A road in OSM establishes mapped topology only. #715 can compare both directions with its timed graph and keep return data unresolved where its independent restrictions or status inputs are missing.

Run focused offline tests with `python3 -B -m unittest discover -s docs/experiments/m5/693-acquisition/738-routing -v`. The tests use invented data to verify directionality, rejection of missing or corrupted inputs, unsupported graph provenance, mismatched response versions and rejection of a null duration.
