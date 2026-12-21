# OMNI access comparison

Checked 2026-12-21 UTC for #81, parent #50, handoff #28 and #35. Prefer NASA's cdasws for a bounded historical subset after dataset and field verification. Retain the native files and metadata. A compatible archived copy received before cutoff is the fallback. No provider data requests, installations or spending occurred.

## Native contracts

| Service or route | Contract and example coverage |
|---|---|
| CDAWeb subset | [Selected GET, OpenAPI, examples and opt-in SDK recipe](cdaweb/README.md) |
| Archive files and OMNIWeb | [LRO record layout and tested reader, HRO and portal gaps](native-files/README.md) |
| Local replay | [Original synthetic fixture](fixture.json) and [proof](proof.py) |

## Routes and meaning

[OMNI documentation](https://omniweb.gsfc.nasa.gov/html/HROdocum.html) describes one- and five-minute products shifted to the bow shock. Their time tags describe arrival at that reference location. Spacecraft selection and averaging affect the series. Preserve frame, cadence, spacecraft identity, shift convention and quality. Repeating the shift would misplace the data in time. A retrospective record cannot supply live L1 lead time.

[OMNIWeb](https://omniweb.gsfc.nasa.gov/) links forms, command-line access, file browsing and CDAWeb. The form is the simplest public manual baseline. Downloads and subsets represent overlapping evidence. Their current retention, precise refresh delay, quotas and revision history were not established. No paid tier, free-credit scheme or billing-account requirement was identified in the cited documentation. This bounded finding does not guarantee an unlimited service.

| Route | Shape and handling | Limitation |
|---|---|---|
| OMNIWeb form/command line | Date range, cadence and chosen variables yield text/table or plots | Preserve header and units. A plot cannot supply numeric metadata. No dedicated form SDK established |
| Archive files | Native CDF or documented text series with time axes, fields and fill values | File boundaries can enlarge downloads. Validate full transfer, fill codes and version |
| CDAWeb subset | Dataset and variable IDs plus UTC range yield status and data | Discover current IDs and variable attributes before requesting. Retain time reference, units and quality |
| Local archive | Preserved native payload with receipt manifest | A download today cannot prove availability at an earlier decision |

## SDK comparison

| Client | Evidence checked today | Coverage and recommendation |
|---|---|---|
| NASA cdasws, Python | [Provider API](https://cdaweb.gsfc.nasa.gov/WebServices/REST/py/cdasws/) identifies 1.8.13 and NOSA 1.3, with source and retry handling | Preferred subset client. UTC-aware datetimes required. Provider advises five or fewer concurrent threads. Exact OMNI IDs and attributes need integration verification |
| PySPEDAS, Python | [OMNI API](https://pyspedas.readthedocs.io/en/latest/omni.html), documentation 2.3.0, [maintained repository](https://github.com/spedas/pyspedas), MIT | Retrieves and loads OMNI files. Supports cadence, support-data selection, download-only and local-cache options. Useful if already using its analysis stack |
| Local JSON proof | Python standard library, PSF, [documentation](https://docs.python.org/3/library/json.html) | Decoder for synthetic fixtures only. No retrieval |
| OMNIWeb form | Provider interface | Manual access. No verified maintained form-specific client found in provider and the two client documents |

[cdasws method documentation](https://cdaweb.gsfc.nasa.gov/WebServices/REST/py/cdasws/cdasws.html) provides get_datasets, get_variables and get_data. Proposed trace, unexecuted, is discover the high-resolution OMNI dataset, inspect variable metadata for GSM Bz and support flags, then call get_data with UTC endpoints and verified IDs. Check status, fill values, completeness and attributes before recording receipt. A generic numeric array that loses frame or timing semantics is insufficient. No hand-written subset HTTP is needed if the provider client preserves those fields.

PySPEDAS alternative pseudocode is pyspedas.projects.omni.data(trange=[start,end], datatype='1min', get_support_data=True, downloadonly=True). Keep the downloaded version and later decode it with retained attributes. Client default caching is not evidence of original receipt. Test timeout, quota, incomplete data and metadata retention before adoption. Package licences do not establish payload redistribution rights. Exact payload reuse terms remain unresolved.

## Dry workload and mapping

Assume one daily one-hour Bz lookup, repeated 30 days, retain seven days. Sixty 8-byte values are 480 bytes, excluding timestamps, flags and encoding. This is a sizing assumption. Numerical values alone total 14,400 transferred and 3,360 retained bytes. Let M be metadata queries and B subset bytes. CDAWeb takes at least M+1 logical calls and B bytes per lookup, potentially more for generated downloads. Budget 30(M+1) calls and 30B bytes, retaining 7B. Archive retrieval takes K files with total F bytes, yielding 30K requests and 30F bytes before caching, 7F retained. Form use has an unknown page overhead. Local cached files add zero network calls. Client CPU, storage and egress depend on host pricing, which is unspecified. USD price basis checked 2026-12-21 remains unknown for hosting. No advertised API fee found, quotas and overage behavior unverified. Stop instead of changing access tier automatically.

Native epoch maps to valid time at the declared reference location, not spacecraft observation time or publication. Record provider/product, cadence, frame, spacecraft contributors, units, quality and exact file ID. Member and forecast run are inapplicable to this observational series. Issue, publication and revision ordering may be unknown. First receipt and content identity are adapter-generated evidence. Keep later corrections separate. #16 needs explicit observational and shifted-time semantics, plus a policy for absent issue time. Rights and retention cannot be inferred from public availability.

## Evidence

Run python3 -B docs/experiments/source-omni/proof.py from the repo root. Expected and actual PASS covers GSM Bz at one-minute cadence, rejection of live use and double shifting, missing metadata, late revision, equality and outage/quota fallback. Fixture values and revision order are invented. Current field schema, SDK execution, rights and historical coverage remain unverified. #28 must use live solar wind separately. #35 can use OMNI as retrospective context with its timing provenance.

## Availability recommendation

Keep OMNI for retrospective context and exclude it from future forecasts. The [availability review](availability.md) separates HRO and LRO coverage, batch publication and actual receipt. The [route dispositions](dispositions.csv) retain three historical routes and one local fallback. Forward horizon is inapplicable.


## Route accounting correction, 2026-12-21

The route table now scopes the three external routes to the candidate one-minute HRO workload. Their exact native editions remain unverified. The hourly LRO reader is a separate format demonstration in [native-files](native-files/README.md) and is excluded from this one-minute route recommendation. It cannot satisfy the one-minute fallback contract. No route identifier implies that a provider supplied the synthetic fixture.

The local row identifies `synthetic-v1` and cites [fixture.json](fixture.json) as its specification. It exercises a proposed retained-record fallback with invented values and receipt history. Network authentication, billing account, quota, reset period, transfer fees and service overage are inapplicable to this offline route. Local CPU and disk use remain host-dependent. The external rows describe anonymous documented routes, whose retrieval has not been executed here. No registered, trial or paid tier was established in the retained primary documentation. This correction changes route identities and attribution, preserving the original audit and availability dates.

The following comparable budget expands the existing symbolic workload. Each lookup requests one hour, repeated 30 times with seven daily versions retained. R denotes returned transfer bytes, D provider bytes read, C local CPU time, and P local processing bytes. All are unknown until measured. This is a dry estimate, with no requests performed.

| Route | One lookup and returned bytes | Thirty lookups and seven-day storage | Read, compute and cost limits |
|---|---|---|---|
| OMNIWeb HRO | Q form/page/result requests, R bytes, both unknown | 30Q requests, 30R transfer, 7R retained | D unknown. Parse P bytes in C time. Browser overhead and provider quota unknown. No advertised API fee identified, host rates unknown |
| HRO archive | K files plus Q discovery requests, F file bytes plus O discovery bytes | 30(K+Q) requests, 30(F+O) transfer, 7F retained plus retained provenance | D unknown. Read F locally in C time, preserve attributes and flags. Download granularity and caching can alter totals. Host rates and quota unknown |
| CDAWeb HRO | M metadata calls, one subset call, G generated-file requests, B total returned bytes | 30(M+1+G) calls, 30B transfer, 7B retained | D unknown. Decode P bytes in C time. SDK can add calls and files. Host rates and service quota unknown |
| Local synthetic fallback | Zero requests and zero network bytes. Read L fixture bytes | Zero network transfer, seven retained copies at most 7L bytes before deduplication | Local read L and CPU C. Network charges and overage inapplicable. Local storage and CPU rates unspecified |

For each external row, provider-side reads can exceed returned bytes. No entitlement or quota reset period was verified. Do not translate these unknowns into a zero-price claim. The existing USD price basis and checked date remain 2026-12-21. Host cost can be estimated as transfer bytes times its egress rate, CPU time times its compute rate, and retained byte-days times its storage rate once the host is selected. No hosting purchase is required for this local proof. If a provider rejects or limits a request, the fixture demonstrates compatible timely cache selection or abstention. Paid upgrades are outside this route recommendation.

Verification reproduces all three proof groups after updating matching disposition identities. External retrieval, native client parity, exact costs, original availability and payload rights remain unverified.
