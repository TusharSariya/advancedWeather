# Bounded WeatherNext 3 native acquisition

2026-12-23 UTC · #737, part of #690 · Live capture and local replay complete.

The target is one synoptic WeatherNext 3 initialization from the canonical `res_0p1` ensemble, using 64 native members and eight fields for St. John's and Whitbourne through lead 360. Pin each GCS object generation separately. The readiness sentinel identifies the chosen initialization and group. Its creation time is retained separately from complete local receipt and valid time. Provider release remains unknown. The [prior three-lead capture](../../m4/wn3/README.md) informed the layout and codec profiles. The retained metadata matches all eight field profiles, and the new reader decodes its seven retained axes. It provides no evidence of new-run coverage.

## Preflight

The [provider access guide](https://developers.google.com/weathernext/guides/gcs) identifies the ensemble bucket as Requester Pays in `us-east1`, with Standard storage for the canonical layout. The [dissemination schedule](https://developers.google.com/weathernext/guides/dissemination) identifies 00, 06, 12 and 18 UTC cycles as the 360-hour candidates. Require a real readiness sentinel and coordinate values confirming complete readiness. Published times are scheduling estimates.

The transport uses only Cloud Storage JSON API object GETs, one connection per request. Select the requested shard coordinates from the decoded axes and use the indexed ranges shared by both towns. The supported layout uses 15 blocks of 24 leads, eight field shards per block, and eight three-lead inner ranges per field shard. Require a matching generation and exact Content-Range before consuming any shard bytes. Unsupported encoding, missing ranges, a full response to a range request, or transport uncertainty stop the session. [Objects.get](https://cloud.google.com/storage/docs/json_api/v1/objects/get)

| Operation | GETs | Maximum response body bytes |
| --- | ---: | ---: |
| Readiness, consolidated metadata and seven axes | 17 | 8,536,073 |
| Field shard metadata | 120 | 1,966,200 |
| Field shard indexes | 120 | 1,106,400 |
| Inner chunk ranges | 960 | 1,493,007,360 |
| **Total** | **1,217** | **1,504,616,033** |

The eight control media requests each allow 1 MiB. Metadata envelopes reserve 16,384 bytes plus one overflow-detection byte. Each 9,220-byte index carries a CRC32C. Each selected float32 Blosc frame is capped at 1,555,216 bytes including framing. These are application response-body bounds. Network and provider billing may count wire bytes that arrive before cancellation.

The proposed aggregate reservation is USD 12.20 for at most 1,220 attempts, 2 GiB of application bodies and 30 minutes. At Google Cloud public USD rates reviewed 2026-12-23 UTC, Standard regional Class B is USD 0.0000004 per flat namespace operation or USD 0.0000005 per hierarchical operation. The published internet transfer tier for Canada is USD 0.12/GiB and Standard retrieval is USD 0. The 2 GiB and 1,220-operation estimate at the higher Standard request rate is about USD 0.241 before taxes and currency conversion. The one-cent-per-attempt reserve is conservative. The applicable billing target, identity, currency, taxes, rights and total M5 capacity require confirmation before live acquisition. [Google Cloud Storage pricing](https://cloud.google.com/storage/pricing)

## Operator procedure

Keep the plan, credential, M5 aggregate ledger, object envelopes and paired paths outside Git. Verify the entitled identity and explicit prior Requester Pays project. Follow the applicable [WeatherNext licence](https://developers.google.com/weathernext/guides/disclaimers) for the selected run and set a private expiry of at most seven days within the confirmed rights. Delete retained restricted inputs and outputs when rights expire. The script rejects expired reads. It does not schedule deletion.

Use a mode-0600 private JSON plan containing `initialization` (ISO UTC), `horizon` (1–360), `billing_project`, `billing_and_rights_verified` (boolean), `deadline_epoch` and `expiry_epoch` (Unix seconds), and `archive` (absolute path to an existing mode-0700 directory). Obtain the approved ledger reservation once. Each attempt appends a pending row before opening a connection. A process interruption leaves it pending, and a failed session keeps the reservation charged until provider billing review. Start the private bootstrap only once for all M5 operations. It does not touch the M4 ledger.

```sh
export PYTHONPATH=poc/map/server
script=docs/experiments/m5/690-acquisition/acquire.py
python -B "$script" ledger-init
python -B "$script" reserve --plan "$private_plan"
python -B "$script" live --plan "$private_plan" --output "$private_output" < "$private_token_file"
python -B "$script" replay --plan "$private_plan" --output "$private_replay"
```

Use an existing restricted Python environment with NumPy, Numcodecs and google-crc32c. Keep live stdout for the redacted counts and use the same immutable plan in replay. The output paths must already exist with mode 0700. Replay uses the retained requests and digests without a credential or ledger. Maximum provider replay requests are zero. Compare identical band files locally. Each band contains original members, leads, per-town cells, units, null masks and parent object generations/digests. The envelope cache is the handoff to an independent decoder. A null value leaves that lead incomplete, though it remains available to inspect with its mask. A missing required input stops subsequent bands. Completed bands are written incrementally and retained privately.

## Local verification

```sh
PYTHONPATH=poc/map/server:docs/experiments/m5/690-acquisition \
  python -B -m unittest discover -s docs/experiments/m5/690-acquisition -v
```

Five synthetic tests pass. They exercise two adjacent bands with 25 leads, masks, paired range reuse, 121 fake requests and identical replay with zero additional requests. They reject corrupt or expired cache entries, offline misses, unsupported layouts, full range responses, short bodies, changed generations, duplicate headers, overlapping attempts and aggregate budget overflow.

## Acquisition results

The single approved session followed the #699 estimate and used the existing entitled personal identity with the explicitly verified Requester Pays billing project. Provider access and the returned Standard-class canonical objects confirmed source identity. The [Google WeatherNext terms](https://developers.google.com/weathernext/guides/disclaimers) permit internal use under the terms applicable to each valid time. Retention and replay stayed private.

| Check | Observed |
| --- | --- |
| Initialization and resolution | 2026-12-22 18:00 UTC, canonical 0.1° native ensemble |
| Sentinel creation | 2026-12-23 01:34:24.565 UTC |
| Completed receipt | First band 2026-12-23 03:24:05.716 UTC, all 15 bands 2026-12-23 03:36:28.114 UTC |
| Valid times | Hourly from 2026-12-22 19:00 UTC through 2027-01-06 18:00 UTC |
| Selected native coverage | 360/360 qualified leads, 64 ordered members, 8 fields and both towns. All 368,640 expected values present |
| Provider attempts and body bytes | 1,217 GETs, 943,234,319 bytes, zero retries and zero unresolved attempts |
| Ledger | USD 12.20 reserved within the shared USD 20 M5 ceiling. At published Standard rates the observed operations and body bytes imply approximately USD 0.106 before taxes and currency conversion. Provider billing reconciliation remains open |
| Offline replay | 15/15 retained bands reproduced byte for byte, zero provider requests and zero byte changes to the M5 ledger |
| Private retention | Expires 2026-12-30 03:22:10 UTC |

The receipt timestamps use the time the inputs for each band were complete. An earlier decision can use only bands fully received by its cutoff. Provider release remains unknown. Coverage applies to the two selected town cells. The private archive and band outputs are available to #702 for independent decoding through the owner handoff. The replay above uses the same decoder as capture. Independent decoder agreement and actual invoiced cost remain open.
