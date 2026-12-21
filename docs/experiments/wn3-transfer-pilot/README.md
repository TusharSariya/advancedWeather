# WN3 bounded transport investigation

2026-12-21 UTC. Issue #198, parent #1, handoff to #15. **Offline simulation complete; live pilot pending.** No cloud API, account query, Requester Pays metadata or forecast read was performed. No measured forecast skill or actual billing result is claimed.

Inputs reviewed: [#14 worksheet](../14-weather-read-budget/README.md), [#51 contract](../source-wn3/cloud-storage/README.md), and the full issue bodies #14, #51 and #198. The target comparison remains St. John's and Whitbourne, eight fields, all 64 members, three aligned hours in the canonical 0.1-degree product. This experiment does not decode weather or establish availability.

## Evidence and recommendation

Primary public documentation checked 2026-12-21: [Google WN3 storage guide](https://developers.google.com/weathernext/guides/gcs), [Objects.get](https://cloud.google.com/storage/docs/json_api/v1/objects/get), [Cloud Storage pricing](https://cloud.google.com/storage/pricing). The guide distinguishes tiled canonical shards from full-globe spatial chunks. Objects.get documents media ranges and generation selection/preconditions. Pricing separates operations, network, retrieval and storage; actual applicable rates remain unknown. No default-region rate is treated as our price.

| Layout | Two-town transport implication | Evidence and choice |
|---|---|---|
| Canonical tiled | Eight inner ranges, eight indexes and one metadata request before retries in #14 | Prefer for member trajectories; cold synthetic reserve 34 calls and 32,360,000 response bytes |
| Spatial global | Selecting two points cannot imply two small physical chunks; global decoding/transfer can dominate | Historical gap fallback only; actual chunk sizes, encoded bounds and requests unknown, so refuse a numerical cost approval |
| Exact warm canonical repeat | Zero requests only with complete local generation-pinned cache | Any freshness check or miss is separately budgeted; do not assume hourly refresh is warm |

The worksheet uses 2,000,000 bytes per encoded chunk, 10,000 per index and 100,000 metadata, each permitting one retry. These are test caps, not verified object sizes. Eight decoded 64×3×45×45 float32 chunks total 12,441,600 numeric bytes, versus 12,288 selected output bytes. Thus decoded selection amplification is 1,012.5; encoded transfer amplification and compression are unknown. An entire decoded outer shard would be 895,795,200 numeric bytes per field. None of these numbers bounds actual process RSS.

For #15, retain Xarray/Zarr/obstore as the candidate format/client stack from #51, but require observable, capped transport beneath it. A supported storage SDK with explicit ranges can be a simpler measurement harness. Disable automatic hidden retries, listing, prefetch and parallelism for the pilot. Any client that cannot expose every attempt or prevent whole-object fallback is ineligible under this proposal. This experiment verifies neither client's live behavior. SDK selection should change if measured index fetches, metadata fan-out or full-shard reads exceed the enumerated plan.

## Reproduce and interpret

From the repository root:

```sh
python3 -B docs/experiments/wn3-transfer-pilot/proof.py
```

[Fixture](fixture.json), [runner](proof.py) and [ledger](ledger.csv) contain only fabricated identifiers and prices. The runner has no networking implementation. It reserves six attempts and 280 response bytes before consuming any fake response, then consumes four calls and 140 bytes including an actual simulated 503/retry. The reservation is USD 0.00000628 under arbitrary test rates; ledger usage is USD 0.00000414. This is arithmetic, not a provider quote. Unused reservation is 2 calls and 140 bytes after completion; a live cancellation must retain in-flight reservations until accounted for.

Expected and observed: PASS for reconciliation, exact byte/request/dollar limits and 14 refusal cases. A 279-byte cap rejects the 280-byte plan before transport. Unknown price, missing size, absent fake authorization, invalid range and invalid numeric prices also make zero calls. Ignored range (200), short body, changed generation, wrong Content-Range and oversized body stop after one fake call. Two consecutive 503 responses exhaust the retry allowance. The committed CSV is compared to computed rows on every run.

Request bytes are zero in this model because no HTTP request is serialized. Response bytes represent bodies only; TLS, headers, request serialization, timeouts and billable provider accounting are not measured. The mock records failed response bytes as well as successful bytes. A real streaming implementation must bound reads before allocation and abort on status/headers before consuming unexpected bodies; aborting cannot undo charges already incurred. The mock's post-response validation alone does not enforce a live network spending cap. No concurrent transport or persistent monthly ledger is implemented.

## Staged live measurement design, pending

1. Before any metadata discovery, establish owner authorization, a specific privately recorded object allowlist, entitlement, source/destination locations, storage class, valid price date/currency, request classes and maximum response sizes. Missing prior size bounds require a separately bounded discovery decision, not an unbounded HEAD or list. Reserve all stages and retries against both run and period limits. Unknown applicable price or bound stops before transport.
2. Read bounded metadata only. Record request/response bytes, status, elapsed time, generation, codecs, shape, shard-index location and object size. Stop if these invalidate the preflight assumptions. Do not infer coordinates or populated forecast slots from shape alone.
3. Fetch one shard index pinned to the same generation as its subsequent encoded range. Validate offsets, lengths, overflow, missing entries and enclosing object bounds before constructing the range. A changed generation invalidates the index and cache; do not silently refetch within the same plan.
4. Fetch one encoded chunk for one field with explicit range and generation condition. Require 206 and exact Content-Range/body length, bounded buffers and no whole-object fallback. Record all attempts including failures, elapsed time and actual bytes. Decode locally only after validating codecs and decoded allocation bounds; record peak RSS separately from numeric array bytes.
5. Reconcile transport log against the reserved ledger and later provider billing evidence. Measure metadata fan-out, index bytes, encoded chunk size, retry costs, range amplification and memory. Replace #14 parameters and enumerate eight fields independently: one field's compression does not bound the others. Recompute cold/warm scenarios and the 34-call estimate before authorizing a regional read.

Cost formula: operations by class plus response GiB × (applicable network + retrieval USD/GiB), plus any compute and retained storage. Request bytes, body bytes, compressed bytes and decoded memory are separate counters. No free tier or discount is assumed. Source region, local Newfoundland destination network pricing and Nearline retrieval applicability must be verified. Retention proposal: local redacted ledger and selected provenance for seven days; no cloud upload or complete archive retention.

## Smallest owner decision and live evidence checklist

Proposed separate decision: authorize Cloud Storage read-only discovery/index/one-chunk measurement for one privately specified canonical WN3 ensemble object group, one field, from an existing local Newfoundland machine, for at most 30 minutes. Maximum six requests total including one retry per stage, 4,220,000 response-body bytes total (twice 100,000 + 10,000 + 2,000,000), and USD 0.10 total. These ceilings are proposals only. No real project, account, run or object identifiers appear here. The actual allowlist and applicable prices must be supplied and validated privately before approval is actionable. No new cloud compute, listing, polling or deployment. Cancel immediately on owner request, timeout, unknown bound, cap breach, generation mismatch or unexpected response; no replacement object or automatic restart.

Pending live evidence:

- Access and Requester Pays billing target authorized; rights and retention confirmed.
- Source location/class and destination network path verified; dated price terms resolved.
- Actual metadata and index sizes, generation and encoded range sizes retained privately.
- SDK request trace, bounded streaming, cancellation and hidden-retry behavior verified.
- Decoded peak memory and compressed transfer measured separately.
- Actual charged operations/network/retrieval reconciled against ledger and invoice timing.

The offline acceptance cases are satisfied. Access, real compressed sizes and real costs remain pending; leave #198 open for review and any separately authorized live work.
