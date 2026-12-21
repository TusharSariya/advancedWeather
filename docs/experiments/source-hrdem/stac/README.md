# STAC discovery contract

Checked 2026-12-21. [NRCan Python guide](https://nrcan.github.io/CanElevation/stac-dem-mosaics/accessing-stac-with-python/) documents Client.open, collection discovery and area search. [pystac-client usage](https://pystac-client.readthedocs.io/en/stable/usage.html) documents protocol conformance and GET search. This subset covers the root and GET search only, not collection management or every STAC extension. The provider's exact deployment version/error envelope remains unverified. No service was called.

[OpenAPI](openapi.json), [bound synthetic responses](examples.json), [SDK recipe](recipes.py), [offline generator](build.py). Examples are invented STAC records, not coverage evidence. The point geometry deliberately cannot establish a raster's usable footprint. Unknown extension fields are retained. Required native fields and nested types are in the schema; datetime may be null only with an acquisition interval in a complete STAC Item (cross-field rule not covered by this subset).

Concrete request: `GET /stac/api/search?collections=hrdem-lidar&bbox=-52.8,47.4,-52.6,47.7&limit=10`, `Accept: application/json`, no authorization header/body. Matched synthetic response: `matched-project`; `empty-search` means unresolved coverage. `unavailable-body` is a hypothetical text body bound to default status, not a claim about a provider-specific status or format. Root `GET /stac/api/` matches `catalog`.

SDK collections/bbox lists serialize into comma-separated query values for GET. `max_items` is a client limit, not a wire field. SDK ItemCollection objects become wire-shaped dictionaries through `to_dict()`. Follow `links` with rel=next via the client; a ten-item cap can truncate results and is not exhaustive. Asset hrefs are returned, never constructed. Geographic bbox uses longitude then latitude in degrees; raster coordinates are separate. Acquisition datetime does not prove publication or receipt.

Anonymous documentation route; no verified tariff, quota, reset, service latency or history guarantee. No auth/account creation or billing switch. On timeouts/5xx preserve diagnostics and use a previously validated cache or abstain; no new automatic retries are added by the recipe (SDK defaults may retry). Stop on 401/403/429; these are defensive policies, not verified provider error contracts. TLS verification must remain enabled. SDK maintenance, licence and costs remain in the parent report.

Reusable offline validation after shared tools are present on master:

```sh
python -B scripts/source_contracts/validate.py docs/experiments/source-hrdem/stac
```

For this older branch, extract those scripts from master into an isolated temporary directory and invoke that copy; no shared files are changed. Generator requires that source_contracts directory on PYTHONPATH and uses attach_examples with exact operation IDs. Schema validation checks example bodies, not parameter serialization or service compatibility.
