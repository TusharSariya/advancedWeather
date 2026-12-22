# Sun and Moon context

`model.ts` exports `LightSample`, `syntheticTrack`, `lightAt(site, validUTC)`,
`lightSummary`, `twilight` and `horizon` for the combined view (#279).
The discoverable `light` extension registers Sun & Moon in Sky and subscribes
only while open. The text summary uses the actual application selection.
The scrollable keyboard-focusable time strip shows both tracks with units.

All Sun/Moon values are invented synthetic fixtures, distinct from #18's
retained 30-minute AIRLESS Jupiter evidence exposed by `../track`.
No solar or lunar ephemeris coverage is claimed. Angles use true north clockwise.
Both supported illustrative sites share the same explicitly synthetic fixture;
unsupported pins never inherit it. Exact UTC joins only: intermediate 15-minute
frames are unavailable. Local display uses America/St_Johns. The reference
00:00–04:30Z interval corresponds to Jan 9 20:30 through Jan 10 01:00;
frame 6 at 01:30Z is 22:00 local. Release and actual availability remain null.

Boundary ownership: day ≥0; civil [−6,0); nautical [−12,−6);
astronomical twilight [−18,−12); astronomical night <−18 degrees.
Analytic synthetic example: h(t)=−9−(20/3)t degrees, t hours after
00:00Z. It crosses −12 at t=.45 (00:27Z), which belongs to nautical,
and −18 at t=1.35 (01:21Z), which belongs to astronomical twilight.
These analytic crossings are not interpolated retained ephemeris samples.
Moon horizon uses >0 above, =0 on, <0 below. Illumination remains independent
of altitude; unknown solar altitude removes classification. Neither field
implies sky brightness, telescope outcome or forecast skill.

Reproduce from repository root:

```sh
npm ci --prefix poc/map/web
node --experimental-strip-types --test poc/map/web/src/extensions/light/model.test.mjs
npm run build --prefix poc/map/web
git diff --check
npm run dev --prefix poc/map/web -- --port 49278
```

Open `http://127.0.0.1:49278/?offline=1`, Sky → Sun & Moon.
Select a supported site and map time. Use the native missing-evidence selector
with keyboard arrows to withhold either altitude. The table scrolls independently.

Actual automated results: two model tests pass; TypeScript and production build
pass. −9° gives nautical twilight; frame 6's −19° gives astronomical night;
75% Moon below stays below. Missing lunar altitude preserves illumination;
missing solar altitude removes twilight. Boundary, invalid numeric, unsupported
site and 15-minute missing-sample checks pass. Build reports the existing large
map bundle warning. No CSV or relative documentation links added.
Limit: browser viewport and screen-reader checks have not been run; no live
provider requests, field observations, horizon terrain correction or calibrated
brightness predictions are included.

Follow-up browser verification:

```sh
cd poc/map/web
npx playwright test --config src/extensions/light/browser.config.ts
```

Three Chrome checks pass at 320/375/1280 CSS px. These use the real application
and runtime selection API with network blocked outside loopback and HTTP 503
frame transport doubles. They verify empty initial state, native site control
focus, two-way site synchronization, missing altitude removal in every table
row and summary, unsupported-site clearing, and panel viewport containment.
The initial arrow-key popup automation failed to change the native macOS select;
selection is tested via Playwright selectOption instead. Keyboard focus passes;
full native popup keyboard interaction and screen-reader reading remain manual
checks. This supersedes the earlier unperformed-browser note. No successful
frame API transport is claimed by this suite.
