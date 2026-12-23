# M5.5.2 · Spherical cloud-cell sightlines

2026-12-22 · Offline synthetic experiment for [#719](https://github.com/TusharSariya/advancedWeather/issues/719). Uses the airless Whitbourne azimuth and elevation pairs from the [worked comparison](../../../research/README.md). The fixture uses a synthetic origin at latitude and longitude 0°, observer height 50 m, and radius 6,371,000 m. All heights use the same spherical reference surface. The trace stops at 7,500 m above that surface.

## Cell geometry and trace

The [fixture](synthetic-grid.json) defines four native synthetic cells, 18 km wide in a local gnomonic coordinate system aligned at bearing 86.9°. Projected along-axis boundaries put the bank edges at 10,000 and 11,000 m of ground arc along both test bearings. The observer is inside the overhead cell. Cell edges follow great circles through their corners. The baseline has a 1,000–2,000 m low slab in the bank and 3,000–3,700 m middle and 6,000–6,800 m high slabs in the overhead cell.

The [tracer](../../../../poc/map/server/avalon/ray_geometry.py) clips a straight ray against each cell's inward-facing edge planes through Earth's centre. Within a cell, crossing a spherical shell of radius $R + h$ solves $\lVert P + td\rVert^2 = (R + h)^2$, with observer vector $P$, unit ray $d$, and slant distance $t$. It returns intervals in increasing distance. Each interval records the native cell ID, entry, exit and length in slant metres, and separate sets of occupied and uncertain layers. Missing footprint intervals carry an explicit grid gap. A ray lying on a footprint boundary has unresolved ownership. An empty layer tuple means the supplied fixture represents the entire column as unoccupied.

## Expected and actual results

The 78.7° azimuth, 8.4° elevation ray should intersect the low bank. The 95.1° azimuth, 23.6° elevation ray should pass above it. The lengths below are computed from the synthetic fixture and rounded independently to the nearest millimetre.

| Ray elevation | Cell | Entry (m) | Exit (m) | Length (m) | Occupied layer |
| --- | --- | ---: | ---: | ---: | --- |
| 8.4° | overhead | 0.000 | 1,010.875 | 1,010.875 | |
| 8.4° | approach | 1,010.875 | 10,110.871 | 9,099.996 | |
| 8.4° | bank | 10,110.871 | 11,122.218 | 1,011.347 | low |
| 8.4° | far | 11,122.218 | 49,701.148 | 38,578.930 | |
| 23.6° | overhead | 0.000 | 1,091.354 | 1,091.354 | |
| 23.6° | approach | 1,091.354 | 10,920.292 | 9,828.938 | |
| 23.6° | bank | 10,920.292 | 12,013.148 | 1,092.856 | |
| 23.6° | far | 12,013.148 | 18,552.173 | 6,539.025 | |

Zenith should stay in the native overhead cell for every bearing. All five tested bearings produced identical traces and recovered the independently listed overhead intervals after subtracting observer height. The middle slab spans slant distance 2,950–3,650 m (700 m) and the high slab spans 5,950–6,750 m (800 m). The unoccupied intervals cover 0–2,950, 3,650–5,950 and 6,750–7,450 m.

Varying the bank heights changes the result as expected. A higher base or lower top clears the low ray. Moving both bounds into the original intersection reduces its length. A top alone leaves the possible portion of the layer unknown.

| 8.4° bank case | Base (m) | Top (m) | Actual occupied length (m) | Actual unknown length (m) |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 1,000 | 2,000 | 1,011.347 | 0.000 |
| Raised base | 1,750 | 2,000 | 0.000 | 0.000 |
| Lowered top | 1,000 | 1,500 | 0.000 | 0.000 |
| Shorter intersection | 1,550 | 1,625 | 507.819 | 0.000 |
| Top only | unknown | 2,000 | 0.000 | 1,011.347 |

Removing the bank cell from the grid should make coverage incomplete. The actual trace retains an unknown `outside_grid` interval from 10,110.871 to 11,122.218 slant metres. A top-only case retains the cell ID and records the low layer in `unknown_layers` over the same distances.

Run from the repository root with Python 3.10 or newer. Seven focused tests passed offline and cover the table lengths for the uncertain bounds, both ray controls, the native overhead comparison, missing coverage, exact geometric horizon, overlaps and coincident edges.

```sh
python3 -B -m unittest poc.map.server.avalon.test_ray_geometry -v
```

## Limits and handoff

Curvature is geometric. At the airless horizon, the ray starts tangent to the observer's radius, then climbs relative to spherical shells as distance increases. Its initial vertical rate is zero, so small angular changes can substantially shift distant crossings. Actual near-horizon paths also depend on atmospheric refraction and local terrain. This experiment has no refractivity profile, terrain horizon, or minimum elevation validated for real observations.

The cell model assumes convex great-circle footprints and constant radial bounds within each cell. Native projected provider edges and real cloud boundaries may require different geometry. Retained provider coverage, datum conversion, real layer bounds, and near-horizon refraction remain open. The fixture models geometry only. HRDPS liquid-water content and optical loss are outside its scope. [M5.5.3](https://github.com/TusharSariya/advancedWeather/issues/720) can consume the ordered intervals with cell IDs, resolved layer names and unknown flags.
