# Synthetic zero-spend budget (#365)

Evidence date: 2026-12-22 UTC. Python 3.15.2, standard library only. This experiment tests accounting, not provider coverage, field observations or forecast skill. No network transport is supplied; all inputs are generated locally in the focused test module.

Run from the repository root:

```sh
python3 -B -m unittest poc.map.server.m3.budget.test_budget -v
```

Expected and observed: five tests pass. The synthetic four-object manifest is `https://synthetic.invalid/data/{a,b,c,d}`. Each object has two 503 responses followed by a 200 response. Twelve streams have 2,796,202 bytes each with one extra byte in the first eight streams: exactly 33,554,432 bytes. Reserved and consumed requests both equal 12; each retry consumes another reservation. This is a stress fixture, **not permission to retry real data**. The [intake procedure](../intake/README.md) permits only four data attempts, no retries, plus documentation requests within the overall ceiling.

A separate three-byte cap receives `abc` then `d`: four actual bytes are counted, the transfer closes, no partial result returns and the run cannot resume. Unknown fee, missing authorization, billable route and unapproved host each yield zero transport calls and reservations. An existing synthetic local cache hit bypasses the producer and makes zero calls. A fake clock reaching 181 seconds aborts and records elapsed time; a redirect is rejected and closed without following it. Failed response bodies count toward transfer totals.

## Consumer contract

Import `Budget`, `Route`, `BudgetError` and `FakeTransport` from `poc.map.server.m3.budget`. Instantiate one Budget per sequential manual run. Defaults are 12 requests, 33,554,432 bytes and 180 seconds. Routes require explicit authorization, a `free` classification and a nonempty evidence reference. These values are caller assertions, not automated verification of owner consent or provider terms. Keep estimates separate from that evidence. Configure narrow reviewed path prefixes; HTTPS, approved hostname, default port and clean URLs are mandatory.

After a persistent local lookup misses, call `budget.fetch(url, transport, purpose='data')`. Every documentation, discovery or explicitly permitted retry attempt must go through the same instance. The injected transport accepts `(url, absolute_monotonic_deadline)` and returns `(HTTP_status, iterable_of_byte_chunks, close_callback)`. It must disable automatic retries/redirects, enforce the deadline on connection and every blocking read, and clean up its own resources if it fails before returning. Fetch returns complete bytes only on 200 and exposes counters plus per-attempt status, actual bytes, elapsed seconds and outcome in `events`. Reservations remain consumed after failure. Do not write partial chunks to disk outside this boundary.

This object is sequential; local SQLite storage and concurrent producer coalescing belong to #366. A future real adapter must serialize budget use, enforce finite read sizes and deadlines and validate exact dated TCDC paths and the four-data-attempt restriction. Python cannot interrupt an arbitrary blocked injected function. Stream limits are detected on receipt of a chunk; recorded actual bytes can exceed the cap by that chunk, which is discarded. A hard network byte ceiling requires adapter-level bounded reads. No real adapter or cancellation behavior has been validated here. These are explicit #370 integration gates.

## Costs and retention

Actual external calls and bytes: zero. Actual provider/cloud spend: $0. Synthetic accounting values above are not costs or downloaded traffic. Proposed ceiling: 12 requests, 32 MiB, 180 seconds per manual run, no refresh. In-memory bodies last only for the test; no raw artifacts are retained. Code, generated fixture definitions and this report persist in Git. For real captures retain only approved evidence and follow the intake retention matrix (partials deleted, optional originals seven days, transient logs 30 days). This module does not implement persistent retention or filesystem deletion. No coordinates, credentials or restricted forecasts are used.
