# STJ magnetic access comparison

Checked 2026-12-21 UTC for #80, parent #50, handoff #28. Public documentation and synthetic examples only. Prefer ObsPy for FDSN measurements after validating station metadata and scaling. Preserve compatible local records for outages, otherwise abstain. A magnetic disturbance cannot establish an aurora sighting.

## Routes and semantics

| Route | Shape and evidence | Limits |
|---|---|---|
| FDSN observations | [NRCan data guide](https://www.spaceweather.gc.ca/data-donnee/geomag/sd-en.php) documents C2 network, R0 internet and R1/R2 satellite delivery, UFX/UFY/UFZ/UFF minute channels | Query waveform and station services separately. Preserve network, station, location, channel, epoch, sample interval and calibration. Mirrored transmissions are not independent measurements |
| Hourly archive | [Format guide](https://www.spaceweather.gc.ca/data-donnee/geomag/indices/si-hrinfo-en.php) describes station, UTC date, hour 01–24, X/Y/Z ranges, means, rates and deviations | Hour 01 covers 00–01 UTC. Values 9999/99999 are missing. Range/mean/deviation units nT, rate nT/min. Computation within 15 minutes is a target, not receipt evidence. Provisional, year directories |
| Review and forecast | [STJ guide](https://spaceweather.gc.ca/forecast-prevision/short-court/sfst-6-en.php?obs=STJ) links latest review and forecast | Derived largest X/Y hourly range, distinct from raw components. A latest file may overwrite history. Native payload layout and revision identifiers unverified |
| Observatory plots | [Station listing](https://www.spaceweather.gc.ca/service-pipeline/se-pip-psp-en.php) locates STJ at 47.595°, 307.323° east | Display/context only. Convert longitude to −52.677° if needed. Do not use town coordinates as the instrument position |

All links checked on the date above. No numeric payload fetched. Archive completeness, FDSN response units, waveform quality flags, service version, request ceilings, pagination and rate limits need verification. Split bounded time windows, reject missing channels or metadata, partial responses and service errors. A display refresh date cannot establish data freshness.

## Clients

| Candidate | Maintenance and licence evidence | Use |
|---|---|---|
| ObsPy Python FDSN client, ObsPy team | [1.5.2 documentation](https://docs.obspy.org/packages/obspy.clients.fdsn.html), [repository and changelog](https://github.com/obspy/obspy), LGPL v3 | Retrieves waveform Stream and station Inventory. NRCAN is a listed provider. Preferred protocol client, actual C2/STJ behavior untested |
| GeomagPy Python, geomagpy maintainers | [Repository](https://github.com/geomagpy/magpy), BSD-3-Clause, documentation describes continuing development | Local IAGA/WDC and other format reader. Native hourly-range compatibility unverified. It cannot be assumed to decode arbitrary NRCan text |
| Hourly/review files | No dedicated packaged client found in NRCan guidance or the two client repositories searched | Standard Python text decoding plus explicit validated schema may be needed. No numeric automation until the field layout is verified |
| Plots | Browser | No numeric client recommended |

No provider-owned SDK or generated client was verified. Software fees were not identified. Authentication and service costs must be checked independently. Example SDK trace, unexecuted, is Client("NRCAN"), get_stations(network="C2", station="STJ", level="response"), followed by get_waveforms("C2","STJ","R0","UFX",start,end). Inspect response calibration and physical units before interpreting numbers. Retain complete raw files, metadata and receipt times. Catch no-data, timeout and service errors and preserve gaps. Do not silently fill missing intervals or apply arbitrary nT scaling. A local JSON fixture is read by Python json.load only.

## Dry cost and rights

Simplest public baseline is an anonymous documented station lookup. A numeric workflow needs at least one metadata request and one waveform request per window, with unknown discovery overhead. If metadata is cached and valid, 30 daily lookups require 31 requests plus retries. Without caching use 60. Let M be metadata bytes and B a daily response. Transfer is M+30B or 30(M+B), seven-day storage M+7B, and decoding O(samples). For one-hour, one-minute samples, 60 assumed float64 numbers occupy 480 bytes before headers, calibration and encoding. That is decoded size only.

Hourly archive requests may fetch an entire year or file. Let H be that file size, then 30H transfer without cache; parsed output is smaller and unknown. Review/display requests similarly cost 30D bytes and 7D retained bytes for document size D, if retention is permitted. No published provider charge, free-tier quota, reset period, paid upgrade or trial credit was verified. Currency and pricing date are therefore unknown, not a zero-price quote. Local egress/storage/compute cost depends on host. Self-hosting a reader cannot reproduce provider observations. A quota failure stops retrieval or uses an eligible archive. Payload storage and redistribution terms remain unresolved, so only synthetic records are included. No account or billing changes.

## Mapping and acceptance

Provider/product and service version map to #16 identity. Station/channel/location and calibration epoch replace grid assumptions. Hourly date and hour map to a half-open UTC validity interval. Forecast issue time and observed measurement time are distinct. Publication and revision order stay unknown unless evidenced. Complete receipt is adapter-generated. Member is inapplicable to observations. Preserve provisional/final flags and missing codes. #16 needs an observation-specific rule and station metadata rather than guessed forecast initialization or member values.

[fixture.json](fixture.json) supplies provisional STJ X perturbation 20 nT and a late final correction, with invented revision ordering. It also includes a separate regional forecast. [proof.py](proof.py) preserves station, component, valid time and roles, selects the original at 00:00 UTC, permits correction at 00:10, rejects unknown receipt and null sentinels, and abstains without eligible fallback. The synthetic perturbation is not claimed to be a raw waveform field or an hourly range.

Run python3 -B docs/experiments/source-stj/proof.py from the root. Expected and observed PASS. CSV shape, relative links and whitespace checked. SDK execution, measured latency, current station coverage and forecast parsing remain untested. #28 should confirm these before adopting the client or interpreting local disturbance.

## Native service contracts

| Surface | Contract and client | Coverage |
|---|---|---|
| FDSN station and dataselect | [FDSN folder](fdsn/README.md), ObsPy | Selected GET OpenAPI, bound XML/error examples, binary declaration and opt-in recipe |
| Hourly archive | [Logical record](hourly/README.md), local reader | Typed synthetic record, nulls and midnight test, native byte framing unverified |
| Review/forecast and plots | [Gaps](hourly/README.md) | Documented roles, no invented endpoints |
| Original synthetic selection | [Proof](proof.py) | Cutoff, correction, fallback and roles |

Run the source proof from the repository root. Generate with generate.py PATH_TO_SHARED_TOOLS in an environment with validator dependencies, then validate the fdsn folder with scripts/source_contracts/validate.py. No requests occur during generation, import or default recipe execution. Examples are synthetic and actual SDK/wire compatibility remains untested.

## Availability extension

Keep STJ for magnetic context and offline testing. Use hourly archives for retrospective covariates and defer automated forecast scoring. The [availability review](availability.md) separates the documented 24-hour hourly forecast from past observations, unknown issuance cadence and missing vintage evidence. See [route recommendations](dispositions.csv) and the [offline checks](availability_check.py).
