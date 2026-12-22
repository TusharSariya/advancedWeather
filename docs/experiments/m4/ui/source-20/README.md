# SIMBAD local lookup readiness

Issue #517, parent #455. Checked 2026-12-22 with $0 incremental spend.

Open Source catalogue → Inspect local catalogue → SIMBAD → Open source view. Enter a name or alias and press Enter to inspect readiness. The selected map forecast remains visible. Names are treated as plain text, empty input is rejected, and changed input clears the previous result. Target selection is disabled because the [retained source research](../../../source-simbad/README.md) contains synthetic examples and no qualified catalogue payload or exposed numerical interface.

Canonical identity, alias resolution, type, coordinates, frame, epoch, band-specific magnitude and pointing remain unavailable. The view explains what local evidence is required. No catalogue requests or provider refresh occurs. Native identity equivalence, ambiguity resolution and real cache replay acceptance checks remain open pending source readiness #469.

Production build passed with the existing bundle-size warning. Chrome checks passed at 320 and 1280 pixels for actual catalogue navigation, keyboard lookup, absent names, empty input, HTML-like text safety, preserved forecast controls, cleanup, overflow and zero external requests.

Reproduce with `npm run build --prefix poc/map/web`, launch the local app on port 49517 and run `node poc/map/e2e/m4/ui/source-20/check.mjs`. Set `BASE_URL` for another local test server. No new data, costs, deployment or private inputs were introduced.

Hand off to #474 for shared navigation and #475 for combined release checks. Keep the real catalogue acceptance checks open.

The catalogue test now waits for the retained forecast value and provider clock before navigation, waits for catalogue content, and expands the SIMBAD summary with focus and Enter. This removes a click race during page initialization. Four consecutive runs passed at both widths after the correction, without sleeps or retries.
