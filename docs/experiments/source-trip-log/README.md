# Trip and setup record research

Checked 2026-12-21 for #97 and parent #50. Handoff to #34 and #37. Recommend a reviewed manual record and retained revisions. The inventory names no device, vendor or remote endpoint. This package defines a synthetic local profile for comparison. No supported HTTP interface can be established from that input, so no OpenAPI service is asserted.

[Schema](record.schema.json), [fixture](fixture.json), [reader](recipes.py), [proof](proof.py) and [routes](routes.csv) provide the handoff. All values and site aliases are fictional. These files contain no private records. No measured forecast skill or field timing accuracy is claimed.

## Native local profile

UTF-8 JSON contains one object per file. Every schema property is required. Unknown timestamps and durations are explicit nulls. Unknown access and outcome use named enum values. Durations are nonnegative minutes. Predicted and actual phases each contain drive, setup, teardown and delay. Ready time uses drive, setup and delay. Teardown belongs to the later return calculation. No timezone-free clock is accepted. UTC timestamps are retained and local display uses America/St_Johns. Revision is a positive integer for the same trip and site. Consent carries the evidence-sharing category. The executable public fixture reader requires synthetic-public and the exact fictional alias vocabulary.

The file reader receives JSON text through read(text) and returns its dictionary with required timing fields preserved. Missing fields, unexpected fields, nested location fields, malformed UTC and invalid duration types fail. Schema validation supplies the full enum/type constraints before semantic use. The reader is an experiment and does not enforce every schema rule. It never opens a remote resource. There is no pagination, authentication, header, status code, rate limit or transport retry for this local format. One append-only version is recorded per edit, with cadence and human entry latency unknown. Partial files are rejected. Retain the previous eligible revision if the primary file is unavailable, otherwise abstain. Unknown receipt excludes a revision from replay.

## Device and client comparison

| Route | Client and evidence | Loss or unresolved condition |
|---|---|---|
| Manual JSON | Python json.load or json.loads, PSF standard library | Human edits can lag events. Keep receipt separately |
| Device export candidate | GPX 1.1 schema from Topografix, XML format reader candidate | Track points alone cannot identify setup, access, consent or observing outcome |
| Retained JSON | Same local reader and immutable revision | A cache preserves entry mistakes and cannot supply a skipped observation |

Primary references checked on the audit date include [Python JSON documentation](https://docs.python.org/3/library/json.html), its linked CPython source, [ZoneInfo documentation](https://docs.python.org/3/library/zoneinfo.html) and [GPX 1.1 schema](https://www.topografix.com/GPX/1/1/). Python is maintained by the PSF/core community under the PSF licence. Its standard library provides decoding and timezone conversion. No third-party client is needed for the proposed manual format. Version and timezone database must be recorded for an operational replay. The locally installed Python passes the synthetic test, which is the only runtime compatibility evidence here.

GPX represents tracks, segments and points in XML using WGS84 coordinates, optional time and elevation, and extension fields. Coordinate and device metadata need separate private handling. No device has been selected and no export is supplied, so its clock accuracy, timezone behavior, extensions, supported SDK, product licence and export limits remain unknown. Device/provider documentation cannot yet be searched by model. This is an explicit research gap. No GPX ingest or parser is claimed by the synthetic record reader. A future specific-device investigation should establish which fields survive export before adoption.

## Cost and availability comparison

| Route | One lookup | Thirty daily lookups | Seven-day retention |
|---|---|---|---|
| Manual or retained JSON | One local file read of B bytes, B bytes returned, O(B) decode | 30B read and returned, plus edits | 7B for one version daily, more if revisions retained |
| Device export | One local file read of D bytes plus unknown export work | 30D plus export work | 7D plus converted records |

Remote request count and network egress are zero for these local examples. CPU and disk rates, currency and hardware cost are unknown as of the audit date. No subscription, trial, billing account, quota reset or overage applies to the synthetic files. Device purchase, cloud-sync pricing and rights cannot be established without a selected product. Local hosting has storage and compute cost. Human entry time is unmeasured. Consent and a lawful retention policy must be established separately for any real records. The synthetic-public profile grants no permission over future observations.

## Time and downstream meaning

For #16, trip/site plus revision identifies the proposed record. start_utc anchors the planned window. Duration units remain minutes. received_utc is local acquisition evidence and would be adapter-generated for real files. It can be unknown. Original issue and publication times are absent and must remain unknown. A manual revision date cannot establish first availability. Actual phases are later observations, unsuitable as earlier planning inputs. Device time is an event clock with unverified drift. Member identity is inapplicable. A skipped site without independent evidence retains unknown outcome. Neither a failure label nor a clear-sky label can be inferred from absence.

Run `python3 -B docs/experiments/source-trip-log/proof.py` from the repository root. Expected and observed cases pass 75 minutes travel plus 15 minutes setup from 20:30 local to 22:00, late revision exclusion, equality at receipt, missing receipt exclusion, retained fallback, empty-cache abstention and top-level/nested location rejection. Validate fixture.json against record.schema.json using the shared JSON Schema environment. These tests exercise the synthetic format. Real export parsing, consent workflow, device timing and field validity remain unverified. Those findings could change the primary route recommendation.

## Availability extension

The [availability review](availability.md) recommends keeping manual planning assumptions, using retained versions as fallback and deferring device exports. [Dispositions](dispositions.csv) cover all three existing routes. The extended [proof](proof.py) tests receipt and identity boundaries for two fictional sites, without asserting forecast coverage or field accuracy.
