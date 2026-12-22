# FireWork smoke UI

Issue #508, parent #455. Verified December 22, 2026 using retained local evidence and $0 incremental cost.

Open Source catalogue, Inspect local catalogue, ECCC FireWork, Open source view. The smoke guidance view retains the selected forecast background and subscribes to its real clock. It explains the June 2024 standalone retirement recorded in the December 21 availability review. Current FireWork is disabled. Historical archive controls explain surface PM2.5, fire contribution and column smoke requirements separately. Inspect cached source status reads only the local catalogue. No smoke values or layer are fabricated.

No eligible native FireWork archive or archive API is retained. Version, units, level, time statistic, receipt, validity, quality, age and uncertainty remain unknown. Positive real archive reproduction remains open. Legacy download specifications do not enable a current forecast. There is no substitution with CAMS or cloud.

Verification passed the production build and Chrome at 320 and 1280 pixels. Checks cover catalogue navigation, disabled current option, field switching, keyboard activation, local status, HTTP 503 recovery, overflow, cleanup and zero external requests. The HTTP failure is a synthetic failure case. No simulated weather values were rendered. An initial keyboard selection check encountered platform-specific native select behavior, so field switching uses selectOption and keyboard activation exercises the inspection button.

Run from the repository root with the local server on port 49508.

```sh
npm run build --prefix poc/map/web
BASE_URL=http://127.0.0.1:49508 node poc/map/e2e/m4/ui/source-11/check.mjs
git diff --check
```

Handoff to #474 for navigation and #475 for combined release checks. Archive evidence and scientific checks stay open. This component does not write storage or contact providers.
