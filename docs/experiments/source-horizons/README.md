# Horizons route comparison

Checked 2026-12-21 UTC for #53, parent #50, handoff #18. Documentation research and synthetic tests only; no Horizons query, installation, spend or measured forecast skill. The 79.3° azimuth / 9.0° elevation pair is the issue's rounded reference at St. John's at **00:00**, not a calculation or the **02:00** target result. Neither site's future coverage has been measured.

## Choice and route contract

Use anonymous query API through Astroquery as the simplest candidate. Keep the complete response and request beside the parsed table. A cached identical calculation received before cutoff is the only proposed automatic fallback; otherwise abstain. File submission is useful for long requests, not an independent provider or an excuse to bypass throttling. Interactive tables are a manual cross-check. Current recomputation of a past date is not historical replay.

Evidence below was checked on 2026-12-21 UTC. [Query API](https://ssd-api.jpl.nasa.gov/doc/horizons.html) documents v1.3, JSON/text, URL parameters and a result text envelope. Inspect both transport status and embedded error content; a success envelope alone does not establish usable rows. [File API](https://ssd-api.jpl.nasa.gov/doc/horizons_file.html) documents v1.0, multipart POST with input and format fields, returning text or JSON. Both need complete ephemeris boundaries and parsed rows, not only target descriptive text.

[Interactive application](https://ssd.jpl.nasa.gov/horizons/app.html) is a provider display, not a separate archive. Select observer table, Jupiter 599, Earth coordinate observer, dates and quantity 4; preserve exported settings and full output. A copied pair of angles loses site, model, precision and temporal provenance. Interface revision is unknown. No independent mirror is verified. [System access documentation](https://ssd.jpl.nasa.gov/horizons/) also lists command-line and email access; neither is selected for automation, and neither establishes historical version availability.

[Manual](https://ssd.jpl.nasa.gov/horizons/manual.html): quantity 4 provides azimuth/elevation, degrees, topocentric observer geometry. Use AIRLESS; retain time scale from the output. Observer UT dates on the modern example are UTC; do not apply that conversion indiscriminately to ancient dates. Site elevation is kilometres. These computations exclude terrain and local atmospheric refraction. No pagination cursor is assumed: split large time windows explicitly and verify continuity. Exact route output ceilings and response latency were not established; use small bounded intervals and stop on truncation. Cadence is on demand, not a forecast issue cycle. Output ephemeris/model identifiers must be archived; API version is not the ephemeris edition.

### Reproducible request specification (not executed)

Public illustrative locations: St. John's (-52.71,47.56,0.050 km), Whitbourne (-53.55,47.42,0.050 km), east-positive longitude. The illustrative 0.050 km heights match the #18 reference handoff; they are not surveyed private locations. One query per site:

```text
COMMAND='599'
EPHEM_TYPE='OBSERVER'
CENTER='coord@399'
COORD_TYPE='GEODETIC'
SITE_COORD='-52.71,47.56,0.050'
START_TIME='2027-01-10 00:00'
STOP_TIME='2027-01-10 02:00'
STEP_SIZE='1 h'
QUANTITIES='4'
APPARENT='AIRLESS'
TIME_TYPE='UT'
CSV_FORMAT='YES'
```

For file submission use `!$$SOF` followed by these settings, substituting documented `TABLE_TYPE='OBSERVER'` for `EPHEM_TYPE`; multipart input is the file. Query route URL-encodes the settings and asks for JSON or text. Expected shape is metadata/header, `$$SOE`, dated rows with numeric azimuth/elevation, `$$EOE`, footer; JSON wraps result text plus signature and potentially error. Null/unavailable angles, missing requested epochs, unresolved target, wrong center and incomplete tables are unusable. Preserve original quality markers, precision and units; do not turn masked angles into zero.

## SDK matrix and trace

| Route | Client and maintenance evidence | Coverage and limits |
|---|---|---|
| Query | Python Astroquery, Astroquery Developers; [docs](https://docs.astropy.org/projects/astroquery/en/latest/jplhorizons/jplhorizons.html), [repository](https://github.com/astropy/astroquery), [PyPI](https://pypi.org/project/astroquery/) lists 0.4.12 released 2026-11-30 and BSD-3-Clause | Retrieves and parses observer tables; anonymous. Free software, host costs remain. Recommended client. |
| File | JPL Python requests example in file API documentation | Provider example, not a supported product SDK; no packaged release/licence verified for snippet. Standard multipart transport alone does not validate tables. No adequate maintained file-route product client verified. |
| Interactive | Provider browser UI | Manual display/export, no SDK required. UI assets' separate licence and release are unknown. |
| Saved synthetic fixture | Python standard library json | Local reader only, no retrieval. Network terms inapplicable. |

Provider API docs were searched first, then Astroquery docs, source and registry. No provider-owned packaged Horizons SDK or generated client was established; that is a bounded negative result, not an exhaustive package survey. The file route requires documented multipart access if ever implemented; do not hand-write query HTTP when Astroquery suffices.

Documented pseudocode, **not run**:

```python
from astroquery.jplhorizons import Horizons
q = Horizons(id='599', location={'lon': -52.71, 'lat': 47.56,
                               'elevation': 0.050, 'body': 399},
             epochs={'start': '2027-01-10 00:00',
                     'stop': '2027-01-10 02:00', 'step': '1h'})
payload = q.ephemerides(quantities='4', refraction=False,
                        get_query_payload=True)
# Later authorized integration: preserve raw response using ephemerides_async;
# q.ephemerides(...) returns an Astropy table with AZ/EL degree columns.
```

[Client source](https://docs.astropy.org/projects/astroquery/en/latest/_modules/astroquery/jplhorizons/core.html) maps refraction=False to AIRLESS and builds coordinate settings. It implements parsing errors; client exceptions and empty/masked results still require downstream rejection. Async raw response retention preserves headers absent from the table. First receipt, model-version capture, cache receipt provenance and application-specific User-Agent need integration tests; no claim these metadata survive automatically. Latest docs are development docs, so pin and test the chosen release before adoption.

## Access, rights and dry budget

[Fair-use policy](https://ssd-api.jpl.nasa.gov/) requires serial requests, caching, backoff and an application-specific User-Agent with contact information. A fixed numeric daily quota/reset, guaranteed latency or paid overage tariff was not found. No registered-free, trial-credit or paid tier was documented in the reviewed API pages. Anonymous access requires no documented billing account or eligibility enrolment. Treat the baseline as no advertised provider charge, not a guarantee of zero total cost. No self-hosted equivalent of the complete service was established.

Price date 2026-12-21, USD planning units. For comparison define one lookup = one target/site and three epochs; two-site comparison doubles these quantities. Assume B=10,000 returned bytes per lookup purely for budgeting, not measurement; provider internal bytes read and compute are unknown for every remote route.

| Route | Requests one / 30 days | Returned bytes one / month | Seven-day payload storage | Cost and overage |
|---|---|---|---|---|
| Query | 1 / 30 | B / 30B = 300,000 | 7B = 70,000 bytes | No advertised provider fee; local parse/egress rates unknown |
| File | 1 / 30 | B / 30B, plus small input upload | 7B | Same; multipart overhead unmeasured |
| Interactive | at least 1 / at least 30 | B plus unknown page assets | 7B plus metadata | Same; human time and browser traffic extra |
| Local fixture | 0 / 0 remote | 0 remote | fixture file size | USD 0 incremental provider cost; local compute not metered here |

If hosting is later selected: monthly cost = 30 × CPU_seconds × CPU_rate + 30B × egress_rate + 7B × storage_rate, plus metadata, backups and any uploads. Rates, CPU_seconds and internal read charges are unknown; no trial credit assumed. Overuse can cause throttling/service refusal, not an established paid upgrade. Seven-day payload deletion prevents older exact replay unless lawful longer archives are approved. Public access is not a redistribution licence: dataset retention/redistribution terms were not conclusively verified (attempted SSD disclaimer page unavailable); retain attribution and resolve rights before real data storage/publication. Software BSD terms do not grant payload rights.

## Mapping to #16

[Time contract](../16-snapshot-time/README.md) excludes unknown issue times and currently permits only forecast/observation kinds. Horizons is computed geometry context: **do not silently encode it as an observation or weather forecast**. A context-kind and issue-time exception require separate design approval. Fixture policy below tests receipt cutoff for geometry only; it does not claim schema conformance.

| Contract fields | Mapping and precise gaps |
|---|---|
| provider/product/product_version | JPL / Horizons observer geometry / preserve response model edition, signature API version separately; edition unknown until read |
| grid | Site lon/lat degrees, height km, Earth 399, geodetic convention; no gridded product. Actual datum detail must be retained from header, unknown if absent |
| run/member | Run/init not applicable; deterministic computation, no ensemble |
| variable/units/valid | AZ/EL degree floats, UTC instant per row; retain original time text/scale and conversion evidence |
| issued/published | Source release is not supplied as a forecast issue. Missing fields stay missing; unknown date values remain unknown, never infer from requested epoch or HTTP Date |
| received/receipt_event | Adapter-generated first complete successful receipt UTC plus immutable event ID; unknown receipt disallows replay |
| revision | Provider revision ordering unknown; API version is not a payload revision. Preserve distinct content, abstain on incompatible archived versions |
| schema/policy/snapshot/decision | Adapter-generated immutable IDs, selected slots, cutoff, manifest and exclusions; no native equivalents |
| content/checksum/flags | Retain exact raw response and request; adapter records digest and byte representation, errors, masked values, completeness and time-scale flags |
| rights/retention | Reference and check date required; currently unknown redistribution and retention permissions |

Historical replay needs the actual archived request/result, complete receipt before cutoff, compatible model/site/time and an approved context policy. Requerying today cannot prove past availability. Switching to geocentric angles, another site, refracted output or later revision changes the answer and must fail. File and UI fallback share backend outages; only identical compatible saved context can preserve the answer. Evidence that could reverse recommendation: a maintained file SDK with complete metadata, documented historical version access, clarified rights or failed Astroquery compatibility tests.

## Offline evidence and handoff

[fixture.json](fixture.json) is synthetic, including the issue-supplied reference pair and deliberately invented 02:00 values. [proof.py](proof.py) checks site/units/reference, empty successful envelope, embedded error, geocentric rejection, unknown receipt, late revision, equality cutoff, fallback and outage/over-quota abstention. It cannot validate astronomy or production parser behavior.

Run `python3 -B docs/experiments/source-horizons/proof.py` from repository root. Expected and observed: `PASS 12 synthetic checks`. CSV structure and relative links checked; `git diff --check` passed. #18 receives candidate route, metadata gaps and fixture policy, not permission to implement. Remaining blockers: actual model/header/coverage verification, rights, SDK release integration and context schema decision. No scientific success percentage is inferred.
