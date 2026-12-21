# HRDPS field investigation (#22)

Checked 2026-12-21 UTC, parent #5, handoff to #23. Three real public fields fully unpacked with ecCodes 2.50.2 (Python eccodes 2.51.0); six nearest-cell values retained in [extract.json](extract.json). These are forecasts, not observed fog skill. Reviewed [#52 evidence](../source-hrdps/research.md). No shared source inventory was changed under this bounded assignment.

## Discovery and timing

Anonymous HTTPS root `https://dd.weather.gc.ca/` listed dated directories. Inspected current-day 00/001 then 12/001. [Filtered 12 UTC listing](listing.txt) records all three files; listing observation was after 18:19 UTC. The decoded 00 UTC run is an intentionally older semantic sample, **not** eligible as the latest forecast. The 12 UTC listing alone does not establish a complete decoded cycle. No whole-cycle readiness claim is made.

[Provider specification](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_hrdps/readme_hrdps-datamart_en.md) specifies 00/06/12/18 UTC runs, hourly leads through 048, and a rotated 2540 × 1290 grid. At acquisition the latest initialized cycle was 18 UTC, but its readiness was not tested; no publication SLA was verified. 12 UTC + PT001H = 13 UTC the same day. The older day's apparently valid directory fails the required-run check in [proof.py](proof.py).

Exact URIs, response headers, complete acquisition timestamps and byte lengths are in the extract. Total downloaded field bytes: 3,641,665. Last-Modified for 00 TCDC was 03:01:43 and for both visibility fields 02:55:14: offsets from initialization 3h01m43s and 2h55m14s. These are modification offsets, not measured first delivery delays. Complete receipt occurred around 18:19:39 UTC, so first availability is unknown and bounded above by receipt; listing time must never stand in for usable receipt. No historical decision may use this receipt before then.

## Dictionary and quarantine

[Official variable table](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/assets/csv/HRDPS_Variables-List_en.csv) supplies names and units below. ecCodes returns `unknown` for shortName/name/units on all three; retain numeric identifiers and provider mapping, never infer from a substring.

| Name | Provider meaning/unit | Decoded discipline/category/parameter; master/local table | Level and disposition |
|---|---|---|---|
| TCDC | Total cloud cover, % | 0/6/1; 4/1 | Surface; candidate total-cloud feature using documented percent mapping, not low cloud or a calibrated success probability |
| VISLFG | Visibility through liquid fog, m | 0/19/33; 27/1 | GRIB surface type `sfc`, scale 0/value 2; table says 2 m above ground. Quarantine level conflict and diagnostic interpretation |
| VISIFG | Visibility through ice fog, m | 0/19/34; 27/1 | Same level conflict; quarantine; not general METAR visibility |

All generating process identifiers are 50, type 2, centre cwao. All are instantaneous template 0. TCDC lead is 1 with hour unit 1; visibility is 60 with minute unit 0. All decode to 2026-12-21 01:00 UTC. Treating every forecastTime as hours would be wrong. Diagnostic thresholds and whether 10000 visibility represents a cap remain unresolved; do not interpret it as an exact unobstructed distance. [Provider WEonG technical note](https://collaboration.cmc.ec.gc.ca/cmc/cmoi/product_guide/docs/tech_notes/technote_weong-hrdps_e.pdf) is a follow-up reference, not verified algorithm evidence here.

Grid: rotated_ll, southern pole (-36.08852,245.305142), angle 0, i positive, j positive. ecCodes nearest-cell transformation returns geographic coordinates; do not interpret grid indices as ordinary longitude/latitude. Public illustrative town points, not private observing sites:

| Requested point | Actual cell lat/lon | Flat index | TCDC raw | VISLFG raw | VISIFG raw |
|---|---|---|---|---|---|
| St John's 47.56,-52.71 | 47.558944,-52.704780 | 2552475 | 100 | 10000 | 10000 |
| Whitbourne 47.42,-53.55 | 47.408556,-53.552440 | 2494042 | 100 | 10000 | 10000 |

Cloud percent may be divided by 100 for a fraction; documented visibility metres may be divided by 1000 only after semantic quarantine resolves. No scalar rotation is required; wind vector rotation is outside scope. The decoder missingValue is 9999, a decoder sentinel, not evidence that every raw 9999 is missing. Bitmap is absent and numberOfMissing is zero in these samples. Future missing bitmap cells become null, never zero cloud. Missing or corrupt files produce unavailable data. An explicitly allowed stale fallback retains original run/receipt timestamps and a stale flag; it cannot satisfy a fresh-run requirement. Otherwise abstain.

## Reproduction and acceptance

From repository root (network opt-in, three files capped at 5 MB each, no retries):

```sh
uv venv /tmp/hrdps22-env
uv pip install --python /tmp/hrdps22-env/bin/python eccodes==2.51.0
/tmp/hrdps22-env/bin/python docs/experiments/22-hrdps-fields/decode.py
python3 -B docs/experiments/22-hrdps-fields/proof.py
```

[decode.py](decode.py) holds exact dated URLs; they will expire. Rediscover a current dated directory manually and update run/path together for a future investigation. Expected/observed decode output: `PASS: three real fields fully unpacked and two Avalon cells per field`. Offline proof: `PASS: 11 checks (synthetic failures; real metadata consistency)`. Tests cover synthetic 404, HTML corruption, truncation, partial HTTP status, stale day, 12+001 timing, zero versus bitmap missing, timestamp-preserving fallback and all real field time metadata. Synthetic failure cases are not observed service failures; real missing-value decoding remains unverified because these fields have no missing cells. The envelope check is only a transport guard; full ecCodes unpack is the real decoder check.

All three dictionary rows and real extraction delivered. Remaining gaps: unresolved visibility level/thresholds, independent projection cross-check, real missing bitmap example, first publication latency and latest complete-cycle determination. #23 may experiment with documented TCDC percent as total cloud using explicit mapping and eligible receipt timestamps; visibility and low-cloud claims remain blocked. No production adapter or observing-skill claim is delivered.

Data Source: Environment and Climate Change Canada. Contains information licenced under the [ECCC Data Server End-use Licence v2.1.1](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/licence/readme_en.md), inspected before retrieval; royalty-free reuse with attribution, no endorsement. Only small derived metadata/cells retained, no raw grids. [Free service usage policy](https://eccc-msc.github.io/open-data/usage-policy/readme_en/) reviewed through #52; no paid or credentialed operation, bulk download, recurring job or deployment.
