# Horizons access contracts

Checked 2026-12-21 UTC for #53, parent #50; handoff #18. Documentation and synthetic examples only, no provider requests or measured skill.

| Route | Guide | Contract | Recommendation |
|---|---|---|---|
| Query API | [Guide](query-api/README.md) | [OpenAPI](query-api/openapi.json), [examples](query-api/examples.json) | Primary via Astroquery |
| File API | [Guide](file-api/README.md) | [OpenAPI](file-api/openapi.json), [examples](file-api/examples.json) | Long input alternative; same backend |
| Interactive | [Guide](interactive/README.md) | Manual export, no separate verified API | Cross-check only |

[Original research, SDK matrix, costs and field gaps](research.md), [routes](routes.csv), [synthetic fixture](fixture.json), [receipt proof](proof.py) and [reduced native reader](native.py). Recipes are opt-in and make no requests on import or default execution. Native report text and SDK tables differ from JSON wire envelopes. Rights, historical model availability, full native parser compatibility and geometry-context schema remain unresolved.

From repository root:

```sh
python3 -B docs/experiments/source-horizons/proof.py
python -B scripts/source_contracts/validate.py docs/experiments/source-horizons/query-api docs/experiments/source-horizons/file-api
```

The second command requires the shared validator environment documented on master in `scripts/source_contracts/README.md`. This older branch does not carry those shared files; extract them from master to an isolated directory if validating before integration. Offline generation uses `python -B docs/experiments/source-horizons/build_contracts.py PATH_TO_SHARED_SOURCE_CONTRACTS`; it calls attach_examples with exact operation IDs. No network or dependency installation is part of these checks. OpenAPI validates body structure, not astronomy, parameters or access entitlement.

Keep Horizons for topocentric geometry, with file submission and manual export as limited fallbacks. The [availability review](availability.md) distinguishes retrospective calculation from historical versions. [Route dispositions](dispositions.csv) and [offline availability checks](availability_check.py) cover all four routes without claiming real-time or archive validation.
