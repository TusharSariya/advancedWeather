# Fictional instrument coverage

Issue #512, parent #455. Checked 2026-12-22 with zero spending and zero external browser requests.

Open Validation quality and deliberately read local validation. Only an opted-in fictional quality response exposes Inspect fictional instruments. The panel rechecks authorization and shows an explicitly invented station and sky meter demonstration. Calibration expiry suppresses measurement detail. Withdrawal, denied rechecks and navigation clear the detail. No identifiers, coordinates, frames or user input are collected. Nothing is persisted or exported.

The ordinary application denies the protected endpoint. Tests explicitly mock synthetic authorization locally to exercise the demonstration. This does not establish device interoperability or actual calibration. The existing [instrument review](../../../source-instruments/README.md) remains the source of interface limitations. Real device integration and independent validation remain open.

Run from the repository root with the local application running.

```sh
npm run build --prefix poc/map/web
BASE_URL=http://127.0.0.1:49512 node poc/map/e2e/m4/ui/source-15/check.mjs
git diff --check
```

Chrome checks passed at 320 and 1280 pixels for normal denial, deliberate entry, keyboard activation, two device states, expired calibration, withdrawal, denied recheck, cleanup, overflow and zero external traffic. Fixtures are invented and held in memory. No observations or forecast skill were measured.

Handoff to #474 for combined navigation and #475 for release checks. Component observers are scoped to the extension shell and removed on disposal. Reverting the component removes the demonstration.
