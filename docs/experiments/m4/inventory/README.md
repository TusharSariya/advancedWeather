# Source coverage registry (#456)

Audited offline on 2026-12-22 against baseline `a574cfe83689ab2af0e8eaf560ddc6fde3c5c922`.
[Registry](registry.json) preserves all 54 [inventory](../../../research/sources.csv)
rows and all original references. It joins the historical #50 route and disposition
CSVs by product family. WeatherNext dissemination/access, GOES product/archive
routes, eclipse guidance/catalogues, instrument records, and Aurorasaurus
live/historical entries share product families rather than counting as independent
feeds. Within a family, source, route, version and access tier distinguish routes;
duplicate keys stop generation. A family may contain multiple native products:
consumers must retain the historical product version and role rather than assume
that every route supplies interchangeable fields.

The source-assignment planning table was inspected as planning context only; no
future work package is evidence of coverage. No source inventory or historic audit
date was edited. The product route rows preserve original dated access, cost,
version, evidence and limitations without promoting “Keep” or “limited” to verified.

## Results and consumer contract

Every source receives exactly one disposition: 53 documentation-only entries and
one retained-report-only HRDPS entry. Neither disposition establishes a verified
feed. The [M3 handoff](../../m3/walkthrough/README.md) reports a retained real
HRDPS run; this registry has not opened or revalidated its private package bytes.
The [rights report](../../m3/intake/README.md) is receipt-specific and does not
establish rights for other providers. Unknown rights, retention, supported fields,
freshness and geometry remain explicit. Candidate fields remain separate from
reported supported fields. There are no new data captures or accuracy estimates.

`m4.inventory.build_registry(root)` produces JSON-compatible schema version 1.
`load_registry(path, root)` checks cached contents against deterministic current
local evidence and rejects stale or modified caches. It never fetches replacements.
Each source retains its 1-based inventory row, original fields, product ID,
evidence paths, disposition, rights, cost, retention, timing, geometry, quality,
intended view and unresolved gaps. Product records preserve full historical route
and disposition records. Input SHA-256 values identify all read reports and tables.
Python 3.15.2 produced a 392,556-byte metadata registry.
The explicit mapping rejects any changed inventory digest; changing its row ordering
requires reviewing the mapping, not treating row IDs as permanent provider IDs.

The reference test reproduces the published 21:30 NST December 22 values (01:00Z
December 23): St. John's 98.975%, Whitbourne 82.775%, zero numerical baseline
difference. This reads published M3 evidence, not a new decode. Initialization,
unknown actual release, complete receipt and validity remain separate. There is
no new comparison requiring shared hours. These percentages describe cloud, not
observing success. Public illustrative anchors only are included.

## Reproduce and acceptance evidence

From repository root, using Python standard library only:

```sh
PYTHONPATH=poc/map/server python3 -B -m m4.inventory > docs/experiments/m4/inventory/registry.json
PYTHONPATH=poc/map/server python3 -B -m unittest discover -s poc/map/server/m4/inventory -v
git diff --check
```

Five tests passed: 54-row coverage and repeated cache reopening with sockets
denied; missing input fails; stale or malformed cache fails; ambiguous duplicate
route fails; M3 reference values match. JSON parses and linked evidence exists
because generation reads every linked local evidence file. No new dependencies.
External requests 0, new provider bytes 0, spend $0, refresh cadence none; retained
output is public metadata only. This is local reuse, not a remote cache benchmark.
No credentials, private paths, private observations or raw forecast bytes enter
output. Product URLs are existing public documentation references.

Open gates: private retained-byte verification, real coverage for secondary
sources, receipt-specific rights/retention, measured availability, native geometry,
complete-cycle readiness and field calibration. Listings, historical route plans,
failed probes and synthetic fixtures cannot close these gates. #459 and later
consumers should use the disposition and live-feed flag rather than infer readiness
from the existence of a source row. This evidence supports an offline inventory
handoff, not closure of real-capture requirements.
