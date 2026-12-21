# Interactive observer tables

[Landing](../README.md). Checked 2026-12-21: [provider application](https://ssd.jpl.nasa.gov/horizons/app.html) and [manual](https://ssd.jpl.nasa.gov/horizons/manual.html). No separate documented interactive API was verified; no invented OpenAPI endpoint is provided. The browser is a manual interface to the same calculation service.

Select target 599, coordinate observer on Earth, longitude -52.71 degrees east-positive, latitude 47.56, height 0.050 km; dates 00:00 through 02:00 UTC on 2027-01-10, one hour step, quantity 4 and AIRLESS. Export complete text/settings. A screenshot or copied angles lacks provenance. This is a documented setup recipe, not an executed browser request.

The native format is a report with metadata/header, $$SOE and $$EOE delimiters, time and angle rows; CSV option simplifies parsing but does not remove quality columns or footer. [Query examples](../query-api/examples.json) contain a reduced synthetic export used by [reader](../native.py). It tests numeric degrees and explicit date text; real exports contain additional columns and require a maintained parser. No new local-only HTTP service is claimed. Missing table and malformed rows fail offline. The manual route shares all access, cost, version/replay and rights limitations in [research](../research.md).
