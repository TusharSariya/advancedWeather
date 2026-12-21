# HRDPS access contracts

Checked 2026-12-21 UTC for #52, parent #50 and downstream #22. This is documentation and synthetic offline evidence, not operational access or measured skill.

| Route | Contract | Coverage |
|---|---|---|
| Datamart GRIB2 | [Guide](datamart/README.md), [OpenAPI](datamart/openapi.json), [examples](datamart/examples.json), [recipe](datamart/recipes.py) | Anonymous ad hoc file retrieval; ongoing acquisition requires AMQPS |
| HPFX | [Datamart guide](datamart/README.md) | Alternative distribution; path equivalence unverified, no separate invented API |
| GeoMet WMS/WCS | [Evidence and limits](geomet/README.md) | Display documented; required numeric coverage unverified |
| Catalogue | [Research](research.md) | Discovery portal, not a numeric weather API |
| Local retained data | [Native reader and samples](local/README.md) | Synthetic GRIB framing and decoded sidecar validation; no remote service |

Read [original dated research, costs, SDK matrix and #16 gaps](research.md) and [routes.csv](routes.csv). Numeric low cloud remains unverified; ice/liquid-fog visibility is not general visibility. Synthetic examples never establish live compatibility.

Run `python3 -B docs/experiments/source-hrdps/proof.py` from repository root. It preserves the original 12 cutoff/conversion/fallback checks and adds native framing, sidecar and operation-bound checks. After the shared tooling is available on master, validate with `python -B scripts/source_contracts/validate.py docs/experiments/source-hrdps/datamart` using the dependencies specified in that tool's README. Older branches may use an isolated read-only copy of those scripts outside the checkout. No network operation runs in either validation.

Keep HRDPS for conditional numeric forecasts and receipt-backed replay. See the [availability review](availability.md) and [route recommendations](dispositions.csv) for rolling retention, paid historical requests and pruning. The offline proof also checks paired-site availability and recommendation integrity.
