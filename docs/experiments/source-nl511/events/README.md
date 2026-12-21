# Events v2 native contract

Checked 2026-12-21 UTC against [event documentation](https://511nl.ca/help/endpoint/event) and [API overview](https://511nl.ca/developers/doc), retrieved through their indexed public documentation when direct opens failed. [OpenAPI](openapi.json), [bound examples](examples.json), [offline recipe](recipes.py). All example values are invented.

Exact request: `GET https://511nl.ca/api/v2/get/event?key=REDACTED&format=json`. Required query key is a registered developer key; optional format defaults to json. No request body or special header is documented. JSON only is scoped here; XML is documented but not modeled. Response is an array of native event objects, not an SDK wrapper. Documented example nulls are preserved. No response property is declared required by the provider table, so the spec does not invent requiredness. An empty response cannot establish that a road is open.

Integer report/update/start/planned-end values use Unix seconds; they do not establish publication or first receipt. Coordinates are degrees, not grid indices; datum remains unknown. Direction is deliberately an open string because the documented samples include Unknown and West outside the listed enumeration. Restrictions are an object in the sample despite the table calling them a list. The spec follows that sample, leaves restriction value types unconstrained pending verification, and preserves Width/Height (feet), Weight (tons), Speed (mph); Length unit is undocumented. RecurrenceSchedules is documented as string. Additional fields remain permitted. This is a documented subset, not an official provider OpenAPI release.

The success status 200 is conventional and unverified live; error codes, content types and bodies are undocumented. The default text error and named error example are explicitly hypothetical transport failure, not a claimed provider error format. Stop on any failure, malformed body, unknown direction or stale evidence; do not silently retry or convert failure to empty success. No pagination parameters are documented; one call returns all events. Ten calls per 60 seconds are documented, but quota scope/reset and retry headers are not. No archive/latency guarantee established. Registration is documented; free API entitlement, paid tiers, storage and redistribution rights remain unknown. See the landing report for dry costs and SDK search.

No supported provider SDK was verified. Python stdlib json/urllib is the least complex candidate: urllib supplies transport bytes and status; json.loads returns native dict/list values without timestamp conversion. The committed recipe only constructs an opt-in request description and reads synthetic bodies; it cannot send HTTP. Future retrieval, receipt recording and rights checks remain separately gated. `python3 -B docs/experiments/source-nl511/events/recipes.py --show-request` prints the redacted request. Default execution and imports are offline. Synthetic response headers are absent because no header contract was verified.

From repository root, run the original proof plus the shared validator when its tools are available from master:

```sh
python3 -B docs/experiments/source-nl511/proof.py
python -B scripts/source_contracts/validate.py docs/experiments/source-nl511/events
```

The latter requires the shared tools' disposable validation environment. On this older branch use a read-only extracted master copy outside the checkout. The validator covers schema/example bindings, not actual provider compatibility. Root proof tests reader failures and the unchanged route/cutoff cases.
