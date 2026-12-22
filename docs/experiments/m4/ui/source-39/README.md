# ECCC station map

Refs #536. Checked December 22, 2026.

Choose Weather · Station evidence in Explorer panel. CYYT appears at the native station coordinates as a keyboard-accessible marker. Activating it focuses the record. The panel shows original receipt, observation in UTC and America/St_Johns, both town distances, flags, sensor-height uncertainty and archive status. The reference time follows the provider clock when a retained forecast exists. A manual UTC control permits retrospective inspection.

The retained station 8403505 record reproduces −2.5 °C and 24.1 km visibility at December 22 03 UTC, corresponding to December 21 23:30 local standard time. At December 23 01 UTC it is 22 hours old. A reference before complete receipt suppresses the record and marker. Missing responses also clear values. Generation and abort guards prevent an old response from overwriting a new selection.

The existing read-only API exposes a single latest record. A historical chart remains unavailable until a qualified history interface exists. No invented earlier observations are drawn. Shared forecast persistence and catalogue navigation are handled by #551 and need combined verification after integration. Keep the issue open for those checks and history coverage.

Run from the repository root with offline installed dependencies.

```sh
npm run build --prefix poc/map/web
PYTHONPATH=poc/map/server python3 -B poc/map/run.py --port 49536
# In another terminal
node poc/map/e2e/m4/ui/source-39/check.mjs
```

The browser check accepts BASE_URL for another loopback port. Chrome checks at 320 and 1280 pixels passed with zero external requests, a real retained record, keyboard marker interaction, before-receipt exclusion, HTTP failure and no horizontal overflow. Production build and git diff whitespace checks passed. No provider calls, campaign writes or costs. Attribution remains Environment and Climate Change Canada. No independent sensor QC or site outcome is claimed.

Review follow-up preserves the original geographic inset and other-source disclosures. The map marker has explicit stacking above the forecast canvas. The browser test selects the actual 21:30 NST forecast before entering the station panel. Additional response fixtures cover null values, malformed values and invalid observation dates. All checks pass at both widths. The history chart limitation remains.
