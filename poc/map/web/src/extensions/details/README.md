# Site details (#287)

Open Sites → Site details in the real explorer. Choose an illustrative town or an in-memory pin. Native site controls and detail-navigation buttons support the keyboard. No providers or external assets are needed.

## Interface for comparison consumers

Import `createDetailsAdapter` and `SiteDetails` from `./adapter`.
The adapter implements the shared `Adapter<SiteDetails>` contract. Pass the complete current Selection and AbortSignal, and consume through LatestRequest (or validateEnvelope with cancellation) to reject stale identities. The envelope and record key retain site, scene, scenario, source, target, cutoff, valid UTC and generation. The pin is resolved from sessionPins, then the named illustrative examples; unsupported coordinates never inherit a town.

The record composes evidence records, the vertical/profile time series, skySelection, an exact target sample and terrainEvidence. A missing exact target passes null UTC to terrainEvidence, suppressing numeric margins. Access is always unknown. Profile errors remain distinct from empty coverage. Source release and actual receipt stay unknown; displayed readings cannot qualify a frozen historical decision. Retained-M1 mode suppresses these exploratory values.

## Reproduce from repository root

```sh
npm ci --prefix poc/map/web
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/scene/generate.py poc/map/scene/output
npm run build --prefix poc/map/web
npx --prefix poc/map/web playwright test --config poc/map/web/src/extensions/details/production.config.ts
git diff --check
```

Chrome must be installed. Tests start the production Python API on loopback port 51287 and serve the compiled real app with offline=1; browser routes reject external hosts. No mock API is used. The delayed-request case delays real API responses.

## Expected and measured results

All four browser tests passed on 2026-12-21:

- At widths 320, 375 and 1280, coastal frame 6 displays 80.0% simulated cloud, fog Present (1), and computed Jupiter 24.1° up. The vertical profile, terrain-only disclosure and unknown real access/clearance remain visible.
- Frame 7 retains weather but reports no exact computed target sample; geometry and terrain margin become unknown.
- During delayed Whitbourne loading, selecting the unsupported pin replaces the identity and suppresses weather, target and margin. No coastal values appear under that identity.
- Empty selection shows unknown position. Frozen trip mode excludes exploratory weather and margins.
- The card has no internal horizontal overflow at the three widths; keyboard Enter opens Time & altitude from its native button.

Build/typecheck and diff whitespace checks passed. The build emits the existing large bundle warning. Initial tests exposed an extension-activation race when choosing a town before pins loaded; registering the example in sessionPins before selection resolved it. A case-sensitive test expectation for the API's missing-sample message was corrected.

## Limits

Simulated fields are local fixtures, Jupiter direction is computed retained AIRLESS geometry, and coarse PVGIS terrain is not local obstacle clearance. Real buildings, vegetation, glare and access remain unknown. There are no field observations, forecast calibration claims or measured observing outcomes. Local-source failure remains unavailable, never a fallback town or fabricated success. No CSV is changed and this document contains no relative links.
